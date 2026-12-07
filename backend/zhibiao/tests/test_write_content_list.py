from django.test import TestCase
from rest_framework.test import APIClient
from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueFull


class WriteContentListTest(TestCase):
    """GET /api/writecontentf/?task= 参数校验回归测试。

    历史 bug：前端在无 id 的路由下进入正文编写页，把 JS 的 undefined 拼进
    URL（?task=undefined），list() 未校验直接 filter(task='undefined')，
    触发 ValueError: Field 'id' expected a number but got 'undefined'（500）。
    """

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username='test_admin', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书')

    def _create_node(self, **kwargs):
        defaults = dict(task=self.task, catalogue_title='第一章', level=1,
                        sort_order=0, index=1)
        defaults.update(kwargs)
        return TaskCatalogueFull.objects.create(**defaults)

    def test_task_undefined_rejected(self):
        resp = self.client.get('/api/writecontentf/', {'task': 'undefined'})
        self.assertNotEqual(resp.json()['code'], 2000)
        self.assertIn('task', resp.json()['msg'])

    def test_task_missing_rejected(self):
        resp = self.client.get('/api/writecontentf/')
        self.assertNotEqual(resp.json()['code'], 2000)

    def test_task_non_numeric_rejected(self):
        resp = self.client.get('/api/writecontentf/', {'task': 'abc'})
        self.assertNotEqual(resp.json()['code'], 2000)

    def test_task_empty_rejected(self):
        resp = self.client.get('/api/writecontentf/', {'task': ''})
        self.assertNotEqual(resp.json()['code'], 2000)

    def test_valid_task_returns_tree(self):
        self._create_node()
        resp = self.client.get('/api/writecontentf/', {'task': self.task.id})
        self.assertEqual(resp.json()['code'], 2000)
        self.assertEqual(len(resp.json()['data']), 1)
        self.assertEqual(resp.json()['data'][0]['catalogue_title'], '第一章')
