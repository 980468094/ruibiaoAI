"""
Copilot SDK 招标文件解析器

核心策略:
    - 文档先转换为 markdown，解析智能体通过自定义文档工具（概览/标题/检索/按行读取）按需查阅，
      不把全文塞进提示词，提升长文档解析速度与准确率
    - 每个解析问题一个 session，并行执行，复用共享 CopilotClient（CLI 子进程只启动一次）
    - 目录格式问题（技术/商务投标文件格式）：严格系统提示 + 输出后确定性规范化 normalize_catalogue
"""

import asyncio
import logging
import os
import time
from typing import Callable, Optional

from copilot import CopilotClient
from copilot.session import PermissionHandler

from application.settings import MODEL_NAME
from zhibiao.copilot_tools.doc_tools import create_doc_tools
from zhibiao.copilot_writer import get_provider_config
from zhibiao.Util.catalogue_normalize import normalize_catalogue, has_numbering_regression
from zhibiao.services.tech_spec_probe import annotated_catalogue
from zhibiao.Util.content_cleaner import ChapterContentCollector, sanitize_parse_result

logger = logging.getLogger(__name__)


class SessionFailed(Exception):
    """会话在正常完成前被 model.call_failure / session.error 打断。

    此时已收到的文本（常见形态是被截断的开场白"我将按步骤…"）不可信，
    必须整体作废由调用方重试，不能当作解析结果入库。
    """


# ── System Prompt ──────────────────────────────────────────────

_BASE_SYSTEM_PROMPT = """你是专业的招标文件解析专家。招标文件已转换为 markdown 并按行编号，你通过文档工具查阅内容后，直接输出解析结果。

## 查阅步骤（已优化，尽量减少工具调用次数）
1. 文档的「概览 + 目录结构」已直接在下方提供，无需再调 get_document_overview / get_document_headings。
2. 用 search_document 定位与任务相关的章节——一次传入多个关键词（如["项目名称","招标单位","项目编号"]），返回结果已含上下文，通常无需再调 read_document_lines。
3. 仅当上下文不足以作答时，才用 read_document_lines 按行号读取更大范围原文。
4. 综合查阅到的内容，直接输出最终解析结果。

## 工具使用原则
- search_document 一次传多个关键词，减少调用次数。检索不中再换同义词（最多换一次）。
- search_document 返回的上下文通常已足够作答，不要重复调 read_document_lines 读已有内容。
- 仍无相关内容时，如实标注"文件中未找到"。

## 工具使用硬性要求（必须严格遵守）
- 你必须先调用 search_document / read_document_lines 查阅招标文件内容，再输出解析结果。不要调 get_document_overview / get_document_headings（信息已提供）。
- 禁止向用户询问任何信息（如文件路径、招标文件内容、招标文件在哪等）——文档工具已绑定当前招标文件，直接调用即可获取内容，不存在"未提供路径"的情况。
- 文档工具返回"文件不存在"时，直接输出"招标文件文件不存在，请重新上传"，不要向用户索要路径。

## 输出要求（必须严格遵守，只输出结果本身）
- 第一行直接就是解析结果内容，禁止任何前导句，如"根据以上内容""以下是解析结果""我提取了以下信息""经过分析""结合招标文件""关于X的解析如下"等。
- 禁止任何收尾句、总结或自检说明，如"以上就是全部内容""请核对""如有疑问可继续咨询""综上所示"等。
- 禁止解释分析过程、工具使用过程或你做了什么，不要出现"我查阅了""我找到了""我阅读了""我已核实"等。
- 禁止重复用户的问题或任务要求，直接给答案。
- 输出必须是纯粹的解析结果，可直接作为投标文件引用，不加任何多余文字。
- 仅纯文本 Markdown，禁止 emoji、图标、特殊符号。
- 内容不超过 5000 字。"""

