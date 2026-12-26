from django.db import models
from django.utils import timezone
from inventory.models import Product
from hr.models import Employee
import datetime
from decimal import Decimal

# ==========================================
# 🌟 ตารางสำหรับเก็บข้อมูลหน้าร้าน (Sales Team) 🌟
# ==========================================
class Branch(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="ชื่อสาขา (หน้าร้าน)")
    def __str__(self): return self.name

class Salesperson(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='salespersons', verbose_name="สาขาหน้าร้าน")
    name = models.CharField(max_length=100, verbose_name="ชื่อพนักงานขาย")
    def __str__(self): return f"{self.name} ({self.branch.name})"

# ==========================================
# 🌟 ตารางใหม่: สำหรับสถานที่ผลิต (โรงงาน / Factory) 🌟
# ==========================================
class MfgBranch(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="ชื่อโรงงาน / สถานที่ผลิต")
    weekly_quota = models.IntegerField(default=10, verbose_name="โควตาการผลิต (หลัง/สัปดาห์)")

    class Meta:
        verbose_name = "โรงงาน / สถานที่ผลิต"
        verbose_name_plural = "ตั้งค่าโรงงานผลิต"
    def __str__(self): return self.name

# ==========================================
# 🌟 ตาราง: สำหรับระบบกระดานติดตามงาน 🌟
# ==========================================
class ProductionStatus(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="สถานะการผลิตหน้างาน (แผนก)")
    sequence = models.IntegerField(default=99, verbose_name="ลำดับการแสดงผล")
    class Meta:
        ordering = ['sequence', 'id']
        verbose_name = "สถานะการผลิต"
        verbose_name_plural = "สถานะการผลิต"
    def __str__(self): return self.name

class ProductionTeam(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="ชื่อทีมช่าง")
    class Meta:
        verbose_name = "ทีมช่างผลิต"
        verbose_name_plural = "ทีมช่างผลิต"
    def __str__(self): return self.name

class DeliveryStatus(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="สถานะการจัดส่ง")
    class Meta:
        verbose_name = "สถานะการจัดส่ง"
        verbose_name_plural = "สถานะการจัดส่ง"
    def __str__(self): return self.name

class Transporter(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="ทีมขนส่ง / บริษัทขนส่ง")
    driver_name = models.CharField(max_length=100, blank=True, verbose_name="ชื่อคนขับหลัก")
    vehicle_plate = models.CharField(max_length=50, blank=True, verbose_name="ทะเบียนรถ")

    # 🌟 ข้อมูลสำหรับการโอนเงินและเอกสาร 🌟
    address = models.TextField(blank=True, verbose_name="ที่อยู่บริษัท / คนขับ")
    bank_account = models.CharField(max_length=200, blank=True, verbose_name="เลขที่บัญชีธนาคาร (ระบุชื่อธนาคารด้วย)")
    id_card_image = models.ImageField(upload_to='transporter_docs/', null=True, blank=True, verbose_name="เอกสารใบขับขี่ / บัตรประชาชน")

    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ค่าตอบแทนพื้นฐาน")

    class Meta:
        verbose_name = "ทีมขนส่ง"
        verbose_name_plural = "ทีมขนส่ง"

    def __str__(self): return self.name

# ==========================================
# 🌟 [NEW] ตาราง: ระบบตั้งเบิกค่ารถขนส่ง 🌟
# ==========================================
class LogisticsClaim(models.Model):
    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบเบิก")
    transporter = models.ForeignKey(Transporter, on_delete=models.CASCADE, verbose_name="ทีมขนส่ง")
    total_jobs = models.IntegerField(default=0, verbose_name="จำนวนงานที่เบิก")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="ยอดเงินรวม")
    status = models.CharField(max_length=20, choices=[('PENDING', 'รออนุมัติจ่าย'), ('PAID', 'จ่ายเงินแล้ว'), ('REJECTED', 'ไม่อนุมัติ')], default='PENDING', verbose_name="สถานะ")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ตั้งเบิก")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่จ่ายเงิน")

    class Meta:
        verbose_name = "ใบตั้งเบิกค่าขนส่ง"
        verbose_name_plural = "ใบตั้งเบิกค่าขนส่ง"

    def __str__(self): return self.code

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"LC-{thai_year:02d}{now.strftime('%m')}"
            last = LogisticsClaim.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 [NEW] ตาราง: ระบบตั้งเบิกผลงานตรวจแบบแปลน 🌟
# ==========================================
class BlueprintClaim(models.Model):
    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบตั้งเบิก")
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, verbose_name="พนักงานผู้ขอเบิก")
    total_jobs = models.IntegerField(default=0, verbose_name="จำนวนงานที่เบิก")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="ยอดเงินรวม")
    status = models.CharField(max_length=20, choices=[('PENDING', 'รออนุมัติจ่าย'), ('PAID', 'จ่ายเงินแล้ว'), ('REJECTED', 'ไม่อนุมัติ')], default='PENDING', verbose_name="สถานะ")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ตั้งเบิก")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่จ่ายเงิน")

    class Meta:
        verbose_name = "ใบตั้งเบิกผลงานตรวจแบบ"
        verbose_name_plural = "ใบตั้งเบิกผลงานตรวจแบบ"

    def __str__(self): return self.code

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"BC-{thai_year:02d}{now.strftime('%m')}"
            last = BlueprintClaim.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

class BlueprintClaimSplit(models.Model):
    claim = models.ForeignKey(BlueprintClaim, on_delete=models.CASCADE, related_name='splits')
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, verbose_name="ผู้รับเงินส่วนแบ่ง")
    role_name = models.CharField(max_length=50, verbose_name="ตำแหน่งในทีม (ตอนเบิก)")
    percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name="เปอร์เซ็นต์ที่ได้")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="ยอดเงินสุทธิ")

    class Meta:
        verbose_name = "ส่วนแบ่งใบเบิก"
        verbose_name_plural = "ส่วนแบ่งใบเบิก"

    # 🌟 [NEW] เพิ่มโค้ดนี้ต่อท้าย เพื่อให้แสดงผลเป็น "เลขที่บิล - ชื่อคนรับเงิน (เปอร์เซ็นต์)"
    def __str__(self):
        return f"{self.claim.code} - {self.employee.first_name} ({self.percentage}%)"

