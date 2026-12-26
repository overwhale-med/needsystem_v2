from django import forms
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import models, transaction
from django.db.models import Sum, Q, F, Subquery, OuterRef, IntegerField, Case, When
from django.db.models.functions import Coalesce
from django.utils.dateparse import parse_date
from django.http import JsonResponse
from django.urls import reverse
from django.core.paginator import Paginator
import json
from decimal import Decimal, InvalidOperation
import pandas as pd
import math

from .models import (
    Product, StockMovement, InventoryDoc, ProductSupplier,
    SupplierPriceHistory, Category, RawMaterialCategory, Supplier, SubCategory
)
from .forms import StockInForm, StockOutForm, ProductFGForm, ProductRMForm, ProductSupplierFormSet
from master_data.models import CompanyInfo
from purchasing.models import PurchaseOrder, PurchaseOrderItem, OverseasPO, OverseasPOItem, PurchasePreparation
from manufacturing.models import QCReceiptDoc, ProductionOrder


# ==========================================
# 🔐 Helper ตรวจสอบระดับสิทธิ์แผนกคลังสินค้า vs ผู้จัดการฝ่ายควบคุมการผลิต
# ==========================================
def get_inventory_role_flags(user):
    user_groups = list(user.groups.values_list('name', flat=True))
    emp = getattr(user, 'employee', None)
    dept_name = (emp.department.name if (emp and emp.department) else '')
    rank = (emp.business_rank.lower() if (emp and emp.business_rank) else '')
    pos_title = (emp.position.title.lower() if (emp and emp.position) else '')

    is_manager = (
        user.is_superuser
        or 'Manager_Team' in user_groups
        or 'Executive' in user_groups
        or 'Executive_Team' in user_groups
        or rank in ['manager', 'director', 'executive']
    )
    is_control = 'Control_Team' in user_groups or 'Planner_Team' in user_groups or ('วางแผน' in dept_name or 'ควบคุม' in dept_name)
    is_inv_supervisor = (
        ('Supervisor_Team' in user_groups and ('Inventory_Team' in user_groups or 'Inventory' in user_groups or 'คลัง' in dept_name or 'สโตร์' in dept_name))
        or (rank in ['supervisor', 'manager', 'director', 'executive'] and ('คลัง' in dept_name or 'สโตร์' in dept_name))
        or ('หัวหน้า' in pos_title and ('คลัง' in dept_name or 'สโตร์' in dept_name))
    )

    can_manage_inventory = is_manager or is_inv_supervisor or is_control
    # 🌟 สิทธิ์เพิ่มรหัสสินค้า / แก้ไขข้อมูลหลัก / นำเข้า Excel / สูตร BOM สงวนเฉพาะระดับ "ผู้จัดการ (Manager)" ขึ้นไปเท่านั้น!
    can_manage_master_products = is_manager

    return {
        'is_manager': is_manager,
        'is_supervisor': is_inv_supervisor or is_control,
        'can_return_control': is_manager or is_control,
        'can_manage_inventory': can_manage_inventory,
        'can_manage_master_products': can_manage_master_products,
    }


# ==========================================
# 🧮 Helper มาตรฐานสากล (Master SKU): คำนวณสถานะตู้บ้านสำเร็จรูป (FG) รวมที่รหัสสินค้าแม่โดยตรง
# ==========================================
def annotate_fg_stock_columns(queryset):
    """
    คำนวณยอดของแต่ละรหัสแบบบ้านมาตรฐาน (เช่น SD129, ND169):
    - physical_yard_qty (ในลานจริง) = ยอด stock_qty ปัจจุบันของรหัสแม่
    - pending_invoice_qty (ติดจองรอเปิดบิล) = ผลรวม JOB ของรุ่นนี้ที่ผ่าน QC แล้ว ลูกค้ามัดจำแล้ว ยังไม่ออก Invoice และยังส่งไม่เสร็จ
    - pending_delivery_qty (ติดจองรอจัดส่ง) = ผลรวม JOB ของรุ่นนี้ที่ผ่าน QC แล้ว ออก Invoice แล้ว แต่ยังส่งมอบไม่เสร็จ
    - available_qty (ว่างพร้อมขาย) = max(0, physical_yard_qty - pending_invoice_qty - pending_delivery_qty)
    """
    from django.db.models.functions import Greatest

    delivered_names = ['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย']

    # 1. ตู้ที่เปิดบิล Invoice แล้ว รอรถขนส่งไปส่งมอบลูกค้า
    pending_delivery_subquery = ProductionOrder.objects.filter(
        product_id=OuterRef('pk'),
        is_qc_passed=True,
        is_closed=False,
        quotation_ref__invoice__isnull=False,
    ).exclude(
        delivery_status__name__in=delivered_names
    ).values('product_id').annotate(
        total_delivery=Sum('quantity')
    ).values('total_delivery')

    # 2. ตู้ที่มีใบเสนอราคาลูกค้าจอง/มัดจำสั่งผลิตไว้ ผ่าน QC เข้าลานแล้ว รอเปิดบิล Invoice
    pending_invoice_subquery = ProductionOrder.objects.filter(
        product_id=OuterRef('pk'),
        is_qc_passed=True,
        is_closed=False,
        quotation_ref__isnull=False,
        quotation_ref__is_deposit_paid=True,
        quotation_ref__status__in=['APPROVED', 'CONVERTED'],
        quotation_ref__invoice__isnull=True,
    ).exclude(
        delivery_status__name__in=delivered_names
    ).values('product_id').annotate(
        total_pending=Sum('quantity')
    ).values('total_pending')

    return queryset.annotate(
        physical_yard_qty=Coalesce(F('stock_qty'), 0, output_field=IntegerField()),
        pending_delivery_qty=Coalesce(Subquery(pending_delivery_subquery, output_field=IntegerField()), 0),
        pending_invoice_qty=Coalesce(Subquery(pending_invoice_subquery, output_field=IntegerField()), 0),
    ).annotate(
        available_qty=Greatest(
            F('physical_yard_qty') - F('pending_invoice_qty') - F('pending_delivery_qty'),
            0,
            output_field=IntegerField()
        )
    )


