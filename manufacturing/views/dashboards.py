import datetime
from decimal import Decimal
from django.utils import timezone
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Q

from manufacturing.models import (
    ProductionOrder, MfgBranch, ProductionTeam, Salesperson,
    ProductionStatus, DeliveryStatus, Transporter, LogisticsClaim,
    ServiceTicket
)


def _is_control_or_planner_user(user):
    """เช็กว่าผู้ใช้งานสังกัดหอคอยควบคุม / แผนกวางแผนและควบคุมหรือไม่ (เพื่อแสดงปุ่มกลับศูนย์ควบคุมอัตโนมัติ)"""
    user_groups = list(user.groups.values_list('name', flat=True))
    if (
        user.is_superuser
        or 'Executive' in user_groups
        or 'Manager_Team' in user_groups
        or 'Control_Team' in user_groups
        or 'Planner_Team' in user_groups
    ):
        return True
    emp = getattr(user, 'employee', None)
    if emp and emp.department and ('วางแผน' in emp.department.name or 'ควบคุม' in emp.department.name):
        return True
    return False


# ==========================================
# 🌟 Control Dashboard (ศูนย์บัญชาการแผนกวางแผนและควบคุมการผลิต)
# ==========================================
@login_required
def control_dashboard(request):
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = 'Supervisor_Team' in user_groups

    if is_manager:
        template_name = 'dashboards/control/manager.html'
    elif is_supervisor:
        template_name = 'dashboards/control/supervisor.html'
    else:
        template_name = 'dashboards/control/staff.html'

    base_qs = ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'salesperson__branch',
        'quotation_ref', 'delivery_status', 'transporter', 'blueprint_assignee'
    ).filter(is_closed=False).exclude(
        delivery_status__name__in=['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย']
    )

    # คัดแยกรายการใบงานจริงในแต่ละคอขวด เพื่อแสดงในตารางสั่งการด้านล่างทันที
    jobs_planning = list(base_qs.filter(status__in=['NEW_JOB', 'WAITING_BLUEPRINT', 'PLANNED']).order_by('start_date', '-id'))
    jobs_purchasing = list(base_qs.filter(status='WAITING_MATERIALS', is_materials_ordered=False).order_by('start_date', '-id'))
    jobs_inventory = list(base_qs.filter(status='WAITING_INVENTORY').order_by('start_date', '-id'))
    jobs_in_production = list(base_qs.filter(status__in=['IN_PROGRESS', 'WAITING_QC', 'REWORK']).order_by('delivery_date', '-id'))
    jobs_logistics = list(
        base_qs.filter(Q(status='COMPLETED') | Q(status='WAITING_QC') | Q(is_onsite=True))
        .filter(transporter__isnull=True)
        .distinct()
        .order_by('delivery_date', '-id')
    )

    branches = MfgBranch.objects.all().order_by('name')
    teams = ProductionTeam.objects.all().order_by('name')

    context = {
        'kpi1_planning': len(jobs_planning),
        'kpi2_purchasing': len(jobs_purchasing),
        'kpi3_inventory': len(jobs_inventory),
        'kpi_in_production': len(jobs_in_production),
        'kpi4_logistics': len(jobs_logistics),
        'jobs_planning': jobs_planning,
        'jobs_purchasing': jobs_purchasing,
        'jobs_inventory': jobs_inventory,
        'jobs_in_production': jobs_in_production,
        'jobs_logistics': jobs_logistics,
        'branches': branches,
        'teams': teams,
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
    }
    return render(request, template_name, context)


