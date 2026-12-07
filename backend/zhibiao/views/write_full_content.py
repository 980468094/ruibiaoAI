import logging
import os
import os.path
import json
import queue
import re
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

from asgiref.sync import sync_to_async
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.views import APIView
from django.http import StreamingHttpResponse, JsonResponse
from django.views import View
from zhibiao.Util.resource_registry import extract_resource_claims
from dvadmin.utils.json_response import SuccessResponse, ErrorResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from zhibiao.copilot_tech_writer import run_copilot_tech_writer_sync
from zhibiao.models import TaskBid, TaskCatalogueFull, TaskCatalogueSummary
from zhibiao.copilot_tools.base import resolve_company_id
from zhibiao.copilot_writer import run_copilot_business_writer_sync
from zhibiao.Util.async_sse import async_bridge_from_sync
from zhibiao.Util.directory_tree import gen_directory_tree
from zhibiao.views.write_pause import _is_paused, _clear_pause, _mark_pause
from zhibiao.services.word_budget import count_words, leaf_range

from knowledge_base.models import KnowledgeBase

logger = logging.getLogger(__name__)


def _extract_project_name(question_info: dict) -> str:
    """从节点的写作思路/目录背景中提取项目名称(封面模板用)。"""
    for key in ("write_ideas", "chapter_summary", "book_catalog"):
        text = (question_info.get(key) or "")
        # 简单启发:取第一行非空文本作为项目名候选
        for line in text.split("\n"):
            line = line.strip()
            if line and len(line) < 100:
                return line
    return ""


# 模板里的**字面** `\n` / `\r\n`（反斜杠 + 字母，两个字符，不是换行）
_LITERAL_NL_RE = re.compile(r"\\r\\n|\\n|\\r")

# 图库图片占位符（文本变体）：流式链路模型输出 markdown 整行 `[图：xxx]`，
# pandoc 转成 `<p>[图：xxx]</p>` —— 没有生成端协议的 data-placeholder 属性，
# 编辑器不识别、导出 _convert_placeholders 也不认。落库前统一升级为协议形式。
# 仅匹配"整段只有占位符"的段落（占位符嵌在句子里的不动，避免误伤正文）。
_TEXT_PLACEHOLDER_P_RE = re.compile(
    r'<p>\s*\[(?:图|图片)：([^<]{1,120})\]\s*</p>',
)
# AI 生成图片约定 ![alt](generate:描述)：后端没有生图服务，模型真输出时
# pandoc 会落成 <img src="generate:…"> 破图。降级为图库占位符（同一回填交互）。
_GENERATE_IMG_RE = re.compile(
    r'<img[^>]*\bsrc=["\']generate:[^"\']*["\'][^>]*>',
    re.IGNORECASE,
)

# mermaid 图展示封顶宽度(px)：A4 正文可用宽度约 15.6cm≈590px，留余量取 550。
# 不写 width 时浏览器/Word 按原始像素展示，2x 导出的 PNG(可达 3200px)会"特别大"。
_MERMAID_MAX_DISPLAY_WIDTH = 550


# ============================
# 📝 题注段（图名/表名）居中：网页编辑器与导出 HTML 和 Word 导出所见一致
# ============================
# 仅识别两种无歧义形态（对齐 export_styles._caption_like 的编号/标签两条规则）：
# - 编号开头：「表1」「图 2-1」「表3.1.2」（全半角数字均可）；
# - 生成端协议标签：「表：xxx」「图：xxx」（生成提示词强制格式）。
# 短名词短语（"设备配置说明一览表"）Word 导出按表格上下文识别，网页端不做猜测，
# 避免把"表明我方诚意"这类恰好以图表开头的普通短段落误判成题注。
_CAPTION_TEXT_RE = re.compile(
    r'^\s*(?:(?:图|表)\s*[0-9０-９]+(?:\s*[-‑—.．·]\s*[0-9０-９]+)*|(?:图|表)\s*[:：]\s*\S)'
)
# 题注里不该出现的句中标点（冒号不算：编号式"表1：xxx"很常见）与引导语
_CAPTION_INLINE_PUNCT = ('，', '。', '；', '！', '？', ',', ';', '!', '?')
_CAPTION_GUIDE_RE = re.compile(
    r'(如下表所示|如下所示|见下表|见下图|详见下表|如下表|如下|下表|所示)[：:。.、]?\s*$'
)
_P_TAG_RE = re.compile(r'<p(\s[^>]*)?>(.*?)</p>', re.DOTALL)
_INNER_TAG_RE = re.compile(r'<[^>]+>')
_STYLE_ATTR_RE = re.compile(r'style=(["\'])(.*?)\1', re.DOTALL)
# 表格/列表块内的 <p>（单元格/列表项段落）不是顶层题注，跳过
_CAPTION_SKIP_BLOCK_RE = re.compile(
    r'<(?:table|ul|ol)\b.*?</(?:table|ul|ol)>', re.DOTALL | re.IGNORECASE
)


def _p_text_is_caption(inner_html):
    """段落内部 HTML 的可见文本是否为图名/表名（题注）。"""
    text = _INNER_TAG_RE.sub('', inner_html).strip()
    if not text or not _CAPTION_TEXT_RE.match(text):
        return False
    if any(ch in text for ch in _CAPTION_INLINE_PUNCT):
        return False
    return not _CAPTION_GUIDE_RE.search(text)


def _center_caption_paragraphs(html):
    """给题注段（图名/表名）补 text-align: center 行内样式。

    前端 tiptap 段落注册了 style 属性（editorExtensions ParagraphWithStyle），
    行内样式可往返不丢、编辑器直接居中展示；Word 导出另有
    export_styles.ensure_captions_centered 兜底转题注样式。
    已显式带 text-align 的段落（用户手动对齐过/已居中）保持原样，保证幂等；
    空段与图库占位符段（无可见文本）不动。
    """
    if not html or '<p' not in html:
        return html
    skip_spans = [m.span() for m in _CAPTION_SKIP_BLOCK_RE.finditer(html)]

    def _repl(m):
        if any(s <= m.start() < e for s, e in skip_spans):
            return m.group(0)
        attrs, inner = m.group(1) or '', m.group(2)
        if 'text-align' in attrs or not _p_text_is_caption(inner):
            return m.group(0)
        style_m = _STYLE_ATTR_RE.search(attrs)
        if style_m:
            # 已有 style（如 text-indent）：追加对齐声明，保留原引号与其余属性
            q, val = style_m.group(1), style_m.group(2).rstrip().rstrip(';').rstrip()
            return (f'<p{attrs[:style_m.start()]}style={q}{val}; text-align: center{q}'
                    f'{attrs[style_m.end():]}>{inner}</p>')
        return f'<p{attrs} style="text-align: center">{inner}</p>'

    return _P_TAG_RE.sub(_repl, html)


def _normalize_gallery_placeholders(html):
    """把图库占位符的两种非协议形态统一升级为 `<p data-placeholder="[图：xxx]"></p>`。"""
    def _text_repl(m):
        return f'<p data-placeholder="[图：{m.group(1).strip()}]"></p>'

    def _img_repl(m):
        tag = m.group(0)
        alt_m = re.search(r'alt=["\']([^"\']*)["\']', tag)
        label = (alt_m.group(1).strip() if alt_m and alt_m.group(1).strip() else "图片内容描述")
        return f'<p data-placeholder="[图：{label}]"></p>'

    html = _GENERATE_IMG_RE.sub(_img_repl, html)
    return _TEXT_PLACEHOLDER_P_RE.sub(_text_repl, html)


def _unescape_template_newlines(text):
    """把模板里的字面 `\\n` 还原成真实换行。

    标书解析阶段（write_catalogue_detail）为配合"一行一个节点"的输出格式，强制模型把模板
    写成单行、用字面 `\\n` 当分隔符（实测 task 169：CR=0、LF=0、字面 `\\n` × N）。原样喂给
    写作模型等于给了一份**没有任何换行**的模板，而系统提示词又要求"保持模板原有段落结构"
    ——模型无处可依，只能一行一条款地复写且不留空行，成文后整章塌成一个 <p>（node 4824）。
    """
    if not text:
        return text
    return _LITERAL_NL_RE.sub("\n", text)


def _normalize_content_to_html(content):
    """落库前归一：一律经 pypandoc gfm 转 HTML + 首尾元话语清洗。

    写入链(done 事件、改写、手动保存 serializer)统一在落库前调用此函数，
    保证 DB 里正文始终是规范 HTML，供后续 tiptap 编辑与 HTML 导出消费。

    gfm 转换天然幂等：纯 HTML / 带 style / 表格 / data-* 原样保留，
    markdown 段落转 <p>，markdown+HTML 混排(本地模型常见输出)统一归一。
    清洗器剥离流式阶段混入的叙述性消息(如"我先查询资信库…")等首尾元话语。

    注意：不能用 looks_like_html 短路——混排内容含 <p>/<table> 会被误判
    为"已是 HTML"而跳过 md 转换，导致裸 markdown 段落混在标签间入库。
    """
    if not content:
        return content
    try:
        from credit_library.services.docx_to_html import markdown_to_html
        content = markdown_to_html(content)
    except Exception:
        return content
    # HTML 首尾元话语清洗(结构性内容 pre/code/table/data-* 不动)
    try:
        from zhibiao.Util.html_content_cleaner import sanitize_html_chapter_content
        cleaned = sanitize_html_chapter_content(content)
    except Exception:
        cleaned = content
    # 图库占位符统一升级为 data-placeholder 协议（编辑器可见可点击、导出可转提示文本）
    cleaned = _normalize_gallery_placeholders(cleaned)
    # 正文标题降级为加粗正文段：全文导航结构（Word 导航窗格/自动目录）只由目录树
    # 节点标题构成，模型把 (1) 小标题写成 markdown #/## 会混入 <hN>，导出后
    # 大量正文内容涌进导航窗格/目录。降级放在清洗器之后（清洗器仍以 <hN> 为结构锚点）、
    # 题注居中之前（降级出的 <p> 才能被识别为题注段补对齐）
    try:
        from zhibiao.Util.html_content_cleaner import demote_headings_to_paragraphs
        cleaned = demote_headings_to_paragraphs(cleaned)
    except Exception:
        logger.debug("正文标题降级失败，保留原标题结构", exc_info=True)
    # 图名/表名题注段统一居中（编辑器/导出 HTML 与 Word 导出题注样式一致）
    cleaned = _center_caption_paragraphs(cleaned)
    # 去首尾空白(pandoc 输出带尾随换行),前后空白对 HTML 无意义
    return (cleaned or "").strip()


