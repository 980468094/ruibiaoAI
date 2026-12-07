"""
tech_tools 单元测试

测试技术标工具（直接调用同步 handler，规避 TestCase 事务 + sync_to_async 线程连接不可见问题）：
- query_gallery_images: 图库图片查询（按 GalleryImage 实际字段修复字段访问）
- search_knowledge: 知识库检索（修复 qa_query bug；Milvus 不可用时优雅降级不抛异常）
"""
from django.test import TestCase, TransactionTestCase

from zhibiao.copilot_tools.tech_tools import (
    _TechStore,
    _expand_bid_terms,
    _handle_query_gallery_images,
    _handle_search_knowledge,
    QueryGalleryImagesParams,
    SearchKnowledgeParams,
)


class TestExpandBidTerms(TestCase):
    def test_unknown_term_unchanged(self):
        self.assertEqual(_expand_bid_terms("设备选型"), "设备选型")

    def test_synonym_expansion(self):
        out = _expand_bid_terms("技术方案")
        self.assertIn("技术方案", out)
        self.assertIn("技术设计", out)


class TestQueryGalleryImages(TransactionTestCase):
    def setUp(self):
        # 注意：FileList.save() 覆写需要真实上传文件，测试里用 bulk_create 绕过
        from dvadmin.system.models import FileList
        from media_gallery.models import Gallery, GalleryImage

        self.gallery = Gallery.objects.create(name="测试图库")
        FileList.objects.bulk_create([
            FileList(name="a.png", file_url="http://minio.test/a.png", md5sum="m1"),
            FileList(name="b.png", file_url="http://minio.test/b.png", md5sum="m2"),
        ])
        GalleryImage.objects.create(
            gallery=self.gallery,
            title="污水处理现场照片",
            file_list=FileList.objects.get(name="a.png"),
        )
        GalleryImage.objects.create(
            gallery=self.gallery,
            title="电气设备照片",
            file_list=FileList.objects.get(name="b.png"),
        )

    def test_return_title_and_url(self):
        store = _TechStore([], self.gallery.id)
        result = _handle_query_gallery_images(store, QueryGalleryImagesParams(keywords="", top_k=10))
        self.assertEqual(result.result_type, "success")
        self.assertIn("污水处理现场照片", result.text_result_for_llm)
        self.assertIn("http://minio.test/a.png", result.text_result_for_llm)

    def test_keyword_filter(self):
        store = _TechStore([], self.gallery.id)
        result = _handle_query_gallery_images(store, QueryGalleryImagesParams(keywords="电气", top_k=10))
        self.assertIn("电气设备照片", result.text_result_for_llm)
        self.assertNotIn("污水处理现场照片", result.text_result_for_llm)

    def test_no_match(self):
        store = _TechStore([], self.gallery.id)
        result = _handle_query_gallery_images(store, QueryGalleryImagesParams(keywords="不存在的关键词", top_k=10))
        self.assertEqual(result.result_type, "success")
        self.assertIn("未找到", result.text_result_for_llm)

    def test_no_gallery_configured(self):
        store = _TechStore([], None)
        result = _handle_query_gallery_images(store, QueryGalleryImagesParams(keywords="", top_k=10))
        self.assertEqual(result.result_type, "failure")


class TestSearchKnowledge(TransactionTestCase):
    # search_knowledge 最终经 drop_tender_doc_results 调用 close_old_connections(),
    # 而 TestCase 全程包在 atomic 事务内、会关闭测试连接 → 用 TransactionTestCase
    # (与 TestQueryGalleryImages 同理)。
    def test_no_collections_graceful(self):
        store = _TechStore([], None)
        result = _handle_search_knowledge(store, SearchKnowledgeParams(query="施工工艺", top_k=5))
        self.assertEqual(result.result_type, "failure")

    def test_with_collection_graceful_degradation(self):
        # 测试环境 Milvus 可能不可用，优雅降级为 failure/success，不抛异常
        store = _TechStore(["fake_collection"], None)
        try:
            result = _handle_search_knowledge(store, SearchKnowledgeParams(query="施工工艺", top_k=5))
            self.assertIn(result.result_type, ("success", "failure"))
        except Exception as e:  # pragma: no cover - 仅防意外
            self.fail(f"search_knowledge 不应抛异常: {e}")


