"""Copilot SDK 节点正文改写器（润色/扩写/缩写/重写/自定义）。

改写是"有界变换"：polish/shorten/custom 单输入单输出，走最小 copilot session（无工具）；
expand/rewrite 可拉回招标原要求，挂 query_bid_analysis(task_id)。统一走 CopilotLoop + 记忆。
"""
import asyncio
import logging
from typing import Callable, Optional

from copilot import CopilotClient
from copilot.session import PermissionHandler

from application.settings import MODEL_NAME
from zhibiao.Util.content_cleaner import ChapterContentCollector, sanitize_chapter_content
from zhibiao.copilot_tools.analysis_tools import create_analysis_tool
from zhibiao.copilot_writer import get_provider_config

logger = logging.getLogger(__name__)

_MAX_TOOL_CALLS = 8
_WRITE_TIMEOUT = 300

_ACTION_MAP = {
    "polish": "润色：在不改变原意和结构的前提下，优化语言表达，使其更专业、流畅、正式。",
    "expand": "扩写：在保留原有内容基础上，适当扩充细节、补充说明，使内容更充实（可适当增加篇幅）。",
    "shorten": "缩写：精简冗余表达，保留核心要点，使内容更凝练（控制篇幅）。",
    "rewrite": "重写：基于章节主题重新组织内容，确保内容完整、专业（篇幅与原内容相当）。",
    "custom": "按用户要求修改：{prompt}",
}
_TOOL_ACTIONS = {"expand", "rewrite"}


def build_rewrite_system_prompt() -> str:
    return """你是投标文件编辑专家。你的唯一输出方式是直接在对话中回复修改后的章节正文。

## 当前任务
按用户给定的修改要求，对章节正文进行改写。输出修改后的**完整正文**（保持原 HTML 格式）。

## 输出格式（HTML，强制）
- 保持输入正文的 HTML 标签结构（`<p>`、`<h2>`-`<h4>`、`<table>`、`<ul>`/`<ol>`、`<img>` 等）。
- 不要将 HTML 转成 Markdown，不要新增包裹层标签（如 `<html>`/`<body>`）。
- 保持章节内部的子标题结构不变。
- **直接输出原始 HTML**：你的回复正文就是 HTML 源码本身，就像你输出的 `<p>...</p>` 会被浏览器解析一样。
  - ❌ 禁止用代码块包裹：不要输出 ```html ... ``` 或 <pre><code>...</code></pre>。
  - ❌ 禁止转义 HTML 实体：不要输出 `&lt;p&gt;` `&amp;` 等，必须直接输出 `<p>` `&`。
  - ✅ 正确：回复内容直接以 `<p>` `<h2>` `<table>` 等 HTML 标签开头和构成。
- **禁止输出与节点标题同级的标题**：节点标题由系统统一添加（目录树中已显示），正文内不得再输出同级的 `<h1>` 或重复的节点名称标题。正文从子标题（`<h2>` 及以下）或段落（`<p>`）开始。
  - ❌ 禁止：在正文开头输出 `<h1>7.2 ISO14001环境管理体系认证证书</h1>`（与节点标题重复）
  - ✅ 正确：直接输出正文内容，如 `<p>我司已通过ISO14001认证...</p>` 或 `<h2>一、认证基本信息</h2>`

## 绝对禁止
- **禁止任何开场白/引导段**：你的回复必须**直接以正文第一个 HTML 标签开头**（如 `<p>`、`<h2>`、`<ul>`、`<table>`），严禁在此之前输出任何叙述性文字。
  - ❌ 禁止："现在我已经全面了解了招标文件的要求…我将基于章节主题…重写该部分内容"
  - ❌ 禁止："以下是重写后的完整章节内容：""已为您完成润色，正文如下：""根据招标文件要求，现编制如下内容"
  - ❌ 禁止："好的，以下是修改后的正文""没问题，我来帮您重写"
  - ✅ 正确：直接输出 `<p>本公司高度重视产品质量管理…</p>` 等 HTML 正文内容
- **禁止过渡句/引出段**：如"以下是…""现将…重新组织如下""修改后的内容如下"等，一律删除。
- **禁止收尾句/总结**：如"以上就是全部修改内容""如需调整请告知""希望以上内容满足要求"等，一律删除。
- **禁止输出分析/思考过程**：不要出现"我查阅了""我分析了""根据评标办法…占X分"等说明。
- **禁止向用户询问任何信息**：所有需要的信息都已提供，缺失内容用 `[待补充]` 标注。

## 工作步骤
1. 仔细阅读【修改要求】和【章节正文】。
2. 按修改要求改写正文，保持原 HTML 格式与章节标题结构。
3. 直接输出修改后的完整正文 HTML（不要输出"已完成""修改完毕"等说明）。"""