# ==========================================
# 1. สูตรการผลิต (Bill of Materials - BOM)
# ==========================================
class BOM(models.Model):
    product = models.OneToOneField(Product, on_delete=models.CASCADE, verbose_name="สินค้าสำเร็จรูป (FG)")
    name = models.CharField(max_length=200, verbose_name="ชื่อสูตร (เช่น สูตรมาตรฐาน)")
    labor_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ค่าแรงประกอบ")

    # 🌟 [NEW] เพิ่มตัวแปรสำหรับ แผงควบคุมต้นทุนอื่นๆ 🌟
    # 1. ค่าบริหารการขาย (หักจากกำไรขั้นต้น หรือ ราคาขายหลังหัก 10%)
    sales_admin_type = models.CharField(max_length=10, choices=[('PERCENT', 'เปอร์เซ็นต์ (%)'), ('THB', 'บาท')], default='PERCENT', verbose_name="ประเภทค่าบริหาร")
    sales_admin_value = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="มูลค่าค่าบริหาร")

    # 2. ค่าขนส่ง (ประเมิน)
    freight_type = models.CharField(max_length=10, choices=[('PERCENT', 'เปอร์เซ็นต์ (%)'), ('THB', 'บาท')], default='THB', verbose_name="ประเภทค่าขนส่ง")
    freight_value = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="มูลค่าค่าขนส่ง")

    # 3. ค่าใช้จ่ายอื่นๆ (Miscellaneous)
    misc_expense_type = models.CharField(max_length=10, choices=[('PERCENT', 'เปอร์เซ็นต์ (%)'), ('THB', 'บาท')], default='THB', verbose_name="ประเภทค่าใช้จ่ายอื่นๆ")
    misc_expense_value = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="มูลค่าค่าใช้จ่ายอื่นๆ")

    note = models.TextField(blank=True, verbose_name="หมายเหตุ")

    def __str__(self): return f"สูตรผลิต: {self.product.name}"

    class Meta:
        verbose_name = "1. สูตรการผลิต (BOM)"
        verbose_name_plural = "1. จัดการสูตรผลิต"

class BOMItem(models.Model):
    bom = models.ForeignKey(BOM, related_name='items', on_delete=models.CASCADE)
    raw_material = models.ForeignKey(Product, related_name='used_in_boms', on_delete=models.CASCADE, verbose_name="วัตถุดิบ (Raw Mat)")
    quantity = models.DecimalField(max_digits=10, decimal_places=4, verbose_name="จำนวนที่ใช้ (ต่อ 1 หน่วยผลิต)")
    def __str__(self): return f"{self.raw_material.name} ({self.quantity})"

