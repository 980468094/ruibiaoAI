import re


def gen_directory_tree(result, data, indent_level=0):
    """递归打印目录树结构"""
    # 根据缩进级别生成缩进字符串
    indent = "  " * indent_level
    result += f"{indent}{data['title']}\n"

    # 递归查询并打印所有子节点
    children = data.get('children') or []
    for child in children:
        result = gen_directory_tree(result, child, indent_level + 1)
    return result


def parse_outline_to_tree(text, numbering_pattern=r"^(\d+(?:\.\d+)*)[\s、.，]+(.*)$"):
    """
    通用型：将编号目录文本转为层级 JSON 树结构。

    支持：
    - 各种编号形式（1、1.1、1.1.1）
    - 自动识别层级关系
    - 自动忽略非目录行

    :param text: 输入的目录文本（多行字符串）
    :param numbering_pattern: 匹配编号+标题的正则，可根据项目调整
    :return: list(JSON树结构)
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    root = []
    stack = []

    for line in lines:
        match = re.match(numbering_pattern, line)
        if not match:
            # 非目录行（如空行、说明文字等），跳过
            continue

        num, title = match.groups()
        level = num.count(".") + 1
        node = {
            "title": title.strip(),
            "level": level,
            "children": []
        }

        # 确定节点插入位置
        while stack and stack[-1]["level"] >= level:
            stack.pop()

        if stack:
            stack[-1]["children"].append(node)
        else:
            root.append( node)

        stack.append(node)
    return root