def _remaining_node_ids(task_id) -> set:
    """续写目标：「未处理」(status == 0) 的节点 id 集合。

    用 filter(status=0) 而非 exclude(status=1)：status=2 是「已人工编辑」，
    绝不能重写（否则会覆盖用户的手工修改）。白名单写法可让未来新增的
    status 取值默认不进入续写集合。
    """
    return set(
        TaskCatalogueFull.objects.filter(task_id=task_id, status=0)
        .values_list('id', flat=True)
    )


def _build_tech_user_prompt(
    chapter: str,
    catalogue_title: str,
    word_count_instruction: str,
    write_ideas: str,
) -> str:
    """构建技术标 user prompt（直出 HTML 格式）。

    表格示例、Mermaid、图片占位符均使用 HTML，不再输出 markdown。
    """
    return f"""请严格遵循以下指令生成投标书章节内容：
                        ## 核心任务
                        基于招标文件内容，完整目录列表为：{chapter}，当前要编写的节点名称为：{catalogue_title}，
                        {word_count_instruction}
                        需要使用图片和表格的数量请采纳【写作要点】的建议。
                        注意结合【企业资信信息】撰写章节正文。

                        ## 内容要求
                        1.  **合规专业**：内容严格遵循中国招投标法规及行业标准，使用正式书面语，避免口语化表达。
                        2.  **写作风格**：全文采用严谨专业的书面语，确保语言表达、句式结构和叙事逻辑符合投标文件规范，逻辑严密、重点突出。
                        3.  **响应聚焦**：直接回应招标文件中的技术规格、评分标准与商务要求，突出公司技术优势及成功案例。
                        4.  **标题约束**：生成内容的第一行不得以"{catalogue_title}"开头，因为外部会统一添加标题，避免重复。
                        6.  **结构清晰**：
                            - **标题格式**：正文内容以带括号的数字编号开头（如 `(1) 标题名称`、`(2) 标题名称`），标题需概括本段核心内容。标题下可直接展开论述，无需重复节点名称。
                            - **逻辑连贯**：每节内容分段落叙述，层次分明。对于多点内容，使用编号列表（如 `(1) 要点一`）或表格进行组织。
                        7.  **要素完备**：
                            - **表格**：表格需包含表名、表头和数据行，前后应有说明文字，表名在表格上方。示例格式：
                              表：xxxx
                              <table>
                                <thead><tr><th>列1</th><th>列2</th><th>...</th><th>列n</th></tr></thead>
                                <tbody><tr><td>数据1</td><td>数据2</td><td>...</td><td>数据n</td></tr></tbody>
                              </table>
                            - **图表**：使用 Mermaid 代码块生成流程图或架构图和图片名称，图片名称必须在代码块下方，格式如下：
                              <pre><code class="language-mermaid">
                              [Mermaid图表代码]
                              </code></pre>
                              图：xxxx
                            - **题注编号（强制）**：表名统一写「表：名称」、图名统一写「图：名称」，严禁自带编号（禁止「表1：」「图2-1：」等），表号/图号由系统导出时按全文顺序自动生成。

                        ## 图表生成规则
                        - **中文标签（强制）**：Mermaid 图表中的所有标签文本（节点标签、分支标签、连接线标签、参与方名称、任务名称、图例说明等）必须全部使用**中文**书写，严禁输出英文或中英混杂；仅 Mermaid 语法关键字（如 flowchart、graph、sequenceDiagram、pie 等）保留英文。
                        - **标准语法遵循**：严格遵循 MERMAID 9.0.0 以下版本官方标准核心语法，仅使用官方文档明确支持的基础语法特性，
                        不使用自定义语法、扩展语法或非官方兼容的语法变体，确保代码可直接解析运行
                        - **图形限制**：仅限使用基础图形（流程图、序列图、饼图），禁止使用复杂图表类型。
                        - **禁止样式定义**：生成的Mermaid代码中禁止包含任何样式定义（如classDef）和样式应用（如class），仅保留图表核心结构。
                        - **复杂度控制**：Mermaid图表必须极度简洁，节点数量严格控制在3-6个以内，确保图表一目了然。
                        - **内容相关性**：图表必须紧密围绕当前章节核心内容，仅用于展示最关键的业务流程、系统架构或数据关系。
                        - **图表类型限制**：优先使用最简单的流程图（flowchart），仅在绝对必要时使用其他图表类型。
                        - **图表完整性检查**：
                            - 节点数量不超过6个
                            - 图表与当前章节内容直接相关
                            - 所有标签文本均为中文（禁止英文标签）
                            - 所有标签文本已用英文双引号包裹
                            - 所有语法符号均为英文半角符号
                            - 禁止使用subgraph等子图结构
                        - **图表类型优先级**：
                            1. 简单流程图（flowchart TD/LR）：3-6个节点
                            2. 极简序列图（sequenceDiagram）：不超过4个参与方
                            3. 其他图表类型仅在特殊需求时使用
                        - **统一符号规范**：在生成Mermaid代码时，**必须使用英文半角符号**，特别是冒号（`:`）、逗号（`,`）、分号（`;`）等关键语法符号。
                        严禁使用中文符号（如`：`、`，`、`；`等），否则会导致图表解析失败。
                        - **通用标签文本安全规范**：为杜绝因特殊字符引发的解析错误，**所有Mermaid图表中的标签文本（包括节点标签、描述文字、任务名称、分支标签、连接线标签等）
                        都必须使用英文半角双引号（`"`）包裹**。此规则适用于所有图表类型，无论文本中是否包含特殊字符，但要确保包裹标签文本的双引号完整。
                        - **根本原因**：Mermaid解析器对文本中的特殊字符敏感。用引号包裹可将其内容视为整体字符串，避免解析器将文本内的符号误认为图表语法的一部分。
                        - **关键错误预防**：
                          - **流程图节点标签**：所有节点标签（包括矩形、圆形、菱形等）都必须用英文双引号包裹，格式为`"标签文本"`。
                          - **流程图分支标签**：分支条件文本必须用英文双引号包裹，格式为`|"标签文本"|`。
                          - **分支目标节点语法**：分支连接线后的目标节点应直接写节点变量名，格式为`变量名["节点标签"]`，不要在变量名外再加引号。
                          - **甘特图里程碑**：里程碑定义必须使用正确的语法格式：`"里程碑名称" :milestone, 里程碑ID, 日期, 持续时间`。
                          - **甘特图语法限制**：Mermaid甘特图不支持`task`关键字定义资源分配，只能用于时间线展示。
                          - **子图禁止**：严禁使用`subgraph`等子图结构，所有图表必须保持单一层次结构。
                        - **正确语法格式**：
                          - 流程图基本结构：`变量名["节点标签"] --> 下一节点变量名["节点标签"]`
                          - 带分支的流程图：`变量名["节点标签"] -->|"分支标签"| 目标节点变量名["节点标签"]`
                        - **图表类型语法**：
                          - **流程图**：使用`flowchart TD`或`graph LR`等声明方向和布局
                          - **甘特图**：必须包含`title`和`dateFormat`声明，任务定义用英文冒号
                          - **序列图**：使用`sequenceDiagram`关键字
                          - **饼图**：使用`pie`关键字，数据格式为`"标签" : 数值`
                          - **象限图**：展示四象限分析
                        - **图表方向**：流程图和架构图优先使用TD（从上到下）或LR（从左到右）；其他图表遵循其标准方向。
                        - 图表描述需清晰说明元素和关系，并在代码前用文字简要说明图表目的。

                        ## 输入数据
                        【写作要点】:{write_ideas}

                        ## 图库图片占位符使用规范
                        本章节需要的图库图片（现场照片、设备照片、组织结构图等）由用户后续在正文编辑页**人工检索图库插入**，AI 只负责标记配图位置，严禁直接生成图片引用：
                        - **严禁编造图片链接**：禁止凭空捏造、猜测任何图片 URL，禁止输出 `<img src="...">` 形式的真实图片引用；
                        - **使用占位符**：当本节内容需要配图时，在对应位置**单独一行**写入占位符 `<p data-placeholder="[图：图片内容描述]"></p>`（如 `<p data-placeholder="[图：污水处理厂现场照片]"></p>`），描述须具体明确，便于用户后续检索定位；
                        - **占位符规范**：一个占位符独占一行，仅描述图片用途，不要附带 URL 或任何 markdown 语法；同一章节内占位符描述尽量唯一；
                        - **例外**：资信证书类图片（营业执照、资质证书等）仍按【企业资信信息】中的链接规则直接引用，不受上述限制；

                        ## 输出格式
                        - 符合技术标投标文件章节编写规范，如同20年资深投标文件撰写专家主笔。
                        - 正文内容以带括号的数字编号开头（如 `(1) 标题名称`、`(2) 标题名称`），严禁使用数字点标题（如 `1. 标题名称`、`2. 标题名称`）。
                        - **标题数量严格控制在3至5个之间**，严禁出现只有`(1) 要点一`没有`(2) 要点一`的情况，如果内容过短或只有一个标题的情况，可以不分标题直接用文字开头。
                        - 每个带括号的数字编号标题下如需分段论述则使用带圈数字编号（①、②、③），但不要滥用，逻辑清晰，层次分明，分段数量不宜太多。
                        - 对于并列要点，使用编号列表（如 `(1) 要点一`）或表格进行组织，确保条理清晰，确保章节结构紧凑、重点突出，避免标题过多导致内容碎片化或过少导致信息不完整。
                        - **项目符号条目**：并列说明、流程节点、关键控制点等非标题性内容，可使用标准中文项目符号（如 ●、■、◆、▶）进行视觉分项提示。**每个项目符号条目必须单独一行（符号位于行首）**，不得把多个符号条目挤在同一行或同一段落内；条目表述保持正式书面语风格。
                        - 表格和 Mermaid 图表需嵌入相关段落中，并附足够的说明文字。
                        - **字数合规检查**：生成完成后，请自行统计字数并确保与建议字数的偏差在50字以内，但切勿在输出中提及此检查过程或结果。
                        - **绝对禁止**：禁止在输出中添加任何形式的字数统计、字数检查、偏差说明或类似描述。避免任何总结性语句，仅聚焦本章节实质内容。
                    """


