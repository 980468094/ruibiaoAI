"""
Copilot SDK 商务标编写器

两阶段写作：

- 阶段1 材料检索（确定性，无 LLM）：企业基本信息（公司名/法人/注册资本/经营范围等
  常识级硬事实）全章节无条件注入；collect_credit_digest 按标题/上下文直查企业资信，
  产出带 `[[Mn]]` 占位符的材料清单；
- 阶段2 纯流式写作（stream_writer.stream_write_chapter）：不挂载任何工具，
  模型全部输出即正文，逐字 delta 直接上屏，叙述性内容无法混入；
  成文后由 render_placeholders 将占位符回填为真实图片 URL。
"""

import asyncio
import logging
from datetime import datetime
from typing import Callable, Optional

from copilot import CopilotClient
from copilot.session import PermissionHandler

from application.settings import (
    MODEL_NAME, MODEL_SERVER, API_KEY,
    MEMORY_PROXY_ENABLED, MEMORY_PROXY_BASE_URL,
    MEMORY_PROXY_API_KEY, MEMORY_PROXY_HEADERS,
)
from application.util.call_llms import ThinkFilter

logger = logging.getLogger(__name__)


# ── Provider 配置 ──────────────────────────────────────────────


def _today_cn() -> str:
    """当前日期的中文落款格式（投标文书习惯写法），如 2026年9月15日。"""
    now = datetime.now()
    return f"{now.year}年{now.month}月{now.day}日"


def _date_fill_rule() -> str:
    """落款/签署日期默认填当前日期的统一约定（注入各写作 prompt）。"""
    return (
        f"## 日期填写\n"
        f"- 当前日期：{_today_cn()}。凡需填写落款/签署日期处（如\"日期：____年__月__日\"），"
        f"**默认填写当前日期**，不要标 [待补充]；\n"
        f"- 招标文件明确指定的日期（如投标截止时间、开标日期）按其要求填写，不受此规则影响"
        f"——此类时间见随附【招标文件解析】的「基本信息解析」，从中原样摘取，不要编造。"
    )


def get_provider_config(task_id: int | None = None) -> dict:
    """构建 Copilot SDK 的 provider 配置

    开启 MEMORY_PROXY_ENABLED 时使用 TencentDB-Agent-Memory 代理
    （具备记忆 + 知识检索能力），否则回退到直连 MiniMax 等上游。

    conversation_id 按 task_id 隔离：同一本标书的章节共享记忆，不同标书互不干扰。
    """
    if MEMORY_PROXY_ENABLED and MEMORY_PROXY_BASE_URL:
        headers = dict(MEMORY_PROXY_HEADERS or {})
        # 记忆隔离：同一本标书（task_id）的章节共享记忆，不同标书隔离
        if task_id:
            headers["x-conversation-id"] = f"task-{task_id}"
        return {
            "type": "openai",
            "base_url": MEMORY_PROXY_BASE_URL,
            "wire_api": "completions",
            "api_key": MEMORY_PROXY_API_KEY,
            "headers": headers,
        }

    # 回退：直连配置的 LLM 上游（MiniMax / Qwen 等）
    return {
        "type": "openai",
        "base_url": MODEL_SERVER,
        "wire_api": "completions",
        "api_key": API_KEY,
    }


# ── 阶段2 流式写作 system prompt（无工具版）─────────────────────


