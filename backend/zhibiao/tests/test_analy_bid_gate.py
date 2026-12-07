"""
analy_bid 目录类解析项空结果闸门测试

回归点：is_catalogue 解析项（技术/商务投标文件格式）输出为空时曾以 done
事件照常入库（result=""），第二步看起来解析成功，直到目录生成步骤才以
LLM 结构化解析失败的形式报错，用户无从知道根因在解析。
现在空结果必须发 question_error（提示重新解析）且不入库。
非目录类解析项维持原行为（空结果照常入库，不在本闸门范围内）。
"""
import json
import queue
from unittest.mock import patch

from django.test import SimpleTestCase

from zhibiao.views.analy_bid import AnalyBidModels

_CATALOGUE_QUESTION = {
    "name": "bid_info",
    "title": "技术投标文件格式",
    "is_catalogue": True,
    "node_type": "tech_catalogue",
}

_PLAIN_QUESTION = {
    "name": "tech_requirements",
    "title": "技术要求",
    "node_type": "tech_requirements",
}


def _run_parallel(questions, events_by_qid):
    """跑一遍 process_questions_parallel，返回 (SSE 事件列表, save_to_database mock)"""
    view = AnalyBidModels()

    def fake_analyzer(question, md_file_path, central_queue=None, qid=""):
        for event in events_by_qid.get(qid, []):
            central_queue.put(event)

    with patch("zhibiao.views.analy_bid.run_copilot_analyzer_sync",
               side_effect=fake_analyzer), \
         patch.object(AnalyBidModels, "save_to_database",
                      return_value=42) as mock_save:
        sse_events = list(view.process_questions_parallel(questions, "x.md", 1, 1))
    return sse_events, mock_save


def _event_types(sse_events):
    return [line.removeprefix("event: ").strip()
            for s in sse_events for line in s.split("\n")
            if line.startswith("event: ")]


def _error_payload(sse_events):
    for s in sse_events:
        if "event: question_error" not in s:
            continue
        data_line = next(line for line in s.split("\n") if line.startswith("data:"))
        return json.loads(data_line.removeprefix("data:").strip())
    return None


class TestCatalogueEmptyResultGate(SimpleTestCase):
    def test_empty_catalogue_result_errors_without_saving(self):
        sse_events, mock_save = _run_parallel(
            [_CATALOGUE_QUESTION],
            {"0": [{"type": "done", "id": "0", "chunk": ""}]},
        )
        self.assertIn("question_error", _event_types(sse_events))
        self.assertNotIn("question_progress", _event_types(sse_events))

        payload = _error_payload(sse_events)
        self.assertIn("解析结果为空", payload["error"]["message"])
        self.assertIn("技术投标文件格式", payload["error"]["message"])
        self.assertIn("重新解析", payload["error"]["message"])
        mock_save.assert_not_called()

    def test_whitespace_catalogue_result_also_gated(self):
        sse_events, mock_save = _run_parallel(
            [_CATALOGUE_QUESTION],
            {"0": [{"type": "done", "id": "0", "chunk": "  \n"}]},
        )
        self.assertIn("question_error", _event_types(sse_events))
        mock_save.assert_not_called()

    def test_nonempty_catalogue_result_still_saves(self):
        sse_events, mock_save = _run_parallel(
            [_CATALOGUE_QUESTION],
            {"0": [{"type": "done", "id": "0", "chunk": "1 技术方案\n2 售后服务"}]},
        )
        self.assertIn("question_progress", _event_types(sse_events))
        self.assertNotIn("question_error", _event_types(sse_events))
        mock_save.assert_called_once()

    def test_empty_plain_result_keeps_legacy_behavior(self):
        """非目录类解析项空结果不入闸门：照常入库并发 question_progress"""
        sse_events, mock_save = _run_parallel(
            [_PLAIN_QUESTION],
            {"0": [{"type": "done", "id": "0", "chunk": ""}]},
        )
        self.assertIn("question_progress", _event_types(sse_events))
        self.assertNotIn("question_error", _event_types(sse_events))
        mock_save.assert_called_once()
