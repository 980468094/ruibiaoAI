"""P6: 材料槽位推荐排序测试。"""
from django.test import TestCase

from credit_library.models import (
    BusinessTemplate, CreditLibrary, CompanyInfo, Qualification, Staff,
)
from zhibiao.models import TaskBid, TaskCatalogueFull


class SlotRankingTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.library = CreditLibrary.objects.create(name="测试资信库")
        cls.company = CompanyInfo.objects.create(
            library=cls.library, company_name="测试科技有限公司",
            legal_person="张三", established_at="2010-05-20",
            unified_social_credit_code="91110000MA1234567X",
            enterprise_type="有限责任公司")
        cls.task = TaskBid.objects.create(
            bid_name="测试标书", creator_id=1, dept_belong_id=1,
            company_id=cls.library.id, company_name="测试科技有限公司")
        # 多个资质：名称含"建筑"的应排前面
        cls.q1 = Qualification.objects.create(
            library=cls.library, name="建筑工程施工总承包一级",
            number="A111", valid_from="2020-01-01", valid_to="2030-01-01")
        cls.q2 = Qualification.objects.create(
            library=cls.library, name="市政公用工程施工总承包二级",
            number="A222", valid_from="2020-01-01", valid_to="2028-01-01")
        cls.q3 = Qualification.objects.create(
            library=cls.library, name="信息系统集成三级",
            number="A333", valid_from="2020-01-01", valid_to="2025-01-01")

    def test_recommend_ranks_by_title_keyword(self):
        """节点标题含关键词时，匹配的证书排前面。"""
        from credit_library.services.slot_filler import recommend_material_slots
        recs = recommend_material_slots(
            self.task, slot_key="cert:qualification", node_title="企业资质")
        self.assertTrue(len(recs) >= 3)
        # "建筑"相关应排在"信息系统"前面
        names = [r["name"] for r in recs]
        building_idx = next(i for i, n in enumerate(names) if "建筑" in n)
        it_idx = next(i for i, n in enumerate(names) if "信息" in n)
        self.assertLess(building_idx, it_idx)

    def test_recommend_includes_score(self):
        """推荐结果含相关性评分 score。"""
        from credit_library.services.slot_filler import recommend_material_slots
        recs = recommend_material_slots(
            self.task, slot_key="cert:qualification", node_title="项目经理资质")
        for r in recs:
            self.assertIn("score", r)
            self.assertIsInstance(r["score"], (int, float))

    def test_recommend_sorted_descending(self):
        """推荐结果按 score 降序排列。"""
        from credit_library.services.slot_filler import recommend_material_slots
        recs = recommend_material_slots(
            self.task, slot_key="cert:qualification", node_title="建筑工程施工")
        scores = [r["score"] for r in recs]
        self.assertEqual(scores, sorted(scores, reverse=True))
