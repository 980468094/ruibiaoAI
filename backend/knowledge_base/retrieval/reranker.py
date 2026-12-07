"""
重排序器

实现机制：
1. 关键词匹配特征
2. 标题命中加权
3. PageRank 特征（可选）
4. Tag 特征（可选）

参考实现：backend/ragflow1/rag/nlp/search.py (Dealer.rerank)
"""

import re
from typing import List, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class Reranker:
    """
    重排序器

    基于关键词权重和特征对检索结果进行重排序

    关键词权重配置：
    - content: 1.0 (正文命中)
    - title: 2.0 (标题命中)
    - important: 5.0 (重要关键词命中)
    - question: 6.0 (查询关键词命中)
    """

    # 关键词权重配置
    KEYWORD_WEIGHTS = {
        'content': 1.0,
        'title': 2.0,
        'important': 5.0,
        'question': 6.0,
    }

    def __init__(self, milvus_client=None):
        """
        初始化重排序器

        Args:
            milvus_client: Milvus 客户端（可选，用于获取额外特征）
        """
        self.milvus_client = milvus_client

    def rerank(
        self,
        query: str,
        chunks: List[Dict],
        vector_weight: float = 0.3,
        term_weight: float = 0.7,
        rank_features: Dict = None
    ) -> List[Dict]:
        """
        重排序

        Args:
            query: 原始查询
            chunks: 初始检索结果
            vector_weight: 向量相似度权重
            term_weight: 关键词匹配权重
            rank_features: 额外排序特征（如 PageRank）

        Returns:
            List[Dict]: 重排序后的结果
        """
        if not chunks:
            return []

        # 1. 提取查询关键词
        query_keywords = self._tokenize_query(query)

        # 2. 计算每个 chunk 的得分
        scored_chunks = []
        for chunk in chunks:
            score = self._calculate_chunk_score(
                chunk, query_keywords, vector_weight, term_weight
            )

            # 3. 加入 PageRank 和 Tag 特征
            if rank_features:
                score += self._apply_rank_features(chunk, rank_features)

            chunk['final_score'] = score
            scored_chunks.append(chunk)

        # 4. 按得分排序
        scored_chunks.sort(key=lambda x: x.get('final_score', 0), reverse=True)

        return scored_chunks

    def _tokenize_query(self, query: str) -> List[str]:
        """
        查询分词

        简单实现，实际应使用专业分词器

        Args:
            query: 查询文本

        Returns:
            List[str]: 关键词列表
        """
        if not query:
            return []

        # 停用词
        stopwords = {
            '的', '了', '在', '是', '我', '有', '和', '就', '不', '人',
            '都', '一', '一个', '上', '也', '很', '到', '说', '要', '去',
            '你', '会', '着', '没有', '看', '好', '自己', '这', '那',
            '它', '他', '她', '们', '这个', '那个', '什么', '怎么',
            '为', '为了', '与', '和', '或', '或', '但', '但是', '如果',
        }

        # 提取中英文词
        chinese_words = re.findall(r'[\u4e00-\u9fff]+', query.lower())
        english_words = re.findall(r'[a-zA-Z]+', query.lower())

        # 过滤停用词和短词
        keywords = [
            w for w in chinese_words + english_words
            if len(w) >= 2 and w not in stopwords
        ]

        return keywords

    def _calculate_chunk_score(
        self,
        chunk: Dict,
        query_keywords: List[str],
        vector_weight: float,
        term_weight: float
    ) -> float:
        """
        计算 chunk 得分

        Args:
            chunk: Chunk 数据
            query_keywords: 查询关键词
            vector_weight: 向量权重
            term_weight: 关键词权重

        Returns:
            float: 综合得分
        """
        # 1. 向量相似度得分（优先取融合前原始 vector_score，避免 vector_weight 被二次加权）
        vector_sim = chunk.get('vector_score', chunk.get('vector_similarity', chunk.get('score', chunk.get('similarity', 0))))
        vector_score = vector_weight * vector_sim

        # 2. 关键词匹配得分
        term_score = self._calculate_term_score(chunk, query_keywords)
        term_score = term_weight * term_score

        return vector_score + term_score

    def _calculate_term_score(self, chunk: Dict, query_keywords: List[str]) -> float:
        """
        计算关键词匹配得分

        Args:
            chunk: Chunk 数据
            query_keywords: 查询关键词

        Returns:
            float: 关键词匹配得分
        """
        if not query_keywords:
            return 0

        # 获取 chunk 各部分文本
        content = chunk.get('data_text', '').lower()
        heading = chunk.get('heading', '').lower()
        important_kwd = chunk.get('important_kwd', [])
        tag_kwd = chunk.get('tag_kwd', [])

        # 处理字符串类型的关键词列表
        if isinstance(important_kwd, str):
            important_kwd = [k.strip() for k in important_kwd.split(',') if k.strip()]
        if isinstance(tag_kwd, str):
            tag_kwd = [k.strip() for k in tag_kwd.split(',') if k.strip()]

        scores = []
        matched_types = set()

        for kw in query_keywords:
            kw_lower = kw.lower()

            # 检查标题命中
            if kw_lower in heading:
                scores.append(self.KEYWORD_WEIGHTS['title'])
                matched_types.add('title')
            # 检查内容命中
            elif kw_lower in content:
                scores.append(self.KEYWORD_WEIGHTS['content'])
                matched_types.add('content')
            # 检查重要关键词命中
            elif any(kw_lower in k.lower() for k in important_kwd if k):
                scores.append(self.KEYWORD_WEIGHTS['important'])
                matched_types.add('important')
            # 检查 Tag 命中
            elif any(kw_lower in t.lower() for t in tag_kwd if t):
                scores.append(self.KEYWORD_WEIGHTS['important'])
                matched_types.add('tag')

        if not scores:
            return 0

        # 返回平均得分乘以匹配类型加成
        base_score = sum(scores) / len(query_keywords)

        # 匹配类型加成：同时匹配多种类型时加分
        type_bonus = len(matched_types) * 0.1

        return base_score + type_bonus

    def _apply_rank_features(self, chunk: Dict, rank_features: Dict) -> float:
        """
        应用 PageRank/Tag 特征

        Args:
            chunk: Chunk 数据
            rank_features: 排序特征配置

        Returns:
            float: 特征加分
        """
        score = 0

        # PageRank 特征
        if 'pagerank' in rank_features:
            pagerank = chunk.get('pagerank', 0)
            score += rank_features['pagerank'] * pagerank

        # Tag 特征
        if 'tag_features' in rank_features and chunk.get('tag_kwd'):
            query_tags = rank_features.get('query_tags', {})
            chunk_tags = chunk.get('tag_kwd', [])

            if isinstance(chunk_tags, str):
                chunk_tags = [k.strip() for k in chunk_tags.split(',') if k.strip()]

            for tag, weight in query_tags.items():
                if tag in chunk_tags:
                    score += weight * 10

        return score


