"""知识库语义检索公共服务(search_service).

供 HTTP 检索端点(/api/knowledge/knowledgebase/search/)与外部进程调用。
检索管线与 zhibiao/copilot_tools/tech_tools.py 的 search_knowledge 保持同构:

  投标术语同义词扩展 -> embedding -> HybridSearcher 逐集合混合检索
  -> ParentChildRetriever 父子上下文合并 -> 排序

组件(searcher/retriever/embedding)懒加载为进程内单例, 与 Copilot 工具共享后端进程,
避免每次请求重复初始化(embedding 模型加载开销大)。
"""
import logging
from typing import Dict, List, Optional

from knowledge_base import client as milvus_client
from knowledge_base.models import KBDocument
from knowledge_base.retrieval.hybrid_search import HybridSearcher
from knowledge_base.retrieval.parent_child_retriever import ParentChildRetriever
from knowledge_base.tasks import get_embedding

logger = logging.getLogger(__name__)


def drop_tender_doc_results(results: list[dict]) -> list[dict]:
    """剔除 file_type=='tender'(招标文件全文)的检索结果。

    检索落库时未在 Milvus 存 file_type(doc_id=KBDocument PK),
    故用 Django 反查 doc_id → file_type,命中 tender 即剔除。
    失败时返回原结果(容错)。

    本函数运行在 sync_to_async 执行线程(tech_tools)与 ThreadPoolExecutor 线程
    (kb_prefetch/celery),线程内 MySQL 连接可能陈旧超时,故先清理
    (同 tech_tools._handle_query_gallery_images 的做法)。
    """
    if not results:
        return results
    # 线程内连接可能陈旧("Server has gone away"),先清理再反查 DB
    from django.db import close_old_connections
    close_old_connections()
    try:
        doc_ids = [str(r.get("doc_id", "")) for r in results if r.get("doc_id")]
        if not doc_ids:
            return results
        tender_ids = set(
            KBDocument.objects.filter(id__in=doc_ids, file_type="tender")
            .values_list("id", flat=True)
        )
        if not tender_ids:
            return results
        tender_set = {str(i) for i in tender_ids}
        return [r for r in results if str(r.get("doc_id", "")) not in tender_set]
    except Exception as e:
        logger.warning(f"[drop_tender_doc_results] 反查 file_type 失败,返回原结果(容错): {e}", exc_info=True)
        return results


# 与 zhibiao/copilot_tools/tech_tools.py 的 _BID_TERM_SYNONYMS 保持一致(检索效果关键),
# 新增投标术语请同步修改两处。
_BID_TERM_SYNONYMS = {
    "供货": "供货 交货 交付 供应",
    "交货": "供货 交货 交付 供应",
    "交付": "供货 交货 交付 供应",
    "质量保证": "质量保证 质保 质量承诺 质量保障",
    "质保期": "质保期 质量保证期 保修期 质量保修期",
    "工艺": "工艺 工艺流程 生产工艺 处理工艺",
    "技术方案": "技术方案 技术设计 技术路线 技术措施",
    "调试": "调试 调试试运行 安装调试 联动调试",
    "验收": "验收 竣工验收 试运行验收 交付验收",
    "售后服务": "售后服务 售后 服务保障 维修服务",
    "响应时间": "响应时间 响应速度 到达时间 修复时间",
    "出水水质": "出水水质 处理水质 水质指标 排放水质",
    "处理能力": "处理能力 处理量 规模 容量",
    "技术参数": "技术参数 参数 规格 性能指标",
    "性能指标": "性能指标 技术指标 参数 规格",
}


def expand_bid_terms(query: str) -> str:
    """投标术语同义词展开(与 tech_tools._expand_bid_terms 同逻辑)."""
    query_lower = query.lower()
    expanded = [query]
    for term, synonyms in _BID_TERM_SYNONYMS.items():
        if term in query_lower:
            expanded.append(synonyms)
    return " ".join(expanded)


