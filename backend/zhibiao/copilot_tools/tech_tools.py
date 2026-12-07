"""
技术标 Copilot SDK 工具集（handler 层）

提供：
1. _handle_search_knowledge - 知识库 RAG 检索（HybridSearcher + ParentChildRetriever），修复了旧实现 qa_query 未定义的 bug
2. _handle_query_gallery_images - 图库图片查询，按 GalleryImage 实际字段（file_list.file_url / title）访问

search_knowledge / query_gallery_images 的 Tool 包装已随旧 agent 链路删除，
stream 写作链路（copilot_tech_writer / kb_prefetch）直接调用同步 handler。
"""
import logging

from pydantic import BaseModel, Field
from django.db import close_old_connections

from copilot.tools import ToolResult

from zhibiao.copilot_tools.base import get_file_url

from knowledge_base import client as milvus_client
from knowledge_base.retrieval.hybrid_search import HybridSearcher
from knowledge_base.retrieval.parent_child_retriever import ParentChildRetriever
from knowledge_base.retrieval.search_service import drop_tender_doc_results
from knowledge_base.tasks import get_embedding

logger = logging.getLogger(__name__)


# ── 投标术语同义词扩展（移植自旧 tech_bid_tools，用于提升检索召回率） ──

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


def _expand_bid_terms(query: str) -> str:
    """投标术语同义词展开"""
    query_lower = query.lower()
    expanded = [query]
    for term, synonyms in _BID_TERM_SYNONYMS.items():
        if term in query_lower:
            expanded.append(synonyms)
    return " ".join(expanded)


# ── 预取段拼接 ────────────────────────────────────────────────


def build_prefetch_sections(bid_analysis: str = "", chapter_kb: str = "") -> str:
    """拼接正文 prompt 的预取段（L1 招标解析 + L2 知识库）。全空返回空字符串。"""
    sections = []
    if bid_analysis:
        sections.append("## 招标文件解析（已提供，请直接采用）\n" + bid_analysis)
    if chapter_kb:
        sections.append("## 已检索资料（本章节知识库检索结果，可直接采用）\n" + chapter_kb)
    return "\n\n".join(sections)


# ── 参数模型 ──────────────────────────────────────────────────


class SearchKnowledgeParams(BaseModel):
    query: str = Field(description="要检索的技术关键词或问题，如'供水处理工艺'、'供货周期'")
    top_k: int = Field(default=5, ge=1, le=20, description="最多返回的检索结果条数")


class QueryGalleryImagesParams(BaseModel):
    keywords: str = Field(description="图片关键词，多个用逗号分隔，如'施工,现场'，用于匹配图片标题")
    top_k: int = Field(default=5, ge=1, le=20, description="最多返回的图片条数")


# ── 工具实现 ──────────────────────────────────────────────────


class _TechStore:
    """按任务持有知识库检索器与图库配置（懒加载，仅在使用时才创建检索器）"""

    def __init__(self, collection_names, gallery_id) -> None:
        self.collection_names = list(collection_names or [])
        self.gallery_id = gallery_id
        self._searcher = None
        self._pcr = None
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


def _format_knowledge_results(results) -> str:
    """格式化知识库检索结果"""
    if not results:
        return "未找到相关知识库内容"
    formatted = []
    for i, r in enumerate(results, 1):
        text = r.get("data_text", "") or ""
        heading = r.get("heading", "") or ""
        score = r.get("score", r.get("similarity", 0))
        doc_id = r.get("doc_id", "") or ""
        chunk_order = r.get("chunk_order", 0)
        block = f"【知识库检索结果 {i}】(相关性: {score:.2f})"
        if heading:
            block += f"\n标题: {heading}"
        if doc_id:
            block += f"\n文档ID: {doc_id}"
        block += f"\n位置: 第{chunk_order}块"
        block += f"\n内容: {text[:800]}{'...[内容已截断]' if len(text) > 800 else ''}\n---"
        formatted.append(block)
    # 引用来源约束：检索材料仅作改写素材，具体事实（数字、证书编号、有效期等）不得凭空编造
    formatted.append("提示: 以上资料可改写润色后采用,但不得自行编造其中的具体数字、证书编号、有效期等事实;未出现的具体事实一律标 [待补充]。")
    return "\n".join(formatted)


