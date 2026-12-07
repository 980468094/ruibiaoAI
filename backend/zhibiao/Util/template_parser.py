# zhibiao/Util/template_parser.py
"""将商务模板 markdown 解析为目录节点树。"""
import re

_HEADING_RE = re.compile(r'^(#{1,6})\s+(.*)$')


def _normalize_title(title: str) -> str:
    """标题归一化：去 markdown 强调标记、空白与常见编号前缀，用于判断标题是否与模板名重复。"""
    t = (title or '').replace('**', '').replace('*', '').strip()
    t = re.sub(r'^[\d一二三四五六七八九十]+[\.、)）]\s*', '', t)
    return t


# 文档标题常在模板名后追加的常见格式词：如"法定代表人身份证明书"（模板名"法定代表人身份证明"）、
# "承诺书"、"说明"等。这类标题与模板名是同一份文档的标题，应视为冗余并入根节点，
# 避免插入后出现两级冗余目录。
_FORMAT_SUFFIXES = ('书', '表', '说明', '证书', '承诺书', '格式', '范本', '样本')


def _is_redundant_title(title: str, root_key: str) -> bool:
    """判断标题是否为根节点的冗余文档标题：归一化后与模板名相同，或为模板名加常见格式词。"""
    key = _normalize_title(title)
    if not key or not root_key:
        return False
    if key == root_key:
        return True
    if key.startswith(root_key):
        extra = key[len(root_key):].strip()
        return bool(extra) and extra in _FORMAT_SUFFIXES
    return False


def parse_template_to_tree(content: str, chapter_title: str) -> dict:
    """
    将 markdown 文本解析为树形结构（与 TaskCatalogueFull 节点一一对应）。

    - 章节标题 = chapter_title（level 1）
    - `#`/`##` 标题 -> level 2 子节点；`###` -> 3；`####` -> 4；更深封顶 5
    - 标题下的正文落在最近一个标题节点下（无标题散段归入章节节点）
    - 与模板名同名（或模板名加"书/表/说明"等格式词）的顶层标题视为冗余文档标题，
      并入根节点，避免插入后出现两级同名目录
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

    for raw_line in (content or "").splitlines():
        m = _HEADING_RE.match(raw_line)
        if m:
            flush()
            hashes = len(m.group(1))
            title = m.group(2).strip()
            level = max(2, min(hashes, 5))
            while len(stack) > 1 and stack[-1]["level"] >= level:
                stack.pop()
            parent = stack[-1]
            node = {"title": title, "level": level, "content": "", "children": []}
            parent["children"].append(node)
            stack.append(node)
            current = node
        else:
            buffer.append(raw_line)
    flush()
    _merge_redundant_title_nodes(root)
    return root


def _merge_redundant_title_nodes(root: dict) -> None:
    """
    docx/pdf 转出的 markdown 开头通常带一个与模板同名的文档标题（如 `# 法定代表人身份证明`），
    解析后会形成"模板名根节点 + 同名子节点"两级冗余目录。
    这里把这类与根节点标题重复的顶层子节点并入根：正文合入根节点，其孙节点提升为根的子节点。
    """
    root_key = _normalize_title(root.get("title"))
    if not root_key:
        return
    merged_children: list[dict] = []
    for child in root.get("children", []):
        if _is_redundant_title(child.get("title"), root_key):
            # 冗余标题节点：正文并入根节点（保持原先后顺序），孙节点提升上来
            merged_children.extend(child.get("children", []))
            if child.get("content"):
                root["content"] = (root["content"] + "\n" + child["content"]).strip()
        else:
            merged_children.append(child)
    root["children"] = merged_children
