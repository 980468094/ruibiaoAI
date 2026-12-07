"""
Copilot SDK 技术标撰写器

两阶段写作：

- 阶段1 材料组装（确定性，无 LLM）：招标解析（L1）与知识库（L2）已由
  write_full_content 预取注入 prompt，此处按节点类型直查企业资信材料
  （公司概览/资质/业绩/专利/荣誉/财务/人员）确定性注入；
- 阶段2 纯流式写作（stream_writer.stream_write_chapter）：不挂载任何工具，
  模型全部输出即正文，逐字 delta 直接上屏，叙述性内容无法混入。

图库图片由用户后续人工检索插入，AI 只在需要配图处写 [图：xxx] 占位符，
严禁输出图库图片链接；mermaid 代码块由智能体在正文中输出，
mermaid 转换沿用服务端 process_mermaid_charts 后处理，与生成引擎无关
"""

import logging
from typing import Callable, Optional

from zhibiao.copilot_tools.company_tools import query_company_basic_section
from zhibiao.copilot_tools.finance_tools import query_finance_text
from zhibiao.copilot_tools.honor_tools import query_honors_text
from zhibiao.copilot_tools.patent_tools import query_patents_text
from zhibiao.copilot_tools.performance_tools import query_performance_text
from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
from zhibiao.copilot_tools.staff_tools import query_staff_text
from zhibiao.copilot_writer import _date_fill_rule
from zhibiao.services.tender_node_classifier import classify_node_type

logger = logging.getLogger(__name__)


# ── 阶段2 流式写作 system prompt（无工具版）────────────────────


def _image_rules(has_digest: bool) -> str:
    """图片输出约定：有无资信材料清单（[[Mn]]）两套口径。

    有清单：与商务标同源——证书图只写 `![证书名称]([[Mn]])`，严禁出现任何 URL，
    真实链接由 render_placeholders 在成文后确定性回填（含错图拦截）。
    无清单：维持原约定（随附材料里若有真实图片链接可直接引用；图库配图写占位符）。
    """
    if has_digest:
        return """- **证书/证照类图片必须使用【企业资信材料清单】中的占位符**：写成 `![证书名称]([[Mn]])`
  —— 方括号里填**清单中该材料那一行开头的编号**（清单行以 `[[M3]]` 开头就写 `[[M3]]`），**只填编号，严禁写任何 URL**。
- **编号必须与所需材料对得上**：只能引用「材料名称与你需要的证书/报告一致」的那一行；清单里没有对应材料时输出 `[待补充]`，**严禁**拿其他材料的编号顶替。
- **AI 配图**：`![详细文字描述](generate:描述)` — 系统会根据描述自动生成图片。
- **图名（题注）**：普通图片（AI 配图等）在图片下方另起一行写 `图：xxx`（无编号、不加粗，编号由系统导出时自动生成）；纯证照类章节的证书图片可不写图名。
- **严禁输出任何 http/https 图片链接**：材料 URL 由系统在成文后自动回填，你写出的任何链接都会被当作错误处理。"""
    return """- **证书/证照类图片**：`![证书名称](图片URL)` — 从随附材料中的图片链接里选取对应证书
- **AI 配图**：`![详细文字描述](generate:描述)` — 系统会根据描述自动生成图片
- **严禁编造、猜测任何图片 URL**，材料中未提供的证书图片用 `[待补充]` 标注"""


