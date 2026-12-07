import os, uuid
from datetime import date
from django.db import models
from django.contrib.auth import get_user_model
from django.utils.deconstruct import deconstructible

from dvadmin.system.models import FileList
from dvadmin.utils.models import CoreModel
from .choices import (
    ENTERPRISE_TYPES, PROJECT_STATUS, FINANCE_TYPES, GENDER, BIDDER_IDENTITY
)
from .validators import (
    validate_uscc, validate_cn_id,
    validate_cn_phone, validate_not_future
)

User = get_user_model()


@deconstructible
class UploadToSubdir:
    """
    迁移可序列化的 upload_to，可传子目录。
    """

    def __init__(self, subdir: str):
        self.subdir = subdir

    def __call__(self, instance, filename: str):
        ext = os.path.splitext(filename)[1].lower()

        # 取 library_id：大多数子表都有 library 外键；CompanyInfo 是 OneToOne 也行
        lib_id = getattr(instance, "library_id", None)
        if lib_id is None:
            lib = getattr(instance, "library", None)
            lib_id = getattr(lib, "id", None)
        if lib_id is None:
            # 兜底（几乎不会走到）
            lib_id = "unknown"

        return f"credit_libraries/{lib_id}/{self.subdir}/{uuid.uuid4().hex}{ext}"


class CreditLibrary(CoreModel):
    name = models.CharField(max_length=128)
    is_deleted = models.BooleanField(default=False)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ('-update_datetime',)


class BusinessTemplate(CoreModel):
    """
    商务模板，与资信库绑定
    """
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE,
                                related_name="business_templates", verbose_name="所属资信库")
    name = models.CharField(max_length=200, verbose_name="模板名称")
    description = models.TextField(blank=True, null=True, verbose_name="模板描述")
    content = models.TextField(blank=True, null=True, verbose_name="模板内容")
    file = models.ForeignKey(FileList, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="模板文件")
    creator = models.ForeignKey('system.Users', on_delete=models.CASCADE, null=True, blank=True,
                                related_name='business_templates', verbose_name="创建人")
    node_type = models.CharField(
        max_length=64, blank=True, null=True,
        choices=[
            ('qualification', '资质'), ('performance', '业绩'), ('personnel', '人员'),
            ('technical', '技术方案'), ('business', '商务'), ('management', '项目管理'),
            ('other', '其他'),
        ],
        verbose_name='模板节点类型')

    class Meta:
        db_table = "hy_business_template"
        verbose_name = '商务模板'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


class CompanyInfo(CoreModel):
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="company")
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    company_name = models.CharField(max_length=512)  # 企业名称
    legal_person = models.CharField(max_length=128)  # 法人
    established_at = models.DateField(validators=[validate_not_future])  # 成立时间
    unified_social_credit_code = models.CharField(max_length=32, validators=[validate_uscc])  # 社会信用代码
    enterprise_type = models.CharField(max_length=16, choices=ENTERPRISE_TYPES)  # 企业类型
    business_term_start = models.DateField(null=True, blank=True, help_text="营业期限起")
    business_term_end = models.DateField(null=True, blank=True, help_text="营业期限止")
    registered_capital_10k = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)  # 注册资本
    company_address = models.CharField(max_length=512, blank=True)  # 企业住所
    registration_authority = models.CharField(max_length=512, blank=True)  # 登记机关
    bank_name = models.CharField(max_length=512, blank=True)  # 开户行
    bank_account = models.CharField(max_length=64, blank=True)  # 开户账号
    business_scope = models.TextField(blank=True)  # 经营范围
    picture_path = models.CharField(max_length=512, blank=True)
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")

    class Meta:
        ordering = ('-update_datetime',)


class Qualification(CoreModel):
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="qualifications")
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    name = models.CharField(max_length=512)  # 名称
    number = models.CharField(max_length=64, blank=True, default="")  # 编号（非必填）
    q_type = models.CharField(max_length=64)  # 类型
    purpose = models.TextField(blank=True, default="")  # 资质用途
    valid_from = models.DateField()  # 有效期起时间
    valid_to = models.DateField()  # 有效期止时间（有效性由此动态判断）
    picture_path = models.CharField(max_length=512, blank=True)
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    class Meta:
        ordering = ('-update_datetime',)


class Performance(CoreModel):
    """
    项目业绩
    """
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="performances")
    contract_name = models.CharField(max_length=512)
    party_a_name = models.CharField(max_length=512, blank=True)
    project_location = models.CharField(max_length=512, blank=True)
    contract_amount_10k = models.DecimalField(max_digits=20, decimal_places=6)  # 万元
    sign_date = models.DateField(null=True, blank=True, validators=[validate_not_future])
    project_status = models.CharField(max_length=32, choices=PROJECT_STATUS,
                                      default="1", blank=True, null=True)
    project_category = models.CharField(max_length=64, blank=True, default="", help_text="项目类别")
    project_overview = models.TextField(blank=True, default="", help_text="项目概况")
    core_equipment = models.CharField(max_length=256, blank=True, default="", help_text="核心设备")
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    picture_path = models.CharField(max_length=512, blank=True)
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    class Meta:
        ordering = ('-update_datetime',)