class BM25Reranker:
    """
    BM25 风格的重排序器

    简化的 BM25 实现，用于关键词匹配评分
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        """
        初始化 BM25 reranker

        Args:
            k1: BM25 参数，控制词频饱和度
            b: BM25 参数，控制文档长度归一化
        """
        self.k1 = k1
        self.b = b

    def rerank(self, query: str, chunks: List[Dict],
               vector_weight: float = 0.3, term_weight: float = 0.7) -> List[Dict]:
        """
        BM25 重排序

        Args:
            query: 查询文本
            chunks: 待排序 chunks
            vector_weight: 向量权重
            term_weight: 关键词权重

        Returns:
            List[Dict]: 排序后的结果
        """
        if not chunks:
            return []

        query_terms = self._tokenize(query)
        # 平均文档长度除零保护（所有文档文本均为空时）
        avg_doc_len = sum(len(c.get('data_text', '')) for c in chunks) / len(chunks)
        avg_doc_len = max(avg_doc_len, 1)

        for chunk in chunks:
            doc_text = chunk.get('data_text', '').lower()
            doc_len = len(doc_text)

            # 计算 BM25 分数
            bm25_score = 0
            for term in query_terms:
                if term in doc_text:
                    tf = doc_text.count(term)
                    # 简化的 IDF（实际应该基于整个语料库计算）
                    idf = 1.0
                    bm25_score += idf * (tf * (self.k1 + 1)) / (tf + self.k1 * (1 - self.b + self.b * doc_len / avg_doc_len))

            # 混合打分（优先用融合前原始 vector_score，避免 vector_weight 被二次加权）
            vector_sim = chunk.get('vector_score', chunk.get('vector_similarity', chunk.get('score', chunk.get('similarity', 0))))
            chunk['final_score'] = vector_weight * vector_sim + term_weight * bm25_score

        return sorted(chunks, key=lambda x: x.get('final_score', 0), reverse=True)

    def _tokenize(self, text: str) -> List[str]:
        """简单分词"""
        if not text:
            return []
        chinese = re.findall(r'[\u4e00-\u9fff]+', text.lower())
        english = re.findall(r'[a-zA-Z]+', text.lower())
        return [w for w in chinese + english if len(w) >= 2]