class WriteContent(View):
    """
        撰写单个节点内容
    """
    async def post(self, request):
        # 跟进文件id读取文件并解析（DRF APIView 不支持 async handler，
        # 改 Django View + async_bridge_from_sync 保证 uvicorn 下 SSE 实时推送）
        try:
            body = json.loads(request.body) if request.body else {}
        except Exception:
            body = {}
        task_id = body.get('task_id', None)
        # 如果给目录id说明编写单个节点，如果不给默认编写全部
        current = body.get('current', None)
        isrewrite = body.get('isrewrite', False)
        data = body.get('data', None)
        only_remaining = body.get('only_remaining', False)

        # 付费拦截必须在创建 SSE 响应之前完成：此时还没触发模型调用、目录重置或正文清空
        denied = self._enforce_billing(request, task_id)
        if denied is not None:
            return denied

        response = StreamingHttpResponse(
            async_bridge_from_sync(self._build_and_stream(task_id, current, isrewrite, data, only_remaining)),
            content_type='text/event-stream'
        )
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'  # 禁用Nginx缓冲
        return response

    @staticmethod
    def _enforce_billing(request, task_id):
        """首次生成正文前的鉴权与扣次。BILLING_ENABLED 关闭时保持原有行为。"""
        from django.conf import settings

        if not getattr(settings, "BILLING_ENABLED", False):
            return None

        from billing.services import QuotaInsufficientError
        from billing.services.quota_service import consume_quota_for_task
        from dvadmin.utils.request_util import get_request_user

        user = get_request_user(request)
        if not getattr(user, "is_authenticated", False):
            return JsonResponse(
                {"code": 401, "msg": "登录已失效，请重新登录", "data": {"biz_code": "UNAUTHORIZED"}},
                status=401,
            )
        if user.is_superuser:
            return None

        task = (
            TaskBid.objects.filter(id=task_id)
            .values("id", "bid_name", "creator_id")
            .first()
        )
        if task is None:
            return JsonResponse(
                {"code": 404, "msg": "标书任务不存在", "data": {"biz_code": "TASK_NOT_FOUND"}},
                status=404,
            )
        if not task["creator_id"]:
            return JsonResponse(
                {"code": 403, "msg": "任务缺少归属，请联系管理员", "data": {"biz_code": "TASK_OWNER_MISSING"}},
                status=403,
            )
        if task["creator_id"] != user.id:
            return JsonResponse(
                {"code": 403, "msg": "无权操作该标书任务", "data": {"biz_code": "TASK_FORBIDDEN"}},
                status=403,
            )

        try:
            consume_quota_for_task(user, task["id"], task_title=task["bid_name"])
        except QuotaInsufficientError as exc:
            return JsonResponse(
                {
                    "code": 402,
                    "msg": exc.message,
                    "data": {"biz_code": "INSUFFICIENT_QUOTA"},
                },
                status=402,
            )
        return None

    def _build_and_stream(self, task_id, current, isrewrite, data, only_remaining=False):
        """同步生成器：在线程中构建 cata_info 后进入 event_stream_concurrent（内跑 ORM）"""
        from django.db import close_old_connections
        close_old_connections()
        if isrewrite:
            self._reset_for_rewrite(task_id)
        if current:  # 编写当前节点
            titles = [{"content_id": current['id'], "catalogue_title": current['title'],
                       "level": current['level'], "parent_id": current['parent_id'],
                       "sort_order": current['sort_order'], "word_count": current['word_count']}]
            # 单节点编写：补充节点来源/状态/内容，供商务标编写时按节点自身拖入的模板跟进
            node_holder = TaskCatalogueFull.objects.filter(id=current['id']).first()
            if node_holder:
                titles[0].update({
                    'source': node_holder.source or '',
                    'status': node_holder.status if node_holder.status is not None else 0,
                    'content': node_holder.content or '',
                    'index': current.get('index'),
                })
            chapter_cata = ""
            if not data['parent_id']:   # 获取章节完整目录
                chapter_cata = gen_directory_tree(chapter_cata, data)
            # 获取当前章节所有编写思路
            summary_info = TaskCatalogueSummary.objects.filter(task_id=task_id, index=current['index']).first()
            if summary_info is None:
                if node_holder is None:
                    node_holder = TaskCatalogueFull(index=current['index'], catalogue_title=current.get('title', ''))
                summary_info = self._ensure_summary(task_id, node_holder)
            chapter_cata = re.sub(r'\[(?:撰写思路|撰写模板|写作要点)：.*?\]', '', summary_info.results, flags=re.DOTALL)
            cata_info = [{"catalogue_title": current['title'], "chapter_cata": chapter_cata,
                          "chapter_summary": summary_info.results, "type": summary_info.type, "node_data": titles}]
        else:
            # 编写思路列表
            catalogue_summary = TaskCatalogueSummary.objects.filter(task_id=task_id).order_by('index')
            cata_info = []
            for catalogue in catalogue_summary:
                print("正在处理：" + catalogue.catalogue_title)
                top_title = TaskCatalogueFull.objects.filter(task=task_id, level=1, index=catalogue.index).first()
                if not top_title:
                    continue
                chapter_cata, node_data = self.print_directory_tree_cached('', [], top_title.id, task_id)
                # 临时逻辑
                if catalogue.results:
                    chapter_cata = re.sub(r'\[(?:撰写思路|撰写模板|写作要点)：.*?\]', '', catalogue.results, flags=re.DOTALL)
                cata_info.append(
                    {"catalogue_title": catalogue.catalogue_title, "chapter_cata": chapter_cata,
                     "chapter_summary": catalogue.results, "type": catalogue.type, "node_data": node_data})

        # 流式：逐事件产出给 async_bridge_from_sync 转发
        yield from self.event_stream_concurrent(cata_info, task_id, only_remaining=only_remaining)

    @staticmethod
    def _reset_for_rewrite(task_id):
        """重新编写：仅重置 AI 生成节点，模板/手动节点保留。"""
        TaskCatalogueFull.objects.filter(task_id=task_id, source='generated').update(status=0, content="")

    @staticmethod
    def _ensure_summary(task_id, node):
        """单节点写时若章节无撰写思路，自动补建一条空 summary 占位。"""
        summary = TaskCatalogueSummary.objects.filter(task_id=task_id, index=node.index).first()
        if summary is None:
            summary = TaskCatalogueSummary.objects.create(
                task_id=task_id, index=node.index or 0,
                catalogue_title=node.catalogue_title or '',
                type='商务标', results='', ideas='', score='0')
        return summary

    @staticmethod
    def _extract_leaf_ideas(write_ideas: str, leaf_title: str) -> str:
        """
        从章级别的 write_ideas 中提取当前叶子节点对应的写作要点（返回 [写作要点：...] 段）

        write_ideas 格式示例：
            1 资格审查资料
            1.1 企业营业执照 [写作要点：直接放营业执照扫描件图片，不展开论述]
            1.2 法定代表人身份证明 [写作要点：直接放法定代表人身份证明复印件]

        对于叶子节点"企业营业执照"，返回 "[写作要点：直接放营业执照扫描件图片，不展开论述]"
        对于章节点"资格审查资料"，返回 ""（章首行不含要点）
        """
        if not write_ideas:
            return ""
        try:
            # 优先按行匹配：`子项编号 标题 [写作要点：...]`，
            # 避免标题在要点内容中再次出现（如"直接放营业执照扫描件图片"）导致 split 截断
            pattern = re.compile(r'^\d+(?:\.\d+)*\s+' + re.escape(leaf_title) + r'\s*\[(.*)\]$')
            for line in write_ideas.splitlines():
                m = pattern.match(line.strip())
                if m:
                    return "[" + m.group(1).strip() + "]"
            # 兼容旧数据：退回按标题 split
            content = write_ideas.strip().split(leaf_title)[1]
            content = content.split(']')[0].strip() + "]"
            return content
        except Exception:
            logger.debug("从撰写思路提取要点失败(可容忍): leaf_title=%s", leaf_title, exc_info=True)
            return ""

    # 严格格式证书类模板标题关键词（命中后强制按模板字段过滤 LLM 输出）
    _CERTIFICATE_TITLE_KEYWORDS = [
        "法定代表人身份证明", "授权委托书", "被授权人", "投标人身份证明",
        "法人身份证明", "身份证明", "委托函", "授权书",
    ]

    # 标签行正则：提取"标签关键词"（用于从模板中抽取允许的字段集合）
    _LABEL_RE = re.compile(
        r"^[\s　]*([一-龥A-Za-z0-9]+(?:[\s　]+[一-龥A-Za-z0-9]+)*)[\s　]*[:：]"
    )

    @classmethod
    def _is_certificate_template(cls, title: str) -> bool:
        """判断节点是否为严格格式证书类模板。"""
        if not title:
            return False
        title_clean = title.strip()
        return any(kw in title_clean for kw in cls._CERTIFICATE_TITLE_KEYWORDS)

    @classmethod
    def _enforce_template_fields(cls, template: str, llm_output: str) -> str:
        """按模板字段白名单过滤 LLM 输出，删除模板中没有的字段行。

        逻辑：
        1. 从模板中提取所有标签关键词（"标签："前面的部分）。
        2. 扫描 LLM 输出的每一行，只保留包含至少一个模板标签的行。
        3. 不含标签的行（正文、空行）原样保留。
        """
        if not template or not llm_output:
            return llm_output or ""

        # 从模板提取允许的标签关键词
        allowed_labels = set()
        for line in template.splitlines():
            m = cls._LABEL_RE.match(line)
            if m:
                label = m.group(1).strip().replace(" ", "").replace("　", "")
                if label:
                    allowed_labels.add(label)

        if not allowed_labels:
            return llm_output

        # 过滤 LLM 输出：保留含标签的行 + 非标签行（正文/空行）
        kept_lines = []
        for line in llm_output.splitlines():
            m = cls._LABEL_RE.match(line)
            if m:
                # 标签行：检查是否在允许列表中
                label_norm = m.group(1).strip().replace(" ", "").replace("　", "")
                if label_norm in allowed_labels:
                    kept_lines.append(line)
                # 不在允许列表中 → 丢弃（这是 LLM 擅自加的字段）
            else:
                # 非标签行（正文、法律措辞、空行）→ 保留
                kept_lines.append(line)

        return "\n".join(kept_lines)

    @staticmethod
    def _clean_template_content(leaf_ideas):
        """去掉 [撰写模板：xxx] / [写作要点：xxx] 外层括号与标记前缀，返回纯内容"""
        if not leaf_ideas:
            return None
        content = leaf_ideas.strip()
        if content.startswith('[') and content.endswith(']'):
            content = content[1:-1]
        m = re.match(r'^(?:撰写模板|写作要点|撰写思路)：(.*)$', content, re.DOTALL)
        if m:
            content = m.group(1)
        # 还原字面 \n：模板在解析阶段被压成单行，不还原则写作模型收到的是"无段落结构"的模板
        return _unescape_template_newlines(content) or None

    def _match_business_template(self, company_name, chapter_title):
        """
        按章节标题匹配商务模板管理里的真实商务标模板。
        返回 (模板内容, match_source)；未匹配到返回 (None, 'chapter_summary')。
        """
        if not company_name or not chapter_title:
            return None, 'chapter_summary'
        try:
            from credit_library.models import BusinessTemplate, CreditLibrary
            library = CreditLibrary.objects.filter(name=company_name, is_deleted=False).first()
            if not library:
                return None, 'chapter_summary'
            title = chapter_title.strip()
            for t in BusinessTemplate.objects.filter(library=library):
                tname = (t.name or '').strip()
                if tname and t.content and (tname in title or title in tname):
                    return t.content, 'semantic'
        except Exception as e:
            logger.error(f"匹配商务模板失败: {e}", exc_info=True)
        return None, 'chapter_summary'

    def _select_business_template(self, leaf_ideas):
        """
        选择商务标叶子节点的模板参考内容，返回 (template_content, match_source)。
        """
        template_content = self._clean_template_content(leaf_ideas)
        match_source = 'bid_template' if (leaf_ideas and leaf_ideas.startswith('[撰写模板')) else 'chapter_summary'
        return template_content, match_source

    def event_stream_concurrent(self, cata_info, task_id, only_remaining=False):
        """
        并发实现：
          ▪ worker 在后台线程中直接消费 local_llm_stream(stream=True) 并把每个 chunk 放入 central_queue；
          ▪ 主线程从 central_queue 拉取事件并转成 SSE 发回客户端；
        """
        # ========== 构建 questions ==========
        task_obj = TaskBid.objects.get(id=task_id)
        # 获取知识库信息
        collections = []
        if task_obj.knowledges_name_person or task_obj.knowledges_name_company:
            collections = get_kb_info(task_obj)

        # 全书目录背景：汇总所有章节标题与子项，供每章模型了解全书结构、避免证书跨章重复
        book_catalog_lines = []
        for cc in cata_info:
            book_catalog_lines.append(cc.get('catalogue_title', ''))
            _cat = cc.get('chapter_cata', '')
            if _cat:
                book_catalog_lines.append(_cat)
        book_catalog = "\n".join(book_catalog_lines)[:8000]
        # 全书已使用材料集合（并发共享 + 锁，尽力去重）。只记材料稳定 key：
        # 预签名 URL 随时间变化，按 URL 去重恒失效；且 URL 集合曾把 tech 章节正文里的
        # **真实预签名 URL**（每个约 400 字符）喂进商务标 prompt 的「已使用证书」块，
        # 与「严禁输出任何 http/https 链接」的系统提示直接矛盾，还造成无上限的 prompt 膨胀。
        # 去重改由 collect_credit_digest 的 exclude_keys 在服务端确定性完成。
        cert_lock = Lock()
        used_cert_keys = set()   # 按材料稳定 key 去重（不受预签名变化影响）

        # ===== L1 招标解析预取（按节点类型注入，减少 query_bid_analysis 往返）=====
        from zhibiao.copilot_tools.analysis_tools import query_analysis_text
        from zhibiao.copilot_tools.tech_tools import build_prefetch_sections

        _TECH_ANALYZ_NAMES = ["技术要求", "评标办法合同条款", "项目执行摘要", "基本信息解析"]
        _BUSINESS_ANALYZ_NAMES = ["商务投标文件格式", "资格要求", "基本信息解析"]

        bid_analysis_text = ""
        try:
            bid_analysis_text = query_analysis_text(task_id, _TECH_ANALYZ_NAMES)
        except Exception as e:
            logger.warning(f"[L1] 技术标解析预取失败: {e}")
        business_analysis_text = ""
        try:
            business_analysis_text = query_analysis_text(task_id, _BUSINESS_ANALYZ_NAMES)
        except Exception as e:
            logger.warning(f"[L1] 商务标解析预取失败: {e}")

        # 业务类型提示注入：追加到两条解析预取文本尾部，经 build_prefetch_sections
        # 进入技术标 prompt、经 prompt dict 的 bid_analysis 进入商务标 prompt，
        # 新旧两条写作链路（agent / stream）一并覆盖。
        from zhibiao.services.bid_kind_classifier import build_bid_kind_note
        bid_kind_note = build_bid_kind_note(task_obj.bid_kind)
        if bid_kind_note:
            bid_analysis_text = (bid_analysis_text + "\n\n" + bid_kind_note).strip()
            business_analysis_text = (business_analysis_text + "\n\n" + bid_kind_note).strip()

        # ===== L2 知识库按章预取（注入该章所有节点，减少 search_knowledge 往返）=====
        from zhibiao.copilot_tools.kb_prefetch import retrieve_chapter_kbs

        chapter_kb_map: dict[int, str] = {}
        if collections:
            chapter_queries = {
                s.index: f"{s.catalogue_title}\n{s.results or ''}"
                for s in TaskCatalogueSummary.objects.filter(task_id=task_id).order_by('index')
                if s.results
            }
            try:
                chapter_kb_map = retrieve_chapter_kbs(collections, chapter_queries)
                logger.info(f"[L2] 按章预取知识库 {len(chapter_kb_map)}/{len(chapter_queries)} 章")
            except Exception as e:
                logger.warning(f"[L2] 知识库按章预取失败: {e}")

        # 续写过滤:only_remaining 时只保留未处理(status == 0)的节点
        remaining_ids: set[int] = set()
        if only_remaining:
            remaining_ids = _remaining_node_ids(task_id)

        questions = []
        for cata_chapter in cata_info:
            chapter = cata_chapter['chapter_cata']
            write_ideas = cata_chapter['chapter_summary']
            bid_type = "tech"
            for cata in cata_chapter['node_data']:
                if only_remaining and cata.get('content_id') not in remaining_ids:
                    continue
                # 判断是否为商务标或资信标类型
                if "商务" in cata_chapter["type"]:   # 编写商务标
                    bid_type = "business"
                    # 从章级别的 write_ideas 中提取当前叶子节点的编写思路
                    # 标题可能带编号（如"8.1 营业执照"）也可能不带空格（如"商务技术标"），需容错
                    cata_title = cata.get('catalogue_title') or ''
                    leaf_title = cata_title.split(' ')[1] if ' ' in cata_title else cata_title
                    leaf_ideas = self._extract_leaf_ideas(write_ideas, leaf_title)

                    # 选择模板参考：优先节点自身拖入的模板内容（source='template' 且未编写时），
                    # 其次按标题匹配商务模板管理里的真实模板，最后退回目录思路中的招标文件模板/写作要点
                    template_content, match_source = self._select_business_template(
                        leaf_ideas)
                    # P2 槽位填充：先跑标签模式（投标文件格式"标签："自动识别），
                    # 再跑旧 {{}} 模式（兼容已手动插入占位符的模板）
                    from credit_library.services.slot_filler import fill_simple_slots, fill_label_slots
                    template_content = fill_label_slots(template_content, task_obj)
                    template_content = fill_simple_slots(template_content, task_obj)
                    # 商务标 v2: 不再传全量资信数据，由 agent 自主按需获取
                    prompt = {
                        "template_content": template_content,
                        "write_ideas": leaf_ideas,
                        "has_template": template_content is not None,
                        "match_source": match_source,
                        "bid_analysis": business_analysis_text,
                        "chapter_kb": chapter_kb_map.get(cata.get('index'), ''),
                    }
                else:
                    # 构建字数要求说明
                    word_count = cata.get('word_count', 0)
                    word_count_instruction = ""
                    if word_count and word_count > 0:
                        lo, hi = leaf_range(word_count)
                        word_count_instruction = f"""
                        **字数要求**：本章节目标字数约 {word_count} 字，请写在 {lo}~{hi} 字之间（建议贴近 {word_count} 字）。不必精确命中——单节允许有偏差，全书总字数由系统在收尾阶段统一校准。
                        """

                    prompt = _build_tech_user_prompt(
                        chapter=chapter,
                        catalogue_title=cata['catalogue_title'],
                        word_count_instruction=word_count_instruction,
                        write_ideas=write_ideas,
                    )
                    # L1+L2 预取：追加招标解析 + 本章知识库预取段（仅当非空），让 agent 直接采用，减少 query_bid_analysis / search_knowledge 往返
                    chapter_kb = chapter_kb_map.get(cata.get('index'), '')
                    prefetch = build_prefetch_sections(bid_analysis=bid_analysis_text, chapter_kb=chapter_kb)
                    if prefetch:
                        prompt += "\n\n" + prefetch
                questions.append({
                    "content_id": cata['content_id'],
                    "level": cata['level'],
                    "parent_id": cata['parent_id'],
                    "sort_order": cata['sort_order'],
                    "title": cata['catalogue_title'],
                    "word_count": cata.get('word_count', 0),
                    "prompt": prompt,
                    "bid_type": bid_type,
                    "collection_names": collections,
                    "company_name": task_obj.company_name or "",
                    "company_id": task_obj.company_id,
                    "book_catalog": book_catalog,
                })

        # ── 提取编写思路阶段已声明的资源，供正文编写时去重 ──
        # 串行编写思路阶段已在各章节间做了资源分配，此处将已占用资源传入商务标 writer，
        # 让 agent 在查询和撰写时避开已被其他章节声明的资源，从源头避免正文重复。
        occupied_resources = set()
        all_summaries = TaskCatalogueSummary.objects.filter(task_id=task_id).order_by('index')
        for summary in all_summaries:
            if summary.results:
                claims = extract_resource_claims(summary.index, summary.results)
                for claim in claims:
                    occupied_resources.add(claim.resource_name)
        occupied_resources = list(occupied_resources)
        if occupied_resources:
            logger.info(f"[WriteContent] 编写思路阶段已声明 {len(occupied_resources)} 个资源，传入正文编写阶段去重: {occupied_resources}")

        yield f"event: start\ndata: {json.dumps({'message': '开始生成正文内容{}'.format(len(questions))})}\n\n"

        # 中央队列：worker 将所有事件都放到这里，主线程从此队列读取并转发 SSE
        central_queue = queue.Queue()
        cancel_event = Event()

        # worker 函数（在后台线程执行）
        def _llm_worker(question):
            qid = question['content_id']
            try:
                # 快照当前已使用的材料稳定 key（并发共享 + 锁，尽力去重）。
                # 不再回退到 URL 集合：URL 每次预签名都不同，按 URL 去重恒失效，
                # 而且会把真实预签名 URL 送进明令禁止 URL 的 prompt。
                with cert_lock:
                    used_keys_snapshot = set(used_cert_keys)
                if question['bid_type'] == "business":
                    # 商务标: 使用 Copilot SDK 智能体引擎
                    # 优先使用直接存储的 company_id，避免按名称查找匹配到错误资信库
                    company_id = question.get('company_id') or resolve_company_id(question.get('company_name'))
                    match_source = question['prompt'].get('match_source', '')
                    template_content = question['prompt'].get('template_content')
                    write_ideas = question['prompt'].get('write_ideas', '')
                    run_copilot_business_writer_sync(
                        company_id=company_id,
                        task_id=task_id,
                        catalogue_title=question['title'],
                        template_content=template_content,
                        match_source=match_source,
                        chapter_summary=write_ideas,
                        # 不再把「全书目录」注入商务标 prompt：招标解析里的
                        # 【商务投标文件格式】已经包含整棵文档树，两处内容重叠
                        # 且**编号冲突**（同一个 110kV 变压器型式试验报告节点，
                        # 招标解析里是 1.5，全书目录里显示成 1.2），模型据此判断
                        # 章节归属会出错。跨章去重由 exclude_keys /
                        # occupied_resources 承担，不依赖这个块。
                        # 注意：question['book_catalog'] 本身**仍要保留**——
                        # _extract_project_name 靠它给封面取项目名。
                        book_catalog="",
                        # B2：跨章去重由服务端确定性排除（exclude_keys 直达
                        # collect_credit_digest，打分前剔除）
                        exclude_keys=used_keys_snapshot,
                        occupied_resources=occupied_resources,
                        bid_analysis=question['prompt'].get('bid_analysis', ''),
                        chapter_kb=question['prompt'].get('chapter_kb', ''),
                        central_queue=central_queue,
                        qid=qid,
                        # 严格格式证书：不允许 LLM 擅自增减字段，只能按模板结构填充
                        strict_template=self._is_certificate_template(question['title']),
                    )
                else:
                    # 技术标: 使用 Copilot SDK 智能体引擎
                    # 优先使用直接存储的 company_id（与商务标一致）：
                    # 名称反查 resolve_company_id 可能把同名资信库绑错（库1/库7 同名不同料）
                    company_id = question.get('company_id') or resolve_company_id(question.get('company_name'))
                    run_copilot_tech_writer_sync(
                        catalogue_title=question['title'],
                        chapter_context=question['prompt'],
                        collection_names=question.get('collection_names', []),
                        company_id=company_id,
                        task_id=task_id,
                        word_count=question.get('word_count', 0),
                        # 跨章去重：材料类节点注入 [[Mn]] 清单时打分前剔除已用材料（与商务标同机制）
                        exclude_keys=used_keys_snapshot,
                        central_queue=central_queue,
                        qid=qid,
                    )
            except Exception as e:
                central_queue.put({'type': 'error', 'id': qid, 'error': str(e)})
                # 如果是严重异常，可以设置取消
                cancel_event.set()

        # 发送所有开始事件（前端期待一次性接收列表）
        start_events_str = []
        for q in questions:
            start_events_str.append({"id": q['content_id'], "title": q["title"], "level": q["level"],
                                     "parent_id": q['parent_id'], "sort_order": q["sort_order"]})
        yield f'event: question_start\ndata:{json.dumps(start_events_str)}\n\n'

        # 启动线程池执行 worker
        # 并发数从 8 降到 3：所有节点共享同一个 CopilotLoop（单个 CLI 子进程），
        # 过高并发会让各 agent 的工具调用互相挤占，容易 600s 超时导致空内容。
        # L1/L2 预取已把单节点工具调用降到 0-1 次，挤占明显减轻，恢复 6 并发。
        futures = []
        executor = ThreadPoolExecutor(max_workers=6)
        paused = False
        try:
            for q in questions:
                futures.append(executor.submit(_llm_worker, q))

            # 主循环：从 central_queue 获取事件并转 SSE
            results_accum = {}  # id -> accumulated text
            finished_set = set()
            total_questions = len(questions)
            active = True
            start_time = time.time()
            while active:
                try:
                    evt = central_queue.get(timeout=0.1)  # 短超时以便及时响应取消状态
                except queue.Empty:
                    # 暂停检查：优先响应暂停标记立即退出（即使队列为空/无 worker 运行）
                    if _is_paused(task_id):
                        paused = True
                        yield f"event: batch_paused\ndata: {json.dumps({'message': '已暂停,已写部分保留'})}\n\n"
                        break
                    # 检查是否所有 future 已完成并队列空
                    if all(f.done() for f in futures) and central_queue.empty():
                        break
                    continue

                if not isinstance(evt, dict):
                    continue

                etype = evt.get('type')
                qid = evt.get('id')
                if etype == 'progress':
                    # 进度通知：告知前端当前操作状态
                    msg = evt.get('message', '')
                    question_info = next((x for x in questions if x['content_id'] == qid), None)
                    if not question_info:
                        continue
                    progress_event = [{
                        'id': qid,
                        "title": question_info['title'],
                        "level": question_info['level'],
                        "parent_id": question_info['parent_id'],
                        "sort_order": question_info['sort_order'],
                        'chunk': '',
                        "have_words": 0,
                        "total_words": question_info.get('word_count', 1000),
                        "word_count": question_info.get('word_count', 1000),
                        "isDone": False,
                        "progress": msg,
                    }]
                    yield f'event: question_starting\ndata:{json.dumps(progress_event)}\n\n'

                elif etype == 'chunk':
                    piece = evt.get('chunk') or ''
                    results_accum[qid] = results_accum.get(qid, '') + piece  # 累计全文，供 have_words 使用
                    question_info = next((x for x in questions if x['content_id'] == qid), None)
                    if not question_info:
                        continue

                    end_event = [{
                        'id': qid,
                        "title": question_info['title'],
                        "level": question_info['level'],
                        "parent_id": question_info['parent_id'],
                        "sort_order": question_info['sort_order'],
                        'chunk': piece,
                        "have_words": count_words(results_accum.get(qid, '')),
                        "total_words": question_info.get('word_count', 1000),
                        "word_count": question_info.get('word_count', 1000),
                        "isDone": False
                    }]
                    yield f'event: question_starting\ndata:{json.dumps(end_event)}\n\n'

                elif etype == 'done':
                    # 修复：获取当前问题的完整信息
                    question_info = next((x for x in questions if x['content_id'] == qid), None)
                    if not question_info:
                        continue

                    logger.info(f"[write_content] done 事件: title={question_info.get('title')!r}, qid={qid}, content_len={len(evt.get('chunk','') or '')}")

                    # 获取完成的内容
                    full_text = evt.get('chunk', '')
                    # 收集本子项用到的材料稳定 key（仅商务标 writer 回传），供后续章节去重。
                    # 不再扫描正文里的图片链接：那是 tech 章节的真实预签名 URL（约 400 字符/条），
                    # 按它去重恒失效，且唯一的消费者（商务标 prompt 块）已改为服务端排除。
                    with cert_lock:
                        for key in (evt.get('cert_keys') or []):
                            used_cert_keys.add(key)
                    # 处理 Mermaid 图表：提取保存并替换为图片链接
                    full_text = self.process_mermaid_charts(full_text, task_id, qid)
                    # 归一：mermaid 处理后、落库前，把 markdown 兜底转为 HTML
                    full_text = _normalize_content_to_html(full_text)
                    # 严格格式证书：按模板字段白名单过滤 LLM 输出，删除擅自新增的字段
                    if self._is_certificate_template(question_info.get('title') or ''):
                        orig_template = question_info.get('prompt', {}).get('template_content') or question_info.get('template_content') or ''
                        if orig_template:
                            filtered = self._enforce_template_fields(orig_template, full_text)
                            if filtered != full_text:
                                logger.info(
                                    "[certificate-filter] 删除 LLM 擅自新增字段: title=%s, before=%d chars, after=%d chars",
                                    question_info.get('title'), len(full_text), len(filtered))
                            full_text = filtered
                    # 封面类节点：放弃 LLM 排版(模型不可靠)，改为固定模板 + 槽位填充
                    if "封面" in (question_info.get('title') or ''):
                        try:
                            from zhibiao.Util.cover_template import render_cover_html
                            from zhibiao.copilot_tools.base import get_file_url
                            full_text = render_cover_html(
                                task_id,
                                project_name=_extract_project_name(question_info),
                            )
                        except Exception:
                            logger.warning("封面模板渲染失败，保留 LLM 输出", exc_info=True)

                    finish_event = [{
                        'id': qid,
                        "title": question_info['title'],
                        "level": question_info['level'],
                        "parent_id": question_info['parent_id'],
                        "sort_order": question_info['sort_order'],
                        'chunk': '',  # 修复：这里应该为空，因为已经完成
                        "have_words": count_words(full_text),
                        "total_words": question_info.get('word_count', 1000),
                        "isDone": True
                    }]
                    if not full_text or not full_text.strip():
                        # 内容为空：不下发正常完成，改下发可见失败标记，避免静默空白
                        finish_event[0]['result'] = "[生成失败：内容为空，请点击重新生成重试]"
                    else:
                        # 下发清洗后的完整正文：流式阶段可能混入工具调用前的叙述性消息，
                        # 前端收到 question_complete 时用 result 覆盖流式累积的 html
                        finish_event[0]['result'] = full_text

                    try:
                        # 完成：双写 HTML + ProseMirror JSON
                        catalog_instance = TaskCatalogueFull.objects.get(id=qid)
                        if full_text and full_text.strip():
                            catalog_instance.content = full_text
                            catalog_instance.status = 1
                            # 双写：HTML → ProseMirror JSON
                            try:
                                from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json
                                content_json = html_to_prosemirror_json(full_text)
                                if content_json:
                                    catalog_instance.content_json = content_json
                                    catalog_instance.content_format = 'json'
                                    catalog_instance.save(
                                        update_fields=['content', 'status', 'content_json', 'content_format'])
                                else:
                                    catalog_instance.save(update_fields=['content', 'status'])
                            except Exception as e:
                                logger.warning(f"content_json 生成失败，仅保存 HTML: {e}")
                                catalog_instance.save(update_fields=['content', 'status'])
                        else:
                            # 空内容：不覆盖已有内容、不标记“已编写”（status=0），便于用户重新生成
                            catalog_instance.save(update_fields=['status'])
                        print(f"成功更新内容到 ID={qid}")
                    except Exception as e:
                        print(f"更新数据库失败: {str(e)}")
                    yield f'event: question_complete\ndata:{json.dumps(finish_event)}\n\n'
                    finished_set.add(qid)

                elif etype == 'error':
                    err = evt.get('error', '未知错误')
                    # 修复：这里需要获取问题的完整信息
                    question_info = next((x for x in questions if x['content_id'] == qid), None)
                    if not question_info:
                        continue

                    finish_event = [{
                        "id": qid,
                        "title": question_info['title'],
                        "level": question_info['level'],
                        "parent_id": question_info['parent_id'],
                        "sort_order": question_info['sort_order'],
                        "result": f"处理失败: {err}",
                        "have_words": count_words(results_accum.get(qid, '')),
                        "total_words": question_info.get('word_count', 1000)
                    }]
                    yield f'event: question_complete\ndata:{json.dumps(finish_event)}\n\n'
                    finished_set.add(qid)
                if time.time() - start_time > 2:
                    start_time = time.time()
                    print("等待队列清空...")
                    print(len(finished_set), total_questions)
                # 检查主循环退出条件
                if len(finished_set) >= total_questions:
                    if central_queue.empty():
                        TaskBid.objects.filter(id=task_id).update(task_status=3)
                        yield f"event: full_complete\ndata: {json.dumps({'message': '标书生成完成'})}\n\n"
                        # 收尾对账：后台守护线程，不阻塞 SSE 关闭。
                        # 只有走完整本（全部节点 finished）才会到这里；暂停路径在
                        # 上方 queue.Empty 分支已 break，到不了本块（AC6）。
                        # 但「全部 finished」不等于「写得出来」：每个 worker 报错也会
                        # 让 finished_set 达到 total_questions（error 分支同样 add），
                        # 全书一条正文都没落库时也对账等于空转，还会把 reconcile_status
                        # 标成「已对账」。故先探一次候选集（与 run_reconcile 的候选条件
                        # 同一句），没有可测节点就不起线程、也不动状态。
                        try:
                            if TaskCatalogueFull.objects.filter(
                                    task_id=task_id, status=1, word_count__gt=0).exists():
                                from zhibiao.services.word_reconcile import maybe_start_reconcile
                                maybe_start_reconcile(task_id)
                            else:
                                logger.info(
                                    "[write_content] 无可测量的节点，跳过字数对账（task=%s）", task_id)
                        except Exception:
                            logger.warning("[write_content] 启动字数对账失败", exc_info=True)
                        break
            # 确保所有 worker 已结束或取消
            cancel_event.set()
            # 如果需要，可以检查 futures 的异常
            for f in futures:
                try:
                    if f.exception(timeout=0):
                        logger.error(f"Worker raised: {f.exception()}")
                except Exception:
                    logger.debug("读取 worker future 异常状态失败", exc_info=True)
        finally:
            if paused:
                # 暂停路径：立即返回，取消排队未启动的 future，运行中的 ≤6 个在后台完成
                # (其结果因主循环已退出被丢弃)
                executor.shutdown(wait=False, cancel_futures=True)
            else:
                executor.shutdown(wait=True)
            _clear_pause(task_id)

    def print_directory_tree_cached(self, chapter_cata, node_data, node_id, task_id, indent_level=0):
        """
        高性能版本：一次性把任务的所有节点读入内存并构建树，避免递归过程中大量 ORM 查询。
        返回 (chapter_cata, node_data)
        """
        # 只做一次缓存（简单实现：每次调用都加载。若需要可进一步缓存到实例属性）
        all_nodes = TaskCatalogueFull.objects.filter(task_id=task_id).order_by('level', 'sort_order')
        node_map = {n.id: n for n in all_nodes}
        children_map = {}
        for n in all_nodes:
            children_map.setdefault(n.parent_id, []).append(n)

        def _recurse_build(curr_id, indent_level_local):
            nonlocal chapter_cata, node_data
            node = node_map.get(curr_id)
            if not node:
                return
            indent = "  " * indent_level_local
            chapter_cata += f"{indent}{node.catalogue_title}\n"

            # 如果叶子节点则添加到 node_data
            if not children_map.get(curr_id):
                node_data.append({
                    "content_id": node.id,
                    "catalogue_title": node.catalogue_title,
                    "level": node.level,
                    "parent_id": node.parent_id,
                    "sort_order": node.sort_order,
                    "index": node.index,
                    "word_count": node.word_count,
                    # 商务标编写时按节点来源选择模板参考：
                    # 拖入的模板节点（source='template'、status=0）其 content 即模板正文，
                    # 编写时按此模板跟进
                    "source": node.source or '',
                    "status": node.status if node.status is not None else 0,
                    "content": node.content or '',
                })
            else:
                # 递归子节点
                for child in sorted(children_map.get(curr_id, []), key=lambda x: x.sort_order):
                    _recurse_build(child.id, indent_level_local + 1)

        _recurse_build(node_id, indent_level)
        return chapter_cata, node_data

    def fix_mermaid_with_llm(self, mermaid_code, error_message=None):
        """使用 Copilot 修复 Mermaid 代码（最小 session，无工具/记忆）。

        Args:
            mermaid_code: 原始的 Mermaid 代码
            error_message: 转换失败的异常信息

        Returns:
            修复后的 Mermaid 代码；失败时返回原始代码
        """
        from zhibiao.copilot_mermaid_fix import run_copilot_fix_mermaid_sync
        try:
            fixed_code = run_copilot_fix_mermaid_sync(mermaid_code, error_message)
            logger.info("成功使用 Copilot 修复 Mermaid 代码")
            return fixed_code
        except Exception as e:
            logger.error(f"使用 Copilot 修复 Mermaid 代码失败: {str(e)}")
            return mermaid_code

    # 匹配两种 mermaid 形式：
    #   md fence      : ```mermaid\n...\n```
    #   HTML code-block: <pre><code class="language-mermaid">...</code></pre>
    # 返回 [(原始完整块, 内部 mermaid 源码), ...]，按出现顺序。
    @staticmethod
    def _find_mermaid_blocks(full_text):
        if not full_text:
            return []
        blocks = []
        # md fence 形式
        fence_re = re.compile(r'```mermaid\s*\n(.*?)\n```', re.DOTALL)
        for m in fence_re.finditer(full_text):
            blocks.append((m.group(0), m.group(1)))
        # HTML <pre><code class="language-mermaid"> 形式
        html_re = re.compile(
            r'<pre><code\s+class="language-mermaid"\s*>(.*?)</code></pre>',
            re.DOTALL,
        )
        for m in html_re.finditer(full_text):
            blocks.append((m.group(0), m.group(1)))
        return blocks

    def process_mermaid_charts(self, full_text, task_id, content_id):
        """
        处理文本中的 Mermaid 图表：
        1. 提取所有 mermaid 代码块（md fence ```mermaid 与 HTML
           <pre><code class="language-mermaid"> 两种形式，过渡期并存）
        2. 保存为 .mmd 文件
        3. 替换为统一 <img src="/media/mermaid/...png">

        Args:
            full_text: 包含 mermaid 代码块的完整文本
            task_id: 任务ID
            content_id: 内容ID

        Returns:
            处理后的文本（mermaid代码块已替换为 <img> 图片标签）
        """
        blocks = self._find_mermaid_blocks(full_text)
        if not blocks:
            return full_text

        # 创建保存 mermaid 文件的目录
        mermaid_dir = os.path.join('media', 'mermaid', str(task_id))
        os.makedirs(mermaid_dir, exist_ok=True)

        processed_text = full_text
        chart_counter = 1

        for original_block, mermaid_code in blocks:
            # 生成唯一的文件名
            filename = f"{content_id}_{chart_counter}_{uuid.uuid4().hex[:8]}.mmd"
            file_path = os.path.join(mermaid_dir, filename)

            # 尝试转换 mermaid 图表，最多重试3次
            mmd_code = mermaid_code
            success = False
            retry_count = 0
            max_retries = 3

            while not success and retry_count <= max_retries:
                try:
                    # 保存 mermaid 代码到 .mmd 文件
                    ## 替换所有中文冒号为英文冒号
                    mmd_code = mmd_code.replace("：", ":")
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(mmd_code.strip())

                    # 使用 mmdc 将 .mmd 文件转换为 PNG
                    png_path = file_path.replace('.mmd', '.png')

                    # 根据操作系统选择 mmdc 命令
                    import sys
                    if sys.platform == "win32":
                        mmdc_cmd = "mmdc.cmd"
                    else:
                        mmdc_cmd = "mmdc"

                    # 执行 mmdc 命令转换为 PNG
                    # -w 1600: 统一输出宽度，避免不同复杂度的图像素尺寸差异过大
                    # -s 2: 2x 缩放，保证高分辨率，Word 中缩放后仍清晰
                    subprocess.run([
                        mmdc_cmd,
                        '-i', file_path,  # 输入文件
                        '-o', png_path,  # 输出文件
                        '-t', 'default',  # 主题
                        '-b', 'white',  # 背景色
                        '-w', '1600',  # 统一输出宽度(px)
                        '-s', '2',  # 2x 缩放保证高清
                    ], check=True, capture_output=True, text=True, timeout=30)

                    logger.info(f"成功转换 Mermaid 图表: {file_path} -> {png_path}")
                    success = True

                except subprocess.TimeoutExpired as e:
                    logger.error(f"mmdc 转换超时: {file_path}")
                    if retry_count < max_retries:
                        mmd_code = self.fix_mermaid_with_llm(mmd_code, str(e))
                    retry_count += 1
                except subprocess.CalledProcessError as e:
                    print(mmd_code)
                    logger.error(f"mmdc 转换失败: {file_path}, 错误: {e.stderr}")
                    if retry_count < max_retries:
                        mmd_code = self.fix_mermaid_with_llm(mmd_code, e.stderr)
                    retry_count += 1
                except FileNotFoundError:
                    logger.error("mmdc 命令未找到，请确保已安装 @mermaid-js/mermaid-cli")
                    break  # 不重试
                except Exception as e:
                    logger.error(f"mmdc 转换异常: {file_path}, 错误: {str(e)}")
                    if retry_count < max_retries:
                        mmd_code = self.fix_mermaid_with_llm(mmd_code, str(e))
                    retry_count += 1

            if success:
                # 生成图片URL（相对路径），统一输出为 <img> 标签
                img_url = f"/media/mermaid/{task_id}/{filename.replace('.mmd', '.png')}"

                # 带上 width/height：mmdc -s 2 导出的是 2x 高清图，原始像素可达 3200px，
                # 不写 width 时浏览器/Word 按原始尺寸展示，图会"特别大"。
                # 用 Pillow 读 PNG 实际尺寸，按展示封顶宽度等比缩；无 Pillow/读图失败时不写
                # 尺寸（宁大勿破），前端 ResizableImage 仍可手动拖拽调整。
                width_attr = ""
                try:
                    from PIL import Image as PILImage
                    with PILImage.open(png_path) as pil_img:
                        nat_w, nat_h = pil_img.size
                    disp_w = min(nat_w, _MERMAID_MAX_DISPLAY_WIDTH)
                    disp_h = round(nat_h * disp_w / nat_w) if nat_w else 0
                    if disp_w > 0 and disp_h > 0:
                        width_attr = f' width="{disp_w}" height="{disp_h}"'
                except Exception as e:
                    logger.warning(f"读取 mermaid PNG 尺寸失败，跳过 width/height: {png_path}, {e}")

                # 替换原始的 mermaid 代码块为 <img> 标签
                replacement = f'<img src="{img_url}"{width_attr}>'
                processed_text = processed_text.replace(original_block, replacement, 1)
                chart_counter += 1

                logger.info(f"成功保存 Mermaid 图表到: {file_path}")
            else:
                logger.error(f"经过 {max_retries} 次重试后，Mermaid 图表转换仍然失败: {file_path}")
                # 如果所有重试都失败，移除错误mermaid代码块
                processed_text = processed_text.replace(original_block, '', 1)
                continue

        return processed_text

