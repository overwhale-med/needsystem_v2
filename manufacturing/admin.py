from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from .models import (
    ProductionOrder, ProductionOrderMaterial, BOM, BOMItem, Branch,
    MfgBranch, Salesperson, ProductionStatus, ProductionTeam,
    DeliveryStatus, Transporter, QCInspectionLog, BlueprintClaim,
    BlueprintLog, BlueprintClaimSplit, LogisticsClaim,
    QCReceiptDoc, QCPassedMedia, QCFailedMedia, MasterExpenseClaim,
    ServiceTicketMedia, DeliveryMedia,
    ServiceTicket, ServiceLaborClaim, ServiceCategory,
    BlueprintRequest, BlueprintRequestItem, BlueprintRequestMessage, BlueprintRequestChatRead
)

class ProductionOrderMaterialInline(admin.TabularInline):
    model = ProductionOrderMaterial
    extra = 1

class BOMItemInline(admin.TabularInline):
    model = BOMItem
    extra = 1

@admin.register(ProductionOrder)
class ProductionOrderAdmin(admin.ModelAdmin):
    list_display = ('code', 'product', 'start_date', 'status', 'is_onsite', 'is_closed')
    list_filter = ('status', 'is_closed', 'is_onsite', 'branch')
    search_fields = ('code', 'customer_name')
    inlines = [ProductionOrderMaterialInline]

@admin.register(BOM)
class BOMAdmin(admin.ModelAdmin):
    list_display = ('product', 'name')
    search_fields = ('product__name', 'name')
    inlines = [BOMItemInline]

# ==========================================
# 🌟 การลงทะเบียนข้อมูลพื้นฐาน (Master Data) 🌟
# ==========================================
@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)

@admin.register(MfgBranch)
class MfgBranchAdmin(admin.ModelAdmin):
    list_display = ('name', 'weekly_quota')
    search_fields = ('name',)

@admin.register(Salesperson)
class SalespersonAdmin(admin.ModelAdmin):
    list_display = ('name', 'branch')
    list_filter = ('branch',)
    search_fields = ('name',)

@admin.register(ProductionStatus)
class ProductionStatusAdmin(admin.ModelAdmin):
    list_display = ('name', 'sequence')
    ordering = ('sequence',)

@admin.register(ProductionTeam)
class ProductionTeamAdmin(admin.ModelAdmin):
    list_display = ('name',)

@admin.register(DeliveryStatus)
class DeliveryStatusAdmin(admin.ModelAdmin):
    list_display = ('name',)

# ==========================================
# 🌟 การลงทะเบียนตารางบันทึกข้อมูล (Logs & Claims) 🌟
# ==========================================
@admin.register(QCInspectionLog)
class QCInspectionLogAdmin(admin.ModelAdmin):
    list_display = ('production_order', 'round_number', 'status', 'inspector', 'inspected_at')
    list_filter = ('status', 'inspected_at')
    search_fields = ('production_order__code', 'inspector__first_name')

