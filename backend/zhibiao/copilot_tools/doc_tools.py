"""
招标文件解析智能体文档工具

解析智能体通过这组工具按需查阅已转换的 markdown 招标文件，避免把全文塞进提示词，
从而提升长文档的解析速度与准确率。工具通过 create_doc_tools(md_file_path) 工厂创建，
每个工具都绑定到具体文档，行号从 1 开始。

工具列表:
- get_document_overview: 文档规模概览 + 开头若干非空行
- get_document_headings: 启发式提取标题行（markdown # / 编号行 / 短标题行），目录问题的关键依据
- search_document: 关键词检索，返回带行号的匹配行
- read_document_lines: 按行读取指定范围
"""
import logging
import os
import re

from pydantic import BaseModel, Field

from copilot.tools import Tool, ToolResult, define_tool

logger = logging.getLogger(__name__)

# 单次 read_document_lines 的输出上限
MAX_READ_LINES = 300
MAX_READ_CHARS = 15000
# 标题行长度启发式上限
HEADING_MAX_CHARS = 60
# 概览返回的非空行数
OVERVIEW_LINES = 40
# search_document 返回的匹配行上下各保留多少行上下文（减少后续 read_document_lines 调用）
SEARCH_CONTEXT_LINES = 5


class _DocStore:
    """按路径持有行列表的内存缓存（首次读取后复用，避免每次工具调用都读盘）"""

    def __init__(self, path: str) -> None:
        self.path = path
        self._lines: list[str] | None = None

    @property
    def missing(self) -> bool:
        return not os.path.exists(self.path)

    @property
    def lines(self) -> list[str]:
        if self._lines is None:
            if self.missing:
                self._lines = []
            else:
                with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                    self._lines = f.read().splitlines()
        return self._lines

    def format_range(self, start: int, end: int) -> str:
        """把 [start, end]（1-based 闭区间）行格式化为 [行号] 内容"""
        lines = self.lines
        if not lines:
            return ""
        start = max(1, min(start, len(lines)))
        end = max(start, min(end, len(lines)))
        return "\n".join(f"[{i}] {lines[i - 1]}" for i in range(start, end + 1))


# ── 参数模型 ──────────────────────────────────────────────────


class GetDocumentOverviewParams(BaseModel):
    pass


class GetDocumentHeadingsParams(BaseModel):
    limit: int = Field(default=200, ge=1, le=500, description="最多返回的标题条数")


class SearchDocumentParams(BaseModel):
    keywords: list[str] = Field(
        description="要检索的关键词列表，如['项目名称','招标单位','项目编号']；一次传多个关键词可减少工具调用次数"
    )
    max_results: int = Field(default=15, ge=1, le=100, description="每个关键词最多返回的匹配块数（含上下文）")


class ReadDocumentLinesParams(BaseModel):
    start_line: int = Field(ge=1, description="起始行号（从1开始，含）")
    end_line: int = Field(ge=1, description="结束行号（含）")


# ── 工具实现 ──────────────────────────────────────────────────


def _missing_result(path: str = "") -> ToolResult:
    if path:
        logger.warning(f"[doc_tools] 文档文件不存在: {path}")
    return ToolResult(
        text_result_for_llm="文档文件不存在或已被清理，请告知用户重新上传文件",
        result_type="failure",
    )


def _handle_overview(store: _DocStore, params: GetDocumentOverviewParams) -> ToolResult:
    if store.missing:
        return _missing_result(store.path)
    lines = store.lines
    if not lines:
        return ToolResult(text_result_for_llm="文档内容为空", result_type="failure")
    total_chars = sum(len(l) for l in lines)
    head_lines = []
    count = 0
    for i, line in enumerate(lines, 1):
        if line.strip():
            head_lines.append(f"[{i}] {line}")
            count += 1
            if count >= OVERVIEW_LINES:
                break
    head_str = "\n".join(head_lines)
    return ToolResult(
        text_result_for_llm=(
            f"文档共 {len(lines)} 行，约 {total_chars} 字符。\n"
            f"开头内容预览（前 {count} 个非空行）：\n{head_str}"
        ),
        result_type="success",
    )


_NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+){0,4}\s*[、．.\s]+\S")
_ENDING_PUNCT = ("。", "；", "，", "：", ",", ";", ":", "|")
_SPECIAL_START = ("!", "[", "]", "(", ")", "*", "`", "~", "|", ">")


