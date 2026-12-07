"""标书字数预算：字数口径、页↔字换算。

全链路唯一的字数真值来源。纯函数、无 ORM 依赖、无副作用，可独立单测。

⚠️ 前端镜像：``web/src/utils/wordCount.ts`` 的 ``countWords()`` / ``wordsPerPage()``
   必须与本文件**逐条保持一致** —— 改这里就要同步改那里（反之亦然）。

================================ 字数计数口径 ================================
**规范定义，前端必须照抄这一节：**

- 汉字 ``[㐀-䶿一-鿿]``（CJK 统一表意文字 + 扩展 A）：**每个计 1**
- 中文标点 ``[、-〿！-～￠-￮]``（CJK 标点 U+3001-U+303F、全角形式 U+FF01-U+FF5E、
  全角货币 U+FFE0-U+FFEE）：**每个计 1**
  —— 注意 **排除 ``　``（U+3000 表意空格）**，下方正则的区间起点是 ``、``(U+3001)，
     天然把 U+3000 挡在计数范围外。
- 英文/数字串 ``[A-Za-z0-9]+``：**每整串计 1**（``ISO``、``9001``、``10kV`` 各算 1，
  而不是按字符数算）
- 其余一律不计：空白、英文字标点（``,`` ``.`` ``;`` 等）、markdown 结构符
  （``#`` ``*`` ``|`` ``>``）、HTML 标签

顺序：先 ``html.unescape()`` 解码实体，再剥 HTML 标签，最后按上述三类计数。

================================ 页→字 换算口径 ==============================
「页」的含义是「**能撑起 N 页篇幅的正文文字量**」—— 一页里如果有表格、流程图、
图片，纯文字自然就少。所以每页字数**随排版设置联动**，不是常数（旧代码里那个
写死的 660 已被本模块取代）。
"""
from __future__ import annotations

import html
import logging
import math
import re

logger = logging.getLogger(__name__)

# ---- 页 → 字 换算（随排版设置联动）----
BASE_WORDS_PER_PAGE = 720     # 基线：常规排版、无表格、无流程图时每页纯文字量
TABLE_FACTOR = {0: 1.00, 1: 0.75, 2: 0.55}   # bid_table: 无 / 适量 / 大量
FLOW_FACTOR = 0.90            # bid_flow == 1（有流程图）
LAYOUT_FACTOR = 0.85          # bid_layout == 1（图文并茂）
MIN_WORDS_PER_PAGE = 300      # 下限保护

# 汉字：中日韩统一表意文字（含扩展 A）
_CJK_RE = re.compile(r"[㐀-䶿一-鿿]")
# 中文标点：CJK 标点（U+3001 起，故天然排除 　 U+3000 表意空格）+ 全角形式 + 全角货币符号
_CJK_PUNCT_RE = re.compile(r"[、-〿！-～￠-￮]")
# 英文/数字串：整串计 1
_LATIN_RE = re.compile(r"[A-Za-z0-9]+")
# HTML 标签
_TAG_RE = re.compile(r"<[^>]+>")


def count_words(text: object) -> int:
    """统计字数：汉字 + 中文标点 + 英文单词（对齐 Word「字数」语义）。

    具体口径见模块 docstring 的「字数计数口径」一节 —— 那是规范定义，
    前端 ``wordCount.ts`` 必须照抄同一套规则。

    markdown 结构符（``#`` ``*`` ``|`` ``>``）既不属于 CJK 也不属于字母数字，
    天然落在计数范围外，无需显式剥离。

    参数声明为 ``object`` 而非 ``str`` 是刻意的：异常输入（``None`` / 非字符串 /
    空串）一律返回 0，不抛异常，调用方无需先做类型判断。
    """
    if not isinstance(text, str) or not text:
        return 0
    s = html.unescape(text)
    s = _TAG_RE.sub("", s)
    return (
        len(_CJK_RE.findall(s))
        + len(_CJK_PUNCT_RE.findall(s))
        + len(_LATIN_RE.findall(s))
    )


