"""
切分器抽象基类
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional
import re


@dataclass
class ChunkResult:
    """切分结果数据类"""
    text: str
    heading: str = ""
    level: int = 0
    parent_text: str = ""  # 父Chunk完整文本（用于父子机制）
    keywords: List[str] = field(default_factory=list)
    important_keywords: List[str] = field(default_factory=list)
    chunk_order: int = 0
    doc_type: str = "text"  # text, table, image

    def __post_init__(self):
        if self.keywords is None:
            self.keywords = []
        if self.important_keywords is None:
            self.important_keywords = []


class BaseChunker(ABC):
    """切分器抽象基类"""

    def __init__(self, config: dict = None):
        self.config = config or {}

    @abstractmethod
    def chunk(self, text: str, file_name: str = "") -> List[ChunkResult]:
        """
        执行切分

        Args:
            text: 待切分文本
            file_name: 文件名（用于辅助判断类型）

        Returns:
            List[ChunkResult]: 切分结果列表
        """
        raise NotImplementedError

    @staticmethod
    def num_tokens(text: str) -> int:
        """
        估算token数量

        中文按字符计（每个汉字约1.5-2 token）
        英文按单词计（每个单词约1-1.5 token）

        Args:
            text: 输入文本

        Returns:
            int: 估算的token数量
        """
        if not text:
            return 0

        # 计算中文字符数
        chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', text))
        # 计算英文单词数
        english_words = len(re.findall(r'[a-zA-Z]+', text))
        # 其他字符（标点、数字等）按半个token计
        other_chars = len(re.findall(r'[^\u4e00-\u9fffa-zA-Z\s]', text))

        return int(chinese_chars * 1.5 + english_words * 1.2 + other_chars * 0.5)

    @staticmethod
    def is_bullet_list(text: str) -> bool:
        """
        判断是否为列表项

        Args:
            text: 待判断文本

        Returns:
            bool: 是否为列表项
        """
        stripped = text.strip()
        if not stripped:
            return False

        # 常见列表标记
        bullet_patterns = [
            r'^[-*#]+',           # - * #
            r'^[\u25cf\u25cb\u25a0\u25a1]',  # ● ○ ■ □
            r'^\d+[.．、]',        # 1. 2、 3.
            r'^[a-zA-Z][.．]',     # A. B.
            r'^\([0-9]+\)',        # (1) (2)
            r'^[一二三四五六七八九十]+[、.]',  # 一、 二.
        ]

        for pattern in bullet_patterns:
            if re.match(pattern, stripped):
                return True

        # 短行且以句末标点结尾可能是列表项
        if len(stripped) < 50 and re.search(r'[。！？；]$', stripped):
            return True

        return False

    def split_by_delimiters(self, text: str, delimiters: List[str]) -> List[str]:
        """
        按多个分隔符分割文本

        Args:
            text: 待分割文本
            delimiters: 分隔符列表（按长度降序排列）

        Returns:
            List[str]: 分割后的文本片段
        """
        if not delimiters or not text:
            return [text]

        # 按长度降序排列，避免短分隔符先匹配
        sorted_delimiters = sorted(delimiters, key=len, reverse=True)

        # 转义特殊字符
        escaped = [re.escape(d) for d in sorted_delimiters]
        pattern = '|'.join(escaped)

        parts = re.split(pattern, text)
        return [p.strip() for p in parts if p.strip()]