class FinanceFile(CoreModel):
    """
    财务文件
    """
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="finances")
    file_name = models.CharField(max_length=512)  # 名
    file_type = models.CharField(max_length=16, choices=FINANCE_TYPES)  # 类型
    certificate_no = models.CharField(max_length=64, default="", blank=True, help_text="编号")
    validity_start = models.DateField(null=True, blank=True, help_text="有效期起")
    validity_end = models.DateField(null=True, blank=True, help_text="有效期止")
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    picture_path = models.CharField(max_length=512, blank=True)
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    class Meta:
        ordering = ('-update_datetime',)


class Staff(CoreModel):
    """
    员工
    """
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="staffs")
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="staff")
    name = models.CharField(max_length=64, help_text="姓名")
    id_number = models.CharField(max_length=18, validators=[validate_cn_id], help_text="身份证号")
    gender = models.CharField(max_length=8, choices=GENDER, default="3", help_text="性别")
    phone = models.CharField(max_length=11, blank=True, validators=[validate_cn_phone], help_text="手机号")
    position = models.CharField(max_length=64, blank=True, help_text="职位")
    bidder_identity = models.CharField(choices=BIDDER_IDENTITY, max_length=2, default=1,
                                       help_text="投标人身份")  # 1是员工，2是授权代表，3是法人
    # 关键修改：将 CharField 改为 ForeignKey，关联 FileList 模型
    id_card_front = models.ForeignKey(
        FileList,
        on_delete=models.SET_NULL,  # 文件被删除时，该字段设为 NULL（避免级联删除员工数据）
        null=True,
        blank=True,
        related_name="staff_id_card_front",  # 唯一反向关联名
        verbose_name="身份证正面文件"
    )
    id_card_back = models.ForeignKey(
        FileList,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_id_card_back",
        verbose_name="身份证反面文件"
    )
    social_security_file = models.ForeignKey(
        FileList,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_social_security",
        verbose_name="社保文件"
    )
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    title = models.CharField(max_length=64, blank=True, default="", help_text="职称")
    id_expiry_start = models.DateField(null=True, blank=True, help_text="身份证有效期起始")
    id_expiry_end = models.DateField(null=True, blank=True, help_text="身份证有效期结束")
    social_security_start = models.DateField(null=True, blank=True, help_text="社保有效期起始")
    social_security_end = models.DateField(null=True, blank=True, help_text="社保有效期结束")

    ocr_id_cardfront_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    ocr_id_cardback_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    ocr_social_security_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    id_card_front_picture_path = models.CharField(max_length=512, blank=True)
    id_card_back_picture_path = models.CharField(max_length=512, blank=True)
    social_security_file_picture_path = models.CharField(max_length=512, blank=True)

    class Meta:
        ordering = ('-update_datetime',)


class StaffCertificate(CoreModel):
    """
    员工证书
    """
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="certificates")
    file_list = models.ForeignKey(
        FileList,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="staff_certificates",
        verbose_name="人员证书文件"
    )
    name = models.CharField(max_length=128, blank=True, default="", help_text="证书名称")
    certificate_type = models.CharField(max_length=64, blank=True, default="", help_text="证书类型")
    picture_path = models.CharField(max_length=512, blank=True)
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    sort = models.PositiveIntegerField(default=0, help_text="排序")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    class Meta:
        ordering = ("sort", "-update_datetime")


class HonorCertificate(CoreModel):
    """
    荣誉证书
    """
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="honors")
    name = models.CharField(max_length=128)
    number = models.CharField(max_length=64)
    h_type = models.CharField(max_length=64)  # 证书类型
    valid_from = models.DateField()
    valid_to = models.DateField()
    purpose = models.TextField(blank=True, default="", help_text="资质用途")
    picture_path = models.CharField(max_length=512, blank=True)
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    class Meta:
        ordering = ('-update_datetime',)


class Patent(CoreModel):
    """
    专利
    """
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="patents")
    name = models.CharField(max_length=512)  # 专利名称
    patent_no = models.CharField(max_length=64)  # 专利号
    certificate_type = models.CharField(max_length=64)  # 证书类型
    valid_from = models.DateField()
    valid_to = models.DateField()
    purpose = models.TextField(blank=True, default="", help_text="资质用途")
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    picture_path = models.CharField(max_length=512, blank=True)
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    class Meta:
        ordering = ('-update_datetime',)


class OtherMaterial(CoreModel):
    """
    其他材料
    """
    library = models.ForeignKey(CreditLibrary, on_delete=models.CASCADE, related_name="others")
    title = models.CharField(max_length=128)
    number = models.CharField(max_length=64)  # 编号
    o_type = models.CharField(max_length=64)  # 类型
    valid_from = models.DateField()  # 有效期起
    valid_to = models.DateField()  # 有效期止
    content = models.TextField(blank=True)
    ocr_result = models.TextField(blank=True, default="", help_text="识别结果（JSON 或文本）")
    picture_path = models.CharField(max_length=512, blank=True)
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    is_enabled = models.BooleanField(default=True, help_text="是否启用")

    def clean(self):
        if not self.content and not self.file_list:
            from django.core.exceptions import ValidationError
            raise ValidationError("请填写材料内容或上传附件，二者至少一个。")

    class Meta:
        ordering = ('-update_datetime',)