def words_per_page(bid_layout: int = 0, bid_table: int = 0, bid_flow: int = 0) -> int:
    """每页正文文字量（口径见模块 docstring 的「页→字 换算口径」）。

    三个设置来自 ``TaskBid``：``bid_layout``（0 常规 / 1 图文并茂）、
    ``bid_table``（0 无 / 1 适量 / 2 大量）、``bid_flow``（0 无 / 1 有）。

    结果按 ``int()`` **向下截断**取整，最后用 ``MIN_WORDS_PER_PAGE`` 兜底。
    未知的 ``bid_table`` 取值回退到「无表格」档。

    三个设置一律经 ``_to_int`` 归一：异常输入按 0 处理、**不抛异常**
    （与 ``count_words`` / ``pages_to_words`` 同一契约）。此前 ``bid_flow`` /
    ``bid_layout`` 是裸 ``int(...)``，``words_per_page(0, 0, "abc")`` 会抛
    ``ValueError``，与契约相悖。
    """
    factor = TABLE_FACTOR.get(_to_int(bid_table), TABLE_FACTOR[0])
    if _to_int(bid_flow) == 1:
        factor *= FLOW_FACTOR
    if _to_int(bid_layout) == 1:
        factor *= LAYOUT_FACTOR
    return max(MIN_WORDS_PER_PAGE, int(BASE_WORDS_PER_PAGE * factor))


def pages_to_words(
    pages: str | int | float | None,
    bid_layout: int = 0,
    bid_table: int = 0,
    bid_flow: int = 0,
) -> int:
    """目标页数 → 全书正文目标字数。``None`` / 负值 / 非法输入一律按 0 处理，不抛异常。"""
    if pages is None:
        return 0
    try:
        p = int(pages)
    except (TypeError, ValueError):
        return 0
    return max(0, p) * words_per_page(bid_layout, bid_table, bid_flow)


# ============================ 粒度推导与结构分配 ============================
# 目标字数定下来之后，往下分两步：
#   1. 粒度推导（plan_chapter_targets / target_leaves）—— 「一章该拆几个二级子项」，
#      由 TARGET_LEAF_WORDS 反推。这是给 LLM 查表用的，不是给它做除法用的。
#   2. 结构分配（allocate_by_structure）—— 预算**只跟叶子数走**，刻意不看
#      「撰写思路」文本长度（旧链路的长度加权会让啰嗦的章越写越多）。
#
# ⚠️ 上下限与推导的关系（别搞反）：
#   MIN_WORDS_PER_LEAF / MAX_WORDS_PER_LEAF 是**兜底保险丝**，不是粒度来源。
#   「单节 800~2500 字」这个期望跨度来自 TARGET_LEAF_WORDS=1600 的推导
#   （1.25×1600 = 2000、0.8×1600 = 1280 落在区间内），正常流程永远不该
#   碰到 800 / 10000 这两个端点 —— 碰到就说明上游给的章数或叶子数不合理。

# ---- 单节粒度 ----
TARGET_LEAF_WORDS = 1600      # 单节目标字数中值（期望跨度 800~2500）
LEAF_LOW_RATIO = 0.80         # 提示区间下界系数
LEAF_HIGH_RATIO = 1.25        # 提示区间上界系数
MIN_WORDS_PER_LEAF = 800      # 分配兜底下限（正常流程不应触发）
MAX_WORDS_PER_LEAF = 10000    # 分配兜底上限（同上）

# ---- 三级结构门槛 ----
# 单章预算 > 8000 字（≈ 每章叶子数 > 5，8000/1600=5）时仍保持两级会让一章挂
# 6+ 个并列二级子项，目录又扁又长、单节字数也压不进期望跨度。此时二级改为
# 「分组标题」、写作叶子下沉到三级（x.y.z）。目录 prompt 与单章重生成 prompt
# 共用本函数，保证两处口径一致。
THREE_LEVEL_MIN_LEAVES = 6    # 每章叶子数达到该值才建议三级结构

# ---- 其他 ----
GRANULARITY_RATIO_LOW = 0.5   # 目录校验通过区间下界
GRANULARITY_RATIO_HIGH = 2.0  # 目录校验通过区间上界
MAX_PRIMARY_CHAPTERS = 25     # 一级章节数异常保护阈值
RECONCILE_THRESHOLD = 0.10    # 对账触发阈值
RECONCILE_MAX_NODES = 5       # 对账单轮最多改写的节点数


def _to_int(value: object) -> int:
    """尽力转 int，失败返回 0（``None`` / 非数值字符串 / 任意不可转换对象）。"""
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return 0


def plan_chapter_targets(total_words: int) -> dict[int, int]:
    """返回完整对照表 ``{一级章节数 N1: 每章二级子项数}``，供 prompt 直接查表。

    模型做除法不可靠，但查表可靠 —— 所以这里把 ``N1 = 1..MAX_PRIMARY_CHAPTERS``
    全部算好，prompt 里直接给「一级 4 章 → 每章 3 个二级子项」这种行。

    每项 = ``max(1, round((total_words / N1) / TARGET_LEAF_WORDS))``：
    章越少、每章分到的字越多、就该有越多子项。``total_words <= 0`` 返回空表。
    """
    total = _to_int(total_words)
    if total <= 0:
        return {}
    table: dict[int, int] = {}
    for n1 in range(1, MAX_PRIMARY_CHAPTERS + 1):
        per_chapter = total / n1
        table[n1] = max(1, round(per_chapter / TARGET_LEAF_WORDS))
    return table


