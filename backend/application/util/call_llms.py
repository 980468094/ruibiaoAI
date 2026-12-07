import logging
import re
import time
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from openai import OpenAI

from application.settings import MODEL_NAME, API_KEY, MODEL_SERVER

logger = logging.getLogger(__name__)

# 全局线程池，用于在异步视图中执行同步 LLM 调用
# max_workers 控制最大并发 LLM 请求数，建议设置为预期并发用户数
_llm_thread_pool = ThreadPoolExecutor(
    max_workers=20,
    thread_name_prefix="llm_worker"
)


def filter_thinking_tags(text):
    """过滤掉<think>...</think>标签及其内容"""
    return re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()


class ThinkFilter:
    """跨消息过滤 <think>...</think> 推理内容。

    推理模型会在正文中输出 <think>...</think> 思考过程（copilot provider 未关 thinking 时尤为常见）。
    本过滤器只剥离"成对闭合"的 think 块；若 <think> 未闭合（截断/中断），剩余内容兜底保留，
    避免整段内容静默丢失。支持跨多次 feed() 的 think 块拆分（增量流式场景）。
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._in_thinking = False

    def feed(self, text: str) -> str:
        """喂入一段文本，返回过滤掉 think 过程后可展示的部分。"""
        if not text:
            return ""
        self._buffer += text
        out: list[str] = []
        while self._buffer:
            if self._in_thinking:
                end_idx = self._buffer.find('</think>')
                if end_idx == -1:
                    break  # 未闭合：保留 buffer，等待后续 feed 中出现 </think>
                else:
                    self._buffer = self._buffer[end_idx + len('</think>'):]
                    self._in_thinking = False
            else:
                start_idx = self._buffer.find('<think>')
                if start_idx == -1:
                    out.append(self._buffer)
                    self._buffer = ""
                else:
                    if start_idx > 0:
                        out.append(self._buffer[:start_idx])
                    self._buffer = self._buffer[start_idx + len('<think>'):]
                    self._in_thinking = True
        return "".join(out)

    def flush(self) -> str:
        """流结束时调用：若 <think> 始终未闭合，兜底返回剩余内容，避免静默丢失。"""
        s = self._buffer
        self._buffer = ""
        self._in_thinking = False
        return s


def local_llm_stream(messages: list, timeout: float | None = None):
    """
    使用模型进行中文查询
    Args:
        messages: 消息列表，包含对话历史
        timeout: 可选，请求超时秒数（OpenAI SDK/httpx 超时；流式下对 chunk 间隔生效），
                 默认 None 沿用 SDK 默认
    Returns:
        流式返回生成器
    """
    openai_api_key = API_KEY
    openai_api_base = MODEL_SERVER
    model_name = MODEL_NAME
    client_kwargs = {"api_key": openai_api_key, "base_url": openai_api_base}
    if timeout:
        client_kwargs["timeout"] = timeout
    client = OpenAI(**client_kwargs)

    try:
        _start = time.monotonic()
        logger.info("LLM 流式调用开始: model=%s, messages=%d条/%d字, timeout=%s",
                    model_name, len(messages), sum(len(str(m.get('content', ''))) for m in messages), timeout)
        # 公共参数提取
        common_params = {
            "model": model_name,
            "messages": messages,
            "max_tokens": 18000,
            "temperature": 0.1,
            "top_p": 0.8,
            "presence_penalty": 1.5,
            "extra_body": {
                "top_k": 20,
                "chat_template_kwargs": {"enable_thinking": False},
            }
        }

        # 流式输出 - 使用生成器
        response = client.chat.completions.create(
            **common_params,
            stream=True
        )

        # 使用状态机过滤<think>...</think>标签
        # 防御性设计：只剥离成对闭合的 <think>...</think>；
        # 若 <think> 未闭合（max_tokens 截断 / 流中断 / 服务端异常返回），
        # 不再静默丢弃剩余内容，而是兜底输出，避免整章内容凭空消失。
        buffer = ""
        in_thinking = False
        _output_chars = 0
        # 空流诊断计数：上游返回 200 却全程无 content chunk 时，用于区分
        # 「模型只吐 reasoning_content（思考烧完预算没输出正文）」与
        # 「代理返回空 choices / 异常响应」。仅思考场景常见于推理模型——
        # 上游未透传 enable_thinking=False 时，模型把 max_tokens 全耗在思考上，
        # delta.content 恒为 None，此前会被静默当作空文。
        seen_chunks = 0
        seen_reasoning = False
        saw_content = False
        last_finish_reason = None
        for chunk in response:
            seen_chunks += 1
            if not chunk.choices:
                continue
            if getattr(chunk.choices[0].delta, "reasoning_content", None):
                seen_reasoning = True
            if chunk.choices[0].finish_reason:
                last_finish_reason = chunk.choices[0].finish_reason
            if chunk.choices[0].delta.content is not None:
                content_chunk = chunk.choices[0].delta.content
                if not content_chunk:
                    continue
                saw_content = True
                buffer += content_chunk
                _output_chars += len(content_chunk)

                while buffer:
                    if in_thinking:
                        end_idx = buffer.find('</think>')
                        if end_idx == -1:
                            # <think> 未闭合：保留 buffer，等待后续 chunk 中出现 </think>
                            # 不丢弃，否则流中断/截断时整段内容会静默丢失
                            break
                        else:
                            # 只丢弃到闭合标签为止（think 内部内容）
                            buffer = buffer[end_idx + len('</think>'):]
                            in_thinking = False
                    else:
                        start_idx = buffer.find('<think>')
                        if start_idx == -1:
                            # 没有开始标签，输出整个buffer
                            yield buffer
                            buffer = ""
                        else:
                            # 输出标签前的内容
                            if start_idx > 0:
                                yield buffer[:start_idx]
                            buffer = buffer[start_idx + len('<think>'):]
                            in_thinking = True

        # 处理剩余buffer：若 <think> 始终未闭合，把剩余内容兜底输出，避免静默丢失
        if buffer:
            yield buffer

        # 空流诊断：全程无正文 chunk（见上方计数注释）。记录详细上下文便于排查；
        # 仅思考场景以错误 chunk 形式抛出，让调用方（stream_write_chapter）识别为
        # 失败并携带可读文案，而非静默返回空文触发无意义重试。
        if not saw_content:
            detail = (f"(chunks={seen_chunks}, seen_reasoning={seen_reasoning}, "
                      f"finish_reason={last_finish_reason!r}, model={model_name!r})")
            if seen_reasoning:
                msg = (
                    "API调用出错: 模型仅输出思考内容（reasoning_content），未产出正文 "
                    + detail +
                    "。疑似 enable_thinking=False 未生效或上游代理未透传该参数，请检查模型配置"
                )
                logger.warning(msg)
                yield msg
            else:
                logger.warning(f"local_llm_stream: 上游返回空流，无任何内容 chunk {detail}")

        logger.info("LLM 流式调用结束: model=%s, 耗时%.1fs, 输出%d字",
                    model_name, time.monotonic() - _start, _output_chars)

    except Exception as e:
        error_msg = f"API调用出错: {str(e)}"
        logger.exception("LLM 流式调用异常: model=%s, 已运行%.1fs, 已输出%d字",
                         model_name, time.monotonic() - _start, _output_chars)
        yield error_msg


def async_local_llm_stream(messages: list):
    """
    异步版本的 LLM 流式调用（桥接版，兼容旧调用方）。

    将同步的 local_llm_stream 放入线程池执行，通过 asyncio.Queue 将
    同步生成器的 chunk 桥接为异步迭代器，供 Django async view 使用。

    注意：Python 3.12 中 asyncio.get_event_loop() 在没有运行中 loop 时会
    RuntimeError，因此改用 get_running_loop()（调用方必须已在 async 上下文）。

    用法:
        async for chunk in async_local_llm_stream(messages):
            yield chunk  # 在 async generator view 中

    Args:
        messages: 消息列表
    Yields:
        str: LLM 回复的增量 chunk
    """
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()
    sentinel = object()  # 结束标记

    def _producer():
        """在线程池中运行同步 LLM 流式调用，把 chunk 放入队列"""
        try:
            for chunk in local_llm_stream(messages):
                # 使用线程安全的方式将 chunk 放入 asyncio.Queue
                asyncio.run_coroutine_threadsafe(queue.put(chunk), loop).result()
        except Exception as e:
            logger.exception("LLM 线程池流式调用异常")
            asyncio.run_coroutine_threadsafe(
                queue.put(f"API调用出错: {str(e)}"), loop
            ).result()
        finally:
            asyncio.run_coroutine_threadsafe(queue.put(sentinel), loop).result()

    # 将生产者放入线程池
    loop.run_in_executor(_llm_thread_pool, _producer)

    # 异步迭代：从队列中取出 chunk，直到收到 sentinel
    async def _aiter():
        while True:
            chunk = await queue.get()
            if chunk is sentinel:
                break
            yield chunk

    return _aiter()


# ── 真异步 LLM 流式调用（openai.AsyncOpenAI，不依赖线程池） ──

# 与 local_llm_stream 对齐的公共参数
_ASYNC_COMMON_PARAMS = {
    "max_tokens": 18000,
    "temperature": 0.1,
    "top_p": 0.8,
    "presence_penalty": 1.5,
    "extra_body": {
        "top_k": 20,
        "chat_template_kwargs": {"enable_thinking": False},
    },
}


async def async_llm_stream(messages: list, timeout: float | None = None):
    """
    真异步 LLM 流式调用（openai.AsyncOpenAI）。

    与 local_llm_stream 行为一致（同模型、同参数、同 <think> 过滤），
    但全程不占用线程池：HTTP 请求在事件循环内异步完成，适合 async view
    内直接 await，避免阻塞 worker 线程、提升并发。

    用法:
        async for chunk in async_llm_stream(messages):
            ...  # 在 async 上下文中

    Args:
        messages: 消息列表
        timeout: 可选，请求超时秒数；默认 None 沿用 SDK 默认
    Yields:
        str: LLM 回复的增量 chunk（已过滤 <think> 标签）
    """
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=API_KEY, base_url=MODEL_SERVER, timeout=timeout)
    _start = time.monotonic()
    logger.info("LLM 真异步流式调用开始: model=%s, messages=%d条/%d字, timeout=%s",
                MODEL_NAME, len(messages), sum(len(str(m.get('content', ''))) for m in messages), timeout)
    response = await client.chat.completions.create(
        model=MODEL_NAME,
        messages=messages,
        stream=True,
        **_ASYNC_COMMON_PARAMS,
    )

    # 与 local_llm_stream 完全一致的 <think> 增量过滤逻辑
    buffer = ""
    in_thinking = False
    _output_chars = 0
    async for chunk in response:
        if not chunk.choices:
            continue
        content_chunk = chunk.choices[0].delta.content
        if not content_chunk:
            continue
        buffer += content_chunk
        _output_chars += len(content_chunk)

        while buffer:
            if in_thinking:
                end_idx = buffer.find("</think>")
                if end_idx == -1:
                    break
                buffer = buffer[end_idx + len("</think>"):]
                in_thinking = False
            else:
                start_idx = buffer.find("<think>")
                if start_idx == -1:
                    yield buffer
                    buffer = ""
                else:
                    if start_idx > 0:
                        yield buffer[:start_idx]
                    buffer = buffer[start_idx + len("<think>"):]
                    in_thinking = True

    if buffer:
        yield buffer

    logger.info("LLM 真异步流式调用结束: model=%s, 耗时%.1fs, 输出%d字",
                MODEL_NAME, time.monotonic() - _start, _output_chars)


def local_llm_nostream(messages: list):
    """
    使用模型进行中文查询
    Args:
        messages: 消息列表，包含对话历史
    Returns:
        返回字符串
    """
    openai_api_key = API_KEY
    openai_api_base = MODEL_SERVER
    model_name = MODEL_NAME
    client = OpenAI(
        api_key=openai_api_key,
        base_url=openai_api_base,
    )

    try:
        # 公共参数提取
        common_params = {
            "model": model_name,
            "messages": messages,
            "max_tokens": 18000,
            "temperature": 0.1,
            "top_p": 0.8,
            "presence_penalty": 1.5,
            "extra_body": {
                "top_k": 20,
                "chat_template_kwargs": {"enable_thinking": False},
            }
        }

        # 非流式输出 - 直接返回完整结果
        response = client.chat.completions.create(
            **common_params,
            stream=False
        )
        if response.choices and response.choices[0].message.content:
            content = response.choices[0].message.content
            # 过滤thinking标签
            content = filter_thinking_tags(content)
            return content
        return ""


    except Exception as e:
        error_msg = f"API调用出错: {str(e)}"
        logger.exception("LLM 非流式调用异常: model=%s", model_name)
        return error_msg