@admin.register(BlueprintClaim)
class BlueprintClaimAdmin(admin.ModelAdmin):
    list_display = ('code', 'employee', 'total_jobs', 'total_amount', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('code', 'employee__first_name')

@admin.register(DeliveryMedia)
class DeliveryMediaAdmin(admin.ModelAdmin):
    list_display = ('production_order', 'uploaded_at')
    list_filter = ('uploaded_at',)
    search_fields = ('production_order__code',)

# ==========================================
# 🌟 ส่วนการจัดการระบบขนส่ง (Logistics) 🌟
# ==========================================
@admin.register(Transporter)
class TransporterAdmin(admin.ModelAdmin):
    list_display = ('name', 'driver_name', 'vehicle_plate', 'delivery_fee')
    search_fields = ('name', 'driver_name', 'vehicle_plate')
    fields = ('name', 'driver_name', 'vehicle_plate', 'address', 'bank_account', 'id_card_image', 'delivery_fee')

@admin.register(LogisticsClaim)
class LogisticsClaimAdmin(admin.ModelAdmin):
    list_display = ('code', 'transporter', 'total_jobs', 'total_amount', 'status', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('code', 'transporter__name')
    readonly_fields = ('created_at',)

# ==========================================
# 🌟 แสดงใบรับสินค้าสำเร็จรูป (จาก QC) ใน Admin
# ==========================================
@admin.register(QCReceiptDoc)
class QCReceiptDocAdmin(admin.ModelAdmin):
    list_display = ('doc_no', 'production_order', 'product', 'quantity', 'created_by', 'created_at')
    list_filter = ('created_at', 'created_by')
    search_fields = ('doc_no', 'production_order__code', 'product__name')
    readonly_fields = ('created_at',)
    ordering = ('-created_at',)

@admin.register(MasterExpenseClaim)
class MasterExpenseClaimAdmin(admin.ModelAdmin):
    list_display = ('code', 'requester', 'total_amount', 'status', 'created_at')
    search_fields = ('code', 'requester__first_name')
    list_filter = ('status',)

# ==========================================
# 🌟 ส่วนการจัดการระบบแจ้งซ่อม (After-Sales Service) 🌟
# ==========================================
@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name',)

@admin.register(ServiceTicket)
class ServiceTicketAdmin(admin.ModelAdmin):
    list_display = ('code', 'production_order', 'salesperson', 'issue_category', 'status', 'created_at')
    list_filter = ('status', 'issue_category', 'urgency', 'is_warranty')
    search_fields = ('code', 'production_order__customer_name', 'customer_phone')
    readonly_fields = ('created_at', 'updated_at')

@admin.register(ServiceLaborClaim)
class ServiceLaborClaimAdmin(admin.ModelAdmin):
    list_display = ('code', 'service_ticket', 'technician_name', 'amount', 'status')
    list_filter = ('status',)
    search_fields = ('code', 'technician_name', 'service_ticket__code')

# ==========================================
# 🌟 ส่วนการจัดการ Blueprint Log 🌟
# ==========================================
@admin.register(BlueprintLog)
class BlueprintLogAdmin(admin.ModelAdmin):
    list_display = ('production_order', 'action', 'employee', 'created_at')
    list_filter = ('created_at', 'employee')
    search_fields = ('production_order__code', 'action')

# ==========================================
# 🌟 ส่วนการจัดการ คลังรูปภาพ QC 🌟
# ==========================================
@admin.register(QCPassedMedia)
class QCPassedMediaAdmin(admin.ModelAdmin):
    list_display = ('production_order', 'uploaded_by', 'uploaded_at')
    list_filter = ('uploaded_at', 'uploaded_by')
    search_fields = ('production_order__code',)

@admin.register(QCFailedMedia)
class QCFailedMediaAdmin(admin.ModelAdmin):
    list_display = ('qc_log', 'uploaded_at')
    list_filter = ('uploaded_at',)
    search_fields = ('qc_log__production_order__code',)

# ==========================================
# 🌟 ส่วนการจัดการ คลังสื่อแจ้งซ่อม 🌟
# ==========================================
@admin.register(ServiceTicketMedia)
class ServiceTicketMediaAdmin(admin.ModelAdmin):
    list_display = ('ticket', 'media_type', 'uploaded_at')
    list_filter = ('media_type', 'uploaded_at')
    search_fields = ('ticket__code',)

# ==========================================
# 🌟 ส่วนการจัดการ ส่วนแบ่งใบเบิกผลงาน 🌟
# ==========================================
@admin.register(BlueprintClaimSplit)
class BlueprintClaimSplitAdmin(admin.ModelAdmin):
    list_display = ('claim', 'employee', 'role_name', 'percentage', 'amount')
    list_filter = ('role_name',)
    search_fields = ('claim__code', 'employee__first_name')

# ==========================================
# 📐 คำขอออกแบบก่อนมัดจำ (BPR) & ประวัติแชทแบบแปลน (โหมดหลักฐาน อ่านอย่างเดียว)
# ==========================================
class BlueprintRequestItemInline(admin.TabularInline):
    model = BlueprintRequestItem
    extra = 0

class BlueprintRequestMessageInline(admin.TabularInline):
    model = BlueprintRequestMessage
    extra = 0
    fields = ('created_at_formatted', 'sender_employee', 'sender_role', 'message', 'attachment')
    readonly_fields = ('created_at_formatted', 'sender_employee', 'sender_role', 'message', 'attachment')
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="วันเวลา")
    def created_at_formatted(self, obj):
        if obj.created_at:
            return timezone.localtime(obj.created_at).strftime('%d/%m/%Y %H:%M')
        return "-"

@admin.register(BlueprintRequest)
class BlueprintRequestAdmin(admin.ModelAdmin):
    list_display = ('code', 'quotation', 'custom_model_name', 'request_type', 'requested_by', 'assigned_to', 'status', 'rm_cost_display', 'suggested_price_display')
    list_filter = ('status', 'request_type', 'created_at')
    search_fields = ('code', 'quotation__code', 'custom_model_name', 'quotation__customer_name')
    inlines = [BlueprintRequestItemInline, BlueprintRequestMessageInline]
    ordering = ('-created_at',)

    @admin.display(description="ต้นทุน BOM")
    def rm_cost_display(self, obj):
        return f"฿ {obj.estimated_rm_cost:,.2f}"

    @admin.display(description="ราคาขายเบื้องต้น")
    def suggested_price_display(self, obj):
        return f"฿ {obj.suggested_selling_price:,.2f}"

@admin.register(BlueprintRequestMessage)
class BlueprintRequestMessageAdmin(admin.ModelAdmin):
    list_display = ('created_at_display', 'bpr_code_badge', 'qt_code_display', 'sender_display', 'role_badge', 'short_message', 'attachment_link')
    list_filter = ('sender_role', 'created_at')
    search_fields = ('request__code', 'request__quotation__code', 'sender_employee__first_name', 'sender_user__username', 'message')
    readonly_fields = ('request', 'sender_user', 'sender_employee', 'sender_role', 'message', 'attachment', 'created_at')
    ordering = ('-created_at',)
    list_per_page = 30

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="วันเวลาที่ส่ง", ordering='created_at')
    def created_at_display(self, obj):
        return timezone.localtime(obj.created_at).strftime('%d/%m/%Y %H:%M')

    @admin.display(description="รหัส BPR", ordering='request__code')
    def bpr_code_badge(self, obj):
        return format_html(
            '<span style="background:#7c3aed; color:#fff; padding:3px 8px; border-radius:6px; font-weight:700; font-size:12px;">{}</span>',
            obj.request.code
        )

    @admin.display(description="ใบเสนอราคา")
    def qt_code_display(self, obj):
        return obj.request.quotation.code

    @admin.display(description="ผู้ส่ง")
    def sender_display(self, obj):
        if obj.sender_employee:
            return f"{obj.sender_employee.first_name} {obj.sender_employee.last_name}".strip()
        return obj.sender_user.username if obj.sender_user else "-"

    @admin.display(description="บทบาท", ordering='sender_role')
    def role_badge(self, obj):
        colors = {
            'BLUEPRINT': ('#e0f2fe', '#0369a1'),
            'MANAGER': ('#fee2e2', '#b91c1c'),
            'SALES': ('#fef3c7', '#b45309'),
        }
        bg, fg = colors.get(obj.sender_role, ('#f1f5f9', '#334155'))
        return format_html(
            '<span style="background:{}; color:{}; padding:2px 8px; border-radius:999px; font-weight:700; font-size:11px;">{}</span>',
            bg, fg, obj.get_sender_role_display()
        )

    @admin.display(description="ข้อความ")
    def short_message(self, obj):
        if not obj.message:
            return "-"
        return obj.message[:70] + ("..." if len(obj.message) > 70 else "")

    @admin.display(description="ไฟล์แนบ")
    def attachment_link(self, obj):
        if obj.attachment:
            return format_html('<a href="{}" target="_blank" style="font-weight:700; color:#0284c7;">📎 เปิดดูไฟล์</a>', obj.attachment.url)
        return "-"

@admin.register(BlueprintRequestChatRead)
class BlueprintRequestChatReadAdmin(admin.ModelAdmin):
    list_display = ('request', 'user', 'last_read_display')
    search_fields = ('request__code', 'request__quotation__code', 'user__username')
    readonly_fields = ('request', 'user', 'last_read_at')
    ordering = ('-last_read_at',)

    def has_add_permission(self, request):
        return False

    @admin.display(description="เปิดอ่านล่าสุดเมื่อ", ordering='last_read_at')
    def last_read_display(self, obj):
        return timezone.localtime(obj.last_read_at).strftime('%d/%m/%Y %H:%M')