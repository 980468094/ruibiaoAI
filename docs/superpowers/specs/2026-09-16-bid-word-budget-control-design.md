# 标书字数预算控制设计

- 日期：2026-09-16
- 状态：待评审
- 涉及模块：`zhibiao`（目录生成 / 字数分配 / 正文编写 / 改写）、`web`（文档设置、正文编写页）

## 1. 问题

用户在「第一步 文档设置」设定目标页数后，生成正文的实际字数**始终控制不准**。观察到的两类偏差：

1. **总量对不上** —— 设 40 页，成稿总字数差得远。
2. **单章精度做不到** —— 每个章节被要求「控制在 ±50 字」，模型基本达不到，反而让内容质量受影响。

用户期望：字数分配应当**根据章节数和章节层次**合理安排，且「招标文件解析 → 技术投标文件格式 → 生成目录」这一步就要考虑目标字数，正文编写也要随之考虑。

## 2. 验收标准

| 编号 | 标准 |
|---|---|
| AC1 | 设 40 页，排版为默认（常规 + 适量表格 + 有流程图 → 486 字/页），全书正文总字数落在 **17,496 ~ 21,384 字**（目标 19,440 的 ±10%） |
| AC2 | 每个叶子节点的写作提示给出 `[0.8t, 1.25t]` 区间，`t` 为该节点的结构分配目标；`t` 的期望跨度为 800 ~ 2500 字 |
| AC3 | 目录生成后，每章实际叶子数 `L_i` 落在 `target_leaves_i × [0.5, 2.0]` 内；不满足则对该章单独重生成一次，仍不满足则接受并记日志 |
| AC4 | 前端页面显示的字数与后端统计口径**完全一致**（同一计数规则） |
| AC5 | 收尾对账只改写「本次生成、未被用户手动编辑过」的节点 |
| AC6 | 暂停路径与生成失败路径**不触发**对账，且不阻塞 SSE 关闭 |

## 3. 现状与根因

### 3.1 字数有三个互不相等的口径，且都不是「汉字数」

| 位置 | 口径 |
|---|---|
| `write_full_content.py:763` | `len(原始 markdown 输出)` —— `#`、`**`、`\|`、表格分隔线全算 |
| `write_full_content.py:819` | `len(HTML 全文)` —— 连 `<p>` `<table>` 标签一起算 |
| `stpeFourMenu.vue:429` | tiptap `textContent.length` —— 去标签纯文本 |

前端**不采用**后端下发的 `have_words`（`stpeFour.vue:649` 注释说明是「单帧增量」），自己算自己的。全仓**没有任何 CJK 计数代码**。

后果：分配时按「字数」给目标 → 模型按「我看到的字符」写 → 系统按「markdown 字符」统计 → 用户看「纯文本长度」。**同一次生成得到四个不同的数字。** 这条不改，任何分配算法都无效。

### 3.2 换算系数不统一

| 位置 | 系数 |
|---|---|
| `write_full_catalogue.py:130`（**真正的分配**） | `write_words × 660` |
| `analy_bid.py:523`（给模型的提示词） | `write_words × 700` |
| `write_full_catalogue.py:58`（UI 提示串） | `write_words × 700` |
| `stpeOne.vue:179`（前端展示） | `write_words / 40 × 2.64 万字` ＝ `× 660` |

前端展示与真实分配一致（660），两处 700 是笔误。

### 3.3 分配权重来自「撰写思路文本长度」

`write_full_catalogue.py:147-153` 章级权重 = 该章「撰写思路」字符串长度；`:279-291` 叶子级权重 = 子项「撰写思路」字符串长度；`:302-324` 按权重比例分配，保底 800 / 封顶 10,000。

**分到多少字，取决于解析阶段 LLM 把思路写得啰不啰嗦**，与章节层级、子项数量、内容重要性都无关。这是「分配不合理」的直接原因。

### 3.4 目录粒度只靠 prompt，代码零强制

`analy_bid.py:518-523` 要求：一级 4~10 个；二级 ≈ 总字数 ÷ 2000，最多 60 个；单章超 3000 字宜拆二级、超 8000 字可到三级。全部是自然语言描述，**没有任何代码校验**。且：

