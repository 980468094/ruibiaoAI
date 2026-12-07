"""
服务端 HTML → ProseMirror JSON 转换工具。

用于存量 HTML 内容的批量迁移（backfill）与正文生成后的双写。
策略：纯 Python 直接解析 HTML（BeautifulSoup + lxml）→ ProseMirror JSON，
不依赖 Node 子进程。

节点/标记命名与前端 biddingSchema 严格对齐
（web/src/views/system/documentSet/prosemirror/schema.ts）：
  节点：doc / heading / paragraph / text / image / code_block /
        bullet_list / ordered_list / list_item / horizontal_rule /
        table / table_row / table_cell / table_header
  标记：bold / italic / underline / strike / link

依赖：beautifulsoup4, lxml
"""

import logging
import re

from bs4 import BeautifulSoup, NavigableString, Tag

logger = logging.getLogger(__name__)

# 块级透明容器：直接下钻其子节点
_CONTAINER_TAGS = {
    "html", "body", "div", "section", "article", "main", "header", "footer",
    "blockquote", "figure", "figcaption",
}

# 标记标签 → mark 类型
_MARK_TAGS = {
    "strong": "bold",
    "b": "bold",
    "em": "italic",
    "i": "italic",
    "u": "underline",
    "s": "strike",
    "del": "strike",
    "strike": "strike",
}

# 透明内联标签：忽略标签本身，保留子节点
_TRANSPARENT_INLINE_TAGS = {
    "span", "font", "sub", "sup", "small", "big", "abbr", "mark", "label",
}

_WS_RE = re.compile(r"\s+")


def _norm_text(text: str) -> str:
    """折叠连续空白（对齐 ProseMirror DOMParser 的空白处理）。"""
    return _WS_RE.sub(" ", text)


def _style_attr(tag: Tag) -> str | None:
    style = tag.get("style")
    if style and isinstance(style, str) and style.strip():
        return style.strip()
    return None


def _text_node(text: str, marks: list[dict]) -> dict | None:
    if not text:
        return None
    node: dict = {"type": "text", "text": text}
    if marks:
        # 去重并按类型名排序，保证输出稳定
        uniq = {m["type"]: m for m in marks}
        node["marks"] = [uniq[k] for k in sorted(uniq)]
    return node


def _parse_inline(node, marks: list[dict]) -> list[dict]:
    """解析内联内容，返回 text/image 节点列表。"""
    result: list[dict] = []

    if isinstance(node, NavigableString):
        text = _norm_text(str(node))
        tn = _text_node(text, marks)
        if tn:
            result.append(tn)
        return result

    if not isinstance(node, Tag):
        return result

    name = node.name.lower() if node.name else ""

    if name in ("script", "style"):
        return result

    if name in _MARK_TAGS:
        inner_marks = marks + [{"type": _MARK_TAGS[name]}]
        for child in node.children:
            result.extend(_parse_inline(child, inner_marks))
        return result

    if name == "a":
        href = node.get("href")
        if href:
            link_mark = {
                "type": "link",
                "attrs": {"href": href, "target": node.get("target") or "_blank"},
            }
            for child in node.children:
                result.extend(_parse_inline(child, marks + [link_mark]))
        else:
            for child in node.children:
                result.extend(_parse_inline(child, marks))
        return result

    if name == "img":
        src = node.get("src")
        if src:
            result.append({
                "type": "image",
                "attrs": {
                    "src": src,
                    "alt": node.get("alt") or "",
                    "title": node.get("title") or None,
                    "width": node.get("width") or None,
                    "height": node.get("height") or None,
                },
            })
        return result

    if name == "br":
        tn = _text_node("\n", marks)
        if tn:
            result.append(tn)
        return result

    if name in _TRANSPARENT_INLINE_TAGS or name in _CONTAINER_TAGS:
        for child in node.children:
            result.extend(_parse_inline(child, marks))
        return result

    # 其他标签（含块级标签混在内联上下文）：透明下钻
    for child in node.children:
        result.extend(_parse_inline(child, marks))
    return result


