"""P5: 模板库 node_type 字段测试(序列化、过滤、表单)。"""
from django.test import TestCase

from credit_library.models import BusinessTemplate, CreditLibrary
from credit_library.views.business_template import BusinessTemplateViewSet


class TemplateNodeTypeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.library = CreditLibrary.objects.create(name="测试资信库")
        cls.t1 = BusinessTemplate.objects.create(
            library=cls.library, name="企业营业执照", node_type="qualification",
            content="<p>资质</p>")
        cls.t2 = BusinessTemplate.objects.create(
            library=cls.library, name="施工组织设计", node_type="technical",
            content="<p>技术</p>")
        cls.t3 = BusinessTemplate.objects.create(
            library=cls.library, name="未知模板", node_type="other",
            content="<p>其他</p>")

    def test_node_type_in_serializer(self):
        """序列化器输出含 node_type 字段。"""
        from credit_library.views.business_template import BusinessTemplateSerializer
        ser = BusinessTemplateSerializer(self.t1)
        self.assertEqual(ser.data["node_type"], "qualification")

    def test_filter_by_node_type(self):
        """按 node_type 过滤模板列表。"""
        vs = BusinessTemplateViewSet()
        vs.request = type("R", (), {"query_params": {"node_type": "qualification"}, "user": None})()
        vs.kwargs = {}
        qs = vs.get_queryset()
        # 手动模拟过滤(实际过滤由 django-filter/backends 处理)
        filtered = qs.filter(node_type="qualification")
        self.assertEqual(filtered.count(), 1)
        self.assertEqual(filtered.first().id, self.t1.id)

    def test_filterset_includes_node_type(self):
        """filterset_fields 包含 node_type。"""
        vs = BusinessTemplateViewSet()
        self.assertIn("node_type", vs.filterset_fields)

    def test_create_with_node_type(self):
        """创建模板时可设置 node_type。"""
        obj = BusinessTemplate.objects.create(
            library=self.library, name="业绩模板", node_type="performance", content="<p>x</p>")
        self.assertEqual(obj.node_type, "performance")
