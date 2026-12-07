"""
父子关系 Chunk 切分器

核心机制（借鉴 RagFlow）：
1. 先用 TitleChunker 生成父 Chunk
2. 用 children_delimiter 切分为子 Chunk
3. 通过 mom_id 建立父子关系
4. 检索时精确匹配子 Chunk，回答时用父 Chunk 提供完整上下文

参考实现：backend/ragflow1/rag/flow/chunker/token_chunker.py (_split_chunk_docs_by_children)
"""

import hashlib
from typing import List

from knowledge_base.chunker.base_chunker import BaseChunker, ChunkResult
from knowledge_base.chunker.title_chunker import TitleChunker


class ParentChildChunker(BaseChunker):
    """
    父子关系 Chunk 切分器

    设计理念：
    - 子 Chunk 用于精确检索（更细的粒度，更高的相关性）
    - 父 Chunk 用于提供完整上下文（合并相关子块）
    - 通过 mom_id 建立父子关系

    使用场景：
    - 招标文件：按条款切分子块，但保留条款完整性
    - 产品手册：按参数项切分，但保留参数描述完整性
    - 技术文档：按章节切分，但保留技术方案完整性
    """

    def __init__(self, config: dict = None):
        super().__init__(config)
        # 基础切分器配置
        base_config = self.config.get('base_config', {})
        base_config.setdefault('method', 'group')
        self.base_chunker = TitleChunker(base_config)

        # 子块分隔符
        self.children_delimiter = self.config.get('children_delimiter', '\n\n')
        # 最小子块 token 数
        self.min_child_tokens = self.config.get('min_child_tokens', 64)
        # 是否创建父子关系
        self.create_parent_child = self.config.get('create_parent_child', True)

    def chunk(self, text: str, file_name: str = "") -> List[ChunkResult]:
        """
        执行父子 Chunk 切分

        Args:
            text: 待切分文本
            file_name: 文件名

        Returns:
            List[ChunkResult]: 包含父子关系的切分结果
        """
        # 1. 用基础切分器生成父 Chunk
        parent_chunks = self.base_chunker.chunk(text, file_name)

        if not parent_chunks:
            return []

        # 2. 如果不需要父子关系，直接返回父 Chunk
        if not self.create_parent_child:
            return parent_chunks

        # 3. 对每个父 Chunk 切分子 Chunk
        all_chunks = []
        for parent in parent_chunks:
            children = self._split_into_children(parent)

            if len(children) <= 1:
                # 只有一个子块，不需要建立父子关系
                all_chunks.append(parent)
            else:
                # 建立父子关系
                parent_id = self._generate_chunk_id(parent.text)

                for idx, child_text in enumerate(children):
                    if not child_text.strip():
                        continue

                    child_chunk = ChunkResult(
                        text=child_text,
                        heading=parent.heading,
                        level=parent.level,
                        parent_text=parent.text,  # 记录父文本
                        keywords=parent.keywords,
                        important_keywords=parent.important_keywords,
                        chunk_order=len(all_chunks),
                        doc_type=parent.doc_type
                    )

                    # 设置父子关系（通过特殊标记）
                    child_chunk.parent_id = parent_id
                    all_chunks.append(child_chunk)

                # 添加父 Chunk（作为完整上下文）
                parent.chunk_order = len(all_chunks)
                parent.is_parent = True
                all_chunks.append(parent)

        return all_chunks

    def _split_into_children(self, parent: ChunkResult) -> List[str]:
        """
        将父 Chunk 按分隔符切分为子 Chunk

        Args:
            parent: 父 Chunk

        Returns:
            List[str]: 子文本列表
        """
        text = parent.text
        delimiter = self.children_delimiter

        if not delimiter or not text:
            return [text]

        # 转义特殊字符
        import re
        escaped = re.escape(delimiter)
        parts = re.split(escaped, text)

        # 过滤空内容并合并过短的块
        children = []
        current = []

        for part in parts:
            part = part.strip()
            if not part:
                continue

            current.append(part)
            tokens = self.num_tokens('\n'.join(current))

            # 如果达到最小 token 数，创建一个子块
            if tokens >= self.min_child_tokens:
                children.append('\n'.join(current))
                current = []

        # 处理剩余内容
        if current:
            current_text = '\n'.join(current)
            if children and self.num_tokens(current_text) < self.min_child_tokens // 2:
                # 合并到最后一个子块
                children[-1] = children[-1] + '\n' + current_text
            else:
                children.append(current_text)

        return children if children else [text]

    def _generate_chunk_id(self, text: str) -> str:
        """
        生成 Chunk ID（基于文本的 hash）

        Args:
            text: Chunk 文本

        Returns:
            str: 唯一 ID
        """
        # 使用文本前100字符的hash作为ID
        return hashlib.md5(text[:100].encode('utf-8')).hexdigest()[:16]


class ParentChildChunkerWithConfig:
    """
    带配置的父子 Chunk 切分器工厂

    提供不同文档类型的预设配置
    """

    # 招标文件配置：按条款/章节切分，保留条款完整性
    TENDER_CONFIG = {
        'base_config': {
            'method': 'group',
            'min_group_tokens': 64,
            'max_group_tokens': 512,
        },
        'children_delimiter': '\n\n',
        'min_child_tokens': 64,
        'create_parent_child': True,
    }

    # 产品手册配置：按参数项切分
    PRODUCT_CONFIG = {
        'base_config': {
            'method': 'hierarchy',
            'hierarchy': 2,
        },
        'children_delimiter': '\n\n',
        'min_child_tokens': 32,
        'create_parent_child': True,
    }

    # 历史投标配置：按章节切分
    HISTORY_CONFIG = {
        'base_config': {
            'method': 'group',
            'min_group_tokens': 64,
            'max_group_tokens': 768,
        },
        'children_delimiter': '\n\n',
        'min_child_tokens': 64,
        'create_parent_child': True,
    }

    # 通用配置
    DEFAULT_CONFIG = {
        'base_config': {
            'method': 'group',
        },
        'children_delimiter': '\n',
        'min_child_tokens': 64,
        'create_parent_child': False,  # 降级方案不创建父子关系
    }

    @classmethod
    def create(cls, file_type: str = 'unknown', custom_config: dict = None) -> ParentChildChunker:
        """
        创建切分器

        Args:
            file_type: 文件类型
            custom_config: 自定义配置

        Returns:
            ParentChildChunker: 配置好的切分器
        """
        config_map = {
            'tender': cls.TENDER_CONFIG,
            'product': cls.PRODUCT_CONFIG,
            'history': cls.HISTORY_CONFIG,
        }

        config = config_map.get(file_type, cls.DEFAULT_CONFIG)

        if custom_config:
            # 深度合并
            config = cls._deep_merge(config, custom_config)

        return ParentChildChunker(config)

    @staticmethod
    def _deep_merge(base: dict, override: dict) -> dict:
        """深度合并字典"""
        result = base.copy()
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = ParentChildChunkerWithConfig._deep_merge(result[key], value)
            else:
                result[key] = value
        return result