def _build_stream_system_prompt(
    catalogue_title: str,
    has_template: bool,
    match_source: str,
) -> str:
    """阶段2 纯流式写作的 system prompt：无工具，依据随附模板与材料清单撰写。

    图片一律用材料清单占位符（`[[Mn]]`）描述，URL 由 render_placeholders 在成文后回填。
    """
    if has_template and match_source == "semantic":
        task_line = f"编写商务标章节「{catalogue_title}」，基于提供的商务标模板完成。"
        steps = (
            "1. 从随附【企业基本信息】与【企业资信材料清单】中选取本章节所需数据与证书图片\n"
            "2. 严格按模板结构填充：将 ____ 和 [待填写] 替换为企业信息，将 (附图片) 替换为证书图片 `![证书名称]([[Mn]])`\n"
            "3. 模板未覆盖的子项按招标要求补充\n"
            "4. 直接输出章节正文（不要输出'已完成'或'生成文件'等说明）"
        )
    elif has_template and match_source == "bid_template":
        task_line = f"编写商务标章节「{catalogue_title}」，严格按招标文件提供的模板格式填写。"
        steps = (
            "1. 严格按下方【模板】的格式与栏目填写，仅替换企业名称、项目名称、日期等具体信息；不得改变模板的结构、栏目和措辞\n"
            "2. 所需企业数据优先采用随附【企业基本信息】（公司名/法人/注册资本等），证书图片从【企业资信材料清单】中选取；模板未覆盖的子项按招标要求补充\n"
            "3. 直接输出章节正文（不要输出'已完成'或'生成文件'等说明）"
        )
    elif has_template:
        task_line = f"编写商务标章节「{catalogue_title}」，结合提供的写作要点编写。"
        steps = (
            "1. 从随附【企业基本信息】与【企业资信材料清单】中选取本章节所需数据与证书图片\n"
            "2. 写作要点只作参考，按招标要求组织章节内容；证书类用清单占位符放图\n"
            "3. 直接输出章节正文（不要输出'已完成'或'生成文件'等说明）"
        )
    else:
        task_line = f"编写商务标章节「{catalogue_title}」，按招标文件的相关要求编写。"
        steps = (
            "1. 按随附招标要求组织内容，所需企业数据从随附【企业基本信息】与【企业资信材料清单】中选取\n"
            "2. 直接输出章节正文（不要输出'已完成'或'生成文件'等说明）"
        )

    input_section = (
        "## 输入说明\n"
        "- 写作所需的招标解析、知识库资料、【企业基本信息】与【企业资信材料清单】均已附在用户消息中，请直接采用；\n"
        "- 【企业基本信息】是公司名称、法定代表人、注册资本、住所、经营范围等硬事实的唯一来源，凡涉及这些信息处原样采用，不要改写或省略；\n"
        "- 【企业资信材料清单】中**只有材料名称与编号占位符（如 `[[Mn]]`），没有任何 URL**；\n"
        "  引用证书图片时只写占位符编号，真实链接由系统在成文后自动回填；\n"
        "- 上述材料中均未提供的信息用 [待补充] 标注，**不要编造、不要向用户询问**。"
    )
    image_section = (
        "## 图片输出约定（强制）\n"
        "- **证书/证照类图片必须使用材料清单中的占位符**：写成 `![证书名称]([[Mn]])`\n"
        "  —— 方括号里填**清单中该材料那一行开头的编号**（清单行以 `[[M7]]` 开头就写 `[[M7]]`），\n"
        "  **只填编号，不要写任何 URL**。\n"
        "- **编号必须与所需材料对得上**：只能引用「材料名称与你需要的证书/报告一致」的那一行。\n"
        "  清单里没有对应材料时输出 `[待补充]`；**严禁**拿清单里其他材料的编号顶替\n"
        "  （例如把营业执照的编号用在型式试验报告处，会把营业执照的图贴进报告章节）。\n"
        "- **AI 配图**：`![详细文字描述](generate:描述)` — 系统会根据描述自动生成图片。\n"
        "- **图名（题注）**：普通图片（AI 配图、材料图等）在图片下方另起一行写 `图：xxx`（无编号、不加粗，编号由系统导出时自动生成）；纯证照类章节的证书图片可不写图名。\n"
        "- **严禁输出任何 http/https 链接**：材料 URL 由系统在成文后自动回填，\n"
        "  你写出的任何链接都会被当作错误处理。\n"
        "- 清单中没有的证书：用 `[待补充]` 标注。\n"
        "- 若清单只有一行「（本章无可匹配的资信材料…）」，说明本章没有任何可用材料：\n"
        "  凡需图片处一律输出 `[待补充]`，**不得引用任何编号**。"
    )
    cert_section = (
        "## 证照/证书类章节处理（强制）\n"
        "- **纯证照类**（营业执照、资质证书、许可证、荣誉证书、专利证书、业绩证明、社保证明、认证证书、信用报告、完税证明等）：正文**只输出** `![证书名称]([[Mn]])`（编号取自材料清单），最多一行简短标题。**严禁**写任何解释、背景、证书编号说明等文字。\n"
        "- **文书/格式类**（法定代表人身份证明、授权委托书、投标函、承诺书、偏离表等）：**若提供了模板，必须严格按模板填写**——保持模板栏目与措辞，仅替换企业名称、项目名称、姓名、日期等具体信息；模板中要求附身份证复印件等附件处，用 `![附件名称]([[Mn]])` 附上清单中的对应图片。\n"
        "- **无模板/无图片时**：输出一行 `[待补充]` 或\"（见附件）\"，**严禁**用文字编造或描述证书内容。\n"
        "- **绝对禁止**：禁止用一大段文字介绍证书；除题注行（`图：xxx`）外，禁止在图片前后添加冗余说明。"
    )

    return f"""你是商务标撰写专家。你的唯一输出方式是直接在对话中回复章节正文。

## 当前任务
{task_line}

{input_section}

## 输出格式（Markdown，强制）
- **必须输出标准 Markdown，严禁输出任何 HTML 标签**（`<img>` `<table>` `<p>` `<h1>`-`<h6>` `<div>` `<span>` `<br>` 等全禁止）。
- 标题用 `#` `##` `###` `####`
- 表格用 Markdown 表格语法：**表头行、分隔行 `|---|---|`、每个数据行必须各占一行，严禁把整张表挤在一行里**；表格上方先空一行写表名 `表：xxx`，表名与表头之间再空一行（表名不要写编号，编号由系统导出时自动生成）
- 列表用 `- ` 或 `1. `
- 粗体 `**文字**`、斜体 `*文字*`、删除线 `~~文字~~`
- 链接 `[文字](URL)`
- Mermaid 流程图用 ```mermaid 代码块

{image_section}

## 绝对禁止
- **禁止任何开场白/引导段**：你的回复必须**直接以正文第一行**开头，严禁在此之前输出任何叙述性文字。
  - ❌ 禁止："已获取商务条款背景信息…现按模板逐栏填写…"、"根据招标文件要求，现编制如下内容"、"好的，以下是本章正文"
  - ✅ 正确：直接输出 `## 1.2 商务条款偏离表` + 表格 等 Markdown 正文内容
- **禁止输出任何内部说明**：不要"填写说明/编制要点/编制说明/校核用/备注/来源说明"等——即使标注"正式提交时删除"也不行

## 工作步骤
{steps}

{_date_fill_rule()}

{cert_section}

## 撰写规则
- 以数据和事实为主，不虚构不编造
- 仅使用随附材料中的信息，未提供的标 [待补充]
- 结构清晰、逻辑连贯
- **保持模板原有段落结构**：模板中的每一个换行/分段都必须保留为独立的段落，严禁把多个段落、多个编号子项（如(1)(2)...(10)）合并成一段文字。
- **分段必须靠空行**：markdown 里**只有空行才算分段**——同一段内换行会被合并成一行。条款之间不空行，成文后照样挤成一大段（曾导致整章塌成一个段落）。
  每写完一个条款/子项就**多敲一个空行**再写下一条，形如：
  `（1）为招标人的附属机构（单位）；` ⏎ 空行 ⏎ `（2）为本标段前期准备提供设计或咨询服务的，但两阶段招标的除外；`

## 版式说明
- 普通正文章节：标题用 `##`/`###`，段落默认样式即可
- 无需关注 HTML 内联样式（如 font-size/text-align），导出时会自动套用模板样式"""


