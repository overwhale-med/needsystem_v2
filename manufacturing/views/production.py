import datetime
from decimal import Decimal
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, F
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse
from django.urls import reverse

from manufacturing.models import (
    ProductionOrder, ProductionOrderMaterial, BOM, Branch, MfgBranch, Salesperson,
    ProductionStatus, ProductionTeam, DeliveryStatus, QCInspectionLog, QCReceiptDoc,
    QCPassedMedia, QCFailedMedia, BlueprintClaim, BlueprintLog, BlueprintClaimSplit,
    BlueprintRequest, BlueprintRequestItem, BlueprintRequestMessage, BlueprintRequestChatRead
)
from hr.models import Employee
from master_data.models import CompanyInfo
from inventory.models import Product, StockMovement
from accounting.models import Expense


# ==========================================
# 🌟 ฟังก์ชันมาตรฐานสากล (Master SKU): รับบ้านสำเร็จรูปเข้าลานจอดที่รหัสสินค้าหลักโดยตรง
# ==========================================
def _receive_completed_fg_into_yard(order, user, note_suffix="ผ่าน QC"):
    """
    มาตรฐานสากล 1 Master SKU:
    1. รับสต็อกเข้าที่รหัสสินค้าแม่ (order.product เช่น SD129, ND169) โดยตรง ไม่สร้างรหัสสินค้า -JOB ใหม่
    2. ป้องกันการกดรับเข้าคลังซ้ำซ้อน (Idempotent Guard จาก QCReceiptDoc)
    3. บันทึกใบรับ QCReceiptDoc และประวัติสต็อกการ์ด StockMovement (IN) อ้างอิงเลข JOB และชื่อลูกค้าชัดเจน
    """
    master_product = order.product

    # ป้องกันการรับเข้าซ้ำหากใบสั่งผลิตนี้เคยออกใบ QCReceiptDoc รับเข้าคลังไปแล้ว
    existing_qc_doc = QCReceiptDoc.objects.filter(production_order=order).first()
    if existing_qc_doc:
        return master_product, existing_qc_doc, False

    qty = Decimal(str(order.quantity or 1))
    cust_info = f" | ลค. {order.customer_name}" if order.customer_name else " | ผลิตเข้าสต็อกพร้อมขาย"

    qc_doc = QCReceiptDoc.objects.create(
        production_order=order,
        product=master_product,
        quantity=qty,
        created_by=user
    )

    before_qty = Decimal(str(master_product.stock_qty or 0))
    StockMovement.objects.create(
        doc=None,
        reference_doc=qc_doc.doc_no,
        note=f"รับเข้าลานจากผลิต {order.code} ({note_suffix}{cust_info})",
        product=master_product,
        quantity=qty,
        movement_type='IN',
        created_by=user
    )

    # ตรวจสอบว่า StockMovement.save() บวก stock_qty ให้แล้วหรือยัง ถ้ายังให้บวกเพิ่มทันที (ไม่บวกเบิ้ล)
    master_product.refresh_from_db()
    if Decimal(str(master_product.stock_qty or 0)) == before_qty:
        master_product.stock_qty = before_qty + qty
        master_product.save(update_fields=['stock_qty'])

    order.status = 'COMPLETED'
    order.finish_date = timezone.now().date()
    order.is_qc_passed = True
    order.save()

    return master_product, qc_doc, True


# ==========================================
# 🌟 รายการใบสั่งผลิต (Production List)
# ==========================================
@login_required
def production_list(request):
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    search_q = request.GET.get('q', '')
    search_salesperson = request.GET.get('salesperson', '')
    search_team = request.GET.get('team', '')
    search_status = request.GET.get('status', '')
    search_branch = request.GET.get('branch', '')

    orders = ProductionOrder.objects.select_related(
        'product', 'quotation_ref', 'salesperson', 'production_team', 'delivery_status', 'transporter', 'branch'
    ).prefetch_related('completed_departments').all().order_by('-id')

    if start_date: orders = orders.filter(start_date__gte=start_date)
    if end_date: orders = orders.filter(start_date__lte=end_date)
    if search_status: orders = orders.filter(status=search_status)
    if search_branch: orders = orders.filter(branch_id=search_branch)
    if search_q: orders = orders.filter(Q(code__icontains=search_q) | Q(customer_name__icontains=search_q) | Q(quotation_ref__code__icontains=search_q))
    if search_salesperson: orders = orders.filter(salesperson_id=search_salesperson)
    if search_team: orders = orders.filter(production_team_id=search_team)

    active_qs = orders.filter(is_closed=False)
    closed_qs = orders.filter(is_closed=True)

    active_page_num = request.GET.get('active_page', 1)
    active_orders = Paginator(active_qs, 10).get_page(active_page_num)

    closed_page_num = request.GET.get('closed_page', 1)
    closed_orders = Paginator(closed_qs, 10).get_page(closed_page_num)

    url_params = request.GET.copy()
    if 'active_page' in url_params: del url_params['active_page']
    if 'closed_page' in url_params: del url_params['closed_page']

    context = {
        'active_orders': active_orders, 'closed_orders': closed_orders,
        'branches': MfgBranch.objects.all().order_by('name'), 'prod_statuses': ProductionStatus.objects.all().order_by('sequence', 'id'),
        'prod_teams': ProductionTeam.objects.all().order_by('name'), 'deliv_statuses': DeliveryStatus.objects.all().order_by('name'),
        'salespersons': Salesperson.objects.all().order_by('name'), 'start_date': start_date, 'end_date': end_date,
        'search_q': search_q, 'search_branch': search_branch, 'search_salesperson': search_salesperson,
        'search_team': search_team, 'search_status': search_status, 'system_status_choices': ProductionOrder.STATUS_CHOICES,
        'filter_string': url_params.urlencode(), 'total_departments_count': ProductionStatus.objects.count(),
    }
    return render(request, 'manufacturing/production_list.html', context)


@login_required
def production_create(request):
    fg_with_bom = [bom.product for bom in BOM.objects.select_related('product').all()]
    if request.method == 'POST':
        product_id = request.POST.get('product')
        if product_id:
            order = ProductionOrder(
                product=get_object_or_404(Product, id=product_id), quantity=1, status='NEW_JOB',
                note=request.POST.get('note', ''), customer_name=request.POST.get('customer_name', ''),
                is_onsite=request.POST.get('is_onsite') == 'on', responsible_person=getattr(request.user, 'employee', None)
            )
            if request.POST.get('start_date'): order.start_date = request.POST.get('start_date')
            if request.POST.get('delivery_date'): order.delivery_date = request.POST.get('delivery_date')
            if request.POST.get('salesperson'): order.salesperson_id = request.POST.get('salesperson')
            order.save()
            messages.success(request, f"✅ สร้างใบสั่งผลิต {order.code} สำเร็จ!")
            return redirect('planner_board')
        else: messages.error(request, "❌ กรุณาเลือกแบบบ้านที่ต้องการผลิต")
    return render(request, 'manufacturing/production_form.html', {
        'fg_with_bom': fg_with_bom, 'branches': Branch.objects.all().order_by('name'),
        'salespersons': Salesperson.objects.select_related('branch').all().order_by('name')
    })