def _handle_search_knowledge(store: _TechStore, params: SearchKnowledgeParams) -> ToolResult:
    query = (params.query or "").strip()
    if not query:
        return ToolResult(text_result_for_llm="检索关键词不能为空", result_type="failure")
    if not store.collection_names:
        return ToolResult(text_result_for_llm="未配置知识库，无法检索", result_type="failure")
    try:
        # 0. 投标术语同义词扩展
        expanded_query = _expand_bid_terms(query)
        # 1. 生成向量
        query_vector = store.embedding_model.embed_query(expanded_query)
        # 2. 各集合向量检索（多取一些用于后续合并）
        all_results = []
        for collection in store.collection_names:
            results = store.searcher.search(
                collection_name=collection,
                query_text=expanded_query,
                query_vector=query_vector,
                top_k=params.top_k * 3,
                similarity_threshold=0.1,
            )
            for r in results:
                r["collection"] = collection
            all_results.extend(results)
        if not all_results:
            return ToolResult(text_result_for_llm="未检索到相关知识库内容", result_type="success")
        # 3. 父子上下文合并
        merged_results = []
        for collection in store.collection_names:
            coll_results = [r for r in all_results if r.get("collection") == collection]
            if coll_results:
                merged = store.parent_child_retriever.retrieve_with_parent_context(
                    collection_name=collection,
                    chunks=coll_results,
                    top_k=params.top_k * 2,
                    similarity_threshold=0.1,
                )
                merged_results.extend(merged)
        final_results = merged_results if merged_results else all_results
        # 4. 排序并先整体剔除 tender 招标全文再截取 top_k(剔除后由更低位次非招标结果补足),
        #    最后格式化输出(优先 final_score(BM25 融合后);无 rerank/父子合并结果回退 score)
        final_results.sort(key=lambda x: x.get("final_score", x.get("score", x.get("similarity", 0))), reverse=True)
        body = _format_knowledge_results(drop_tender_doc_results(final_results)[: params.top_k])
        return ToolResult(text_result_for_llm=body, result_type="success")
    except Exception as e:
        logger.error(f"[search_knowledge] 知识库检索失败: {e}", exc_info=True)
        return ToolResult(text_result_for_llm=f"知识库检索失败: {str(e)}", result_type="failure")


def _handle_query_gallery_images(store: _TechStore, params: QueryGalleryImagesParams) -> ToolResult:
    if not store.gallery_id:
        return ToolResult(text_result_for_llm="未配置图库，无法查询图片", result_type="failure")
    # sync_to_async 线程的 MySQL 连接可能陈旧超时，先清理避免 "Server has gone away"
    close_old_connections()
    try:
        from media_gallery.models import GalleryImage

        query = GalleryImage.objects.filter(gallery_id=store.gallery_id)
        keywords = [k.strip() for k in (params.keywords or "").split(",") if k.strip()]
        for kw in keywords:
            query = query.filter(title__icontains=kw)
        images = list(query[: params.top_k])
        if not images:
            hint = f"（关键词: {params.keywords}）" if params.keywords else ""
            return ToolResult(text_result_for_llm=f"未找到匹配的图片{hint}", result_type="success")
        parts = ["【可用图片】"]
        for img in images:
            url = get_file_url(img.file_list) if img.file_list else ""
            parts.append(f"- 图片名称: {img.title or ''}\n- 图片链接: {url}")
        return ToolResult(text_result_for_llm="\n".join(parts), result_type="success")
    except Exception as e:
        logger.error(f"[query_gallery_images] 图库查询失败: {e}", exc_info=True)
        return ToolResult(text_result_for_llm=f"图库查询失败: {str(e)}", result_type="failure")