# ── User Prompt ─────────────────────────────────────────────────

# 纯证照类章节标题关键词（无模板时强制只放图；法定代表人/授权委托书等文书/模板类不在此列）
_CERT_IMAGE_KEYWORDS = (
    "营业执照", "资质证书", "许可证", "荣誉证书", "专利证书",
    "审计报告", "业绩证明", "社保证明", "认证证书", "信用报告",
    "完税证明", "开户许可", "质量体系",
    # 报告类章节同为「只放图」：正文写论述没有意义——有材料就贴图，
    # 没有就 [待补充]。任务 169「110kV变压器型式试验报告…」正是此类章节，
    # 未加这几个词时它走的是普通叙述分支，模型自由发挥时抓了 [[M1]] 兜底。
    "试验报告", "检测报告", "检验报告", "型式试验",
)


def _build_user_prompt(
    catalogue_title: str,
    template_content: str | None,
    chapter_summary: str,
    match_source: str = "",
    book_catalog: str = "",
    occupied_resources: Optional[list] = None,
    bid_analysis: str = "",
    chapter_kb: str = "",
    strict_template: bool = False,
) -> str:
    """构造商务标 user prompt（流式链路：图片一律用材料清单占位符 `[[Mn]]` 描述）。

    跨章去重由调用方把已用材料 key 传给 `collect_credit_digest(exclude_keys=...)`
    在服务端剔除（被剔除的材料根本不进本章清单），故此处**不再**渲染
    「已使用证书」块——清单里只有 `[[M5]] · 证书名`，模型无从把 opaque key
    对应到材料，那个块既无法执行又误导。
    """
    parts = [f"请编写商务标章节「{catalogue_title}」的完整内容。"]

    has_real_template = match_source in ("bid_template", "semantic")

    # 当前叶子的内容（模板或写作要点）只展示一次，避免 ## 模板 与 ## 写作要点 重复干扰模型
    if template_content:
        content = template_content.replace('\\n', '\n')
        if has_real_template:
            parts.append(f"\n## 模板\n{content}")
            if match_source == "bid_template":
                parts.append("这是招标文件提供的模板，必须严格按此格式与栏目填写，仅替换企业名称/项目名称/姓名/日期等具体信息，不得改变模板结构、栏目和措辞；模板中要求附身份证复印件等附件处，用 `![附件名称]([[Mn]])` 附上对应图片（编号取自【企业资信材料清单】，不要写 URL）。")
            else:
                parts.append("将 ____ 和 [待填写] 替换为企业信息，将 (附图片) 替换为 `![证书名称]([[Mn]])`（编号取自【企业资信材料清单】，不要写 URL）。")
        else:
            # 无真模板：当前叶子内容为写作要点
            parts.append(f"\n## 写作要点\n{content}")

    # L1 招标解析预取 + L2 知识库预取：调用方已在正文阶段查好并随写作要求传入，无需再往返查询
    if bid_analysis:
        parts.append("\n## 招标文件解析（已提供，请直接采用）\n" + bid_analysis)
    if chapter_kb:
        parts.append("\n## 已检索资料（本章节知识库检索结果，可直接采用）\n" + chapter_kb)

    # 全书目录背景：让模型了解整本标书结构、当前章节所处位置，避免证书跨章重复
    if book_catalog:
        parts.append(f"\n## 全书目录\n{book_catalog}")

    # 已占用资源：编写思路阶段已被其他章节声明的资源，本子项禁止重复使用
    if occupied_resources:
        parts.append(
            "\n## 已占用资源（禁止重复）\n以下资源已被本书其他章节的写作要点声明，本子项**不得重复使用**这些资源；"
            "如确需提及，应改用更具体的描述（如用「ISO9001质量管理体系认证证书」替代「认证证书」），或注明「参见第X章」。\n"
            + "\n".join(f"- {r}" for r in occupied_resources)
        )

    # 严格模板模式：证书类/格式文书（如法定代表人身份证明），模板结构不可变
    if strict_template and template_content:
        parts.append(
            "\n## ⚠️ 严格模板约束（务必遵守）\n"
            "当前模板是国家标准格式文书，**必须逐行按照模板的原有字段输出**：\n"
            "- 模板中有的字段：按模板已有行原样输出（已预填的保持预填内容，未预填的替换为对应实际信息）。\n"
            "- 模板中没有的字段：**绝对禁止新增**。即使你认为某项信息（如统一社会信用代码、营业执照号等）"\
            "通常也应该写在这里，只要模板中没有这一行，就**不要输出**。\n"
            "- 不得调整字段顺序、不得合并或拆分字段行、不得添加模板以外的说明文字。\n"
            "违反以上约束会直接导致投标无效，请严格逐行对照模板输出。"
        )

    # 仅"无真模板 + 纯证照类"强制只放图（有模板的文书类按模板填写，避免指令冲突）
    if not has_real_template and any(k in catalogue_title for k in _CERT_IMAGE_KEYWORDS):
        parts.append(
            "\n## 章节类型\n本章节「" + catalogue_title + "」属于**证照/证书类**。正文必须**只输出对应证书图片** `![证书名称]([[Mn]])`"
            "（编号取自【企业资信材料清单】，不要写任何 URL），最多一行简短标题；"
            "**严禁**写任何说明性文字、背景介绍或扩写要求。清单中没有对应材料时，输出一行 [待补充] 或\"（证书图片见附件）\"，不要编造文字。"
        )

    parts.append("\n直接输出章节正文，不要写入文件。")
    return "\n".join(parts)


