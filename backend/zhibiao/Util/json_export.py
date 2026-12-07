"""
ProseMirror JSON → HTML 转换（服务端）。

用于：
1. serializer 读取时 content_json → HTML
2. 导出时 JSON → HTML → docx
"""

import logging
import re

from zhibiao.Util.html_content_cleaner import demote_headings_to_paragraphs

logger = logging.getLogger(__name__)


def prosemirror_json_to_html(json_doc: dict) -> str:
    """
    将 ProseMirror JSON 转换为 HTML 字符串。
    递归遍历文档树，按节点类型生成对应 HTML。
    """
    if not json_doc or json_doc.get('type') != 'doc':
        return ''

    content = json_doc.get('content', [])
    return ''.join(_render_node(node) for node in content)


def _render_node(node: dict) -> str:
    """渲染单个 ProseMirror 节点为 HTML。"""
    if not node:
        return ''

    node_type = node.get('type', '')
    attrs = node.get('attrs', {}) or {}
    content = node.get('content', [])

    # 文本节点
    if node_type == 'text':
        text = node.get('text', '')
        return _escape_html(text)

    # 叶子节点（无子内容）
    if node_type == 'image':
        src = _escape_attr(attrs.get('src', ''))
        alt = _escape_attr(attrs.get('alt', ''))
        width = attrs.get('width')
        height = attrs.get('height')
        w_attr = f' width="{width}"' if width else ''
        h_attr = f' height="{height}"' if height else ''
        return f'<img src="{src}" alt="{alt}"{w_attr}{h_attr}>'

    if node_type == 'horizontal_rule':
        return '<hr>'

    # 块级节点
    inner = ''.join(_render_node(child) for child in content)

    # 带 marks 的文本（行内格式）
    if node_type in ('paragraph', 'heading'):
        # 处理 marks（bold/italic/underline/strike/link）
        inner = _render_inline_content(content)

    if node_type == 'paragraph':
        style = attrs.get('style')
        style_attr = f' style="{_escape_attr(style)}"' if style else ''
        return f'<p{style_attr}>{inner}</p>'

    if node_type == 'heading':
        level = attrs.get('level', 1)
        style = attrs.get('style')
        style_attr = f' style="{_escape_attr(style)}"' if style else ''
        return f'<h{level}{style_attr}>{inner}</h{level}>'

    if node_type == 'code_block':
        language = attrs.get('language')
        lang_attr = f' data-language="{_escape_attr(language)}"' if language else ''
        # 代码块内容需要转义
        code_text = ''.join(
            _escape_html(child.get('text', '')) if child.get('type') == 'text' else _render_node(child)
            for child in content
        )
        return f'<pre{lang_attr}><code>{code_text}</code></pre>'

    if node_type == 'bullet_list':
        items = ''.join(_render_node(item) for item in content)
        return f'<ul>{items}</ul>'

    if node_type == 'ordered_list':
        items = ''.join(_render_node(item) for item in content)
        return f'<ol>{items}</ol>'

    if node_type == 'list_item':
        return f'<li>{inner}</li>'

    if node_type == 'table':
        rows = ''.join(_render_node(row) for row in content)
        return f'<table><tbody>{rows}</tbody></table>'

    if node_type == 'table_row':
        cells = ''.join(_render_node(cell) for cell in content)
        return f'<tr>{cells}</tr>'

    if node_type == 'table_cell':
        colspan = attrs.get('colspan', 1)
        rowspan = attrs.get('rowspan', 1)
        cs_attr = f' colspan="{colspan}"' if colspan > 1 else ''
        rs_attr = f' rowspan="{rowspan}"' if rowspan > 1 else ''
        return f'<td{cs_attr}{rs_attr}>{inner}</td>'

    if node_type == 'table_header':
        colspan = attrs.get('colspan', 1)
        rowspan = attrs.get('rowspan', 1)
        cs_attr = f' colspan="{colspan}"' if colspan > 1 else ''
        rs_attr = f' rowspan="{rowspan}"' if rowspan > 1 else ''
        return f'<th{cs_attr}{rs_attr}>{inner}</th>'

    # 未知节点：尝试渲染子内容
    logger.warning(f"未知 ProseMirror 节点类型: {node_type}")
    return inner


def _render_inline_content(content: list) -> str:
    """渲染带 marks 的行内内容。"""
    result = []
    for node in content:
        if node.get('type') == 'text':
            text = _escape_html(node.get('text', ''))
            marks = node.get('marks', [])
            for mark in marks:
                text = _apply_mark(text, mark)
            result.append(text)
        elif node.get('type') == 'image':
            result.append(_render_node(node))
        else:
            result.append(_render_node(node))
    return ''.join(result)


