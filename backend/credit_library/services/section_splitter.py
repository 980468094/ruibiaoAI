"""标书章节切分：把整本文本切分为可独立提取的章节。

支持两种标题识别：
1. markdown 标题行（markitdown 转换 docx 后自带 # 标题）
2. 启发式标题行（第X章 / 数字编号 / （X）/ 一、）
"""
import re

_MD_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_HEURISTIC_RE = re.compile(
    r"^(?:第[0-9一二三四五六七八九十百千]+[章篇节部分][\s　]?)"
    r"|[0-9一二三四五六七八九十]+(?:\.[0-9一二三四五六七八九十]+)*[\s　]"
    r"|[（(][0-9一二三四五六七八九十]+[）)]\s*"
    r"|[一二三四五六七八九十]+、"
)


def _is_heading_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if _MD_HEADING_RE.match(stripped):
        return True
    if len(stripped) > 50:
        return False
    return bool(_HEURISTIC_RE.match(stripped))


def _heading_title(line: str) -> str:
    stripped = line.strip()
    m = _MD_HEADING_RE.match(stripped)
    if m:
        return m.group(1).strip()
    return stripped


def split_sections(text: str) -> list[dict]:
    """按标题把文本切分为章节。

    返回 [{index, title, text, char_start, char_end}]。
    无任何标题时返回单个章节（title 为空串）。
    """
    sections: list[dict] = []
    current: dict | None = None
    pos = 0
    for line in text.split("\n"):
        line_start = pos
        pos += len(line) + 1  # 含换行符
        if _is_heading_line(line):
            if current is not None:
                sections.append(current)
            current = {
                "index": len(sections),
                "title": _heading_title(line),
                "text": line,
                "char_start": line_start,
                "char_end": pos,
            }
        else:
            if current is None:
                # 首个非标题行：作为无标题章节起点（整体无标题时即单一章节）
                current = {
                    "index": len(sections),
                    "title": "",
                    "text": line,
                    "char_start": line_start,
                    "char_end": pos,
                }
            else:
                current["text"] += "\n" + line
                current["char_end"] = pos
    if current is not None:
        # split("\n") 末元素之后无换行符，pos 恒比文本实际长度多计 1，回退修正
        current["char_end"] -= 1
        sections.append(current)
    return sections


def split_sections_html(html: str) -> list[dict]:
    """把 mammoth HTML 按文档顺序 h1~h6 切分为章节(保真提取链路)。

    每节产出:
    - html: 该节完整 HTML(表格/图片/格式原样保留,供泛化替换与入库)
    - text: 该节纯文本(去标签,供 LLM 分类/命名用)
    - title: 命中的标题文本(首个标题前的散段归入无标题节)

    与 parse_html_to_tree(树形)不同,此处平铺即可——提取以"节"为单位。
    """
    import re as _re

    from bs4 import BeautifulSoup, Tag

    if not html or not html.strip():
        return []

    heading_re = _re.compile(r"^h[1-6]$", _re.IGNORECASE)
    soup = BeautifulSoup(html, "html.parser")

    sections: list[dict] = []
    buffer: list[str] = []  # 当前节的顶层块 HTML 片段

    def _html_of(el) -> str:
        return str(el)

    def _text_of(fragments: list[str]) -> str:
        joined = "".join(fragments)
        return BeautifulSoup(joined, "html.parser").get_text("\n", strip=True)

    def flush():
        if not buffer:
            return
        frag_html = "".join(buffer)
        sections.append({
            "index": len(sections),
            "title": sections_titles[-1] if sections_titles else "",
            "html": frag_html,
            "text": _text_of(buffer),
        })

    # 标题归属:标题行自身也计入其节(title 用于节名,正文跟随)
    sections_titles: list[str] = []

    def new_section(title: str):
        flush()
        sections_titles.append(title)

    for child in soup.children:
        if isinstance(child, Tag):
            name = (child.name or "").lower()
            if heading_re.match(name):
                new_section(child.get_text(strip=True))
                buffer.append(_html_of(child))
            else:
                if not sections_titles and not buffer:
                    # 首个标题前的散段:无标题节
                    sections_titles.append("")
                buffer.append(_html_of(child))
        elif isinstance(child, str) and child.strip():
            if not sections_titles and not buffer:
                sections_titles.append("")
            buffer.append(str(child))

    flush()

    # 无标题节(整体无任何标题)作为单一章节
    if not sections_titles and buffer:
        sections.append({
            "index": 0, "title": "",
            "html": "".join(buffer),
            "text": _text_of(buffer),
        })

    # 重排 index(上面的 flush 在 new_section 之前,首个节 index 可能错位)
    for i, s in enumerate(sections):
        s["index"] = i
    return sections
