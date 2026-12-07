# zhibiao/Util/html_template_parser.py
"""将商务模板 HTML 解析为目录节点树(按 <h1>~<h6> 切分)。

与 parse_template_to_tree 产出相同节点格式 {title, level, content, children},
但输入为 HTML:用 BeautifulSoup 按文档顺序遍历,hN 作为标题切分点,
标题间的兄弟节点文本作为该标题节点的 content。用于 insert_to_catalog 接缝
拆除后模板 HTML 直通正文树。
"""
import re

from bs4 import BeautifulSoup, NavigableString, Tag

_HEADING_TAG_RE = re.compile(r"^h[1-6]$", re.IGNORECASE)


def parse_html_to_tree(content: str, chapter_title: str) -> dict:
    """将 HTML 文本解析为树形结构(与 parse_template_to_tree 同形)。

    - 章节标题 = chapter_title (level 1)
    - <h1>/<h2> 标题 -> level 2 子节点; <h3> -> 3; <h4> -> 4; <h5>/<h6> -> 5(封顶)
    - 标题间的正文兄弟节点文本落在最近一个标题节点下;无标题散段归入根节点
    """
    root = {"title": chapter_title or "", "level": 1, "content": "", "children": []}
    stack = [root]
    current = root
    buffer: list[str] = []

    def flush():
        nonlocal buffer
        text = "\n".join(buffer).strip()
        buffer = []
        if text:
            current["content"] = (current["content"] + "\n" + text).strip()

    def handle_heading(tag: Tag):
        nonlocal current
        level_num = int(tag.name[1])
        title = (tag.get_text() or "").strip()
        # +1 偏移:根节点占 level 1,h1 起为 level 2;与"等效 markdown"(-->##...######)同形状,封顶 5
        level = max(2, min(level_num + 1, 5))
        # 根级重复标题折叠:整篇模板导入时正文顶部 h1 往往就是章节标题本身(== chapter_title)。
        # 此时若按通用规则把它切成 level-2 子节点,会产出"标题重复的空壳根节点 + 正文下沉到
        # 冗余子节点"。首个 h1 标题与根同名且根尚无子章节时,把它视作根章节本身(不建子节点),
        # 后续正文继续并入根 content。
        if (level_num == 1 and title and title == root["title"]
                and not root["children"] and len(stack) == 1):
            return
        while len(stack) > 1 and stack[-1]["level"] >= level:
            stack.pop()
        parent = stack[-1]
        node = {"title": title, "level": level, "content": "", "children": []}
        parent["children"].append(node)
        stack.append(node)
        current = node

    def walk(node):
        """按文档顺序深度优先遍历;遇 heading 切分,遇文本汇入 buffer。"""
        nonlocal buffer
        for child in getattr(node, "children", []):
            if isinstance(child, Tag):
                if _HEADING_TAG_RE.match(child.name or ""):
                    flush()
                    handle_heading(child)
                else:
                    walk(child)
            elif isinstance(child, NavigableString):
                text = str(child).strip()
                if text:
                    buffer.append(text)

    walk(BeautifulSoup(content or "", "html.parser"))
    flush()
    return root