class _SearchStore:
    """按进程持有检索组件(懒加载单例)."""

    def __init__(self) -> None:
        self._searcher: Optional[HybridSearcher] = None
        self._pcr: Optional[ParentChildRetriever] = None
        self._embedding = None

    @property
    def searcher(self) -> HybridSearcher:
        if self._searcher is None:
            self._searcher = HybridSearcher(milvus_client)
        return self._searcher

    @property
    def parent_child_retriever(self) -> ParentChildRetriever:
        if self._pcr is None:
            self._pcr = ParentChildRetriever(milvus_client)
        return self._pcr

    @property
    def embedding_model(self):
        if self._embedding is None:
            self._embedding = get_embedding()
        return self._embedding


_store = _SearchStore()


def kb_semantic_search(collection_names: List[str], query: str,
                       top_k: int = 5, similarity_threshold: float = 0.1,
                       drop_tender: bool = False) -> List[Dict]:
    """对一组 Milvus 集合做语义检索, 返回结构化结果(按 final_score/score 降序).

    返回每条 dict: score / final_score / heading / data_text / doc_id / chunk_order / collection。
    score 为归一化相似度(0~1); final_score 为 BM25 融合后得分(无 rerank 时等于 score);
    data_text 为原文(未截断, 由调用方按需截断)。
    检索失败(集合缺失/服务异常)时抛异常, 由调用方决定如何返回。

    drop_tender: 是否剔除 file_type=='tender'(招标文件全文)的结果。tender 剔除仅限
    技术标写作链路(tech_tools 的 search_knowledge 在其内部自行 drop,不依赖本参数);
    本参数为显式 opt-in。通用检索端点(/api/knowledge/knowledgebase/search/)不传该参数
    (默认 False),返回含招标在内的全类型文档,避免误剔用户显式入库的招标文件。
    """
    query = (query or "").strip()
    if not query:
        return []
    collections = [c for c in (collection_names or []) if c]
    if not collections:
        return []

    # 1. 投标术语同义词扩展(提升召回)
    expanded_query = expand_bid_terms(query)
    # 2. 生成查询向量
    query_vector = _store.embedding_model.embed_query(expanded_query)

    # 3. 各集合混合检索(多取一些, 供父子合并后仍有足够结果)
    all_results: List[Dict] = []
    for collection in collections:
        results = _store.searcher.search(
            collection_name=collection,
            query_text=expanded_query,
            query_vector=query_vector,
            top_k=max(top_k * 3, 3),
            similarity_threshold=similarity_threshold,
        )
        for r in results:
            r["collection"] = collection
        all_results.extend(results)

    if not all_results:
        return []

    # 4. 父子上下文合并(把命中的子块提升为父级完整段落, 保留上下文)
    merged_results: List[Dict] = []
    for collection in collections:
        coll_results = [r for r in all_results if r.get("collection") == collection]
        if coll_results:
            merged = _store.parent_child_retriever.retrieve_with_parent_context(
                collection_name=collection,
                chunks=coll_results,
                top_k=max(top_k * 2, 2),
                similarity_threshold=similarity_threshold,
            )
            merged_results.extend(merged)

    final_results = merged_results if merged_results else all_results

    # 5. 统一字段 + 排序(优先 final_score(BM25 融合后), 回退 score; 兼容 vector 检索返回 score / 合并结果返回 similarity)
    normalized = []
    for r in final_results:
        normalized.append({
            "score": float(r.get("score", r.get("similarity", 0)) or 0),
            "final_score": float(r.get("final_score", r.get("score", r.get("similarity", 0))) or 0),
            "heading": r.get("heading", "") or "",
            "data_text": r.get("data_text", "") or "",
            "doc_id": r.get("doc_id", "") or "",
            "chunk_order": int(r.get("chunk_order", 0) or 0),
            "collection": r.get("collection", ""),
        })
    normalized.sort(key=lambda x: x.get("final_score", x["score"]), reverse=True)
    # tender 剔除仅限技术标写作链路(opt-in drop_tender),通用端点不剔除、返回全类型文档;
    # 剔除时先整体 drop(反查 DB)再截取 top_k,保证剔除后由更低位次的非招标结果补足
    if drop_tender:
        return drop_tender_doc_results(normalized)[:top_k]
    return normalized[:top_k]
