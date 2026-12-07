from zhibiao import chat_model
from zhibiao.Util.catalogue_normalize import extract_first_level_outline


def catalog_extract(catalog_info: str) -> dict:
    """
    抽取一级章节目录

    确定性解析优先：目录输出已经过 normalize_catalogue 规范化，
    若能稳定提取编号目录则直接返回，避免依赖 LLM 输出稳定性；
    仅当无法识别为编号目录时才回退到 LLM 结构化输出。
    :param catalog_info: 目录内容
    :return: 包含一级目录的 JSON 对象
    :raises ValueError: catalog_info 为空/纯空白时直接抛出，
        不允许拿空提示词去调 LLM（模型会对话式答复，结构化解析必失败）
    """
    if not (catalog_info or "").strip():
        raise ValueError("目录内容为空，无法提取章节目录，请先重新解析招标文件")

    outline = extract_first_level_outline(catalog_info)
    if outline:
        print("=== 提取的一级目录（确定性解析）===")
        return {"outline": outline}

    # 新的 JSON Schema，只包含一级目录
    outline_schema = {
        "title": "OutlineExtractor",
        "type": "object",
        "description": "Extract first-level directory structure from document",
        "properties": {
            "outline": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "index": {"type": "string"},
                        "title": {"type": "string"}
                    },
                    "required": ["index", "title"]
                }
            }
        },
        "required": ["outline"]
    }

    # 使用 with_structured_output 绑定新 schema
    structured_llm = chat_model.with_structured_output(outline_schema)

    # 修改提示词，明确要求只提取一级目录
    content = f"""
    请根据下面的目录内容，只提取一级目录（忽略子级目录），生成一个 JSON 对象，包含 outline 数组。
    每个一级目录条目包含 index（编号）和 title（标题）。

    目录内容如下：
    {catalog_info}
    """

    result = structured_llm.invoke(content)

    print("=== 提取的一级目录 ===")
    return result

