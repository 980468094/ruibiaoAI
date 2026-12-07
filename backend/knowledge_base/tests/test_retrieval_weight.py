# backend/knowledge_base/tests/test_retrieval_weight.py
import os
from unittest.mock import patch
from django.test import SimpleTestCase
from knowledge_base.retrieval.hybrid_search import HybridSearcher


class _FakeHit:
    """模拟 pymilvus search 返回的单条命中(r.id/r.distance/r.entity.get)。"""

    def __init__(self, hit_id, distance, entity):
        self.id = hit_id
        self.distance = distance
        self.entity = entity


class _FakeMilvus:
    """search 返回一条向量命中,query(关键词)为空 → 走向量→融合→rerank 路径。"""

    def search(self, **kwargs):
        entity = {
            "data_text": "水处理 工艺 出水水质 描述",
            "doc_id": "1", "mom_id": "", "heading": "工艺方案",
            "chunk_order": 0, "level_int": 1, "keywords": "水处理",
            "important_kwd": "", "tag_kwd": "", "root_id": "",
        }
        return [[_FakeHit(1, 0.1, entity)]]

    def query(self, **kwargs):
        return []


class _TermOnlyMilvus:
    """search(向量) 零命中,query(关键词) 命中一条 → 纯关键词命中的融合路径。"""

    def search(self, **kwargs):
        return [[]]

    def query(self, **kwargs):
        return [{
            "document_id": 2, "data_text": "水处理水处理",
            "doc_id": "2", "mom_id": "", "heading": "",
            "chunk_order": 0, "level_int": 1, "keywords": "",
            "important_kwd": "", "tag_kwd": "", "root_id": "",
        }]


class TestHybridRerankAndWeight(SimpleTestCase):
    def test_search_attaches_final_score(self):
        # 一条向量命中经融合 → rerank。rerank 未接入则该结果无 final_score 键 → 红
        searcher = HybridSearcher(_FakeMilvus())
        results = searcher.search(
            collection_name="c", query_text="水处理",
            query_vector=[0.1] * 8, top_k=5, similarity_threshold=0.0,
        )
        self.assertEqual(len(results), 1)
        self.assertIn("final_score", results[0])
        # rerank 后的最终排序键需存在且可比较
        self.assertIsInstance(results[0]["final_score"], float)

    def test_weight_from_env(self):
        with patch.dict(os.environ, {"HYBRID_TERM_WEIGHT": "0.5", "HYBRID_VECTOR_WEIGHT": "0.5"}):
            s = HybridSearcher(_FakeMilvus())
            self.assertAlmostEqual(s.term_weight, 0.5)
            self.assertAlmostEqual(s.vector_weight, 0.5)

    def test_filter_uses_final_score_not_pre_blend_score(self):
        # 纯关键词命中(向量 miss):pre-rerank score(=term_weight*term,~0.06)<0.1,
        # 但 BM25 融合后的 final_score(~0.43)达标 → 过滤键须用 final_score(与排序键一致),
        # 否则 BM25 本要召回的该命中会被 0.1 阈值误滤,导致 test 断言 len==0 失败。
        searcher = HybridSearcher(_TermOnlyMilvus())
        results = searcher.search(
            collection_name="c", query_text="水处理",
            query_vector=[0.1] * 8, top_k=5, similarity_threshold=0.1,
        )
        self.assertEqual(len(results), 1)
        self.assertIn("final_score", results[0])
        self.assertGreaterEqual(results[0]["final_score"], 0.1)
        self.assertLess(results[0]["score"], 0.1)