class TaskContentSerializer(CustomModelSerializer):
    """
    任务内容序列化器
    """
    title = serializers.CharField(source='catalogue_title', read_only=True)

    class Meta:
        model = TaskCatalogueFull
        read_only_fields = ('id', 'create_datetime', 'update_datetime')
        # content字段不展示
        exclude = ('content',)


class TaskContentDetailSerializer(CustomModelSerializer):
    """
    任务内容详情序列化器（包含content字段）
    用于get_catalogue_content方法

    content 里的 MinIO 附件链接统一动态签名：
    - LLM 写正文时可能把预签名 URL 简化成裸 URL / 对象键，导致附件无法访问
    - 每次读取时重新签名，保证链接不过期（预览、导出共用此序列化器）

    统一风格：content 以库里的规范 HTML（写入链 _normalize_content_to_html 归一）
    为**唯一真源**，预览/编辑/导出看到的是同一份 HTML；
    content_json（ProseMirror JSON）仅在 content 为空时兜底，避免 json→html
    二次转换与 HTML 真源产生视觉差异。
    """
    title = serializers.CharField(source='catalogue_title', read_only=True)
    content = serializers.SerializerMethodField(read_only=True)
    content_json = serializers.JSONField(read_only=True)

    class Meta:
        model = TaskCatalogueFull
        read_only_fields = ('id', 'create_datetime', 'update_datetime')
        fields = '__all__'

    def get_content(self, instance):
        from dvadmin.utils.minio_storage import sign_minio_links_in_markdown
        # 题注段居中在读取侧再兜一次：写入链上线前入库的旧正文没有行内对齐样式，
        # 不重存也能在编辑器/预览里立即居中；已带 text-align 的段落保持原样（幂等）。
        content = (instance.content or "").strip()
        if content:
            return _center_caption_paragraphs(sign_minio_links_in_markdown(content))
        # content 为空（罕见）时兜底 content_json → HTML
        if instance.content_json:
            try:
                from zhibiao.Util.json_export import prosemirror_json_to_html
                html = prosemirror_json_to_html(instance.content_json)
                if html:
                    return _center_caption_paragraphs(sign_minio_links_in_markdown(html))
            except Exception:
                logger.exception("content_json 转 HTML 兜底失败: task_id=%s", getattr(instance, 'id', None))
        return ""


