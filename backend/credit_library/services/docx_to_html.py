# backend/credit_library/services/docx_to_html.py
"""docx→HTML 转换、HTML↔Markdown 互转、HTML 探测。

商务标模板 P0:用 mammoth 把 docx 转成语义 HTML(保留表格/合并/加粗/下划线),
替代 markitdown 的有损 markdown 文本提取。HTML↔md 互转供 insert_to_catalog
接缝与存量迁移使用。
"""
import logging
import os
import re

import mammoth
import pypandoc

logger = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<(?:p|h[1-6]|table|tr|td|th|ul|ol|li|div|span|strong|em|u)\b", re.IGNORECASE)


def looks_like_html(content: str | None) -> bool:
    """粗判 content 是否为 HTML:命中常见块/行内标签即视为 HTML。

    用于 insert_to_catalog 接缝(HTML→md)与存量迁移(跳过已是 HTML 的行)。
    纯 markdown(含偶发 ```<table>```)按 HTML 处理可接受——pypandoc 能吃混合输入。
    """
    if not content:
        return False
    return bool(_HTML_TAG_RE.search(content))


def _ensure_docx(file_path: str) -> str:
    """.doc 先转 .docx;mammoth 只读 .docx。返回可喂给 mammoth 的 .docx 路径。

    委托统一解析服务（并发限流/错误语义一致）；.doc 在源文件同目录生成
    <name>.docx 兄弟文件，调用方按既有约定清理。
    """
    from application.util.document_parsing import ensure_docx
    return ensure_docx(file_path)


def convert_docx_to_html(file_path: str) -> str:
    """docx→语义 HTML。.doc 先经 LibreOffice 转 .docx。失败抛异常。"""
    docx_path = _ensure_docx(file_path)
    with open(docx_path, "rb") as f:
        # mammoth 默认不映射下划线(<u>),会丢失下划线格式——与"保真"目标冲突。
        # 显式 style_map 把下划线 run 映射到 <u>。bold→<strong>、italic→<em>、
        # 表格/合并(rowspan)由 mammoth 默认处理。
        result = mammoth.convert_to_html(f, style_map="u => u")
    # mammoth.messages 含转换告警(如不支持的结构),记日志不阻断
    for m in result.messages:
        logger.info("mammoth 转换告警 %s: %s", m.type, m.message)
    return result.value


def convert_docx_to_text(file_path: str) -> str:
    """docx→纯文本(mammoth extract_raw_text)。供 LLM 取模板名/描述,避免 HTML 标签噪声。"""
    docx_path = _ensure_docx(file_path)
    with open(docx_path, "rb") as f:
        result = mammoth.extract_raw_text(f)
    return result.value


# 裸 URL 预处理：中文全角括号紧贴 URL 时（如"网站（http://example.com）列入"），
# pypandoc 会把括号及后面文字吞进 href，故先写成标准 autolink。
# lookbehind 排除 `[` `(` `<`：跳过 markdown 链接 `[文字](url)` 与已有的 `<url>`，
# 避免重复包裹。
_SCHEMED_URL_RE = re.compile(
    r"(?<![\[(<])(https?://[^\s<>）)】」』]+)", re.IGNORECASE)

# 不带协议的裸 `www.`：同样的吞字问题，但**更隐蔽**——写作提示词明令"严禁输出任何
# http/https 链接"，模型因此照抄招标文件里的 `www.gsxt.gov.cn`（不带 scheme）。
# 它**不能**套用上面的 `<url>` 写法：pandoc 的 `<>` autolink 只认带 scheme 的 URL，
# `<www.gsxt.gov.cn>` 会被转义成文本、随后照样被 GFM 自动链接连整句吞掉（实测）。
# 故改写成显式链接 `[url](http://url)`——显示文本与原文一致，又能锚定边界。
# 必须单独成一条正则：把它并进上面的 `(https?://|www\.)` 会让 lookbehind 在
# `http://www.x` 的 `www` 处满足（前一个字符是 `/`），从而写坏已有的 markdown 链接。
# lookbehind 排除 `/`、词字符、`[`、`(` —— 即"已在某个 URL 或链接语法内部"。
_BARE_WWW_RE = re.compile(
    r"(?<![/\w\[(])(www\.[^\s<>）)】」』]+)", re.IGNORECASE)


def _wrap_bare_urls(md: str) -> str:
    """把 markdown 中未被 []() / <> 包裹的裸 URL 写成标准链接，避免 pypandoc
    在中文全角括号旁错误扩展链接边界。

    两遍处理且顺序固定：先把带 scheme 的包成 `<url>`，再处理剩下的裸 `www.`。
    反过来的话，`www.` 那条会先命中 `http://www.x` 里的 `www`。
    """
    md = _SCHEMED_URL_RE.sub(lambda m: f"<{m.group(1)}>", md)
    return _BARE_WWW_RE.sub(lambda m: f"[{m.group(1)}](http://{m.group(1)})", md)


