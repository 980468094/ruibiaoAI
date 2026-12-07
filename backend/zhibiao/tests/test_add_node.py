from django.test import TestCase
from rest_framework.test import APIClient
from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueFull


class AddNodeTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        # CustomPermission 拒绝匿名；用超级用户绕过（is_superuser=True 直接放行）
        self.user = Users.objects.create(username='test_admin', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书')

    def test_add_chapter(self):
        resp = self.client.post('/api/writecataloguefull1/add_node/',
                                {'task_id': self.task.id, 'title': '第三章 综合实力'},
                                format='json')
        self.assertEqual(resp.json()['code'], 2000)
        node = TaskCatalogueFull.objects.get(id=resp.json()['data']['id'])
        self.assertEqual(node.level, 1)
        self.assertEqual(node.source, 'manual')
        self.assertEqual(node.status, 0)
        self.assertEqual(node.parent_id, None)

    def test_add_child(self):
        parent = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title='第一章', level=1, sort_order=0, index=1)
        resp = self.client.post('/api/writecataloguefull1/add_node/',
                                {'task_id': self.task.id, 'title': '1.1 新子项', 'parent_id': parent.id},
                                format='json')
        self.assertEqual(resp.json()['code'], 2000)
        node = TaskCatalogueFull.objects.get(id=resp.json()['data']['id'])
        self.assertEqual(node.parent_id, parent.id)
        self.assertEqual(node.level, 2)
        self.assertEqual(node.sort_order, 0)

    def test_missing_title(self):
        resp = self.client.post('/api/writecataloguefull1/add_node/',
                                {'task_id': self.task.id}, format='json')
        self.assertNotEqual(resp.json()['code'], 2000)
