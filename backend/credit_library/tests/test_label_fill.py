"""标签模式槽位填充单元测试。覆盖完整模板填充、缺失人员、未知标签等场景。"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from credit_library.models import CompanyInfo, CreditLibrary, Staff
from zhibiao.models import TaskBid
from zhibiao.views.write_full_content import WriteContent


class LabelFillTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.library = CreditLibrary.objects.create(name="测试资信库")
        cls.company = CompanyInfo.objects.create(
            library=cls.library,
            company_name="北京XX科技有限公司",
            unified_social_credit_code="91110108MA00XXXX0X",
            legal_person="张三",
            enterprise_type="2",  # 有限责任公司
            company_address="北京市海淀区XX路1号",
            established_at=date(2015, 3, 20),
            business_term_start=date(2015, 3, 20),
            business_term_end=None,  # 长期
            registered_capital_10k=Decimal("5000.00"),
        )
        cls.staff = Staff.objects.create(
            library=cls.library,
            name="张三",
            id_number="110108197901011234",  # → 男（110108 地区码隐含，但 gender 字段为准）
            gender="1",
            position="总经理",
            bidder_identity="3",
        )
        cls.task = TaskBid.objects.create(
            bid_name="测试", creator_id=1, dept_belong_id=1,
            company_id=cls.library.id,
        )

    def test_fill_full_template(self):
        """完整"法定代表人身份证明"模板填充。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "投 标 人：\n单位性质：\n地 址：\n成立时间： 年 月 日\n经营期限：\n姓 名： 性 别：\n年 龄： 职 务："
        out = fill_label_slots(template, self.task)
        self.assertIn("北京XX科技有限公司", out)
        self.assertIn("有限责任公司", out)
        self.assertIn("北京市海淀区XX路1号", out)
        self.assertIn("2015年3月20日", out)
        self.assertIn("张三", out)
        self.assertIn("男", out)
        self.assertIn("总经理", out)

    def test_fill_company_fields_only(self):
        """只含公司字段的模板。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "投标单位：\n注册地址：\n注册资本："
        out = fill_label_slots(template, self.task)
        self.assertIn("投标单位：北京XX科技有限公司", out)
        self.assertIn("注册地址：北京市海淀区XX路1号", out)
        self.assertIn("注册资本：5000.00万元", out)

    def test_fill_staff_fields_only(self):
        """只含人员字段的模板。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "姓名：\n性别：\n职务："
        out = fill_label_slots(template, self.task)
        self.assertIn("姓名：张三", out)
        self.assertIn("性别：男", out)
        self.assertIn("职务：总经理", out)

    def test_missing_staff_leaves_blank(self):
        """无法人时，人员字段保留原标签行。"""
        from credit_library.services.slot_filler import fill_label_slots
        Staff.objects.all().delete()
        template = "姓名：\n职务："
        out = fill_label_slots(template, self.task)
        self.assertIn("姓名：", out)
        self.assertIn("职务：", out)

    def test_unknown_label_preserved(self):
        """未知标签原样保留。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "不存在的标签：\n正文内容"
        out = fill_label_slots(template, self.task)
        self.assertIn("不存在的标签：", out)
        self.assertIn("正文内容", out)

    def test_body_text_preserved(self):
        """正文行（非标签模式）原样保留。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "系 （投标人名称）的法定代表人。\n特此证明。"
        out = fill_label_slots(template, self.task)
        self.assertIn("系 （投标人名称）的法定代表人。", out)
        self.assertIn("特此证明。", out)

    def test_no_company_returns_unchanged(self):
        """task 无绑定时，模板原样返回。"""
        from credit_library.services.slot_filler import fill_label_slots
        task_no_company = TaskBid.objects.create(
            bid_name="测试2", creator_id=1, dept_belong_id=1)
        template = "投标人："
        out = fill_label_slots(template, task_no_company)
        self.assertEqual(out, template)

    def test_business_term_long(self):
        """经营期限至长期（end=None）。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "经营期限："
        out = fill_label_slots(template, self.task)
        self.assertIn("2015年3月20日至长期", out)

    def test_business_term_with_end(self):
        """经营期限有起止。"""
        from credit_library.services.slot_filler import fill_label_slots
        self.company.business_term_end = date(2045, 3, 19)
        self.company.save()
        template = "经营期限："
        out = fill_label_slots(template, self.task)
        self.assertIn("至2045年3月19日", out)

    def test_synonym_labels(self):
        """同义标签（投标单位/我方/本公司）都能匹配到 company_name。"""
        from credit_library.services.slot_filler import fill_label_slots
        for label in ["投标单位：", "我方：", "本公司："]:
            out = fill_label_slots(label, self.task)
            self.assertIn("北京XX科技有限公司", out, f"标签 {label} 未正确匹配")

    def test_inline_placeholder_replaced(self):
        """行内占位符（如"成立时间： 年 月 日"）被值替换。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "成立时间： 年 月 日"
        out = fill_label_slots(template, self.task)
        self.assertIn("2015年3月20日", out)
        # 占位符" 年 月 日"应被替换
        self.assertNotIn("年 月 日", out)

    def test_uscc_synonym(self):
        """信用代码同义标签。"""
        from credit_library.services.slot_filler import fill_label_slots
        template = "社会信用代码："
        out = fill_label_slots(template, self.task)
        self.assertIn("91110108MA00XXXX0X", out)


class EnforceTemplateFieldsTest(TestCase):
    """测试 LLM 输出的模板字段白名单过滤。"""

    def test_removes_unauthorized_field(self):
        """LLM 擅自新增的字段应被删除。"""
        template = "投 标 人：\n地 址：\n成立时间： 年 月 日\n姓 名： 性 别："
        # LLM 输出了模板字段 + 擅自加了"统一社会信用代码"
        llm_output = (
            "投 标 人：北京XX科技有限公司\n"
            "地 址：北京市海淀区XX路1号\n"
            "成立时间：2015年3月20日\n"
            "姓 名：张三  性 别：男\n"
            "企业统一社会信用代码：91110000XXXXXXXXXX"  # ← 模板里没有，应删除
        )
        filtered = WriteContent._enforce_template_fields(template, llm_output)
        self.assertIn("北京XX科技有限公司", filtered)
        self.assertIn("北京市海淀区XX路1号", filtered)
        self.assertIn("张三", filtered)
        self.assertNotIn("统一社会信用代码", filtered)

    def test_preserves_body_text(self):
        """不含标签的正文行应保留。"""
        template = "投 标 人："
        llm_output = (
            "投 标 人：北京XX科技有限公司\n"
            "系 （投标人名称）的法定代表人。\n"
            "特此证明。"
        )
        filtered = WriteContent._enforce_template_fields(template, llm_output)
        self.assertIn("系 （投标人名称）的法定代表人。", filtered)
        self.assertIn("特此证明。", filtered)

    def test_empty_template_no_filter(self):
        """模板为空时不过滤。"""
        llm_output = "任意内容"
        filtered = WriteContent._enforce_template_fields("", llm_output)
        self.assertEqual(filtered, llm_output)

    def test_multifield_line_kept(self):
        """一行多字段（如"姓 名： 性 别："）只要含允许标签就保留。"""
        template = "姓 名： 性 别："
        llm_output = "姓 名：张三  性 别：男\n注册资本：500万元"  # 注册资本不在模板中
        filtered = WriteContent._enforce_template_fields(template, llm_output)
        self.assertIn("张三", filtered)
        self.assertIn("男", filtered)
        self.assertNotIn("注册资本", filtered)
