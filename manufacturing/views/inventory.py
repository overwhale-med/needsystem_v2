from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction

from manufacturing.models import ProductionOrder
from inventory.models import InventoryDoc, StockMovement
from purchasing.models import PurchasePreparation


# ==========================================
# 🌟 กระดานคลังสินค้า (Inventory Board - Legacy Fallback)
# ==========================================
@login_required
def inventory_board(request):
    return redirect('inventory_board')


# ==========================================
# 🌟 เตรียมมัดรวมใบสั่งซื้อวัตถุดิบ (PPO Prepare -> ส่งต่อไปหน้าออก PO ทันที)
# ==========================================
@login_required
@transaction.atomic
def ppo_prepare(request):
    # ดึงเฉพาะ JOB ที่อนุมัติแบบ/BOM แล้ว และยังไม่ได้มัดรวมเข้าใบ PPO
    available_jobs = ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'quotation_ref'
    ).prefetch_related('materials__raw_material').filter(
        status='WAITING_MATERIALS',
        is_materials_ordered=False,
        is_closed=False
    ).filter(
        ppo_ref__isnull=True
    ) | ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'quotation_ref'
    ).prefetch_related('materials__raw_material').filter(
        status='WAITING_MATERIALS',
        is_materials_ordered=False,
        is_closed=False,
        ppo_ref=''
    )
    available_jobs = available_jobs.distinct().order_by('code')

    if request.method == 'POST':
        selected_job_ids = request.POST.getlist('job_ids')
        if not selected_job_ids:
            messages.warning(request, "⚠️ กรุณาติ๊กเลือกอย่างน้อย 1 ใบสั่งผลิต (JOB) เพื่อคำนวณวัตถุดิบ")
            return redirect('ppo_prepare')

        jobs = list(ProductionOrder.objects.prefetch_related('materials__raw_material').filter(
            id__in=selected_job_ids, status='WAITING_MATERIALS'
        ))
        if not jobs:
            messages.warning(request, "⚠️ ไม่พบใบสั่งผลิตที่เลือก หรือเอกสารถูกดำเนินการไปแล้ว")
            return redirect('ppo_prepare')

        # ตรวจสอบว่าวัตถุดิบในคลังมีเพียงพอครบทุกรายการอยู่แล้วหรือไม่ (หักลบสต็อกเสมือนตามลำดับ)
        virtual_stock_used = {}
        need_purchase = False
        ready_job_ids = []

        for job in jobs:
            job_shortage = False
            for item in job.materials.all():
                req_qty = Decimal(str(item.quantity))
                mat_id = item.raw_material_id
                actual_stock = max(Decimal('0'), Decimal(str(item.raw_material.stock_qty or '0')))
                used_stock = virtual_stock_used.get(mat_id, Decimal('0'))
                avail = max(Decimal('0'), actual_stock - used_stock)

                if avail >= req_qty:
                    virtual_stock_used[mat_id] = used_stock + req_qty
                else:
                    virtual_stock_used[mat_id] = used_stock + avail
                    need_purchase = True
                    job_shortage = True

            if not job_shortage and job.materials.exists():
                ready_job_ids.append(job.id)

        # สร้างใบเตรียมสั่งซื้อ (PPO) บันทึกลงฐานข้อมูลถาวร (ยังไม่ติ๊ก is_materials_ordered จนกว่าจะออก PO ครบ!)
        ppo = PurchasePreparation.objects.create(
            created_by=getattr(request.user, 'employee', None),
            status='COMPLETED' if not need_purchase else 'PENDING'
        )
        ppo.production_orders.set(jobs)

        if not need_purchase and ready_job_ids:
            # กรณีสต็อกในคลังมีครบ 100% ทุกชิ้น ไม่ต้องออก PO ซื้อเพิ่ม -> ส่ง JOB ไปหน้าคลังจ่ายของ (GI) ทันที!
            ProductionOrder.objects.filter(id__in=[j.id for j in jobs]).update(
                ppo_ref=ppo.code,
                is_materials_ordered=True,
                status='WAITING_INVENTORY'
            )
            messages.success(
                request,
                f"✅ สร้างเอกสาร {ppo.code} เรียบร้อย! วัตถุดิบในคลังมีเพียงพอครบ 100% ระบบส่งใบงานไปยังแผนกคลังสินค้าเพื่อเตรียมจ่ายของ (GI) ทันที"
            )
            return redirect('ppo_detail', pk=ppo.id)

        # กรณีต้องสั่งซื้อวัตถุดิบเพิ่ม -> ผูกเลข ppo_ref (โดย is_materials_ordered ยังเป็น False เพื่อให้โชว์ในคิวรอออก PO)
        ProductionOrder.objects.filter(id__in=[j.id for j in jobs]).update(
            ppo_ref=ppo.code,
            is_materials_ordered=False
        )
        messages.success(
            request,
            f"📋 มัดรวมใบเตรียมสั่งซื้อ {ppo.code} สำเร็จ! กรุณาตรวจสอบร้านค้าและกดปุ่ม 'สั่งสร้างใบสั่งซื้อ (PO) อัตโนมัติ' ด้านล่างได้เลยครับ"
        )
        # 🌟 พาวาร์ปไปหน้า ppo_detail ทันทีเพื่อให้เลือกร้านค้าและกดออกใบ PO ต่อได้ทันทีโดยไม่หลงทาง!
        return redirect('ppo_detail', pk=ppo.id)

    return render(request, 'manufacturing/ppo_prepare.html', {
        'available_jobs': available_jobs,
    })


# ==========================================
# 🌟 ตัดสต็อกวัตถุดิบเข้าไลน์ผลิต (Materials Ready - GI)
# ==========================================
@login_required
@transaction.atomic
def materials_ready(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    job_materials = order.materials.select_related('raw_material').all()
    if not job_materials:
        messages.error(request, "❌ ไม่พบรายการวัตถุดิบในใบสั่งผลิตนี้")
        return redirect('inventory_board')

    shortage = []
    for item in job_materials:
        required_qty = Decimal(str(item.quantity))
        actual_stock = max(Decimal('0'), Decimal(str(item.raw_material.stock_qty or '0')))
        if actual_stock < required_qty:
            shortage.append(f"{item.raw_material.name} (ขาด {required_qty - actual_stock:.2f})")

    if shortage:
        err_msg = " / ".join(shortage)
        messages.error(request, f"❌ ไม่สามารถตัดสต็อกได้! วัตถุดิบในคลังไม่พอ: {err_msg}")
        return redirect('inventory_board')

    doc_out = InventoryDoc(
        doc_type='GI',
        reference=f"เบิกผลิต {order.code}",
        description=f"เบิกวัตถุดิบเตรียมผลิต {order.product.name}",
        created_by=request.user
    )
    doc_out._doc_category = 'RM'
    doc_out.save()

    for item in job_materials:
        StockMovement.objects.create(
            doc=doc_out,
            product=item.raw_material,
            quantity=Decimal(str(item.quantity)),
            movement_type='OUT',
            created_by=request.user
        )

    order.status = 'IN_PROGRESS'
    order.save()
    messages.success(request, f"✅ ตัดสต็อก (GI: {doc_out.doc_no}) สำเร็จ! สถานะ {order.code} เปลี่ยนเป็น 'กำลังผลิต' ส่งต่อให้ทีมช่างแล้ว")
    return redirect('inventory_board')