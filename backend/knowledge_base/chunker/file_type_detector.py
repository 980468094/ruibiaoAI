"""
文件类型检测器

自动识别上传的文档类型：
- tender: 招标文件
- product: 产品手册
- history: 历史投标文件
- unknown: 未知类型
"""

import re
from typing import Dict, Tuple


class FileTypeDetector:
    """
    招标文件类型检测器

    通过文件名和内容特征匹配，判断文档属于：
    - 招标文件 (tender)
    - 产品手册 (product)
    - 历史投标文件 (history)
    - 未知类型 (unknown)
    """

    # 招标文件特征词
    TENDER_PATTERNS = [
        # 招标相关
        r'招标[人|文件]|采购[人|文件]',
        r'投标[人|须知|函|文件]',
        r'招标公告|招标编号|招标代理',
        r'中标[结果|通知书|公示]',
        r'评标[办法|标准|委员会]',
        r'投标[截止|开标]时间',
        r'招标控制价|最高限价',
        r'资质[要求|条件]',
        # 技术相关
        r'技术规格[书]|技术要求|技术规范',
        r'评分标准|评分办法|评审标准',
        r'技术参数|性能指标',
        r'供货[范围|要求|计划]',
        r'验收[标准|要求]',
        # 商务相关
        r'合同条款|协议书|采购合同',
        r'付款[方式|条件]',
        r'工程量清单|货物清单',
        r'报价[函|单|表]',
    ]

    # 产品手册特征词
    PRODUCT_PATTERNS = [
        # 产品相关
        r'产品手册|产品说明书|产品介绍',
        r'使用[说明|手册|指南]',
        r'操作[手册|指南|说明]',
        r'技术参数[表|书]|规格型号',
        r'使用环境|工作条件',
        # 维护相关
        r'维护[手册|指南|保养]',
        r'故障排除|常见问题',
        r'质量保证|保修[期|政策]',
        # 规格相关
        r'型号规格|尺寸规格',
        r'重量|体积|材质',
        r'颜色|外观|结构',
        r'型号列表|产品系列',
    ]

    # 历史投标文件特征词
    HISTORY_PATTERNS = [
        # 投标相关
        r'投标[文件|书|函]|商务标',
        r'技术[标|方案]|施工[组织设计|方案]',
        r'资格[证明|文件|预审]',
        r'业绩[证明|材料|案例]',
        r'项目经理|技术负责人',
        # 中标相关
        r'中标[结果|通知书|公示]',
        r'中标[金额|价格|工期]',
        r'中标[候选|公示|公告]',
        # 证明材料
        r'营业执照|资质证书',
        r'荣誉证书|获奖证明',
        r'财务报表|审计报告',
        r'社保[证明|缴纳]',
        r'纳[税|税]证明',
    ]

    # 文件名特征（优先级高）
    FILE_NAME_PATTERNS = {
        'tender': [
            r'招标', r'投标', r'采购', r'标书', r'招标文件', r'投标文件',
            r'tender', r'bid', r'bidding', r'procurement',
        ],
        'product': [
            r'产品手册', r'说明书', r'技术参数', r'规格', r'型号',
            r'manual', r'specification', r'product',
        ],
        'history': [
            r'历史', r'业绩', r'案例', r'中标', r'往年',
            r'history', r'past', r'previous',
        ],
    }

    @classmethod
    def detect(cls, file_name: str = "", content: str = "") -> str:
        """
        检测文件类型

        Args:
            file_name: 文件名
            content: 文件内容（前5000字用于特征匹配）

        Returns:
            str: 文件类型 ('tender' | 'product' | 'history' | 'unknown')
        """
        # 1. 先检查文件名特征（优先级高）
        file_type_from_name = cls._detect_from_file_name(file_name)
        if file_type_from_name != 'unknown' and content:
            # 如果文件名匹配且内容也有一定匹配度，确认类型
            content_score = cls._get_content_score(content, file_type_from_name)
            if content_score >= 2:
                return file_type_from_name

        # 2. 根据内容计分
        scores = cls._score_content(file_name, content)

        # 3. 返回最高分类型
        max_score = max(scores.values()) if scores else 0
        if max_score == 0:
            return 'unknown'

        return max(scores, key=scores.get)

    @classmethod
    def _detect_from_file_name(cls, file_name: str) -> str:
        """从文件名检测类型"""
        if not file_name:
            return 'unknown'

        file_name_lower = file_name.lower()

        for file_type, patterns in cls.FILE_NAME_PATTERNS.items():
            for pattern in patterns:
                if pattern.lower() in file_name_lower:
                    return file_type

        return 'unknown'

    @classmethod
    def _score_content(cls, file_name: str, content: str) -> Dict[str, int]:
        """对内容进行计分"""
        combined = f"{file_name} {content[:5000]}"

        scores = {
            'tender': 0,
            'product': 0,
            'history': 0,
        }

        # 计分
        for pattern in cls.TENDER_PATTERNS:
            if re.search(pattern, combined):
                scores['tender'] += 1

        for pattern in cls.PRODUCT_PATTERNS:
            if re.search(pattern, combined):
                scores['product'] += 1

        for pattern in cls.HISTORY_PATTERNS:
            if re.search(pattern, combined):
                scores['history'] += 1

        return scores

    @classmethod
    def _get_content_score(cls, content: str, file_type: str) -> int:
        """获取内容对特定类型的匹配度"""
        patterns_map = {
            'tender': cls.TENDER_PATTERNS,
            'product': cls.PRODUCT_PATTERNS,
            'history': cls.HISTORY_PATTERNS,
        }

        patterns = patterns_map.get(file_type, [])
        score = 0

        for pattern in patterns:
            if re.search(pattern, content[:5000]):
                score += 1

        return score

    @classmethod
    def detect_with_confidence(cls, file_name: str = "", content: str = "") -> Tuple[str, float]:
        """
        检测文件类型并返回置信度

        Args:
            file_name: 文件名
            content: 文件内容

        Returns:
            Tuple[str, float]: (文件类型, 置信度 0-1)
        """
        file_type = cls.detect(file_name, content)

        # 计算置信度
        scores = cls._score_content(file_name, content)
        total_score = sum(scores.values())

        if total_score == 0:
            return file_type, 0.0

        max_score = scores.get(file_type, 0)
        confidence = max_score / max(total_score, 1)

        # 如果是 unknown，置信度基于最高分
        if file_type == 'unknown':
            confidence = 0.1

        return file_type, min(confidence, 1.0)

    @classmethod
    def get_suggested_chunk_method(cls, file_type: str) -> str:
        """
        根据文件类型推荐切分方法

        Args:
            file_type: 文件类型

        Returns:
            str: 推荐的切分方法
        """
        method_map = {
            'tender': 'title_group',      # 招标文件按章节分组合并
            'product': 'title_hierarchy', # 产品手册按层级结构切分
            'history': 'title_group',     # 历史投标按章节分组合并
            'unknown': 'token',            # 未知类型降级为token切分
        }
        return method_map.get(file_type, 'token')