def _trim_inline(nodes: list[dict]) -> list[dict]:
    """去掉首尾纯空白文本节点；压缩相邻 text 节点间由标签边界产生的多余空格。"""
    if not nodes:
        return nodes
    # 首尾去空白
    while nodes and nodes[0].get("type") == "text" and not nodes[0]["text"].strip():
        nodes.pop(0)
    while nodes and nodes[-1].get("type") == "text" and not nodes[-1]["text"].strip():
        nodes.pop()
    # 文本内的换行符（来自 <br>）保留
    return nodes


def _paragraph_node(tag: Tag | None = None) -> dict:
    node: dict = {"type": "paragraph"}
    if tag is not None:
        style = _style_attr(tag)
        if style:
            node["attrs"] = {"style": style}
    return node


def _wrap_inline_as_paragraph(inline_nodes: list[dict], style: str | None = None) -> dict:
    para: dict = {"type": "paragraph"}
    if style:
        para["attrs"] = {"style": style}
    if inline_nodes:
        para["content"] = inline_nodes
    return para


def _parse_list_item(li: Tag) -> dict:
    """li → list_item，content 为 'paragraph block*'。"""
    inline_buf: list[dict] = []
    blocks: list[dict] = []

    def flush_inline():
        nonlocal inline_buf
        inline_buf = _trim_inline(inline_buf)
        if inline_buf:
            blocks.append(_wrap_inline_as_paragraph(inline_buf))
        inline_buf = []

    for child in li.children:
        if isinstance(child, NavigableString):
            inline_buf.extend(_parse_inline(child, []))
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower() if child.name else ""
        if name in ("ul", "ol"):
            flush_inline()
            blocks.append(_parse_list(child))
        elif name in ("p", "div") and not _has_only_inline(child):
            flush_inline()
            blocks.extend(_parse_blocks(child))
        elif name == "p":
            # 简单 <p>：展开为内联（避免 list_item 内多层段落）
            for c in child.children:
                inline_buf.extend(_parse_inline(c, []))
        else:
            inline_buf.extend(_parse_inline(child, []))
    flush_inline()

    if not blocks:
        blocks = [_wrap_inline_as_paragraph([])]

    # schema 要求首节点必须是 paragraph
    if blocks[0]["type"] != "paragraph":
        blocks.insert(0, _wrap_inline_as_paragraph([]))

    return {"type": "list_item", "content": blocks}


def _has_only_inline(tag: Tag) -> bool:
    """标签内是否只含内联内容（无嵌套块级标签）。"""
    block_names = {"p", "ul", "ol", "table", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "hr"}
    for child in tag.children:
        if isinstance(child, Tag) and child.name and child.name.lower() in block_names:
            return False
    return True


def _parse_list(tag: Tag) -> dict:
    list_type = "bullet_list" if tag.name.lower() == "ul" else "ordered_list"
    items = []
    for child in tag.children:
        if isinstance(child, Tag) and child.name and child.name.lower() == "li":
            items.append(_parse_list_item(child))
    node: dict = {"type": list_type, "content": items}
    if list_type == "ordered_list":
        start = tag.get("start")
        try:
            start_val = int(start) if start else 1
        except (TypeError, ValueError):
            start_val = 1
        node["attrs"] = {"start": start_val}
    return node


def _parse_code_block(pre: Tag) -> dict:
    language = pre.get("data-language") or None
    # class="language-xxx" 兜底
    code_tag = pre.find("code")
    if not language and code_tag is not None:
        for cls in code_tag.get("class") or []:
            if isinstance(cls, str) and cls.startswith("language-"):
                language = cls[len("language-"):]
                break
    text = pre.get_text()
    node: dict = {"type": "code_block", "attrs": {"language": language}}
    if text:
        node["content"] = [{"type": "text", "text": text}]
    return node


def _parse_table(table: Tag) -> dict:
    rows = []
    for tr in table.find_all("tr"):
        cells = []
        for cell in tr.find_all(["td", "th"], recursive=False):
            cells.append(_parse_table_cell(cell))
        if cells:
            rows.append({"type": "table_row", "content": cells})
    return {"type": "table", "content": rows}


