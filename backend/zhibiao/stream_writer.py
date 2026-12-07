"""
两阶段写作的第二阶段：纯流式章节写作器。

与 copilot agent 写作的区别：本阶段**不挂载任何工具**，模型从第一个 token
到最后一个 token 全是正文，逐字 delta 直接上屏——"我先查询…"这类叙述性
内容在物理上不可能产生。第一阶段（材料检索/预取）由调用方完成并注入
user prompt。

上游走 application.util.call_llms.local_llm_stream（OpenAI 兼容、stream=True、
已过滤 <think> 标签），与模型提供方配置（MODEL_SERVER/MODEL_NAME/API_KEY）一致。
注意：本阶段有意直连 MODEL_SERVER、不经 get_provider_config 的记忆代理——
写作所需材料已全部注入 user prompt，无需按 task 隔离的会话记忆；
阶段1（材料检索）仍走 copilot agent + 记忆代理。
"""

import logging
from typing import Callable, Optional

from application.util.call_llms import local_llm_stream
from zhibiao.Util.content_cleaner import sanitize_chapter_content

logger = logging.getLogger(__name__)

# 阶段2 写作请求超时（秒），与旧 copilot 链路的 _WRITE_TIMEOUT 对齐，
# 防止上游挂死导致 write_full_content 的 worker 线程被长期占用
_STREAM_TIMEOUT = 600


class StreamWriteError(Exception):
    """流式写作失败（上游 API 异常等），调用方据此重试或下发 error 事件。"""


# local_llm_stream 捕获异常后把错误文本当正常 chunk yield，用此前缀识别
_ERROR_PREFIX = "API调用出错"


def stream_write_chapter(
    system_prompt: str,
    user_prompt: str,
    on_chunk: Optional[Callable[[str], None]] = None,
) -> str:
    """纯流式撰写章节正文，逐 delta 回调 on_chunk，返回清洗后的完整正文。

    清洗（sanitize_chapter_content）仅作首尾元话语兜底——无工具调用即无叙述
    混入，正常情况下清洗不改动任何内容。
    """
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    parts: list[str] = []
    for chunk in local_llm_stream(messages, timeout=_STREAM_TIMEOUT):
        if not chunk:
            continue
        if chunk.startswith(_ERROR_PREFIX):
            raise StreamWriteError(chunk)
        parts.append(chunk)
        if on_chunk:
            on_chunk(chunk)
    if not parts:
        # 上游返回空流（choices 为空/无 content chunk 被 local_llm_stream 跳过）：
        # 详细诊断（chunk 数 / finish_reason / 是否仅思考）已在 local_llm_stream 内记录，
        # 此处仅摘要，调用方随后按空内容自动重试一次。
        # 注意：仅输出 reasoning_content 的场景已被 local_llm_stream 转为错误 chunk，
        # 走上方 _ERROR_PREFIX 分支抛 StreamWriteError，不会到达这里。
        logger.warning("stream_write_chapter: 上游返回空流，无任何内容 chunk")
    content = "".join(parts)
    return sanitize_chapter_content(content)
