"""
正文内容收集与清洗

解决 copilot agent 多轮写作时正文混入无关叙述性内容的问题：

1. ChapterContentCollector：按"最后一次工具调用"切分正文边界。
   agent 在调用工具前常会先发叙述性消息（"好的，我先查询招标文件…"），
   这些消息不是正文。规则：每次 tool.execution_start 时，此前积累的文本一律视为
   叙述丢弃，只保留最后一次工具调用之后产生的 assistant 消息作为正文；
   若该段为空（异常时序等），回退到全部积累文本，避免内容丢失。

2. sanitize_chapter_content：对最终正文做首尾元话语清洗
   （开场白、字数统计、写作过程说明、"如需调整请告知"等）。
   保守匹配：只扫描首尾各若干非空行，且绝不剔除表格行、图片行、
   代码块、图/表标题等结构性内容，避免误伤正文。
"""

import re

from application.util.call_llms import ThinkFilter


class ChapterContentCollector:
    """按轮次收集 assistant.message，过滤工具调用前的叙述性消息。

    用法：
        collector = ChapterContentCollector()
        # tool.execution_start 事件：
        collector.notify_tool_start()
        # assistant.message 事件：
        display_text = collector.feed_message(raw_content)  # 返回可流式展示的增量
        # 会话结束：
        content = collector.final_content()
    """

    def __init__(self) -> None:
        self._think = ThinkFilter()
        self._segment: list[str] = []  # 自上次工具调用以来积累的文本（候选正文）
        self._all: list[str] = []      # 全部文本（候选正文为空时回退用）
        self.saw_message = False       # 是否收到过有效 assistant.message（诊断用）

    def feed_message(self, raw: str) -> str:
        """喂入一条 assistant.message 原文，返回过滤 think 后可展示的增量文本。"""
        text = self._think.feed(raw or "")
        if text and text.strip() and text.strip().lower() != "undefined":
            self.saw_message = True
            self._segment.append(text)
            self._all.append(text)
            return text
        return ""

    def notify_tool_start(self) -> None:
        """工具调用开始：此前积累的文本必为"我先查询…"等叙述，从候选正文中丢弃。"""
        self._segment = []

    def final_content(self) -> str:
        """返回最终正文：最后一次工具调用之后的文本；为空时回退全部积累文本。"""
        tail = self._think.flush()
        content = "".join(self._segment) + tail
        if not content.strip():
            content = "".join(self._all) + tail
        return content


# ── 首尾元话语清洗 ─────────────────────────────────────────────

# 开头元话语：叙述写作过程/引出正文的句子（仅在开头前几条非空行内匹配）
_LEADING_META_PATTERNS = [
    re.compile(r"^(好的|好[，,]|没问题|当然可以|收到)[，,。！!]"),
    re.compile(r"^(以下|下面)(是|为)?\s*[「『【]?[^\n]{0,30}[」』】]?\s*(章节)?的?"
               r"(正文|完整内容|内容|撰写内容|章节内容|写作内容)\s*(如下|[:：])?\s*$"),
    re.compile(r"^根据(招标文件|上述|以上|招标)(的?要求|文件|解析)?[^\n]{0,20}"
               r"(编制|撰写|编写|整理|生成)[^\n]{0,10}(如下|[:：])?\s*$"),
    re.compile(r"^根据[^，。\n]{0,15}[，,]\s*(现?(输出|编制|撰写|生成|整理)|以下是?|以下为)"),
    re.compile(r"^(现)?(输出|给出|提供|以下是?)\s*[「『【『]?[^」』】』]{0,30}[」』】』]?\s*(章节)?(的?正文|的?完整内容|内容)"),
    re.compile(r"^[「『【][^」』】]{0,40}[」』】]\s*(章节)?(正文|完整内容|内容)\s*[:：]?\s*$"),
    re.compile(r"^(我|下面我)(将|先|现在)?(开始)?(为?您)?(查询|检索|撰写|编写|整理|生成)"),
    re.compile(r"^(下面|接下来)(开始|将)?(为?您)?(撰写|编写|整理|生成|介绍|呈现)"),
    re.compile(r"^已(完成|为您)[^\n]{0,10}(章节|编写|撰写|生成|整理|输出)"),
    re.compile(r"^已(根据|按照)(以上|上述|招标文件|写作要点|招标要求)"),
    re.compile(r"^(结合|基于)(以上|上述|招标文件|已获取|查询|检索)到的?(信息|资料|数据|要求)?"
               r"[^\n]{0,15}(如下|[:：])?\s*$"),
    re.compile(r"^#+\s*(章节)?正文\s*$"),
    re.compile(r"^\*{0,2}正文(内容)?\*{0,2}\s*[:：]?\s*$"),
]

