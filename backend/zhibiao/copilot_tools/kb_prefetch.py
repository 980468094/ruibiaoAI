"""
按章预取知识库资料（L2）。

正文阶段每个技术/商务节点都让 agent 调 search_knowledge，M 个节点 × N 次检索造成大量往返。
这里在 worker 启动前按章（N 个）预取一次，注入该章所有节点 prompt，减少工具调用。
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from zhibiao.copilot_tools.tech_tools import (
    _TechStore,
    _handle_search_knowledge,
    SearchKnowledgeParams,
)

logger = logging.getLogger(__name__)


def retrieve_chapter_kbs(
    collection_names: list[str],
    chapter_queries: dict[int, str],
    top_k: int = 8,
) -> dict[int, str]:
    """按章并行预取知识库，返回 {chapter_index: 检索文本}；失败/无结果章节跳过。

    chapter_queries 形如 {章索引: "章标题\n章思路"}。未配置知识库或无 query 时返回 {}。
    """
    if not collection_names or not chapter_queries:
        return {}
    store = _TechStore(collection_names, None)
    try:
        # 预热 embedding，避免并行线程首次检索时并发初始化
        store.embedding_model
    except Exception:
        # 测试环境 embedding 可能不可用：预取本就容错，后续各章 _one 会各自降级
        logger.warning("[kb_prefetch] embedding 预热失败，按章节单独容错")

    def _one(item) -> tuple[int, str]:
        idx, query = item
        try:
            result = _handle_search_knowledge(
                store, SearchKnowledgeParams(query=query, top_k=top_k)
            )
            if result.result_type == "success" and result.text_result_for_llm:
                return idx, result.text_result_for_llm
        except Exception:
            logger.exception(f"[kb_prefetch] 章节 {idx} 知识库检索失败")
        return idx, ""

    results: dict[int, str] = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for idx, text in ex.map(_one, chapter_queries.items()):
            if text:
                results[idx] = text
    return results
