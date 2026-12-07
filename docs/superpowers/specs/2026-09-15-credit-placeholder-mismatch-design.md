# 商务标资信材料「无关材料顶替」缺陷修复 — 设计文档

- 日期：2026-09-15
- 范围：`backend/zhibiao/copilot_tools/credit_digest.py`、`credit_routing.py`、`credit_index.py`、`copilot_writer.py`、`views/write_full_content.py`
- 目标：杜绝「清单里没有所需材料 → 模型拿无关材料的占位符编号顶替 → 回填把错图静默写进正文」
- 上游文档：`2026-09-10-business-credit-retrieval-design.md`（占位符机制的设计与实现来源）
- 已确认决策：① 数据侧**保持任务绑库 7**，把库 1 的 `OtherMaterial` 全量补录过去（实补 20 + 19 = 39 条）；② R5 回填兜底先 warning 观察，**已按需求方要求升级为拦截**（原则：缺材料就标注、不能乱填）

## 1. 问题背景

### 1.1 现象

任务 169（`task_bid.company_id = 7`，资信库「某某变压器」）的章节
`1.2 110kV变压器型式试验报告及短路电流承受试验报告`（节点 4820）写出的正文是：

```html
<h2>1.2 110kV变压器型式试验报告及短路电流承受试验报告</h2>
<p><img alt="110kV变压器型式试验报告"     src="...776217af-…中变营业执照.jpg?X-Amz-…"/></p>
<p><img alt="110kV变压器短路电流承受试验报告" src="...776217af-…中变营业执照.jpg?X-Amz-…"/></p>
```

两张图 **alt 正确、URL 相同、都指向营业执照**（`中变营业执照.jpg`）。

### 1.2 复现（实测，可重复）

```
>>> route_categories(标题)                     → {other_material}
>>> route_categories(标题 + 写作要点)           → {company, other_material}
>>> collect_credit_digest(company_id=7, title=标题, context_text=写作要点)
    [credit_digest] 资信库 7 选中 80/80 条 (路由类别=['company', 'other_material'])
    清单条数 80，清单总字符 5503（预算 8000 未用满），未入选条目 0
    含「型式试验」的行：无
    M1 = 某某变压器股份有限公司 · 企业基本信息 · 编号91320000XXXXXXXXXX
    mapping["[[M1]]"] = …776217af-…中变营业执照.jpg      ← 与落库正文的 URL 完全一致
```

复现结果与落库正文逐字节吻合，根因链闭合。

### 1.3 根因

| # | 层 | 位置 | 问题 |
|---|---|---|---|
| R1 | 选择 | `credit_routing.py:21-27` `company` 词表含 `公章`/`法人签章`/`基本存款账户` | 写作要点里的「加盖投标人**公章**」把整章误路由到 `company` 类别 |
| R2 | 选择 | `credit_digest.py:182-184` `_select` round2 | `_try_add` **不看分数**，只受 budget 限制；路由只加权不过滤 → **80/80 全进，清单退化成整库 dump** |
| R3 | 选择 | `credit_digest.py:214-226` | 清单为空时与「清单就是全部」在 prompt 里**无法区分**，模型无从知道「没有」 |
| R4 | 生成 | `copilot_writer.py:97,125,131,140,141,226,228,266` | 示例字面量全部写死 `![证书名称]([[M1]])`，**M1 成为模型唯一见过的具体编号** |
| R5 | 回填 | `credit_digest.py:252-294` | `render_placeholders` **只校验编号是否存在，不校验材料与章节是否相关**；`[[M1]]` 是已知且带附件的 key → 静默回填。fail-closed 的 `[待补充]` **只对未知占位符生效**，永远够不着 |

**核心缺陷：R2（清单=整库）+ R4（示例= M1）+ R5（回填无校验）三者叠加，使 M1 成为万能兜底。**

R1 是本次的触发条件；R5 是「错图能落库」的直接原因。

### 1.4 数据侧发现（独立于代码缺陷）

| 资信库 | CompanyInfo | qualification | othermaterial | patent | honor | finance |
|---|---|---|---|---|---|---|
| 1 「某某电气」 | 某某变压器股份有限公司 | 308 | **39（全部有附件）** | 16 | 10 | 3 |
| 7 「某某变压器」 | 某某变压器股份有限公司（同一统一社会信用代码 91320000XXXXXXXXXX） | 15 | **0** | 26 | 21 | 9 |

**所需材料其实存在**——`型式试验报告`（id 32-34）、`型式试验合格证书`（id 19-31）等 19 条在**资信库 1**，且 `file_list_id` 均已填。