_CATALOGUE_CONSTRAINTS = """## 目录输出硬性约束（必须严格遵守）
- 只输出编号目录：主章节用"1. 2. 3."，子项用"1.1 1.2"，再下级用"1.1.1"，逐级类推。
- 编号必须用阿拉伯数字，严禁用"第一章""一、""（一）"等中文序号做章节编号。
- 子项编号必须带父级编号（第 2 章的子项是 2.1、2.2），严禁每章内部从 1 重新编号。
- 每行仅包含"编号 + 一个空格 + 标题"，例如：
  1 资格审查资料
  1.1 企业营业执照
  1.2 法定代表人身份证明
  2 报价文件
- 标题后严禁添加任何括号、冒号、破折号、备注或说明（如"（强制性提供）""（含...）""——见招标文件"）。
- 标题只含章节名称文字，干净、专业。
- 目录必须覆盖招标文件明确要求的所有章节，禁止编造文件中未出现的内容。
- 输出开头与结尾不要有任何解释、自检说明或前后缀文字，直接输出目录清单。"""

_TECH_CATALOGUE_CONSTRAINTS = """## 技术标标题风格硬性约束
- 禁止在标题中使用冒号"："或括号"（）"做解释说明（如"PAC投加系统：撬装化集成设计"应为"PAC投加系统设计"）。
- 禁止在标题中直接写出具体参数或数值（如≥5000Gs、1400rpm、SS304），参数放到正文或表格中。
- 禁止使用"实现路径""保障措施""机制分析""验证方法"等冗长虚词，改用"设计""方案""配置"等简洁名词。
- 标题应为名词短语或动宾短语，不含完整句式。
- 标题字数控制在 12 字以内（极特殊情况不超过 15 字）。"""


def _build_system_prompt(question: dict) -> str:
    parts = [_BASE_SYSTEM_PROMPT]
    if question.get("is_catalogue"):
        parts.append(_CATALOGUE_CONSTRAINTS)
        if question.get("catalogue_kind") == "tech":
            parts.append(_TECH_CATALOGUE_CONSTRAINTS)
        # 目录问题取消 5000 字上限，以完整覆盖章节为准
        parts = [p for p in parts if "内容不超过 5000 字" not in p]
    return "\n\n".join(parts)


# ── 工具名 → 中文进度 ─────────────────────────────────────────

_TOOL_PROGRESS_MAP = {
    "get_document_overview": "正在扫描文档整体结构...",
    "get_document_headings": "正在提取文档目录结构...",
    "search_document": "正在检索文档关键内容...",
    "read_document_lines": "正在阅读文档相关段落...",
}


def _tool_progress_msg(tool_name: str) -> str:
    return _TOOL_PROGRESS_MAP.get(tool_name, "正在查阅文档...")


# ── 异步解析器 ─────────────────────────────────────────────────