# ── 胶连 Markdown 表格修复 ─────────────────────────────────────────────
# 写作模型（MiniMax-M3 实测，task_cataloguefull 6668/6658/6662/4742）偶发把整张
# Markdown 表格压扁输出：表名与表头挤一行、分隔行与全部数据行挤一行，行间只有
# " | " 没有换行。GFM 要求表头/分隔行/每个数据行各占一行，pandoc 解析失败后
# 整表退化为带竖线的普通段落，编辑器与导出全按纯文本展示。这里在 pandoc 之前
# 做确定性重排（以分隔行为锚点拆行、表名与表格之间补空行）；任何一步解析不可靠
# 都原样返回，绝不改坏本来就合法的表格。

# 分隔行片段：| :---: | --- | :: | 这种（:: 纯冒号列是模型实际产出过的坏形态）
_DELIM_CELL = r"\s*(?::?-{2,}:?|:+)\s*"
_DELIM_RE = re.compile(r"\|(?:%s\|)+" % _DELIM_CELL)
# 片段里必须至少有一个真减号列：纯冒号/纯文字的 |x| 不是表格分隔行，防误伤
_DELIM_DASH_CELL_RE = re.compile(r":?-{2,}:?")
_DELIM_GROUP_RE = re.compile(r":?-{2,}:?|:+")
_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
# pandoc 转换后若仍残留"分隔行形态"的字面文本，说明有表格没转成功（修复器
# bail 或出现了新坏形态），告警便于监控
_RESIDUAL_DELIM_RE = re.compile(r"\|\s*:?-{2,}:?\s*\|")


def _delim_columns(frag: str) -> int:
    return len(_DELIM_GROUP_RE.findall(frag))


def _delim_cells(frag: str) -> list[str]:
    """把分隔行各列规范化为 | --- | 形态；纯冒号列 :: 视作居中对齐意图。"""
    cells = []
    for g in _DELIM_GROUP_RE.findall(frag):
        if "-" not in g:
            cells.append(":---:" if g.count(":") >= 2 else "---")
        else:
            cells.append((":" if g.startswith(":") else "") + "---" + (":" if g.endswith(":") else ""))
    return cells


def _row_cells(row_text: str, n_cols: int) -> list[str] | None:
    """按 | 切出 n 列单元格（容许缺行尾 |）；列数不符返回 None。"""
    t = row_text.strip()
    if t.startswith("|"):
        t = t[1:]
    if t.endswith("|"):
        t = t[:-1]
    cells = [c.strip() for c in t.split("|")]
    return cells if len(cells) == n_cols else None


def _tile_glued_rows(text: str, n_cols: int) -> tuple[list[list[str]], str] | None:
    """把胶在一行的 n 列表格行拆成行，返回 (rows, leftover)。

    行间胶连点 "| |" 在 token 流里与"空单元格"同形，只能靠列数消歧：每行开始
    处允许跳过一个纯空白 token（行间空档），剩余凑不齐一整行时把余下 token
    原样作为 leftover 返回（表尾胶连的普通段落文字/孤儿竖线）。
    rows 为空（一个完整行都凑不出）返回 None。
    """
    toks = text.split("|")
    if toks and not toks[0].strip():
        toks = toks[1:]  # 行首边界 |
    if toks and not toks[-1].strip():
        toks = toks[:-1]  # 行尾边界 |
    rows: list[list[str]] = []
    i = 0
    while i < len(toks):
        if not toks[i].strip() and len(toks) - (i + 1) >= n_cols:
            i += 1  # 行间 "| |" 胶连点的空档 token（跳过后必须仍够一整行）
        if len(toks) - i < n_cols:
            break
        rows.append([c.strip() for c in toks[i:i + n_cols]])
        i += n_cols
    if not rows:
        return None
    return rows, "|".join(toks[i:]).strip()


