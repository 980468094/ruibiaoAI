"""
基于 Token 数量的切分器（降级方案）

当文档结构不明显或无法使用标题切分时使用此方案

参考：backend/ragflow1/rag/flow/chunker/token_chunker.py
"""

import re
from typing import List

from knowledge_base.chunker.base_chunker import BaseChunker, ChunkResult


class TokenChunker(BaseChunker):
    """
    基于 Token 数量的切分器

    参数：
    - chunk_token_size: 每块目标 token 数（默认 512）
    - overlapped_percent: 重叠百分比（默认 0，不重叠）
    - delimiter: 主要分隔符（默认 '\n'）
    - children_delimiters: 子块分隔符列表
    """

    def __init__(self, config: dict = None):
        super().__init__(config)
        self.chunk_token_size = self.config.get('chunk_token_size', 512)
        self.overlapped_percent = self.config.get('overlapped_percent', 0)
        self.delimiter = self.config.get('delimiter', '\n')
        # 子块分隔符：不包含空格，避免英文单词被拆碎
        self.children_delimiters = self.config.get('children_delimiters', ['\n\n', '\n', '。', '；'])

    def chunk(self, text: str, file_name: str = "") -> List[ChunkResult]:
        """
        执行基于 Token 的切分

        Args:
            text: 待切分文本
            file_name: 文件名（可选）

        Returns:
            List[ChunkResult]: 切分结果
        """
        if not text or not text.strip():
            return []

        chunks = []

        # 1. 先按 delimiter 分割文本
        segments = self._split_by_primary_delimiter(text)

        # 2. 按 token 数量合并
        current_segments = []
        current_tokens = 0

        for segment in segments:
            segment_tokens = self.num_tokens(segment)

            # 如果加上这个 segment 会超过限制，且当前有内容
            if current_tokens + segment_tokens > self.chunk_token_size and current_segments:
                # 保存当前 chunk
                chunk_text = self.delimiter.join(current_segments)
                chunks.append(ChunkResult(
                    text=chunk_text,
                    level=0,
                    chunk_order=len(chunks)
                ))

                # 处理重叠
                if self.overlapped_percent > 0:
                    overlap_count = int(len(current_segments) * self.overlapped_percent / 100)
                    current_segments = current_segments[-overlap_count:] if overlap_count > 0 else []
                    current_tokens = sum(self.num_tokens(s) for s in current_segments)
                else:
                    current_segments = []
                    current_tokens = 0

            current_segments.append(segment)
            current_tokens += segment_tokens

        # 处理最后一块
        if current_segments:
            chunk_text = self.delimiter.join(current_segments)
            chunks.append(ChunkResult(
                text=chunk_text,
                level=0,
                chunk_order=len(chunks)
            ))

        # 3. 如果配置了 children_delimiters，进一步切分
        if self.children_delimiters:
            chunks = self._split_by_children_delimiters(chunks)

        return chunks

    def _split_by_primary_delimiter(self, text: str) -> List[str]:
        """
        按主要分隔符分割文本

        Args:
            text: 文本

        Returns:
            List[str]: 分割后的片段
        """
        if not self.delimiter:
            return [text]

        escaped = re.escape(self.delimiter)
        parts = re.split(escaped, text)

        # 保留分隔符在每个片段中
        result = []
        for i, part in enumerate(parts):
            part = part.strip()
            if not part:
                continue

            # 在非最后一片段后添加分隔符
            if i < len(parts) - 1:
                result.append(part)
            else:
                if part:
                    result.append(part)

        return result

    def _split_by_children_delimiters(self, chunks: List[ChunkResult]) -> List[ChunkResult]:
        """
        使用子分隔符进一步切分 chunk

        参考：RagFlow _split_chunk_docs_by_children

        Args:
            chunks: 已切分的 chunks

        Returns:
            List[ChunkResult]: 进一步切分后的 chunks
        """
        if not self.children_delimiters:
            return chunks

        # 按长度降序排列
        sorted_delimiters = sorted(self.children_delimiters, key=len, reverse=True)

        all_chunks = []

        for chunk in chunks:
            # 如果是 text 类型，尝试进一步切分
            if chunk.doc_type == 'text':
                split_texts = self.split_by_delimiters(chunk.text, sorted_delimiters)

                for text in split_texts:
                    if not text.strip():
                        continue

                    # 设置 mom (mother) 关联
                    child = ChunkResult(
                        text=text,
                        heading=chunk.heading,
                        level=chunk.level,
                        parent_text=chunk.text,  # 记录原始父文本
                        keywords=chunk.keywords,
                        important_keywords=chunk.important_keywords,
                        chunk_order=len(all_chunks),
                        doc_type='text'
                    )
                    all_chunks.append(child)
            else:
                # 非文本类型（表格、图片等）直接保留
                chunk.chunk_order = len(all_chunks)
                all_chunks.append(chunk)

        return all_chunks


class NaiveChunker(BaseChunker):
    """
    朴素切分器（最简单的固定大小切分）

    作为最后的降级方案
    """

    def __init__(self, config: dict = None):
        super().__init__(config)
        self.chunk_size = self.config.get('chunk_size', 500)  # 字符数
        self.chunk_overlap = self.config.get('chunk_overlap', 50)  # 重叠字符数

    def chunk(self, text: str, file_name: str = "") -> List[ChunkResult]:
        """
        执行固定大小切分

        Args:
            text: 待切分文本
            file_name: 文件名

        Returns:
            List[ChunkResult]: 切分结果
        """
        if not text:
            return []

        chunks = []
        start = 0
        text_length = len(text)

        while start < text_length:
            end = start + self.chunk_size
            chunk_text = text[start:end]

            chunks.append(ChunkResult(
                text=chunk_text,
                level=0,
                chunk_order=len(chunks)
            ))

            # 移动窗口（考虑重叠）；防止 chunk_overlap >= chunk_size 时死循环
            next_start = end - self.chunk_overlap
            if next_start <= start:
                next_start = start + 1
            start = next_start
            if start >= text_length:
                break

        return chunks