- 一级章节数「4~10」与目标字数完全脱钩
- 合并标 prompt 的自检段（`analy_bid.py:605`）写「总条目≤35，一级≤5，二级≤15，三级≤25」，与同段正文的 `≤10 / ≤40 / ≤80` **自相矛盾**

### 3.5 生成后零校验

全仓只有「空内容重试」。**没有任何按字数校验、补写、压缩的二次调用。**

### 3.6 商务标完全不受控

`write_full_catalogue.py:170-173` 商务章节 `word_count = 0`。这是**有意的**（见 §8），本轮不动。

## 4. 设计

### 4.1 新增纯函数模块 `word_budget.py`

路径：`backend/zhibiao/services/word_budget.py`

纯函数、无 ORM 依赖、无副作用、可独立单测。全链路唯一的字数真值来源。

```python
# ---- 页 → 字 换算（随排版设置联动，见 §4.1.1）----
BASE_WORDS_PER_PAGE = 720     # 基线：常规排版、无表格、无流程图时每页纯文字量
TABLE_FACTOR = {0: 1.00, 1: 0.75, 2: 0.55}   # bid_table: 无 / 适量 / 大量
FLOW_FACTOR = 0.90            # bid_flow == 1（有流程图）
LAYOUT_FACTOR = 0.85          # bid_layout == 1（图文并茂）
MIN_WORDS_PER_PAGE = 300      # 下限保护

# ---- 单节粒度 ----
TARGET_LEAF_WORDS = 1600      # 单节目标字数中值（期望跨度 800~2500）
LEAF_LOW_RATIO = 0.80         # 提示区间下界系数
LEAF_HIGH_RATIO = 1.25        # 提示区间上界系数
MIN_WORDS_PER_LEAF = 800      # 分配兜底下限（正常流程不应触发，见下）
MAX_WORDS_PER_LEAF = 10000    # 分配兜底上限（同上）

# ---- 其他 ----
GRANULARITY_RATIO_LOW = 0.5   # 目录校验通过区间下界
GRANULARITY_RATIO_HIGH = 2.0  # 目录校验通过区间上界
MAX_PRIMARY_CHAPTERS = 25     # 一级章节数异常保护阈值
RECONCILE_THRESHOLD = 0.10    # 对账触发阈值
RECONCILE_MAX_NODES = 5       # 对账单轮最多改写的节点数
```

> **关于两个 leaf 上下限**：`800 ~ 2500` 是靠**目录粒度推导**（§4.3）保证的**期望跨度**，不是靠 clamp 硬卡。`MIN/MAX_WORDS_PER_LEAF` 只是分配阶段的兜底保险，正常流程不应触发 —— 若触发了，说明目录校验没拦住，需记日志。

#### `count_words(text: str) -> int`

计数规则（对齐 Word「字数」语义）：**汉字 + 中文标点 + 英文单词**。

实现要点（有一个重要简化）：