def _build_stream_system_prompt(
    catalogue_title: str,
    word_count: int = 0,
    has_digest: bool = False,
) -> str:
    """阶段2 纯流式写作的 system prompt：无工具，全部输出即正文。

    has_digest：本章注入了【企业资信材料清单】（[[Mn]] 占位符）时，证书图片
    必须用占位符语法（与商务标同口径），真实 URL 由 render_placeholders 回填。
    """
    from zhibiao.services.word_budget import leaf_range
    lo, hi = leaf_range(word_count) if word_count and word_count > 0 else (0, 0)
    word_line = (
        f"\n- 本章节目标字数约 {word_count} 字，请写在 {lo}~{hi} 字之间（建议贴近 {word_count} 字）。"
        f"不必精确命中——单节允许有偏差，全书总字数由系统在收尾阶段统一校准。"
        if word_count and word_count > 0
        else ""
    )
    # 有清单时证书语法换成占位符（与商务标同口径），避免模型抄 URL
    _cert_syntax_line = (
        "`![证书名称]([[Mn]])`（编号取自随附【企业资信材料清单】，不要写任何 URL）"
        if has_digest
        else "`![证书名称](图片URL)`（从随附材料的图片链接中选取对应证书）"
    )
    _attachment_syntax = "![附件名称]([[Mn]])" if has_digest else "![附件名称](图片URL)"
    _general_image_line = (
        "- 图片（证书、AI 配图外的材料图）用 `![图片描述]([[Mn]])` 格式（编号取自清单），图片下方另起一行写 `图：xxx`（无编号、不加粗，编号由系统导出时按全文顺序自动生成）"
        if has_digest
        else "- 图片用 `![图片描述](图片URL)` 格式，图片下方另起一行写 `图：xxx`（无编号、不加粗，编号由系统导出时按全文顺序自动生成）"
    )
    return f"""你是技术标撰写专家。你的唯一输出方式是直接在对话中回复章节正文。

## 当前任务
编写技术标章节「{catalogue_title}」，结合招标文件的具体要求和企业相关材料编写。

## 输入说明
- 写作所需的招标解析、知识库资料、企业人员信息已附在用户消息中，请直接采用；
- 未提供的信息用 [待补充] 标注，**不要编造、不要向用户询问**。

## 输出格式（Markdown，强制）
- **必须输出标准 Markdown，严禁输出任何 HTML 标签**（`<img>` `<table>` `<p>` `<h1>`-`<h6>` `<div>` `<span>` `<br>` 等全禁止）。
- 标题用 `#` `##` `###` `####`
- 表格用 Markdown 表格语法：**表头行、分隔行 `|---|---|`、每个数据行必须各占一行，严禁把整张表挤在一行里**；表格上方先空一行写表名 `表：xxx`，表名与表头之间再空一行（不要写编号，编号由系统导出时按全文顺序自动生成）
- 列表用 `- ` 或 `1. `
- 粗体 `**文字**`、斜体 `*文字*`、删除线 `~~文字~~`
- 链接 `[文字](URL)`
- Mermaid 流程图用 ```mermaid 代码块

## 图片输出约定
{_image_rules(has_digest)}

## 绝对禁止
- 你的回复内容就是章节正文，不要做额外说明，不要输出"已完成""生成文件"等
- **禁止开场白/过渡语**：如"根据招标文件要求，现编制…如下：""以下为…章节内容"等，直接输出章节实质内容
- **禁止在正文前后添加任何说明、注释、解释或总结**
- **禁止输出任何内部说明**：不要"填写说明/编制要点/编制说明/校核用/备注/来源说明"等——即使标注"正式提交时删除"也不行；正文只能包含投标文件本身的内容

{_date_fill_rule()}

## 证照/证书类章节处理（强制）
- **纯证照类**（资质证书、营业执照、人员证书、职称证、安全生产许可证等）：正文**只输出** `{_cert_syntax_line}`，最多一行简短标题，**严禁**写任何解释、背景、证书编号说明等文字。
- **文书/格式类**（如授权委托书、承诺书等，若提供了模板）：严格按模板填写，仅替换企业名称/姓名/项目等具体信息；模板要求附附件处用 `{_attachment_syntax}` 附上。
- **无模板/无图片时**：输出一行 `[待补充]` 或"（见附件）"，**严禁**用文字编造或描述证书内容，**严禁**扩写"提供…复印件并加盖公章""原件备查"等要求。
- **绝对禁止**：禁止用一大段文字介绍证书；禁止在图片前后添加冗余说明。

## 撰写规则
- 以数据和事实为主，不虚构不编造；未获取到的信息标注 [待补充]
- 企业硬事实(资质/业绩/专利/荣誉/财务/人员证书编号与有效期)只能采用随附「企业资信材料」或已检索资料；未提供的标 [待补充]，不得编造。
- 结构清晰、逻辑连贯
{_general_image_line}
- **图库配图（现场照片、设备照片、组织结构图等）**：AI **不插入**图库图片，仅在需要配图处单独一行写 `[图：图片内容描述]`（如 `[图：污水处理厂现场照片]`），描述须具体明确，由用户后续人工检索图库插入；**严禁**输出任何图库图片链接。
- Mermaid 流程图用 ```mermaid 代码块```，必须严格遵循用户指令中的语法规则（节点≤6、英文半角符号、标签用双引号等）；图中所有标签文本（节点、分支、连接线、参与方等）必须全部使用**中文**，严禁输出英文标签（仅 Mermaid 语法关键字保留英文）
{word_line}"""