但任务 169 绑定的是 **company_id = 7**，该库 `OtherMaterial` 为 0 条，所以本章的清单里**永远不可能**出现型式试验报告。

> 这说明：本次故障的直接可行修复是**数据侧**（把材料补录到库 7，或把任务改绑库 1）；代码侧修复是防止同类问题再次静默产出错图。两者都要做。

## 2. 方案设计

### 2.1 决策点

| 决策点 | 选定 | 理由 |
|---|---|---|
| 路由由「加权」改「命中即硬过滤」 | **是**（路由为空时退化） | 原设计「只加权不过滤」是为『不会一条不取』兜底，但代价是无关类别灌满清单。改为：路由命中 → 只取命中类别；**路由为空 → 退回纯打分 Top-K**（保留兜底语义） |
| 空清单 | **显式行 + 强制 `[待补充]` 规则** | 让模型能区分「没有」与「清单是全部」 |
| prompt 占位符示例 | **改为 `[[Mn]]`，删除全部 `[[M1]]` 字面量** | 消除「M1 默认值」 |
| 回填兜底 | **加相关性校验（保守阈值）** | 这是保证「不再贴错图」的最后一层，与选择层质量无关 |
| 全书目录 | **商务标链路不再注入 `book_catalog`** | 招标解析已含【商务投标文件格式】整棵树，重复且编号冲突（1.5 vs 1.2） |

### 2.2 R1 收紧 `company` 词表

`credit_routing.py:21-27` 移除与「营业执照」无关的词：`公章`、`法人签章`、`基本存款账户`、`开户许可`（后两者对应材料在库中不存在，留着只会误路由）。

保留 `营业执照`、`企业基本信息`、`公司概况`、`公司简介`、`企业简介`。

> 收紧后：本章 `routed = {other_material}` → 库 7 该类为空 → 命中 2.3 的空清单路径。

### 2.3 R2/R3 选择层硬过滤 + 空清单显式化

```python
# credit_digest.collect_credit_digest
routed = route_categories(f"{title}\n{context_text}")
pool = [it for it in scored if it.category in routed] if routed else scored
picked = _select(pool, routed, budget)
```

- 路由命中 → `pool` 只含命中类别，跨类别噪声消失
- 路由为空 → `pool = scored`，保持原「不会一条不取」兜底

`picked` 为空时返回带提示文本的 digest（`mapping`/`keys` 仍为空）：

```
text = "（本章无可匹配的资信材料：凡需证书/报告图片处一律输出 [待补充]，不得引用其他材料的编号）"
```

调用方 `copilot_writer.py:355` 的 `if digest_text and digest_text.strip()` 会照常注入该行，且它**不含任何 `[[Mn]]`**，不会被回填逻辑误认。

### 2.4 R4 prompt 去 M1 字面量

`copilot_writer.py` 8 处 `[[M1]]` → `[[Mn]]`，并新增一条硬规则（放在 `image_section`）：

```
- **编号必须来自清单中「材料名称与你所需证书一致」的那一行**。
  清单里没有对应材料时，输出 `[待补充]`；
  **严禁**用清单中其他材料的编号顶替（例如把营业执照的编号用在型式试验报告处）。
```

`_CERT_IMAGE_KEYWORDS`（`:191-195`）当前不含「试验报告」「检测报告」「检验报告」。这些标题是纯报告类章节，应加入，使其走「只输出图片 / 没有则 `[待补充]`」分支。

### 2.5 R5 回填相关性兜底

`render_placeholders(text, digest, node_title="")` 增加第三个参数，对每个 `![alt]([[Mn]])` 做相关性判定：

```
相关 ⇔ alt 与 (材料 title + type_label) 的 **2-gram 重叠率 ≥ 0.25**
```

> **实现时修正**：本节初稿写的是「3-gram 命中 ≥ 1 **或** 2-gram ≥ 0.25」。实测该
> 3-gram 判据对**全部**样本恒为 True（含两个必须拦下的错配）——因为公司名
> 「某某**变压器**股份有限公司」与产品名共享 3-gram「变压器」。故最终实现
> **只用 2-gram 比率**。标定见 `TestAltMaterialGuard.CALIBRATION`。

不相关 → **不回填**，整段图片语法降级为 `[待补充]`，并 `logger.warning` 记录（章节标题、alt、命中的材料 key）。

