"""
基于标题层级的切分器

借鉴 RagFlow TitleChunker 的设计理念：
- hierarchy 模式：按层级结构切分，保留标题路径
- group 模式：按标题级别分组合并，控制在 token 范围内

参考实现：backend/ragflow1/rag/flow/chunker/title_chunker/
"""

import re
from typing import List, Optional, Tuple

from knowledge_base.chunker.base_chunker import BaseChunker, ChunkResult


class TitleChunker(BaseChunker):
    """
    基于标题层级的切分器

    支持两种切分模式：
    - hierarchy: 按层级结构切分，保留标题路径
    - group: 按标题级别分组合并，控制在 token 范围内
    """

    # 中文标题级别正则（由粗到细）
    # level 1: 第X章, 第一章, 第一节
    # level 2: X.Y, X.1, 第X条
    # level 3: X, A., (1)
    # level 4: - *, # 等列表标记
    LEVEL_PATTERNS = [
        # 一级标题：第X章/篇/部/节
        [
            r'^第[一二三四五六七八九十百千]+[章节篇部条]',  # 中文数字：第一章
            r'^第[0-9]+[章节篇部条]',  # 阿拉伯数字：第1章
            r'^[一二三四五六七八九十百千]+[章节篇部条]',  # 中文数字无"第"：一、办理
        ],
        # 二级标题：X.Y, X.Y.Y, X.1
        [
            r'^[0-9]+[.．][0-9]+',  # 1.1, 1.2.3
            r'^第[0-9]+[条节款]',  # 第1条, 第1节
            r'^[一二三四五六七八九十百千]+[、.]',  # 一、二、三、
        ],
        # 三级标题：数字编号或字母编号
        [
            r'^[0-9]+[.．](?![0-9])',  # 1. 2. (不含1.1这种)
            r'^[a-zA-Z][.．]',  # A. B. C.
            r'^[（(][0-9]+[)）]',  # (1) (2)
            r'^\([a-zA-Z]+\)',  # (a) (b)
        ],
        # 四级标题：列表标记
        [
            r'^[-*#]+',  # - * #
            r'^[\u25cf\u25cb\u25a0\u25a1◆■]',  # ● ○ ■ □ ◆
            r'^\d+[、，,]\s',  # 1、 2、 3、
            r'^[a-zA-Z][、，,]\s',  # a、 b、 c、
        ],
    ]

    # 英文标题级别
    ENGLISH_LEVEL_PATTERNS = [
        [r'^Chapter\s+[0-9IVX]+', r'^Part\s+[0-9IVX]+', r'^Section\s+[0-9IVX]+'],
        [r'^[0-9]+[.][0-9]+'],
        [r'^[0-9]+[.][a-z]', r'^[A-Z][)]\s'],
        [r'^[-*#]+'],
    ]

    def __init__(self, config: dict = None):
        super().__init__(config)
        self.method = self.config.get('method', 'group')  # 'hierarchy' | 'group'
        self.hierarchy = self.config.get('hierarchy', 2)  # 目标层级深度
        self.include_heading_content = self.config.get('include_heading_content', False)
        self.min_group_tokens = self.config.get('min_group_tokens', 32)
        self.max_group_tokens = self.config.get('max_group_tokens', 1024)
        self.use_english_patterns = self.config.get('use_english_patterns', True)

    def chunk(self, text: str, file_name: str = "") -> List[ChunkResult]:
        """
        执行标题层级切分

        Args:
            text: 待切分文本
            file_name: 文件名（可选）

        Returns:
            List[ChunkResult]: 切分结果
        """
        if not text or not text.strip():
            return []

        # 1. 按行分割并识别级别
        lines = text.split('\n')
        line_records = []

        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue

            level = self._detect_level(stripped)
            is_heading = level is not None

            line_records.append({
                'text': stripped,
                'level': level,
                'is_heading': is_heading
            })

        # 2. 根据方法执行切分
        if self.method == 'hierarchy':
            return self._chunk_hierarchy(line_records)
        else:
            return self._chunk_group(line_records)

    def _detect_level(self, line: str) -> Optional[int]:
        """
        检测行是否为标题及其级别

        Args:
            line: 文本行

        Returns:
            int: 标题级别（1-4），None 表示非标题
        """
        stripped = line.strip()
        if not stripped:
            return None

        # 检查是否为列表项（非标题）
        if self._is_bullet_item(stripped):
            return None

        # 尝试匹配中文级别
        for level, patterns in enumerate(self.LEVEL_PATTERNS, start=1):
            for pattern in patterns:
                if re.match(pattern, stripped):
                    return level

        # 如果启用英文模式，尝试匹配英文级别
        if self.use_english_patterns:
            for level, patterns in enumerate(self.ENGLISH_LEVEL_PATTERNS, start=1):
                for pattern in patterns:
                    if re.match(pattern, stripped, re.IGNORECASE):
                        return level

        return None

    def _is_bullet_item(self, text: str) -> bool:
        """
        判断是否为列表项（而非标题）

        列表项特点：
        - 行尾有句末标点且长度较短
        - 明确的列表标记但不是标题编号
        """
        # 如果是标题样式的编号，不算列表项
        if re.match(r'^\([0-9]+\)', text) and len(text) < 50:
            return False
        if re.match(r'^[0-9]+[.．]', text) and len(text) < 50:
            return False

        # 短行且以句末标点结尾，可能是列表项
        if len(text) < 40 and re.search(r'[。！？；]$', text):
            return True

        # 以列表标记开头且后面是短句
        if re.match(r'^[-*#]+', text) and len(text) < 60:
            return True

        return False

    def _chunk_hierarchy(self, line_records: List[dict]) -> List[ChunkResult]:
        """
        层级切分模式：构建树结构，每个叶子路径生成一个 chunk

        参考：RagFlow HierarchyTitleChunker
        """
        # 构建树
        root = _ChunkNode(0)

        stack = [root]
        for i, record in enumerate(line_records):
            level = record['level'] if record['is_heading'] else 0

            if level == 0:  # 正文
                stack[-1].add_body_index(i)
            else:
                # 出栈到合适层级
                while len(stack) > 1 and level <= stack[-1].level:
                    stack.pop()

                node = _ChunkNode(level, title_indexes=[i])
                stack[-1].add_child(node)
                stack.append(node)

        # 收集所有路径
        chunks = []
        for path in root.get_paths(self.hierarchy, self.include_heading_content):
            if not path:
                continue

            texts = [line_records[idx]['text'] for idx in path]
            heading = texts[0] if path else ""
            level = line_records[path[0]]['level'] if path else 0

            chunks.append(ChunkResult(
                text='\n'.join(texts),
                heading=heading,
                level=level,
                chunk_order=len(chunks)
            ))

        return chunks

    def _chunk_group(self, line_records: List[dict]) -> List[ChunkResult]:
        """
        分组合并模式：按标题级别分组合并，控制在 token 范围内

        参考：RagFlow GroupTitleChunker

        合并策略：
        - 非 text 类型（表格等）直接作为独立 chunk
        - text 类型按 section 合并
        - 如果当前组 tokens < MIN_GROUP_TOKENS，继续合并
        - 如果 tokens < MAX_GROUP_TOKENS 且在同一 section，继续合并
        - 否则创建新 chunk
        """
        chunks = []
        current_group = []
        current_tokens = 0
        current_heading = ""
        current_level = 0

        for record in line_records:
            tokens = self.num_tokens(record['text'])

            if record['is_heading']:
                # 标题行
                # 如果当前组 tokens 不足，合并到下一组
                if current_tokens < self.min_group_tokens and current_group:
                    current_group.append(record)
                    current_tokens += tokens
                    continue

                # 保存当前组
                if current_group:
                    chunks.append(ChunkResult(
                        text='\n'.join([r['text'] for r in current_group]),
                        heading=current_heading,
                        level=current_level,
                        chunk_order=len(chunks)
                    ))

                # 开始新组
                current_group = [record]
                current_tokens = tokens
                current_heading = record['text']
                current_level = record['level']
            else:
                # 正文行
                # 检查是否超出最大 token 限制
                if current_tokens + tokens > self.max_group_tokens and current_group:
                    chunks.append(ChunkResult(
                        text='\n'.join([r['text'] for r in current_group]),
                        heading=current_heading,
                        level=current_level,
                        chunk_order=len(chunks)
                    ))
                    current_group = []
                    current_tokens = 0
                    current_heading = ""
                    current_level = 0

                current_group.append(record)
                current_tokens += tokens

        # 处理最后一个组
        if current_group:
            chunks.append(ChunkResult(
                text='\n'.join([r['text'] for r in current_group]),
                heading=current_heading,
                level=current_level,
                chunk_order=len(chunks)
            ))

        return chunks