# 这里是创建/更新时的列化器
class TaskContentCreateUpdateSerializer(CustomModelSerializer):
    """
    任务内容创建/更新序列化器
    """

    title = serializers.CharField(source='catalogue_title', read_only=True)

    class Meta:
        model = TaskCatalogueFull
        fields = '__all__'
        read_only_fields = ('creator',)


class TaskContentDetailCreateUpdateSerializer(CustomModelSerializer):
    """
    任务内容详情创建/更新序列化器
    """
    title = serializers.CharField(source='catalogue_title', read_only=True)

    class Meta:
        model = TaskCatalogueFull
        fields = '__all__'
        read_only_fields = ('creator',)

    def validate_content(self, value):
        """手动保存落库前归一：markdown → HTML，并生成 content_json。"""
        html = _normalize_content_to_html(value)
        # 双写：同时生成 ProseMirror JSON
        try:
            from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json
            self._pending_content_json = html_to_prosemirror_json(html)
        except Exception:
            self._pending_content_json = None
        return html

    def update(self, instance, validated_data):
        # 注入双写生成的 content_json
        if hasattr(self, '_pending_content_json') and self._pending_content_json:
            validated_data['content_json'] = self._pending_content_json
            validated_data['content_format'] = 'json'
        return super().update(instance, validated_data)

    def create(self, validated_data):
        if hasattr(self, '_pending_content_json') and self._pending_content_json:
            validated_data['content_json'] = self._pending_content_json
            validated_data['content_format'] = 'json'
        return super().create(validated_data)


