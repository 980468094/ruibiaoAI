from django.test import TestCase

from zhibiao.copilot_tools.kb_prefetch import retrieve_chapter_kbs


class TestRetrieveChapterKbs(TestCase):
    def test_no_collections(self):
        self.assertEqual(retrieve_chapter_kbs([], {1: "q1"}), {})

    def test_no_queries(self):
        self.assertEqual(retrieve_chapter_kbs(["c1"], {}), {})

    def test_fake_collection_graceful(self):
        # 测试环境 Milvus 可能不可用；不抛异常、返回空或结果均可
        out = retrieve_chapter_kbs(["fake_collection"], {1: "施工工艺"}, top_k=3)
        try:
            self.assertIsInstance(out, dict)
            self.assertIsInstance(out.get(1, ""), str)
        except Exception as e:  # pragma: no cover - 仅防意外
            self.fail(f"retrieve_chapter_kbs 不应抛异常: {e}")
