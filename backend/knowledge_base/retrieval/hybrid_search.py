"""
混合检索器

结合向量检索和关键词检索，融合后经 BM25 重排(关键词加权)：
- 向量权重: 默认 0.7（环境变量 HYBRID_VECTOR_WEIGHT）
- 关键词权重: 默认 0.3（环境变量 HYBRID_TERM_WEIGHT）

参考实现：backend/ragflow1/rag/nlp/search.py (Dealer.search)
"""

import os
import re
from typing import List, Dict, Optional, Tuple
import logging

from knowledge_base.retrieval.reranker import BM25Reranker

logger = logging.getLogger(__name__)


class HybridSearcher:
    """
    混合检索器

    结合向量检索和关键词检索，通过加权融合提升检索效果
    """

    def __init__(self, milvus_client):
        """
        初始化混合检索器

        Args:
            milvus_client: Milvus 客户端实例
        """
        self.milvus_client = milvus_client
        # 向量/关键词权重从环境变量读取，默认 0.7 / 0.3
        self.vector_weight = float(os.getenv("HYBRID_VECTOR_WEIGHT", "0.7"))
        self.term_weight = float(os.getenv("HYBRID_TERM_WEIGHT", "0.3"))
        self._reranker = BM25Reranker()

    def search(
        self,
        collection_name: str,
        query_text: str,
        query_vector: List[float],
        top_k: int = 10,
        similarity_threshold: float = 0.1,
        filters: Dict = None,
        vector_field: str = "data_vector",
        output_fields: List[str] = None
    ) -> List[Dict]:
        """
        混合检索入口

        Args:
            collection_name: Milvus 集合名
            query_text: 原始查询文本
            query_vector: 查询向量
            top_k: 返回数量
            similarity_threshold: 相似度阈值
            filters: 过滤条件（如 doc_id, kb_id 等）
            vector_field: 向量字段名
            output_fields: 输出字段列表

        Returns:
            List[Dict]: 检索结果列表
        """
        if output_fields is None:
            output_fields = [
                "document_id", "data_text", "doc_id", "mom_id",
                "chunk_order", "heading", "keywords", "important_kwd",
                "level_int", "tag_kwd", "root_id"
            ]

        # 1. 向量检索（多取一些用于融合）
        vector_results = self._vector_search(
            collection_name,
            query_vector,
            top_k * 2,
            filters,
            vector_field,
            output_fields
        )

        # 2. 关键词检索
        term_results = self._term_search(
            collection_name,
            query_text,
            top_k * 2,
            filters,
            output_fields
        )

        # 3. 融合结果 + BM25 重排(关键词加权)
        fused_results = self._fusion(
            vector_results,
            term_results,
            top_k * 2
        )
        try:
            reranked = self._reranker.rerank(
                query_text, fused_results,
                vector_weight=self.vector_weight, term_weight=self.term_weight)
            fused_results = reranked
        except Exception:
            # rerank 失败不影响主流程,退回融合结果
            logger.exception("BM25 rerank failed, fallback to fused results")

        # 4. 过滤和返回(final_score 为 BM25 融合后得分,与排序键一致;
        #    仅有关键词命中(向量 miss)的条目 vector_score=0、score 偏低,
        #    若按 score 过滤会被 0.1 阈值滤掉,丢失 BM25 本要召回的结果)
        filtered_results = [
            r for r in fused_results
            if r.get('final_score', r.get('score', 0)) >= similarity_threshold
        ][:top_k]

        return filtered_results

    def _vector_search(
        self,
        collection: str,
        query_vector: List[float],
        limit: int,
        filters: Optional[Dict],
        vector_field: str,
        output_fields: List[str]
    ) -> List[Dict]:
        """
        向量检索

        Args:
            collection: 集合名
            query_vector: 查询向量
            limit: 返回数量
            filters: 过滤条件
            vector_field: 向量字段名
            output_fields: 输出字段

        Returns:
            List[Dict]: 向量检索结果
        """
        try:
            search_params = {
                "collection_name": collection,
                "data": [query_vector],
                "limit": limit,
                "output_fields": output_fields
            }

            if filters:
                search_params["filter"] = self._build_filter(filters)

            results = self.milvus_client.search(**search_params)

            return [{
                'document_id': r.id,
                'score': 1 - r.distance,
                'data_text': r.entity.get('data_text', ''),
                'doc_id': r.entity.get('doc_id', ''),
                'mom_id': r.entity.get('mom_id', ''),
                'chunk_order': r.entity.get('chunk_order', 0),
                'heading': r.entity.get('heading', ''),
                'level_int': r.entity.get('level_int', 0),
                'keywords': r.entity.get('keywords', ''),
                'important_kwd': r.entity.get('important_kwd', ''),
                'tag_kwd': r.entity.get('tag_kwd', ''),
            } for r in results[0]]

        except Exception as e:
            logger.error(f"向量检索失败: {e}")
            return []

    def _term_search(
        self,
        collection: str,
        query_text: str,
        limit: int,
        filters: Optional[Dict],
        output_fields: List[str]
    ) -> List[Dict]:
        """
        关键词检索（基于 Milvus 标量字段 like 模糊匹配 + 词频打分）

        注：Milvus like 模式匹配对 "%kw%" 中间匹配会扫描全集合，
        数据量较大时建议接入 Elasticsearch/Infinity 等专用全文检索引擎。
        """
        keywords = self._extract_keywords(query_text)
        if not keywords:
            return []

        base_filter = self._build_filter(filters)
        results = []
        doc_index = {}  # doc_id -> results 中的下标，用于多关键词命中时更新最高分

        for kw in keywords[:5]:  # 限制关键词数量，控制查询成本
            # 转义双引号，防止破坏 filter 表达式
            safe_kw = kw.replace('"', '')
            if not safe_kw:
                continue
            try:
                expr = f'data_text like "%{safe_kw}%"'
                if base_filter:
                    expr = f'{base_filter} and {expr}'
                hits = self.milvus_client.query(
                    collection_name=collection,
                    filter=expr,
                    output_fields=output_fields,
                    limit=limit
                )
                for hit in hits:
                    doc_id = hit.get('document_id')
                    if doc_id is None:
                        continue
                    # 同一实体被多个关键词命中时，取最高得分
                    text = hit.get('data_text', '') or ''
                    term_score = min(text.count(safe_kw) / 10.0, 1.0)
                    if doc_id in doc_index:
                        idx = doc_index[doc_id]
                        results[idx]['score'] = max(results[idx].get('score', 0), term_score)
                        continue
                    doc_index[doc_id] = len(results)
                    hit['score'] = term_score
                    results.append(hit)
            except Exception as e:
                logger.error(f"关键词检索失败: kw={kw}, error={e}")

        return results

    def _fusion(
        self,
        vector_results: List[Dict],
        term_results: List[Dict],
        top_k: int
    ) -> List[Dict]:
        """
        结果融合

        使用加权求和融合:
        score = vector_weight * vector_score + term_weight * term_score

        Args:
            vector_results: 向量检索结果
            term_results: 关键词检索结果
            top_k: 返回数量

        Returns:
            List[Dict]: 融合后的结果
        """
        # 构建结果映射
        result_map = {}

        # 添加向量结果
        for r in vector_results:
            doc_id = r['document_id']
            r['vector_score'] = r.pop('score', 0)
            r['term_score'] = 0
            r['score'] = self.vector_weight * r['vector_score']
            result_map[doc_id] = r

        # 合并关键词结果
        for r in term_results:
            doc_id = r['document_id']
            r['term_score'] = r.pop('score', 0)
            if doc_id in result_map:
                result_map[doc_id]['term_score'] = r['term_score']
                result_map[doc_id]['score'] += self.term_weight * r['term_score']
            else:
                r['vector_score'] = 0
                r['score'] = self.term_weight * r['term_score']
                result_map[doc_id] = r

        # 排序并返回
        sorted_results = sorted(
            result_map.values(),
            key=lambda x: x.get('score', 0),
            reverse=True
        )

        return sorted_results[:top_k]

    def _extract_keywords(self, text: str) -> List[str]:
        """
        提取关键词

        简单实现：去除停用词后保留长词

        Args:
            text: 查询文本

        Returns:
            List[str]: 关键词列表
        """
        if not text:
            return []

        # 停用词
        stopwords = {
            '的', '了', '在', '是', '我', '有', '和', '就', '不', '人',
            '都', '一', '一个', '上', '也', '很', '到', '说', '要', '去',
            '你', '会', '着', '没有', '看', '好', '自己', '这', '那',
            '它', '他', '她', '们', '这个', '那个', '什么', '怎么',
            '为', '为了', '与', '和', '或', '或', '但', '但是', '如果',
        }

        # 提取中英文词（去重停用词集合，避免重复匹配）
        stopwords = {s for s in stopwords}
        chinese_words = re.findall(r'[\u4e00-\u9fff]+', text.lower())
        english_words = re.findall(r'[a-zA-Z]+', text.lower())

        # 过滤
        chinese_keywords = [w for w in chinese_words if len(w) >= 2 and w not in stopwords]
        english_keywords = [w for w in english_words if len(w) >= 2 and w not in stopwords]

        return chinese_keywords + english_keywords

    def _build_filter(self, filters: Dict) -> str:
        """
        构建 Milvus 过滤表达式

        Args:
            filters: 过滤条件字典

        Returns:
            str: Milvus filter 表达式
        """
        if not filters:
            return None

        exprs = []
        for key, value in filters.items():
            if value is None:
                continue

            if isinstance(value, list):
                # 列表值使用 in
                value_str = ', '.join(f'"{v}"' for v in value)
                exprs.append(f'{key} in [{value_str}]')
            elif isinstance(value, str):
                exprs.append(f'{key} == "{value}"')
            elif isinstance(value, (int, float, bool)):
                exprs.append(f'{key} == {value}')
            else:
                exprs.append(f'{key} == "{value}"')

        return " and ".join(exprs)


