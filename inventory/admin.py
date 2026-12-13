from decimal import Decimal
from django.contrib import admin, messages
from django.utils.html import format_html
from django.urls import reverse
from .models import (
    Product, InventoryDoc, StockMovement, FinishedGood,
    RawMaterial, Category, RawMaterialCategory,
    SupplierPriceHistory, SubCategory
)
from manufacturing.models import QCReceiptDoc


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)


@admin.register(SubCategory)
class SubCategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)


@admin.register(RawMaterialCategory)
class RawMaterialCategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)
    search_fields = ('name',)


def show_image_preview(obj):
    if obj.image:
        return format_html('<img src="{}" style="width: 40px; height: 40px; object-fit: cover; border-radius: 4px;" />', obj.image.url)
    return "-"
show_image_preview.short_description = 'รูปสินค้า'


def show_barcode_btn(obj):
    url = reverse('print_barcode', args=[obj.id])
    return format_html('<a href="{}" target="_blank" style="background:#333; color:#fff; padding:3px 8px; border-radius:3px; text-decoration:none;">🏷️ Print</a>', url)
show_barcode_btn.short_description = 'Barcode'


@admin.action(description="🧹 โอนประวัติ/สต็อกของรหัส -JOB ที่เลือกกลับเข้ารหัสแม่ แล้วลบรหัส -JOB ทิ้ง")
def merge_legacy_job_skus_to_master(modeladmin, request, queryset):
    merged_count = 0
    for legacy_prod in queryset.filter(code__contains='-JOB'):
        master_code = legacy_prod.code.split('-JOB')[0].strip()
        master_prod = Product.objects.filter(code=master_code, product_type='FG').exclude(pk=legacy_prod.pk).first()
        if not master_prod:
            continue

        # ย้ายประวัติ StockMovement และ QCReceiptDoc กลับมาผูกกับรหัสแม่
        StockMovement.objects.filter(product=legacy_prod).update(product=master_prod)
        QCReceiptDoc.objects.filter(product=legacy_prod).update(product=master_prod)

        # รวมสต็อกคงเหลือ (ถ้ามีค้าง) กลับเข้ารหัสแม่
        if legacy_prod.stock_qty and legacy_prod.stock_qty > 0:
            master_prod.stock_qty = Decimal(str(master_prod.stock_qty or 0)) + Decimal(str(legacy_prod.stock_qty))
            master_prod.save(update_fields=['stock_qty'])

        legacy_prod.delete()
        merged_count += 1

    messages.success(request, f"✅ รวมประวัติและลบรหัสขยะ -JOB กลับเข้าสู่รหัสสินค้าหลักสำเร็จ {merged_count} รายการ!")


# ✅ 2.1 เมนูสินค้าสำเร็จรูป (FG)
@admin.register(FinishedGood)
class FinishedGoodAdmin(admin.ModelAdmin):
    list_display = ('code', show_image_preview, 'name', 'category', 'sell_price', 'stock_qty', 'unit', 'is_active', show_barcode_btn)
    list_filter = ('category', 'is_active')
    search_fields = ('code', 'name')
    actions = [merge_legacy_job_skus_to_master]

    def get_queryset(self, request):
        return super().get_queryset(request).filter(product_type='FG')

    def save_model(self, request, obj, form, change):
        obj.product_type = 'FG'
        super().save_model(request, obj, form, change)


# ✅ 2.2 เมนูวัตถุดิบ (RM)
@admin.register(RawMaterial)
class RawMaterialAdmin(admin.ModelAdmin):
    list_display = ('code', show_image_preview, 'name', 'rm_category', 'sub_category', 'cost_price', 'stock_qty', 'unit', 'supplier', 'is_active', show_barcode_btn)
    list_filter = ('rm_category', 'sub_category', 'supplier', 'is_active')
    search_fields = ('code', 'name', 'supplier__name')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(product_type='RM')

    def save_model(self, request, obj, form, change):
        obj.product_type = 'RM'
        super().save_model(request, obj, form, change)


class StockMovementInline(admin.TabularInline):
    model = StockMovement
    extra = 0
    readonly_fields = ('product', 'quantity', 'movement_type')
    can_delete = False


@admin.register(InventoryDoc)
class InventoryDocAdmin(admin.ModelAdmin):
    list_display = ('doc_no', 'doc_type', 'reference', 'created_at', 'created_by')
    list_filter = ('doc_type', 'created_at')
    search_fields = ('doc_no', 'reference')
    inlines = [StockMovementInline]


@admin.register(SupplierPriceHistory)
class SupplierPriceHistoryAdmin(admin.ModelAdmin):
    list_display = ('product', 'supplier', 'old_price', 'new_price', 'updated_at')
    list_filter = ('supplier', 'updated_at')
    search_fields = ('product__name',)


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ('get_created_at', 'product', 'movement_type', 'quantity', 'reference_doc', 'doc', 'created_by')
    list_filter = ('movement_type', 'created_at', 'product__product_type')
    search_fields = ('product__name', 'product__code', 'reference_doc', 'note', 'doc__doc_no', 'doc__reference')
    ordering = ('-created_at',)
    list_per_page = 30

    def get_created_at(self, obj):
        return obj.created_at.strftime("%d/%m/%Y %H:%M")
    get_created_at.short_description = "วัน/เวลา"