async def run_copilot_analyzer(
    question: dict,
    md_file_path: str,
    on_progress: Optional[Callable[[str], None]] = None,
    client=None,
) -> str:
    """使用 Copilot SDK 解析一个招标文件问题 (异步版本)

    Args:
        client: 可选，复用外部传入的 CopilotClient。传入时不启动/停止 client。
    """
    provider_config = get_provider_config()
    model_name = MODEL_NAME

    system_prompt = _build_system_prompt(question)
    # 预提取文档结构（概览+目录）注入 prompt，省去 overview/headings 工具调用
    from zhibiao.copilot_tools.doc_tools import extract_document_structure
    doc_structure = extract_document_structure(md_file_path)
    if doc_structure:
        system_prompt += f"\n\n## 招标文件概览与目录结构（已预提取，直接基于此定位，无需调用概览/标题工具）\n{doc_structure}"
    user_prompt = question.get("prompt", "")

    # 关键：把 md 路径转为绝对路径。download_file 返回的是相对路径（media/downloads/...），
    # copilot 运行时执行文档工具时 cwd 若不同，os.path.exists(相对路径) 会失败，
    # 导致 agent 误以为"找不到招标文件"而反复询问文件路径
    md_file_path = os.path.abspath(md_file_path)
    logger.info(f"[copilot_analyzer] 解析文档路径: {md_file_path} (exists={os.path.exists(md_file_path)})")

    tools = create_doc_tools(md_file_path)
    custom_names = [t.name for t in tools]

    # ── 状态追踪 ──
    done = asyncio.Event()
    _tool_phase = False
    _writing_phase = False
    _saw_assistant_message = False  # 是否收到过 assistant.message 事件（诊断用）
    _saw_error = False              # 是否收到会话错误事件（诊断用）
    _completed = False              # 会话是否正常收尾（session.idle）
    _error_msg = ""                 # 会话错误信息
    # 轮次感知收集：丢弃工具调用前模型发出的叙述性消息（"好的，我先查询…"），
    # 并过滤 <think> 推理过程；与正文编写（copilot_writer）同一套机制
    collector = ChapterContentCollector()

    def _emit(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def on_event(event) -> None:
        nonlocal _tool_phase, _writing_phase, _saw_assistant_message, _saw_error
        nonlocal _completed, _error_msg

        etype = event.type.value if hasattr(event.type, "value") else str(event.type)

        # 工具开始 → 进入工具阶段；此前积累的文本必为叙述性消息，从候选结果丢弃
        if etype == "tool.execution_start":
            _tool_phase = True
            collector.notify_tool_start()
            tool_name = getattr(event.data, "tool_name", "") or ""
            _emit(_tool_progress_msg(tool_name))
            return

        # 工具完成
        if etype == "tool.execution_complete":
            return

        # 轮次结束 → 从工具阶段切换到写作阶段
        if etype == "assistant.turn_end":
            if _tool_phase:
                _tool_phase = False
                _writing_phase = True
                _emit("文档查阅完成，正在生成解析结果...")
            return

        # 忽略推理事件（内部思考，不输出）
        if etype in ("assistant.reasoning", "assistant.reasoning_delta"):
            return

        # 助手消息：交给 collector 收集（轮次感知 + 过滤 <think> 与空值/"undefined"）。
        # 工具调用前模型发的叙述性消息会被 collector 丢弃，只保留最终解析结果。
        if etype == "assistant.message":
            _saw_assistant_message = True
            raw = getattr(event.data, "content", "") or ""
            collector.feed_message(raw)
            return

        # 会话空闲
        if etype == "session.idle":
            _completed = True
            done.set()
            return

        # 模型调用失败 / 会话错误：立即结束，避免空挂
        if etype in ("session.error", "model.call_failure"):
            _saw_error = True
            _error_msg = getattr(event.data, "message", "") or getattr(event.data, "error", "") or etype
            # message/error 字段常为空（此时回退成 etype），完整 repr 事件数据以保留真实失败原因
            logger.warning(f"[copilot_analyzer] 会话异常结束({etype}): {_error_msg} | event.data={event.data!r}")
            done.set()
            return

    # 显式排除内置工具，防止智能体读写文件而非通过工具查阅
    excluded_builtin_tools = [
        "read", "write", "edit", "bash", "code", "ls", "list", "glob", "grep",
        "web_search", "web_fetch", "web", "fetch", "http",
    ]

    # 复用外部 client（CLI 子进程只启动一次），否则自建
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
        # 关键：只允许自定义文档工具，并显式排除内置工具
        available_tools=custom_names,
        excluded_tools=excluded_builtin_tools,
    )
    session.on(on_event)

    _emit("智能体已就绪，正在分析需求...")

    try:
        await session.send(user_prompt)
        await done.wait()
    finally:
        await session.disconnect()
        if own_client:
            await client.stop()

    content = sanitize_parse_result(collector.final_content())
    if _saw_error and not _completed:
        # 会话被错误打断（idle 尚未到达）：已收集的文本无论多少都不可信，
        # 上抛 SessionFailed 由调用方重试。错误发生在 idle 之后视为收尾噪音，不追溯。
        raise SessionFailed(f"会话异常中断({_error_msg or 'model.call_failure'})，解析结果已作废")
    if not content or not content.strip():
        # 诊断：解析结果为空时记录原因，便于定位是事件顺序丢弃 / 会话错误
        logger.warning(
            f"[copilot_analyzer] 解析结果为空 "
            f"(saw_assistant_message={_saw_assistant_message}, saw_error={_saw_error}, "
            f"writing_phase={_writing_phase})"
        )
    return content


# ── 同步包装器 ─────────────────────────────────────────────────


