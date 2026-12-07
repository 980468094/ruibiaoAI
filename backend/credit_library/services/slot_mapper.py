"""槽位类型映射：node_type → slot_type。

B 档槽位填充三类：
- simple：简单槽位（公司名/信用代码等固定值，自动从资信库填充）
- material：材料槽位（证书/业绩/人员，AI 推荐 + 用户确认）
- text：文本槽位（AI 生成草稿 + 手动编辑）
"""
from typing import Optional

# node_type → slot_type 默认映射
_NODE_TYPE_TO_SLOT = {
    "qualification": "material",   # 资质 → 材料槽位（选证书）
    "performance": "material",     # 业绩 → 材料槽位（选业绩）
    "personnel": "material",       # 人员 → 材料槽位（选人员/证书）
    "technical": "text",           # 技术方案 → 文本槽位（AI 写）
    "business": "simple",          # 商务 → 简单槽位（公司信息自动填）
    "management": "text",          # 项目管理 → 文本槽位
    "other": "text",               # 其他 → 文本槽位
}


def node_type_to_slot_type(node_type: Optional[str]) -> str:
    """根据节点类型推导槽位类型，未知/空默认 text。"""
    if not node_type:
        return "text"
    return _NODE_TYPE_TO_SLOT.get(node_type, "text")