1. 先 `html.unescape()` 解码实体，再用 `<[^>]+>` 剥掉 HTML 标签
2. **不需要显式剥 markdown 标记** —— markdown 结构符（`#` `*` `_` `` ` `` `|` `>`）既不属于 CJK 也不属于字母数字，天然落在计数范围外
3. 计数：
   - CJK 统一表意文字：每字计 1
   - 中文标点（`　-〿`、`＀-￯`）：每个计 1
   - 连续的拉丁字母/数字串 `[A-Za-z0-9]+`：每串计 1
   - 其余（英文字标点、空白、结构符号）：不计
4. 任何异常输入（`None`、非字符串）返回 `0`，**不抛异常**

#### 4.1.1 `words_per_page(bid_layout: int, bid_table: int, bid_flow: int) -> int`

**口径澄清**：本项目「页」的含义是「**能撑起 N 页篇幅的正文文字量**」—— 一页里如果有表格、流程图、图片，纯文字自然就少。所以每页字数**随排版设置联动**，不是常数。

三个设置来自 `TaskBid`（`models.py:30-32`）：`bid_layout`（0 常规 / 1 图文并茂）、`bid_table`（0 无 / 1 适量 / 2 大量）、`bid_flow`（0 无 / 1 有）。

```python
factor = TABLE_FACTOR[bid_table]
if bid_flow == 1:      factor *= FLOW_FACTOR
if bid_layout == 1:    factor *= LAYOUT_FACTOR
return max(MIN_WORDS_PER_PAGE, int(BASE_WORDS_PER_PAGE * factor))
```

典型组合（**这些数字是待校准的锚点，评审时可改**）：

| 排版 | 表格 | 流程图 | 字/页 |
|---|---|---|---|
| 常规 | 无 | 无 | 720 |
| 常规 | 适量 | 无 | 540 |
| 常规 | 适量 | 有 | **486**（前端表单默认：`stpeone.ts` 的 `bid_table=1, bid_flow=1, bid_layout=0`） |
| 常规 | 大量 | 无 | 396 |
| 常规 | 大量 | 有 | 356 |
| 图文并茂 | 大量 | 有 | 302 |

> **取整语义**：`words_per_page` 一律用 `int()`（向零截断），**不是四舍五入**。所以 `720 × 0.55 × 0.90 × 0.85 = 302.94` → **302**。前端镜像必须用 `Math.floor`（正数下等价），用 `Math.round` 会得到 303，前后端就对不上了。

> **注意**：前端表单默认是 `bid_table=1`（适量表格）**且** `bid_flow=1`（有流程图），所以真正的默认是 **486 字/页**，不是 540。540 那一行对应的是「常规 + 适量表格 + 无流程图」。`TaskBid` 模型层的 `bid_table`/`bid_flow` 默认值都是 0，但前端提交时会带上表单值，实际入库为 1/1。

#### `pages_to_words(pages, bid_layout, bid_table, bid_flow) -> int`

`max(0, int(pages)) * words_per_page(...)`。

> 注意：签名从「只收 pages」变成收四个参数 —— 所有调用点（`write_full_catalogue.py:130`、`analy_bid.py:523`）都要带上该任务的排版设置。

#### `plan_chapter_targets(total_words: int) -> dict[int, int]`

返回**完整对照表** `{一级章节数 N1: 每章子项数}`，N1 遍历 `1..MAX_PRIMARY_CHAPTERS`，供 prompt 直接查表：

```
每章字数        = total_words / N1
每章子项数      = max(1, round(每章字数 / TARGET_LEAF_WORDS))
```

#### `target_leaves(total_words: int, chapter_count: int) -> int`

单章查询：`max(1, round(total_words / chapter_count / TARGET_LEAF_WORDS))`。目录校验阶段（§4.3.3）用它算 `target_leaves_i`。

#### `allocate_by_structure(total_words, chapter_leaf_counts) -> dict`

**纯结构分配**：

```
章预算_i = total_words × L_i / ΣL          （L_i = 该章实际叶子数）
叶子预算 = 章预算_i / L_i，clamp 到 [800, 10000]
```

当 `L_i = 0`（该章无子项，章本身即叶子）时，`L_i` 计为 1。

#### `leaf_range(target: int) -> tuple[int, int]`

`(int(target × 0.80), int(target × 1.25))`。

### 4.2 口径统一（AC4）

`count_words` 成为唯一真值，替换三处：

| 位置 | 改动 |
|---|---|
| `write_full_content.py:763` | 流式累计改用 `count_words(results_accum[qid])` |
| `write_full_content.py:819` | 完成帧改用 `count_words(full_text)` |
| `stpeFourMenu.vue:429` 等三处 | 前端实现**同一规则**的 `countWords()` 工具函数（tiptap `textContent` 已去标签，只需按 §4.1 第 3 步计数） |
| `stpeOne.vue:179` | 「约 N 页，X 万字」的展示公式现在是写死的 `write_words / 40 * 2.64`（＝660 字/页）。需改为调用后端下发的、随排版设置联动的每页字数 —— 否则用户看到的「X 万字」与系统实际目标对不上 |

前端需新建 `web/src/utils/wordCount.ts`，规则与后端逐条对齐，并在该文件注明「与 `backend/zhibiao/services/word_budget.py::count_words` 必须保持一致」。

> **注意副作用**：统一口径后，页面上显示的字数会比现在**小约 15%**（现在把标点、markdown 符号都算进去了）。这是预期变化，不是 bug。

### 4.3 目录生成阶段：粒度控制

#### 4.3.1 注入对照表（提高首次命中率）

替换 `analy_bid.py:518-523` 的模糊描述，改为**预计算好的对照表**：

```
本次技术标正文目标 {total_words} 字，单节目标 {TARGET_LEAF_WORDS} 字。
请先按招标文件技术规范的真实板块确定一级章节，再严格按下表决定每章子项数：

  一级 {n1_a} 章 → 每章 {k_a} 个二级子项
  一级 {n1_b} 章 → 每章 {k_b} 个二级子项
  ...

