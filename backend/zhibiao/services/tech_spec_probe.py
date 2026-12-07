"""招标文件「技术规范实质内容」确定性探测。

纯规则，无需 LLM。用于判断合并后的招标文件 markdown 里是否真的有技术规范内容
（技术规范书/技术规格书一类），还是只有一句指向缺失附件的指路文字。

背景：技术规范书常以附件形式附在招标文件之外，未随招标文件一起上传。此时
`技术投标文件格式` 维度检索不到任何技术内容，却仍被要求输出目录，模型会退回到
用「评标办法评分表」「投标文件格式章」凑数，产出一份看起来正常实则张冠李戴的目录。
本模块负责确定性识别这种情况，供调用方在结果上打可见缺料标记。

判定规则（已用真实语料校准，对 4 份真实招标文件零误报）：
    技术章节标题行的正文里出现附件指针短语，且该正文极短（<800 字），
    并且全文任何一处都没有载有实质内容（>=800 字）的技术章节。
刻意不做「章节正文为空」判定——真实招标文件里存在正文为空的技术章节标题
（如合同条款的「第二条 质量标准与技术要求」），单凭正文为空会误报。
"""
import logging
import os
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# 技术章节标题：命中即视为「本应承载技术规范内容」的章节
_TECH_HEADING_RE = re.compile(r"技术规范书?|技术规格书?|货物需求|采购需求|供货要求|招标内容|采购内容")

# 附件指针短语：正文本身不载内容，只是指向别处
_POINTER_PHRASES: tuple[str, ...] = (
    "详见附件", "见附件", "详见附图", "详见图纸", "详见招标文件",
    "详见技术规范书", "见技术规范书", "另行提供", "另册", "另附",
    "附后", "以附件为准",
)

_HEADING_MAX_CHARS = 60   # 标题行长度上限
# 章节正文非空白字符数上限（超过即认为该技术章节载有实质内容）。
# 取值依据（真实语料实测）：缺料案例的技术章节正文仅 170 字；真实招标文件的技术章节
# 正文分别为 1257 / 5374 / 21008 字。800 落在 [170, 1257] 区间靠真实一侧，宁可漏报不误报。
_BODY_MAX_CHARS = 800
_BODY_SCAN_CHARS = 8000   # 统计上限，避免超长章节无谓遍历

# markdown 标题行（# 开头）
_MD_HEADING_RE = re.compile(r"^\s*#{1,6}\s+\S")

# 标题行的 markdown 装饰（行首 # 与加粗标记），用于生成给人看的提示文案
_HEADING_DECORATION_RE = re.compile(r"^\s*(?:#{1,6}\s+|[\*_`]{1,3}\s*)|[\*_`]{1,3}\s*$")

_NOTICE_MAX_CHAPTER_CHARS = 20

_NON_WORD_RE = re.compile(r"[\s\W_]+")

_NOTICE_TEMPLATE = (
    "【技术规范缺失：招标文件正文的「{chapter}」等章节仅为附件指引，"
    "未包含技术规格/技术参数等实质内容；下方目录为通用框架，仅供参考】"
)
_NOTICE_NO_CHAPTER = (
    "【技术规范缺失：招标文件中未检索到技术规格/技术参数等实质技术内容；"
    "下方目录为通用框架，仅供参考】"
)


@dataclass(frozen=True)
class TechSpecProbe:
    """技术规范实质内容探测结果。"""

    present: bool                              # True=有实质技术内容，调用方不应标注
    stub_chapters: tuple[str, ...] = ()        # 疑似「仅为附件指引」的技术章节标题
    reason: str = ""                           # present=False 时的中文原因，便于排查


def _normalize_chars(text: str) -> str:
    """去掉空白与标点，只保留字词（Python 的 \\w 保留中日韩字符）"""
    return _NON_WORD_RE.sub("", text)


def _is_tech_heading(raw: str) -> bool:
    """该行是否为「技术章节标题」。

    必须是真正的标题：markdown 标题行（`# `开头）或整行加粗（`**…**`）。
    仅靠关键词匹配会把正文里的句子也算进来——例如废标条款里的
    「（6）明显不符合技术规范、技术标准的要求的；」，这类句子一旦被当成章节标题，
    其「正文」会一路取到下一个 `#` 标题，长度虚高，把 has_substantial 误判为真。
    """
    s = raw.strip()
    if not s or len(s) > _HEADING_MAX_CHARS:
        return False
    if not _TECH_HEADING_RE.search(s):
        return False
    return bool(_MD_HEADING_RE.match(raw)) or (s.startswith("**") and s.endswith("**"))