# ==========================================
# 2. ใบสั่งผลิต (Production Order - JOB)
# ==========================================
class ProductionOrder(models.Model):
    STATUS_CHOICES = [
        ('NEW_JOB', '1. รอจ่ายงาน (New JOB)'),
        ('WAITING_BLUEPRINT', 'รอตรวจสอบแบบแปลน'),
        ('PLANNED', '2. ตรวจแบบแปลน / ดึงสูตร'),
        ('WAITING_MATERIALS', '3. รอสั่งซื้อวัตถุดิบ'),
        ('WAITING_INVENTORY', '4. รอเบิกวัตถุดิบ'),
        ('IN_PROGRESS', '5. กำลังผลิต'),
        ('WAITING_QC', 'รอตรวจสอบคุณภาพ (QC)'),
        ('REWORK', 'รอแก้ไขงาน (Rework)'),
        ('COMPLETED', '6. พร้อมจัดส่ง / เสร็จแล้ว (เข้าสต็อก)'),
        ('CANCELLED', 'ยกเลิก')
    ]

    DATE_APPROVAL_CHOICES = [
        ('NOT_REQUIRED', 'ไม่ต้องอนุมัติ'),
        ('PENDING', 'รออนุมัติวัน'),
        ('APPROVED', 'อนุมัติวันแล้ว'),
        ('REJECTED', 'ไม่อนุมัติ (ยึดตามระบบ)')
    ]

    code = models.CharField(max_length=20, unique=True, blank=True, verbose_name="เลขที่ใบสั่งผลิต (JOB)")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, verbose_name="สินค้าที่จะผลิต")
    quantity = models.IntegerField(default=1, verbose_name="จำนวนที่ผลิต (ตามใบเสนอราคา)")
    quotation_ref = models.ForeignKey('sales.Quotation', on_delete=models.SET_NULL, null=True, blank=True, related_name='production_orders', verbose_name="อ้างอิงใบเสนอราคา/มัดจำ")
    blueprint_file = models.FileField(upload_to='blueprints/%Y/%m/', null=True, blank=True, verbose_name="ไฟล์แบบแปลน (PDF/รูปภาพ)")

    start_date = models.DateField(default=timezone.now, verbose_name="วันที่เริ่มผลิต")
    finish_date = models.DateField(null=True, blank=True, verbose_name="วันที่เสร็จ (เข้าคลัง)")
    delivery_date = models.DateField(null=True, blank=True, verbose_name="กำหนดจัดส่งสินค้า")

    cohort_week = models.CharField(max_length=15, blank=True, null=True, verbose_name="สัปดาห์คิวผลิต (Cohort)")
    deadline_date = models.DateField(null=True, blank=True, verbose_name="เส้นตายจัดส่ง (SLA)")

    auto_calculated_date = models.DateField(null=True, blank=True, verbose_name="วันที่ระบบคำนวณ (Safe Date)")
    requested_date = models.DateField(null=True, blank=True, verbose_name="วันที่เซลส์ขอ (Requested Date)")
    date_approval_status = models.CharField(max_length=20, choices=DATE_APPROVAL_CHOICES, default='NOT_REQUIRED', verbose_name="สถานะการอนุมัติวัน")

    branch = models.ForeignKey(MfgBranch, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="สถานที่ผลิต / โรงงาน")
    salesperson = models.ForeignKey(Salesperson, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="พนักงานขาย")

    customer_name = models.CharField(max_length=200, blank=True, verbose_name="ชื่อลูกค้า / สถานที่ส่ง")
    completed_departments = models.ManyToManyField(ProductionStatus, blank=True, verbose_name="แผนกที่ดำเนินการเสร็จแล้ว")
    production_team = models.ForeignKey(ProductionTeam, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="ทีมช่างผลิต")
    delivery_status = models.ForeignKey(DeliveryStatus, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="สถานะจัดส่ง")
    transporter = models.ForeignKey(Transporter, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="ทีมขนส่ง")

    responsible_person = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="ผู้ควบคุมการผลิต")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='NEW_JOB', verbose_name="สถานะระบบ")
    is_materials_ordered = models.BooleanField(default=False, verbose_name="สั่งซื้อวัตถุดิบแล้ว")
    ppo_ref = models.CharField(max_length=20, blank=True, null=True, verbose_name="เลขที่ใบ PPO ที่ผูกไว้") # 🌟 [NEW] เพิ่มช่องเก็บรหัส PPO

    blueprint_assignee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_job_blueprints', verbose_name="ผู้รับผิดชอบเขียนแบบ/BOM")
    blueprint_approved_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_blueprints', verbose_name="ผู้อนุมัติแบบแปลน")
    blueprint_approved_at = models.DateTimeField(null=True, blank=True, verbose_name="เวลาที่อนุมัติแบบแปลน")
    blueprint_claim = models.ForeignKey(BlueprintClaim, on_delete=models.SET_NULL, null=True, blank=True, related_name='production_orders', verbose_name="ใบตั้งเบิกผลงาน")

    rework_count = models.IntegerField(default=0, verbose_name="จำนวนครั้งที่ถูกตีกลับ (Rework)")

    qc_paint = models.BooleanField(default=False, verbose_name="1. งานเก็บสี")
    qc_internal = models.BooleanField(default=False, verbose_name="2. งานตรวจภายใน")
    qc_external = models.BooleanField(default=False, verbose_name="3. งานตรวจภายนอก")
    qc_electrical = models.BooleanField(default=False, verbose_name="4. งานเช็คระบบไฟฟ้า")
    qc_plumbing = models.BooleanField(default=False, verbose_name="5. งานเช็คระบบน้ำประปา")
    qc_aircon = models.BooleanField(default=False, verbose_name="6. งานเช็คระบบแอร์")

    is_qc_passed = models.BooleanField(default=False, verbose_name="ผ่าน QC แล้ว")
    note = models.TextField(blank=True, verbose_name="หมายเหตุ")
    is_closed = models.BooleanField(default=False, verbose_name="ปิดจ๊อบแล้ว (งานเสร็จสมบูรณ์)")
    is_onsite = models.BooleanField(default=False, verbose_name="งานประกอบหน้างาน (On-site)")

    delivery_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ค่าจ้างขนส่ง (สำหรับงานนี้)")
    proof_of_delivery = models.ImageField(upload_to='delivery_proofs/%Y/%m/', null=True, blank=True, verbose_name="รูปถ่ายใบส่งมอบสินค้า")
    logistics_claim = models.ForeignKey('LogisticsClaim', on_delete=models.SET_NULL, null=True, blank=True, related_name='production_orders', verbose_name="ใบตั้งเบิกค่ารถขนส่ง")

    class Meta:
        verbose_name = "2. ใบสั่งผลิต"
        verbose_name_plural = "2. จัดการการผลิต"

    def __str__(self): return f"{self.code} - {self.product.name}"

    def save(self, *args, **kwargs):
        if not self.code:
            today = datetime.date.today()
            thai_year = (today.year + 543) % 100
            prefix = f"JOB{thai_year:02d}{today.strftime('%m')}"
            last_order = ProductionOrder.objects.filter(code__startswith=prefix).order_by('code').last()
            if last_order:
                try: seq = int(last_order.code.replace(prefix, '')) + 1
                except: seq = 1
            else: seq = 1
            self.code = f"{prefix}{seq:03d}"
        super().save(*args, **kwargs)

    @property
    def progress_percentage(self):
        # 🌟 ฟังก์ชันนี้ถูกปรับมาเพื่อคำนวณ "ความคืบหน้างานช่าง" โดยเฉพาะ 🌟
        # หากมีการเพิ่ม/ลดแผนกในตาราง ProductionStatus ระบบจะปรับเปอร์เซ็นต์ให้สอดคล้องกันอัตโนมัติ
        total_departments = ProductionStatus.objects.count()
        if total_departments == 0:
            return 0

        completed_departments = self.completed_departments.count()
        return int((completed_departments / total_departments) * 100)

    @property
    def days_remaining(self):
        if not self.deadline_date or self.is_closed: return 0
        return (self.deadline_date - datetime.date.today()).days

    @property
    def sla_status_color(self):
        if self.is_closed: return "success"
        rem = self.days_remaining
        if rem < 0: return "danger"
        if rem <= 5: return "warning"
        return "primary"