**必要前置：`credit_index.py:94` 的企业条目标题显式化。**
当前渲染成 `某某变压器股份有限公司 · 企业基本信息`，**整行不含「营业执照」三字**——合法的 `![营业执照]([[Mn]])` 会因 0 重叠被误杀。改为 `type_label="营业执照 / 企业基本信息"`。

阈值取保守值（宁可放过、不可错杀），并用真实数据标定：

| alt | 材料 | 判定 |
|---|---|---|
| `110kV变压器型式试验报告` | 某某变压器股份有限公司 · 企业基本信息 | 2-gram 约 15%、无 3-gram → **拦截** ✅ |
| `营业执照` | 某某变压器股份有限公司 · 营业执照 / 企业基本信息 | 3-gram 命中 → 放行 ✅ |
| `ISO9001质量管理体系认证证书` | 质量管理体系认证证书 | 放行 ✅ |
| `张海斌身份证正面` | 张海斌 · 身份证正面 | 放行 ✅ |

### 2.6 全书目录去重

`write_full_content.py:583` 不再往 `question` 塞 `book_catalog`（商务标分支），`copilot_writer` 相应参数保留但商务标调用方传空。

跨章去重本由 `exclude_keys`（服务端确定性）+ `occupied_resources` 承担，`book_catalog` 对商务标是冗余信息。

## 3. 测试

| 用例 | 断言 |
|---|---|
| `test_company_route_ignores_seal_words` | `route_categories("…加盖投标人公章")` 不含 `company` |
| `test_digest_empty_when_routed_category_absent` | 库无 `other_material` + 标题「型式试验报告」→ `mapping=={}` 且 text 含「无可匹配」 |
| `test_digest_hard_filters_to_routed_category` | 命中 `qualification` 时清单不含 `patent` 条目 |
| `test_digest_falls_back_when_no_route` | 词表未覆盖的标题 → 仍返回非空 Top-K |
| `test_prompt_contains_no_m1_literal` | system + user prompt 均不含 `[[M1]]` |
| `test_render_rejects_mismatched_alt` | `![110kV变压器型式试验报告]([[M1]])` + M1=营业执照 → `[待补充]` + warning |
| `test_render_accepts_license_image` | `![营业执照]([[M1]])` + M1=企业条目 → 正常回填真实 URL |
| `test_render_unknown_placeholder_still_falls_back` | `[[M99]]` → `[待补充]`（回归，FIX A4 语义不变） |
| `test_business_prompt_has_no_book_catalog` | 商务标 user prompt 不含「## 全书目录」 |

**端到端回归**（必须跑）：`zhibiao.tests.test_write_integration`、`test_copilot_tools`、`test_tech_tools`、`test_material_resolver`、`test_html_content_cleaner`、`credit_library.tests`。

**人工验收**：任务 169 重跑节点 4820，正文应为 `[待补充]` 或（补录材料后）正确的型式试验报告图，**不得出现营业执照**。

## 4. 非目标

- **不改资信库数据**。库 1 / 库 7 同名校验（同一统一社会信用代码两条 CompanyInfo）与材料分布问题仅出报告，交需求方处理（见 §5）。
- **不动技术标链路**（`copilot_tech_writer.py` 走独立的 `_collect_credit_sections`）。
- **不改 `render_placeholders` 对未知占位符的 fail-closed 语义**（FIX A4）。
- **不引入新依赖**。
- **不做「资信库完备度体检」功能**。

## 5. 交付顺序

1. **数据侧先行（阻塞验收）**：确认「某某变压器」业务应绑库 7 还是库 1；若绑库 7，需补录 19 条型式试验/检测材料（库 1 的 39 条 `OtherMaterial` 全部有附件，可平移）。
2. R1 收紧词表 + §2.3 空清单显式化 —— 可独立验证：直接跑任务 169 的两个节点
3. R4 prompt 去 `[[M1]]` 字面量 + `_CERT_IMAGE_KEYWORDS` 补「试验报告/检测报告」
4. `credit_index` 企业条目标题显式化 + R5 回填兜底（已直接启用拦截；首轮日志仍需人工确认无误杀）

### 追加项（实现中发现，不在初稿内）

- **R1b：`company` 类目改为「仅标题命中才路由」**（`_TITLE_ONLY_CATEGORIES`）。
  第二例事故「1.7 全国企业信用信息公示系统报告」暴露了 R1 没收住的一个入口：
  写作要点里「报告**包含营业执照信息**…」是在描述报告栏目，却把整章路由到
  `company`，营业执照再次拿到 `[[M1]]`。收窄到标题后仅标题路由为空。
5. §2.6 目录去重
6. 全量回归 + 任务 169 端到端验收
