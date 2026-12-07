"""
父子 Chunk 检索器

机制：
1. 精确匹配子 Chunk（向量检索）
2. 匹配后用父 Chunk 完整上下文替代
3. 保持检索精确性的同时提供完整上下文

参考实现：backend/ragflow1/rag/nlp/search.py (Dealer.retrieval_by_children)
"""

from collections import defaultdict
from typing import List, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class ParentChildRetriever:
    """
    父子 Chunk 检索器

    设计理念：
    - 子 Chunk 用于精确检索（更细的粒度，更高的相关性）
    - 父 Chunk 用于提供完整上下文
    - 通过 mom_id 建立父子关系

    使用流程：
    1. 检索阶段：精确匹配子 Chunk
    2. 合并阶段：用父 Chunk 替代子 Chunk 并提供完整上下文
    """

    def __init__(self, milvus_client):
        """
        初始化父子 Chunk 检索器

        Args:
            milvus_client: Milvus 客户端实例
        """
        self.milvus_client = milvus_client

    def retrieve_with_parent_context(
        self,
        collection_name: str,
        chunks: List[Dict],
        top_k: int = 5,
        similarity_threshold: float = 0.1
    ) -> List[Dict]:
        """
        检索并合并父子上下文

        Args:
            collection_name: 集合名
            chunks: 子 Chunk 检索结果
            top_k: 每组最多返回的子 Chunk 数
            similarity_threshold: 相似度阈值

        Returns:
            List[Dict]: 合并后的结果
        """
        if not chunks:
            return []

        # 1. 分离有父子关系和无父子关系的 chunk
        child_chunks = []   # 有 mom_id 的
        regular_chunks = []  # 无 mom_id 的

        for chunk in chunks:
            if chunk.get('mom_id'):
                child_chunks.append(chunk)
            else:
                regular_chunks.append(chunk)

        # 2. 按 parent_id (mom_id) 分组子 chunk
        parent_groups = defaultdict(list)
        for chunk in child_chunks:
            mom_id = chunk['mom_id']
            if mom_id:
                parent_groups[mom_id].append(chunk)

        # 3. 获取父 Chunk 并合并
        merged_results = []

        for mom_id, siblings in parent_groups.items():
            parent_chunk = self._get_parent_chunk(collection_name, mom_id)

            if parent_chunk:
                # 计算组内平均相似度（兼容 vector 检索返回的 score 键）
                avg_similarity = sum(
                    c.get('score', c.get('similarity', 0)) for c in siblings
                ) / len(siblings)

                # 构建合并结果
                merged_chunk = {
                    'chunk_id': parent_chunk.get('document_id', mom_id),
                    'data_text': parent_chunk.get('data_text', ''),
                    'heading': parent_chunk.get('heading', ''),
                    'doc_id': parent_chunk.get('doc_id', ''),
                    'similarity': avg_similarity,
                    'vector_similarity': avg_similarity,
                    'term_similarity': 0,
                    'child_count': len(siblings),
                    'is_merged': True,
                    'children': siblings,
                    'level_int': parent_chunk.get('level_int', 0),
                    'chunk_order': parent_chunk.get('chunk_order', 0),
                }
                merged_results.append(merged_chunk)
            else:
                # 父 chunk 不存在，退化为普通 chunk
                logger.warning(f"Parent chunk not found: mom_id={mom_id}")
                merged_results.extend(siblings)

        # 4. 加入无父子关系的 chunk
        merged_results.extend(regular_chunks)

        # 5. 过滤和排序（兼容 vector 检索返回的 score 键）
        filtered_results = [
            r for r in merged_results
            if r.get('score', r.get('similarity', 0)) >= similarity_threshold
        ]

        filtered_results.sort(
            key=lambda x: (x.get('is_merged', False), x.get('score', x.get('similarity', 0))),
            reverse=True
        )

        return filtered_results[:top_k]

    def _get_parent_chunk(self, collection_name: str, parent_id: str) -> Optional[Dict]:
        """
        获取父 Chunk

        Args:
            collection_name: 集合名
            parent_id: 父 Chunk ID（mom_id）

        Returns:
            Optional[Dict]: 父 Chunk 数据，不存在时返回 None
        """
        try:
            # 构建过滤条件
            # 注意：parent_id 存储在 mom_id 字段中
            results = self.milvus_client.query(
                collection_name=collection_name,
                filter=f'mom_id == "{parent_id}"',
                output_fields=[
                    "document_id", "data_text", "doc_id", "heading",
                    "level_int", "chunk_order"
                ],
                limit=1
            )

            if results:
                return results[0]
            return None

        except Exception as e:
            logger.error(f"获取父 Chunk 失败: mom_id={parent_id}, error={e}")
            return None

    def retrieve_only_children(
        self,
        collection_name: str,
        chunks: List[Dict],
        top_k: int = 10,
        similarity_threshold: float = 0.1
    ) -> List[Dict]:
        """
        仅返回子 Chunk（不合并父上下文）

        适用于需要精确匹配的场景

        Args:
            collection_name: 集合名
            chunks: 检索结果
            top_k: 返回数量
            similarity_threshold: 相似度阈值

        Returns:
            List[Dict]: 子 Chunk 列表
        """
        # 过滤有 mom_id 的 chunk（兼容 vector 检索返回的 score 键）
        child_chunks = [
            c for c in chunks
            if c.get('mom_id') and c.get('score', c.get('similarity', 0)) >= similarity_threshold
        ]

        # 按相似度排序
        child_chunks.sort(key=lambda x: x.get('score', x.get('similarity', 0)), reverse=True)

        return child_chunks[:top_k]

    def retrieve_with_full_context(
        self,
        collection_name: str,
        chunks: List[Dict],
        top_k: int = 5
    ) -> List[Dict]:
        """
        返回完整上下文（父 Chunk + 所有子 Chunk）

        适用于需要全面了解某个主题的场景

        Args:
            collection_name: 集合名
            chunks: 检索结果
            top_k: 返回数量

        Returns:
            List[Dict]: 包含完整上下文的结果
        """
        if not chunks:
            return []

        # 按 doc_id 分组
        doc_groups = defaultdict(list)
        for chunk in chunks:
            doc_id = chunk.get('doc_id', 'unknown')
            doc_groups[doc_id].append(chunk)

        results = []

        for doc_id, doc_chunks in doc_groups.items():
            # 获取该文档的根 Chunk
            root_chunks = self._get_root_chunks(collection_name, doc_id)

            for root in root_chunks:
                # 收集所有子 Chunk
                all_children = self._get_all_children(collection_name, root.get('document_id'))

                if all_children:
                    # 计算平均相似度（兼容 score 键）
                    avg_sim = sum(c.get('score', c.get('similarity', 0)) for c in all_children) / len(all_children)

                    results.append({
                        'chunk_id': root.get('document_id'),
                        'data_text': root.get('data_text', ''),
                        'heading': root.get('heading', ''),
                        'doc_id': doc_id,
                        'similarity': avg_sim,
                        'child_count': len(all_children),
                        'is_merged': True,
                        'children': all_children,
                    })

        # 排序并返回（兼容 score 键）
        results.sort(key=lambda x: x.get('score', x.get('similarity', 0)), reverse=True)
        return results[:top_k]

    def _get_root_chunks(self, collection_name: str, doc_id: str) -> List[Dict]:
        """获取文档的根 Chunk"""
        try:
            results = self.milvus_client.query(
                collection_name=collection_name,
                filter=f'doc_id == "{doc_id}" and (root_id is null or root_id == "")',
                output_fields=["document_id", "data_text", "heading", "level_int"],
                limit=10
            )
            return results or []
        except Exception as e:
            logger.error(f"获取根 Chunk 失败: doc_id={doc_id}, error={e}")
            return []

    def _get_all_children(self, collection_name: str, parent_id: str) -> List[Dict]:
        """获取所有子 Chunk"""
        try:
            results = self.milvus_client.query(
                collection_name=collection_name,
                filter=f'mom_id == "{parent_id}"',
                output_fields=["document_id", "data_text", "heading"],
                limit=100
            )
            return results or []
        except Exception as e:
            logger.error(f"获取子 Chunk 失败: parent_id={parent_id}, error={e}")
            return []