# ==========================================
# 🌟 กระดานวางแผนการผลิต (Planner Board - Kanban 4 ช่อง)
# ==========================================
@login_required
def planner_board(request):
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = 'Supervisor_Team' in user_groups

    today = timezone.now().date()
    default_start = today - datetime.timedelta(days=30)
    default_end = today + datetime.timedelta(days=30)

    start_date = request.GET.get('start_date', default_start.strftime('%Y-%m-%d'))
    end_date = request.GET.get('end_date', default_end.strftime('%Y-%m-%d'))
    search_q = request.GET.get('q', '')
    search_branch = request.GET.get('branch', '')
    search_team = request.GET.get('team', '')
    search_salesperson = request.GET.get('salesperson', '')

    orders = ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'salesperson__branch', 'quotation_ref', 'delivery_status'
    ).prefetch_related('completed_departments').filter(is_closed=False).exclude(
        delivery_status__name__in=['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย']
    ).order_by('-id')

    if start_date:
        orders = orders.filter(start_date__gte=start_date)
    if end_date:
        orders = orders.filter(start_date__lte=end_date)
    if search_q:
        orders = orders.filter(Q(code__icontains=search_q) | Q(customer_name__icontains=search_q) | Q(product__name__icontains=search_q))
    if search_branch:
        orders = orders.filter(branch_id=search_branch)
    if search_team:
        orders = orders.filter(production_team_id=search_team)
    if search_salesperson:
        orders = orders.filter(salesperson_id=search_salesperson)

    branches = MfgBranch.objects.all().order_by('name')
    teams = ProductionTeam.objects.all().order_by('name')
    salespersons = Salesperson.objects.select_related('branch').all().order_by('name')
    prod_statuses = ProductionStatus.objects.all().order_by('sequence', 'id')
    deliv_statuses = DeliveryStatus.objects.all().order_by('name')
    transporters = Transporter.objects.all().order_by('name')

    return render(request, 'manufacturing/planner_board.html', {
        'orders': orders, 'branches': branches, 'teams': teams, 'salespersons': salespersons,
        'prod_statuses': prod_statuses, 'deliv_statuses': deliv_statuses, 'transporters': transporters,
        'start_date': start_date, 'end_date': end_date, 'search_q': search_q,
        'search_branch': search_branch, 'search_team': search_team, 'search_salesperson': search_salesperson,
        'is_manager': is_manager, 'is_supervisor': is_supervisor,
        'can_return_control': _is_control_or_planner_user(request.user),
    })


# ==========================================
# 🌟 กระดานแผนกผลิต (Production Dashboard)
# ==========================================
@login_required
def production_dashboard(request):
    user_groups = list(request.user.groups.values_list('name', flat=True))

    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = 'Supervisor_Team' in user_groups and ('Production_Team' in user_groups or _is_control_or_planner_user(request.user))

    today = timezone.now().date()
    current_monday = today - datetime.timedelta(days=today.weekday())
    current_sunday = current_monday + datetime.timedelta(days=6)
    next_monday = current_monday + datetime.timedelta(days=7)
    next_sunday = next_monday + datetime.timedelta(days=6)

    thai_year_curr = str(current_sunday.year + 543)[-2:]
    thai_year_next = str(next_sunday.year + 543)[-2:]

    if current_monday.month == current_sunday.month:
        str_current_week = f"{current_monday.day}-{current_sunday.day}/{current_monday.month}/{thai_year_curr}"
    else:
        str_current_week = f"{current_monday.day}/{current_monday.month}-{current_sunday.day}/{current_sunday.month}/{thai_year_curr}"

    if next_monday.month == next_sunday.month:
        str_next_week = f"{next_monday.day}-{next_sunday.day}/{next_monday.month}/{thai_year_next}"
    else:
        str_next_week = f"{next_monday.day}/{next_monday.month}-{next_sunday.day}/{next_sunday.month}/{thai_year_next}"

    search_q = request.GET.get('q', '')
    search_branch = request.GET.get('branch', '')
    search_team = request.GET.get('team', '')

    orders = ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'salesperson__branch', 'quotation_ref'
    ).prefetch_related('completed_departments', 'qc_logs').filter(
        status__in=['WAITING_MATERIALS', 'WAITING_INVENTORY', 'IN_PROGRESS', 'REWORK'], is_closed=False
    ).order_by('start_date', '-id')

    emp = getattr(request.user, 'employee', None)
    is_control_viewer = _is_control_or_planner_user(request.user)

    if is_manager or is_control_viewer:
        pass
    elif emp and emp.production_team:
        orders = orders.filter(production_team=emp.production_team)
    else:
        orders = ProductionOrder.objects.none()

    if search_q:
        orders = orders.filter(Q(code__icontains=search_q) | Q(customer_name__icontains=search_q) | Q(product__name__icontains=search_q))
    if search_branch:
        orders = orders.filter(branch_id=search_branch)
    if search_team:
        orders = orders.filter(production_team_id=search_team)

    def format_week_range(d):
        iso_y, iso_w, _ = d.isocalendar()
        monday = datetime.date.fromisocalendar(iso_y, iso_w, 1)
        sunday = monday + datetime.timedelta(days=6)
        y_str = str(sunday.year + 543)[-2:]
        if monday.month == sunday.month:
            return f"จ.{monday.day}-อา.{sunday.day}/{monday.month}/{y_str}"
        else:
            return f"จ.{monday.day}/{monday.month}-อา.{sunday.day}/{sunday.month}/{y_str}"

    col1_upcoming, col2_current, col3_overdue, col4_rework = [], [], [], []

    for order in orders:
        order.display_cohort = format_week_range(order.start_date)
        if order.status == 'REWORK':
            col4_rework.append(order)
        else:
            if order.start_date >= next_monday:
                col1_upcoming.append(order)
            elif order.start_date >= current_monday:
                col2_current.append(order)
            else:
                col3_overdue.append(order)

    branches = MfgBranch.objects.all().order_by('name')
    prod_statuses = ProductionStatus.objects.all().order_by('sequence', 'id')

    if is_manager or is_control_viewer:
        teams = ProductionTeam.objects.all().order_by('name')
    elif emp and emp.production_team:
        teams = ProductionTeam.objects.filter(id=emp.production_team.id)
    else:
        teams = ProductionTeam.objects.none()

    context = {
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
        'can_return_control': is_control_viewer,
        'orders': orders,
        'col1_upcoming': col1_upcoming, 'col2_current': col2_current,
        'col3_overdue': col3_overdue, 'col4_rework': col4_rework,
        'str_current_week': str_current_week, 'str_next_week': str_next_week,
        'branches': branches, 'teams': teams, 'prod_statuses': prod_statuses,
        'search_q': search_q, 'search_branch': search_branch, 'search_team': search_team,
    }

    if is_manager or is_supervisor or is_control_viewer:
        return render(request, 'dashboards/production/supervisor.html', context)
    else:
        return render(request, 'dashboards/production/staff.html', context)