class _ChunkNode:
    """辅助类：Chunk树节点"""

    def __init__(self, level: int, title_indexes: list = None, body_indexes: list = None):
        self.level = level
        self.title_indexes = title_indexes or []
        self.body_indexes = body_indexes or []
        self.children = []

    def add_child(self, child):
        self.children.append(child)

    def add_body_index(self, index: int):
        self.body_indexes.append(index)

    def build_tree(self, indexed_lines: List[Tuple[int, int]], depth: int):
        """
        从标题-正文索引列表构建树

        Args:
            indexed_lines: [(level, index), ...] 列表
            depth: 目标标题级别
        """
        stack = [self]

        for level, index in indexed_lines:
            if level > depth:
                stack[-1].add_body_index(index)
                continue

            while len(stack) > 1 and level <= stack[-1].level:
                stack.pop()

            node = _ChunkNode(level, title_indexes=[index])
            stack[-1].add_child(node)
            stack.append(node)

        return self

    def get_paths(self, depth: int, include_heading_content: bool) -> List[List[int]]:
        """
        获取所有叶子路径

        Args:
            depth: 目标层级深度
            include_heading_content: 是否在 chunk 中包含标题内容

        Returns:
            List[List[int]]: 每条路径的索引列表
        """
        chunk_paths = []
        self._dfs(chunk_paths, [], depth, include_heading_content)
        return chunk_paths

    def _dfs(self, chunk_paths: List[List[int]], titles: List[int], depth: int,
             include_heading_content: bool):
        """深度优先遍历收集路径（超限层级折叠到父路径，确保不丢内容）"""
        if self.level == 0 and self.body_indexes:
            chunk_paths.append(titles + self.body_indexes)

        if 1 <= self.level <= depth:
            path_titles = titles + self.title_indexes

            if include_heading_content:
                if self.body_indexes:
                    chunk_paths.append(path_titles + self.body_indexes)
                elif not self.children:
                    chunk_paths.append(path_titles)
            else:
                # 节点自身正文始终保留（即使有子节点，也作为独立 chunk，避免正文丢失）
                if self.body_indexes:
                    chunk_paths.append(path_titles + self.body_indexes)
                if not self.children:
                    chunk_paths.append(path_titles)
        else:
            # 深度超限（level > depth）：标题与正文折叠给子路径，叶子节点直接成块
            path_titles = titles + self.title_indexes + self.body_indexes
            if not self.children:
                chunk_paths.append(path_titles)

        for child in self.children:
            child._dfs(chunk_paths, path_titles, depth, include_heading_content)
