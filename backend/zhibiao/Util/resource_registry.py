"""
资源注册表：串行编写思路时追踪各章节已声明的资源，避免跨章节重复。

核心思路：
  1. 每完成一个章节的写作要点，从中提取"资源声明"（证书、业绩、人员等）
  2. 将已声明资源传入后续章节的 prompt，让 LLM 知道哪些已被占用
  3. 后续章节写作时需避开已占用资源，或改用更具体的描述
"""

import re
import logging
from typing import Dict, List, Set
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# ── 资源类型关键词库（可扩展） ──────────────────────────────────

RESOURCE_KEYWORDS: Dict[str, List[str]] = {
    "certificate": [
        "营业执照", "资质证书", "许可证", "荣誉证书", "专利证书",
        "审计报告", "业绩证明", "社保证明", "认证证书", "信用报告",
        "完税证明", "开户许可", "质量体系",
    ],
    "performance": [
        "业绩", "项目案例", "工程实例", "类似项目", "中标项目",
        "已完成项目", "在建项目",
    ],
    "staff": [
        "项目经理", "技术负责人", "工程师", "建造师", "造价师",
        "安全员", "质检员", "施工员",
    ],
    "finance": [
        "财务报表", "审计报告", "纳税证明", "银行资信", "资金证明",
    ],
}

# 展平为 (资源类型, 关键词) 列表，方便遍历
_FLAT_KEYWORDS: List[tuple] = []
for _rtype, _kws in RESOURCE_KEYWORDS.items():
    for _kw in _kws:
        _FLAT_KEYWORDS.append((_rtype, _kw))


@dataclass
class ResourceClaim:
    """单个资源声明"""
    resource_type: str   # "certificate" | "performance" | "staff" | "finance"
    resource_name: str   # 如 "营业执照"、"ISO9001认证"
    chapter_index: int   # 所属章节序号


@dataclass
class ResourceRegistry:
    """全局资源注册表：串行编写时累积各章节已声明的资源"""
    claims: List[ResourceClaim] = field(default_factory=list)

    def add_claim(self, claim: ResourceClaim) -> None:
        self.claims.append(claim)

    def get_occupied_resources(self) -> Set[str]:
        """获取所有已被占用的资源名集合"""
        return {c.resource_name for c in self.claims}

    def get_occupied_by_type(self, resource_type: str) -> List[str]:
        """获取指定类型的已占用资源名"""
        return [c.resource_name for c in self.claims if c.resource_type == resource_type]

    def build_prompt_context(self) -> str:
        """
        构建传入后续章节 prompt 的上下文文本。
        返回空字符串表示尚无已占用资源（第一个章节）。
        """
        if not self.claims:
            return ""

        # 按资源类型分组
        by_type: Dict[str, List[str]] = {}
        for c in self.claims:
            by_type.setdefault(c.resource_type, []).append(c.resource_name)

        type_labels = {
            "certificate": "证书/证照",
            "performance": "项目业绩",
            "staff": "人员",
            "finance": "财务资料",
        }

        lines = ["## 已占用资源（禁止重复使用）"]
        lines.append("以下资源已被前面章节的写作要点声明，本章节**不得重复使用**这些资源。")
        lines.append("如确需提及，应改用更具体的描述（如用「ISO9001质量管理体系认证证书」替代「认证证书」），或注明「参见第X章XXX节」。")
        lines.append("")

        for rtype, names in by_type.items():
            label = type_labels.get(rtype, rtype)
            lines.append(f"**{label}**：{'、'.join(names)}")

        return "\n".join(lines)


def extract_resource_claims(chapter_index: int, writing_ideas: str) -> List[ResourceClaim]:
    """
    从章节写作要点中提取资源声明。

    匹配逻辑：遍历 RESOURCE_KEYWORDS 中的每个关键词，
    如果在写作要点文本中出现，则记录一条声明。

    Args:
        chapter_index: 章节序号
        writing_ideas: 章节写作要点全文

    Returns:
        提取到的 ResourceClaim 列表
    """
    if not writing_ideas:
        return []

    claims = []
    for res_type, keyword in _FLAT_KEYWORDS:
        if keyword in writing_ideas:
            claims.append(ResourceClaim(
                resource_type=res_type,
                resource_name=keyword,
                chapter_index=chapter_index,
            ))

    logger.info(
        f"[ResourceRegistry] 章节 {chapter_index} 提取到 {len(claims)} 条资源声明: "
        f"{[c.resource_name for c in claims]}"
    )
    return claims