def build_rewrite_user_prompt(
    action: str,
    custom_prompt: str,
    content: str,
    word_count: int | None = None,
    write_ideas: str = "",
    catalogue_title: str = "",
) -> str:
    instruction = _ACTION_MAP.get(action, _ACTION_MAP["polish"]).format(prompt=custom_prompt)
    parts = [f"【修改要求】{instruction}"]
    if catalogue_title:
        parts.append(f"【节点标题】{catalogue_title}（此标题已由系统添加，正文内禁止重复输出）")
    if write_ideas:
        parts.append(f"【写作要点】\n{write_ideas}")
    if word_count:
        from zhibiao.services.word_budget import leaf_range
        lo, hi = leaf_range(word_count)
        parts.append(f"【目标字数】约 {word_count} 字（请写在 {lo}~{hi} 字之间）")
    parts.append(f"【章节正文】\n{content}")
    parts.append("直接输出修改后的完整正文 HTML（回复内容就是 HTML 源码本身，不要代码块包裹、不要转义实体、不要任何开场白/说明/前后缀、不要重复节点标题）：")
    return "\n\n".join(parts)


def tool_actions_for(action: str) -> list[str]:
    return ["query_bid_analysis"] if action in _TOOL_ACTIONS else []


async def run_copilot_rewrite(
    task_id: int | None,
    content: str,
    action: str,
    custom_prompt: str = "",
    word_count: int | None = None,
    write_ideas: str = "",
    catalogue_title: str = "",
    on_chunk: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
    client=None,
) -> str:
    provider_config = get_provider_config(task_id=task_id)
    model_name = MODEL_NAME

    system_prompt = build_rewrite_system_prompt()
    user_prompt = build_rewrite_user_prompt(action, custom_prompt, content, word_count, write_ideas, catalogue_title)

    tools = []
    if action in _TOOL_ACTIONS and task_id:
        tools.append(create_analysis_tool(task_id))
    custom_names = [t.name for t in tools]

    done = asyncio.Event()
    tool_call_count = 0
    _saw_error = False
    collector = ChapterContentCollector()  # 轮次感知收集：丢弃工具调用前的叙述消息

    def _emit(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def on_event(event) -> None:
        nonlocal tool_call_count, _saw_error
        etype = event.type.value if hasattr(event.type, "value") else str(event.type)
        if etype == "tool.execution_start":
            tool_call_count += 1
            # 工具调用开始：此前积累的 assistant 消息是叙述，从候选正文中丢弃
            collector.notify_tool_start()
            if tool_call_count > _MAX_TOOL_CALLS:
                done.set()
                return
            _emit("正在查询招标文件解析结果...")
            return
        if etype in ("assistant.reasoning", "assistant.reasoning_delta"):
            return
        if etype == "assistant.message":
            raw = getattr(event.data, "content", "") or ""
            text = collector.feed_message(raw)
            if text:
                if on_chunk:
                    on_chunk(text)
            return
        if etype == "session.idle":
            done.set()
            return
        if etype in ("session.error", "model.call_failure"):
            msg = getattr(event.data, "message", "") or getattr(event.data, "error", "") or etype
            logger.warning(f"[copilot_rewrite_writer] 会话异常结束({etype}): {msg}")
            _saw_error = True
            done.set()
            return

    excluded_builtin_tools = [
        "read", "write", "edit", "bash", "code", "ls", "list", "glob", "grep",
        "web_search", "web_fetch", "web", "fetch", "http",
    ]

    own_client = client is None
    if own_client:
        _emit("正在连接智能体...")
        client = CopilotClient()
        await client.start()

    session = await client.create_session(
        tools=tools,
        model=model_name,
        provider=provider_config,
        system_message={"text": system_prompt},
        on_permission_request=PermissionHandler.approve_all,
        available_tools=custom_names,
        excluded_tools=excluded_builtin_tools,
    )
    session.on(on_event)
    _emit("智能体已就绪，正在改写...")

    try:
        await session.send(user_prompt)
        await asyncio.wait_for(done.wait(), timeout=_WRITE_TIMEOUT)
    except asyncio.TimeoutError:
        logger.warning(f"[copilot_rewrite_writer] 改写超时({_WRITE_TIMEOUT}s)")
    finally:
        await session.disconnect()
        if own_client:
            await client.stop()

    if _saw_error:
        raise RuntimeError("会话异常结束，生成内容不完整")
    return sanitize_chapter_content(collector.final_content())


def run_copilot_rewrite_sync(
    task_id: int | None,
    content: str,
    action: str,
    custom_prompt: str = "",
    word_count: int | None = None,
    write_ideas: str = "",
    catalogue_title: str = "",
    on_chunk: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> str:
    """改写同步包装器（走 CopilotLoop）。返回改写后全文。"""
    from zhibiao.copilot_loop import CopilotLoop

    loop_mgr = CopilotLoop.get_instance()

    def _run():
        return loop_mgr.run(
            run_copilot_rewrite(
                task_id=task_id,
                content=content,
                action=action,
                custom_prompt=custom_prompt,
                word_count=word_count,
                write_ideas=write_ideas,
                catalogue_title=catalogue_title,
                on_chunk=on_chunk,
                on_progress=on_progress,
                client=loop_mgr.client,
            )
        )

    result = _run()
    if not (result or "").strip():
        logger.warning("[copilot_rewrite_writer] 改写结果为空，自动重试一次")
        result = _run()
    return result
