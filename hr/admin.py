from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html
from .models import (
    Employee, Department, Division, Position, EmployeeType,
    Attendance, LeaveRequest, Payslip, CommissionLog
)

admin.site.site_header = "NEED System Administration"
admin.site.site_title = "NEED System Portal"
admin.site.index_title = "ระบบจัดการข้อมูลหลังบ้าน"


# 🌟 ตัวกรองเลือกดูตาม "ฝ่ายหลักที่สังกัด" สำหรับหน้าข้อมูลแผนกย่อย
class DivisionParentFilter(admin.SimpleListFilter):
    title = 'สังกัดฝ่ายหลัก'
    parameter_name = 'division_id'

    def lookups(self, request, model_admin):
        divisions = Department.objects.filter(parent__isnull=True).order_by('name')
        return [(d.id, f"{d.name} ({d.code})" if d.code else d.name) for d in divisions]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(parent_id=self.value())
        return queryset


# 1. จัดการพนักงาน
@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('emp_id', 'first_name', 'last_name', 'department', 'business_rank', 'status')
    list_filter = ('department', 'business_rank', 'status', 'emp_type')
    search_fields = ('first_name', 'last_name', 'emp_id')
    ordering = ('emp_id',)

    fieldsets = (
        ('ข้อมูลทั่วไป', {'fields': (('emp_id', 'user'), ('status', 'emp_type'), ('photo', 'signature'))}),
        ('ประวัติส่วนตัว', {'fields': (('prefix', 'first_name', 'last_name', 'nickname'), ('gender', 'birth_date'), 'id_card', 'phone', 'address')}),
        ('การทำงาน', {'fields': (('department', 'position'), 'production_team', ('start_date', 'resign_date'))}),
        ('โครงสร้างทีม & ระดับ (Sales Team)', {
            'fields': (
                ('business_rank', 'commission_rate'),
                'introducer'
            )
        }),
        ('บัญชีเงินเดือน', {
            'fields': ('salary', 'bank_account_no', 'social_security_id'),
            'classes': ('collapse',)
        }),
        ('บัญชีรับค่าคอมมิชชั่น', {
            'fields': (('bank_name', 'bank_account'),),
            'classes': ('collapse',)
        }),
    )


# 2. Master Data: แยกเมนู "ข้อมูลฝ่าย" และ "ข้อมูลแผนก" ออกจากกันชัดเจน
@admin.register(Division)
class DivisionAdmin(admin.ModelAdmin):
    """เมนู 'ข้อมูลฝ่าย' — แสดงเฉพาะฝ่ายหลัก (parent เป็น Null)"""
    list_display = ('name', 'code_badge', 'sub_dept_count', 'status_badge')
    search_fields = ('name', 'code')
    fields = ('name', 'code')

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .filter(parent__isnull=True)
            .annotate(dept_total=Count('sub_departments'))
            .order_by('name')
        )

    def save_model(self, request, obj, form, change):
        obj.parent = None
        super().save_model(request, obj, form, change)

    @admin.display(description="โค้ดย่อ", ordering='code')
    def code_badge(self, obj):
        if obj.code:
            return format_html(
                '<span style="background-color: #1e293b; color: #ffffff; padding: 3px 10px; '
                'border-radius: 6px; font-weight: 700; font-size: 12px; letter-spacing: 0.5px;">{}</span>',
                obj.code
            )
        return format_html('<span style="color: #94a3b8;">-</span>')

    @admin.display(description="จำนวนแผนกในสังกัด", ordering='dept_total')
    def sub_dept_count(self, obj):
        return format_html(
            '<span style="background-color: #f1f5f9; color: #334155; padding: 3px 10px; '
            'border-radius: 999px; font-weight: 600; font-size: 12px;">{} แผนก</span>',
            obj.dept_total
        )

    @admin.display(description="ระดับโครงสร้าง")
    def status_badge(self, obj):
        return format_html(
            '<span style="background-color: #fef3c7; color: #b45309; border: 1px solid #f59e0b; '
            'padding: 3px 10px; border-radius: 999px; font-weight: 700; font-size: 12px;">'
            '👑 ฝ่ายหลัก (Division)</span>'
        )


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    """เมนู 'ข้อมูลแผนก' — แสดงเฉพาะแผนกย่อย (parent ไม่เป็น Null)"""
    list_display = ('name', 'code_badge', 'parent_display')
    list_filter = (DivisionParentFilter,)
    search_fields = ('name', 'code', 'parent__name')
    fields = ('parent', 'name', 'code')

    def get_queryset(self, request):
        return (
            super().get_queryset(request)
            .select_related('parent')
            .filter(parent__isnull=False)
            .order_by('parent__name', 'name')
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "parent":
            kwargs["queryset"] = Department.objects.filter(parent__isnull=True).order_by('name')
            kwargs["required"] = True
            kwargs["label"] = "สังกัดฝ่ายหลัก"
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="โค้ดย่อ", ordering='code')
    def code_badge(self, obj):
        if obj.code:
            return format_html(
                '<span style="background-color: #0284c7; color: #ffffff; padding: 3px 10px; '
                'border-radius: 6px; font-weight: 700; font-size: 12px; letter-spacing: 0.5px;">{}</span>',
                obj.code
            )
        return format_html('<span style="color: #94a3b8;">-</span>')

    @admin.display(description="สังกัดฝ่ายหลัก", ordering='parent__name')
    def parent_display(self, obj):
        if obj.parent:
            if obj.parent.code:
                return format_html('<strong>{}</strong> <span style="color: #64748b;">({})</span>', obj.parent.name, obj.parent.code)
            return format_html('<strong>{}</strong>', obj.parent.name)
        return "-"


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ('title', 'department')
    list_filter = ('department',)

@admin.register(EmployeeType)
class EmployeeTypeAdmin(admin.ModelAdmin):
    pass

# 3. เวลาและการลา
@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ('date', 'employee', 'time_in', 'time_out', 'is_late', 'total_hours')
    list_filter = ('date', 'employee__department')
    date_hierarchy = 'date'

@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'start_date', 'status')
    list_filter = ('status', 'leave_type')
    actions = ['approve_leaves', 'reject_leaves']

    def approve_leaves(self, request, queryset): queryset.update(status='approved')
    def reject_leaves(self, request, queryset): queryset.update(status='rejected')

# 4. เงินเดือน (Payroll)
@admin.register(Payslip)
class PayslipAdmin(admin.ModelAdmin):
    list_display = ('employee', 'month_year_display', 'base_salary', 'net_salary', 'status')
    list_filter = ('year', 'month', 'status', 'employee__department')
    search_fields = ('employee__first_name', 'employee__emp_id')

    fieldsets = (
        ('ข้อมูลหลัก', {'fields': ('employee', ('month', 'year'), 'status', 'payment_date')}),
        ('รายได้ (Income)', {'fields': (('base_salary', 'ot_pay'), ('bonus', 'other_income'))}),
        ('รายหัก (Deduction)', {'fields': (('social_security', 'tax'), ('leave_deduction', 'other_deduction'))}),
        ('สรุปยอด (Net Total)', {'fields': ('net_salary', 'note')}),
    )
    readonly_fields = ('net_salary',)

    def month_year_display(self, obj):
        return f"{obj.get_month_display()} {obj.year}"
    month_year_display.short_description = "งวดเดือน"

@admin.register(CommissionLog)
class CommissionLogAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'amount', 'source_employee', 'level', 'sale_ref_id', 'created_at')
    list_filter = ('level', 'created_at')
    search_fields = ('recipient__first_name', 'sale_ref_id')