# ── 同步包装器 ──────────────────────────────────────────────────


def _render_and_collect_cert_keys(
    content: str, digest, node_title: str = "",
) -> tuple[str, list[str]]:
    """回填占位符并提回本章实际使用的材料稳定 key（供跨章去重）。

    node_title 透传给 render_placeholders，只用于「图片说明与材料不匹配」的
    告警日志（首期 warn-only，不改正文）。
    """
    from zhibiao.copilot_tools.credit_digest import render_placeholders, used_keys

    if digest is None:
        return content, []
    keys = sorted(used_keys(content, digest))
    return render_placeholders(content, digest, node_title), keys


def run_copilot_business_writer_sync(
    company_id: int | None,
    task_id: int | None,
    catalogue_title: str,
    template_content: Optional[str] = None,
    match_source: str = "",
    chapter_summary: str = "",
    book_catalog: str = "",
    occupied_resources: Optional[list] = None,
    bid_analysis: str = "",
    chapter_kb: str = "",
    provider_config: Optional[dict] = None,
    central_queue=None,
    qid: str = "",
    exclude_keys=None,
    strict_template: bool = False,
) -> None:
    """Copilot SDK 商务标编写器 (同步包装器)

    通过 central_queue 发送:
    - progress: {'type': 'progress', 'id': qid, 'message': '...'}
    - chunk:    {'type': 'chunk', 'id': qid, 'chunk': '...'}
    - done:     {'type': 'done', 'id': qid, 'chunk': '...', 'cert_keys': [...]}
                cert_keys = 本章实际用到的资信材料稳定 key（如 qualification:12），供跨章去重

    exclude_keys: 其他章节已用过的材料稳定 key，直接透传给 `collect_credit_digest`
        在**打分前**剔除——被排除的材料不进本章清单、不占预算、拿不到占位符，
        从源头保证跨章不重复（不再靠 prompt 里给模型一堆它无法识别的 opaque key）。
    """

    def on_chunk(chunk: str) -> None:
        if central_queue:
            central_queue.put({"type": "chunk", "id": qid, "chunk": chunk})

    def on_progress(msg: str) -> None:
        if central_queue:
            central_queue.put({"type": "progress", "id": qid, "message": msg})

    # 提到 try 之前：异常路径下 done/error 事件也要能安全引用该变量
    cert_keys: list[str] = []

    try:
        from zhibiao.copilot_tools.credit_digest import collect_credit_digest

        def _stage1() -> tuple[str, str, object]:
            """阶段1 材料检索：确定性直查（无 LLM 参与）。

            返回 (企业基本信息段, 材料清单文本, digest)。企业基本信息（公司名/法人/
            注册资本/经营范围等）与技术标同口径，全章节无条件注入；digest 产出带
            占位符的材料清单。

            企业基本信息段按 digest 有无决定是否携带营业执照图片的真实 URL：
            digest.text 非空（含"无可匹配材料"提示行）时，system prompt 已明令
            「严禁输出任何 http/https 链接」，文本段必须同步去掉 URL，否则模型
            照抄预签名链接会在 7 天后变成死链；digest 为空时才允许 URL 兜底。
            """
            from zhibiao.copilot_tools.company_tools import query_company_basic_section

            digest_obj = collect_credit_digest(
                company_id=company_id, title=catalogue_title,
                context_text=template_content or chapter_summary or "",
                exclude_keys=exclude_keys,
            )
            has_digest = bool(digest_obj.text and digest_obj.text.strip())
            basic = query_company_basic_section(company_id, include_files=not has_digest)
            return basic, digest_obj.text, digest_obj

        def _write(basic_section: str, digest_text: str) -> str:
            from zhibiao.stream_writer import stream_write_chapter

            user_prompt = _build_user_prompt(
                catalogue_title=catalogue_title,
                template_content=template_content,
                chapter_summary=chapter_summary,
                match_source=match_source,
                book_catalog=book_catalog,
                occupied_resources=occupied_resources,
                bid_analysis=bid_analysis,
                chapter_kb=chapter_kb,
                strict_template=strict_template,
            )
            if basic_section:
                user_prompt += "\n\n" + basic_section
            if digest_text and digest_text.strip():
                user_prompt += (
                    "\n\n## 企业资信材料清单（图片请用其中的编号占位符，不要写 URL）\n"
                    + digest_text
                )
            on_progress and on_progress("材料就绪，正在撰写内容...")
            return stream_write_chapter(
                system_prompt=_build_stream_system_prompt(
                    catalogue_title, bool(template_content), match_source,
                ),
                user_prompt=user_prompt,
                on_chunk=on_chunk,
            )

        def _write_once(basic_section: str, digest_text: str) -> str:
            """阶段2 单次写作；上游瞬时异常（StreamWriteError）记录后重试一次。"""
            from zhibiao.stream_writer import StreamWriteError

            try:
                return _write(basic_section, digest_text)
            except StreamWriteError:
                logger.warning(
                    f"[copilot_writer] 阶段2流式写作上游异常，自动重试一次: {catalogue_title}")
                return _write(basic_section, digest_text)

        on_progress and on_progress("正在准备企业资信材料...")
        basic_section, digest_text, digest = _stage1()
        content = _write_once(basic_section, digest_text)

        if not (content or "").strip():
            logger.warning(f"[copilot_writer] 章节内容为空，自动重试一次: {catalogue_title}")
            if not (digest_text or "").strip():
                basic_section, digest_text, digest = _stage1()
            content = _write_once(basic_section, digest_text)

        # FIX B3：模型违规写出 URL 时**只告警、不改写**（规格明确 warn-only）。
        # 检查必须落在**回填前**的原文：回填后正文里本来就有真实的 MinIO 预签名
        # URL，在回填后检查会让每一章都误报。告警是为了让「模型抄了
        # template_content / 知识库 / prompt 块里的 URL」这种死链（7 天后失效）
        # 在导出 Word 之前留下信号，而不是静默落库。
        if content:
            from zhibiao.copilot_tools.credit_digest import _URL_RE

            _url_hits = _URL_RE.findall(content)
            if _url_hits:
                logger.warning(
                    f"[copilot_writer] 模型在正文中写出了 URL（应为 [[Mn]] 占位符，"
                    f"共 {len(_url_hits)} 处，链接 7 天后失效）: {catalogue_title}"
                )

        # 占位符回填：URL 由此处注入正文，全程未经模型转录
        # 失败不能让整章作废：回填是后处理，宁可输出未回填正文也不要丢章节
        try:
            content, cert_keys = _render_and_collect_cert_keys(
                content, digest, catalogue_title)
        except Exception:
            logger.warning(
                f"[copilot_writer] 占位符回填失败，保留未回填正文: {catalogue_title}",
                exc_info=True,
            )
            cert_keys = []
            # 未回填正文里的 `[[Mn]]` 会随 done 事件落库并导出到 Word——恰好是本
            # 功能要消灭的产物。这里做最后一次降级清洗，与 render_placeholders 对
            # 未知占位符的处理一致，读者看到的是统一的 [待补充] 标记。
            from zhibiao.copilot_tools.credit_digest import PLACEHOLDER_RE
            content = PLACEHOLDER_RE.sub("[待补充]", content or "")
        if central_queue:
            central_queue.put({
                "type": "done", "id": qid, "chunk": content, "cert_keys": cert_keys,
            })
    except Exception as e:
        logger.error(f"[copilot_writer] 编写失败: {e}", exc_info=True)
        if central_queue:
            central_queue.put({"type": "error", "id": qid, "error": str(e)})