class SimpleVectorSearcher:
    """
    简单向量检索器

    当不需要混合检索时使用
    """

    def __init__(self, milvus_client):
        self.milvus_client = milvus_client

    def search(
        self,
        collection_name: str,
        query_vector: List[float],
        top_k: int = 10,
        filters: Dict = None,
        output_fields: List[str] = None
    ) -> List[Dict]:
        """
        简单向量检索

        Args:
            collection_name: 集合名
            query_vector: 查询向量
            top_k: 返回数量
            filters: 过滤条件
            output_fields: 输出字段

        Returns:
            List[Dict]: 检索结果
        """
        if output_fields is None:
            output_fields = ["document_id", "data_text", "doc_id", "heading"]

        search_params = {
            "collection_name": collection_name,
            "data": [query_vector],
            "limit": top_k,
            "output_fields": output_fields
        }

        if filters:
            search_params["filter"] = self._build_filter(filters)

        try:
            results = self.milvus_client.search(**search_params)

            return [{
                'document_id': r.id,
                'score': 1 - r.distance,
                'data_text': r.entity.get('data_text', ''),
                'doc_id': r.entity.get('doc_id', ''),
                'heading': r.entity.get('heading', ''),
                'chunk_order': r.entity.get('chunk_order', 0),
            } for r in results[0]]

        except Exception as e:
            logger.error(f"向量检索失败: {e}")
            return []

    def _build_filter(self, filters: Dict) -> str:
        """构建过滤表达式"""
        if not filters:
            return None

        exprs = []
        for key, value in filters.items():
            if value is None:
                continue
            if isinstance(value, list):
                value_str = ', '.join(f'"{v}"' for v in value)
                exprs.append(f'{key} in [{value_str}]')
            elif isinstance(value, str):
                exprs.append(f'{key} == "{value}"')
            else:
                exprs.append(f'{key} == {value}')

        return " and ".join(exprs)
