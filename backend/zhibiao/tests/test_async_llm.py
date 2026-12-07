"""真异步 LLM 调用测试（脱离 view，直接验证 async_llm_stream 在事件循环内可用）。"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from django.test import SimpleTestCase

from application.util.call_llms import async_llm_stream


def _make_async_chunk(text: str):
    """构造 openai.AsyncOpenAI 流式返回的 chunk 对象"""
    choice = MagicMock()
    choice.delta.content = text
    chunk = MagicMock()
    chunk.choices = [choice]
    return chunk


def _make_empty_chunk():
    """choices 为空或 delta.content 为 None 的 chunk（应被跳过）"""
    chunk = MagicMock()
    chunk.choices = []
    return chunk


def _fake_stream(chunks):
    """返回一个 async iterable，模拟 AsyncOpenAI 的流式响应"""

    class _AsyncIter:
        def __init__(self, items):
            self._iter = iter(items)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._iter)
            except StopIteration:
                raise StopAsyncIteration

    async def _create(*args, **kwargs):
        return _AsyncIter(chunks)

    return _create


class TestAsyncLlmStream(SimpleTestCase):
    """直接 await async_llm_stream，验证真异步行为（不经过 Django view/ORM）。"""

    def test_streams_deltas(self):
        chunks = [_make_async_chunk("(1) 项目"), _make_async_chunk("概述\n")]
        fake_create = _fake_stream(chunks)

        async def _run():
            out = []
            with patch("openai.AsyncOpenAI") as MockAI:
                MockAI.return_value.chat.completions.create = AsyncMock(
                    side_effect=fake_create
                )
                async for delta in async_llm_stream(
                    [{"role": "user", "content": "hi"}]
                ):
                    out.append(delta)
            return out

        out = asyncio.run(_run())
        self.assertEqual(out, ["(1) 项目", "概述\n"])

    def test_skips_empty_choices(self):
        chunks = [_make_empty_chunk(), _make_async_chunk("正文"), _make_empty_chunk()]
        fake_create = _fake_stream(chunks)

        async def _run():
            out = []
            with patch("openai.AsyncOpenAI") as MockAI:
                MockAI.return_value.chat.completions.create = AsyncMock(
                    side_effect=fake_create
                )
                async for delta in async_llm_stream([{"role": "user", "content": "hi"}]):
                    out.append(delta)
            return out

        out = asyncio.run(_run())
        self.assertEqual(out, ["正文"])

    def test_filters_think_tag(self):
        chunks = [
            _make_async_chunk("思考中"),
            _make_async_chunk("<think>内部思考</think>"),
            _make_async_chunk("正文"),
        ]
        fake_create = _fake_stream(chunks)

        async def _run():
            out = []
            with patch("openai.AsyncOpenAI") as MockAI:
                MockAI.return_value.chat.completions.create = AsyncMock(
                    side_effect=fake_create
                )
                async for delta in async_llm_stream([{"role": "user", "content": "hi"}]):
                    out.append(delta)
            return out

        out = asyncio.run(_run())
        # <think>...</think> 被过滤，其余保留
        combined = "".join(out)
        self.assertIn("思考中", combined)
        self.assertIn("正文", combined)
        self.assertNotIn("内部思考", combined)
        self.assertNotIn("<think>", combined)

    def test_passes_timeout_to_client(self):
        fake_create = _fake_stream([_make_async_chunk("ok")])

        async def _run():
            with patch("openai.AsyncOpenAI") as MockAI:
                MockAI.return_value.chat.completions.create = AsyncMock(
                    side_effect=fake_create
                )
                async for _ in async_llm_stream([{"role": "user", "content": "hi"}],
                                                timeout=30.0):
                    pass
                # 构造 AsyncOpenAI 时传了 timeout
                MockAI.assert_called_once()
                _, kwargs = MockAI.call_args
                self.assertEqual(kwargs.get("timeout"), 30.0)

        asyncio.run(_run())