class TaskContentViewSet(CustomModelViewSet):
    """
    任务内容视图集
    """
    queryset = TaskCatalogueFull.objects.all()
    serializer_class = TaskContentSerializer
    create_serializer_class = TaskContentCreateUpdateSerializer
    update_serializer_class = TaskContentCreateUpdateSerializer
    permission_classes = []

    # 创建一个接口，根据目录id自动获取数据信息
    @action(detail=False, methods=['get'], url_path='get_catalogue_content')
    def get_catalogue_content(self, request):
        # 获取目录id
        catalogue_id = request.query_params.get('id', None)
        if not catalogue_id:
            return ErrorResponse(msg='id字段不能为空')
        # 获取目录下的所有内容
        contents = TaskCatalogueFull.objects.filter(id=catalogue_id)
        # 使用包含content字段的序列化器
        serializer = TaskContentDetailSerializer(contents, many=True, context={'request': request})
        return SuccessResponse(serializer.data, msg="获取成功")

    # 用于保存content内容
    @action(detail=False, methods=['put'], url_path='save_content')
    def save_content(self, request):
        """
        保存章节内容
        """
        # 获取instance_id（如果存在，表示更新操作）
        instance_id = request.data.get('id')

        # 根据是否存在id判断是更新还是创建操作
        if instance_id:
            try:
                # 查找现有实例
                instance = TaskCatalogueFull.objects.get(id=instance_id)
                # 使用partial=True允许部分字段更新
                serializer = TaskContentDetailCreateUpdateSerializer(
                    instance=instance,
                    data=request.data,
                    partial=True
                )
            except TaskCatalogueFull.DoesNotExist:
                return ErrorResponse(msg="章节不存在")
        else:
            # 创建操作
            serializer = TaskContentDetailCreateUpdateSerializer(data=request.data)

        # 验证请求数据
        if serializer.is_valid():
            # 人工编辑：打标 status=2，收尾对账据此跳过（spec §4.6「未被用户手动编辑过」）
            if instance_id:
                serializer.validated_data['status'] = 2
            # 保存数据
            instance = serializer.save()
            return SuccessResponse(TaskContentDetailSerializer(instance).data, msg="保存成功")
        return ErrorResponse(serializer.errors, msg="保存失败")

    def list(self, request, *args, **kwargs):
        """
        返回第一章完整内容 + 其余章节的一级标题
        """
        task_id = request.query_params.get("task")
        # task 是外键：非数字（如前端拼出的 "undefined"）直接 400，避免 filter 时抛 ValueError 500
        if not task_id or not str(task_id).isdigit():
            return ErrorResponse(msg='task参数缺失或不合法')
        queryset = self.get_queryset()
        queryset = queryset.filter(task=task_id)
        queryset = (queryset.order_by("parent_id", "sort_order", "id")
                    .values("id", "catalogue_title", "level", "parent_id", "sort_order", "status", "word_count",
                            "task_id", "index")
                    )

        data = list(queryset)  # 转为列表，避免 ORM Lazy Loading
        if not data:
            return ErrorResponse(msg="获取数据失败")

        # 一次性建立节点映射
        nodes = {item["id"]: {**item, "children": []} for item in data}

        # 组织树结构（单次循环 O(n)）
        root_nodes = []
        for node in nodes.values():
            pid = node["parent_id"]
            if pid and pid in nodes:
                nodes[pid]["children"].append(node)
            else:
                root_nodes.append(node)

        # 统一对子节点排序（只在每层执行一次）
        def sort_children(node):
            node["children"].sort(key=lambda x: x["sort_order"])
            for child in node["children"]:
                sort_children(child)

        for root in root_nodes:
            sort_children(root)

        # 添加编号（单次 DFS）
        def assign_numbers(node, prefix=""):
            for i, child in enumerate(node["children"], 1):
                number = f"{prefix}{i}" if not prefix else f"{prefix}.{i}"
                child["title"] = f"{number}. {child['catalogue_title']}"
                assign_numbers(child, number)

        for i, root in enumerate(root_nodes, 1):
            root["title"] = f"{i}. {root['catalogue_title']}"
            assign_numbers(root, str(i))

        # 标记商务标章节：商务标章节不做字数分配，前端据此禁止设置节点字数
        # （节点 index 即所属章节序号，与 TaskCatalogueSummary.index 对应；子节点继承父节点标记）
        chapter_types = {
            s.index: (s.type or '')
            for s in TaskCatalogueSummary.objects.filter(task_id=task_id).only('index', 'type')
        }

        def mark_business(node, parent_business=False):
            node['is_business'] = parent_business or '商务' in chapter_types.get(node.get('index'), '')
            for child in node['children']:
                mark_business(child, node['is_business'])

        for root in root_nodes:
            mark_business(root)

        return SuccessResponse(data=root_nodes, msg="获取成功")