class ChunkMerger:
    """
    Chunk 合并工具

    用于将多个相关的 Chunk 合并为一个完整的上下文
    """

    @staticmethod
    def merge_chunks(chunks: List[Dict], separator: str = "\n\n") -> str:
        """
        合并多个 Chunk 的文本

        Args:
            chunks: Chunk 列表
            separator: 分隔符

        Returns:
            str: 合并后的文本
        """
        if not chunks:
            return ""

        texts = [c.get('data_text', '') for c in chunks]
        return separator.join(texts)

    @staticmethod
    def merge_by_heading(chunks: List[Dict]) -> Dict[str, List[Dict]]:
        """
        按标题将 Chunk 分组

        Args:
            chunks: Chunk 列表

        Returns:
            Dict[str, List[Dict]]: 按标题分组的 chunks
        """
        groups = defaultdict(list)

        for chunk in chunks:
            heading = chunk.get('heading', 'unknown')
            groups[heading].append(chunk)

        return dict(groups)

    @staticmethod
    def merge_by_doc(chunks: List[Dict]) -> Dict[str, List[Dict]]:
        """
        按文档将 Chunk 分组

        Args:
            chunks: Chunk 列表

        Returns:
            Dict[str, List[Dict]]: 按文档分组的 chunks
        """
        groups = defaultdict(list)

        for chunk in chunks:
            doc_id = chunk.get('doc_id', 'unknown')
            groups[doc_id].append(chunk)

        return dict(groups)