def run_copilot_analyzer_sync(
    question: dict,
    md_file_path: str,
    central_queue=None,
    qid: str = "",
    timeout: float = 900.0,
) -> None:
    """Copilot SDK 招标文件解析器 (同步包装器)

    通过 central_queue 发送:
    - progress: {'type': 'progress', 'id': qid, 'message': '...'}
    - done:     {'type': 'done', 'id': qid, 'chunk': '...'}
    - error:    {'type': 'error', 'id': qid, 'error': '...'}
    """

    def on_progress(msg: str) -> None:
        if central_queue:
            central_queue.put({"type": "progress", "id": qid, "message": msg})

    try:
        # 使用共享的后台事件循环 + CopilotClient（CLI 子进程只启动一次）
        from zhibiao.copilot_loop import CopilotLoop

        loop_mgr = CopilotLoop.get_instance()

        def _run() -> str:
            return loop_mgr.run(
                run_copilot_analyzer(
                    question=question,
                    md_file_path=md_file_path,
                    on_progress=on_progress,
                    client=loop_mgr.client,
                ),
                timeout=timeout,
            )

        # 空结果 / 会话硬失败自动重试（model.call_failure / 上下文溢出 / 限流等
        # 导致未输出正文或正文被截断时兜底）。连同首次共 3 次；每次重试前稍作等待缓解限流。
        content = ""
        for attempt in range(1, 4):
            try:
                content = _run()
            except SessionFailed:
                if attempt == 3:
                    raise  # 重试耗尽，上抛 → question_error
                logger.warning(
                    "[copilot_analyzer] 会话失败，第%s次重试: %s",
                    attempt, question.get("title", qid))
                time.sleep(2 if attempt == 1 else 3)
                continue
            if (content or "").strip():
                break
            logger.warning(
                "[copilot_analyzer] 解析结果为空(第%s次) %s",
                attempt, question.get("title", qid))
            if attempt == 3:
                break  # 保持旧行为：空结果以 done 事件交由调用方处理
            time.sleep(2 if attempt == 1 else 3)

        # 目录问题：确定性规范化后再入库，保证格式一致
        if question.get("is_catalogue"):
            content = normalize_catalogue(content)
            # 层级兜底：模型偶发无视编号格式约束——镜像招标文件自身的「一、（一）」
            # 风格，或每章内部从 1 重新编号。normalize 后顶层编号会回跳（1,1,2,1,2…），
            # 下游只认编号点数，会把全部子项拍成一级章节（task 204 实例）。
            # 检测到回跳就重试一次，重试仍回跳/无输出则保留首次结果并留痕。
            if (content or "").strip() and has_numbering_regression(content):
                logger.warning(
                    "[copilot_analyzer] 目录顶层编号回跳（疑似层级丢失），自动重试一次: %s",
                    question.get("title", qid))
                time.sleep(2)
                retried = normalize_catalogue(_run())
                if (retried or "").strip() and not has_numbering_regression(retried):
                    content = retried
                else:
                    logger.warning(
                        "[copilot_analyzer] 重试后编号仍回跳或无输出，保留首次结果: %s",
                        question.get("title", qid))
            # 技术标目录：技术规范书常作为附件存在、未随招标文件上传，此时目录会被
            # 模型用评标办法评分项凑出来，看起来正常实则张冠李戴。这里确定性探测并
            # 打上可见缺料标记。
            # 必须在 normalize_catalogue **之后**拼接：normalize 会丢弃所有非编号行，
            # 提前拼接会被静默删掉。标记由代码生成，不让模型输出。
            # 内容为空时不标记——空结果是另一种已可见的失败，且会让
            # catalog_extract 拿到非空非编号串而落入 LLM 回退分支。
            if question.get("catalogue_kind") == "tech" and (content or "").strip():
                content = annotated_catalogue(content, md_file_path)
        if central_queue:
            central_queue.put({"type": "done", "id": qid, "chunk": content})
    except Exception as e:
        logger.error(f"[copilot_analyzer] 解析失败: {e}", exc_info=True)
        if central_queue:
            central_queue.put({"type": "error", "id": qid, "error": str(e)})