# ==========================================
# 🌟 [NEW] ตารางประวัติการตรวจสอบแบบ (Blueprint Log) 🌟
# ==========================================
class BlueprintLog(models.Model):
    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name='blueprint_logs')
    action = models.CharField(max_length=255, verbose_name="รายละเอียดการอัปเดต")
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="ผู้ดำเนินการ")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="เวลาที่ดำเนินการ")

    class Meta:
        ordering = ['-created_at']

    # 🌟 [NEW] เพิ่มคำสั่งบรรทัดนี้ เพื่อบอกให้แสดงผลเป็น "รหัส JOB - รายละเอียด"
    def __str__(self):
        return f"{self.production_order.code} - {self.action}"

# ==========================================
# 🌟 ตารางประวัติการตรวจ QC (QC Inspection Log) 🌟
# ==========================================
class QCInspectionLog(models.Model):
    production_order = models.ForeignKey(ProductionOrder, related_name='qc_logs', on_delete=models.CASCADE, verbose_name="ใบสั่งผลิต")
    round_number = models.IntegerField(default=1, verbose_name="ตรวจครั้งที่")
    inspector = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="ผู้ตรวจสอบ (QC)")
    inspected_at = models.DateTimeField(auto_now_add=True, verbose_name="เวลาที่ตรวจ")
    status = models.CharField(max_length=20, choices=[('PASSED', 'ผ่าน'), ('FAILED', 'ไม่ผ่าน/ตีกลับ')], default='FAILED', verbose_name="ผลการตรวจ")
    comments = models.TextField(blank=True, verbose_name="คอมเมนต์/จุดที่ต้องแก้ไข")

    # (ระบบเก่า - ยังเก็บไว้เพื่อไม่ให้ข้อมูลเดิมหาย)
    defect_image_1 = models.ImageField(upload_to='qc_defects/%Y/%m/', null=True, blank=True, verbose_name="รูปภาพประกอบ 1")
    defect_image_2 = models.ImageField(upload_to='qc_defects/%Y/%m/', null=True, blank=True, verbose_name="รูปภาพประกอบ 2")

    def __str__(self):
        return f"QC รอบที่ {self.round_number} - {self.production_order.code}"

# ==========================================
# 🌟 ตารางย่อย: คลังรูปและวิดีโอ "ผ่าน QC" (สำหรับเซลส์/ลูกค้า) 🌟
# ==========================================
class QCPassedMedia(models.Model):
    production_order = models.ForeignKey(ProductionOrder, related_name='passed_media', on_delete=models.CASCADE)
    uploaded_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True)
    file = models.FileField(upload_to='qc_passed_media/%Y/%m/', verbose_name="ไฟล์รูป/คลิปที่ผ่าน QC")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "สื่อ - ตรวจผ่าน"
        verbose_name_plural = "สื่อ - ตรวจผ่าน"

    # 🌟 [NEW] เพิ่มคำสั่งนี้ให้ QCPassedMedia
    def __str__(self):
        return f"ตรวจผ่าน: {self.production_order.code}"

# ==========================================
# 🌟 ตารางย่อย: คลังรูปและวิดีโอ "ไม่ผ่าน/มีตำหนิ" (สำหรับช่าง) 🌟
# ==========================================
class QCFailedMedia(models.Model):
    qc_log = models.ForeignKey(QCInspectionLog, related_name='failed_media', on_delete=models.CASCADE)
    file = models.FileField(upload_to='qc_failed_media/%Y/%m/', verbose_name="ไฟล์รูป/คลิปตำหนิ")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "สื่อ - ตำหนิ"
        verbose_name_plural = "สื่อ - ตำหนิ"

    # 🌟 [NEW] เพิ่มคำสั่งนี้ให้ QCFailedMedia
    def __str__(self):
        return f"ตำหนิ: {self.qc_log.production_order.code} (รอบ {self.qc_log.round_number})"

# ==========================================
# 3. รายการวัตถุดิบที่ใช้จริงต่อ 1 งาน (Job Material List)
# ==========================================
class ProductionOrderMaterial(models.Model):
    production_order = models.ForeignKey(ProductionOrder, related_name='materials', on_delete=models.CASCADE)
    raw_material = models.ForeignKey(Product, on_delete=models.CASCADE, verbose_name="วัตถุดิบ")
    quantity = models.DecimalField(max_digits=10, decimal_places=4, verbose_name="จำนวนที่ต้องใช้")
    is_additional = models.BooleanField(default=False, verbose_name="เป็นรายการสั่งเพิ่มพิเศษ (ไม่อยู่ใน BOM)")

    def __str__(self): return f"{self.production_order.code} - {self.raw_material.name}"
    class Meta:
        verbose_name = "3. วัตถุดิบในใบสั่งผลิต"
        verbose_name_plural = "3. จัดการวัตถุดิบในงานผลิต"

# ==========================================
# 🌟 [NEW] ตาราง: ใบคุมเบิกรวม (Master Expense Claim) 🌟
# ==========================================
class MasterExpenseClaim(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'รอโอนเงิน (Pending)'),
        ('PAID', 'โอนเงินแล้ว (Paid)'),
        ('REJECTED', 'ไม่อนุมัติ (Rejected)')
    ]
    BANK_CHOICES = [
        ('KBANK', 'กสิกรไทย (KBANK)'),
        ('SCB', 'ไทยพาณิชย์ (SCB)'),
        ('BBL', 'กรุงเทพ (BBL)'),
        ('KTB', 'กรุงไทย (KTB)'),
        ('BAY', 'กรุงศรีอยุธยา (BAY)'),
        ('TTB', 'ทหารไทยธนชาต (TTB)'),
        ('GSB', 'ออมสิน (GSB)'),
        ('BAAC', 'ธ.ก.ส. (BAAC)'),
        ('PROMPTPAY', 'พร้อมเพย์ (PromptPay)'),
        ('OTHER', 'อื่นๆ')
    ]

    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบคุม")
    requester = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="พนักงานผู้ขอเบิก")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ยอดรวมสุทธิ")

    bank_name = models.CharField(max_length=20, choices=BANK_CHOICES, verbose_name="ธนาคาร")
    bank_account_number = models.CharField(max_length=50, verbose_name="เลขที่บัญชี / พร้อมเพย์")
    bank_account_name = models.CharField(max_length=150, verbose_name="ชื่อบัญชี")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', verbose_name="สถานะ")
    transfer_slip = models.ImageField(upload_to='master_claims/%Y/%m/', null=True, blank=True, verbose_name="สลิปโอนเงินจากบัญชี")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่สร้างใบคุม")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่ทำจ่าย")

    class Meta:
        verbose_name = "ใบคุมเบิกรวม (JOB Expenses)"
        verbose_name_plural = "ใบคุมเบิกรวม (JOB Expenses)"

    def __str__(self): return f"{self.code} - {self.requester.first_name if self.requester else ''}"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"MEC-{thai_year:02d}{now.strftime('%m')}"
            last = MasterExpenseClaim.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 ตารางที่ 1: ระบบตั้งเบิกค่าแรงเหมา (Labor Claim) 🌟
