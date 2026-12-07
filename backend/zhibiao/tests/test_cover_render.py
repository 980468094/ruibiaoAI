"""封面固定模板渲染测试: 放弃 LLM 排版,改为模板 + 槽位填充。"""
from django.test import TestCase

from credit_library.models import CreditLibrary, CompanyInfo
from zhibiao.models import TaskBid
from zhibiao.Util.cover_template import render_cover_html, parse_slot_values


class CoverTemplateTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.library = CreditLibrary.objects.create(name="测试资信库")
        cls.company = CompanyInfo.objects.create(
            library=cls.library, company_name="示例变压器股份有限公司",
            legal_person="张海斌", established_at="2010-05-20",
            unified_social_credit_code="91110000MA1234567X",
            enterprise_type="有限责任公司")

    def test_render_returns_html_with_company(self):
        """渲染封面 HTML 含投标人名称。"""
        task = TaskBid.objects.create(
            bid_name="测试", creator_id=1, dept_belong_id=1,
            company_id=self.library.id)
        html = render_cover_html(
            task, project_name="东南大学110kV变电站新建工程",
            label="正本", bid_type="商务技术标")
        self.assertIn("示例变压器股份有限公司", html)
        self.assertIn("张海斌", html)
        self.assertIn("东南大学110kV变电站新建工程", html)
        self.assertIn("正本", html)
        self.assertIn("商务技术标", html)
        # 固定版式结构
        self.assertIn("text-align:center", html)
        self.assertIn("font-size:32px", html)
        self.assertIn("招标人", html)

    def test_render_with_defaults(self):
        """不传可选参数时使用默认值。"""
        task = TaskBid.objects.create(
            bid_name="测试", creator_id=1, dept_belong_id=1,
            company_id=self.library.id)
        html = render_cover_html(task)
        self.assertIn("示例变压器股份有限公司", html)
        self.assertIn("副本", html)  # 默认副本

    def test_no_company_fallback(self):
        """未绑定资信库时优雅降级。"""
        task = TaskBid.objects.create(bid_name="测试", creator_id=1, dept_belong_id=1)
        html = render_cover_html(task, project_name="某项目")
        self.assertIn("某项目", html)
        self.assertIn("[待填写]", html)

    def test_no_meta_content(self):
        """渲染结果不含任何元话语/说明块。"""
        task = TaskBid.objects.create(
            bid_name="测试", creator_id=1, dept_belong_id=1,
            company_id=self.library.id)
        html = render_cover_html(task, label="正本")
        for kw in ["填写说明", "编制要点", "说明：", "备注：", "根据资信库"]:
            self.assertNotIn(kw, html, kw)

    def test_parse_slot_values(self):
        """从资信库提取封面槽位值。"""
        task = TaskBid.objects.create(
            bid_name="测试", creator_id=1, dept_belong_id=1,
            company_id=self.library.id)
        slots = parse_slot_values(task)
        self.assertEqual(slots["company_name"], "示例变压器股份有限公司")
        self.assertEqual(slots["legal_person"], "张海斌")
