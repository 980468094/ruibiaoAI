"""media_gallery.utils.create_collect 向量维度自愈单元测试

覆盖三类场景：集合维度与配置一致（不动）、空集合并维度过期（删除重建）、
非空集合并维度过期（抛错，避免静默丢数据）。
"""
from unittest.mock import MagicMock

from django.test import SimpleTestCase

from media_gallery.utils import create_collect

TEST_COLLECTION = "picture_manage_test"


class TestCreateCollectDimensionSelfHeal(SimpleTestCase):
    def _client(self, exists=True, dim=4096, rows=0, after_drop_exists=False):
        client = MagicMock()
        # list_collections：首次查询返回“是否已存在”；删除后再次查询返回 after_drop_exists
        client.list_collections.side_effect = [
            [TEST_COLLECTION] if exists else [],
            [TEST_COLLECTION] if after_drop_exists else [],
        ]
        client.describe_collection.return_value = {
            "fields": [{"name": "data_vector", "params": {"dim": dim}}]
        }
        client.get_collection_stats.return_value = {"row_count": rows}
        return client

    def test_matching_dim_is_noop(self):
        client = self._client(dim=1024)  # 与 EMBEDDING_DIMENSION=1024 一致
        create_collect(client, TEST_COLLECTION)
        client.drop_collection.assert_not_called()
        client.create_collection.assert_not_called()

    def test_empty_mismatched_collection_is_recreated(self):
        client = self._client(dim=4096, rows=0)  # 旧 4096 空集合
        create_collect(client, TEST_COLLECTION)
        client.drop_collection.assert_called_once_with(TEST_COLLECTION)
        client.create_collection.assert_called_once()

    def test_nonempty_mismatched_collection_raises(self):
        client = self._client(dim=4096, rows=5)  # 旧 4096 但含数据
        with self.assertRaisesRegex(RuntimeError, "需手动迁移"):
            create_collect(client, TEST_COLLECTION)
        client.drop_collection.assert_not_called()

    def test_missing_collection_is_created(self):
        client = self._client(exists=False)
        create_collect(client, TEST_COLLECTION)
        client.drop_collection.assert_not_called()
        client.create_collection.assert_called_once()