def _parse_table_cell(cell: Tag) -> dict:
    cell_type = "table_header" if cell.name.lower() == "th" else "table_cell"

    def _int_attr(name: str, default: int = 1) -> int:
        try:
            return int(cell.get(name) or default)
        except (TypeError, ValueError):
            return default

    attrs: dict = {"colspan": _int_attr("colspan"), "rowspan": _int_attr("rowspan")}
    colwidth = cell.get("colwidth")
    if colwidth:
        try:
            attrs["colwidth"] = [int(colwidth)]
        except (TypeError, ValueError):
            attrs["colwidth"] = None

    # content: block+，内联内容包一层 paragraph
    if _has_only_inline(cell):
        inline = _trim_inline(_parse_children_inline(cell))
        content = [_wrap_inline_as_paragraph(inline)]
    else:
        content = _parse_blocks(cell)
        if not content:
            content = [_wrap_inline_as_paragraph([])]

    return {"type": cell_type, "attrs": attrs, "content": content}


def _parse_children_inline(tag: Tag) -> list[dict]:
    nodes: list[dict] = []
    for child in tag.children:
        nodes.extend(_parse_inline(child, []))
    return nodes


def _parse_blocks(node) -> list[dict]:
    """解析块级内容，返回块节点列表。裸内联内容包装为 paragraph。"""
    blocks: list[dict] = []
    inline_buf: list[dict] = []

    def flush_inline():
        nonlocal inline_buf
        inline_buf = _trim_inline(inline_buf)
        if inline_buf:
            blocks.append(_wrap_inline_as_paragraph(inline_buf))
        inline_buf = []

    children = node.children if isinstance(node, Tag) else [node]
    for child in children:
        if isinstance(child, NavigableString):
            inline_buf.extend(_parse_inline(child, []))
            continue
        if not isinstance(child, Tag) or not child.name:
            continue

        name = child.name.lower()

        if name in ("script", "style"):
            continue

        if name == "p":
            flush_inline()
            inline = _trim_inline(_parse_children_inline(child))
            blocks.append(_wrap_inline_as_paragraph(inline, _style_attr(child)))
        elif name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            flush_inline()
            level = int(name[1])
            inline = _trim_inline(_parse_children_inline(child))
            heading: dict = {"type": "heading", "attrs": {"level": level}}
            style = _style_attr(child)
            if style:
                heading["attrs"]["style"] = style
            if inline:
                heading["content"] = inline
            blocks.append(heading)
        elif name in ("ul", "ol"):
            flush_inline()
            lst = _parse_list(child)
            if lst["content"]:
                blocks.append(lst)
        elif name == "table":
            flush_inline()
            tbl = _parse_table(child)
            if tbl["content"]:
                blocks.append(tbl)
        elif name == "pre":
            flush_inline()
            blocks.append(_parse_code_block(child))
        elif name == "hr":
            flush_inline()
            blocks.append({"type": "horizontal_rule"})
        elif name in _CONTAINER_TAGS:
            flush_inline()
            blocks.extend(_parse_blocks(child))
        else:
            # 内联或未知标签：按内联处理
            inline_buf.extend(_parse_inline(child, []))

    flush_inline()
    return blocks


def html_to_prosemirror_json(html: str) -> dict:
    """
    HTML → ProseMirror JSON 完整转换。
    用于存量内容迁移与生成内容双写。
    """
    if not html or not html.strip():
        return {"type": "doc", "content": []}

    try:
        soup = BeautifulSoup(html, "lxml")
        root = soup.body or soup
        blocks = _parse_blocks(root)
        return {"type": "doc", "content": blocks}
    except Exception as e:
        logger.error(f"HTML→JSON 转换失败: {e}", exc_info=True)
        return {"type": "doc", "content": []}


def batch_html_to_json(queryset, batch_size: int = 100) -> tuple[int, int]:
    """
    批量转换 QuerySet 中的 HTML 内容到 JSON。
    返回 (成功数, 失败数)。
    """
    success = 0
    failed = 0

    for obj in queryset.iterator(chunk_size=batch_size):
        try:
            if obj.content and not obj.content_json:
                obj.content_json = html_to_prosemirror_json(obj.content)
                obj.content_format = 'json'
                obj.save(update_fields=['content_json', 'content_format'])
                success += 1
        except Exception as e:
            logger.error(f"转换 ID={obj.id} 失败: {e}")
            failed += 1

    return success, failed
