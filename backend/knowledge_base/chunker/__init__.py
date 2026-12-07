"""
知识库文档切分器模块

提供多种切分策略：
- TitleChunker: 基于标题层级的切分
- ParentChildChunker: 父子关系切分
- TokenChunker: 基于Token数量的切分（降级方案）
"""

from knowledge_base.chunker.base_chunker import BaseChunker, ChunkResult
from knowledge_base.chunker.file_type_detector import FileTypeDetector
from knowledge_base.chunker.title_chunker import TitleChunker
from knowledge_base.chunker.parent_child_chunker import ParentChildChunker
from knowledge_base.chunker.token_chunker import TokenChunker
from knowledge_base.chunker.chunker_factory import ChunkerFactory

__all__ = [
    'BaseChunker',
    'ChunkResult',
    'FileTypeDetector',
    'TitleChunker',
    'ParentChildChunker',
    'TokenChunker',
    'ChunkerFactory',
]