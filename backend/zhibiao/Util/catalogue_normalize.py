"""
目录格式确定性规范化

技术/商务投标文件格式目录输出直接决定后续章节目录树
（TaskCatalogueSummary → TaskCatalogueFull），这里用确定性规则保证格式一致性，
不依赖 LLM 输出稳定性：

- normalize_catalogue: 把目录文本规整为严格"编号 + 空格 + 干净标题"格式；
  「（一）」式括号中文编号是**子级**信号，按上下文挂到最近一个非括号编号行下
  （如 一、+（一）→ 1 + 1.1）。此前一律拍平成平级阿拉伯数字，会把整份目录
  压成一层（task 204：技术标目录 18 个子项全部变成一级章节）
- has_numbering_regression: 检测顶层编号回跳（1,1,2,1,2…），供解析链路
  触发一次重生成兜底
- extract_first_level_outline: 确定性提取一级目录，失败返回 None 供调用方回退 LLM
"""
import logging
import re

logger = logging.getLogger(__name__)

# 数字编号行：可选 markdown # 前缀 + 数字（1 / 1.1 / 1.1.1）+ 可选分隔符 + 标题
_NUMBERED_RE = re.compile(r"^\s*(?:#{1,6}\s+)?(\d+(?:\.\d+){0,4})\s*[\.、．)）]?\s*(\S.*)$")

# markdown 装饰：行首 # 标题前缀，或首尾的 **加粗** / *斜体* / `代码` / __下划线__
# 模型常把一级标题写成 "**1. 项目概况**"，不剥离就会被编号正则漏掉，整行被丢弃
_MD_DECORATION_RE = re.compile(r"^\s*(?:#{1,6}\s+|[\*_`]{1,3}\s*)|\s*[\*_`]{1,3}\s*$")


def _strip_md_decoration(line: str) -> str:
    """剥离行首 # 前缀与首尾 markdown 强调标记，循环至稳定"""
    prev = None
    while prev != line:
        prev = line
        line = _MD_DECORATION_RE.sub("", line).strip()
    return line
# 中文一级编号行：一、 / 一. / 一 等（无括号——括号是子级信号，见 _CHINESE_SUB_NUM_RE）
_CHINESE_TOP_NUM_RE = re.compile(
    r"^\s*(?:#{1,6}\s+)?([一二三四五六七八九十]{1,4})[)）]?[、.．]?\s*(\S.*)$"
)

# 中文子级编号行：（一） / (一)。括号层级约定：子级挂最近一个非括号编号行。
# 不能与一级编号共用一条正则——都转成平级数字会把整份目录压成一层
# （task 204 实例：模型镜像招标文件「一、（一）」风格输出，normalize 后
# 18 个二级子项全部变成一级章节）。
_CHINESE_SUB_NUM_RE = re.compile(
    r"^\s*(?:#{1,6}\s+)?[（(]([一二三四五六七八九十]{1,4})[)）]?[、.．]?\s*(\S.*)$"
)

# 「第X章/节/部分/篇」式编号行（模型偶发输出，task 177 用「第一章」、task 178 用「第1章」）。
# 刻意不收「第X条」——那是合同条款行，绝不能在目录里变成章节编号。
_CHAPTER_NUM_RE = re.compile(
    r"^\s*(?:#{1,6}\s+)?第\s*(\d{1,3}|[一二三四五六七八九十]{1,4})\s*[章节部分篇]\s*[、.．:：]?\s*(\S.*)$"
)


def _chapter_num(raw: str) -> str:
    """「第X章」编号统一为阿拉伯数字：中文数字走 _cn_to_num，阿拉伯原样。"""
    return raw if raw.isdigit() else str(_cn_to_num(raw))

_CN_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}

# 标题尾部成对注释，如"（强制性提供）""【原件】""(含...)"
_TRAILING_ANNOTATION_RE = re.compile(r"\s*(?:[（(【\[][^）)】\]]*[）)】\]])+\s*$")

# 二级目录「分组X：xxx」前缀（prompt 用「分组」描述结构时 LLM 直接写进标题）。
# 确定性剥除，兜底 prompt 约束漏网：分组一：总体设计方案 → 总体设计方案。
_GROUP_PREFIX_RE = re.compile(
    r"^分组\s*[一二三四五六七八九十\d]+\s*[：:]\s*"
)


def _cn_to_num(cn: str) -> int:
    """中文数字转阿拉伯数字（支持常见 一~九十九 范围）"""
    total = 0
    section = 0
    for ch in cn:
        if ch == "十":
            if section == 0:
                section = 10
            else:
                section *= 10
            total += section
            section = 0
        elif ch in _CN_DIGITS:
            section = _CN_DIGITS[ch]
    total += section
    return total if total else 0


def _clean_title(title: str) -> str:
    """清理标题尾部注释与多余空白，剥除 LLM 生成的「分组X：」前缀"""
    t = _TRAILING_ANNOTATION_RE.sub("", title).strip()
    t = _GROUP_PREFIX_RE.sub("", t).strip()
    return t