# ==========================================
# 🌟 กระดานแผนกตรวจสอบคุณภาพ (QC Board)
# ==========================================
@login_required
def qc_board(request):
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_control_viewer = _is_control_or_planner_user(request.user)
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = ('Supervisor_Team' in user_groups and 'QC_Team' in user_groups) or is_control_viewer

    today = timezone.now().date()
    current_monday = today - datetime.timedelta(days=today.weekday())
    current_sunday = current_monday + datetime.timedelta(days=6)
    thai_year_curr = str(current_sunday.year + 543)[-2:]

    if current_monday.month == current_sunday.month:
        str_current_week = f"{current_monday.day}-{current_sunday.day}/{current_monday.month}/{thai_year_curr}"
    else:
        str_current_week = f"{current_monday.day}/{current_monday.month}-{current_sunday.day}/{current_sunday.month}/{thai_year_curr}"

    search_q = request.GET.get('q', '')
    search_branch = request.GET.get('branch', '')
    search_team = request.GET.get('team', '')

    orders = ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'salesperson__branch', 'quotation_ref'
    ).prefetch_related('qc_logs').filter(
        status__in=['WAITING_QC', 'REWORK'], is_closed=False
    ).order_by('start_date', '-id')

    if search_q:
        orders = orders.filter(Q(code__icontains=search_q) | Q(customer_name__icontains=search_q) | Q(product__name__icontains=search_q))
    if search_branch:
        orders = orders.filter(branch_id=search_branch)
    if search_team:
        orders = orders.filter(production_team_id=search_team)

    def format_week_range(d):
        iso_y, iso_w, _ = d.isocalendar()
        monday = datetime.date.fromisocalendar(iso_y, iso_w, 1)
        sunday = monday + datetime.timedelta(days=6)
        y_str = str(sunday.year + 543)[-2:]
        if monday.month == sunday.month:
            return f"จ.{monday.day}-อา.{sunday.day}/{monday.month}/{y_str}"
        else:
            return f"จ.{monday.day}/{monday.month}-อา.{sunday.day}/{sunday.month}/{y_str}"

    col1_current, col2_overdue, col3_rework = [], [], []

    for order in orders:
        order.display_cohort = format_week_range(order.start_date)
        if order.status == 'REWORK':
            col3_rework.append(order)
        elif order.status == 'WAITING_QC':
            if order.start_date < current_monday:
                col2_overdue.append(order)
            else:
                col1_current.append(order)

    branches = MfgBranch.objects.all().order_by('name')
    teams = ProductionTeam.objects.all().order_by('name')

    context = {
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
        'can_return_control': is_control_viewer,
        'orders': orders,
        'col1_current': col1_current,
        'col2_overdue': col2_overdue,
        'col3_rework': col3_rework,
        'str_current_week': str_current_week,
        'branches': branches, 'teams': teams,
        'search_q': search_q, 'search_branch': search_branch, 'search_team': search_team,
    }

    if is_manager or is_supervisor:
        return render(request, 'dashboards/qc/supervisor.html', context)
    else:
        return render(request, 'dashboards/qc/staff.html', context)