def _apply_mark(text: str, mark: dict) -> str:
    """应用行内标记。"""
    mark_type = mark.get('type', '')
    if mark_type == 'bold':
        return f'<strong>{text}</strong>'
    if mark_type == 'italic':
        return f'<em>{text}</em>'
    if mark_type == 'underline':
        return f'<u>{text}</u>'
    if mark_type == 'strike':
        return f'<s>{text}</s>'
    if mark_type == 'link':
        href = _escape_attr(mark.get('attrs', {}).get('href', '#'))
        target = mark.get('attrs', {}).get('target', '_blank')
        return f'<a href="{href}" target="{target}">{text}</a>'
    return text


def _escape_html(text: str) -> str:
    """HTML 实体转义。"""
    return (text
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;'))


def _escape_attr(text: str) -> str:
    """HTML 属性值转义。"""
    return (text
            .replace('&', '&amp;')
            .replace('"', '&quot;')
            .replace('<', '&lt;')
            .replace('>', '&gt;'))


def generate_html_from_json(children_map: dict, root_ids: list, level: int = 0,
                           ctx=None, get_title=None, get_content_json=None, get_content=None,
                           _counters=None) -> str:
    """
    遍历目录树，将每个节点的 content_json → HTML 拼接为完整文档。
    用于导出。

    章节自动编号（排版规范 1.2.1）：一级标题"一、"（中文序号、编号后不加空格），
    二级及以下"1.1"、"1.1.1"（编号与标题内容间加一个空格）。
    标题本身已带编号（如"一、xx"、"1.1 xx"、"第x章xx"）时原样保留，避免重复编号。
    """
    if _counters is None:
        _counters = {}

    html_parts = []

    for root_id in root_ids:
        # 查找节点
        node = None
        for parent_id, children in children_map.items():
            for child in children:
                if child['id'] == root_id:
                    node = child
                    break
            if node:
                break

        if not node:
            continue

        # 章节自动编号：进入本层新节点时，重置更深层级的计数
        _counters[level] = _counters.get(level, 0) + 1
        for deeper in [l for l in _counters if l > level]:
            del _counters[deeper]

        title = node.get('catalogue_title') or node.get('title', '')
        display_title = _format_numbered_title(title, level, _counters)
        html_parts.append(f"<h{level + 1}>{_escape_html(display_title)}</h{level + 1}>")

        # 内容：以 content（规范 HTML，写入链归一）为唯一真源，直接 resolve 图片后使用。
        # content_json（ProseMirror JSON）只做兜底——避免 json→html 二次转换与真源 HTML 视觉不一致。
        content_html = node.get('content')
        if content_html:
            from zhibiao.Util.material_resolver import resolve_content_images
            body_piece = resolve_content_images(content_html, ctx, title)
        elif node.get('content_json'):
            body_piece = prosemirror_json_to_html(node.get('content_json'))
        else:
            body_piece = ''
        # 去掉正文里与本节标题重复的“正文标题”（忽略编号前缀）
        body_piece = _remove_dup_section_title(body_piece, title)
        # 正文标题降级为加粗正文段：导航/自动目录只保留目录树节点标题，
        # 正文内部小标题（模型写成 markdown ## 或复写源文档编号标题）不进 Word 导航窗格
        body_piece = demote_headings_to_paragraphs(body_piece)
        if body_piece:
            html_parts.append(body_piece)

        # 递归子节点
        child_ids = [c['id'] for c in children_map.get(root_id, [])]
        html_parts.append(generate_html_from_json(children_map, child_ids, level + 1, ctx,
                                                  _counters=_counters))

    return '\n'.join(html_parts)


# 已带编号的标题模式：一、/ 1.1 / 1.1.1、/ 第x章（篇/节/部分）等，原样保留不再编号
_NUMBERED_TITLE_RE = re.compile(
    r'^\s*(?:'
    r'[一二三四五六七八九十百零]+\s*、'          # 一、
    r'|\d+(?:\.\d+){0,6}\s*[、.．]'              # 1.、 1.1. 1.1.1、
    r'|\d+(?:\.\d+){0,6}\s+\S'                  # 1.1 标题（数字编号+空格）
    r'|第[一二三四五六七八九十百零\d]+[章节篇部]'  # 第x章 / 第1章
    r')'
)

_CN_DIGITS = '零一二三四五六七八九十'


def _chinese_number(n: int) -> str:
    """阿拉伯数字 → 中文序号（支持到 999）。"""
    if n < 0:
        return str(n)
    if n <= 10:
        return _CN_DIGITS[n]
    if n < 20:
        return '十' + (_CN_DIGITS[n - 10] if n > 10 else '')
    if n < 100:
        tens, ones = divmod(n, 10)
        return _CN_DIGITS[tens] + '十' + (_CN_DIGITS[ones] if ones else '')
    hundreds, rest = divmod(n, 100)
    if n < 1000:
        cn = _CN_DIGITS[hundreds] + '百'
        if rest == 0:
            return cn
        if rest < 10:
            return cn + '零' + _CN_DIGITS[rest]
        return cn + _chinese_number(rest)
    return str(n)


def _format_numbered_title(title: str, level: int, counters: dict) -> str:
    """按排版规范为标题加章节编号；标题已带编号时原样返回。"""
    if not title or _NUMBERED_TITLE_RE.match(title):
        return title
    if level == 0:
        # 一级标题：中文序号，编号后不加空格（规范：除一级标题外，其余标题与内容间加一个空格）
        return f"{_chinese_number(counters.get(0, 1))}、{title}"
    # 二级及以下：章号.节号[.小节号] + 空格 + 标题，如 "1.1 营业执照"、"1.1.1 年检情况"
    nums = [str(counters.get(0, 1))] + [str(counters.get(l, 1)) for l in range(1, level + 1)]
    return f"{'.'.join(nums)} {title}"


# 重复节标题的候选形态：正文标题标签，或整段加粗的正文段（写入链已把正文标题
# 降级为 <p><strong>…</strong></p>，模型复写的节标题也随之变成加粗段形态）
_DUP_TITLE_CANDIDATE_RE = re.compile(
    r'<h[1-6]\b[^>]*>(.*?)</h[1-6]\s*>'
    r'|<p[^>]*>\s*<(?:strong|b)\b[^>]*>(.*?)</(?:strong|b)>\s*</p>',
    re.DOTALL | re.IGNORECASE,
)


def _plain_text(html_frag: str) -> str:
    """去标签、去空白取纯文本，用于标题是否重复的判断。"""
    txt = re.sub(r'<[^>]+>', '', html_frag or '')
    txt = (txt.replace('&nbsp;', ' ')
              .replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
              .replace('&quot;', '"').replace('&#39;', "'"))
    return re.sub(r'\s+', '', txt)


def _strip_leading_number_label(text: str) -> str:
    """去掉开头的“章节编号”样前缀（如 12.、4.2.、2 、一、第2章 等），用于标题重复判定。

    保留正文标题里真正属于名字的数字（如"110kV…"）——仅当整段以数字/序号起头时剥离。
    """
    t = re.sub(r'^\s+', '', text or '')
    # 第x章/节/篇/部分/条 …
    m = re.match(r'^第[一二三四五六七八九十百零\d]+[章节篇部条项]', t)
    if m:
        t = t[m.end():]
        t = re.sub(r'^[\s、．.．，,]+', '', t)
        return t
    # 中文序号：（一）/ 一、
    m = re.match(r'^[（(]\s*[一二三四五六七八九十百零\d]+\s*[)）]\s*[、．.．，, ]*', t)
    if m:
        t = t[m.end():]
        return t
    m = re.match(r'^[一二三四五六七八九十百零]+\s*[、．.．，, ]', t)
    if m:
        t = t[m.end():]
        return t
    # 数字序号：12. / 4.2. / 2 / 3.1 标题
    m = re.match(r'^\d+(?:[.．、]\d+)*\s*[.．、．,，]?\s*', t)
    if m and m.end() < len(t):  # 仅当后面还有内容才剥离，避免把纯编号整体吃掉
        t = t[m.end():]
    return t


def _is_section_title_duplicate(heading_frag: str, section_title: str) -> bool:
    """判定某个正文小标题是否是对当前节标题的重复（忽略编号前缀）。"""
    sp = _plain_text(section_title)
    if not sp:
        return False
    hp = _plain_text(heading_frag)
    if hp == sp:
        return True
    stripped = _strip_leading_number_label(hp)
    return bool(stripped) and stripped == sp


def _remove_dup_section_title(content: str, section_title: str = '') -> str:
    """去掉正文内容里与本节标题重复的“正文标题”。

    目录树标题由 generate_html_from_json 统一生成（含章节编号）；而正文内容
    里 LLM 写正文时常在开头（或引言段之后）复写一遍本节标题，甚至带上源文档
    的编号前缀（如节点"投标函"，正文首行 <h2>12.投标函</h2>）。若原样保留，
    会在 Word 里再生成一个无导出编号的标题/与上面的节标题重复。
    候选形态包括正文标题标签和整段加粗的正文段（写入链已把正文标题降级为
    加粗段），仅删除第一条重复（忽略编号前缀，不管它是否在正文最前）。
    """
    if not content or not section_title:
        return content

    dropped = False

    def _replace(match):
        nonlocal dropped
        if dropped:
            return match.group(0)  # 只删第一条重复
        frag = match.group(1) or match.group(2) or ''
        if _is_section_title_duplicate(frag, section_title):
            dropped = True
            return ''
        return match.group(0)

    removed = _DUP_TITLE_CANDIDATE_RE.sub(_replace, content)
    if dropped:
        # 清除删除后可能残留的连续空行/行首空白
        removed = re.sub(r'\n{2,}', '\n\n', removed).lstrip()
        return removed
    return content