# ── 共用最小 session 执行器（无内置工具，Task 8 Mermaid 修复、Task 5 仲裁复用） ──


# 无工具 session 的短超时（秒）：纯文本变换比正文撰写快得多
_WRITE_TIMEOUT_MINIMAL = 300


async def _run_minimal_session(
    system_prompt: str,
    user_prompt: str,
    task_id: int | None = None,
    on_chunk: Optional[Callable[[str], None]] = None,
    client=None,
) -> str:
    """无内置工具的 copilot session 执行器：纯文本变换（仲裁改写、Mermaid 修复等）。

    走 get_provider_config(task_id)（带可选记忆），复用共享 client（CopilotLoop）。返回完整文本。
    """
    provider_config = get_provider_config(task_id=task_id)
    model_name = MODEL_NAME

    full_content: list[str] = []
    done = asyncio.Event()
    _think_filter = ThinkFilter()

    def on_event(event) -> None:
        etype = event.type.value if hasattr(event.type, "value") else str(event.type)
        if etype in ("assistant.reasoning", "assistant.reasoning_delta"):
            return
        if etype == "assistant.message":
            raw = getattr(event.data, "content", "") or ""
            text = _think_filter.feed(raw)
            if text and text.strip() and text.strip().lower() != "undefined":
                full_content.append(text)
                if on_chunk:
                    on_chunk(text)
            return
        if etype == "session.idle":
            done.set()
            return
        if etype in ("session.error", "model.call_failure"):
            msg = getattr(event.data, "message", "") or getattr(event.data, "error", "") or etype
            logger.warning(f"[minimal_session] 会话异常结束({etype}): {msg}")
            done.set()
            return

    excluded_builtin_tools = [
        "read", "write", "edit", "bash", "code", "ls", "list", "glob", "grep",
        "web_search", "web_fetch", "web", "fetch", "http",
    ]

    own_client = client is None
    if own_client:
        client = CopilotClient()
        await client.start()

    session = await client.create_session(
        tools=[],
        model=model_name,
        provider=provider_config,
        system_message={"text": system_prompt},
        on_permission_request=PermissionHandler.approve_all,
        available_tools=[],
        excluded_tools=excluded_builtin_tools,
    )
    session.on(on_event)

    try:
        await session.send(user_prompt)
        await asyncio.wait_for(done.wait(), timeout=_WRITE_TIMEOUT_MINIMAL)
    except asyncio.TimeoutError:
        logger.warning(f"[minimal_session] 会话超时({_WRITE_TIMEOUT_MINIMAL}s)")
        return ""  # 超时返回空串：仲裁/Mermaid 均回退原文本，避免落库截断半成品
    finally:
        await session.disconnect()
        if own_client:
            await client.stop()

    return "".join(full_content) + _think_filter.flush()


def run_minimal_session_sync(
    system_prompt: str,
    user_prompt: str,
    task_id: int | None = None,
    timeout: float = 300.0,
) -> str:
    """共用最小 session 的同步入口（走 CopilotLoop，复用共享 client）。"""
    from zhibiao.copilot_loop import CopilotLoop

    loop_mgr = CopilotLoop.get_instance()
    return loop_mgr.run(
        _run_minimal_session(
            system_prompt=system_prompt, user_prompt=user_prompt,
            task_id=task_id, client=loop_mgr.client,
        ),
        timeout=timeout,
    )
