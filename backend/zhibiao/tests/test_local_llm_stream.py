"""local_llm_stream（同步 LLM 流式调用）空流/仅思考诊断测试。

回归点：上游返回 200 OK 却全程无 content chunk 时（glm-5.3-flash 等推理模型
只吐 reasoning_content，或代理返回空 choices），此前被静默当作空文，日志无任何
上下文可排查。现需区分两种情况：
- 仅输出思考内容 → 产出可读错误 chunk（调用方据此抛 StreamWriteError / 展示文案）；
- 纯空流（无思考无正文）→ 详细日志诊断，返回空（由调用方空内容重试兜底）。
"""
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from application.util.call_llms import local_llm_stream


def _make_chunk(content=None, reasoning=None, finish_reason=None):
    """构造 OpenAI SDK 流式 chunk：delta.content / delta.reasoning_content 显式赋值。

    reasoning 必须显式为 None（不赋值时 MagicMock 会自造 truthy 属性，误判 seen_reasoning）。
    """
    delta = MagicMock()
    delta.content = content
    delta.reasoning_content = reasoning
    choice = MagicMock()
    choice.delta = delta
    choice.finish_reason = finish_reason
    chunk = MagicMock()
    chunk.choices = [choice]
    return chunk


def _make_empty_choices_chunk():
    chunk = MagicMock()
    chunk.choices = []
    return chunk


def _run(chunks):
    out = []
    with patch("application.util.call_llms.OpenAI") as MockOpenAI:
        MockOpenAI.return_value.chat.completions.create.return_value = iter(chunks)
        for delta in local_llm_stream([{"role": "user", "content": "hi"}]):
            out.append(delta)
    return out


class TestLocalLlmStreamEmptyStreamDiagnostics(SimpleTestCase):
    def test_streams_normal_content(self):
        chunks = [_make_chunk(content="(1) 项目"), _make_chunk(content="概述\n")]
        self.assertEqual(_run(chunks), ["(1) 项目", "概述\n"])

    def test_filters_think_tag(self):
        chunks = [
            _make_chunk(content="思考中"),
            _make_chunk(content="<think>内部思考</think>"),
            _make_chunk(content="正文"),
        ]
        combined = "".join(_run(chunks))
        self.assertIn("思考中", combined)
        self.assertIn("正文", combined)
        self.assertNotIn("内部思考", combined)
        self.assertNotIn("<think>", combined)

    def test_reasoning_only_yields_readable_error(self):
        """推理模型只吐 reasoning_content、content 恒为 None：产出可读错误而非静默空文。"""
        chunks = [
            _make_chunk(reasoning="正在思考..."),
            _make_chunk(reasoning="继续思考...", finish_reason="stop"),
        ]
        out = _run(chunks)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("API调用出错: 模型仅输出思考内容"))
        # 附带诊断上下文，便于排查 enable_thinking 未生效
        self.assertIn("finish_reason", out[0])
        self.assertIn("model", out[0])

    def test_reasoning_plus_content_is_normal(self):
        """先思考后输出正文：正常流式，不触发仅思考错误。"""
        chunks = [
            _make_chunk(reasoning="思考..."),
            _make_chunk(content="正文内容"),
        ]
        self.assertEqual(_run(chunks), ["正文内容"])

    def test_empty_choices_yields_nothing(self):
        """上游 200 但 choices 全空：无正文、无错误 chunk（诊断由日志承担，调用方走空内容重试）。"""
        chunks = [_make_empty_choices_chunk(), _make_empty_choices_chunk()]
        self.assertEqual(_run(chunks), [])

    def test_content_empty_string_is_not_content(self):
        """delta.content 为空串不应计入正文（与空 choices 同等对待）。"""
        chunks = [_make_chunk(content="")]
        self.assertEqual(_run(chunks), [])