# ==========================================
# 🌟 กระดานคิวงานแจ้งซ่อม (Service Board)
# ==========================================
@login_required
def service_board(request):
    tickets = ServiceTicket.objects.select_related('production_order', 'salesperson', 'production_team').all().order_by('-created_at')

    col1_pending, col2_inprogress, col3_completed = [], [], []

    completed_count = 0
    for t in tickets:
        if t.status in ['PENDING', 'WAITING_APPROVAL']:
            col1_pending.append(t)
        elif t.status == 'IN_PROGRESS':
            col2_inprogress.append(t)
        elif t.status in ['COMPLETED', 'CANCELLED']:
            if completed_count < 30:
                col3_completed.append(t)
                completed_count += 1

    teams = ProductionTeam.objects.all().order_by('name')

    return render(request, 'manufacturing/service_board.html', {
        'col1_pending': col1_pending, 'col2_inprogress': col2_inprogress,
        'col3_completed': col3_completed, 'teams': teams,
        'can_return_control': _is_control_or_planner_user(request.user),
    })


# ==========================================
# 🌟 กระดานออกแบบและประเมินราคา (Blueprint Dashboard)
# ==========================================
@login_required
def blueprint_dashboard(request):
    from manufacturing.models import BlueprintClaim, BOM, BlueprintRequest
    from hr.models import Employee

    user_groups = list(request.user.groups.values_list('name', flat=True))
    current_emp = getattr(request.user, 'employee', None)
    is_control_viewer = _is_control_or_planner_user(request.user)

    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups or is_control_viewer
    is_supervisor = 'Supervisor_Team' in user_groups and ('Blueprint_Team' in user_groups or 'Blueprint' in user_groups)

    blueprint_staff_list = Employee.objects.select_related('user').filter(
        Q(user__groups__name__in=['Blueprint_Team', 'Blueprint']) |
        Q(department__name__icontains='แบบ') |
        Q(department__name__icontains='ดีไซน์')
    ).exclude(status='resigned').distinct().order_by('first_name')

    waiting_blueprint_jobs = ProductionOrder.objects.select_related(
        'product', 'salesperson', 'salesperson__branch', 'quotation_ref', 'blueprint_assignee'
    ).prefetch_related('materials', 'blueprint_logs').filter(
        status='WAITING_BLUEPRINT', is_closed=False
    ).order_by('start_date', '-id')

    waiting_approval_jobs = ProductionOrder.objects.select_related(
        'product', 'salesperson', 'salesperson__branch', 'quotation_ref', 'blueprint_assignee'
    ).prefetch_related('materials', 'blueprint_logs').filter(
        status='PLANNED', is_closed=False
    ).order_by('start_date', '-id')

    bpr_qs = BlueprintRequest.objects.select_related(
        'quotation', 'product', 'requested_by', 'requested_by__department', 'assigned_to', 'approved_by'
    ).prefetch_related('bom_items__raw_material', 'chat_messages')

    bpr_waiting_design = bpr_qs.filter(status__in=['PENDING_ASSIGN', 'IN_DESIGN', 'REJECTED']).order_by('-created_at')
    bpr_waiting_review = bpr_qs.filter(status='WAITING_REVIEW').order_by('-created_at')
    bpr_history = bpr_qs.filter(status='APPROVED').order_by('-approved_at')[:50]

    if not (is_manager or is_supervisor):
        if current_emp:
            waiting_blueprint_jobs = waiting_blueprint_jobs.filter(blueprint_assignee=current_emp)
            waiting_approval_jobs = waiting_approval_jobs.filter(blueprint_assignee=current_emp)
            bpr_waiting_design = bpr_waiting_design.filter(
                assigned_to=current_emp, status__in=['IN_DESIGN', 'REJECTED']
            )
            bpr_waiting_review = bpr_waiting_review.filter(assigned_to=current_emp)
            bpr_history = bpr_qs.filter(status='APPROVED', assigned_to=current_emp).order_by('-approved_at')[:50]
        else:
            waiting_blueprint_jobs = ProductionOrder.objects.none()
            waiting_approval_jobs = ProductionOrder.objects.none()
            bpr_waiting_design = BlueprintRequest.objects.none()
            bpr_waiting_review = BlueprintRequest.objects.none()
            bpr_history = BlueprintRequest.objects.none()

    history_jobs_qs = ProductionOrder.objects.select_related(
        'product', 'salesperson', 'salesperson__branch', 'blueprint_approved_by', 'blueprint_claim', 'blueprint_assignee'
    ).filter(blueprint_approved_at__isnull=False)

    if not (is_manager or is_supervisor) and current_emp:
        history_jobs_qs = history_jobs_qs.filter(
            Q(blueprint_assignee=current_emp) | Q(blueprint_approved_by=current_emp)
        )

    history_jobs = history_jobs_qs.order_by('-blueprint_approved_at')[:50]
    master_bom_count = BOM.objects.count()

    total_waiting_design = waiting_blueprint_jobs.count() + bpr_waiting_design.count()
    total_waiting_review = waiting_approval_jobs.count() + bpr_waiting_review.count()
    total_history_count = history_jobs_qs.count() + (
        BlueprintRequest.objects.filter(status='APPROVED').count()
        if (is_manager or is_supervisor)
        else (BlueprintRequest.objects.filter(status='APPROVED', assigned_to=current_emp).count() if current_emp else 0)
    )

    context = {
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
        'can_return_control': is_control_viewer,
        'blueprint_staff_list': blueprint_staff_list,
        'kpi_waiting_blueprint': total_waiting_design,
        'kpi_waiting_bom': total_waiting_review,
        'waiting_blueprint_jobs': waiting_blueprint_jobs,
        'waiting_approval_jobs': waiting_approval_jobs,
        'bpr_waiting_design': bpr_waiting_design,
        'bpr_waiting_review': bpr_waiting_review,
        'bpr_history': bpr_history,
        'history_jobs': history_jobs,
        'kpi_history_total': total_history_count,
        'master_bom_count': master_bom_count,
    }

    if is_manager or is_supervisor:
        claim_filter = {
            'status__in': ['WAITING_MATERIALS', 'WAITING_INVENTORY', 'IN_PROGRESS', 'WAITING_QC', 'REWORK', 'COMPLETED'],
            'blueprint_claim__isnull': True,
        }
        if not is_manager and current_emp:
            claim_filter['blueprint_approved_by'] = current_emp

        claimable_jobs = ProductionOrder.objects.select_related(
            'salesperson', 'quotation_ref', 'quotation_ref__invoice'
        ).filter(**claim_filter, quotation_ref__invoice__isnull=False).order_by('start_date')

        waiting_invoice_jobs = ProductionOrder.objects.select_related(
            'salesperson', 'quotation_ref'
        ).filter(**claim_filter, quotation_ref__invoice__isnull=True).order_by('start_date')

        claims_qs = BlueprintClaim.objects.all() if is_manager else BlueprintClaim.objects.filter(employee=current_emp)

        context.update({
            'kpi_claimable': claimable_jobs.count(),
            'kpi_history': total_history_count,
            'claimable_jobs': claimable_jobs,
            'waiting_invoice_jobs': waiting_invoice_jobs,
            'claims': claims_qs.order_by('-created_at')[:20],
        })
        return render(request, 'dashboards/blueprint/supervisor.html', context)
    else:
        return render(request, 'dashboards/blueprint/staff.html', context)


