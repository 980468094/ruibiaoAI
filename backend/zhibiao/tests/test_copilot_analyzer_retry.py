"""
run_copilot_analyzer_sync 会话失败重试测试

回归点：model.call_failure 风暴期间（2026-09-29 task 218/220），会话在输出
开场白后被错误打断，非空但被截断的文本（"我将按步骤…"）绕过了"仅空结果
才重试"的判断，被当作成功结果入库。现在会话在正常收尾前被打断时
run_copilot_analyzer 抛 SessionFailed，同步包装器将其纳入重试范围：
重试耗尽后上抛（→ question_error），空结果（无错误）保持旧行为。
"""
from unittest.mock import patch

import queue

from django.test import SimpleTestCase

from zhibiao.copilot_analyzer import SessionFailed, run_copilot_analyzer_sync

_QUESTION = {"name": "tech_requirements", "title": "技术要求", "prompt": "p"}


class _FakeLoop:
    """按预设脚本逐次返回/抛出，模拟 analyzer 的多次尝试"""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.client = object()

    def run(self, coro, timeout=600):
        coro.close()  # 协程对象不会被真正执行，关闭以避免 RuntimeWarning
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _run_sync(outcomes):
    loop = _FakeLoop(outcomes)
    q = queue.Queue()
    with patch("zhibiao.copilot_loop.CopilotLoop") as mock_loop_cls, \
         patch("zhibiao.copilot_analyzer.time.sleep"):
        mock_loop_cls.get_instance.return_value = loop
        run_copilot_analyzer_sync(
            question=_QUESTION, md_file_path="x.md",
            central_queue=q, qid="0")
    events = []
    while True:
        try:
            events.append(q.get_nowait())
        except queue.Empty:
            break
    return loop, events


class TestSessionFailedRetry(SimpleTestCase):
    def test_session_failed_then_success_returns_content(self):
        loop, events = _run_sync(
            [SessionFailed("model.call_failure"),
             SessionFailed("model.call_failure"),
             "1 技术方案\n2 售后服务"])
        self.assertEqual(loop.calls, 3)
        self.assertEqual(events[0]["type"], "done")
        self.assertEqual(events[0]["chunk"], "1 技术方案\n2 售后服务")

    def test_session_failed_exhausted_emits_error_event(self):
        """重试耗尽不发 done：转成 error 事件（analy_bid 主循环据此发 question_error）"""
        loop, events = _run_sync([SessionFailed("model.call_failure")] * 3)
        self.assertEqual(loop.calls, 3)
        self.assertEqual([e["type"] for e in events], ["error"])
        self.assertIn("model.call_failure", events[0]["error"])

    def test_empty_result_keeps_legacy_done_with_empty(self):
        """无错误的空结果（模型未输出）保持旧行为：done + 空串，交由下游闸门处理"""
        loop, events = _run_sync(["", "", ""])
        self.assertEqual(loop.calls, 3)
        self.assertEqual(events[0]["type"], "done")
        self.assertEqual(events[0]["chunk"], "")

    def test_first_attempt_success_runs_once(self):
        loop, events = _run_sync(["正常解析结果"])
        self.assertEqual(loop.calls, 1)
        self.assertEqual(events[0]["chunk"], "正常解析结果")

    def test_empty_then_success(self):
        loop, events = _run_sync(["", "第一次就有内容"])
        self.assertEqual(loop.calls, 2)
        self.assertEqual(events[0]["chunk"], "第一次就有内容")