class TestDropTenderDocs(TransactionTestCase):
    # drop_tender_doc_results 现会先 close_old_connections()(清理线程内陈旧连接),
    # TestCase 的 atomic 事务会被它关闭 → 须用 TransactionTestCase。
    def test_drop_tender_keep_product(self):
        from knowledge_base.models import KnowledgeBase, KBDocument
        from knowledge_base.retrieval.search_service import drop_tender_doc_results
        kb = KnowledgeBase.objects.create(name="kb", kb_type="personal", status="success")
        d_tender = KBDocument.objects.create(kb=kb, file_name="招标书.pdf", file_type="tender")
        d_prod = KBDocument.objects.create(kb=kb, file_name="产品手册.docx", file_type="product")
        results = [
            {"score": 0.8, "doc_id": str(d_tender.id), "data_text": "xx"},
            {"score": 0.7, "doc_id": str(d_prod.id), "data_text": "yy"},
        ]
        out = drop_tender_doc_results(results)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["doc_id"], str(d_prod.id))

    def test_search_knowledge_drop_then_slice_backfills(self):
        # 验证 tech_tools 检索链路:先整体剔除 tender(反查 DB)再截取 top_k,
        # 使更低位次的非招标结果回填,避免 top_k 被招标全文占满后不足量。
        from types import SimpleNamespace

        from knowledge_base.models import KBDocument, KnowledgeBase

        kb = KnowledgeBase.objects.create(name="kb2", kb_type="personal", status="success")
        d_tender = KBDocument.objects.create(kb=kb, file_name="招标书.pdf", file_type="tender")
        d_prod2 = KBDocument.objects.create(kb=kb, file_name="产品B.docx", file_type="product")
        d_prod3 = KBDocument.objects.create(kb=kb, file_name="产品C.docx", file_type="product")

        def _hit(doc, order, score):
            return {
                "final_score": score, "score": score, "similarity": score,
                "doc_id": str(doc.id), "heading": doc.file_name,
                "data_text": f"正文-{doc.file_name}", "chunk_order": order,
            }

        hits = [_hit(d_tender, 1, 0.9), _hit(d_prod2, 2, 0.5), _hit(d_prod3, 3, 0.4)]

        class _FakeEmbed:
            def embed_query(self, query):
                return [0.1, 0.2]

        class _FakeSearcher:
            def search(self, **kwargs):
                return [dict(h) for h in hits]

        class _FakePCR:
            def retrieve_with_parent_context(self, collection_name, chunks, top_k, similarity_threshold):
                return [dict(c) for c in chunks]

        store = SimpleNamespace(
            collection_names=["c1"],
            embedding_model=_FakeEmbed(),
            searcher=_FakeSearcher(),
            parent_child_retriever=_FakePCR(),
        )
        result = _handle_search_knowledge(store, SearchKnowledgeParams(query="施工工艺", top_k=2))
        self.assertEqual(result.result_type, "success")
        body = result.text_result_for_llm
        # tender 占 top1,剔除后由 product_rank3 回填 => 仍返回 2 条,且不含招标全文
        self.assertEqual(body.count("【知识库检索结果"), 2)
        self.assertIn("产品C", body)
        self.assertNotIn("招标书", body)


class TestFormatKnowledgeResults(TestCase):
    def test_format_includes_source_constraint(self):
        from zhibiao.copilot_tools.tech_tools import _format_knowledge_results
        out = _format_knowledge_results([
            {"data_text": "工艺描述", "heading": "", "score": 0.9,
             "doc_id": "1", "chunk_order": 0}])
        self.assertIn("编造", out)
        self.assertIn("待补充", out)