def _is_heading(line: str) -> bool:
    """启发式判断一行是否为标题"""
    s = line.strip()
    if not s or len(s) > HEADING_MAX_CHARS:
        return False
    # markdown 标题
    if s.startswith("#"):
        return True
    # 编号行标题，如 "1.1 投标人须知"
    if _NUMBERED_HEADING_RE.match(s):
        return True
    # 短标题行：不以句末标点结尾、不以特殊符号开头
    if s.endswith(_ENDING_PUNCT):
        return False
    if s[0] in _SPECIAL_START:
        return False
    return True


def _handle_headings(store: _DocStore, params: GetDocumentHeadingsParams) -> ToolResult:
    if store.missing:
        return _missing_result(store.path)
    lines = store.lines
    if not lines:
        return ToolResult(text_result_for_llm="文档内容为空", result_type="failure")
    headings = []
    seen = set()
    for i, line in enumerate(lines, 1):
        if not _is_heading(line):
            continue
        key = line.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        headings.append((i, line.strip()))
        if len(headings) >= params.limit:
            break
    if not headings:
        return ToolResult(text_result_for_llm="未识别到明显的标题行", result_type="success")
    body = "\n".join(f"[{i}] {h}" for i, h in headings)
    return ToolResult(
        text_result_for_llm=f"识别到 {len(headings)} 个标题行（按出现顺序）：\n{body}",
        result_type="success",
    )


def _handle_search(store: _DocStore, params: SearchDocumentParams) -> ToolResult:
    if store.missing:
        return _missing_result(store.path)
    keywords = [k.strip() for k in (params.keywords or []) if k and k.strip()]
    if not keywords:
        return ToolResult(text_result_for_llm="关键词不能为空", result_type="failure")
    lines = store.lines
    total = len(lines)

    # 收集每个关键词的匹配行号（去重，保留首次命中的关键词）
    seen_lines: dict[int, tuple[str, str]] = {}  # line_num -> (keyword, line)
    for keyword in keywords:
        low = keyword.lower()
        for i, line in enumerate(lines, 1):
            if i in seen_lines:
                continue
            if low in line.lower():
                seen_lines[i] = (keyword, line)

    if not seen_lines:
        return ToolResult(
            text_result_for_llm=(
                f"未检索到包含关键词 {keywords} 的内容。可尝试同义词、缩短关键词或查看文档目录定位"
            ),
            result_type="success",
        )

    # 按行号排序，每个关键词取前 max_results 个匹配块，附带上下文
    from collections import defaultdict
    by_keyword: dict[str, list[int]] = defaultdict(list)
    for i, (keyword, _) in sorted(seen_lines.items()):
        if len(by_keyword[keyword]) < params.max_results:
            by_keyword[keyword].append(i)

    blocks: list[str] = []
    rendered_ranges: set[tuple[int, int]] = set()
    for keyword in keywords:
        line_nums = by_keyword.get(keyword, [])
        if not line_nums:
            continue
        blocks.append(f"【关键词: {keyword}】（{len(line_nums)}处）")
        for i in line_nums:
            ctx_start = max(1, i - SEARCH_CONTEXT_LINES)
            ctx_end = min(total, i + SEARCH_CONTEXT_LINES)
            # 合并重叠的上下文区间，避免重复输出
            if any(rs <= ctx_start and ctx_end <= re for rs, re in rendered_ranges):
                continue
            # 扩展已渲染区间
            rendered_ranges = {
                (rs, re) for rs, re in rendered_ranges
                if not (ctx_start <= rs <= ctx_end or ctx_start <= re <= ctx_end)
            } | {(ctx_start, ctx_end)}
            block = store.format_range(ctx_start, ctx_end)
            blocks.append(f"~第{ctx_start}-{ctx_end}行（命中第{i}行）~\n{block}")

    body = "\n\n".join(blocks)
    total_hits = sum(len(v) for v in by_keyword.values())
    return ToolResult(
        text_result_for_llm=f"检索到 {total_hits} 处匹配（含上下文）：\n{body}",
        result_type="success",
    )


