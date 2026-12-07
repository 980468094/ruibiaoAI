# zhibiao/tests/test_insert_to_catalog.py
from django.test import TestCase
from rest_framework.test import APIClient
from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueFull
from credit_library.models import BusinessTemplate, CreditLibrary


class InsertToCatalogTest(TestCase):
    def setUp(self):
        # 与 test_reorder/test_add_node/test_delete_node 相同的超级用户认证模式
        self.client = APIClient()
        self.user = Users.objects.create(username='test_admin', is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name='测试标书')
        self.ch1 = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title='第一章 商务部分', level=1, sort_order=0, index=1)
        self.ch2 = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title='第二章 技术部分', level=1, sort_order=1, index=2)
        lib = CreditLibrary.objects.create(name='测试库')
        self.tpl = BusinessTemplate.objects.create(
            library=lib, name='投标函',
            content='## 致词\n感谢贵方。\n## 报价\n总价壹千万元。')

    def _insert(self, target_id, position):
        resp = self.client.post(
            f'/api/credit/business_template/{self.tpl.id}/insert_to_catalog/',
            {'task_id': self.task.id, 'target_id': target_id, 'position': position},
            format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()['data']

    def test_insert_after(self):
        data = self._insert(self.ch1.id, 'after')
        new_root = TaskCatalogueFull.objects.get(id=data['id'])
        self.assertEqual(new_root.catalogue_title, '投标函')
        self.assertEqual(new_root.parent_id, None)
        self.assertEqual(new_root.level, 1)
        self.assertEqual(new_root.source, 'template')
        # 拖入的模板节点初始为待编写，实际内容在编写环节按模板生成
        self.assertEqual(new_root.status, 0)
        self.assertEqual(new_root.word_count, 0)
        order = list(TaskCatalogueFull.objects.filter(task=self.task, level=1)
                     .order_by('sort_order').values_list('catalogue_title', flat=True))
        self.assertEqual(order, ['第一章 商务部分', '投标函', '第二章 技术部分'])

    def test_insert_child(self):
        data = self._insert(self.ch1.id, 'child')
        # child 插入跳过模板根包装，返回直接挂在目标下的子节点列表
        self.assertEqual(len(data), 2)
        for item in data:
            node = TaskCatalogueFull.objects.get(id=item['id'])
            self.assertEqual(node.parent_id, self.ch1.id)
            self.assertEqual(node.level, 2)
        self.assertEqual(data[0]['title'], '致词')
        self.assertEqual(data[1]['title'], '报价')

    def test_insert_before_renumber(self):
        self._insert(self.ch2.id, 'before')
        order = list(TaskCatalogueFull.objects.filter(task=self.task, level=1)
                     .order_by('sort_order').values_list('catalogue_title', flat=True))
        self.assertEqual(order, ['第一章 商务部分', '投标函', '第二章 技术部分'])

    def test_insert_before_gapped(self):
        # 手动制造 sort_order 缺口：ch1=0, ch2=3
        TaskCatalogueFull.objects.filter(id=self.ch2.id).update(sort_order=3)
        self._insert(self.ch2.id, 'before')
        order = list(TaskCatalogueFull.objects.filter(task=self.task, level=1)
                     .order_by('sort_order').values_list('catalogue_title', flat=True))
        self.assertEqual(order, ['第一章 商务部分', '投标函', '第二章 技术部分'])

    def test_invalid_position(self):
        resp = self.client.post(
            f'/api/credit/business_template/{self.tpl.id}/insert_to_catalog/',
            {'task_id': self.task.id, 'target_id': self.ch1.id, 'position': 'inside'},
            format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertNotEqual(resp.json()['code'], 2000)

    def test_insert_flat_template_as_child(self):
        """内容开头带同名文档标题的扁平模板，插入为子节点时应只产生一个节点"""
        self.tpl.content = '# 法定代表人身份证明\n投标人名称：xx公司\n姓名：张三'
        self.tpl.name = '法定代表人身份证明'
        self.tpl.save()
        data = self._insert(self.ch1.id, 'child')
        # child 插入返回列表
        self.assertEqual(len(data), 1)
        node = TaskCatalogueFull.objects.get(id=data[0]['id'])
        self.assertEqual(node.catalogue_title, '法定代表人身份证明')
        self.assertEqual(node.parent_id, self.ch1.id)
        self.assertEqual(node.level, 2)
        self.assertEqual(
            TaskCatalogueFull.objects.filter(task=self.task, parent_id=node.id).count(), 0)
        self.assertIn('投标人名称：xx公司', node.content)

    def test_insert_flat_template_after(self):
        """扁平模板同级插入：单个叶子节点，内容为全文，不产生两级同名目录"""
        self.tpl.content = '# 法定代表人身份证明\n投标人名称：xx公司'
        self.tpl.name = '法定代表人身份证明'
        self.tpl.save()
        data = self._insert(self.ch1.id, 'after')
        new_root = TaskCatalogueFull.objects.get(id=data['id'])
        self.assertEqual(new_root.catalogue_title, '法定代表人身份证明')
        self.assertEqual(new_root.level, 1)
        self.assertEqual(data['children'], [])
        self.assertIn('投标人名称：xx公司', new_root.content)
        self.assertEqual(new_root.source, 'template')
        self.assertEqual(new_root.status, 0)

    def test_insert_flat_template_with_suffix_heading_as_child(self):
        """内容以"模板名+格式词"标题开头（如"法定代表人身份证明书"）的扁平模板，
        插入为子节点时只产生一个以模板名命名的节点，不产生两级冗余目录"""
        self.tpl.content = '# 法定代表人身份证明书\n投标人名称：xx公司\n姓名：张三'
        self.tpl.name = '法定代表人身份证明'
        self.tpl.save()
        data = self._insert(self.ch1.id, 'child')
        self.assertEqual(len(data), 1)
        node = TaskCatalogueFull.objects.get(id=data[0]['id'])
        self.assertEqual(node.catalogue_title, '法定代表人身份证明')
        self.assertEqual(node.parent_id, self.ch1.id)
        self.assertEqual(node.level, 2)
        self.assertEqual(
            TaskCatalogueFull.objects.filter(task=self.task, parent_id=node.id).count(), 0)
        self.assertIn('投标人名称：xx公司', node.content)

    def test_insert_flat_template_with_suffix_heading_after(self):
        """同级插入同场景：单个叶子节点，不产生两级同名目录"""
        self.tpl.content = '# 法定代表人身份证明书\n投标人名称：xx公司'
        self.tpl.name = '法定代表人身份证明'
        self.tpl.save()
        data = self._insert(self.ch1.id, 'after')
        new_root = TaskCatalogueFull.objects.get(id=data['id'])
        self.assertEqual(new_root.catalogue_title, '法定代表人身份证明')
        self.assertEqual(new_root.level, 1)
        self.assertEqual(data['children'], [])
        self.assertIn('投标人名称：xx公司', new_root.content)

    def test_anonymous_rejected(self):
        # 视图集 get_permissions 对写操作要求登录，匿名请求被 DRF 权限层拦截（code 4000）
        anon = APIClient()
        resp = anon.post(
            f'/api/credit/business_template/{self.tpl.id}/insert_to_catalog/',
            {'task_id': self.task.id, 'target_id': self.ch1.id, 'position': 'child'},
            format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertNotEqual(resp.json()['code'], 2000)
        # 未产生任何模板插入
        self.assertFalse(TaskCatalogueFull.objects.filter(source='template').exists())