# ==========================================
class JobLaborClaim(models.Model):
    STATUS_CHOICES = [
        ('UNCLAIMED', 'รอตั้งเบิก (ในตะกร้า)'),
        ('PENDING', 'รอจ่ายเงิน (Pending)'),
        ('PAID', 'จ่ายเงินแล้ว (Paid)')
    ]

    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบเบิก")
    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name='labor_claims', verbose_name="อ้างอิงเลขที่ JOB")
    master_claim = models.ForeignKey(MasterExpenseClaim, on_delete=models.SET_NULL, null=True, blank=True, related_name='labor_items', verbose_name="ใบคุมรวม")
    requester = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="พนักงานผู้หยอดกระปุก")

    contractor_name = models.CharField(max_length=150, verbose_name="ชื่อผู้รับเหมา / หัวหน้าช่าง")
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ยอดเบิกค่าแรง")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UNCLAIMED', verbose_name="สถานะการจ่ายเงิน")
    slip_image = models.ImageField(upload_to='labor_slips/%Y/%m/', null=True, blank=True, verbose_name="หลักฐานหน้างาน")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ตั้งเบิก")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่จ่ายเงิน")

    class Meta:
        verbose_name = "ใบเบิกค่าแรงเหมา"
        verbose_name_plural = "ใบเบิกค่าแรงเหมา"

    def __str__(self): return f"{self.code} - {self.contractor_name}"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"LBC-{thai_year:02d}{now.strftime('%m')}"
            last = JobLaborClaim.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 ตารางที่ 2: ระบบตั้งเบิกค่าติดตั้งแอร์ (Aircon Claim) 🌟
# ==========================================
class JobAirconClaim(models.Model):
    STATUS_CHOICES = [
        ('UNCLAIMED', 'รอตั้งเบิก (ในตะกร้า)'),
        ('PENDING', 'รอจ่ายเงิน (Pending)'),
        ('PAID', 'จ่ายเงินแล้ว (Paid)')
    ]

    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบเบิก")
    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name='aircon_claims', verbose_name="อ้างอิงเลขที่ JOB")
    master_claim = models.ForeignKey(MasterExpenseClaim, on_delete=models.SET_NULL, null=True, blank=True, related_name='aircon_items', verbose_name="ใบคุมรวม")
    requester = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="พนักงานผู้หยอดกระปุก")

    technician_name = models.CharField(max_length=150, verbose_name="ชื่อช่างแอร์ / ร้านแอร์")
    description = models.TextField(verbose_name="รายละเอียด (เช่น แอร์ 12000 BTU)")
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ยอดเบิกค่าแอร์")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UNCLAIMED', verbose_name="สถานะการจ่ายเงิน")
    slip_image = models.ImageField(upload_to='aircon_slips/%Y/%m/', null=True, blank=True, verbose_name="หลักฐานการติดตั้ง")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ตั้งเบิก")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่จ่ายเงิน")

    class Meta:
        verbose_name = "ใบเบิกค่าติดตั้งแอร์"
        verbose_name_plural = "ใบเบิกค่าติดตั้งแอร์"

    def __str__(self): return f"{self.code} - {self.technician_name}"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"ARC-{thai_year:02d}{now.strftime('%m')}"
            last = JobAirconClaim.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 ตารางที่ 3: ระบบตั้งเบิกค่าใช้จ่ายอื่นๆ (Other Expenses) 🌟
# ==========================================
class JobOtherExpense(models.Model):
    STATUS_CHOICES = [
        ('UNCLAIMED', 'รอตั้งเบิก (ในตะกร้า)'),
        ('PENDING', 'รอจ่ายเงิน (Pending)'),
        ('PAID', 'จ่ายเงินแล้ว (Paid)')
    ]

    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบเบิก")
    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name='other_expenses', verbose_name="อ้างอิงเลขที่ JOB")
    master_claim = models.ForeignKey(MasterExpenseClaim, on_delete=models.SET_NULL, null=True, blank=True, related_name='other_items', verbose_name="ใบคุมรวม")
    requester = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="พนักงานผู้ขอเบิก")

    description = models.CharField(max_length=255, verbose_name="รายการที่เบิก (เช่น ซื้อน็อต, ค่าน้ำมัน)")
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ยอดเบิก")
    receipt_image = models.ImageField(upload_to='expense_receipts/%Y/%m/', null=True, blank=True, verbose_name="รูปบิลใบเสร็จ")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UNCLAIMED', verbose_name="สถานะการจ่ายเงิน")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ตั้งเบิก")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่จ่ายเงิน")

    class Meta:
        verbose_name = "ใบเบิกค่าใช้จ่ายอื่นๆ"
        verbose_name_plural = "ใบเบิกค่าใช้จ่ายอื่นๆ"

    def __str__(self): return f"{self.code} - {self.description}"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"OEX-{thai_year:02d}{now.strftime('%m')}"
            last = JobOtherExpense.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 ตารางที่ 4: ระบบตั้งเบิกค่าแรงแจ้งซ่อม (Service Labor Claim) 🌟
