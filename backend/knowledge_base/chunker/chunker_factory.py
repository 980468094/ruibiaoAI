"""
切分策略工厂

根据文件类型和配置创建合适的切分器
"""

from typing import Optional

from knowledge_base.chunker.base_chunker import BaseChunker
from knowledge_base.chunker.file_type_detector import FileTypeDetector
from knowledge_base.chunker.title_chunker import TitleChunker
from knowledge_base.chunker.parent_child_chunker import ParentChildChunker, ParentChildChunkerWithConfig
from knowledge_base.chunker.token_chunker import TokenChunker, NaiveChunker


class ChunkerFactory:
    """
    切分策略工厂

    用法：
    ```python
    # 自动识别类型并创建切分器
    chunker = ChunkerFactory.create(file_type='tender')

    # 自动检测类型并创建
    chunker = ChunkerFactory.create_from_file(file_name, content)

    # 直接指定切分方法
    chunker = ChunkerFactory.create_by_method('title_group', file_type='tender')
    ```
    """

    # 切分器类映射
    CHUNKER_CLASSES = {
        'title_hierarchy': TitleChunker,
        'title_group': TitleChunker,
        'parent_child': ParentChildChunker,
        'token': TokenChunker,
        'naive': NaiveChunker,
    }

    # 各文件类型的默认切分策略
    DEFAULT_METHODS = {
        'tender': 'title_group',       # 招标文件：按章节分组合并
        'product': 'title_hierarchy',  # 产品手册：按层级结构切分
        'history': 'title_group',      # 历史投标：按章节分组合并
        'unknown': 'token',             # 未知类型：降级为 token 切分
    }

    # 各文件类型的默认配置
    DEFAULT_CONFIGS = {
        'title_hierarchy': {
            'method': 'hierarchy',
            'hierarchy': 2,
            'include_heading_content': True,
        },
        'title_group': {
            'method': 'group',
            'min_group_tokens': 32,
            'max_group_tokens': 1024,
        },
        'parent_child': {},  # 使用 ParentChildChunkerWithConfig 的预设
        'token': {
            'chunk_token_size': 512,
            'delimiter': '\n',
        },
        'naive': {
            'chunk_size': 500,
            'chunk_overlap': 50,
        },
    }

    @classmethod
    def create(cls, file_type: str, chunk_method: str = None, config: dict = None) -> BaseChunker:
        """
        创建切分器

        Args:
            file_type: 文件类型 ('tender' | 'product' | 'history' | 'unknown')
            chunk_method: 切分方法（可选，默认根据 file_type 选择）
            config: 自定义配置（可选）

        Returns:
            BaseChunker: 切分器实例
        """
        # 确定切分方法
        method = chunk_method or cls.DEFAULT_METHODS.get(file_type, 'token')

        # 获取默认配置
        default_config = cls.DEFAULT_CONFIGS.get(method, {}).copy()

        # 合并自定义配置
        if config:
            default_config.update(config)

        # 如果是 parent_child 类型，使用专门的工厂
        if method == 'parent_child':
            return ParentChildChunkerWithConfig.create(file_type, default_config)

        # 获取切分器类
        chunker_cls = cls.CHUNKER_CLASSES.get(method, TokenChunker)

        return chunker_cls(default_config)

    @classmethod
    def create_from_file(cls, file_name: str, content: str = "", chunk_method: str = None,
                        config: dict = None) -> BaseChunker:
        """
        从文件名和内容自动检测类型并创建切分器

        Args:
            file_name: 文件名
            content: 文件内容（用于类型检测）
            chunk_method: 切分方法（可选）
            config: 自定义配置（可选）

        Returns:
            BaseChunker: 切分器实例
        """
        # 自动检测文件类型
        file_type = FileTypeDetector.detect(file_name, content)

        return cls.create(file_type, chunk_method, config)

    @classmethod
    def create_by_method(cls, method: str, file_type: str = 'unknown',
                         config: dict = None) -> BaseChunker:
        """
        根据切分方法创建切分器

        Args:
            method: 切分方法 ('title_hierarchy' | 'title_group' | 'parent_child' | 'token' | 'naive')
            file_type: 文件类型（用于 parent_child 类型的配置选择）
            config: 自定义配置

        Returns:
            BaseChunker: 切分器实例
        """
        return cls.create(file_type, method, config)

    @classmethod
    def get_available_methods(cls) -> list:
        """
        获取所有可用的切分方法

        Returns:
            List[str]: 切分方法列表
        """
        return list(cls.CHUNKER_CLASSES.keys())

    @classmethod
    def get_suggested_method(cls, file_type: str) -> str:
        """
        获取文件类型推荐的切分方法

        Args:
            file_type: 文件类型

        Returns:
            str: 推荐的切分方法
        """
        return cls.DEFAULT_METHODS.get(file_type, 'token')

    @classmethod
    def auto_chunk(cls, text: str, file_name: str = "", content: str = "",
                   chunk_method: str = None, config: dict = None) -> list:
        """
        自动检测并切分（便捷方法）

        Args:
            text: 待切分文本
            file_name: 文件名
            content: 文件内容（用于类型检测）
            chunk_method: 切分方法
            config: 自定义配置

        Returns:
            List[ChunkResult]: 切分结果
        """
        chunker = cls.create_from_file(file_name, content, chunk_method, config)
        return chunker.chunk(text, file_name)


class ChunkerHelper:
    """
    切分器辅助工具

    提供常用的切分相关功能
    """

    @staticmethod
    def estimate_chunk_count(text: str, chunk_method: str = 'token',
                            chunk_size: int = 512) -> int:
        """
        估算切分后的 chunk 数量

        Args:
            text: 文本
            chunk_method: 切分方法
            chunk_size: 目标大小

        Returns:
            int: 估算的 chunk 数量
        """
        if not text:
            return 0

        tokens = TitleChunker.num_tokens(text) if hasattr(TitleChunker, 'num_tokens') else len(text)

        if chunk_method in ('title_hierarchy', 'title_group'):
            # 标题切分通常产生较少的 chunk
            return max(1, tokens // 256)
        else:
            # token 切分
            return max(1, tokens // chunk_size)

    @staticmethod
    def get_chunk_summary(chunks: list) -> dict:
        """
        获取切分结果摘要

        Args:
            chunks: 切分结果列表

        Returns:
            dict: 摘要信息
        """
        if not chunks:
            return {
                'total_chunks': 0,
                'total_tokens': 0,
                'total_chars': 0,
                'avg_chunk_size': 0,
                'levels': {},
            }

        total_tokens = sum(c.num_tokens(c.text) if hasattr(c, 'num_tokens') else len(c.text)
                         for c in chunks)
        total_chars = sum(len(c.text) for c in chunks)

        levels = {}
        for c in chunks:
            level = getattr(c, 'level', 0)
            levels[level] = levels.get(level, 0) + 1

        return {
            'total_chunks': len(chunks),
            'total_tokens': total_tokens,
            'total_chars': total_chars,
            'avg_chunk_size': total_chars // len(chunks) if chunks else 0,
            'levels': levels,
        }
