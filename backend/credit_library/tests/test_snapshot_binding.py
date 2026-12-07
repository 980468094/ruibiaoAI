"""P2-T2: 快照绑定机制测试 — 模板插入时冻结快照 + 槽位识别。"""
from django.test import TestCase

from credit_library.models import BusinessTemplate, CreditLibrary
from zhibiao.models import TaskBid, TaskCatalogueFull


class SnapshotBindingTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.library = CreditLibrary.objects.create(name="测试资信库")
        cls.template = BusinessTemplate.objects.create(
            library=cls.library, name="法定代表人身份证明",
            node_type="qualification",
            content="<h2>法定代表人身份证明</h2><p>单位名称：{{company_name}}</p><p>法人：{{legal_person}}</p>")
        cls.task = TaskBid.objects.create(bid_name="测试标书", creator_id=1, dept_belong_id=1)
        cls.root = TaskCatalogueFull.objects.create(
            task=cls.task, catalogue_title="商务标", level=1, sort_order=0,
            content="", creator_id=1, dept_belong_id=1)

    def test_insert_freeses_snapshot(self):
        """插入模板时，节点的 template_snapshot 冻结模板原文。"""
        from credit_library.views.business_template import BusinessTemplateViewSet
        # 直接调用内部方法模拟插入
        vs = BusinessTemplateViewSet()
        tree = {"title": "法定代表人身份证明", "level": 1,
                "content": "<p>单位名称：{{company_name}}</p><p>法人：{{legal_person}}</p>",
                "children": []}
        created = vs._create_template_nodes(
            self.task, tree, self.root.id, 0, 1, 2)
        inst = TaskCatalogueFull.objects.get(id=created['id'])
        self.assertEqual(inst.template_snapshot, tree['content'])
        self.assertEqual(inst.source, 'template')

    def test_insert_sets_source_ref(self):
        """插入模板时 source_ref 记录模板 ID。"""
        from credit_library.views.business_template import BusinessTemplateViewSet
        vs = BusinessTemplateViewSet()
        tree = {"title": "测试", "level": 1, "content": "<p>正文</p>", "children": []}
        created = vs._create_template_nodes(
            self.task, tree, self.root.id, 0, 1, 2, template_id=self.template.id)
        inst = TaskCatalogueFull.objects.get(id=created['id'])
        self.assertEqual(inst.source_ref, f"template:{self.template.id}")

    def test_insert_inherits_node_type_and_slot_type(self):
        """插入模板时继承 node_type，并按规则推导 slot_type。"""
        from credit_library.views.business_template import BusinessTemplateViewSet
        vs = BusinessTemplateViewSet()
        tree = {"title": "资质", "level": 1, "content": "<p>资质</p>", "children": [],
                "node_type": "qualification"}
        created = vs._create_template_nodes(
            self.task, tree, self.root.id, 0, 1, 2,
            template_id=self.template.id)
        inst = TaskCatalogueFull.objects.get(id=created['id'])
        self.assertEqual(inst.node_type, "qualification")
        self.assertEqual(inst.slot_type, "material")

    def test_slot_type_mapping(self):
        """node_type → slot_type 映射规则。"""
        from credit_library.services.slot_mapper import node_type_to_slot_type
        self.assertEqual(node_type_to_slot_type("qualification"), "material")
        self.assertEqual(node_type_to_slot_type("performance"), "material")
        self.assertEqual(node_type_to_slot_type("personnel"), "material")
        self.assertEqual(node_type_to_slot_type("technical"), "text")
        self.assertEqual(node_type_to_slot_type("business"), "simple")
        self.assertEqual(node_type_to_slot_type("management"), "text")
        self.assertEqual(node_type_to_slot_type("other"), "text")
        self.assertEqual(node_type_to_slot_type(None), "text")