# ==========================================
# 🌟 1. Unified Inventory Command Center (Master SKU Architecture)
# ==========================================
@login_required
def inventory_dashboard(request):
    role_ctx = get_inventory_role_flags(request.user)

    # นับเฉพาะรหัสสินค้าหลัก (Master SKU) ไม่เอารหัสขยะ -JOB ที่เคยสร้างตอนทดสอบมาปน
    fg_master_qs = annotate_fg_stock_columns(
        Product.objects.filter(is_active=True, product_type='FG').exclude(code__contains='-JOB')
    )
    fg_totals = fg_master_qs.aggregate(
        ready_units=Coalesce(Sum('available_qty'), 0),
        in_yard_units=Coalesce(Sum('physical_yard_qty'), 0),
    )
    fg_ready_count = fg_totals['ready_units'] or 0
    fg_in_yard_total = fg_totals['in_yard_units'] or 0

    rm_qs = Product.objects.filter(is_active=True, product_type='RM')
    low_stock_rm_qs = rm_qs.filter(stock_qty__lte=models.F('min_level')).order_by('stock_qty', 'code')
    low_stock_count = low_stock_rm_qs.count()

    pending_pos = PurchaseOrder.objects.select_related('supplier', 'buyer').prefetch_related('items__product').filter(
        status='APPROVED', receipt_status__in=['PENDING', 'PARTIAL']
    ).order_by('expected_date', '-id')

    pending_pqs = OverseasPO.objects.select_related('supplier').prefetch_related('overseas_items__product').filter(
        status__in=['FULLY_PAID', 'DEPOSITED']
    ).order_by('eta_date', '-id')

    pending_po_count = pending_pos.count()
    pending_pq_count = pending_pqs.count()

    gi_orders = list(ProductionOrder.objects.select_related(
        'quotation_ref', 'salesperson', 'branch', 'production_team', 'product'
    ).prefetch_related('materials__raw_material').filter(
        status='WAITING_INVENTORY', is_closed=False
    ).order_by('start_date', '-id'))

    virtual_stock = {}
    shortage_count = 0
    for order in gi_orders:
        shortage = []
        for item in order.materials.all():
            mat_id = item.raw_material_id
            required_qty = Decimal(str(item.quantity))
            if mat_id not in virtual_stock:
                virtual_stock[mat_id] = max(Decimal('0'), Decimal(str(item.raw_material.stock_qty or '0')))

            if virtual_stock[mat_id] < required_qty:
                missing = required_qty - virtual_stock[mat_id]
                shortage.append(f"{item.raw_material.name} (ขาด {missing:,.2f})")
                virtual_stock[mat_id] = Decimal('0')
            else:
                virtual_stock[mat_id] -= required_qty

        order.has_shortage = len(shortage) > 0
        order.shortage_list = ", ".join(shortage)
        if order.has_shortage:
            shortage_count += 1

    recent_rm_docs = InventoryDoc.objects.select_related('created_by', 'po_reference__supplier').prefetch_related(
        'movements__product'
    ).filter(movements__product__product_type='RM').distinct().order_by('-created_at')[:15]

    recent_fg_docs = QCReceiptDoc.objects.select_related('production_order', 'product', 'created_by').order_by('-created_at')[:15]

    history_gi_docs = InventoryDoc.objects.select_related('created_by').filter(
        doc_type='GI', reference__startswith='เบิกผลิต'
    ).order_by('-created_at')[:25]

    context = {
        **role_ctx,
        'fg_count': fg_ready_count,
        'fg_in_yard_total': fg_in_yard_total,
        'rm_count': rm_qs.count(),
        'low_stock_count': low_stock_count,
        'low_stock_items': low_stock_rm_qs[:30],
        'pending_po_count': pending_po_count,
        'pending_pq_count': pending_pq_count,
        'total_inbound_count': pending_po_count + pending_pq_count,
        'pending_pos': pending_pos,
        'pending_pqs': pending_pqs,
        'orders': gi_orders,
        'kpi_waiting_inventory': len(gi_orders),
        'kpi_shortage_jobs': shortage_count,
        'recent_rm_docs': recent_rm_docs,
        'recent_fg_docs': recent_fg_docs,
        'history_docs': history_gi_docs,
    }

    if role_ctx['can_manage_inventory']:
        return render(request, 'dashboards/inventory/supervisor.html', context)
    else:
        return render(request, 'dashboards/inventory/staff.html', context)