def _resolve_credit_type(node_type: str, catalogue_title: str) -> str:
    """把 (node_type, 标题) 确定性路由到资信注入分支。

    仅在分类器落空(other)时才按标题二次路由,不改写分类器已有的明确类别:
    - 标题含 专利 → patents
    - 标题含 荣誉/获奖 → honors
    - 标题含 财务/审计报告/纳税/完税 → finance
    - 标题含 资质/资格 → qualification
    分类器本身能覆盖的资质/业绩/人员等类别不受影响;专利/荣誉/财务标题自然归类为
    other(词表无这些词),故这些分支仍可达。
    """
    if node_type != "other":
        return node_type
    title = catalogue_title or ""
    if "专利" in title:
        return "patents"
    if "荣誉" in title or "获奖" in title:
        return "honors"
    if any(k in title for k in ("财务", "审计报告", "纳税", "完税")):
        return "finance"
    if any(k in title for k in ("资质", "资格")):
        return "qualification"
    return node_type


def _collect_credit_sections(
    company_id: int | None,
    node_type: str,
    catalogue_title: str = "",
    with_files: bool = True,
) -> str:
    """阶段1 材料组装:按节点类型确定性取企业硬事实,拼为 prompt 段。

    企业基本信息(公司名/法人/注册资本/经营范围等)**全章节无条件注入**——这类
    "常识级"硬事实任何章节都可能用到,不应被节点类型卡死;其余类别按节点类型注入:
    qualification→资质;performance→业绩;personnel→人员;patents→专利;
    honors→荣誉;management→人员+资质;finance→财务;technical/business→不强取。
    分类器落空(other)时按标题预路由到 专利/荣誉/财务/资质(见 _resolve_credit_type)。
    无 company_id 时返回空串。

    with_files：同章已注入 [[Mn]] 占位清单时传 False——各资信文本段只保留硬事实
    （名称/编号/金额/有效期等），不渲染附件的真实预签名 URL（7 天后失效），否则与
    system prompt「严禁输出任何 http/https 图片链接」直接冲突，模型照抄即产出死链。
    清单为空时保持 True 兜底（_image_rules(False) 口径：随附材料里的 URL 可直接引用）。
    """
    if not company_id:
        return ""
    if not node_type:
        node_type = classify_node_type(catalogue_title, "")
    # 标题可把 classify 未覆盖的证书类别(专利/荣誉/财务)路由到对应分支
    node_type = _resolve_credit_type(node_type, catalogue_title)
    sections = []
    try:
        # 无条件注入(内部已 fail-open):不再限于 qualification/management 分支
        basic = query_company_basic_section(company_id, include_files=with_files)
        if basic:
            sections.append(basic)
        if node_type in ("qualification", "management"):
            q = query_qualifications_text(company_id, include_files=with_files)
            if q and "未找到" not in q:
                sections.append("## 资质证书(资信库查询结果,可直接采用)\n" + q)
        if node_type in ("performance",):
            # 单独 try：资信库业绩查询异常不应连带跳过其他资信材料
            try:
                p = query_performance_text(company_id, include_files=with_files)
            except Exception:
                logger.warning(f"[tech_writer] 资信库业绩查询异常: {catalogue_title}")
                p = ""
            if p and "未找到" not in p:
                sections.append("## 项目业绩(资信库查询结果,可直接采用)\n" + p)
        if node_type in ("personnel", "management"):
            s = query_staff_text(company_id, include_files=with_files)
            if s and "未找到" not in s:
                sections.append("## 企业人员信息(资信库查询结果,可直接采用)\n" + s)
        if node_type == "patents":
            pt = query_patents_text(company_id, include_files=with_files)
            if pt and "未找到" not in pt:
                sections.append("## 专利(资信库查询结果,可直接采用)\n" + pt)
        if node_type == "honors":
            h = query_honors_text(company_id, include_files=with_files)
            if h and "未找到" not in h:
                sections.append("## 荣誉证书(资信库查询结果,可直接采用)\n" + h)
        if node_type == "finance":
            f = query_finance_text(company_id, include_files=with_files)
            if f and "未找到" not in f:
                sections.append("## 财务文件(资信库查询结果,可直接采用)\n" + f)
    except Exception:
        logger.warning(f"[tech_writer] 资信材料查询失败,跳过注入: {catalogue_title}")
        return ""
    if not sections:
        return ""
    return "\n\n## 企业资信材料(已查询,可直接采用)\n" + "\n\n".join(sections)


