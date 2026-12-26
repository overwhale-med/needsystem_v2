from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from .models import (
    POSOrder, POSOrderItem, Quotation, QuotationItem,
    UpsaleCategory, UpsaleCatalog, QuotationUpsale,
    CustomerLead, Appointment,
    Invoice, InvoicePayment,
    CommissionTicket, CommissionClaim,
    QuotationPriceChat, QuotationPriceChatRead
)

class POSItemInline(admin.TabularInline):
    model = POSOrderItem
    extra = 1
    readonly_fields = ('total_price',)

@admin.register(POSOrder)
class POSOrderAdmin(admin.ModelAdmin):
    list_display = ('code', 'employee', 'customer', 'total_amount', 'status', 'is_commission_calculated', 'created_at')
    list_filter = ('status', 'is_commission_calculated', 'created_at', 'employee')
    search_fields = ('code', 'employee__first_name', 'customer__name')
    inlines = [POSItemInline]
    readonly_fields = ('is_commission_calculated',)

class QuotationItemInline(admin.TabularInline):
    model = QuotationItem
    extra = 1

class QuotationUpsaleInline(admin.TabularInline):
    model = QuotationUpsale
    extra = 1

class QuotationPriceChatInline(admin.TabularInline):
    model = QuotationPriceChat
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

@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = ('code', 'date', 'customer', 'grand_total', 'status')
    search_fields = ('code', 'customer_name', 'customer__name')
    inlines = [QuotationItemInline, QuotationUpsaleInline, QuotationPriceChatInline]
    list_filter = ('status', 'date')

# 🌟 จัดการหมวดหมู่ Upsale 🌟
@admin.register(UpsaleCategory)
class UpsaleCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active')
    search_fields = ('name',)

# 🌟 จัดการรายการ Upsale 🌟
@admin.register(UpsaleCatalog)
class UpsaleCatalogAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'default_price', 'unit', 'is_active')
    search_fields = ('name',)
    list_filter = ('category', 'is_active')
    list_editable = ('default_price', 'is_active')

# ==========================================
# 🌟 ระบบ CRM และ นัดหมาย (แสดงผลใน Admin)
# ==========================================
@admin.register(CustomerLead)
class CustomerLeadAdmin(admin.ModelAdmin):
    list_display = ('code', 'customer_name', 'phone', 'channel', 'status', 'employee', 'created_at')
    list_filter = ('status', 'channel', 'employee')
    search_fields = ('code', 'customer_name', 'phone', 'requirements')
    ordering = ('-created_at',)
    list_per_page = 20

@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('appointment_date', 'lead', 'appointment_type', 'status', 'employee')
    list_filter = ('status', 'appointment_type', 'employee')
    search_fields = ('lead__customer_name', 'lead__code', 'details')
    ordering = ('-appointment_date',)
    list_per_page = 20

# ==========================================
# 🌟 ระบบจัดการใบเสร็จ / บิลขาย (DLN-...) 🌟
# ==========================================
class InvoicePaymentInline(admin.TabularInline):
    model = InvoicePayment
    extra = 0

@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('code', 'customer', 'date', 'grand_total', 'balance_amount', 'status')
    search_fields = ('code', 'customer__name')
    list_filter = ('status', 'date')
    inlines = [InvoicePaymentInline]

# ==========================================
# 💸 ระบบจัดการใบเบิกผลตอบแทนและสิทธิ์คอมมิชชัน (บ้านน็อคดาวน์)
# ==========================================
@admin.register(CommissionClaim)
class CommissionClaimAdmin(admin.ModelAdmin):
    list_display = ('code', 'claim_type', 'requester', 'total_amount', 'status', 'paid_at', 'created_at')
    list_filter = ('status', 'claim_type', 'created_at')
    search_fields = ('code', 'requester__first_name', 'account_name')
    ordering = ('-created_at',)

@admin.register(CommissionTicket)
class CommissionTicketAdmin(admin.ModelAdmin):
    list_display = ('code', 'ticket_type', 'commission_amount', 'status', 'quotation_ref', 'invoice_ref', 'claim_ref')
    list_filter = ('status', 'ticket_type', 'created_at')
    search_fields = ('code', 'quotation_ref__code', 'invoice_ref__code', 'claim_ref__code')
    ordering = ('-created_at',)

# ==========================================
# 💬 ประวัติแชทปรึกษา/ต่อรองราคาขาย (โหมดหลักฐาน อ่านอย่างเดียว)
# ==========================================
@admin.register(QuotationPriceChat)
class QuotationPriceChatAdmin(admin.ModelAdmin):
    list_display = ('created_at_display', 'qt_code_badge', 'customer_display', 'sender_display', 'role_badge', 'short_message', 'attachment_link')
    list_filter = ('sender_role', 'created_at')
    search_fields = ('quotation__code', 'quotation__customer_name', 'sender_employee__first_name', 'sender_user__username', 'message')
    readonly_fields = ('quotation', 'sender_user', 'sender_employee', 'sender_role', 'message', 'attachment', 'created_at')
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

    @admin.display(description="ใบเสนอราคา", ordering='quotation__code')
    def qt_code_badge(self, obj):
        return format_html(
            '<span style="background:#065f46; color:#fff; padding:3px 8px; border-radius:6px; font-weight:700; font-size:12px;">{}</span>',
            obj.quotation.code
        )

    @admin.display(description="ลูกค้า")
    def customer_display(self, obj):
        return obj.quotation.customer_name or "-"

    @admin.display(description="ผู้ส่ง")
    def sender_display(self, obj):
        if obj.sender_employee:
            return f"{obj.sender_employee.first_name} {obj.sender_employee.last_name}".strip()
        return obj.sender_user.username if obj.sender_user else "-"

    @admin.display(description="บทบาท", ordering='sender_role')
    def role_badge(self, obj):
        colors = {
            'MANAGER': ('#fee2e2', '#b91c1c'),
            'SUPERVISOR': ('#dbeafe', '#1d4ed8'),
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

@admin.register(QuotationPriceChatRead)
class QuotationPriceChatReadAdmin(admin.ModelAdmin):
    list_display = ('quotation', 'user', 'last_read_display')
    search_fields = ('quotation__code', 'user__username', 'user__first_name')
    readonly_fields = ('quotation', 'user', 'last_read_at')
    ordering = ('-last_read_at',)

    def has_add_permission(self, request):
        return False

    @admin.display(description="เปิดอ่านล่าสุดเมื่อ", ordering='last_read_at')
    def last_read_display(self, obj):
        return timezone.localtime(obj.last_read_at).strftime('%d/%m/%Y %H:%M')