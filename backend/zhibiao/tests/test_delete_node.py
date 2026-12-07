from django.test import TestCase
from rest_framework.test import APIClient
from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueFull


class DeleteNodeTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        # CustomPermission 拒绝匿名；用超级用户绕过（is_superuser=True 直接放行）
        self.user = Users.objects.create(username='test_admin', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书')

    def test_cascade_delete(self):
        parent = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='章节', level=1, sort_order=0)
        child = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='子项', level=2, sort_order=0, parent_id=parent.id)
        grand = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='孙项', level=3, sort_order=0, parent_id=child.id)
        resp = self.client.delete(f'/api/writecataloguefull1/{parent.id}/')
        self.assertEqual(resp.json()['code'], 2000)
        self.assertFalse(TaskCatalogueFull.objects.filter(id=parent.id).exists())
        self.assertFalse(TaskCatalogueFull.objects.filter(id=child.id).exists())
        self.assertFalse(TaskCatalogueFull.objects.filter(id=grand.id).exists())