def get_kb_info(task_obj):
    """
    获取知识库信息
    """
    # 安全获取知识库ID列表（兼容 None 值）
    kn_person = task_obj.knowledges_name_person or []
    kn_company = task_obj.knowledges_name_company or []
    all_kn_person_id = kn_person + kn_company
    # 定义需要查询的collection列表
    collections = []
    if all_kn_person_id:
        for per_id in all_kn_person_id:
            kb_obj = KnowledgeBase.objects.filter(id=per_id).first()
            if kb_obj and kb_obj.milvus_collection_name:
                collections.append(kb_obj.milvus_collection_name)
    return collections


class RewriteContent(View):
    """
    节点正文改写：润色/扩写/缩写/重写/自定义（SSE 流式返回修改后全文）
    POST body: {id, content, action, custom_prompt?, word_count?, write_ideas?}
    """

    async def post(self, request):
        """
        节点正文改写（async View + async_bridge_from_sync，保证 uvicorn 下实时推送）。
        """
        try:
            data = json.loads(request.body) if request.body else {}
        except Exception:
            data = {}
        node_id = data.get('id')
        content = data.get('content') or ''
        action = data.get('action') or 'polish'
        custom_prompt = data.get('custom_prompt') or ''
        word_count = data.get('word_count')
        write_ideas = data.get('write_ideas') or ''

        if not node_id:
            return StreamingHttpResponse(self._error_stream("缺少节点id"), content_type='text/event-stream')
        if action == "custom" and not custom_prompt:
            return StreamingHttpResponse(self._error_stream("自定义修改需提供提示语"), content_type='text/event-stream')

        node = await sync_to_async(TaskCatalogueFull.objects.filter(id=node_id).first)()
        task_id = node.task_id if node else None

        # 空内容兜底：前端编辑器未加载时可能传空 HTML（如 <p></p>），从 DB 读取原始正文
        if not self._has_text_content(content):
            db_content = ''
            if node and node.content:
                db_content = node.content
            if not db_content:
                return StreamingHttpResponse(self._error_stream("缺少正文内容"), content_type='text/event-stream')
            content = db_content

        # 兜底读取写作要点：前端未传时从 TaskCatalogueSummary 取
        if not write_ideas and node:
            write_ideas = self._fetch_write_ideas(task_id, node) or ''

        # 节点标题：传给改写器，约束模型不得输出与节点同级的标题（避免重复/子节点化）
        catalogue_title = getattr(node, 'catalogue_title', '') or ''

        response = StreamingHttpResponse(
            async_bridge_from_sync(self._rewrite_gen(
                node_id, content, action, custom_prompt, task_id, word_count, write_ideas, catalogue_title
            )),
            content_type='text/event-stream',
        )
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response

    @staticmethod
    def _has_text_content(html: str) -> bool:
        """判断 HTML 是否包含有效文本内容（剥离标签后非空）。"""
        if not html:
            return False
        try:
            from bs4 import BeautifulSoup
            text = BeautifulSoup(html, "html.parser").get_text().strip()
            return bool(text)
        except Exception:
            return bool(html.strip())

    @staticmethod
    def _fetch_write_ideas(task_id, node) -> str:
        """从 TaskCatalogueSummary 取当前节点的写作要点。"""
        if not task_id or not node:
            return ''
        try:
            index = getattr(node, 'index', None)
            if index is None:
                return ''
            summary = TaskCatalogueSummary.objects.filter(task_id=task_id, index=index).first()
            if summary and summary.results:
                return re.sub(r'^\[?(?:撰写思路|撰写模板|写作要点)[：:]\s*', '', summary.results, flags=re.DOTALL).rstrip(']').strip()
        except Exception:
            logger.debug("查询章节撰写摘要失败: task_id=%s", task_id, exc_info=True)
        return ''

    def _rewrite_gen(self, node_id, content, action, custom_prompt, task_id, word_count=None, write_ideas='', catalogue_title=''):
        """同步生成器：后台线程跑 copilot rewrite，逐块产出 SSE 事件（在线程中执行 ORM）。"""
        from django.db import close_old_connections
        close_old_connections()
        try:
            from zhibiao.copilot_rewrite_writer import run_copilot_rewrite_sync

            chunk_queue = queue.Queue()
            sentinel = object()

            def _run():
                try:
                    full = run_copilot_rewrite_sync(
                        task_id=task_id,
                        content=content,
                        action=action,
                        custom_prompt=custom_prompt,
                        word_count=word_count,
                        write_ideas=write_ideas,
                        catalogue_title=catalogue_title,
                        on_chunk=lambda c: chunk_queue.put(("chunk", c)),
                        on_progress=lambda m: chunk_queue.put(("progress", m)),
                    )
                    chunk_queue.put(("done", full))
                except Exception as e:
                    chunk_queue.put(("error", e))
                finally:
                    chunk_queue.put(sentinel)

            import threading
            t = threading.Thread(target=_run, daemon=True)
            t.start()

            full_text = ""
            while True:
                item = chunk_queue.get()
                if item is sentinel:
                    break
                kind, payload = item
                if kind == "done":
                    full_text = payload
                    break
                if kind == "error":
                    raise payload if isinstance(payload, Exception) else RuntimeError(str(payload))
                if kind == "chunk":
                    full_text += payload
                    yield f'event: question_starting\ndata:{json.dumps([{"id": node_id, "chunk": payload}])}\n\n'
                elif kind == "progress":
                    yield f'event: rewrite_progress\ndata:{json.dumps([{"id": node_id, "progress": payload}])}\n\n'

            # 落库保存：归一 markdown → HTML
            try:
                if full_text:
                    full_text = _normalize_content_to_html(full_text)
                    TaskCatalogueFull.objects.filter(id=node_id).update(content=full_text)
            except Exception as e:
                logger.error(f"[rewrite_content] 保存失败: {e}")
            yield f"event: full_complete\ndata: {json.dumps({'id': node_id, 'content': full_text})}\n\n"
        except Exception as e:
            logger.error(f"[rewrite_content] 改写失败: {e}", exc_info=True)
            yield f"event: error\ndata: {json.dumps({'message': f'改写失败: {str(e)}'})}\n\n"

    def _error_stream(self, message):
        def gen():
            yield f"event: error\ndata: {json.dumps({'message': message})}\n\n"
            yield "event: complete\ndata: {}\n\n"
        return gen()


class PauseWrite(View):
    """一键正文编写暂停:置暂停标记,SSE 主循环据此停止派发新节点。"""

    def post(self, request):
        try:
            body = json.loads(request.body) if request.body else {}
        except Exception:
            body = {}
        task_id = body.get('task_id')
        if not task_id:
            return JsonResponse({'code': 400, 'msg': '缺少 task_id'}, status=400)
        _mark_pause(task_id)
        return JsonResponse({'code': 2000, 'msg': '已发送暂停'})