"""search_service.kb_semantic_search 的 tender 剔除范围单元测试.

验证 tender-drop 仅限技术标写作链路(kb_semantic_search 的 drop_tender=True opt-in),
通用端点默认(drop_tender=False)保留含招标在内的全类型文档。
用假 searcher/retriever/embedding 替换进程内单例 _store 的内部缓存,不依赖真实 Milvus
(drop 路径经 drop_tender_doc_results 调用 close_old_connections(),会关闭 atomic 事务内
连接,须用 TransactionTestCase 提供测试库,理由同 zhibiao test_tech_tools)。
"""
from django.test import TransactionTestCase

from knowledge_base.models import KBDocument, KnowledgeBase
from knowledge_base.retrieval import search_service


def _hit(doc, order, score):
    return {
        "score": score,
        "final_score": score,
        "similarity": score,
        "heading": doc.file_name,
        "data_text": f"正文-{doc.file_name}",
        "doc_id": str(doc.id),
        "chunk_order": order,
    }


class _FakeEmbed:
    def embed_query(self, query):
        return [0.1, 0.2]


class _FakeSearcher:
    def __init__(self, hits):
        self.hits = hits

    def search(self, **kwargs):
        return [dict(h) for h in self.hits]


class _FakePCR:
    def retrieve_with_parent_context(self, collection_name, chunks, top_k, similarity_threshold):
        return [dict(c) for c in chunks]


class TestKbSemanticSearchDropTender(TransactionTestCase):
    def setUp(self):
        kb = KnowledgeBase.objects.create(name="kb_svc", kb_type="personal", status="success")
        self.d_tender = KBDocument.objects.create(kb=kb, file_name="招标书.pdf", file_type="tender")
        self.d_prod = KBDocument.objects.create(kb=kb, file_name="产品手册.docx", file_type="product")

    def _patch_store(self, hits):
        """用假组件替换单例 _store 的懒加载缓存;返回还原器。"""
        store = search_service._store
        orig = (store._searcher, store._pcr, store._embedding)
        store._searcher = _FakeSearcher(hits)
        store._pcr = _FakePCR()
        store._embedding = _FakeEmbed()

        def _restore():
            store._searcher, store._pcr, store._embedding = orig

        return _restore

    def test_default_keeps_tender(self):
        # 通用端点不传 drop_tender(默认 False):tender 与 product 均保留
        hits = [_hit(self.d_tender, 1, 0.9), _hit(self.d_prod, 2, 0.5)]
        restore = self._patch_store(hits)
        try:
            out = search_service.kb_semantic_search(["c1"], "水处理", top_k=5)
        finally:
            restore()
        doc_ids = {r["doc_id"] for r in out}
        self.assertIn(str(self.d_tender.id), doc_ids)
        self.assertIn(str(self.d_prod.id), doc_ids)

    def test_drop_tender_true_drops_tender(self):
        # 写作链路(opt-in drop_tender=True):剔除 tender,product 保留
        hits = [_hit(self.d_tender, 1, 0.9), _hit(self.d_prod, 2, 0.5)]
        restore = self._patch_store(hits)
        try:
            out = search_service.kb_semantic_search(["c1"], "水处理", top_k=5, drop_tender=True)
        finally:
            restore()
        doc_ids = {r["doc_id"] for r in out}
        self.assertNotIn(str(self.d_tender.id), doc_ids)
        self.assertIn(str(self.d_prod.id), doc_ids)