# ==========================================
# 🌟 กระดานแผนกจัดซื้อ (Purchasing Dashboard — เชื่อมครบวงจร JOB -> PPO -> PO -> GR)
# ==========================================
@login_required
def purchasing_dashboard(request):
    from purchasing.models import PurchasePreparation, PurchaseOrder

    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_control_viewer = _is_control_or_planner_user(request.user)
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = ('Supervisor_Team' in user_groups and ('Purchasing_Team' in user_groups or 'Purchasing' in user_groups)) or is_control_viewer

    # 🌟 ระบบกู้คืนอัตโนมัติ (Self-Healing):
    # หากมีใบ PPO ที่เพิ่งกดสร้างจากระบบเดิม (ทำให้ JOB ถูกติ๊ก is_materials_ordered=True ไปก่อนเวลา ทั้งที่ยังไม่มีใบ PO จริง)
    # ให้ปลดล็อกกลับมาเป็นรอออก PO (PENDING) ทันที เพื่อไม่ให้งานหาย!
    recent_ppos = PurchasePreparation.objects.prefetch_related('production_orders').order_by('-id')[:30]
    for ppo_chk in recent_ppos:
        has_active_po = PurchaseOrder.objects.filter(ppo_ref=ppo_chk.code).exclude(status='CANCELLED').exists()
        if not has_active_po and ppo_chk.production_orders.filter(status='WAITING_MATERIALS', is_closed=False).exists():
            ppo_chk.production_orders.filter(status='WAITING_MATERIALS', is_closed=False).update(is_materials_ordered=False)
            if ppo_chk.status == 'DRAFT':
                ppo_chk.status = 'PENDING'
                ppo_chk.save(update_fields=['status'])

    # 1. รายการใบสั่งผลิต (JOB) ที่เพิ่งส่งมาจากฝ่ายแบบแปลน (ยังไม่ได้มัดรวมเข้าใบ PPO)
    available_jobs = ProductionOrder.objects.select_related(
        'product', 'salesperson', 'quotation_ref', 'branch', 'production_team'
    ).filter(
        status='WAITING_MATERIALS',
        is_materials_ordered=False,
        is_closed=False
    ).filter(
        Q(ppo_ref__isnull=True) | Q(ppo_ref='')
    ).order_by('start_date', 'code')

    # 2. รายการใบเตรียมสั่งซื้อ (PPO) ที่มัดรวมแล้ว รอเปิดใบสั่งซื้อ (PO) ให้ร้านค้า
    pending_ppos_qs = PurchasePreparation.objects.select_related('created_by').prefetch_related(
        'production_orders__product'
    ).filter(
        Q(production_orders__status='WAITING_MATERIALS', production_orders__is_materials_ordered=False, production_orders__is_closed=False) |
        Q(status='PENDING')
    ).exclude(status__in=['COMPLETED', 'CANCELLED']).distinct().order_by('-created_at')

    for p in pending_ppos_qs:
        p.po_count = PurchaseOrder.objects.filter(ppo_ref=p.code).exclude(status='CANCELLED').count()

    # 3. ใบสั่งซื้อ (PO) ที่รออนุมัติ (DRAFT) และที่อนุมัติแล้วรอของเข้าคลัง (GR)
    draft_pos = PurchaseOrder.objects.select_related('supplier', 'buyer').filter(
        status='DRAFT'
    ).order_by('-created_at')

    waiting_gr_pos = PurchaseOrder.objects.select_related('supplier', 'buyer').filter(
        status='APPROVED',
        receipt_status__in=['PENDING', 'PARTIAL']
    ).order_by('expected_date', '-created_at')

    completed_pos_count = PurchaseOrder.objects.filter(
        status='APPROVED',
        receipt_status='COMPLETED'
    ).count()

    context = {
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
        'can_return_control': is_control_viewer,
        'kpi_waiting_jobs': available_jobs.count(),
        'kpi_pending_ppo': pending_ppos_qs.count(),
        'kpi_draft_po': draft_pos.count(),
        'kpi_waiting_gr': waiting_gr_pos.count(),
        'kpi_completed_po': completed_pos_count,
        'available_jobs': available_jobs,
        'pending_ppos': pending_ppos_qs,
        'draft_pos': draft_pos,
        'waiting_gr_pos': waiting_gr_pos,
    }

    if is_manager or is_supervisor:
        return render(request, 'dashboards/purchasing/supervisor.html', context)
    else:
        return render(request, 'dashboards/purchasing/staff.html', context)


