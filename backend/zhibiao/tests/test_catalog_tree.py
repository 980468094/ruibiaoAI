from django.test import TestCase
from zhibiao.models import TaskBid, TaskCatalogueFull


class TaskCatalogueFullSourceTest(TestCase):
    def test_source_default_is_generated(self):
        task = TaskBid.objects.create(bid_name='测试标书')
        node = TaskCatalogueFull.objects.create(
            task=task, catalogue_title='测试章节', level=1, sort_order=0,
        )
        self.assertEqual(node.source, 'generated')
