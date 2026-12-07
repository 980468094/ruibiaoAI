"""
第三步目录回显与重新生成守卫测试。

背景：stpeThird（目录编写）组件每次重新挂载（刷新页面、从任务列表重进）
都会连 writecatalogue 重新生成目录，该接口默认 is_regenerate=true，会先清空
TaskCatalogueSummary 再重跑 LLM，已生成内容全部丢失；为防误重生成，第三步
"上一步"长期被禁用，用户进入第三步后无法回看第二步的招标文件解读。

现在：
1. 新增 GET /api/catalogue_saved/ 按任务回显已生成的思路与目录，
   前端挂载时先回显，仅在无数据时才走生成链路；
2. writecatalogue 的 is_regenerate=false 分支补全为"已有数据原样返回、
   绝不清库"，重新生成必须显式传 is_regenerate=true。
"""
from django.test import TestCase
from rest_framework.test import APIClient
from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueSummary, TaskCatalogueStr


class CatalogueSavedViewTest(TestCase):
    """GET /api/catalogue_saved/?task_id= 回显接口"""

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username='test_admin', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书')

    def test_missing_task_id_rejected(self):
        resp = self.client.get('/api/catalogue_saved/')
        self.assertNotEqual(resp.json()['code'], 2000)

    def test_non_numeric_task_id_rejected(self):
        # 非数字 task_id 不能走到 filter（否则 ValueError 变 500）
        resp = self.client.get('/api/catalogue_saved/', {'task_id': 'abc'})
        self.assertNotEqual(resp.json()['code'], 2000)

    def test_empty_when_no_saved_data(self):
        resp = self.client.get('/api/catalogue_saved/', {'task_id': self.task.id})
        self.assertEqual(resp.json()['code'], 2000)
        self.assertEqual(resp.json()['data']['ideas'], [])
        self.assertEqual(resp.json()['data']['catalog'], [])

    def test_returns_ideas_and_catalog_in_index_order(self):
        # 故意乱序创建，验证按 index/sort_order 排序回显
        TaskCatalogueSummary.objects.create(
            task=self.task, index=2, catalogue_title='第二章', type='技术标', results='2.1 方案要点')
        TaskCatalogueSummary.objects.create(
            task=self.task, index=1, catalogue_title='第一章', type='技术标', results='1.1 背景')
        TaskCatalogueStr.objects.create(
            task=self.task, catalogue_title='第二章', catalogue_content='2 第二章', chapter_num=2, sort_order=2)
        TaskCatalogueStr.objects.create(
            task=self.task, catalogue_title='第一章', catalogue_content='1 第一章', chapter_num=1, sort_order=1)

        resp = self.client.get('/api/catalogue_saved/', {'task_id': self.task.id})
        self.assertEqual(resp.json()['code'], 2000)
        data = resp.json()['data']
        self.assertEqual([i['title'] for i in data['ideas']], ['第一章', '第二章'])
        self.assertEqual(data['ideas'][0]['results'], '1.1 背景')
        self.assertEqual([c['catalog'] for c in data['catalog']], ['1 第一章', '2 第二章'])


class WriteCatalogueRegenerateGuardTest(TestCase):
    """writecatalogue 的 is_regenerate 守卫：false 不得清库，默认（true）清库重建"""

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username='test_admin2', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书二')
        TaskCatalogueSummary.objects.create(
            task=self.task, index=1, catalogue_title='旧章节', type='技术标')

    def test_is_regenerate_false_returns_saved_outline_without_delete(self):
        resp = self.client.get(
            '/api/writecatalogue/', {'task_id': self.task.id, 'is_regenerate': 'false'})
        body = resp.json()
        self.assertEqual(body['code'], 2000)
        self.assertEqual(body['data']['regenerated'], False)
        self.assertEqual(body['data']['outline'][0]['title'], '旧章节')
        self.assertEqual(TaskCatalogueSummary.objects.filter(task=self.task).count(), 1)

    def test_default_regenerate_clears_existing_rows(self):
        # 默认 is_regenerate=true：已有行在返回响应前就被清空；
        # 无解析数据时 event_stream 走 fail-fast 错误分支，不会调用 LLM，
        # 流体内容无需消费即可断言删除已发生
        resp = self.client.get('/api/writecatalogue/', {'task_id': self.task.id})
        self.assertTrue(resp.streaming)
        self.assertEqual(TaskCatalogueSummary.objects.filter(task=self.task).count(), 0)