（单节超过 8000 字才允许下探三级）
```

表由 `plan_chapter_targets` 现算，不写死。模型做除法不可靠，但**查表可靠**。

#### 4.3.2 放开一级章节数（`analy_bid.py:520`）

删除「一级标题控制在 4~10 个」。一级章节数**完全由招标文件技术规范的真实板块划分决定**：

- N1 大 → 每章预算小 → 不拆子项
- N1 小 → 每章预算大 → 往下拆

天然自洽，不需要人为凑数。异常保护：`N1 > MAX_PRIMARY_CHAPTERS (25)` 时记警告日志（不阻塞）。

同时修正 `analy_bid.py:523` 的 `× 700` 为 `× WORDS_PER_PAGE`，并修正 `analy_bid.py:605` 自检段的矛盾数字（改为与同段正文一致）。

#### 4.3.3 代码校验 + 单章重生成（AC3）

在 `write_full_catalogue.py` 的 `convert_to_tree` 中，`parse_outline_to_tree` 之后、`save_catalog_with_word_count` 之前插入校验：

```
实际叶子数 L_i；target_leaves_i 由 plan_chapter_targets 得出
ratio = L_i / target_leaves_i
通过区间 [0.5, 2.0]
```

- 通过 → 继续落库
- 不通过 → **只对该章**调一次 LLM 重生成目录，prompt 给出硬指令：
  `本章预算 {chapter_words} 字，请拆成约 {target_leaves_i} 个二级子项，每个约 {TARGET_LEAF_WORDS} 字`
- 重生成后仍不通过 → **接受并记日志**，不阻塞流程

> 取舍说明：选择「接受」而非「阻塞」，是因为强行拆合会造出「1.2.3 系统概述（一）」这类假标题，**对标书质量的伤害大于字数不准**。

### 4.4 分配阶段：纯结构（替换撰写思路加权）

`write_full_catalogue.py` 改动：

- **删除** `_extract_idea_weights`（`:279-291`）—— 按「撰写思路文本长度」加权，语义已被废除
- **替换** `convert_to_tree` 中的章级加权（`:141-153`）与叶子级分配（`:176-178`、`:302-324`），改为调用 `allocate_by_structure`
- `_collect_leaves` 保留（仍需要收集叶子标题）
- 常量处理：`_MIN_WORDS_PER_LEAF` / `_MAX_WORDS_PER_LEAF` **迁入** `word_budget.py`（改名 `MIN_WORDS_PER_LEAF` / `MAX_WORDS_PER_LEAF`）；`_CHAPTER_WEIGHT_FLOOR` **删除**，章级权重保底的概念随「撰写思路加权」一起消失

章权重**完全由该章实际叶子数决定**，不看撰写思路长度。字数跟着结构走：目录切得合理，分配自然合理。

### 4.5 正文编写阶段：区间替代 ±50

替换 `write_full_content.py:573-575` 与 `copilot_tech_writer.py:41-45` 中写死的 `±50`：

```
本节约 {lo}~{hi} 字（建议 {target} 字）      lo, hi = leaf_range(target)
```

**为什么放宽**：模型对「±50」这种精确点值基本无能为力，硬压反而让它写废话凑数或砍断内容 —— 这正是「单章精度做不到」的成因。给区间后**单节允许偏，全书精度交给收尾对账**。

### 4.6 收尾对账（AC1、AC5、AC6）

#### 挂点

`write_full_content.py:884-888`，`len(finished_set) >= total_questions` 且 `central_queue.empty()` 之后，与 `task_status=3` 同一处。

**spawn 一个后台线程**执行（不阻塞 SSE 关闭）。

#### 算法

```python
nodes  = 本次生成、word_count > 0、且未被用户手动编辑过的叶子节点
actual = {n.id: count_words(n.content)}
target = sum(n.word_count)
drift  = (sum(actual.values()) - target) / target