# 结尾元话语：总结写作过程/字数统计/邀功提示（仅在结尾前几条非空行内匹配）
_TRAILING_META_PATTERNS = [
    re.compile(r"字数"),
    re.compile(r"^(以上|上述)(内容|所述)?(为|即)?(本|该)?章节"),
    re.compile(r"本章节(的?内容)?(已)?(编写|撰写|生成|完成)"),
    re.compile(r"(如需|若需|如有需要|如果需要)[^\n]{0,15}(调整|修改|补充|完善|告知|联系|告诉我)"),
    re.compile(r"^希望(以上|本|此)[^\n]{0,20}(要求|帮助|参考|需求)"),
    re.compile(r"^(注|说明|备注)[:：]?\s*以上内容"),
    re.compile(r"^\*{0,2}(说明|备注|注)\*{0,2}\s*[:：]"),
]

# 绝不剔除的结构性行：表格行、图片、代码块围栏、图/表标题、图库占位符
_STRUCTURAL_LINE = re.compile(r"^\s*(\||!|```|图[:：]|表[:：]|\[图[:：])")

# 首尾各扫描的非空行数上限
_SCAN_LIMIT = 6


def _strip_meta_edge(lines: list[str], patterns, from_head: bool) -> list[str]:
    """剔除首/尾部的元话语行。只扫描前/后 _SCAN_LIMIT 个非空行，遇到正常行即停。"""
    rng = range(len(lines)) if from_head else range(len(lines) - 1, -1, -1)
    scanned = 0
    cut = 0 if from_head else len(lines)
    for i in rng:
        line = lines[i].strip()
        if not line:
            # 空行：首部直接随清洗丢弃；尾部直接随清洗丢弃
            if from_head:
                cut = i + 1
            else:
                cut = i
            continue
        scanned += 1
        if scanned > _SCAN_LIMIT:
            break
        if _STRUCTURAL_LINE.match(line):
            break
        if any(p.search(line) for p in patterns):
            if from_head:
                cut = i + 1
            else:
                cut = i
            continue
        break
    return lines[cut:] if from_head else lines[:cut]


def _sanitize(text: str, leading_patterns, trailing_patterns) -> str:
    if not text or not text.strip():
        return text
    lines = text.split("\n")
    lines = _strip_meta_edge(lines, leading_patterns, from_head=True)
    lines = _strip_meta_edge(lines, trailing_patterns, from_head=False)
    cleaned = "\n".join(lines).strip()
    return cleaned if cleaned else text


def sanitize_chapter_content(text: str) -> str:
    """清洗章节正文首尾的元话语（开场白、字数统计、写作过程说明等）。

    保守策略：只处理首尾各 _SCAN_LIMIT 个非空行；结构性行（表格/图片/代码块/
    图表标题）绝不剔除；清洗后为空则返回原文，避免误删导致内容丢失。
    """
    return _sanitize(text, _LEADING_META_PATTERNS, _TRAILING_META_PATTERNS)


# ── 解析结果专用元话语清洗 ─────────────────────────────────────

# 解析结果开头常见的引出句（"以下是解析结果""根据招标文件提取如下"等）
_LEADING_RESULT_PATTERNS = _LEADING_META_PATTERNS + [
    re.compile(r"^(以下|下面)(是|为)?\s*[「『【]?[^\n]{0,30}[」』】]?\s*(解析|提取|分析)?"
               r"(结果|内容|信息|摘要|清单|条款)\s*(如下|[:：])?\s*$"),
    re.compile(r"^根据(招标文件|以上|上述|检索|查询)[^\n]{0,20}(解析|提取|分析|整理)(结果|内容|信息)?"
               r"[^\n]{0,10}(如下|[:：])?\s*$"),
    re.compile(r"^(经|经过)[^\n]{0,15}(分析|检索|查阅|解析)[，,]?\s*(现将?|以下是?)"),
    re.compile(r"^#+\s*(解析结果|解析内容|提取结果)\s*$"),
    re.compile(r"^\*{0,2}(解析结果|解析内容|提取结果)\*{0,2}\s*[:：]?\s*$"),
]

# 解析结果结尾常见的总结句（"以上就是全部解析内容""请核对以上信息"等）
_TRAILING_RESULT_PATTERNS = _TRAILING_META_PATTERNS + [
    re.compile(r"^(以上|上述|综上)(所述)?(为|即是?|是)?(本|该)?(项目|招标文件)?"
               r"[^\n]{0,10}(解析|提取|分析|整理)(结果|内容|信息)?"),
    re.compile(r"^(请|如有)[^\n]{0,10}(核对|查证|疑问|需要|补充)"),
    re.compile(r"^(注|说明|备注)[:：]?\s*(以上|上述|解析)"),
]


def sanitize_parse_result(text: str) -> str:
    """清洗招标文件解析结果首尾的元话语（引出句、总结句、自检说明等）。

    与 sanitize_chapter_content 同一套保守策略，仅匹配面向解析结果的措辞。
    """
    return _sanitize(text, _LEADING_RESULT_PATTERNS, _TRAILING_RESULT_PATTERNS)