def target_leaves(total_words: int, chapter_count: int) -> int:
    """单章目标叶子数：``max(1, round((total / chapter_count) / TARGET_LEAF_WORDS))``。

    目录校验阶段（spec §4.3.3）用它算 ``target_leaves_i``，判断某章目录拆得过粗
    还是过细。任一参数非正 / 非数值时保守返回 ``1``（「这章至少得有一节」）。
    """
    total = _to_int(total_words)
    count = _to_int(chapter_count)
    if total <= 0 or count <= 0:
        return 1
    return max(1, round((total / count) / TARGET_LEAF_WORDS))


def plan_leaf_grouping(leaves: int) -> tuple[int, int] | None:
    """每章叶子数 → 三级结构分组建议 ``(二级分组数 G, 每组三级子项数 S)``。

    ``leaves`` 不足 ``THREE_LEVEL_MIN_LEAVES``（即单章预算 ≤8000 字）时返回
    ``None``：两级即可，二级子项本身就是写作叶子。

    ``G = max(2, round(√leaves))``、``S = ceil(leaves / G)``，保证 ``G×S ≥ leaves``
    （√ 让分组数与组内子项数大致均衡；G 至少为 2，单分组等于没分组）。
    输出是给 prompt 查表用的整数值，模型无需自己再做除法。
    """
    k = _to_int(leaves)
    if k < THREE_LEVEL_MIN_LEAVES:
        return None
    g = max(2, round(math.sqrt(k)))
    s = math.ceil(k / g)
    return (g, s)


def allocate_by_structure(total_words: int, chapter_leaf_counts: dict) -> dict:
    """纯结构分配：字数跟着结构走，不看撰写思路文本长度。

    ``chapter_leaf_counts``：``{章标识: 该章叶子数}``。叶子数 <= 0 或非数值
    （``None`` / ``"x"``）一律按 ``1`` 计 —— 该章无子项，章本身即叶子。

    对每个章标识返回 ``{'leaves': int, 'chapter_words': int, 'leaf_words': int}``：

    - ``chapter_words`` = ``int(total_words × L_i / ΣL)``（按叶子数占比切预算）
    - ``leaf_words``    = ``chapter_words // L_i``，再 clamp 到
      ``[MIN_WORDS_PER_LEAF, MAX_WORDS_PER_LEAF]``

    clamp 是兜底保险丝而非调节手段：``leaf_words`` 本身由 ``TARGET_LEAF_WORDS``
    的粒度推导保证落在期望跨度内，只有上游给出极端章数/叶子数时才会撞到端点。

    符号说明：``L_i`` 为第 i 章叶子数，``ΣL`` 为全书叶子总数。
    ``total_words <= 0`` 或输入为空字典时返回 ``{}``。
    """
    total = _to_int(total_words)
    if total <= 0 or not chapter_leaf_counts:
        return {}

    counts: dict = {}
    for key, raw in chapter_leaf_counts.items():
        counts[key] = max(1, _to_int(raw))
    total_leaves = sum(counts.values())
    if total_leaves <= 0:
        return {}

    result = {}
    for key, leaves in counts.items():
        chapter_words = int(total * leaves / total_leaves)
        raw_leaf_words = chapter_words // leaves
        leaf_words = max(MIN_WORDS_PER_LEAF, min(MAX_WORDS_PER_LEAF, raw_leaf_words))
        if leaf_words != raw_leaf_words:
            # 兜底保险触发：说明目录粒度校验没拦住，需要记日志暴露（spec §4.1）
            logger.warning(
                "[allocate_by_structure] 命中兜底 clamp：章 %s 原始叶片预算 %s → %s"
                "（总目标 %s，章数 %s，Σ叶 %s）",
                key, raw_leaf_words, leaf_words, total, len(counts), total_leaves)
        result[key] = {
            "leaves": leaves,
            "chapter_words": chapter_words,
            "leaf_words": leaf_words,
        }
    return result


def leaf_range(target: int) -> tuple[int, int]:
    """单节写作提示区间 ``(int(0.8t), int(1.25t))``；``t <= 0`` 或非数值返回 ``(0, 0)``。

    替代写作 prompt 里硬编码的 ``±50``。
    """
    t = _to_int(target)
    if t <= 0:
        return (0, 0)
    return (int(t * LEAF_LOW_RATIO), int(t * LEAF_HIGH_RATIO))
