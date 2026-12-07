from django.test import TestCase
from rest_framework.test import APIClient
from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueFull, TaskCatalogueSummary


class ReorderTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        # CustomPermission 拒绝匿名；用超级用户绕过（is_superuser=True 直接放行）
        self.user = Users.objects.create(username='test_admin', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书')

    def test_sibling_reorder(self):
        a = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='A', level=1, sort_order=0, index=1)
        b = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='B', level=1, sort_order=1, index=2)
        TaskCatalogueSummary.objects.create(task=self.task, index=1, catalogue_title='A', type='商务标')
        TaskCatalogueSummary.objects.create(task=self.task, index=2, catalogue_title='B', type='商务标')
        resp = self.client.post('/api/writecataloguefull1/reorder/',
                                {'nodes': [{'id': a.id, 'parent_id': None, 'sort_order': 1},
                                           {'id': b.id, 'parent_id': None, 'sort_order': 0}]},
                                format='json')
        self.assertEqual(resp.json()['code'], 2000)
        order = list(TaskCatalogueFull.objects.filter(task=self.task, level=1)
                     .order_by('sort_order').values_list('catalogue_title', flat=True))
        self.assertEqual(order, ['B', 'A'])
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual(a.index, 2)
        self.assertEqual(b.index, 1)
        self.assertEqual(TaskCatalogueSummary.objects.get(catalogue_title='A').index, 2)
        self.assertEqual(TaskCatalogueSummary.objects.get(catalogue_title='B').index, 1)

    def test_cross_level_reorder(self):
        a = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='A', level=1, sort_order=0, index=1)
        TaskCatalogueFull.objects.create(task=self.task, catalogue_title='B', level=2, sort_order=0, index=1, parent_id=a.id)
        c = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='C', level=1, sort_order=1, index=2)
        TaskCatalogueSummary.objects.create(task=self.task, index=1, catalogue_title='A', type='商务标')
        TaskCatalogueSummary.objects.create(task=self.task, index=2, catalogue_title='C', type='商务标')
        # 将顶层章节 C 拖入章节 A 下（跨层移动）
        resp = self.client.post('/api/writecataloguefull1/reorder/',
                                {'nodes': [{'id': c.id, 'parent_id': a.id, 'sort_order': 0}]},
                                format='json')
        self.assertEqual(resp.json()['code'], 2000)
        a.refresh_from_db(); c.refresh_from_db()
        # C 的 level 被重算为父级 level+1 = 2
        self.assertEqual(c.parent_id, a.id)
        self.assertEqual(c.level, 2)
        # C 不再作为顶层章节被重排：index 与 summary.index 保持不变（不被写入 1..n）
        self.assertEqual(c.index, 2)
        self.assertEqual(TaskCatalogueSummary.objects.get(catalogue_title='C').index, 2)
        # 顶层章节按 parent_id is None 选取，仅 A：index 与 summary.index 仍为 1..n
        top = list(TaskCatalogueFull.objects.filter(task=self.task, parent_id=None)
                   .order_by('sort_order').values_list('catalogue_title', flat=True))
        self.assertEqual(top, ['A'])
        self.assertEqual(a.index, 1)
        self.assertEqual(TaskCatalogueSummary.objects.get(catalogue_title='A').index, 1)
