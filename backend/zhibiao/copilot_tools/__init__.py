"""商务标/技术标共享的资信查询层。

每个 *_tools.py 提供同步查询实现 `_do_query`（Django ORM 只能同步执行），
以及供两阶段写作阶段1 材料组装直调的 `query_*_text`（不经 copilot 工具层）。
旧 agent 链路的 @define_tool 工具包装已随 `8d1fa3d` 删除。
"""
