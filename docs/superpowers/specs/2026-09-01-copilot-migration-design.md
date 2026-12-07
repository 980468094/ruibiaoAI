# 睿标AI 标书生成 Copilot 化改造设计

日期: 2026-09-01
状态: 已评审

## 背景与目标

当前标书生成分两段：

1. **目录思路**（`write_catalogue_detail.py`）——按章**串行**裸调 LLM（`local_llm_stream`，MiniMax 直连）。每章 prompt 注入 25000 字符招标全文切片，无工具、无记忆。跨章去重靠 `ResourceRegistry` 串行累积。
2. **正文编写**（`write_full_content.py` + `copilot_*_writer.py`）——Copilot agent，逐叶子节点并发（`max_workers=3`）。每个节点一个新 session，agent 内部重复查询 `query_bid_analysis` / `search_knowledge` / `query_staff` 各 3~4 次，**工具往返是最大耗时**。已有记忆系统（MEMORY_PROXY，按 task_id 隔离）。

问题：

- 正文阶段每节点重复工具查询，墙钟时间长。
- 目录思路阶段串行 + 大输入（25000 字符全文），无记忆、慢。
- 改写（RewriteContent）、Mermaid 修复（`fix_mermaid_with_llm`）裸调 LLM，与 agent 架构不一致。

目标：**写作类任务全部基于 Copilot**（工具 + 记忆 + 多步推理），仅确定性/纯代码任务保持直连；正文阶段通过**预取共享**削减工具往返。

## 决策记录

- 目录思路 → Copilot + 并行（4-6 并发）+ **仲裁 pass**（方案①：并行生成后对跨章重复声明做定点改写）。
- 改写（润色/扩写/缩写/重写）→ Copilot。
- Mermaid 修复 → Copilot。
- **保持直连不动**：目录提取/标准化（`catalog_extract` / `extract_chapter_catalog`，确定性解析）、树构建/标题编号（纯代码，无 LLM）。
- 正文阶段保持逐节点 agent 会话，不合并为"全书一次调用"（输出长度物理上限不可行）。

## 全局不变式

- `CopilotLoop` 单例（后台事件循环 + 共享 CopilotClient，CLI 子进程只启动一次）。
- `get_provider_config(task_id)` → MEMORY_PROXY（`x-conversation-id: task-{task_id}`，同本标书共享记忆），关闭时回退直连上游。
- 所有 SSE 事件契约不变：`question_start` / `question_starting` / `question_complete` / `full_complete` / `error`。
- DB 落库格式不变：`TaskCatalogueSummary.results`（目录思路）、`TaskCatalogueFull.content`（正文）。
- **前端零改动**。

## Phase 1：正文预取（先做，收益最大、风险最低）

改动集中在 `write_full_content.py` 与两个 copilot writer。

### L1 招标解析预取

- 位置：`event_stream_concurrent` 构建 questions 之前（`write_full_content.py:239` 附近）。
- 一次查询 `TaskBidAnaly`（task_id），按 `analy_name` 分片缓存。
- 技术标节点注入：「技术要求 + 评标办法合同条款 + 项目执行摘要」。
- 商务标节点注入：「商务投标文件格式 + 资格要求」。
- 注入点：技术标 prompt f-string（`write_full_content.py:293-384`）；商务标 `copilot_writer._build_user_prompt`。
- `copilot_tech_writer._build_system_prompt` 增加约束：招标解析已提供，勿再调 `query_bid_analysis`，确缺才查。
- 复用 `analysis_tools._do_query` 的分片 + 6000 字符/项截断逻辑（抽成可复用函数）。

### L2 知识库按章预取

- 新 helper：`retrieve_chapter_kb(collection_names, query) -> str`。
- 复用 `tech_tools._TechStore` + `_handle_search_knowledge` 检索核心。
- 按**章**（N 个，非 M 个节点）预取，检索 query = 章标题 + 章思路（`TaskCatalogueSummary.results`），取 top-5~8 块。
- 检索结果注入该章所有节点 prompt 的 `## 已检索资料` 段。
- worker 启动前用小 `ThreadPoolExecutor` 并行预取；检索次数 M×k → N。