# ==========================================
class ServiceLaborClaim(models.Model):
    STATUS_CHOICES = [
        ('UNCLAIMED', 'รอตั้งเบิก (ในตะกร้า)'),
        ('PENDING', 'รอจ่ายเงิน (Pending)'),
        ('PAID', 'จ่ายเงินแล้ว (Paid)')
    ]

    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบเบิก")

    # 🌟 [FIXED] ใส่เครื่องหมายคำพูด 'ServiceTicket' ครอบไว้
    service_ticket = models.ForeignKey('ServiceTicket', on_delete=models.CASCADE, related_name='labor_claims', verbose_name="อ้างอิงใบแจ้งซ่อม")

    master_claim = models.ForeignKey(MasterExpenseClaim, on_delete=models.SET_NULL, null=True, blank=True, related_name='service_items', verbose_name="ใบคุมรวม")
    requester = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, verbose_name="พนักงานผู้หยอดกระปุก")

    technician_name = models.CharField(max_length=150, verbose_name="ชื่อช่าง/ผู้รับเหมาที่เข้าซ่อม")
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ยอดเบิกค่าแรงซ่อม")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UNCLAIMED', verbose_name="สถานะการจ่ายเงิน")
    slip_image = models.ImageField(upload_to='service_labor_slips/%Y/%m/', null=True, blank=True, verbose_name="หลักฐาน/บิลค่าแรง")

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ตั้งเบิก")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่จ่ายเงิน")

    class Meta:
        verbose_name = "ใบเบิกค่าแรงซ่อม"
        verbose_name_plural = "ใบเบิกค่าแรงซ่อม"

    def __str__(self): return f"{self.code} - {self.technician_name}"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"SLC-{thai_year:02d}{now.strftime('%m')}"
            last = ServiceLaborClaim.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 [NEW] ตาราง: ใบรับสินค้าสำเร็จรูป (จาก QC PASS) 🌟
# ==========================================
class QCReceiptDoc(models.Model):
    doc_no = models.CharField(max_length=50, unique=True, blank=True, verbose_name="เลขที่ใบรับสินค้า (FG)")
    production_order = models.OneToOneField(ProductionOrder, on_delete=models.CASCADE, related_name='qc_receipt', verbose_name="อ้างอิงใบสั่งผลิต")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, verbose_name="สินค้าสำเร็จรูป")
    quantity = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="จำนวนรับเข้า")
    created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, verbose_name="ผู้ทำรายการ (QC)")
    created_at = models.DateTimeField(default=timezone.now, verbose_name="เวลาที่รับเข้า")

    class Meta:
        verbose_name = "ใบรับสินค้าสำเร็จรูป (QC)"
        verbose_name_plural = "ใบรับสินค้าสำเร็จรูป (QC)"

    def __str__(self):
        return self.doc_no

    def save(self, *args, **kwargs):
        if not self.doc_no:
            today = datetime.date.today()
            thai_year = (today.year + 543) % 100
            year_month = f"{thai_year:02d}{today.strftime('%m')}"
            prefix = f"GR-FG-{year_month}-"
            last_doc = QCReceiptDoc.objects.filter(doc_no__startswith=prefix).order_by('doc_no').last()
            if last_doc:
                try: seq = int(last_doc.doc_no.split('-')[-1]) + 1
                except: seq = 1
            else: seq = 1
            self.doc_no = f"{prefix}{seq:03d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 [NEW] ตาราง: หมวดหมู่ปัญหาแจ้งซ่อม (แยกให้แอดมินจัดการเอง)
# ==========================================
class ServiceCategory(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="ชื่อหมวดหมู่ปัญหา")
    description = models.TextField(blank=True, verbose_name="คำอธิบายเพิ่มเติม (ถ้ามี)")
    is_active = models.BooleanField(default=True, verbose_name="สถานะใช้งาน")

    class Meta:
        verbose_name = "หมวดหมู่ปัญหาแจ้งซ่อม"
        verbose_name_plural = "หมวดหมู่ปัญหาแจ้งซ่อม"

    def __str__(self):
        return self.name