# 材料类节点类型：注入 [[Mn]] 占位清单（商务标同源 credit_digest），证书图确定性回填。
# 纯 technical / other 节点不注入——路由兜底的全量 Top-K 容易把无关证书贴进技术章节。
_DIGEST_NODE_TYPES = frozenset({
    "qualification", "management", "performance", "personnel", "patents", "honors", "finance",
})


def _collect_credit_digest_section(
    company_id: int | None,
    node_type: str,
    catalogue_title: str,
    chapter_context: str = "",
    exclude_keys=None,
):
    """材料类节点构建【企业资信材料清单】（[[Mn]] 占位符，无 URL）。

    返回 (prompt_section, digest)；非材料类节点 / 无 company_id / 无材料时返回 ("", None)。
    fail-open：collect_credit_digest 内部已捕获异常返回空 digest。
    """
    if not company_id or node_type not in _DIGEST_NODE_TYPES:
        return "", None
    from zhibiao.copilot_tools.credit_digest import collect_credit_digest

    digest = collect_credit_digest(
        company_id, catalogue_title, chapter_context or "", exclude_keys=exclude_keys,
    )
    if not digest or not digest.text:
        return "", digest  # digest 可能为"无可匹配材料"提示，仍回传让回填层 fail-closed
    section = (
        "\n\n## 企业资信材料清单(仅材料名称/编号/占位符，没有任何 URL；"
        "证书图片必须用其中的 [[Mn]] 占位符引用，真实链接由系统回填)\n" + digest.text
    )
    return section, digest