def normalize_catalogue(text: str | None) -> str | None:
    """把目录文本规整为严格格式；无法解析为编号目录时原样返回（安全兜底）

    层级保留：「（一）」式括号编号视为子级，编号重写为
    「最近一个非括号编号行.N」（一、+（一）（二）→ 1 + 1.1 1.2）；
    连续多个括号行共享同一父级锚点，自身不更新锚点。
    开头就没有锚点时（目录以（一）起头）退化为平级数字，由
    has_numbering_regression 在调用方兜底。
    """
    if not text:
        return text
    items: list[tuple[str, str]] = []
    dropped: list[str] = []
    plain_num = ""  # 最近一个非括号编号行的编号，括号子级的父级锚点
    for raw in text.splitlines():
        line = _strip_md_decoration(raw)
        if not line:
            continue
        m = _NUMBERED_RE.match(line)
        if m:
            num = m.group(1)
            items.append((num, _clean_title(m.group(2))))
            plain_num = num
            continue
        m = _CHINESE_SUB_NUM_RE.match(line)
        if m:
            num = f"{plain_num}.{_cn_to_num(m.group(1))}" if plain_num else str(_cn_to_num(m.group(1)))
            items.append((num, _clean_title(m.group(2))))
            continue
        m = _CHINESE_TOP_NUM_RE.match(line)
        if m:
            num = str(_cn_to_num(m.group(1)))
            items.append((num, _clean_title(m.group(2))))
            plain_num = num
            continue
        m = _CHAPTER_NUM_RE.match(line)
        if m:
            num = _chapter_num(m.group(1))
            items.append((num, _clean_title(m.group(2))))
            plain_num = num
            continue
        dropped.append(line)
    if not items:
        return text
    if dropped:
        # 丢弃是刻意的（模型爱加"统计：xxx"等说明行），但必须留痕，
        # 否则像 "**1. 项目概况**" 这类被漏掉的标题会静默消失，目录整层缺失
        logger.warning("[normalize_catalogue] 丢弃 %d 行无法识别的目录行: %s",
                       len(dropped), dropped[:5])
    return "\n".join(f"{num} {title}" for num, title in items)


# 规范化输出里的顶层编号行（无点位的纯数字编号；1.1 等子级行带点位不匹配）
_TOP_LEVEL_NUM_RE = re.compile(r"^(\d+)\s+\S")


def has_numbering_regression(text: str | None) -> bool:
    """检查规范化目录的顶层编号是否回跳（1,1,2,1,2…），即疑似层级被压平。

    正常目录顶层编号严格递增。两种模型违规输出在 normalize 后都会表现为回跳：
    - 每章内部从 1 重新编号（1 项目理解 / 1 项目概况 / 2 设计依据 / 2 规划…）；
    - 「一、／（一）」被拍平成平级数字（已在 normalize 里修复，这里是最后防线，
      覆盖「目录以（一）起头无锚点」等残余形态）。
    下游 extract_first_level_outline / parse_outline_to_tree 只认编号点数，
    回跳目录会把全部子项拍成一级章节（task 204 实例），调用方应重生成兜底。
    """
    if not text:
        return False
    last_top = 0
    for line in text.splitlines():
        m = _TOP_LEVEL_NUM_RE.match(line.strip())
        if not m:
            continue
        n = int(m.group(1))
        if n <= last_top:
            return True
        last_top = n
    return False


def extract_first_level_outline(text: str | None) -> list[dict] | None:
    """
    确定性提取一级目录（只取单段编号行，跳过 1.1 等子项）

    Returns:
        [{"index": "1", "title": "..."}, ...] 或 None（无法识别为编号目录）
    """
    if not text or not text.strip():
        return None
    normalized = normalize_catalogue(text)
    outline: list[dict] = []
    for line in normalized.splitlines():
        m = re.match(r"^(\d+)\s+(\S.*)$", line)
        if m:
            outline.append({"index": m.group(1), "title": m.group(2).strip()})
    return outline or None


# 一级行：数字 + 空格/顿号 + 非空格（排除 1.1 这类子级行）
_FIRST_LEVEL_RE = re.compile(r"^\d+[、\s]\S")
_TITLE_STRIP_RE = re.compile(r"^\d+[、\s]\s*")


def extract_chapter_catalog(format_text: str | None, chapter_title: str) -> str:
    """从目录格式文本中按章节标题切片出该章节的子树文本（保持原始编号与层级）

    用于把解析产出的"目录格式"确定性拆成各章节的目录，替代 LLM 重复提取。

    Returns:
        章节子树文本；章节标题匹配不到时返回 ""。
    """
    if not format_text or not chapter_title:
        return ""
    lines = [line.rstrip() for line in format_text.splitlines() if line.strip()]
    first_level_idx = [
        i for i, line in enumerate(lines) if _FIRST_LEVEL_RE.match(line.strip())
    ]
    for n, line_idx in enumerate(first_level_idx):
        title = _TITLE_STRIP_RE.sub("", lines[line_idx].strip())
        if title == chapter_title:
            end = first_level_idx[n + 1] if n + 1 < len(first_level_idx) else len(lines)
            return "\n".join(lines[line_idx:end])
    return ""