def _handle_read(store: _DocStore, params: ReadDocumentLinesParams) -> ToolResult:
    if store.missing:
        return _missing_result(store.path)
    lines = store.lines
    total = len(lines)
    if params.start_line > total:
        return ToolResult(
            text_result_for_llm=f"起始行号 {params.start_line} 超出文档总行数 {total}",
            result_type="failure",
        )
    start = params.start_line
    end = params.end_line
    truncated = False
    if end - start + 1 > MAX_READ_LINES:
        end = start + MAX_READ_LINES - 1
        truncated = True
    body = store.format_range(start, end)
    if len(body) > MAX_READ_CHARS:
        body = body[:MAX_READ_CHARS]
        body = body.rsplit("\n", 1)[0]
        truncated = True
    note = "（内容过长已截断）" if truncated else ""
    return ToolResult(
        text_result_for_llm=f"第 {start}-{end} 行（文档共 {total} 行）：\n{body}{note}",
        result_type="success",
    )


# ── 预提取（注入 prompt，省去工具调用） ──────────────────────────


def extract_document_structure(md_file_path: str, heading_limit: int = 200) -> str:
    """预提取文档结构（概览 + 目录），供注入 system prompt，省去 overview/headings 工具调用。

    返回多行文本：总行数/字数 + 带行号的标题列表。文件不存在时返回空字符串。
    """
    store = _DocStore(os.path.abspath(md_file_path))
    if store.missing:
        return ""
    lines = store.lines
    if not lines:
        return "文档内容为空"
    total_chars = sum(len(l) for l in lines)

    # 概览：开头若干非空行
    head_lines: list[str] = []
    count = 0
    for i, line in enumerate(lines, 1):
        if line.strip():
            head_lines.append(f"[{i}] {line}")
            count += 1
            if count >= OVERVIEW_LINES:
                break

    # 目录：标题行
    headings: list[tuple[int, str]] = []
    seen: set[str] = set()
    for i, line in enumerate(lines, 1):
        if not _is_heading(line):
            continue
        key = line.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        headings.append((i, line.strip()))
        if len(headings) >= heading_limit:
            break

    parts = [f"文档共 {len(lines)} 行，约 {total_chars} 字符。"]
    if headings:
        parts.append(f"\n目录结构（前 {len(headings)} 个标题，行号可用于 read_document_lines 定位）：")
        parts.extend(f"[{i}] {h}" for i, h in headings)
    return "\n".join(parts)


# ── 工厂 ──────────────────────────────────────────────────────


def create_doc_tools(md_file_path: str) -> list[Tool]:
    """创建绑定到指定 md 文件的文档查阅工具"""
    # 转绝对路径，避免运行时 cwd 变化导致相对路径解析失败（表现为"找不到招标文件"）
    store = _DocStore(os.path.abspath(md_file_path))

    @define_tool(
        description=(
            "获取招标文件 markdown 的整体概览：总行数、总字数，以及开头若干非空行，"
            "用于快速了解文档规模与结构"
        ),
        skip_permission=True,
        defer="never",
    )
    def get_document_overview(params: GetDocumentOverviewParams) -> ToolResult:
        return _handle_overview(store, params)

    @define_tool(
        description=(
            "提取招标文件的标题行（markdown # 标题、编号标题如'1.1 投标人须知'、短标题行），"
            "带行号返回。用于定位章节结构、生成技术/商务标目录"
        ),
        skip_permission=True,
        defer="never",
    )
    def get_document_headings(params: GetDocumentHeadingsParams) -> ToolResult:
        return _handle_headings(store, params)

    @define_tool(
        description=(
            "在招标文件中按关键词检索，返回匹配行及其上下文（前后各5行），"
            "一次可传多个关键词。用于定位具体条款、名称、要求等内容，"
            "返回的上下文通常已足够作答，无需再调 read_document_lines"
        ),
        skip_permission=True,
        defer="never",
    )
    def search_document(params: SearchDocumentParams) -> ToolResult:
        return _handle_search(store, params)

    @define_tool(
        description=(
            "按行号读取招标文件指定范围的内容（单次最多300行）。"
            "行号可从 get_document_overview / get_document_headings / search_document 的返回结果中获取"
        ),
        skip_permission=True,
        defer="never",
    )
    def read_document_lines(params: ReadDocumentLinesParams) -> ToolResult:
        return _handle_read(store, params)

    return [get_document_overview, get_document_headings, search_document, read_document_lines]