@login_required
def start_production(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if not order.materials.exists():
        messages.warning(request, "⚠️ กรุณาดึงรายการวัตถุดิบ (BOM) ก่อนกดยืนยันแผนการผลิต!")
        return redirect('production_detail', pk=order.pk)
    order.status = 'WAITING_MATERIALS'
    order.save()
    messages.success(request, f"🚀 ยืนยันแผนงาน {order.code} แล้ว! งานถูกส่งไปที่ฝ่ายจัดซื้อ")
    return redirect('production_list')


@login_required
def start_actual_production(request, pk):
    return redirect('production_list')


@login_required
def production_detail(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    return render(request, 'manufacturing/production_detail.html', {
        'order': order, 'materials': order.materials.all(),
        'has_bom': BOM.objects.filter(product=order.product).exists(),
        'raw_materials': Product.objects.filter(product_type='RM', is_active=True).order_by('code')
    })


@login_required
@transaction.atomic
def production_process(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if order.status == 'COMPLETED' or order.is_qc_passed:
        messages.warning(request, "⚠️ รายการนี้ผลิตเสร็จและรับเข้าคลังไปแล้ว!")
        return redirect('production_list')

    allocated_product, qc_doc, created = _receive_completed_fg_into_yard(order, request.user, note_suffix="รับเข้าจากใบสั่งผลิต")
    if created:
        messages.success(request, f"🎉 สำเร็จ! รับ {allocated_product.name} ({order.quantity} หลัง) เข้าลานจอดพร้อมบันทึกสต็อกการ์ดเรียบร้อยแล้ว!")
    else:
        messages.warning(request, f"⚠️ ใบสั่งผลิต {order.code} เคยรับเข้าคลังไปแล้ว ({qc_doc.doc_no})")
    return redirect('production_list')


@login_required
def add_additional_material(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == 'POST':
        product_id = request.POST.get('raw_material')
        try: qty = Decimal(request.POST.get('quantity', '0'))
        except: qty = Decimal('0')
        if product_id and qty > 0:
            rm = get_object_or_404(Product, pk=product_id)
            ProductionOrderMaterial.objects.create(production_order=order, raw_material=rm, quantity=qty, is_additional=True)
            # 🌟 ประทับชื่อผู้ถอดวัสดุเป็นผู้รับผิดชอบอัตโนมัติ (หากยังไม่มีผู้รับผิดชอบ)
            current_emp = getattr(request.user, 'employee', None)
            if not order.blueprint_assignee and current_emp:
                order.blueprint_assignee = current_emp
                order.save(update_fields=['blueprint_assignee'])
            messages.success(request, f"➕ เพิ่มวัตถุดิบส่วนเพิ่ม: {rm.name} จำนวน {qty} ลงในบิลเรียบร้อยแล้ว")
        else: messages.error(request, "❌ กรุณาเลือกวัตถุดิบและใส่จำนวนให้ถูกต้อง")
    return redirect(request.META.get('HTTP_REFERER', 'production_list'))


@login_required
def delete_production_material(request, pk):
    mat = get_object_or_404(ProductionOrderMaterial, pk=pk)
    if mat.production_order.status != 'COMPLETED':
        mat.delete()
        messages.success(request, "🗑️ ลบรายการวัตถุดิบออกจากบิลผลิตเรียบร้อยแล้ว")
    else: messages.error(request, "❌ ไม่สามารถลบได้เนื่องจากใบสั่งผลิตนี้ดำเนินการเสร็จสิ้นแล้ว")
    return redirect(request.META.get('HTTP_REFERER', 'production_list'))


@login_required
def production_print(request, po_id):
    po = get_object_or_404(ProductionOrder, id=po_id)
    return render(request, 'manufacturing/production_print.html', {'po': po, 'bom': BOM.objects.filter(product=po.product).first(), 'company': CompanyInfo.objects.first()})


@login_required
def generate_pos_from_production(request, pk):
    messages.info(request, "ฟังก์ชันนี้กำลังอยู่ระหว่างการพัฒนาเพิ่มเติม")
    return redirect('ppo_prepare')


@login_required
@transaction.atomic
def update_production_board(request, pk):
    if request.method == 'POST':
        order = get_object_or_404(ProductionOrder, pk=pk)
        action = request.POST.get('action')
        redirect_to = request.POST.get('redirect_to')

        if action == 'update_note':
            order.note = request.POST.get('note', '')
            order.save(update_fields=['note'])
            messages.success(request, f"💾 บันทึกหมายเหตุสำหรับ {order.code} เรียบร้อยแล้ว")
            if redirect_to == 'inventory_board':
                return redirect('inventory_dashboard')

        if 'completed_departments' in request.POST:
            order.completed_departments.set(request.POST.getlist('completed_departments'))
        elif action in ['update_progress', 'qc_complete_and_receive']:
            order.completed_departments.clear()

        if 'production_team' in request.POST:
            order.production_team_id = request.POST.get('production_team') or None
        if 'branch' in request.POST:
            order.branch_id = request.POST.get('branch') or None

        if action == 'dispatch' and order.status == 'NEW_JOB':
            order.status = 'WAITING_BLUEPRINT'
            messages.success(request, f"✅ จ่ายงาน {order.code} ไปยัง {order.branch.name if order.branch else 'ไม่ระบุโรงงาน'} เรียบร้อยแล้ว! (สถานะ: ตรวจแบบแปลน)")
        elif action in ['update_progress', 'qc_complete_and_receive']:
            order.qc_paint = request.POST.get('qc_paint') == 'on'
            order.qc_internal = request.POST.get('qc_internal') == 'on'
            order.qc_external = request.POST.get('qc_external') == 'on'
            order.qc_electrical = request.POST.get('qc_electrical') == 'on'
            order.qc_plumbing = request.POST.get('qc_plumbing') == 'on'
            order.qc_aircon = request.POST.get('qc_aircon') == 'on'

            if action == 'qc_complete_and_receive' and order.status != 'COMPLETED':
                order.save()
                alloc_prod, _, created = _receive_completed_fg_into_yard(order, request.user, note_suffix="QC Pass จากกระดานควบคุม")
                if created:
                    messages.success(request, f"🎉 ผ่าน QC และรับ {alloc_prod.name} เข้าลานจอดพร้อมบันทึกสต็อกการ์ดแล้ว!")
            else:
                messages.success(request, f"✅ อัปเดตความคืบหน้า {order.code} เรียบร้อยแล้ว!")

        if request.POST.get('is_closed') == 'on':
            order.is_closed = True
            messages.success(request, f"✅ ปิดจ๊อบ {order.code} อย่างสมบูรณ์แล้ว! (ย้ายไปแท็บประวัติ)")
        elif action in ['update_progress', 'qc_complete_and_receive'] and request.POST.get('is_closed') != 'on' and order.status != 'COMPLETED':
            order.is_closed = False
        order.save()
    return redirect(request.META.get('HTTP_REFERER', 'production_list'))


# ==========================================
# 🌟 ระบบ QC (Quality Control)
# ==========================================
@login_required
def submit_to_qc(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if order.status in ['IN_PROGRESS', 'REWORK']:
        order.status = 'WAITING_QC'
        order.save(update_fields=['status'])
        messages.success(request, f"✅ ส่งงาน {order.code} ให้แผนก QC ตรวจสอบเรียบร้อยแล้ว!")
    return redirect('production_head_board')


@login_required
@transaction.atomic
def process_qc(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == 'POST':
        action = request.POST.get('action')
        order.qc_paint = request.POST.get('qc_paint') == 'on'
        order.qc_internal = request.POST.get('qc_internal') == 'on'
        order.qc_external = request.POST.get('qc_external') == 'on'
        order.qc_electrical = request.POST.get('qc_electrical') == 'on'
        order.qc_plumbing = request.POST.get('qc_plumbing') == 'on'
        order.qc_aircon = request.POST.get('qc_aircon') == 'on'

        if action == 'save_progress':
            comments = request.POST.get('comments', '')
            for f in request.FILES.getlist('passed_media'):
                QCPassedMedia.objects.create(production_order=order, uploaded_by=getattr(request.user, 'employee', None), file=f)
            failed_files = request.FILES.getlist('failed_media')
            if failed_files or comments:
                log, created = QCInspectionLog.objects.get_or_create(
                    production_order=order,
                    round_number=order.rework_count + 1,
                    defaults={'inspector': getattr(request.user, 'employee', None), 'status': 'FAILED', 'comments': comments}
                )
                if not created and comments:
                    log.comments = comments
                    log.save()
                for f in failed_files:
                    QCFailedMedia.objects.create(qc_log=log, file=f)
            order.save()
            messages.success(request, f"💾 บันทึกความคืบหน้าและรูปภาพสำหรับ {order.code} ลงฐานข้อมูลเรียบร้อยแล้ว!")

        elif action == 'pass':
            if order.status == 'COMPLETED' or order.is_qc_passed:
                messages.warning(request, f"⚠️ ใบงาน {order.code} ผ่านการตรวจ QC และรับเข้าคลังไปแล้วก่อนหน้านี้")
                return redirect('qc_board')

            order.save()
            allocated_product, _, created = _receive_completed_fg_into_yard(order, request.user, note_suffix="ผ่าน QC")
            if created:
                QCInspectionLog.objects.create(
                    production_order=order,
                    round_number=order.rework_count + 1,
                    inspector=getattr(request.user, 'employee', None),
                    status='PASSED',
                    comments="ผ่านการตรวจสอบเรียบร้อย"
                )
                for f in request.FILES.getlist('passed_media'):
                    QCPassedMedia.objects.create(production_order=order, uploaded_by=getattr(request.user, 'employee', None), file=f)
                messages.success(request, f"🎉 ตรวจผ่านเรียบร้อย! รับ {allocated_product.name} เข้าลานจอดพร้อมบันทึกสต็อกการ์ดและคลังภาพสำเร็จ")

        elif action == 'fail':
            comments = request.POST.get('comments', '')
            order.rework_count += 1
            order.status = 'REWORK'
            log, _ = QCInspectionLog.objects.get_or_create(
                production_order=order,
                round_number=order.rework_count,
                defaults={'inspector': getattr(request.user, 'employee', None), 'status': 'FAILED', 'comments': comments}
            )
            log.comments = comments
            log.inspector = getattr(request.user, 'employee', None)
            if 'defect_image_1' in request.FILES:
                log.defect_image_1 = request.FILES['defect_image_1']
            if 'defect_image_2' in request.FILES:
                log.defect_image_2 = request.FILES['defect_image_2']
            log.save()
            for f in request.FILES.getlist('failed_media'):
                QCFailedMedia.objects.create(qc_log=log, file=f)
            order.save()
            messages.warning(request, f"🚨 ตีกลับงาน {order.code} ให้ช่างแก้ไขเรียบร้อย พร้อมแนบรูป/คลิปตำหนิ (รอบที่ {order.rework_count})")

    return redirect('qc_board')


# ==========================================
# 🌟 ศูนย์ตรวจสอบแบบแปลน (Blueprint Hub)
# ==========================================
@login_required
def blueprint_hub(request):
    current_emp = getattr(request.user, 'employee', None)
    date_range = request.GET.get('date_range', '')
    start_date, end_date = '', ''
    if date_range:
        parts = date_range.split(' - ')
        if len(parts) == 2:
            try:
                d1, m1, y1 = parts[0].strip().split('/')
                start_date = f"{y1}-{m1}-{d1}"
                d2, m2, y2 = parts[1].strip().split('/')
                end_date = f"{y2}-{m2}-{d2}"
            except: pass

    q_job = request.GET.get('q_job', '')
    q_customer = request.GET.get('q_customer', '')
    search_sp = request.GET.get('salesperson', '')
    claim_status = request.GET.get('claim_status', '')

    pending_jobs = ProductionOrder.objects.select_related('product', 'salesperson', 'salesperson__branch').filter(status__in=['WAITING_BLUEPRINT', 'PLANNED'], is_closed=False).order_by('start_date')
    history_jobs = ProductionOrder.objects.select_related('product', 'salesperson', 'salesperson__branch', 'blueprint_approved_by', 'blueprint_claim').filter(blueprint_approved_at__isnull=False)

    if start_date: history_jobs = history_jobs.filter(blueprint_approved_at__date__gte=start_date)
    if end_date: history_jobs = history_jobs.filter(blueprint_approved_at__date__lte=end_date)
    if q_job: history_jobs = history_jobs.filter(code__icontains=q_job)
    if q_customer: history_jobs = history_jobs.filter(customer_name__icontains=q_customer)
    if search_sp: history_jobs = history_jobs.filter(salesperson_id=search_sp)
    if claim_status == 'UNCLAIMED': history_jobs = history_jobs.filter(blueprint_claim__isnull=True)
    elif claim_status in ['PENDING', 'PAID', 'REJECTED']: history_jobs = history_jobs.filter(blueprint_claim__status=claim_status)

    history_jobs = history_jobs.order_by('-blueprint_approved_at')[:100]
    claimable_jobs = ProductionOrder.objects.select_related('salesperson', 'quotation_ref', 'quotation_ref__invoice').filter(blueprint_approved_by=current_emp, blueprint_claim__isnull=True, quotation_ref__invoice__isnull=False).order_by('blueprint_approved_at')
    waiting_invoice_jobs = ProductionOrder.objects.select_related('salesperson', 'quotation_ref').filter(blueprint_approved_by=current_emp, blueprint_claim__isnull=True, quotation_ref__invoice__isnull=True).order_by('blueprint_approved_at')

    return render(request, 'manufacturing/blueprint_hub.html', {
        'pending_jobs': pending_jobs, 'history_jobs': history_jobs, 'claimable_jobs': claimable_jobs,
        'waiting_invoice_jobs': waiting_invoice_jobs, 'claims': BlueprintClaim.objects.filter(employee=current_emp).order_by('-created_at'),
        'salespersons': Salesperson.objects.select_related('branch').all().order_by('name'), 'date_range': date_range,
        'q_job': q_job, 'q_customer': q_customer, 'search_sp': search_sp, 'claim_status': claim_status,
    })


@login_required
def blueprint_workspace(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = 'Supervisor_Team' in user_groups and ('Blueprint_Team' in user_groups or 'Blueprint' in user_groups)

    return render(request, 'manufacturing/blueprint_workspace.html', {
        'order': order,
        'materials': order.materials.select_related('raw_material').all(),
        'has_bom': BOM.objects.filter(product=order.product).exists(),
        'raw_materials': Product.objects.filter(product_type='RM', is_active=True).order_by('code'),
        'logs': order.blueprint_logs.select_related('employee').all(),
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
    })


@login_required
def blueprint_submit_review(request, pk):
    """พนักงานเขียนแบบอัปโหลดแบบ + ถอด BOM เสร็จ กดส่งให้หัวหน้าตรวจ"""
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == 'POST':
        if not order.materials.exists():
            messages.warning(request, "⚠️ กรุณาดึงสูตรมาตรฐานหรือเพิ่มรายการวัตถุดิบ (BOM) เบื้องต้นก่อนส่งตรวจ")
            return redirect('blueprint_workspace', pk=pk)

        current_emp = getattr(request.user, 'employee', None)
        staff_note = request.POST.get('staff_note', '').strip()
        # 🌟 บันทึกผู้ส่งตรวจเป็นผู้รับผิดชอบทันที (หากยังไม่มีผู้รับผิดชอบ)
        if not order.blueprint_assignee and current_emp:
            order.blueprint_assignee = current_emp
        order.status = 'PLANNED'
        order.save()

        action_msg = "ส่งแบบแปลนและรายการถอดวัสดุ (BOM) ให้หัวหน้าแผนกตรวจสอบ"
        if staff_note:
            action_msg += f" (หมายเหตุ: {staff_note})"
        BlueprintLog.objects.create(
            production_order=order,
            action=action_msg,
            employee=current_emp
        )
        messages.success(request, f"📤 ส่งแบบแปลนและ BOM ของ {order.code} ให้หัวหน้าแผนกตรวจสอบเรียบร้อยแล้ว!")
        return redirect('blueprint_dashboard')
    return redirect('blueprint_workspace', pk=pk)


@login_required
def blueprint_approve(request, pk):
    """หัวหน้าแผนกตรวจสอบแบบแปลนและ BOM ผ่านแล้ว อนุมัติส่งต่อจัดซื้อ/คลัง"""
    order = get_object_or_404(ProductionOrder, pk=pk)
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_authorized = (
        request.user.is_superuser
        or 'Manager_Team' in user_groups
        or 'Executive' in user_groups
        or ('Supervisor_Team' in user_groups and ('Blueprint_Team' in user_groups or 'Blueprint' in user_groups))
    )
    if not is_authorized:
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกแบบแปลนหรือผู้จัดการเท่านั้นที่สามารถอนุมัติส่งต่อฝ่ายผลิตได้")
        return redirect('blueprint_workspace', pk=pk)

    if request.method == 'POST':
        if not order.materials.exists():
            messages.warning(request, "⚠️ กรุณาตรวจสอบให้มีรายการวัตถุดิบ (BOM) ก่อนกดอนุมัติ")
            return redirect('blueprint_workspace', pk=pk)

        current_emp = getattr(request.user, 'employee', None)
        # 🌟 หากหัวหน้าเข้ามาตรวจแบบมาตรฐาน/ถอด BOM และอนุมัติเองโดยไม่ได้จ่ายให้ลูกทีม ให้บันทึกชื่อหัวหน้าเป็นผู้รับผิดชอบทันที
        if not order.blueprint_assignee and current_emp:
            order.blueprint_assignee = current_emp

        order.status = 'WAITING_MATERIALS'
        order.blueprint_approved_by = current_emp
        order.blueprint_approved_at = timezone.now()
        order.save()

        # 🌟 ซ่อมข้อมูลใบงานเก่าที่เคยอนุมัติไปแล้วแต่ blueprint_assignee ยังว่างอยู่ ให้มีชื่อครบในฐานข้อมูลจริงด้วย
        ProductionOrder.objects.filter(
            blueprint_assignee__isnull=True,
            blueprint_approved_by__isnull=False
        ).update(blueprint_assignee=F('blueprint_approved_by'))

        BlueprintLog.objects.create(
            production_order=order,
            action="หัวหน้าอนุมัติแบบแปลนและโครงสร้างวัตถุดิบ (BOM) ส่งต่อฝ่ายจัดซื้อ/คลังสินค้า",
            employee=current_emp
        )
        messages.success(request, f"✅ อนุมัติ JOB {order.code} เรียบร้อย! งานถูกส่งต่อไปยังแผนกจัดซื้อและคลังสินค้าแล้ว")
        return redirect(reverse('blueprint_dashboard') + '#history')
    return redirect('blueprint_workspace', pk=pk)


@login_required
def blueprint_reject(request, pk):
    """หัวหน้าแผนกตีกลับแบบแปลน/BOM ให้พนักงานแก้ไข"""
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == 'POST':
        reject_reason = request.POST.get('reject_reason', '').strip() or 'กรุณาตรวจสอบและแก้ไขแบบแปลน/รายการ BOM อีกครั้ง'
        order.status = 'WAITING_BLUEPRINT'
        order.save()
        BlueprintLog.objects.create(
            production_order=order,
            action=f"ตีกลับให้แก้ไขแบบ/BOM: {reject_reason}",
            employee=getattr(request.user, 'employee', None)
        )
        messages.warning(request, f"↩️ ตีกลับ JOB {order.code} ให้ทีมเขียนแบบแก้ไขเรียบร้อยแล้ว")
        return redirect('blueprint_dashboard')
    return redirect('blueprint_workspace', pk=pk)


@login_required
def upload_blueprint(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == 'POST' and 'blueprint_file' in request.FILES:
        current_emp = getattr(request.user, 'employee', None)
        # 🌟 บันทึกผู้อัปโหลดไฟล์แบบเป็นผู้รับผิดชอบทันที (หากยังไม่มีผู้รับผิดชอบ)
        if not order.blueprint_assignee and current_emp:
            order.blueprint_assignee = current_emp
        order.blueprint_file = request.FILES['blueprint_file']
        order.save()
        BlueprintLog.objects.create(
            production_order=order,
            action=f"อัปโหลดไฟล์แบบแปลนใหม่ ({order.blueprint_file.name.split('/')[-1]})",
            employee=current_emp
        )
        messages.success(request, f"📎 อัปโหลดไฟล์แบบแปลนสำหรับ {order.code} เรียบร้อยแล้ว")
    referer = request.META.get('HTTP_REFERER')
    return redirect(referer) if referer else redirect('blueprint_workspace', pk=order.pk)


@login_required
def blueprint_viewer(request, pk):
    return render(request, 'manufacturing/blueprint_viewer.html', {'order': get_object_or_404(ProductionOrder, pk=pk)})


@login_required
@transaction.atomic
def blueprint_create_claim(request):
    if request.method == 'POST':
        job_ids = request.POST.getlist('job_ids')
        current_emp = getattr(request.user, 'employee', None)
        if job_ids and current_emp:
            group = current_emp.sales_group
            if not group or group.flat_rate_amount <= 0:
                messages.error(request, "❌ ไม่สามารถตั้งเบิกได้: คุณยังไม่มีสังกัดทีม หรือ ทีมยังไม่ได้ตั้งค่า 'ค่าตอบแทนเหมาจ่าย'")
                return redirect(reverse('blueprint_dashboard') + '#claim')

            jobs = ProductionOrder.objects.filter(id__in=job_ids, blueprint_approved_by=current_emp, blueprint_claim__isnull=True)
            if jobs.exists():
                rate_per_job = Decimal(str(group.flat_rate_amount))
                total_amount = Decimal(str(jobs.count())) * rate_per_job
                claim = BlueprintClaim.objects.create(employee=current_emp, total_jobs=jobs.count(), total_amount=total_amount)
                jobs.update(blueprint_claim=claim)

                members = group.members.all()
                l1_count, l2_count = members.filter(group_role='LEVEL1').count() or 1, members.filter(group_role='LEVEL2').count() or 1

                for member in members:
                    share_pct = Decimal('0')
                    if member.group_role == 'LEADER': share_pct = Decimal(str(group.share_leader))
                    elif member.group_role == 'LEVEL1': share_pct = Decimal(str(group.share_level1)) / Decimal(str(l1_count))
                    elif member.group_role == 'LEVEL2': share_pct = Decimal(str(group.share_level2)) / Decimal(str(l2_count))

                    if share_pct > 0:
                        BlueprintClaimSplit.objects.create(claim=claim, employee=member, role_name=member.get_group_role_display(), percentage=share_pct, amount=(total_amount * share_pct) / Decimal('100'))
                messages.success(request, f"💰 สร้างใบตั้งเบิก {claim.code} สำเร็จ! และระบบกระจายยอดเงินให้ลูกทีมอัตโนมัติเรียบร้อยค่ะ")
            else: messages.error(request, "❌ ไม่พบงานที่สามารถตั้งเบิกได้ หรือมีการเบิกไปแล้ว")
        else: messages.warning(request, "⚠️ กรุณาเลือกงานอย่างน้อย 1 รายการ")
    return redirect(reverse('blueprint_dashboard') + '#claim')


@login_required
def print_blueprint_claim(request, pk):
    claim = get_object_or_404(BlueprintClaim, pk=pk)
    splits = claim.splits.all()
    total_split_amount = sum([s.amount for s in splits]) if splits else Decimal('0')
    total_split_percent = sum([s.percentage for s in splits]) if splits else Decimal('0')

    from .logistics import get_thai_baht_text

    return render(request, 'manufacturing/print_blueprint_claim.html', {
        'claim': claim, 'jobs': claim.production_orders.all(), 'company': CompanyInfo.objects.first(),
        'amount_text': get_thai_baht_text(claim.total_amount),
        'fund_amount': claim.total_amount - total_split_amount, 'fund_percentage': Decimal('100') - total_split_percent,
    })


@login_required
@transaction.atomic
def pay_blueprint_claim(request, claim_id):
    claim = get_object_or_404(BlueprintClaim, pk=claim_id)
    if request.method == 'POST' and claim.status == 'PENDING':
        claim.status = 'PAID'
        claim.paid_at = timezone.now()
        claim.save()
        emp_name = claim.employee.first_name if claim.employee else 'ไม่ระบุ'
        Expense.objects.create(title=f"จ่ายค่าแบบแปลน/ทีมช่าง (ใบเบิก: {claim.code}) - {emp_name}", amount=claim.total_amount, date=timezone.now().date())
        messages.success(request, f"✅ ทำจ่ายเงินใบเบิก {claim.code} จำนวน ฿{claim.total_amount:,.2f} สำเร็จ! และระบบบันทึกลงบัญชีรายจ่ายให้อัตโนมัติแล้วค่ะ")
    referer = request.META.get('HTTP_REFERER')
    return redirect(referer) if referer else redirect('blueprint_dashboard')


# ==========================================
# 🌟 ระบบหัวหน้าจ่ายงานรายบุคคล & จัดการคำขอออกแบบก่อนมัดจำ (BPR)
# ==========================================
def _is_blueprint_leader(user):
    user_groups = list(user.groups.values_list('name', flat=True))
    return (
        user.is_superuser
        or 'Manager_Team' in user_groups
        or 'Executive' in user_groups
        or ('Supervisor_Team' in user_groups and ('Blueprint_Team' in user_groups or 'Blueprint' in user_groups))
    )


@login_required
def assign_job_blueprint(request, pk):
    """หัวหน้าแผนกมอบหมายงานตรวจ/แก้แบบของใบสั่งผลิตจริง (JOB) ให้ลูกน้องรายคน"""
    if not _is_blueprint_leader(request.user):
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกแบบแปลนหรือผู้บริหารเท่านั้นที่สามารถจ่ายงานได้")
        return redirect('blueprint_dashboard')

    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == 'POST':
        emp_id = request.POST.get('assignee_id')
        if emp_id:
            assignee = get_object_or_404(Employee, pk=emp_id)
            order.blueprint_assignee = assignee
            order.save()
            BlueprintLog.objects.create(
                production_order=order,
                action=f"หัวหน้ามอบหมายงานเขียนแบบ/ถอด BOM ให้ {assignee.first_name} {assignee.last_name}",
                employee=getattr(request.user, 'employee', None)
            )
            messages.success(request, f"👉 มอบหมายงาน {order.code} ให้ {assignee.first_name} เรียบร้อยแล้ว!")
        else:
            messages.warning(request, "⚠️ กรุณาเลือกชื่อลูกน้องที่ต้องการมอบหมายงาน")
    return redirect(reverse('blueprint_dashboard') + '#inbox')


@login_required
def assign_blueprint_request(request, req_id):
    """หัวหน้าแผนกมอบหมายคำขอออกแบบก่อนมัดจำ (BPR) จากเซลส์ให้ลูกน้องรายคน"""
    if not _is_blueprint_leader(request.user):
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกแบบแปลนหรือผู้บริหารเท่านั้นที่สามารถจ่ายงานได้")
        return redirect('blueprint_dashboard')

    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST':
        emp_id = request.POST.get('assignee_id')
        if emp_id:
            assignee = get_object_or_404(Employee, pk=emp_id)
            bp_req.assigned_to = assignee
            bp_req.assigned_at = timezone.now()
            if bp_req.status == 'PENDING_ASSIGN':
                bp_req.status = 'IN_DESIGN'
            bp_req.save()
            messages.success(request, f"👉 จ่ายงานคำขอ {bp_req.code} ให้ {assignee.first_name} ดำเนินการเรียบร้อยแล้ว!")
        else:
            messages.warning(request, "⚠️ กรุณาเลือกชื่อลูกน้องที่ต้องการมอบหมายงาน")
    return redirect(reverse('blueprint_dashboard') + '#inbox')


@login_required
def blueprint_request_workspace(request, req_id):
    """พื้นที่ทำงานสำหรับคำขอออกแบบ/ปรับแก้แบบแปลน & ถอด BOM ก่อนมัดจำ (BPR)"""
    bp_req = get_object_or_404(
        BlueprintRequest.objects.select_related('quotation', 'product', 'requested_by', 'assigned_to', 'approved_by'),
        pk=req_id
    )
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = 'Supervisor_Team' in user_groups and ('Blueprint_Team' in user_groups or 'Blueprint' in user_groups)

    items = list(bp_req.bom_items.select_related('raw_material').all())
    total_rm_cost = Decimal('0.00')
    for item in items:
        unit_cost = item.raw_material.cost_price or Decimal('0.00')
        item.line_cost = Decimal(str(item.quantity)) * unit_cost
        total_rm_cost += item.line_cost

    has_bom = BOM.objects.filter(product=bp_req.product).exists() if bp_req.product else False

    return render(request, 'manufacturing/blueprint_request_workspace.html', {
        'bp_req': bp_req,
        'items': items,
        'total_rm_cost': total_rm_cost,
        'has_bom': has_bom,
        'raw_materials': Product.objects.filter(product_type='RM', is_active=True).order_by('code'),
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
    })


@login_required
def upload_blueprint_request_file(request, req_id):
    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST' and 'blueprint_file' in request.FILES:
        current_emp = getattr(request.user, 'employee', None)
        if not bp_req.assigned_to and current_emp:
            bp_req.assigned_to = current_emp
            bp_req.assigned_at = timezone.now()
        bp_req.blueprint_file = request.FILES['blueprint_file']
        if bp_req.status == 'PENDING_ASSIGN':
            bp_req.status = 'IN_DESIGN'
        bp_req.save()
        messages.success(request, f"📎 อัปโหลดไฟล์แบบแปลนสำหรับคำขอ {bp_req.code} เรียบร้อยแล้ว")
    return redirect('blueprint_request_workspace', req_id=bp_req.id)


@login_required
def load_bpr_standard_bom(request, req_id):
    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST' and bp_req.product:
        if bp_req.bom_items.exists():
            messages.warning(request, "⚠️ มีรายการวัตถุดิบในคำขอนี้อยู่แล้ว")
        else:
            bom = BOM.objects.filter(product=bp_req.product).first()
            if bom:
                for b_item in bom.items.all():
                    BlueprintRequestItem.objects.create(
                        request=bp_req,
                        raw_material=b_item.raw_material,
                        quantity=b_item.quantity,
                        is_additional=False
                    )
                current_emp = getattr(request.user, 'employee', None)
                if not bp_req.assigned_to and current_emp:
                    bp_req.assigned_to = current_emp
                    bp_req.assigned_at = timezone.now()
                if bp_req.status == 'PENDING_ASSIGN':
                    bp_req.status = 'IN_DESIGN'
                bp_req.save()
                messages.success(request, "📋 ดึงสูตร BOM มาตรฐานมาเป็นตั้งต้นเรียบร้อยแล้ว สามารถเพิ่ม/ลบรายการที่ปรับแก้แบบต่อได้เลย")
            else:
                messages.error(request, "❌ ไม่พบสูตรมาตรฐานสำหรับรุ่นบ้านนี้")
    return redirect('blueprint_request_workspace', req_id=bp_req.id)


@login_required
def add_bpr_material(request, req_id):
    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST':
        rm_id = request.POST.get('raw_material')
        try:
            qty = Decimal(request.POST.get('quantity', '0'))
        except Exception:
            qty = Decimal('0')
        if rm_id and qty > 0:
            rm = get_object_or_404(Product, pk=rm_id)
            BlueprintRequestItem.objects.create(
                request=bp_req, raw_material=rm, quantity=qty, is_additional=True
            )
            current_emp = getattr(request.user, 'employee', None)
            if not bp_req.assigned_to and current_emp:
                bp_req.assigned_to = current_emp
                bp_req.assigned_at = timezone.now()
                if bp_req.status == 'PENDING_ASSIGN':
                    bp_req.status = 'IN_DESIGN'
                bp_req.save()
            messages.success(request, f"➕ เพิ่ม {rm.name} จำนวน {qty:,.2f} ลงในรายการถอด BOM แล้ว")
        else:
            messages.error(request, "❌ กรุณาเลือกวัตถุดิบและระบุจำนวนให้ถูกต้อง")
    return redirect('blueprint_request_workspace', req_id=bp_req.id)


@login_required
def delete_bpr_material(request, item_id):
    item = get_object_or_404(BlueprintRequestItem, pk=item_id)
    req_id = item.request_id
    if item.request.status != 'APPROVED':
        item.delete()
        messages.success(request, "🗑️ ลบรายการวัตถุดิบออกจาก BOM เรียบร้อยแล้ว")
    return redirect('blueprint_request_workspace', req_id=req_id)


@login_required
def submit_blueprint_request(request, req_id):
    """พนักงานเขียนแบบส่งไฟล์แบบแปลน + รายการ BOM เบื้องต้นให้หัวหน้าตรวจ"""
    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST':
        if not bp_req.bom_items.exists():
            messages.warning(request, "⚠️ กรุณาถอดรายการวัตถุดิบ (BOM) อย่างน้อย 1 รายการก่อนส่งให้หัวหน้าตรวจ")
            return redirect('blueprint_request_workspace', req_id=bp_req.id)

        current_emp = getattr(request.user, 'employee', None)
        if not bp_req.assigned_to and current_emp:
            bp_req.assigned_to = current_emp
            bp_req.assigned_at = timezone.now()

        bp_req.designer_note = request.POST.get('designer_note', '').strip()
        bp_req.status = 'WAITING_REVIEW'
        bp_req.reject_reason = ''
        bp_req.save()
        messages.success(request, f"📤 ส่งแบบแปลนและรายการประเมิน BOM ({bp_req.code}) ให้หัวหน้าแผนกตรวจสอบแล้ว!")
        return redirect('blueprint_dashboard')
    return redirect('blueprint_request_workspace', req_id=bp_req.id)


@login_required
def approve_blueprint_request(request, req_id):
    """หัวหน้าอนุมัติแบบแปลนและ BOM ส่งผลกลับไปที่ใบเสนอราคาของเซลส์"""
    if not _is_blueprint_leader(request.user):
        messages.error(request, "❌ เฉพาะหัวหน้าแผนกแบบแปลนหรือผู้บริหารเท่านั้นที่สามารถอนุมัติได้")
        return redirect('blueprint_request_workspace', req_id=req_id)

    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST':
        if not bp_req.bom_items.exists():
            messages.warning(request, "⚠️ กรุณาตรวจสอบให้มีรายการวัตถุดิบ (BOM) ก่อนกดอนุมัติ")
            return redirect('blueprint_request_workspace', req_id=bp_req.id)

        current_emp = getattr(request.user, 'employee', None)
        # 🌟 หากหัวหน้าเข้ามาทำคำขอ BPR เองโดยไม่ได้จ่ายให้ลูกน้อง ให้บันทึกชื่อหัวหน้าเป็นผู้รับผิดชอบอัตโนมัติ
        if not bp_req.assigned_to and current_emp:
            bp_req.assigned_to = current_emp
            bp_req.assigned_at = timezone.now()

        sup_note = request.POST.get('designer_note', '').strip()
        if sup_note:
            bp_req.designer_note = sup_note
        bp_req.status = 'APPROVED'
        bp_req.approved_by = current_emp
        bp_req.approved_at = timezone.now()
        bp_req.save()
        messages.success(request, f"✅ อนุมัติคำขอ {bp_req.code} สำเร็จ! ระบบส่งไฟล์แบบแปลนและยอดต้นทุน BOM กลับไปยังใบเสนอราคา {bp_req.quotation.code} ของฝ่ายขายแล้ว")
        return redirect('blueprint_dashboard')
    return redirect('blueprint_request_workspace', req_id=bp_req.id)


@login_required
def reject_blueprint_request(request, req_id):
    """หัวหน้าตีกลับคำขอออกแบบให้ลูกน้องแก้ไข"""
    if not _is_blueprint_leader(request.user):
        return redirect('blueprint_request_workspace', req_id=req_id)

    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    if request.method == 'POST':
        bp_req.reject_reason = request.POST.get('reject_reason', '').strip() or 'กรุณาตรวจสอบและแก้ไขแบบแปลน/BOM อีกครั้ง'
        bp_req.status = 'REJECTED'
        bp_req.save()
        messages.warning(request, f"↩️ ตีกลับคำขอ {bp_req.code} ให้พนักงานเขียนแบบแก้ไขเรียบร้อยแล้ว")
        return redirect('blueprint_dashboard')
    return redirect('blueprint_request_workspace', req_id=bp_req.id)


@login_required
def bpr_chat_messages_api(request, req_id):
    """ดึงประวัติการสนทนาทั้งหมดของคำขอออกแบบ (BPR) แบบ Real-time JSON"""
    bp_req = get_object_or_404(
        BlueprintRequest.objects.select_related('quotation', 'requested_by', 'assigned_to'),
        pk=req_id
    )
    # 🌟 ประทับเวลาว่า User คนนี้เปิดอ่านแชทแบบแปลนใบนี้แล้ว
    BlueprintRequestChatRead.objects.update_or_create(
        request=bp_req, user=request.user, defaults={'last_read_at': timezone.now()}
    )
    msgs = bp_req.chat_messages.select_related('sender_user', 'sender_employee').all()
    local_tz = timezone.get_current_timezone()

    data = []
    for m in msgs:
        emp = m.sender_employee
        if emp:
            sender_name = f"{emp.first_name} {emp.last_name}".strip()
            if emp.nickname:
                sender_name += f" ({emp.nickname})"
        elif m.sender_user:
            sender_name = m.sender_user.first_name or m.sender_user.username
        else:
            sender_name = "ไม่ระบุ"

        att_url, att_name, is_image = "", "", False
        if m.attachment:
            att_url = m.attachment.url
            att_name = m.attachment.name.split('/')[-1]
            lower_name = att_name.lower()
            is_image = lower_name.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp'))

        created_local = m.created_at.astimezone(local_tz)
        data.append({
            'id': m.id,
            'sender_name': sender_name,
            'sender_role': m.sender_role,
            'sender_role_label': m.get_sender_role_display(),
            'is_me': (m.sender_user_id == request.user.id),
            'message': m.message,
            'attachment_url': att_url,
            'attachment_name': att_name,
            'is_image': is_image,
            'created_at': created_local.strftime('%d/%m/%Y %H:%M'),
        })

    return JsonResponse({
        'success': True,
        'bpr_code': bp_req.code,
        'qt_code': bp_req.quotation.code,
        'model_name': bp_req.custom_model_name,
        'sales_brief': bp_req.sales_brief,
        'count': len(data),
        'messages': data,
    })


@login_required
def bpr_chat_send_api(request, req_id):
    """บันทึกข้อความแชทหรือไฟล์แนบใหม่ลงในคำขอออกแบบ (เป็นหลักฐานห้ามลบ)"""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Invalid method'}, status=405)

    bp_req = get_object_or_404(BlueprintRequest, pk=req_id)
    msg_text = request.POST.get('message', '').strip()
    attachment = request.FILES.get('attachment')

    if not msg_text and not attachment:
        return JsonResponse({'success': False, 'error': 'กรุณาพิมพ์ข้อความหรือแนบไฟล์อย่างน้อย 1 อย่าง'})

    user_groups = list(request.user.groups.values_list('name', flat=True))
    if 'Blueprint_Team' in user_groups or 'Blueprint' in user_groups:
        role = 'BLUEPRINT'
    elif request.user.is_superuser or 'Executive' in user_groups or 'Manager_Team' in user_groups:
        role = 'MANAGER'
    else:
        role = 'SALES'

    BlueprintRequestMessage.objects.create(
        request=bp_req,
        sender_user=request.user,
        sender_employee=getattr(request.user, 'employee', None),
        sender_role=role,
        message=msg_text,
        attachment=attachment,
    )
    BlueprintRequestChatRead.objects.update_or_create(
        request=bp_req, user=request.user, defaults={'last_read_at': timezone.now()}
    )
    return JsonResponse({'success': True})


@login_required
def blueprint_chat_notifications_api(request):
    """ดึงรายการแจ้งเตือนแชทคำขอออกแบบ (BPR) เฉพาะงานที่ยัง Active และเช็กสถานะเปิดอ่านรายบุคคล"""
    current_emp = getattr(request.user, 'employee', None)
    is_leader = _is_blueprint_leader(request.user)

    # 🌟 กรองซ่อนใบเสนอราคาที่ยกเลิกแล้ว หรือจัดส่งปิดจ๊อบเสร็จสิ้นแล้ว
    msgs_qs = BlueprintRequestMessage.objects.select_related(
        'request', 'request__quotation', 'request__assigned_to', 'sender_employee', 'sender_user'
    ).exclude(
        request__quotation__status__in=['CANCELLED', 'REJECTED']
    ).exclude(
        request__quotation__production_orders__is_closed=True
    ).exclude(
        request__quotation__production_orders__delivery_status__name__in=['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย']
    )

    if not is_leader:
        if current_emp:
            msgs_qs = msgs_qs.filter(request__assigned_to=current_emp)
        else:
            msgs_qs = BlueprintRequestMessage.objects.none()

    recent_msgs = list(msgs_qs.order_by('-created_at')[:100])
    req_ids = {m.request_id for m in recent_msgs}

    # ดึงประวัติเวลาเปิดอ่านล่าสุดของ User คนนี้
    read_map = dict(
        BlueprintRequestChatRead.objects.filter(
            user=request.user, request_id__in=req_ids
        ).values_list('request_id', 'last_read_at')
    )

    local_tz = timezone.get_current_timezone()
    today_local = timezone.now().astimezone(local_tz).date()

    chat_threads = {}
    for m in recent_msgs:
        req_id = m.request_id
        if req_id not in chat_threads:
            sender_name = m.sender_employee.first_name if m.sender_employee else (m.sender_user.username if m.sender_user else 'ระบบ')
            msg_time = m.created_at.astimezone(local_tz)
            preview = m.message.strip() if m.message else '📎 แนบไฟล์/รูปภาพประกอบ'
            assignee_name = m.request.assigned_to.first_name if m.request.assigned_to else 'ยังไม่จ่ายงาน'

            last_read = read_map.get(req_id)
            is_unread = (
                m.sender_user_id != request.user.id
                and (last_read is None or m.created_at > last_read)
            )

            chat_threads[req_id] = {
                'req_id': req_id,
                'bpr_code': m.request.code,
                'qt_code': m.request.quotation.code,
                'model_name': m.request.custom_model_name or '-',
                'customer_name': m.request.quotation.customer_name or '-',
                'assignee_name': assignee_name,
                'sender_name': sender_name,
                'sender_role_label': m.get_sender_role_display(),
                'preview': preview[:75] + ('...' if len(preview) > 75 else ''),
                'time_display': msg_time.strftime('%H:%M น.') if msg_time.date() == today_local else msg_time.strftime('%d/%m/%Y %H:%M'),
                'timestamp': m.created_at.timestamp(),
                'needs_reply': is_unread,
            }

    notifications = sorted(chat_threads.values(), key=lambda x: (not x['needs_reply'], -x['timestamp']))[:25]
    unread_count = sum(1 for item in notifications if item['needs_reply'])

    return JsonResponse({
        'success': True,
        'unread_count': unread_count,
        'notifications': notifications,
    })


# ==========================================
# 🌟 ศูนย์รวมแฟ้มภาพและประวัติ (Media Hub & Logs)
# ==========================================
@login_required
def media_hub(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    return render(request, 'manufacturing/media_hub.html', {
        'order': order, 'passed_medias': order.passed_media.all().order_by('-id'),
        'qc_logs': order.qc_logs.prefetch_related('failed_media').order_by('-round_number'),
        'service_tickets': order.service_tickets.all().order_by('-created_at'),
    })


@login_required
def media_hub_list(request):
    search_q = request.GET.get('q', '')
    orders = ProductionOrder.objects.select_related('product', 'salesperson', 'production_team').all().order_by('-id')
    if search_q: orders = orders.filter(Q(code__icontains=search_q) | Q(customer_name__icontains=search_q) | Q(product__name__icontains=search_q))
    return render(request, 'manufacturing/media_hub_list.html', {'orders': orders[:100], 'search_q': search_q})


@login_required
def my_production_log(request):
    emp = getattr(request.user, 'employee', None)
    team = emp.production_team if emp else None
    user_groups = list(request.user.groups.values_list('name', flat=True))
    dept_name = emp.department.name if (emp and emp.department) else ''
    is_manager = (
        request.user.is_superuser
        or any(g in user_groups for g in ['Manager_Team', 'Executive', 'Control_Team', 'Planner_Team'])
        or ('วางแผน' in dept_name or 'ควบคุม' in dept_name)
        or (emp and emp.business_rank and emp.business_rank.lower() in ['manager', 'director', 'executive'])
    )

    if is_manager:
        orders = ProductionOrder.objects.select_related('product', 'salesperson', 'production_team', 'transporter', 'blueprint_approved_by').filter(
            Q(status__in=['COMPLETED', 'CLOSED']) | Q(is_qc_passed=True) | Q(delivery_status__name__in=['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย'])
        ).order_by('-finish_date', '-id')[:100]
    elif team:
        orders = ProductionOrder.objects.select_related('product', 'salesperson', 'production_team').filter(production_team=team, status__in=['COMPLETED', 'CLOSED']).order_by('-finish_date', '-id')[:100]
    else:
        orders = ProductionOrder.objects.none()
    return render(request, 'manufacturing/my_production_log.html', {'orders': orders, 'is_manager': is_manager})


@login_required
def my_qc_log(request):
    emp = getattr(request.user, 'employee', None)
    user_groups = list(request.user.groups.values_list('name', flat=True))
    dept_name = emp.department.name if (emp and emp.department) else ''
    is_manager = (
        request.user.is_superuser
        or any(g in user_groups for g in ['Manager_Team', 'Executive', 'Control_Team', 'Planner_Team'])
        or ('วางแผน' in dept_name or 'ควบคุม' in dept_name)
        or ('Supervisor_Team' in user_groups and 'QC_Team' in user_groups)
        or (emp and emp.business_rank and emp.business_rank.lower() in ['manager', 'director', 'executive'])
    )

    if is_manager:
        qc_logs = QCInspectionLog.objects.select_related('production_order', 'production_order__product', 'inspector').all().order_by('-inspected_at')[:100]
    else:
        qc_logs = QCInspectionLog.objects.select_related('production_order', 'production_order__product', 'inspector').filter(inspector=emp).order_by('-inspected_at')[:100]
    return render(request, 'manufacturing/my_qc_log.html', {'qc_logs': qc_logs, 'is_manager': is_manager})


# ==========================================
# 🌟 ระบบรับค่าทาง AJAX
# ==========================================
@login_required
def ajax_add_branch(request):
    if request.method == 'POST':
        import json
        name = json.loads(request.body).get('name')
        if name:
            obj, _ = Branch.objects.get_or_create(name=name)
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
    return JsonResponse({'success': False})


@login_required
def ajax_add_salesperson(request):
    if request.method == 'POST':
        import json
        data = json.loads(request.body)
        name, branch_id = data.get('name'), data.get('branch_id')
        if name and branch_id:
            obj, _ = Salesperson.objects.get_or_create(name=name, branch_id=branch_id)
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name, 'branch_id': obj.branch.id})
    return JsonResponse({'success': False})


@login_required
def ajax_add_prod_status(request):
    if request.method == 'POST':
        import json
        name = json.loads(request.body).get('name')
        if name:
            obj, _ = ProductionStatus.objects.get_or_create(name=name, defaults={'sequence': 99})
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
    return JsonResponse({'success': False})


@login_required
def ajax_add_prod_team(request):
    if request.method == 'POST':
        import json
        name = json.loads(request.body).get('name')
        if name:
            obj, _ = ProductionTeam.objects.get_or_create(name=name)
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
    return JsonResponse({'success': False})


@login_required
def ajax_add_delivery_status(request):
    if request.method == 'POST':
        import json
        name = json.loads(request.body).get('name')
        if name:
            obj, _ = DeliveryStatus.objects.get_or_create(name=name)
            return JsonResponse({'success': True, 'id': obj.id, 'name': obj.name})
    return JsonResponse({'success': False})


@login_required
def ajax_get_fg_by_category(request):
    category_id = request.GET.get('category_id')
    products = Product.objects.filter(product_type='FG', is_active=True).exclude(code__contains='-JOB')
    if category_id: products = products.filter(category_id=category_id)
    return JsonResponse({'products': list(products.values('id', 'name', 'code'))})