### L3 并发回调

- `write_full_content.py:476` `max_workers` 3 → 6-8（按实测调整，注释明确当初 8→3 是工具挤占所致）。

## Phase 2：目录思路 Copilot 化

### 新文件 `zhibiao/copilot_catalogue_writer.py`

- `run_copilot_catalogue_writer`（async）+ `_sync` 同步包装器，走 `CopilotLoop`。
- 每章一个 session：`tools=[query_bid_analysis(task_id)]`，provider 带记忆。
- 系统提示 = `write_catalogue_detail.py:189-251` 商务/技术思路生成要求（迁移进 system prompt）。
- 用户提示 = 章节子树 + 章索引/标题。
- 输出格式严格保持 `index title [写作要点：...]` / `[撰写模板：...]` → 存 `TaskCatalogueSummary.results`。
- **并行**：沿用正文阶段的 `central_queue + ThreadPoolExecutor(4-6) + 主线程排空转 SSE` 模式。`question_starting` 按 `name`=章 index 匹配，乱序安全。
- `write_catalogue_detail.WriteCatalogueSummaryDetail.event_stream` 改为该模式。

### 仲裁 pass（并行后、落库前）

- 全部章生成后，用 `extract_resource_claims` 提取全书声明，找出被 ≥2 章重复声明的资源。
- 仅对冲突章节行做定点改写（一次或几次小的 copilot 调用："该资源已在第X章使用，改为「参见第X章」或更具体表述"）。
- 非冲突行不动；落库仲裁后结果。
- 不新增 DB 字段。

## Phase 3：改写 Copilot 化

- `RewriteContent`（`write_full_content.py:1333-1430`）改造。
- `node_id → task_id`（`TaskCatalogueFull.task_id`）→ 记忆 + 可挂 `query_bid_analysis`（扩写/重写可拉回招标原要求）。
- 新增同步 copilot writer（走 CopilotLoop），SSE 契约不变（`question_starting {id,chunk}` → `full_complete {id,content}` → 落库）。
- 删除后台线程消费 async stream 的样板（`write_full_content.py:1387-1413`）。

## Phase 4：Mermaid 修复 Copilot 化

- `fix_mermaid_with_llm`（`write_full_content.py:669-748`）改造。
- 最小 copilot session（无工具、无记忆），修复 prompt 原样搬进 user message，复用 CopilotLoop。
- 调用点 `process_mermaid_charts` 不变（仍在 `done` 事件内同步调用，阻塞 SSE 主循环的现状不变，无回归）。

## 风险与对策

| 风险 | 对策 |
|---|---|
| L1/L2 使 prompt 变长 | 只注相关分片 + top-k 限长 + 复用 6000 字符/解析项截断 |
| 仲裁 pass 误伤 | 只改冲突行，非冲突不动；输出仍可人工修改 |
| 并行乱序 | 前端按 `name` 匹配，乱序安全 |
| Mermaid/改写 agent 开销 | CopilotLoop 复用子进程，仅 session 往返；换取统一 provider + 记忆 |
| agent 不听"勿重查"指令 | 纯优化，不破坏正确性（工具仍在，只是没省到） |

## 测试

- **Phase 1**：统计节点平均工具调用数（3-4 → 0-1）；正文阶段墙钟时间；随机挑节点核对内容质量不劣化。
- **Phase 2**：章节思路并行生成正确落库；仲裁后无跨章重复声明；SSE 前端展示正常。
- **Phase 3**：五种动作（polish/expand/shorten/rewrite/custom）输出正确、落库、SSE 正常。
- **Phase 4**：构造坏 mermaid 代码，确认修复路径仍可用（含重试 3 次逻辑）。

## 构建顺序

Phase 1 → 2 → 3 → 4，每阶段独立可上线、可回滚、互不依赖。