def _section_body(lines: list[str], start: int) -> str:
    """取第 start 行（技术章节标题）之后的章节正文，直到下一个 markdown 标题行为止。

    只以 `# ` 开头的标题行作为边界：文档里的加粗小标题（如 `**二、技术规范及图纸**`）
    是章节内部结构，不应截断正文，否则会漏掉紧随其后的附件指针。

    对完全没有 `#` 结构的文档，正文会一路取到文末，从而偏保守地判为「有实质内容」，
    方向上是安全的（宁可漏报不误报）。
    """
    buf: list[str] = []
    total = 0
    for j in range(start + 1, len(lines)):
        if _MD_HEADING_RE.match(lines[j]):
            break
        buf.append(lines[j])
        total += len(_normalize_chars(lines[j]))
        if total >= _BODY_SCAN_CHARS:
            break
    return "\n".join(buf)


def probe_tech_spec(md_text: str | None) -> TechSpecProbe:
    """对合并后的招标文件 markdown 做技术规范实质内容探测（纯函数，无 IO）。

    文本为空或无法判定时一律返回 present=True，避免调用方对无信息的情况误标注。
    """
    if not md_text or not md_text.strip():
        return TechSpecProbe(present=True)

    lines = md_text.splitlines()
    stubs: list[str] = []
    has_substantial = False

    for i, raw in enumerate(lines):
        if not _is_tech_heading(raw):
            continue
        title = raw.strip()

        body = _section_body(lines, i)
        if len(_normalize_chars(body)) >= _BODY_MAX_CHARS:
            # 本技术章节自身载有实质内容
            has_substantial = True
            continue
        if any(phrase in body for phrase in _POINTER_PHRASES):
            stubs.append(title)

    # 只要文档任何一处存在有实质内容的技术章节，就不判缺料。
    # 覆盖「附件作为独立文件一并合并进来」的情形：正文里那个技术章节依旧只有指路文字，
    # 但技术规范书本身在另一段合并内容里，此时误报会非常刺眼。
    if has_substantial or not stubs:
        return TechSpecProbe(present=True)

    return TechSpecProbe(
        present=False,
        stub_chapters=tuple(stubs),
        reason="技术规范章节正文仅为附件指引，无实质技术内容",
    )


def probe_tech_spec_file(md_file_path: str | None) -> TechSpecProbe | None:
    """读取 markdown 文件后探测。

    文件不存在 / 不可读 / 路径为空时返回 None（调用方据此不做任何标注），不抛异常。
    """
    if not md_file_path:
        return None
    path = os.path.abspath(md_file_path)
    if not os.path.isfile(path):
        logger.warning("[tech_spec_probe] 文件不存在，跳过探测: %s", path)
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return probe_tech_spec(f.read())
    except OSError as e:
        logger.warning("[tech_spec_probe] 读取失败，跳过探测: %s (%s)", path, e)
        return None


def build_missing_tech_spec_notice(probe: TechSpecProbe) -> str:
    """生成缺料提示（单行、不以数字开头，避免被目录解析当成章节）。"""
    if probe.present:
        return ""
    if probe.stub_chapters:
        # 去掉 markdown 装饰（stub_chapters 存的是原始标题行，可能是 "# 第五章 …"）
        chapter = _HEADING_DECORATION_RE.sub("", probe.stub_chapters[0])[:_NOTICE_MAX_CHAPTER_CHARS]
        return _NOTICE_TEMPLATE.format(chapter=chapter)
    return _NOTICE_NO_CHAPTER


def annotated_catalogue(content: str, md_file_path: str | None) -> str:
    """把缺料提示前置到**已规范化**的目录文本。

    必须在 normalize_catalogue 之后调用：normalize_catalogue 会丢弃所有非编号行，
    提前拼接会被静默删掉。提示行本身不含数字编号，不会被目录解析当成章节。
    """
    if not content or not content.strip():
        return content
    probe = probe_tech_spec_file(md_file_path)
    if probe is None or probe.present:
        return content
    notice = build_missing_tech_spec_notice(probe)
    if not notice:
        return content
    logger.warning("[tech_spec_probe] 技术规范内容缺失，已标注: %s", probe.reason)
    return f"{notice}\n\n{content}"