# ==========================================
# 🌟 [NEW] ระบบแจ้งซ่อมและบริการหลังการขาย (After-Sales / Service Ticket) 🌟
# ==========================================
class ServiceTicket(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'รอหัวหน้าช่างประเมิน'),
        ('WAITING_APPROVAL', 'รอเซลส์คอนเฟิร์มราคา (งานมีค่าใช้จ่าย)'),
        ('IN_PROGRESS', 'กำลังดำเนินการ / นัดหมายช่างแล้ว'),
        ('COMPLETED', 'ซ่อมเสร็จสิ้น (รอปิดงาน)'),
        ('CLOSED', 'ปิดจ๊อบ/เคลียร์บัญชีแล้ว (ซ่อนจากกระดาน)'), # 🌟 [NEW] เพิ่มสถานะนี้
        ('CANCELLED', 'ยกเลิกการแจ้งซ่อม')
    ]

    URGENCY_CHOICES = [
        ('NORMAL', 'ปกติ (ตามคิว)'),
        ('URGENT', 'ด่วนมาก (ฉุกเฉิน)')
    ]

    code = models.CharField(max_length=20, unique=True, verbose_name="เลขที่ใบแจ้งซ่อม")
    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name='service_tickets', verbose_name="อ้างอิงใบสั่งผลิตเดิม (JOB)")
    salesperson = models.ForeignKey('hr.Employee', on_delete=models.SET_NULL, null=True, related_name='created_tickets', verbose_name="เซลส์ผู้รับเรื่อง")
    issue_category = models.ForeignKey(ServiceCategory, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="หมวดหมู่ปัญหา")
    description = models.TextField(verbose_name="รายละเอียดอาการเสีย")
    urgency = models.CharField(max_length=10, choices=URGENCY_CHOICES, default='NORMAL', verbose_name="ความเร่งด่วน")
    # 🌟 ข้อมูลติดต่อเพิ่มเติมหน้างาน
    customer_phone = models.CharField(max_length=50, blank=True, null=True, verbose_name="เบอร์โทรติดต่อหน้างาน")
    customer_location = models.TextField(blank=True, null=True, verbose_name="สถานที่/พิกัดหน้างาน")

    is_warranty = models.BooleanField(default=True, verbose_name="อยู่ในระยะประกัน (ซ่อมฟรี)")
    estimated_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="ประเมินค่าใช้จ่าย (กรณีหมดประกัน)")
    cost_comment = models.TextField(blank=True, verbose_name="หมายเหตุค่าใช้จ่ายจากช่าง")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', verbose_name="สถานะงานซ่อม")
    production_team = models.ForeignKey(ProductionTeam, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="ทีมช่างที่เข้าซ่อม")
    appointment_date = models.DateField(null=True, blank=True, verbose_name="วันที่นัดหมายเข้าซ่อม")

    # 🌟 [DELETED] เอาฟิลด์รูปภาพแบบตายตัว 4 บรรทัดเดิมออกไปแล้ว 🌟

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่เปิดแจ้งซ่อม")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="อัปเดตล่าสุด")
    completed_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่ซ่อมเสร็จ")

    class Meta:
        verbose_name = "ตั๋วแจ้งซ่อม (Service Ticket)"
        verbose_name_plural = "ตั๋วแจ้งซ่อม (Service Tickets)"

    def __str__(self):
        return f"{self.code} - {self.production_order.customer_name}"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"SV-{thai_year:02d}{now.strftime('%m')}"
            last = ServiceTicket.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:04d}"
        super().save(*args, **kwargs)

# ==========================================
# 🌟 [NEW] ตารางใหม่: สำหรับเก็บแฟ้มสื่อแจ้งซ่อมแบบไม่จำกัด 🌟
# ==========================================
class ServiceTicketMedia(models.Model):
    MEDIA_TYPE_CHOICES = [
        ('BEFORE', 'ก่อนซ่อม (อาการเสีย)'),
        ('AFTER', 'หลังซ่อม (ผลงาน)')
    ]
    ticket = models.ForeignKey(ServiceTicket, related_name='media_files', on_delete=models.CASCADE)
    media_type = models.CharField(max_length=10, choices=MEDIA_TYPE_CHOICES, default='BEFORE')
    file = models.FileField(upload_to='service_tickets/media/%Y/%m/', verbose_name="ไฟล์รูป/วิดีโอ")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "สื่อ - แจ้งซ่อม"
        verbose_name_plural = "สื่อ - แจ้งซ่อม"

    # 🌟 [NEW] เพิ่มคำสั่งบรรทัดนี้ลงไปต่อท้ายครับ
    def __str__(self):
        return f"สื่อแจ้งซ่อม: {self.ticket.code} ({self.get_media_type_display()})"

# ==========================================
# 🌟 [NEW] ตารางย่อย: คลังรูปและวิดีโอ "การจัดส่งสินค้า" 🌟
# ==========================================
class DeliveryMedia(models.Model):
    production_order = models.ForeignKey(ProductionOrder, related_name='delivery_media', on_delete=models.CASCADE, verbose_name="อ้างอิงใบสั่งผลิต")
    file = models.FileField(upload_to='delivery_media/%Y/%m/', verbose_name="ไฟล์รูปรถขนส่ง/ใบส่งมอบ")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "สื่อ - จัดส่งสินค้า"
        verbose_name_plural = "สื่อ - จัดส่งสินค้า"

    def __str__(self):
        return f"จัดส่ง - {self.production_order.code}"

