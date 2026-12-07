"""
HTML 章节正文清洗（DOM + 白名单）

针对 AI 生成的 HTML 正文做首尾元话语清洗。与 content_cleaner.sanitize_chapter_content
（基于行的正则）不同，本模块用 BeautifulSoup 解析 DOM，按块级元素扫描首尾，
保留 <pre>/<code>/<table> 及带 data-* 属性的元素（不进入其内部扫描），
避免误伤结构性内容。复用 content_cleaner 的 LEADING/TRAILING 元话语正则列表。
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from zhibiao.Util.content_cleaner import _LEADING_META_PATTERNS, _TRAILING_META_PATTERNS

# 首尾各扫描的块级元素上限
_SCAN_LIMIT = 6

# 进入后不扫描内部、也不剔除的标签（结构性内容）
_PROTECTED_TAGS = {"pre", "code", "table"}

# 视为"正文结构性内容"的标签：其前的引导段按叙事元话语处理
_STRUCTURAL_TAGS = ("table", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "blockquote", "pre")

# 模型多余输出：正文末尾仅含 <hr> 时视为分隔线残留，予以剔除
_TRAILING_HR_RE = re.compile(r"(\s*<hr\s*/?>\s*)+$", re.IGNORECASE)

# 引导段超过此长度（字符）且位于结构性内容之前，视为叙事元话语予以剔除
_NARRATIVE_LENGTH_THRESHOLD = 60

# 行内编号切分：(1)/(2)/... 或 （1）（2）... 模型常把多个子项压进一个 <p>。
_INLINE_NUM_RE = re.compile(r"([(（]\d+[)）])")


def _is_protected(tag: Tag) -> bool:
    """判断元素是否受保护：自身是结构性标签，或带 data-* 属性。"""
    if tag.name in _PROTECTED_TAGS:
        return True
    # 任何带 data-* 属性的元素都保留（如图库占位符）
    if any(attr.startswith("data-") for attr in (tag.attrs or {})):
        return True
    return False


def _matches_meta(text: str, patterns) -> bool:
    """用元话语正则列表匹配（去空白后匹配）。"""
    t = (text or "").strip()
    if not t:
        return False
    return any(p.search(t) for p in patterns)


def _collect_block_elements(soup: BeautifulSoup) -> list[Tag]:
    """收集可作为首尾扫描目标的顶层块级元素。

    只取 soup 的直接子元素——嵌套块(blockquote 里的 li 等)会把首/尾扫描
    提前打断(遇到不匹配的嵌套子块即停)，导致真正的元话语容器永远扫不到。
    """
    blocks: list[Tag] = []
    for child in soup.children:
        if not isinstance(child, Tag):
            continue
        if child.name in ("html", "head", "body", "[document]"):
            continue
        blocks.append(child)
    return blocks


def _strip_meta_edges(soup: BeautifulSoup) -> bool:
    """扫描首尾块级元素，命中元话语则 decompose。返回是否做了修改。"""
    blocks = _collect_block_elements(soup)
    if not blocks:
        return False

    modified = False
    scanned = 0
    for tag in blocks:
        if scanned >= _SCAN_LIMIT:
            break
        if not isinstance(tag, Tag) or tag.parent is None:
            continue
        if _is_protected(tag):
            continue
        text = tag.get_text()
        if not text or not text.strip():
            continue
        scanned += 1
        if _matches_meta(text, _LEADING_META_PATTERNS):
            tag.decompose()
            modified = True
        else:
            break

    # 尾部扫描：重新收集（DOM 已变），从后往前
    blocks = _collect_block_elements(soup)
    scanned = 0
    for tag in reversed(blocks):
        if scanned >= _SCAN_LIMIT:
            break
        if not isinstance(tag, Tag) or tag.parent is None:
            continue
        if _is_protected(tag):
            continue
        text = tag.get_text()
        if not text or not text.strip():
            continue
        scanned += 1
        if _matches_meta(text, _TRAILING_META_PATTERNS):
            tag.decompose()
            modified = True
        else:
            break

    return modified


# 句末标点：叙事句常以这些结尾；标题通常不以它们结尾。
_SENTENCE_END_PUNCT = set("。，；！？.,")


def _is_title_like(text: str) -> bool:
    """判断一段文本是否像标题/小节名，此类引导段应保留。

    标题特征：短、常带编号、不以句末标点结尾。
    叙事引导段（"已获取…"、"现按模板…"）通常以 。，； 结尾，不会被误判为标题。
    """
    t = (text or "").strip()
    if not t:
        return False
    # 以句末标点结尾 → 叙事句，不是标题
    if t[-1] in _SENTENCE_END_PUNCT:
        return False
    # 短文本（无句末标点）视为标题/小节名
    if len(t) <= 40:
        return True
    # 以编号开头的中等长度文本（如"1.2 商务条款偏离表"）视为标题
    if re.match(r"^\d+([\.\-]\d+)*\s+\S{2,30}$", t):
        return True
    return False


# 中文叙述强信号：写作/检索过程开场（几乎不出现在正式正文段首）
_CN_NARRATIVE_RE = re.compile(
    r"^(?:基于|根据|结合|依托|遵照)[^。；]{0,80}?"
    r"(?:现(?:生成|撰写|编写|整理|输出|给出)|章节内容|正文如下|如下[:：]|[:：]\s*$)"
)
# 流式阶段思考外显的英文规划句（如 "Now I have all the necessary information. Let me compose..."）
_EN_NARRATIVE_RE = re.compile(
    r"^(?:Now|Let me|Based on|Here(?:'s| is)?|The following|I have)[^。一-鿿]{5,}",
    re.IGNORECASE,
)


def _is_lead_noise(text: str) -> bool:
    """判断一段文本是否为"写前叙述/生成开场白"（而非正式正文段）。

    仅当命中元话语正则，或含明确的写作/检索过程叙述强信号时才判为叙述；
    其余一律视为正式正文，绝不删除——避免把表格前/文档开头的正文误删。
    短标题样文本、无叙述信号的长句均保留。
    """
    t = (text or "").strip()
    if not t:
        return False
    if _matches_meta(t, _LEADING_META_PATTERNS):
        return True
    # 叙述强信号：明确说出"现生成/现撰写…章节/内容"或工具前英文规划句
    if _CN_NARRATIVE_RE.search(t):
        return True
    if _EN_NARRATIVE_RE.search(t):
        return True
    if _is_title_like(t):
        return False
    return False


def _strip_leading_narrative_before_structure(soup: BeautifulSoup) -> bool:
    """结构性内容之前的叙事引导段清洗（收敛边界，避免误删正文）。

    模型常在文档开头或表格/标题前输出"已获取…现按模板…/基于…现生成…章节内容"等
    长句元话语。只处理两类位置：
    1. 文档最开头的连续叙述段（到首个标题样/结构性/受保护内容为止）；
    2. 紧贴在首个结构性内容（table/heading/list/占位符）正上方的连续叙述段。

    命中判定统一走 _is_lead_noise（保守：短句/标题样/无叙述信号的正式段不删），
    从而不再把"小标题 (1)… 下的正文段（表格在后面）"整段误删。
    """
    blocks = _collect_block_elements(soup)
    modified = False

    # 1) 文档开头的连续叙述段：移除直到碰到标题样/结构性/受保护/普通正文段
    for tag in blocks:
        if not isinstance(tag, Tag):
            continue
        if _is_protected(tag) or tag.name in _STRUCTURAL_TAGS:
            break
        if tag.name == "hr":
            tag.decompose()
            modified = True
            continue
        if tag.name != "p":
            break
        text = tag.get_text()
        if not text or not text.strip():
            continue
        # 标题样或非叙述（正式正文）→ 正文开始，停止
        if _is_title_like(text) or not _is_lead_noise(text):
            break
        tag.decompose()
        modified = True

    # 2) 紧贴首个结构性内容正上方的连续叙述段：自结构向上移除，遇正文即停
    blocks = _collect_block_elements(soup)
    first_structural = None
    for idx, tag in enumerate(blocks):
        if isinstance(tag, Tag) and (tag.name in _STRUCTURAL_TAGS or _is_protected(tag)):
            first_structural = idx
            break
    if first_structural is not None:
        for tag in reversed(blocks[:first_structural]):
            if not isinstance(tag, Tag):
                continue
            if _is_protected(tag) or tag.name in _STRUCTURAL_TAGS:
                break
            if tag.name != "p":
                break
            text = tag.get_text()
            if not text or not text.strip():
                continue
            if not _is_lead_noise(text):
                break
            tag.decompose()
            modified = True

    return modified


def _split_merged_subitems(soup: BeautifulSoup) -> None:
    """把 <p> 中多个被压成一段的编号子项（(1)(2)...(N)）拆成独立 <p>。

    模型常把 "2、我方不存在下列情形之一：（1）…（2）…（10）…" 输出为单个 <p>，
    按行首编号 (N) / （N） 切分，第一段保留在原 <p>，后续各段各新建一个 <p> 跟在后面。
    仅处理含 2 个及以上编号的 <p>；含表格/链接/图片的段落不拆（避免误伤）。
    """
    from bs4 import NavigableString
    for p_tag in list(soup.find_all("p")):
        html_inner = "".join(str(c) for c in p_tag.contents)
        # 含块级嵌套或表格/图片时不拆
        if "<table" in html_inner or "<img" in html_inner or "<ul" in html_inner:
            continue
        # 找所有编号位置
        positions = [(m.start(), m.group(1)) for m in _INLINE_NUM_RE.finditer(html_inner)]
        if len(positions) < 2:
            continue
        # 每个编号前必须是 <br> 或位于字符串开头，否则视为行内编号（如"详见(1)"）不拆
        split_points = [0]
        for pos, num in positions[1:]:  # 第一个编号前的内容作为首段
            preceding = html_inner[:pos]
            if preceding.rstrip().endswith("<br/>") or preceding.rstrip().endswith("<br>"):
                split_points.append(pos)
            else:
                # 编号不在行首（前面不是 <br>），放弃整段拆分，避免误伤
                split_points = None
                break
        if not split_points or len(split_points) < 2:
            continue
        # 按切点分段
        segments = []
        for i, sp in enumerate(split_points):
            ep = split_points[i + 1] if i + 1 < len(split_points) else len(html_inner)
            seg = html_inner[sp:ep].strip()
            if seg:
                segments.append(seg)
        if len(segments) < 2:
            continue
        # 重建：首段替换原 <p>，后续各段新建 <p>（保持顺序）
        p_tag.clear()
        p_tag.append(BeautifulSoup(segments[0], "html.parser"))
        tail = p_tag
        for seg in segments[1:]:
            new_p = soup.new_tag("p")
            new_p.append(BeautifulSoup(seg, "html.parser"))
            tail.insert_after(new_p)
            tail = new_p


# 段内项目符号：模型把多个 ●/■/◆/▶ 条目压进一个 <p>（markdown 单换行不分段，
# pandoc 全并进同段，渲染时折叠成一行）。
_BULLET_CHARS = "●■◆▶"


def _bullet_positions_outside_tags(html_inner: str) -> list[int]:
    """返回 html_inner 中位于标签外部（tag depth==0）的项目符号位置。"""
    positions: list[int] = []
    depth = 0
    for i, ch in enumerate(html_inner):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in _BULLET_CHARS:
            positions.append(i)
    return positions


def _merged_bullet_positions(p_tag: Tag) -> list[int]:
    """<p> 内可作切分依据的项目符号位置；受保护形态（表格/图片/列表嵌套、
    符号落在标签属性内、<p> 位于表格单元格内）返回 []，不拆。"""
    if p_tag.find_parent("table"):
        return []
    html_inner = "".join(str(c) for c in p_tag.contents)
    if "<table" in html_inner or "<img" in html_inner or "<ul" in html_inner:
        return []
    return _bullet_positions_outside_tags(html_inner)


def _split_bullet_paragraphs(soup: BeautifulSoup) -> None:
    """把 <p> 中压成一段的多个项目符号条目（●■◆▶）拆成独立 <p>。

    背景（「4.2 绝缘材料」实测）：markdown 里单个换行不分段，模型逐行输出的多个
    ● 资信条目（行间无空行）或直接挤一行的，pandoc 全并进同一个 <p>，页面与导出
    塌成一行。按符号位置切分：首个符号前的引导语（如"主要认证清单如下："）独立
    成段，每个符号条目各成段。仅处理含 2 个及以上标签外符号的 <p>——单个符号
    可能是正常行内强调，不动。
    """
    for p_tag in list(soup.find_all("p")):
        positions = _merged_bullet_positions(p_tag)
        if len(positions) < 2:
            continue
        html_inner = "".join(str(c) for c in p_tag.contents)
        # 切点：首个符号前的引导语（非空时）+ 每个符号位置
        split_points = [0] if html_inner[: positions[0]].strip() else []
        split_points.extend(positions)
        segments = []
        for i, sp in enumerate(split_points):
            ep = split_points[i + 1] if i + 1 < len(split_points) else len(html_inner)
            seg = html_inner[sp:ep].strip()
            if seg:
                segments.append(seg)
        if len(segments) < 2:
            continue
        # 重建：首段替换原 <p>，后续各段新建 <p>（保持顺序）——与 _split_merged_subitems 同法
        p_tag.clear()
        p_tag.append(BeautifulSoup(segments[0], "html.parser"))
        tail = p_tag
        for seg in segments[1:]:
            new_p = soup.new_tag("p")
            new_p.append(BeautifulSoup(seg, "html.parser"))
            tail.insert_after(new_p)
            tail = new_p


def has_merged_bullet_paragraph(html: str | None) -> bool:
    """content 是否存在"多个项目符号条目压进单个 <p>"的形态（供存量扫描命令判定，与清洗逻辑同源）。"""
    if not html or not html.strip():
        return False
    soup = BeautifulSoup(html, "html.parser")
    return any(len(_merged_bullet_positions(p_tag)) >= 2 for p_tag in soup.find_all("p"))


# 行尾终止标点：行末是这些标点说明该行本身是一个完整分句（下一行另起一段）；
# 否则该行视为被 pandoc 折行（markdown 软换行）切断的续行，须并回上一段。
_LINE_END_PUNCT = "。；：！？"


def _newline_inside_tag(html_inner: str) -> bool:
    """换行是否落在标签内部（如 <a href="…\\n…">）。是则不能按行切，否则会切断标签。"""
    depth = 0
    for ch in html_inner:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
        elif depth and ch in "\r\n":
            return True
    return False


def _ends_clause(seg: str) -> bool:
    """该段是否以终止标点收尾（收尾即自成一段，下一行另起）。"""
    text = BeautifulSoup(seg, "html.parser").get_text().rstrip()
    return bool(text) and text[-1] in _LINE_END_PUNCT


def _merge_wrapped_lines(segments: list) -> list:
    """把被 pandoc 折行拆开的续行并回上一段。

    markdown 软换行在输出列超过折行宽度时渲染成真实换行、否则渲染成空格（同一段正文里
    两种形态并存，实测 node 4824）。故换行处行尾**没有终止标点**时，那是折行不是分句边界。
    """
    out: list = []
    for seg in segments:
        if out and not _ends_clause(out[-1]):
            out[-1] += seg
        else:
            out.append(seg)
    return out


def _find_soft_break_blob(soup: BeautifulSoup) -> Tag | None:
    """找出"整章被压成单个 <p> 且内含换行"的塌陷段落；没有则返回 None。"""
    blocks = [c for c in soup.children if getattr(c, "name", None)]
    # 标题不算正文块（章节标题常由目录树给出，可能混在 content 里）
    body = [b for b in blocks if b.name not in ("h1", "h2", "h3", "h4", "h5", "h6")]
    if len(body) != 1 or body[0].name != "p":
        return None
    normalized = "".join(str(c) for c in body[0].contents)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.count("\n") < 2 or _newline_inside_tag(normalized):
        return None
    return body[0]


def is_soft_break_blob(html: str | None) -> bool:
    """章节正文是否为"整章塌陷成单个 <p>"形态（供存量扫描命令判定，与清洗逻辑同源）。"""
    if not html or not html.strip():
        return False
    return _find_soft_break_blob(BeautifulSoup(html, "html.parser")) is not None


def _split_soft_break_blob(soup: BeautifulSoup) -> None:
    """整章被压成单个 <p> 时，按其内部换行拆回多个 <p>。

    背景（任务 169 node 4824「诚信承诺书」）：标书解析阶段为配合"一行一个节点"的输出格式，
    把模板写成单行、用**字面** `\\n` 两个字符当分隔符；写作模型于是照着"一行一条款、行间
    不留空行"复写。而 markdown/HTML 里**只有空行才分段**，pandoc 便把整章 23 行合并进同一个
    <p>，页面与导出都塌成一坨（HTML 里 <p> 内部的换行会被折叠成空格）。

    只在"正文块级元素只有一个 <p>、且该 <p> 内含 2 个以上换行"时触发——这是明确的塌陷信号。
    普通章节里 <p> 内部的零星换行只是长句折行（实测全库 82/162 个节点有），拆开会在句子
    中间断开，故一律不动。
    """
    p_tag = _find_soft_break_blob(soup)
    if p_tag is None:
        return
    normalized = "".join(str(c) for c in p_tag.contents)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    segments = _merge_wrapped_lines([s.strip() for s in normalized.split("\n") if s.strip()])
    if len(segments) < 2:
        return
    # 重建：首段替换原 <p>，后续各段新建 <p>（保持顺序）——与 _split_merged_subitems 同法
    p_tag.clear()
    p_tag.append(BeautifulSoup(segments[0], "html.parser"))
    tail = p_tag
    for seg in segments[1:]:
        new_p = soup.new_tag("p")
        new_p.append(BeautifulSoup(seg, "html.parser"))
        tail.insert_after(new_p)
        tail = new_p


def sanitize_html_chapter_content(html: str | None) -> str | None:
    """清洗 HTML 章节正文首尾的元话语。

    规则：
    - 解析为 DOM，扫描首尾各约 _SCAN_LIMIT 个块级元素；
    - 命中 content_cleaner 的 LEADING/TRAILING 元话语正则即剔除；
    - <pre>/<code>/<table> 及带 data-* 属性的元素受保护，不进入内部扫描；
    - 结构性内容（table/heading/list）之前的叙事长句引导段予以剔除（保留标题）；
    - 整章塌陷成单个 <p>（内含软换行）时按换行拆回多个段；
    - 把 <p> 中压成一段的多个编号子项拆成独立 <p>（每个子项成段）；
    - 把 <p> 中压成一段的多个项目符号条目（●■◆▶）拆成独立 <p>（每个条目成段）；
    - 剔除末尾仅含的 <hr>（模型多余分隔线）；
    - 清洗后为空则返回原文，避免误删导致内容丢失。
    """
    if not html or not html.strip():
        return html

    soup = BeautifulSoup(html, "html.parser")
    _split_soft_break_blob(soup)
    _strip_meta_edges(soup)
    _strip_leading_narrative_before_structure(soup)
    _split_merged_subitems(soup)
    _split_bullet_paragraphs(soup)

    # 剔除末尾仅含的 <hr>（模型输出的多余分隔线）
    blocks = _collect_block_elements(soup)
    for tag in reversed(blocks):
        if tag.name == "hr":
            tag.decompose()
        elif tag.name in _PROTECTED_TAGS or tag.get_text().strip():
            break

    cleaned = str(soup)
    # 空回退：清洗后只剩空标签/空文本则返回原文
    text_only = soup.get_text().strip()
    if not text_only and not cleaned.strip():
        return html
    # 若清洗后文本为空但仍有标签（极端情况），也回退
    if not text_only:
        return html
    return cleaned


# ============================
# 📉 正文标题降级：h1-h6 → 加粗正文段
# ============================

# 正文里的标题标签（含属性；\b 防止误配 <html>/<header>/<hr> 等同名前缀标签）
_HEADING_TAG_RE = re.compile(r"<h([1-6])\b([^>]*)>(.*?)</h\1\s*>", re.DOTALL | re.IGNORECASE)
# 内容已整体加粗的片段（降级时不再二次包裹）
_BOLDED_FRAG_RE = re.compile(r"^<(?:strong|b)\b[^>]*>.*</(?:strong|b)>$", re.DOTALL | re.IGNORECASE)
_STYLE_ATTR_RE = re.compile(r"""style\s*=\s*(["'])(.*?)\1""", re.DOTALL)


def _frag_text(fragment: str) -> str:
    return re.sub(r"<[^>]+>", "", fragment or "").strip()


def demote_headings_to_paragraphs(html: str | None) -> str | None:
    """把正文里的 h1-h6 标题降级为加粗正文段（<p><strong>…</strong></p>）。

    全文导航结构（Word 导航窗格 / 自动目录 TOC）只由目录树节点标题构成
    （导出端 generate_html_from_json 按层级统一生成 <hN>）。正文内部的小标题
    本该按写作约定输出纯文本"（1) xxx"，但模型常写成 markdown #/##，或复写
    源文档的编号标题（如"8.3.1 ISO14001…"），pandoc 把这些 <hN> 转成 Word
    Heading 样式后，大量正文内容涌进导航窗格/目录。

    - 保留原标题的 style 属性（居中标题行降级后不丢对齐）；
    - 内容已整体加粗（<strong>/<b> 包裹）的不再二次包裹；
    - 空标题段视为噪音直接丢弃；
    - 幂等：无 <hN> 时原样返回。
    """
    if not html or "<h" not in html.lower():
        return html

    def _repl(m):
        attrs, inner = m.group(2), m.group(3).strip()
        if not _frag_text(inner):
            return ""  # 空标题段：丢弃
        style_m = _STYLE_ATTR_RE.search(attrs)
        style_attr = f' style="{style_m.group(2)}"' if style_m else ""
        body = inner if _BOLDED_FRAG_RE.match(inner) else f"<strong>{inner}</strong>"
        return f"<p{style_attr}>{body}</p>"

    return _HEADING_TAG_RE.sub(_repl, html)
