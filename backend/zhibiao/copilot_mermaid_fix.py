"""Copilot SDK Mermaid 代码修复器（最小 session：无工具、无记忆）。

与 fix_mermaid_with_llm 的旧直连实现等价，但统一走 CopilotLoop + provider（复用 run_minimal_session_sync）。
"""
import logging
import re

from zhibiao.copilot_writer import run_minimal_session_sync

logger = logging.getLogger(__name__)

_WRITE_TIMEOUT = 120


def build_mermaid_fix_prompt(mermaid_code: str, error_message: str | None = None) -> str:
    """构建修复提示（原 fix_mermaid_with_llm 的 prompt 迁移）。"""
    return f"""请修复以下 Mermaid 代码，确保它符合标准语法规范并能成功渲染。

原始 Mermaid 代码：
```
{mermaid_code}
```

{"转换失败的异常信息：" + error_message if error_message else ""}

Mermaid 代码生成规则：
- **中文标签（强制）**：所有标签文本（节点、分支、连接线、参与方、任务名等）必须保持**中文**，修复时只修语法错误，严禁将中文标签翻译或改写为英文。
- **语法标准**：遵循 Mermaid 9.0.0 及以下官方基础语法，仅使用流程图、序列图、饼图三类，禁止复杂结构。
- **结构限制**：
  - 禁用 `subgraph`、`classDef`、样式定义等非基础语法。
  - 所有节点、分支标签、任务名、描述文本**必须用英文双引号包裹**（如 `"节点名称"`）。
  - 语法符号全为英文半角（冒号 `:`、逗号 `,`、分号 `;` 等）。
  - 流程图分支写法：`节点["标签"] -->|"条件"| 目标节点["标签"]`。
- **简洁性要求**：图表节点总数≤6，逻辑清晰。
- **完整性校验**：生成后确保所有标签文本均被双引号包裹、无中文符号、无子图无样式、类型声明正确。

请只返回修复后的 Mermaid 代码，不要包含任何其他文本或解释。
修复后的 Mermaid 代码：
"""


def strip_mermaid_fences(fixed_code: str) -> str:
    """清理模型返回中的代码块围栏与多余空白（原 fix_mermaid_with_llm 后处理迁移）。"""
    if fixed_code.startswith("```") and fixed_code.endswith("```"):
        lines = fixed_code.split('\n')[1:-1]
        fixed_code = '\n'.join(lines)
    mermaid_pattern = r'```mermaid\s*\n(.*?)\n```'
    match = re.search(mermaid_pattern, fixed_code, re.DOTALL)
    if match:
        fixed_code = match.group(1)
    return fixed_code.strip()


def run_copilot_fix_mermaid_sync(mermaid_code: str, error_message: str | None = None) -> str:
    """Copilot 修复 Mermaid 代码（走 CopilotLoop + 共用最小 session）。失败/空返回原始代码。"""
    system_prompt = "你是 Mermaid 语法修复专家。只输出修复后的 Mermaid 代码，不要任何解释。"
    user_prompt = build_mermaid_fix_prompt(mermaid_code, error_message)

    try:
        fixed = run_minimal_session_sync(system_prompt, user_prompt, task_id=None, timeout=_WRITE_TIMEOUT)
        return strip_mermaid_fences(fixed) if (fixed or "").strip() else mermaid_code
    except Exception as e:
        logger.error(f"[mermaid_fix] Copilot 修复失败，返回原始代码: {e}", exc_info=True)
        return mermaid_code