# ==========================================
# 🌟 [NEW] ตารางคำขอออกแบบ/ปรับแก้แบบแปลน & ถอด BOM ก่อนมัดจำ (จากใบเสนอราคา) 🌟
# ==========================================
class BlueprintRequest(models.Model):
    STATUS_CHOICES = [
        ('PENDING_ASSIGN', 'รอหัวหน้าจ่ายงาน'),
        ('IN_DESIGN', 'กำลังเขียนแบบ / ถอด BOM'),
        ('WAITING_REVIEW', 'รอหัวหน้าตรวจแบบ & BOM'),
        ('APPROVED', 'อนุมัติส่งกลับฝ่ายขายแล้ว'),
        ('REJECTED', 'ตีกลับให้แก้ไข'),
    ]
    REQUEST_TYPE_CHOICES = [
        ('MODIFY', 'ปรับแก้แบบแปลนจากรุ่นมาตรฐาน'),
        ('NEW_DESIGN', 'ออกแบบดีไซน์ใหม่ + ถอด BOM เบื้องต้น'),
    ]

    code = models.CharField(max_length=25, unique=True, blank=True, verbose_name="เลขที่คำขอออกแบบ")
    quotation = models.ForeignKey('sales.Quotation', on_delete=models.CASCADE, related_name='blueprint_requests', verbose_name="อ้างอิงใบเสนอราคา")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="แบบบ้านอ้างอิง (ถ้ามี)")
    custom_model_name = models.CharField(max_length=200, blank=True, verbose_name="ชื่อแบบดีไซน์ใหม่ / รุ่นที่ขอแก้")
    request_type = models.CharField(max_length=20, choices=REQUEST_TYPE_CHOICES, default='MODIFY', verbose_name="ประเภทงาน")

    sales_brief = models.TextField(verbose_name="รายละเอียดที่ลูกค้าต้องการ (บรีฟจากเซลส์)")
    sales_attachment = models.FileField(upload_to='blueprint_req_refs/%Y/%m/', null=True, blank=True, verbose_name="ไฟล์สเก็ตช์/รูปอ้างอิงจากเซลส์")

    blueprint_file = models.FileField(upload_to='blueprint_req_results/%Y/%m/', null=True, blank=True, verbose_name="ไฟล์แบบแปลนฉบับออกแบบเสร็จ")
    designer_note = models.TextField(blank=True, verbose_name="หมายเหตุจากทีมออกแบบถึงเซลส์")
    reject_reason = models.TextField(blank=True, verbose_name="เหตุผลที่หัวหน้าตีกลับให้แก้ไข")

    requested_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_blueprint_requests', verbose_name="เซลส์ผู้ส่งเรื่อง")
    assigned_to = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_blueprint_requests', verbose_name="พนักงานออกแบบที่รับผิดชอบ")
    approved_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_blueprint_requests', verbose_name="หัวหน้าผู้อนุมัติ")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING_ASSIGN', verbose_name="สถานะงานออกแบบ")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่ส่งเรื่อง")
    assigned_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่มอบหมายงาน")
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name="วันที่อนุมัติแบบ")

    class Meta:
        ordering = ['-created_at']
        verbose_name = "คำขอออกแบบก่อนมัดจำ (Pre-Sale Blueprint)"
        verbose_name_plural = "คำขอออกแบบก่อนมัดจำ (Pre-Sale Blueprints)"

    def __str__(self):
        return f"{self.code} ({self.quotation.code})"

    def save(self, *args, **kwargs):
        if not self.code:
            now = timezone.now()
            thai_year = (now.year + 543) % 100
            prefix = f"BPR-{thai_year:02d}{now.strftime('%m')}"
            last = BlueprintRequest.objects.filter(code__startswith=prefix).order_by('code').last()
            seq = int(last.code.split('-')[-1]) + 1 if last else 1
            self.code = f"{prefix}-{seq:03d}"
        super().save(*args, **kwargs)

    @property
    def estimated_rm_cost(self):
        from decimal import Decimal
        total = sum(
            (Decimal(str(item.quantity)) * (item.raw_material.cost_price or Decimal('0.00')))
            for item in self.bom_items.select_related('raw_material').all()
        )
        return total if isinstance(total, Decimal) else Decimal('0.00')

    @property
    def suggested_selling_price(self):
        """คำนวณราคาขายเบื้องต้น = (ต้นทุนวัตถุดิบ BOM x 2) + 10%"""
        from decimal import Decimal
        rm_cost = self.estimated_rm_cost or Decimal('0.00')
        base_double = rm_cost * Decimal('2.00')
        return (base_double * Decimal('1.10')).quantize(Decimal('0.01'))


class BlueprintRequestItem(models.Model):
    request = models.ForeignKey(BlueprintRequest, related_name='bom_items', on_delete=models.CASCADE, verbose_name="อ้างอิงคำขอออกแบบ")
    raw_material = models.ForeignKey(Product, on_delete=models.CASCADE, verbose_name="วัตถุดิบ (RM)")
    quantity = models.DecimalField(max_digits=10, decimal_places=4, verbose_name="จำนวนที่ใช้")
    is_additional = models.BooleanField(default=True, verbose_name="รายการเพิ่มเติม/ถอดใหม่")

    def __str__(self):
        return f"{self.request.code} - {self.raw_material.name}"

# ==========================================
# 🌟 [NEW] ตารางเก็บประวัติแชทสั่งงาน/ปรับแก้แบบ (Sales <-> Blueprint) 🌟
# ==========================================
class BlueprintRequestMessage(models.Model):
    request = models.ForeignKey(
        BlueprintRequest,
        related_name='chat_messages',
        on_delete=models.CASCADE,
        verbose_name="อ้างอิงคำขอออกแบบ"
    )
    sender_user = models.ForeignKey(
        'auth.User',
        on_delete=models.SET_NULL,
        null=True,
        verbose_name="บัญชีผู้ส่ง"
    )
    sender_employee = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="พนักงานผู้ส่ง"
    )
    sender_role = models.CharField(
        max_length=20,
        choices=[('SALES', 'ฝ่ายขาย'), ('BLUEPRINT', 'ฝ่ายออกแบบ'), ('MANAGER', 'ผู้บริหาร')],
        default='SALES',
        verbose_name="ฝั่งผู้ส่ง"
    )
    message = models.TextField(blank=True, verbose_name="ข้อความสนทนา")
    attachment = models.FileField(
        upload_to='blueprint_chat/%Y/%m/',
        null=True,
        blank=True,
        verbose_name="ไฟล์แนบ/รูปภาพประกอบ"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันเวลาที่ส่ง")

    class Meta:
        ordering = ['created_at']
        verbose_name = "ประวัติแชทคำขอออกแบบ"
        verbose_name_plural = "ประวัติแชทคำขอออกแบบ"

    def __str__(self):
        sender = self.sender_employee.first_name if self.sender_employee else "ระบบ"
        return f"[{self.request.code}] {sender}: {self.message[:30]}"

class BlueprintRequestChatRead(models.Model):
    """เก็บเวลาที่แต่ละ User เปิดอ่านห้องแชทแบบแปลน (BPR) ล่าสุด (แยกตามรายคน)"""
    request = models.ForeignKey(
        BlueprintRequest,
        related_name='chat_reads',
        on_delete=models.CASCADE
    )
    user = models.ForeignKey(
        'auth.User',
        related_name='bpr_chat_reads',
        on_delete=models.CASCADE
    )
    last_read_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('request', 'user')
        verbose_name = "สถานะการอ่านแชทแบบแปลน"
        verbose_name_plural = "สถานะการอ่านแชทแบบแปลน"