def _run_stream_write(
    catalogue_title: str,
    chapter_context: str,
    company_id: int | None,
    word_count: int = 0,
    exclude_keys=None,
    on_chunk: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> tuple[str, list[str]]:
    """两阶段写作：阶段1 确定性材料组装 → 阶段2 纯流式写作。

    返回 (正文, cert_keys)：正文已回填 [[Mn]] 占位符；cert_keys 为本章实际
    使用的材料稳定 key，供跨章去重（与商务标 done 事件同口径）。
    """
    from zhibiao.stream_writer import stream_write_chapter
    from zhibiao.copilot_writer import _render_and_collect_cert_keys

    if on_progress:
        on_progress("正在准备写作材料...")
    # 阶段1 按节点类型注入企业硬事实（标题分类足够，无需 content 分类）
    node_type = classify_node_type(catalogue_title, chapter_context or "")
    node_type = _resolve_credit_type(node_type, catalogue_title)
    # 先构建 digest，再据其决定各资信文本段是否携带真实 URL：
    # has_digest（system prompt 同判据）为 True 时，prompt 已明令禁止输出
    # 任何 http/https 图片链接，全部文本段必须同步去掉 URL，只保留硬事实；
    # digest 为空（无材料/路由未命中）时才允许 URL 兜底（_image_rules(False) 口径）。
    digest_section, digest = _collect_credit_digest_section(
        company_id, node_type, catalogue_title, chapter_context, exclude_keys=exclude_keys,
    )
    has_digest = bool(digest and digest.text)
    credit_section = _collect_credit_sections(
        company_id, node_type, catalogue_title,
        with_files=not has_digest,
    )
    user_prompt = (chapter_context or "") + credit_section + digest_section

    if on_progress:
        on_progress("材料就绪，正在撰写内容...")
    content = stream_write_chapter(
        system_prompt=_build_stream_system_prompt(
            catalogue_title, word_count, has_digest=has_digest,
        ),
        user_prompt=user_prompt,
        on_chunk=on_chunk,
    )
    # 占位符确定性回填（含错图拦截/无附件删段/清单外降级），并提回材料 key
    return _render_and_collect_cert_keys(content, digest, catalogue_title)


# ── 同步包装器 ─────────────────────────────────────────────────


def run_copilot_tech_writer_sync(
    catalogue_title: str,
    chapter_context: str,
    collection_names=None,
    company_id: int | None = None,
    gallery_id=None,
    task_id: int | None = None,
    word_count: int = 0,
    exclude_keys=None,
    central_queue=None,
    qid: str = "",
    timeout: float = 900.0,
) -> None:
    """Copilot SDK 技术标撰写器 (同步包装器)

    通过 central_queue 发送:
    - progress: {'type': 'progress', 'id': qid, 'message': '...'}
    - chunk:    {'type': 'chunk', 'id': qid, 'chunk': '...'}
    - done:     {'type': 'done', 'id': qid, 'chunk': '...', 'cert_keys': [...]}
                cert_keys = 本章实际用到的资信材料稳定 key（如 qualification:12），供跨章去重
    - error:    {'type': 'error', 'id': qid, 'error': '...'}

    exclude_keys: 其他章节已用过的材料稳定 key，透传给 collect_credit_digest
    在打分前剔除（与商务标跨章去重同机制）。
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
        # 两阶段流式写作：确定性材料组装 + 纯流式生成，不占 CopilotLoop
        def _run():
            return _run_stream_write(
                catalogue_title=catalogue_title,
                chapter_context=chapter_context,
                company_id=company_id,
                word_count=word_count,
                exclude_keys=exclude_keys,
                on_chunk=on_chunk,
                on_progress=on_progress,
            )

        def _run_once():
            """单次执行；流式链路上游瞬时异常（StreamWriteError）记录后重试一次。"""
            from zhibiao.stream_writer import StreamWriteError

            try:
                return _run()
            except StreamWriteError:
                logger.warning(f"[copilot_tech_writer] 流式写作上游异常，自动重试一次: {catalogue_title}")
                return _run()

        content, cert_keys = _run_once()
        # 内容为空时自动重试一次（上游异常/超时等导致未输出正文；空内容=未推送任何 chunk，无重复风险）
        if not (content or "").strip():
            logger.warning(f"[copilot_tech_writer] 章节内容为空，自动重试一次: {catalogue_title}")
            content, cert_keys = _run_once()
        if central_queue:
            central_queue.put({
                "type": "done", "id": qid, "chunk": content,
                "cert_keys": sorted(cert_keys),
            })
    except Exception as e:
        logger.error(f"[copilot_tech_writer] 撰写失败: {e}", exc_info=True)
        if central_queue:
            central_queue.put({"type": "error", "id": qid, "error": str(e)})