@login_required
def product_list(request):
    role_ctx = get_inventory_role_flags(request.user)
    p_type = request.GET.get('type', 'FG')
    search_query = request.GET.get('q', '')
    rm_category_id = request.GET.get('rm_category', '')
    fg_category_id = request.GET.get('fg_category', '')
    stock_status = request.GET.get('stock_status', '')
    stock_column = request.GET.get('stock_column', '')

    base_qs = Product.objects.filter(is_active=True, product_type=p_type)
    if p_type == 'FG':
        # 🌟 แสดงเฉพาะรหัสสินค้าหลักตามมาตรฐานสากล (SD129, ND169) ไม่เอารหัส -JOB มาแสดงซ้ำซ้อน
        base_qs = base_qs.exclude(code__contains='-JOB')
        products = annotate_fg_stock_columns(base_qs).order_by('code')
    else:
        products = base_qs.order_by('code')

    if search_query:
        products = products.filter(Q(code__icontains=search_query) | Q(name__icontains=search_query) | Q(category__name__icontains=search_query))
    if rm_category_id:
        products = products.filter(rm_category_id=rm_category_id)
    if fg_category_id:
        products = products.filter(category_id=fg_category_id)

    if stock_status == 'in_stock':
        if p_type == 'FG':
            products = products.filter(physical_yard_qty__gt=0)
        else:
            products = products.filter(stock_qty__gt=0)
    elif stock_status == 'out_of_stock':
        if p_type == 'FG':
            products = products.filter(physical_yard_qty__lte=0)
        else:
            products = products.filter(stock_qty__lte=0)
    elif stock_status == 'low_stock':
        products = products.filter(stock_qty__lte=F('min_level'))

    if p_type == 'FG' and stock_column:
        if stock_column == 'ready_to_sell':
            products = products.filter(available_qty__gt=0)
        elif stock_column == 'pending_invoice':
            products = products.filter(pending_invoice_qty__gt=0)
        elif stock_column == 'pending_dispatch':
            products = products.filter(pending_delivery_qty__gt=0)
        elif stock_column == 'in_yard':
            products = products.filter(physical_yard_qty__gt=0)

    paginator = Paginator(products, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    # ดึงรายชื่อใบงาน JOB ที่จอดอยู่ในลานจริงของแต่ละรหัสแม่ เพื่อให้กดกางดูรายละเอียดรายตู้ในหน้า FG ได้ทันที!
    if p_type == 'FG':
        delivered_names = ['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย']
        fg_ids = [p.id for p in page_obj]
        yard_jobs = ProductionOrder.objects.select_related('quotation_ref', 'delivery_status').filter(
            product_id__in=fg_ids,
            is_qc_passed=True,
            is_closed=False
        ).exclude(delivery_status__name__in=delivered_names).order_by('-finish_date', '-id')

        jobs_map = {}
        for j in yard_jobs:
            jobs_map.setdefault(j.product_id, []).append(j)
        for p in page_obj:
            p.yard_jobs_list = jobs_map.get(p.id, [])

    title = '📦 คลังสินค้าสำเร็จรูป (FG - Master SKU)' if p_type == 'FG' else '🧱 คลังวัตถุดิบ (RM)'
    rm_categories = RawMaterialCategory.objects.all().order_by('name') if p_type == 'RM' else None
    fg_categories = Category.objects.all().order_by('name') if p_type == 'FG' else None
    template_name = 'inventory/product_list_fg.html' if p_type == 'FG' else 'inventory/product_list_rm.html'

    return render(request, template_name, {
        **role_ctx,
        'page_obj': page_obj,
        'p_type': p_type,
        'title': title,
        'search_query': search_query,
        'rm_categories': rm_categories,
        'fg_categories': fg_categories,
        'selected_rm_cat': rm_category_id,
        'selected_fg_cat': fg_category_id,
        'stock_status': stock_status,
        'stock_column': stock_column
    })


@login_required
def document_list_in(request):
    return document_list_base(request, doc_type='GR', title='ประวัติใบรับสินค้า/วัตถุดิบ (Stock In - GR)')


@login_required
def document_list_out(request):
    return document_list_base(request, doc_type='GI', title='ประวัติใบเบิกสินค้า/วัตถุดิบ (Stock Out - GI)')


def document_list_base(request, doc_type, title):
    role_ctx = get_inventory_role_flags(request.user)
    search_query = request.GET.get('q', '')
    product_type = request.GET.get('product_type', '')
    date_start = request.GET.get('start', '')
    date_end = request.GET.get('end', '')

    docs = InventoryDoc.objects.select_related('created_by', 'po_reference__supplier').filter(doc_type=doc_type).order_by('-doc_no')
    if product_type:
        docs = docs.filter(movements__product__product_type=product_type).distinct()
    if date_start:
        docs = docs.filter(created_at__date__gte=parse_date(date_start))
    if date_end:
        docs = docs.filter(created_at__date__lte=parse_date(date_end))
    if search_query:
        docs = docs.filter(Q(doc_no__icontains=search_query) | Q(reference__icontains=search_query) | Q(created_by__first_name__icontains=search_query))

    qc_docs = []
    if doc_type == 'GR':
        qc_qs = QCReceiptDoc.objects.select_related('production_order', 'product', 'created_by').all().order_by('-doc_no')
        if date_start:
            qc_qs = qc_qs.filter(created_at__date__gte=parse_date(date_start))
        if date_end:
            qc_qs = qc_qs.filter(created_at__date__lte=parse_date(date_end))
        if search_query:
            qc_qs = qc_qs.filter(Q(doc_no__icontains=search_query) | Q(production_order__code__icontains=search_query) | Q(product__name__icontains=search_query))
        qc_docs = qc_qs

    gi_rm_docs, gi_fg_docs = [], []
    if doc_type == 'GI':
        gi_rm_docs = docs.filter(movements__product__product_type='RM').distinct()
        gi_fg_docs = docs.filter(movements__product__product_type='FG').distinct()

    return render(request, 'inventory/document_list.html', {
        **role_ctx,
        'docs': docs,
        'qc_docs': qc_docs,
        'gi_rm_docs': gi_rm_docs,
        'gi_fg_docs': gi_fg_docs,
        'title': title,
        'doc_type': doc_type,
        'search_query': search_query,
        'product_type': product_type,
        'date_start': date_start,
        'date_end': date_end
    })


# ==========================================
# 🔐 2. CRUD Products (เฉพาะหัวหน้าสโตร์ Supervisor ขึ้นไป)
# ==========================================
@login_required
@transaction.atomic
def product_create(request):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_master_products']:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกคลังสินค้าหรือผู้จัดการเท่านั้นที่สามารถเพิ่มรหัสสินค้า/วัตถุดิบใหม่ได้")
        return redirect('inventory_dashboard')

    p_type = request.GET.get('type')
    if not p_type:
        return render(request, 'inventory/product_type_select.html', role_ctx)

    FormClass = ProductFGForm if p_type == 'FG' else ProductRMForm
    template_name = 'inventory/product_fg_form.html' if p_type == 'FG' else 'inventory/product_rm_form.html'

    if request.method == 'POST':
        post_data = request.POST.copy()
        for price_field in ['cost_price', 'sell_price']:
            if price_field in post_data and post_data[price_field]:
                post_data[price_field] = str(post_data[price_field]).replace(',', '')

        form = FormClass(post_data, request.FILES)
        formset = ProductSupplierFormSet(post_data)
        if form.is_valid() and formset.is_valid():
            product = form.save(commit=False)
            product.product_type = p_type
            product.save()
            formset.instance = product
            formset.save()
            for sup in product.multi_suppliers.all():
                SupplierPriceHistory.objects.create(product=product, supplier=sup.supplier, old_price=0, new_price=sup.cost_price, updated_by=request.user)
            messages.success(request, f"✅ สร้าง '{product.name}' เรียบร้อยแล้ว")
            return redirect(f"{reverse('product_list')}?type={p_type}")
    else:
        form = FormClass()
        formset = ProductSupplierFormSet()

    title = 'เพิ่มสินค้าสำเร็จรูป (FG)' if p_type == 'FG' else 'เพิ่มรายการวัตถุดิบ (RM)'
    return render(request, template_name, {**role_ctx, 'form': form, 'formset': formset, 'title': title, 'p_type': p_type})


@login_required
@transaction.atomic
def product_update(request, pk):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_master_products']:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกคลังสินค้าหรือผู้จัดการเท่านั้นที่สามารถแก้ไขข้อมูลหลักและราคาต้นทุนสินค้าได้")
        return redirect('inventory_dashboard')

    product = get_object_or_404(Product, pk=pk)
    p_type = product.product_type
    old_prices = {sup.id: sup.cost_price for sup in product.multi_suppliers.all()}

    FormClass = ProductFGForm if p_type == 'FG' else ProductRMForm
    template_name = 'inventory/product_fg_form.html' if p_type == 'FG' else 'inventory/product_rm_form.html'

    if request.method == 'POST':
        post_data = request.POST.copy()
        for price_field in ['cost_price', 'sell_price']:
            if price_field in post_data and post_data[price_field]:
                post_data[price_field] = str(post_data[price_field]).replace(',', '')

        form = FormClass(post_data, request.FILES, instance=product)
        formset = ProductSupplierFormSet(post_data, instance=product)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            for sup in product.multi_suppliers.all():
                old_p = old_prices.get(sup.id, 0)
                if old_p != sup.cost_price:
                    SupplierPriceHistory.objects.create(product=product, supplier=sup.supplier, old_price=old_p, new_price=sup.cost_price, updated_by=request.user)
            messages.success(request, f"💾 บันทึกแก้ไข '{product.name}' เรียบร้อยแล้ว")
            return redirect(f"{reverse('product_list')}?type={p_type}")
    else:
        form = FormClass(instance=product)
        formset = ProductSupplierFormSet(instance=product)

    return render(request, template_name, {**role_ctx, 'form': form, 'formset': formset, 'title': f'✏️ แก้ไขข้อมูล: {product.name}', 'p_type': p_type})


@login_required
def product_delete(request, pk):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_master_products']:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกคลังสินค้าหรือผู้จัดการเท่านั้นที่สามารถลบรายการสินค้าได้")
        return redirect('inventory_dashboard')

    product = get_object_or_404(Product, pk=pk)
    p_type = product.product_type
    product_name = product.name
    product.delete()
    messages.success(request, f"🗑️ ลบข้อมูล '{product_name}' เรียบร้อยแล้ว")
    return redirect(f"{reverse('product_list')}?type={p_type}")


# ==========================================
# 3. AJAX Adders
# ==========================================
@login_required
def ajax_add_category(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            obj, _ = Category.objects.get_or_create(name=data.get('name'))
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    return JsonResponse({'success': False})


@login_required
def ajax_add_rm_category(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            obj, _ = RawMaterialCategory.objects.get_or_create(name=data.get('name'))
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    return JsonResponse({'success': False})


@login_required
def ajax_add_sub_category(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            obj, _ = SubCategory.objects.get_or_create(name=data.get('name'))
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    return JsonResponse({'success': False})


@login_required
def ajax_add_supplier(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            obj, _ = Supplier.objects.get_or_create(
                name=data.get('name'),
                defaults={
                    'tax_id': data.get('tax_id', ''),
                    'contact_name': data.get('contact_name', ''),
                    'phone': data.get('phone', ''),
                    'email': data.get('email', ''),
                    'address': data.get('address', ''),
                    'credit_term': data.get('credit_term') or 0
                }
            )
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    return JsonResponse({'success': False, 'error': 'Invalid request'})


# ==========================================
# 🔐 4. Import & Tools
# ==========================================
@login_required
def inventory_tools(request):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_master_products']:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกคลังสินค้าเท่านั้นที่สามารถใช้เครื่องมือนำเข้าข้อมูลได้")
        return redirect('inventory_dashboard')
    return render(request, 'inventory/inventory_tools.html', {**role_ctx, 'title': '🛠 เครื่องมือจัดการคลังสินค้า'})


@login_required
def import_product_images(request):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_master_products']:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกคลังสินค้าเท่านั้นที่สามารถนำเข้ารูปภาพจำนวนมากได้")
        return redirect('inventory_dashboard')

    if request.method == 'POST':
        excel_file = request.FILES.get('excel_file')
        image_files = request.FILES.getlist('image_files')
        if not excel_file or not image_files:
            messages.error(request, "❌ กรุณาแนบไฟล์ให้ครบถ้วน")
            return redirect('import_product_images')
        try:
            df = pd.read_excel(excel_file)
            uploaded_images = {img.name: img for img in image_files}
            success = 0
            with transaction.atomic():
                for _, row in df.iterrows():
                    product = Product.objects.filter(code=str(row['SKU']).strip()).first()
                    if product and str(row['Filename']).strip() in uploaded_images:
                        product.image = uploaded_images[str(row['Filename']).strip()]
                        product.save()
                        success += 1
            messages.success(request, f"✅ อัปโหลดสำเร็จ {success} รายการ")
        except Exception as e:
            messages.error(request, f"❌ Error: {e}")
        return redirect('inventory_tools')
    return render(request, 'inventory/import_images.html', role_ctx)


@login_required
def import_rm_excel(request):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_master_products']:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกคลังสินค้าเท่านั้นที่สามารถนำเข้าข้อมูล Excel ได้")
        return redirect('inventory_dashboard')

    if request.method == 'POST' and request.FILES.get('excel_file'):
        try:
            df = pd.read_excel(request.FILES['excel_file'])
            with transaction.atomic():
                for _, row in df.iterrows():
                    main_cat_name = str(row['Main_Category']).strip() if 'Main_Category' in row and pd.notna(row['Main_Category']) else None
                    rm_cat_name = str(row['RM_Category']).strip() if 'RM_Category' in row and pd.notna(row['RM_Category']) else None
                    sub_cat_name = str(row['Sub_Category']).strip() if 'Sub_Category' in row and pd.notna(row['Sub_Category']) else None
                    sup_name = str(row['Supplier']).strip() if 'Supplier' in row and pd.notna(row['Supplier']) else None

                    main_cat = Category.objects.get_or_create(name=main_cat_name)[0] if main_cat_name and main_cat_name != 'nan' else None
                    rm_cat = RawMaterialCategory.objects.get_or_create(name=rm_cat_name)[0] if rm_cat_name and rm_cat_name != 'nan' else None
                    sub_cat = SubCategory.objects.get_or_create(name=sub_cat_name)[0] if sub_cat_name and sub_cat_name != 'nan' else None
                    sup = Supplier.objects.get_or_create(name=sup_name)[0] if sup_name and sup_name != 'nan' else None

                    Product.objects.update_or_create(
                        code=str(row['Code']).strip(),
                        defaults={
                            'name': str(row['Name']).strip(),
                            'cost_price': row['Cost_Price'] if pd.notna(row['Cost_Price']) else 0,
                            'min_level': row['Min_Level'] if pd.notna(row['Min_Level']) else 0,
                            'product_type': 'RM',
                            'category': main_cat,
                            'rm_category': rm_cat,
                            'sub_category': sub_cat,
                            'supplier': sup
                        }
                    )
            messages.success(request, "✅ นำเข้าข้อมูลวัตถุดิบสำเร็จและผูกหมวดหมู่ครบถ้วน!")
            return redirect(f"{reverse('product_list')}?type=RM")
        except Exception as e:
            messages.error(request, f"❌ Error: {e}")
    return render(request, 'inventory/import_rm.html', role_ctx)


# ==========================================
# 🔐 5. ปรับปรุงสต็อกพิเศษ (Manual GR / GI)
# ==========================================
@login_required
def stock_in(request):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_inventory']:
        messages.error(request, "❌ การเปิดใบรับสินค้าพิเศษ (ไม่อ้างอิงใบสั่งซื้อ PO) สงวนสิทธิ์เฉพาะหัวหน้าแผนกคลังสินค้าเท่านั้น")
        return redirect('inventory_dashboard')

    if request.method == 'POST':
        form = StockInForm(request.POST)
        if form.is_valid():
            move = form.save(commit=False)
            doc = InventoryDoc(
                doc_type='GR',
                reference=form.cleaned_data['doc_reference'],
                description=form.cleaned_data['doc_note'],
                created_by=request.user
            )
            doc._doc_category = move.product.product_type
            doc.save()

            move.doc = doc
            move.movement_type = 'IN'
            move.created_by = request.user
            move.save()
            messages.success(request, f"✅ เปิดใบรับพิเศษ {doc.doc_no} สำเร็จ!")
            return redirect('inventory_dashboard')
    else:
        form = StockInForm()
    return render(request, 'inventory/stock_form.html', {
        **role_ctx, 'form': form, 'title': '📥 เปิดใบรับสินค้าพิเศษ (Manual GR)',
        'btn_color': 'success', 'btn_icon': 'fa-download'
    })


@login_required
def stock_out(request):
    role_ctx = get_inventory_role_flags(request.user)
    if not role_ctx['can_manage_inventory']:
        messages.error(request, "❌ การเปิดใบเบิกสินค้าพิเศษ (ไม่อ้างอิงใบสั่งผลิต JOB) สงวนสิทธิ์เฉพาะหัวหน้าแผนกคลังสินค้าเท่านั้น")
        return redirect('inventory_dashboard')

    if request.method == 'POST':
        form = StockOutForm(request.POST)
        if form.is_valid():
            move = form.save(commit=False)
            if move.product.stock_qty >= move.quantity:
                doc = InventoryDoc(
                    doc_type='GI',
                    reference=form.cleaned_data['doc_reference'],
                    description=form.cleaned_data['doc_note'],
                    created_by=request.user
                )
                doc._doc_category = move.product.product_type
                doc.save()

                move.doc = doc
                move.movement_type = 'OUT'
                move.created_by = request.user
                move.save()
                messages.warning(request, f"📤 เปิดใบเบิกพิเศษ {doc.doc_no} สำเร็จ!")
                return redirect('inventory_dashboard')
            else:
                messages.error(request, f"❌ สต็อกไม่พอ! คงเหลือเพียง {move.product.stock_qty} ชิ้น")
    else:
        form = StockOutForm()
    return render(request, 'inventory/stock_form.html', {
        **role_ctx, 'form': form, 'title': '📦 เปิดใบเบิกสินค้าพิเศษ (Manual GI)',
        'btn_color': 'warning', 'btn_icon': 'fa-upload'
    })


@login_required
def print_barcode(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    return render(request, 'inventory/barcode_print.html', {
        'product': product, 'barcode_val': product.barcode or product.code, 'sticker_range': range(30)
    })


@login_required
def print_document(request, doc_no):
    doc = get_object_or_404(InventoryDoc, doc_no=doc_no)
    company = CompanyInfo.objects.first()
    return render(request, 'inventory/doc_print.html', {'doc': doc, 'company': company})


# ==========================================
# 📦 6. ระบบตรวจรับสินค้าจากใบสั่งซื้อ PO & ต่างประเทศ PQ
# ==========================================
@login_required
def po_receive_list(request):
    role_ctx = get_inventory_role_flags(request.user)
    pending_pos = PurchaseOrder.objects.select_related('supplier', 'buyer').filter(
        status='APPROVED', receipt_status__in=['PENDING', 'PARTIAL']
    ).order_by('expected_date', '-id')
    return render(request, 'inventory/po_receive_list.html', {**role_ctx, 'pos': pending_pos})


@login_required
@transaction.atomic
def po_receive_process(request, po_id):
    role_ctx = get_inventory_role_flags(request.user)
    po = get_object_or_404(PurchaseOrder, id=po_id, status='APPROVED')
    if request.method == 'POST':
        reference_doc = (request.POST.get('reference_doc') or request.POST.get('doc_reference') or f"รับตาม PO {po.code}").strip()
        note = (request.POST.get('note') or request.POST.get('doc_note') or '').strip()
        if not note:
            note = f"รับวัตถุดิบเข้าคลัง จากใบสั่งซื้อเลขที่ {po.code}"

        items_to_receive = []
        has_error = False
        for item in po.items.select_related('product').all():
            input_name = f"qty_{item.id}"
            receive_val = request.POST.get(input_name, '0')
            try:
                receive_qty = Decimal(str(receive_val).replace(',', ''))
            except (ValueError, InvalidOperation):
                receive_qty = Decimal('0')

            if receive_qty > 0:
                remaining = Decimal(str(item.quantity)) - Decimal(str(item.received_qty))
                if receive_qty > remaining:
                    messages.error(request, f"❌ รับของเกินจำนวนสั่งซื้อ! {item.product.name} (ค้างรับไม่เกิน {remaining})")
                    has_error = True
                    break
                items_to_receive.append({'item_obj': item, 'receive_qty': receive_qty})

        if not has_error and not items_to_receive:
            messages.warning(request, "⚠️ กรุณาระบุจำนวนสินค้าที่รับเข้าครั้งนี้มากกว่า 0 อย่างน้อย 1 รายการครับ")
            return redirect('po_receive_process', po_id=po.id)

        if not has_error and items_to_receive:
            slip_file = request.FILES.get('slip_image')
            doc = InventoryDoc(
                doc_type='GR',
                po_reference=po,
                reference=reference_doc,
                description=note,
                created_by=request.user,
                slip_image=slip_file
            )
            doc._doc_category = items_to_receive[0]['item_obj'].product.product_type
            doc.save()

            for data in items_to_receive:
                item = data['item_obj']
                qty = data['receive_qty']
                StockMovement.objects.create(doc=doc, product=item.product, quantity=qty, movement_type='IN', created_by=request.user)
                item.received_qty = Decimal(str(item.received_qty)) + qty
                item.save()

            po.refresh_from_db()
            all_completed = True
            any_received = False
            for item in po.items.all():
                if Decimal(str(item.received_qty)) > 0:
                    any_received = True
                if Decimal(str(item.received_qty)) < Decimal(str(item.quantity)):
                    all_completed = False

            if all_completed:
                po.receipt_status = 'COMPLETED'
            elif any_received:
                po.receipt_status = 'PARTIAL'
            po.save()

            if po.ppo_ref:
                try:
                    ppo = PurchasePreparation.objects.filter(code=po.ppo_ref).first()
                    if ppo:
                        related_jobs = ppo.production_orders.prefetch_related('materials__raw_material').filter(
                            status='WAITING_MATERIALS', is_closed=False
                        )
                        for job in related_jobs:
                            job_mats = list(job.materials.all())
                            if not job_mats:
                                continue
                            is_ready = True
                            for mat_item in job_mats:
                                mat_item.raw_material.refresh_from_db()
                                req_qty = Decimal(str(mat_item.quantity))
                                stock = max(Decimal('0'), Decimal(str(mat_item.raw_material.stock_qty or '0')))
                                if stock < req_qty:
                                    is_ready = False
                                    break
                            if is_ready:
                                job.status = 'WAITING_INVENTORY'
                                job.is_materials_ordered = True
                                job.save(update_fields=['status', 'is_materials_ordered'])
                except Exception as e:
                    print(f"Error syncing JOB after GR: {e}")

            messages.success(request, f"✅ บันทึกรับของเข้าคลัง (ใบรับ {doc.doc_no} จาก {po.code}) สำเร็จ! ระบบปรับยอดสต็อกและอัปเดตคิวเบิกผลิตเรียบร้อยแล้ว")
            return redirect('inventory_dashboard')

    return render(request, 'inventory/po_receive_form.html', {**role_ctx, 'po': po})


@login_required
def pq_receive_list(request):
    role_ctx = get_inventory_role_flags(request.user)
    pending_pqs = OverseasPO.objects.select_related('supplier').filter(
        status__in=['FULLY_PAID', 'DEPOSITED']
    ).order_by('eta_date', '-id')
    return render(request, 'inventory/pq_receive_list.html', {**role_ctx, 'pos': pending_pqs})


@login_required
@transaction.atomic
def pq_receive_process(request, pq_id):
    role_ctx = get_inventory_role_flags(request.user)
    pq = get_object_or_404(OverseasPO, id=pq_id, status__in=['FULLY_PAID', 'DEPOSITED'])
    if request.method == 'POST':
        reference_doc = request.POST.get('reference_doc', pq.pi_number or pq.po_number)
        note = request.POST.get('note', f'รับสินค้านำเข้าจากต่างประเทศ {pq.po_number}')

        doc = InventoryDoc(
            doc_type='GR',
            reference=reference_doc,
            description=note,
            created_by=request.user
        )
        first_item = pq.overseas_items.filter(product__isnull=False).first()
        if first_item:
            doc._doc_category = first_item.product.product_type
        doc.save()

        for item in pq.overseas_items.select_related('product').all():
            if item.product and item.quantity > 0:
                qty_decimal = Decimal(str(item.quantity))
                StockMovement.objects.create(doc=doc, product=item.product, quantity=qty_decimal, movement_type='IN', created_by=request.user)
        pq.status = 'COMPLETED'
        pq.save()
        messages.success(request, f"✅ รับสินค้านำเข้าจาก {pq.po_number} (ใบรับ {doc.doc_no}) เข้าคลังสำเร็จ!")
        return redirect('inventory_dashboard')
    return render(request, 'inventory/pq_receive_form.html', {**role_ctx, 'po': pq})


# ==========================================
# 🌟 7. ระบบสต็อกการ์ด (Read-Only 100% ไม่แอบเขียนทับยอดสต็อกจริง) & ใบตรวจนับสต็อก
# ==========================================
@login_required
def product_stock_card(request, pk):
    role_ctx = get_inventory_role_flags(request.user)
    product = get_object_or_404(Product, pk=pk)

    is_fg_job = '-JOB' in product.code
    product_job_code = None
    product_job_id = None
    product_qt_code = None
    product_qt_id = None

    if is_fg_job:
        parts = product.code.split('-')
        job_part = next((p for p in parts if p.startswith('JOB')), None)
        if job_part:
            product_job_code = job_part
            job_obj = ProductionOrder.objects.filter(code=product_job_code).select_related('quotation_ref').first()
            if job_obj:
                product_job_id = job_obj.id
                if job_obj.quotation_ref:
                    product_qt_code = job_obj.quotation_ref.code
                    product_qt_id = job_obj.quotation_ref.id

    movements = StockMovement.objects.filter(product=product).select_related('doc', 'created_by').order_by('created_at', 'id')

    history = []
    running_balance = Decimal('0.00')
    from sales.models import Invoice
    import re

    for mov in movements:
        is_in = mov.movement_type in ['IN', 'RETURN']
        is_out = mov.movement_type in ['OUT', 'DISPATCH', 'RESERVE']

        if is_in:
            running_balance += mov.quantity
        elif is_out:
            running_balance -= mov.quantity

        doc_no_display = mov.doc.doc_no if mov.doc else (mov.reference_doc or '-')
        doc_type_display = mov.doc.get_doc_type_display() if mov.doc and hasattr(mov.doc, 'get_doc_type_display') else mov.get_movement_type_display()
        desc_display = mov.note if mov.note else (mov.doc.description if mov.doc else '-')

        if mov.doc and mov.doc.reference:
            ref_display = mov.doc.reference
        elif mov.reference_doc:
            ref_display = mov.reference_doc
        else:
            ref_display = '-'

        po_id_display = None
        if mov.doc and hasattr(mov.doc, 'po_reference') and mov.doc.po_reference:
            po_id_display = mov.doc.po_reference.id

        job_id_display = None
        job_code_display = None
        if ref_display.startswith("เบิกผลิต "):
            job_code = ref_display.replace("เบิกผลิต ", "").strip()
            job_obj = ProductionOrder.objects.filter(code=job_code).first()
            if job_obj:
                job_id_display = job_obj.id
                job_code_display = job_code

        invoice_code_display = None
        invoice_id_display = None
        if ref_display.startswith("DLN-"):
            invoice_code_display = ref_display
        elif "DLN-" in desc_display:
            match = re.search(r'(DLN-\d{4}-\d{3})', desc_display)
            if match:
                invoice_code_display = match.group(1)

        if invoice_code_display:
            inv_obj = Invoice.objects.filter(code=invoice_code_display).first()
            if inv_obj:
                invoice_id_display = inv_obj.id

        history.append({
            'date': mov.created_at,
            'doc_no': doc_no_display,
            'doc_type': doc_type_display,
            'description': desc_display,
            'reference': ref_display,
            'po_id': po_id_display,
            'job_id': job_id_display,
            'job_code': job_code_display,
            'invoice_code': invoice_code_display,
            'invoice_id': invoice_id_display,
            'in_qty': mov.quantity if is_in else None,
            'out_qty': mov.quantity if is_out else None,
            'balance': running_balance,
            'user': mov.created_by.first_name if mov.created_by else 'System',
            'is_fg_job': is_fg_job,
            'product_job_code': product_job_code,
            'product_job_id': product_job_id,
            'product_qt_code': product_qt_code,
            'product_qt_id': product_qt_id,
        })

    history.reverse()

    # ✅ หน้าดูสต็อกการ์ดทำหน้าที่แสดงประวัติอย่างเดียว (Read-Only) ไม่ไปเขียนทับ product.stock_qty

    paginator = Paginator(history, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    template_name = 'inventory/stock_card_fg.html' if product.product_type == 'FG' else 'inventory/stock_card_rm.html'
    return render(request, template_name, {
        **role_ctx,
        'product': product,
        'page_obj': page_obj
    })


@login_required
def print_stock_count_sheet(request):
    p_type = request.GET.get('type', 'FG')
    search_query = request.GET.get('q', '')
    rm_category_id = request.GET.get('rm_category', '')
    fg_category_id = request.GET.get('fg_category', '')
    stock_status = request.GET.get('stock_status', '')

    products = Product.objects.filter(is_active=True, product_type=p_type).order_by('code')

    if search_query:
        products = products.filter(Q(code__icontains=search_query) | Q(name__icontains=search_query) | Q(category__name__icontains=search_query))
    if rm_category_id:
        products = products.filter(rm_category_id=rm_category_id)
    if fg_category_id:
        products = products.filter(category_id=fg_category_id)
    if stock_status == 'in_stock':
        products = products.filter(stock_qty__gt=0)
    elif stock_status == 'out_of_stock':
        products = products.filter(stock_qty__lte=0)
    elif stock_status == 'low_stock':
        products = products.filter(stock_qty__lte=F('min_level'))

    category_name = "ทั้งหมด"
    if rm_category_id:
        try:
            category_name = RawMaterialCategory.objects.get(id=rm_category_id).name
        except Exception:
            pass

    company = CompanyInfo.objects.first()
    title = 'คลังสินค้าสำเร็จรูป (FG)' if p_type == 'FG' else 'คลังวัตถุดิบ (RM)'

    return render(request, 'inventory/stock_count_print.html', {
        'products': products,
        'title': title,
        'p_type': p_type,
        'category_name': category_name,
        'company': company
    })