if abs(drift) <= RECONCILE_THRESHOLD:   # 10%
    return                                          # 不做任何改写
```

超阈值才动手：

1. 按 `|actual - target|` 降序挑**偏差最大的 `RECONCILE_MAX_NODES`(5) 节**
2. **串行**执行 —— `run_copilot_rewrite_sync` 走全局单例 `CopilotLoop`，并发会与主链路抢 CLI 子进程
3. `action = 'expand' if 欠写 else 'shorten'`，`word_count = 该节目标`（复用 `copilot_rewrite_writer.py:23-29` 的 action 枚举与 `:194-230` 的同步入口）
4. **累计修正量达到缺口即停**，避免过度修正
5. 落库时**必须补 `content_json` 双写** —— 现有 `RewriteContent` 路径只更新 `content`（`write_full_content.py:1752`），与主链路不一致

#### 幂等与重入

- `TaskBid` 新增字段 `reconcile_status`（0 未开始 / 1 进行中 / 2 已完成），配合 `select_for_update` 行锁保证**只跑一次**
- **暂停分支不走对账**：`write_full_content.py:714-717` 的暂停路径直接 `break`，到不了 `:884`，行为正确，无需额外处理
- 对账失败（LLM 报错/超时）→ 记日志、置 `reconcile_status=2`，**绝不回滚已生成内容**

#### 「未被用户手动编辑过」的判定

复用节点已有的 `status` 字段（`TaskCatalogueFull.status`）：

- 主写作链落库时置 `1`（已生成）
- 用户在前端手动编辑保存后，更新接口把 `status` 置为 `2`（已人工编辑）
- 对账时**只取 `status == 1` 的节点**

> 当前已知 `status` 取值为 `0`（未生成）、`1`（已生成），`2` 是否已被占用**实现前需确认**。关键约束是：**服务端必须能区分「机器刚写的」和「人改过的」**。

#### 前端提示

对账期间前端展示「字数校准中」，通过轮询 `TaskBid.reconcile_status` 获知完成并刷新字数汇总。

### 4.7 数据模型变更

| 模型 | 变更 | 说明 |
|---|---|---|
| `TaskBid` | 新增 `reconcile_status` IntegerField，默认 0 | 对账状态，幂等控制 |

需迁移（`makemigrations` + `migrate`）。`TaskCatalogueFull.word_count` 语义不变（仍是**目标**值，非实际值）。

## 5. 错误处理

| 场景 | 处理 |
|---|---|
| 目录粒度校验不通过 | 单章重生成 1 次 → 仍不过则接受并记日志，不阻塞 |
| `N1 > 25` | 记警告日志，不阻塞 |
| 单节字数未落在提示区间 | **不做任何事** —— 这是正常的，靠全书对账收敛 |
| 对账 LLM 调用失败 | 跳过该节继续；全部失败则放弃本轮并记日志 |
| `count_words` 输入异常 | 返回 `0`，不抛异常 |
| 对账线程崩溃 | 顶层 `try/except` 兜底，置 `reconcile_status=2`，不影响已生成内容 |

## 6. 测试

> **前置阻塞**：工作区未提交的 `backend/zhibiao/copilot_writer.py:137` 缺字符串收尾引号（编辑「AI 配图/图名」提示词时误删），`py_compile` 失败，`zhibiao.views.write_full_content` 无法导入 —— **整个 zhibiao 测试套件跑不起来**。必须先修复才能进入 TDD 循环。

### 新增

- `backend/zhibiao/tests/test_word_budget.py`（纯函数，优先级最高）
  `count_words` 对 markdown / HTML / 混合 / 空串 / 纯表格 / `None` / 非字符串的计数；`words_per_page` 各排版组合（含 `MIN_WORDS_PER_PAGE` 下限命中）；`pages_to_words`；`plan_chapter_targets` 各级 N1；`allocate_by_structure` 的结构分配与 clamp 边界；`leaf_range` 边界
- `backend/zhibiao/tests/test_catalogue_granularity.py`
  伪树 + 预期叶子数 → 校验通过 / 不通过触发单章重生成 / 重生成后仍不通过则接受
- `backend/zhibiao/tests/test_reconcile.py`
  mock `run_copilot_rewrite_sync`，验证 ±10% 触发门槛、候选挑选顺序、累计修正量封顶、`content_json` 双写、`reconcile_status` 幂等、跳过人工编辑过的节点

### 存量修改

- `backend/zhibiao/tests/test_word_count_alloc.py` —— `TestExtractIdeaWeights` 用例**删除**（被测函数已移除）；`TestCollectLeaves` / `TestAllocateLeafWords` 改写为结构分配版
- `backend/zhibiao/tests/test_catalogue_str_full.py:86-101` —— 该用例断言「不建子节点」，但现网代码已建子节点，**疑似已失效**，顺手修正
- `backend/zhibiao/tests/test_write_integration.py:469` 与 `:703` 两个用例向 `_build_user_prompt` 传了已不存在的参数（`company_id` / `for_stream` / `placeholder_mode` / `used_certs`），会 `TypeError`；`:382` 引用的符号已删除。**建议本轮一并修复或标记 skip**，否则无法判断回归是否通过

## 7. 影响面与兼容

- **存量任务**：`TaskCatalogueFull.word_count` 是按旧算法（撰写思路加权）写的。重跑目录生成会用新算法覆盖；不重跑的存量任务保持原值，前端仍可显示。
- **前端显示变化**：统一口径后页面字数比现在小约 15%，需在发布说明中告知。
- **耗时**：目录阶段最坏情况每章多一次 LLM 调用（仅在校验不通过时）；正文阶段并行度不变；收尾对账最多 5 次串行调用。
- **无数据库结构破坏性变更**，仅新增一个字段。

## 8. 明确不做（Scope 边界）

| 项 | 理由 |
|---|---|
| **商务标字数控制** | 商务章节主体是证照、业绩合同、财务报表的粘贴，篇幅由**材料本身**决定，不是「写」出来的 —— 给字数目标既无意义也做不到。`write_full_catalogue.py:170-173` 现有的 `word_count=0` 判断是对的，本轮不动 |
| **按评分权重分配** | `TaskCatalogueSummary.score` 目前恒为 `"0分"`（`write_catalogue.py:119` 硬编码），要按评分分配必须先新增「技术评分表结构化解析」能力，属**独立子项目** |
| **改串行 + 运行时反馈** | 需把 `ThreadPoolExecutor(max_workers=6)` 改成串行，总耗时约 6 倍。已评估后排除 |
| **按导出 Word 实际页数收敛** | 口径已定为「能撑起 N 页篇幅的正文文字量」（§4.1.1），图表占位通过**每页字数系数**折算，不需要在导出后回数真实页数 |
| **导出排版改动** | `export_bid.py` 与字数无关，不涉及 |
| **`stpeThree.vue:82-89` 那个无效的章节页数滑块** | 后端 `TaskCatalogueStr` 无 `pages` 字段，该参数被静默丢弃。属既有问题，本轮不动（可另开 issue） |

## 9. 风险

| 风险 | 缓解 |
|---|---|
| 统一口径后前端字数显示变小，用户以为出 bug | 发布说明明确告知；或前端在过渡期加 tooltip |
| 放开一级章节数后模型生成过多章节 | `MAX_PRIMARY_CHAPTERS=25` 警告日志；配合结构分配，N1 大时每章不拆、自洽 |
| 收尾对账改写内容引发用户不满 | 只改本次未人工编辑过的节点 + 前端明示「字数校准中」 |
| 对账与主链路抢 `CopilotLoop` | 严格串行 + 最多 5 节 + 达到缺口即停 |
| 去掉「撰写思路长度」权重后，章节重要性无法体现 | 已知取舍。重要性应由**目录粒度**体现（重要的章拆得更细 → 叶子多 → 分到更多字），而非权重 |
| **图表密集的节被对账误判为欠写** | 一节要求 1,600 字却放了 3 张图 + 1 个流程图，实际文字可能只有 1,000 字，页面却是满的 —— 对账会以为它欠写，去补出多余内容。首轮**接受**（全书层面影响有限），若实测明显再引入「按图表数量给目标打折」 |
| `words_per_page` 的锚点值（720 / 0.75 / 0.90 / 0.85）是估算的 | 上线后拿真实任务的「成稿页数 ÷ 实际字数」反算校准一次；数字集中在 §4.1.1 一张表里，改动成本低 |