def _repair_table_block(lines: list[str], i: int, out: list[str], m: re.Match):
    """修复以 lines[i]（含分隔行片段，匹配 m）开头的胶连表格。

    成功返回 (block_lines, next_i)，block_lines 由调用方 extend 进 out，
    next_i 为 lines 中被消费段之后的下一个索引；解析不可靠返回 (None, i+1)。
    """
    line = lines[i]
    frag = m.group(0)
    n_cols = _delim_columns(frag)
    if n_cols < 2 or not _DELIM_DASH_CELL_RE.search(frag):
        return None, i + 1  # 单列表间歧义无法消解 / 纯冒号假分隔行，放弃
    prefix, suffix = line[:m.start()], line[m.end():]

    # ── 表名 + 表头：优先取分隔行同行的前缀；前缀为空或只剩孤儿竖线时取上一行 ──
    caption, header_cells, header_line_idx = "", None, None
    core = prefix.strip().rstrip("|").rstrip() if prefix.strip() else ""
    if core:
        if "|" in core:
            bar = core.find("|")
            caption = core[:bar].strip()
            header_cells = _row_cells(core[bar:], n_cols)
        else:
            caption = core  # 纯文字前缀视作表名，表头仍在上一行
    if header_cells is None:
        if out and "|" in out[-1] and not (len(out) >= 2 and out[-2].lstrip().startswith("|")):
            # out[-2] 也是 | 开头 → out[-1] 是上一张表/上一块的延续行，
            # 不能把它当本表表头拆走（紧邻两张表的保护）
            prev = out[-1]
            bar = prev.find("|")
            caption = prev[:bar].strip() or caption
            header_cells = _row_cells(prev[bar:], n_cols)
            header_line_idx = len(out) - 1
        if header_cells is None:
            return None, i + 1

    # ── 数据行：分隔行同行的后半段 + 后续以 | 开头、竖线数够一整行的行 ──
    parts: list[tuple[int, str]] = []  # (lines 下标, 文本)
    if suffix.strip():
        parts.append((i, suffix))
    j = i + 1
    while j < len(lines):
        nxt = lines[j]
        if not nxt.strip() or _FENCE_RE.match(nxt) or not nxt.lstrip().startswith("|"):
            break
        if nxt.count("|") < n_cols:
            break
        parts.append((j, nxt))
        j += 1

    rows: list[list[str]] = []
    leftover_para = ""
    for k, (_, text) in enumerate(parts):
        tiled = _tile_glued_rows(text, n_cols)
        if tiled is None:
            if k == 0:
                return None, i + 1  # 分隔行同行后半段就解析不了 → 放弃整块
            leftover_para = text.strip()
            j = parts[k][0]  # 该行原样留给主循环
            break
        part_rows, leftover = tiled
        rows.extend(part_rows)
        if leftover:
            leftover_para = leftover  # 表尾胶连的段落文字，拆出去独立成行
            j = parts[k][0] + 1
            break

    # ── 重组：表名行 + 空行 + 表头/分隔行/数据行各占一行，表格上下补空行 ──
    if header_line_idx is not None:
        out.pop()  # 表头（可能连着表名）原来整行挂在 out 里，取出重排
    block: list[str] = []
    prev_nonblank = bool(out and out[-1].strip())
    if caption:
        if prev_nonblank:
            block.append("")
        block.append(caption)
        block.append("")  # 表名与表格之间必须空行，否则 GFM 不认
    elif prev_nonblank:
        block.append("")
    block.append("| " + " | ".join(header_cells) + " |")
    block.append("| " + " | ".join(_delim_cells(frag)) + " |")
    for r in rows:
        block.append("| " + " | ".join(r) + " |")
    if leftover_para:
        block.append(leftover_para)
    elif j < len(lines) and lines[j].strip():
        block.append("")
    return block, j


def repair_markdown_tables(md: str) -> str:
    """修复模型输出的胶连 Markdown 表格；无表格或解析不可靠时原样返回。"""
    if not md or "|" not in md:
        return md
    lines = md.split("\n")
    out: list[str] = []
    i, in_fence = 0, False
    while i < len(lines):
        line = lines[i]
        if _FENCE_RE.match(line):
            in_fence = not in_fence  # 代码块内的 | 原样保留
            out.append(line)
            i += 1
            continue
        if in_fence or "|" not in line or not _DELIM_RE.search(line):
            out.append(line)
            i += 1
            continue
        block, next_i = _repair_table_block(lines, i, out, _DELIM_RE.search(line))
        if block is None:
            out.append(line)
            i += 1
            continue
        out.extend(block)
        i = next_i
    return "\n".join(out)


def markdown_to_html(md: str) -> str:
    """Markdown→HTML。存量迁移用。"""
    try:
        md = repair_markdown_tables(md)
    except Exception:
        logger.warning("repair_markdown_tables 失败，按原文继续转换", exc_info=True)
    md = _wrap_bare_urls(md)
    html = pypandoc.convert_text(md, "html", format="gfm")
    if _RESIDUAL_DELIM_RE.search(html):
        logger.warning(
            "markdown_to_html: 转换结果残留未识别的表格分隔行，"
            "存在没转成 <table> 的坏表格（模型输出格式异常且未被修复器纠正）"
        )
    return html
