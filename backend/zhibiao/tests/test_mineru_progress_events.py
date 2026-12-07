from unittest.mock import patch

from django.test import SimpleTestCase

from zhibiao.Util.mineru_api import parse_pdf_via_api


class ParsePdfProgressEventsTest(SimpleTestCase):
    """parse_pdf_via_api 所有路径都必须发出 pdf_convert_done 结束事件。

    回归背景：单批次（≤200 页）路径此前直接 return，不发 pdf_convert_done，
    前端 isConvertingPdf 永远为 true，页面卡在"PDF 文档解析"进度条上。
    """

    def _run(self, total_pages, **kwargs):
        events = []

        def fake_batch(pdf_path, language, enable_table, is_ocr, enable_formula,
                       page_range, timeout, interval, max_retries, retry_interval,
                       on_progress=None, batch_context=None,
                       assets_dir=None, assets_link_prefix=None):
            if on_progress:
                on_progress("pdf_convert_batch_done", {**(batch_context or {}), "message": "解析完成"})
            return "md"

        with patch("zhibiao.Util.mineru_api._get_pdf_page_count", return_value=total_pages), \
                patch("zhibiao.Util.mineru_api._parse_batch_with_retry", side_effect=fake_batch), \
                patch("zhibiao.Util.mineru_api.os.path.exists", return_value=True):
            parse_pdf_via_api("fake.pdf", on_progress=lambda t, d: events.append((t, d)), **kwargs)
        return events

    def assert_done_emitted_once(self, events):
        done = [e for e in events if e[0] == "pdf_convert_done"]
        self.assertEqual(
            len(done), 1,
            f"pdf_convert_done 应恰好发出一次，实际事件序列: {[e[0] for e in events]}",
        )

    def test_single_batch_emits_done(self):
        events = self._run(total_pages=75)
        self.assertEqual(events[0][0], "pdf_convert_start")
        self.assert_done_emitted_once(events)

    def test_multi_batch_emits_done_once(self):
        # 200 页/批 → 450 页共 3 批
        events = self._run(total_pages=450)
        batch_starts = [e for e in events if e[0] == "pdf_convert_batch_start"]
        self.assertEqual(len(batch_starts), 3)
        self.assert_done_emitted_once(events)

    def test_page_range_emits_done(self):
        events = self._run(total_pages=75, page_range="1-75")
        self.assert_done_emitted_once(events)
