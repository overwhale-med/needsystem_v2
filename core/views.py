from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, F
import datetime

from sales.models import POSOrder
from inventory.models import Product
from purchasing.models import PurchaseOrder
from accounting.models import Income, Expense
from solar_sales.models import SolarSurveyJob


@login_required
def dashboard(request):
    # ==========================================
    # 🌟 ระบบสับรางอัตโนมัติหลัง Login (Smart Role Redirect) 🌟
    # (ยกเว้น Superuser และ Executive ให้เข้าหน้า Dashboard รวมของผู้บริหารได้ตามปกติ)
    # ==========================================
    user_group_names = list(request.user.groups.values_list('name', flat=True))
    emp = getattr(request.user, 'employee', None)
    dept_name = (emp.department.name if (emp and emp.department) else '').strip()

    if not request.user.is_superuser and 'Executive' not in user_group_names:
        # 1. แผนกคลังสินค้าและสโตร์ (เช็กก่อนเผื่อมีกลุ่มอื่นติดค้าง หากสังกัดแผนกคลังสินค้าให้เข้าศูนย์คลังทันที)
        if 'Inventory_Team' in user_group_names or 'Inventory' in user_group_names or 'คลังสินค้า' in dept_name or 'สโตร์' in dept_name:
            return redirect('inventory_dashboard')

        # 2. แผนกวางแผนและควบคุมการผลิต
        if 'Control_Team' in user_group_names or 'Planner_Team' in user_group_names or 'วางแผน' in dept_name or 'ควบคุม' in dept_name:
            return redirect('control_dashboard')

        # 3. แผนกจัดซื้อ
        if 'Purchasing_Team' in user_group_names or 'Purchasing' in user_group_names or 'จัดซื้อ' in dept_name:
            return redirect('/manufacturing/purchasing/dashboard/')

        # 4. แผนกออกแบบและประเมินราคา (Blueprint)
        if 'Blueprint_Team' in user_group_names or 'Blueprint' in user_group_names:
            return redirect('blueprint_dashboard')

        # 5. แผนกตรวจสอบคุณภาพ (QC)
        if 'QC_Team' in user_group_names:
            return redirect('qc_board')

        # 6. แผนกจัดส่งสินค้า (Logistics)
        if 'Logistics_Team' in user_group_names or 'Logistics' in user_group_names:
            return redirect('logistics_board')

        # 7. แผนกผลิต (ทั้งหัวหน้าช่างและทีมช่าง)
        if 'Production_Team' in user_group_names or 'Production' in user_group_names:
            return redirect('production_head_board')

        # 8. ฝ่ายขาย (บ้านน็อคดาวน์ / โซล่าเซลล์)
        if 'Knockdown_Sales_Team' in user_group_names or 'Solar_Sales_Team' in user_group_names:
            return redirect('sales_dashboard')

    # --- หน้า Dashboard รวมสำหรับ Superuser / ผู้บริหาร / บัญชี / HR ---
    today = datetime.date.today()

    sales_today = POSOrder.objects.filter(created_at__date=today).aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    low_stock_count = Product.objects.filter(stock_qty__lte=F('min_level'), is_active=True).count()
    pending_po_count = PurchaseOrder.objects.filter(status='APPROVED', receipt_status__in=['PENDING', 'PARTIAL']).count()

    current_month = today.month
    current_year = today.year
    income_month = Income.objects.filter(date__month=current_month, date__year=current_year).aggregate(Sum('amount'))['amount__sum'] or 0
    expense_month = Expense.objects.filter(date__month=current_month, date__year=current_year).aggregate(Sum('amount'))['amount__sum'] or 0
    profit_month = income_month - expense_month

    is_accounting = False
    is_accounting_manager = False
    pending_solar_surveys = 0

    if emp:
        rank = emp.business_rank if emp.business_rank else ''
        if 'บัญชี' in dept_name or 'Accounting' in dept_name:
            is_accounting = True
            if rank in ['Manager', 'Executive', 'Director', 'ผู้จัดการ']:
                is_accounting_manager = True

        if 'ช่าง' in dept_name or 'ผลิต' in dept_name or 'โซล่า' in dept_name:
            pending_solar_surveys = SolarSurveyJob.objects.filter(surveyor=emp).exclude(status='COMPLETED').count()

    context = {
        'sales_today': sales_today,
        'low_stock_count': low_stock_count,
        'pending_po_count': pending_po_count,
        'income_month': income_month,
        'expense_month': expense_month,
        'profit_month': profit_month,
        'user_groups': user_group_names,
        'is_accounting': is_accounting,
        'is_accounting_manager': is_accounting_manager,
        'pending_solar_surveys': pending_solar_surveys,
    }
    return render(request, 'core/dashboard.html', context)