# ==========================================
# 🌟 กระดานแผนกคลังสินค้า (เชื่อมเข้าสู่ Unified Inventory Command Center ที่เดียว)
# ==========================================
@login_required
def inventory_dashboard(request):
    from inventory.views import inventory_dashboard as unified_inventory_dashboard
    return unified_inventory_dashboard(request)


# ==========================================
# 🌟 กระดานแผนกจัดส่งสินค้า (Logistics Board — ซ่อมรวมร่างสมบูรณ์ 100%)
# ==========================================
@login_required
def logistics_board(request):
    user_groups = list(request.user.groups.values_list('name', flat=True))
    is_control_viewer = _is_control_or_planner_user(request.user)
    is_manager = request.user.is_superuser or 'Manager_Team' in user_groups or 'Executive' in user_groups
    is_supervisor = ('Supervisor_Team' in user_groups and ('Logistics_Team' in user_groups or 'Logistics' in user_groups)) or is_control_viewer

    orders = ProductionOrder.objects.select_related(
        'product', 'branch', 'production_team', 'salesperson', 'transporter',
        'delivery_status', 'quotation_ref', 'logistics_claim'
    ).filter(
        Q(status='COMPLETED') | Q(status='WAITING_QC') | Q(is_onsite=True),
        is_closed=False
    ).order_by('delivery_date', '-id')

    col1_pending, col2_delivering, col3_delivered = [], [], []

    for order in orders:
        order.actual_balance = Decimal('0')
        if order.quotation_ref:
            inv = None
            if hasattr(order.quotation_ref, 'invoice_set'):
                inv = order.quotation_ref.invoice_set.first()
            elif hasattr(order.quotation_ref, 'invoice'):
                inv = order.quotation_ref.invoice

            if inv:
                order.actual_balance = getattr(inv, 'balance_amount', Decimal('0'))
            else:
                grand_total = getattr(order.quotation_ref, 'grand_total', Decimal('0'))
                deposit = getattr(order.quotation_ref, 'deposit_amount', Decimal('0'))
                order.actual_balance = getattr(order.quotation_ref, 'balance_due', grand_total - deposit)

        if order.transporter is None:
            col1_pending.append(order)
        elif order.delivery_status and order.delivery_status.name in ['ส่งมอบสำเร็จ', 'ลูกค้าเซ็นรับแล้ว', 'จัดส่งเรียบร้อย']:
            col3_delivered.append(order)
        else:
            col2_delivering.append(order)

    my_delivering_jobs = []
    if not (is_manager or is_supervisor):
        emp = getattr(request.user, 'employee', None)
        if emp and emp.first_name:
            for job in col2_delivering:
                if job.transporter and job.transporter.driver_name and emp.first_name in job.transporter.driver_name:
                    my_delivering_jobs.append(job)
        if not my_delivering_jobs:
            my_delivering_jobs = col2_delivering

    transporters = Transporter.objects.all().order_by('name')
    delivery_statuses = DeliveryStatus.objects.all().order_by('name')
    claims = LogisticsClaim.objects.all().order_by('-created_at')[:20]

    context = {
        'is_manager': is_manager,
        'is_supervisor': is_supervisor,
        'can_return_control': is_control_viewer,
        'orders': orders,
        'col1_pending': col1_pending,
        'col2_delivering': col2_delivering,
        'col3_delivered': col3_delivered,
        'my_delivering_jobs': my_delivering_jobs,
        'transporters': transporters,
        'delivery_statuses': delivery_statuses,
        'claims': claims,
    }

    if is_manager or is_supervisor:
        return render(request, 'dashboards/logistics/supervisor.html', context)
    else:
        return render(request, 'dashboards/logistics/staff.html', context)