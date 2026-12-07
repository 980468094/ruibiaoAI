"""P2 新字段测试：TaskCatalogueFull 的 node_type / source_ref / template_snapshot / slot_type / slot_data。"""
from django.test import TestCase

from zhibiao.models import TaskBid, TaskCatalogueFull


class P2FieldsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.task = TaskBid.objects.create(bid_name="测试标书", creator_id=1, dept_belong_id=1)

    def test_node_type_field_exists_with_defaults(self):
        """node_type 字段存在，默认空/None。"""
        obj = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="企业营业执照", level=2,
            sort_order=0, content="<p>内容</p>")
        self.assertTrue(hasattr(obj, "node_type"))
        self.assertIn(obj.node_type, ("", None, "qualification"))

    def test_source_ref_field_exists(self):
        """source_ref 字段存在，记录来源引用（模板ID或招标条款）。"""
        obj = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="类似工程业绩", level=2,
            sort_order=1, content="<p>业绩表</p>", source_ref="template:42")
        self.assertTrue(hasattr(obj, "source_ref"))
        self.assertEqual(obj.source_ref, "template:42")

    def test_template_snapshot_field_exists(self):
        """template_snapshot 字段存在，存冻结的模板原文。"""
        frozen = "<h2>法定代表人身份证明</h2><p>模板正文...</p>"
        obj = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="法定代表人身份证明", level=2,
            sort_order=2, content="", template_snapshot=frozen)
        self.assertTrue(hasattr(obj, "template_snapshot"))
        self.assertEqual(obj.template_snapshot, frozen)

    def test_slot_type_field_exists(self):
        """slot_type 字段存在，区分 simple/material/text。"""
        obj = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="项目经理简历", level=2,
            sort_order=3, content="<p>简历</p>", slot_type="material")
        self.assertTrue(hasattr(obj, "slot_type"))
        self.assertEqual(obj.slot_type, "material")

    def test_slot_data_field_exists(self):
        """slot_data JSON 字段存在，存槽位推荐/确认数据。"""
        import json
        data = {"recommended": [{"cert_id": 1, "name": "一级建造师"}], "confirmed": []}
        obj = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="项目经理简历", level=2,
            sort_order=4, content="<p>简历</p>", slot_type="material",
            slot_data=json.dumps(data))
        self.assertTrue(hasattr(obj, "slot_data"))
        self.assertEqual(json.loads(obj.slot_data), data)

    def test_source_field_still_works(self):
        """既有 source 字段行为不变。"""
        obj = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="测试", level=2,
            sort_order=5, content="<p>x</p>", source="template")
        self.assertEqual(obj.source, "template")
