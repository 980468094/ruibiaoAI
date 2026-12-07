# 商务标资信材料检索链路重构 — 设计文档

- 日期：2026-09-10
- 范围：`backend/zhibiao/copilot_writer.py` 商务标写作链路 + `backend/zhibiao/copilot_tools/` 资信查询工具层
- 目标：解决商务标正文编写时从资信库取材料"召回弱、结果错"的问题

## 1. 问题背景

商务标正文编写时，企业资信材料（公司基础信息、人员、资质证书等）明明在资信库里存在，但正文很少能取到；且已取到的证书结果经常是错的。

### 1.1 现状数据（源库 `zd_bid_doc`，实测）

| 表 | 行数 | 备注 |
|---|---|---|
| `CreditLibrary` | 2 | id=1「某某电气」（308 条资质）、id=7「某某变压器」（15 条资质） |
| `CompanyInfo` | 2 | 每库 1 条，`file_list` 均已填 |
| `Qualification` | 323 | 全部 `is_enabled=True`；其中 23 条已过期 |
| `Staff` | 4 | 真实只有 2 个人（张海斌在 lib=1 重复 2 行） |
| `StaffCertificate` | 4 | 名称存的是文件名 |
| `Performance` | 0 | **空表** |
| `HonorCertificate` | 31 | |
| `Patent` | 42 | |
| `FinanceFile` | 12 | `file_type` 全部为 key `'1'` |
| `OtherMaterial` | 39 | **无任何查询入口** |

### 1.2 根因（均经实测验证）

#### 召回弱

1. **`OtherMaterial` 39 条完全没有查询工具**。`copilot_tools/__init__.py` 只注册 7 个工具（company/qualification/finance/staff/honors/patents/performance）。那 39 条里是「一般纳税人证明」「型式试验合格证书」「银行资信证明」「信用中国查询结果证明」等商务标常附材料。
2. **工具 description 的示例取值在库里不存在**。`qualification_tools.py:18` 写「如'施工资质'、'设计资质'」，而库里 `q_type` 实际取值为 `安全生产许可证`(208)、`体系认证`(66)、`许可执照类`(26)、`AAA资信证明`(4) 等。实测 `q_type='施工资质'` → 返回「未找到资质证书信息」（19 字符）。
3. **财务类型过滤 key/label 错位（真 bug）**。`FINANCE_TYPES` 是 `[("1","审计报告"), ...]`，DB 存 key `'1'`；工具用 `file_type__icontains='审计报告'` 过滤。实测：`file_type='审计报告'` → 未找到；`file_type='纳税'` → 未找到；`file_type='1'` → 返回全部 12 条。
4. **单次查询无条数/体积上限**。无过滤查资质返回 **65334 字符 ≈ 21.8k tokens**，一次性灌入模型，模型只能自行概括而丢失细节。
5. **阶段1 researcher 的调用预算与章节需求不匹配**。`_build_research_system_prompt` 限定「最多调用 3-4 次，查不到不要反复调用」，而一个商务标综合章节常需公司信息+资质+人员+财务四类。

#### 结果错

6. **图片 URL 需经 LLM 两次转录（核心缺陷）**。当前链路：

   ```
   query_* 工具 → [LLM 转录①] → 【材料汇总】 → [LLM 转录②] → 正文
   ```

   而图片 URL 实测长度 **398 字符**：

   ```
   http://minio.example.com:9000/demo/media/10cf2c10-...jpg?X-Amz-Algorithm=...&X-Amz-Signature=aa194c52...
   ```

   让模型逐字抄两遍 398 字符的签名 URL 必然产生截断/改写，抄出的链接打不开。对比技术标走 `_collect_credit_sections` 的**确定性直查 + 原样注入**，URL 零转录 —— 这是技术标取数表现更好的直接原因。

7. **跨章证书去重恒失效**。`write_full_content.py:698` 用正则提取正文图片 URL 存入 `used_cert_urls`，按 **URL 字符串**比对去重。而 `get_file_url` 每次调用重新预签名，实测同一文件间隔 2 秒的两次调用返回的 URL 不同（差异始于第 269 字符）→ 同一证书每章生成新 URL → 去重永远不命中。

#### 路由失效（阻断性）

8. **现有 `classify_node_type` 对真实商务标章节覆盖率极低**。从生产库拉取 8 个任务共 41 条去重章节标题实测：

   ```
   '体系认证' / '体系认证证书'        → other      （库中 q_type='体系认证' 有 66 条）
   '资格证明材料审查包'                → other
   '资源实力' / '资源实力证明材料'      → other
   '试验设备型式试验能力证明'          → other      （对应 OtherMaterial'质量检测报告类'）
   '销售合同及对应发票' / '对应发票'    → other
   'ISO14001环境管理体系认证证书'      → management  （被"管理体系"关键词误吞，实为资质）
   ```

   `TaskCatalogueFull.node_type` 列 50 行全为 NULL，分类在写作时实时计算，故上述误分类直接影响取数。

## 2. 方案选型（已与需求方确认）

| 决策点 | 选定 | 理由 |
|---|---|---|
| 检索架构 | **A. 确定性直查注入**（去 LLM researcher） | 与技术标 `_collect_credit_sections` 对齐，URL 零转录；链路从 2 次 LLM 降至 1 次 |
| 漏取兜底 | **A. 本地关键词检索兜底** | 路由不中时退化为 n-gram 打分，不会一条不取；无 LLM 参与 |
| 落地范围 | **检索链路 + 数据兼容层第 1/2/3 项** | 财务 key/label、材料名称去噪、`o_type` 不过滤；人员重复行与人员证书串库仅出清单，代码不改数据 |

## 3. 设计

### 3.1 数据流

```
章节标题 + 模板/写作要点
        │  确定性，无 LLM
        ▼
  build_index(company_id) ──► 材料条目池（9 类全量，含 OtherMaterial）
        │
        ▼
  score_items(query) ──► 路由权重 + n-gram 重叠 ──► Top-K（按字符预算）
        │
        ▼
  collect_credit_digest() ──► 占位符清单 + {占位符 → 真实 URL}
        │  注入 user_prompt
        ▼
  阶段2 stream_write_chapter（无工具，1 次 LLM）
        │  输出含 [[M1]] [[M2]]
        ▼
  render_placeholders() 回填真实 URL ──► 正文
```

### 3.2 核心机制：材料占位符

给模型的清单**不含 URL**：

```
[[M1]] 营业执照 · 公司基本信息
[[M2]] 质量管理体系认证证书 · 编号00123Q310887R101-5 · 2023-12-29~2026-12-28 · ISO9001质量管理体系
[[M5]] 型式试验合格证书 · 报告编号 ZXBXS2024019 · 质量检测报告类
```

模型输出 `![营业执照]([[M1]])`，URL 由代码回填。该机制同时解决三个问题：

1. **URL 零转录** —— 签名 URL 不经过模型，抄错/截断在机制上不可能发生
2. **去重标识稳定** —— 跨章去重改按 `qualification:123` 这类稳定主键，不再受预签名随时间变化影响
3. **prompt 体积骤降** —— 每条材料从约 450 字符降至约 60 字符

占位符格式 `[[M<数字>]]`，提取正则 `\[\[(M\d+)\]\]`。

### 3.3 模块划分

| 模块 | 职责 | 类型 |
|---|---|---|
| `zhibiao/copilot_tools/credit_index.py` | 9 类材料归一为 `MaterialItem`；名称去噪 | 新建 |
| `zhibiao/copilot_tools/credit_routing.py` | `CATEGORY_KEYWORDS` 路由词表 + `score_items()` n-gram 打分 | 新建 |
| `zhibiao/copilot_tools/credit_digest.py` | Top-K 选取、占位符分配、清单拼装、回填、用料提取 | 新建 |
| `zhibiao/copilot_tools/other_material_tools.py` | 新增 `query_other_materials` 工具 | 新建 |
| `zhibiao/copilot_writer.py` | 删 `_research()` 阶段改直调 digest；阶段2 后回填 | 改造 |
| `zhibiao/copilot_tools/finance_tools.py` | `file_type` key↔label 双向匹配 | 改造 |
| `zhibiao/copilot_tools/{qualification,honor,patent}_tools.py` | description 示例值改为库中真实取值 | 改造 |
| 全部 `query_*` 工具 | 加返回条数/字符上限 | 改造 |
| `zhibiao/views/write_full_content.py` | `used_cert_urls` 改按稳定 key 比对 | 改造 |

#### `credit_index.py`

```python
@dataclass(frozen=True)
class MaterialItem:
    key: str            # 稳定标识，如 "qualification:123"
    category: str       # qualification/personnel/finance/performance/honor/patent/other_material/company/staff_certificate
    title: str          # 去噪后的名称
    number: str
    type_label: str     # 展示用类型中文（choices 反查后的 label）
    valid_to: date | None
    purpose: str
    content_excerpt: str
    file_url: str
    search_text: str    # title + type_label + purpose + content_excerpt 拼接，供打分

def build_index(company_id: int) -> list[MaterialItem]: ...
```

- 一次拉全 9 类，含 `OtherMaterial` 与 `StaffCertificate`
- 名称去噪：剥除文件扩展名（`.png`/`.jpg`/`.pdf`/`.doc` 等，`FinanceFile.file_name` 实测含 `'2023年财务审计报告.pdf'`）、剥除批传残留的 `]N` 后缀（实测 `'一般纳税人证明.png'`、`'试验合格证书]6'`）
- **上传文件的原始文件名不参与打分**：`file_url` 仅用于回填，不进 `search_text`。打分只用表单名称字段。名称字段被录入为文件名是数据问题（见第 7.1 节），代码只做去噪止损
- 标题为空时用 `content` 前 200 字兜底（实测 `OtherMaterial.content` 含「报告编号：00901-22TAS01P28D32-30097」等有效信息）
- `FinanceFile.file_type` 经 `get_file_type_display()` 反查为中文 label 存入 `type_label`，同时保留 key 供过滤匹配
- **`search_text` 纳入 OCR/正文文本**：`OtherMaterial.content`、`Qualification.ocr_result`、`StaffCertificate.ocr_result` 各取前 200 字参与打分，提升标题信息量不足材料的召回
- 不做 `is_enabled` 之外的过滤
- **进程内缓存**：按 `company_id` 缓存索引，TTL 默认 10 分钟。写作任务持续数分钟，期间资信库不会变更；避免每章重复拉全表（库增长到数千条后是主要开销来源）
- **不做同名聚合**：实测 `'型式试验合格证书]1'`~`']12'` 去噪后标题相同、编号为空，但分属不同产品的试验报告，合并会丢件。规模控制改由 `credit_digest` 的限流规则承担（见下）

#### `credit_routing.py`

```python
CATEGORY_KEYWORDS: dict[str, list[str]] = {...}   # 类别 → 关键词

def route_categories(query_text: str) -> set[str]: ...
def score_items(query_text: str, items: list[MaterialItem]) -> list[tuple[MaterialItem, float]]: ...
```

打分公式（字段加权 n-gram 重叠 + 路由权重 + 时效修正）：

```
score = Σ(n-gram 命中权重 × 字段权重) × route_boost + recency_bonus
```

- **n-gram**：对 query 与 `search_text` 各生成 2-gram 与 3-gram 字符 shingle，按最长公共 n-gram 计权（3-gram 权重高于 2-gram）
- **字段权重**：`title` > `type_label` > `purpose` > `content_excerpt`
- **route_boost**：`route_categories(query)` 命中该条 `category` 时加权
- **recency_bonus**：`valid_to >= today` 的条目轻微加权；已过期条目降权但不剔除（供「证书过期」等章节引用）
- **路由只做加权、不做硬过滤** —— 词表未覆盖时退化为纯 n-gram 打分，保证不会一条不取

`CATEGORY_KEYWORDS` 按生产库实测的 41 条真实商务标章节标题重建，必须覆盖 `体系认证`、`资格证明材料审查包`、`资源实力`、`试验设备型式试验能力证明`、`销售合同及对应发票` 等现有分类器落空项。

#### `credit_digest.py`

```python
@dataclass(frozen=True)
class MaterialDigest:
    text: str                      # 注入 user_prompt 的清单文本
    mapping: dict[str, str]        # "[[M1]]" -> 真实 URL
    keys: dict[str, str]           # "[[M1]]" -> 稳定 key（如 "qualification:123"）

def collect_credit_digest(company_id, title, context_text, budget=8000) -> MaterialDigest: ...
def render_placeholders(text: str, digest: MaterialDigest) -> str: ...
def used_keys(text: str, digest: MaterialDigest) -> set[str]: ...
```

- **query 文本构成**：`query_text = title + "\n" + context_text`，其中 `context_text` 为模板内容（有真模板时）或写作要点（无模板时），二者由调用方 `copilot_writer` 择一传入（对应当前 `template_content` / `chapter_summary` 的取值逻辑）。标题权重高于正文，实现时对 `title` 部分单独加权。
- Top-K 按字符预算（默认 8000 字符）截断，按分数降序累计
- **分类别配额**：先给每个「路由命中类别」分配保底配额，剩余预算再按全局分数填充。防止库增长后单一类别（如 12 条 `型式试验合格证书`）吃光预算、其他类别一条进不来
- **同标题限流**：同一 `title` 在预算内最多占 `MAX_PER_TITLE` 条（默认 5）。用限流而非聚合，避免误合并不同产品的同类报告
- 占位符编号 `M1..Mn` 按分数降序分配
- `render_placeholders` 把 `[[M1]]` 替换为真实 URL；URL 含 `)` 时做转义或尖括号包裹兜底

#### `copilot_writer.py` 改造

`run_copilot_business_writer_sync` 中：

- 删除 `_research()` 调用与 `_build_research_system_prompt` / `_build_research_user_prompt` 的使用
- 改为 `digest = collect_credit_digest(...)` 直调
- 阶段2 写作后执行 `content = render_placeholders(content, digest)`
- 保留旧 researcher 作为 `ZHIBIAO_BUSINESS_LLM_RESEARCH=1` 下的一键回退路径
- 阶段2 的 system prompt 增加图片输出约定：**只允许使用清单中的占位符**，禁止编造 URL

## 4. 错误处理

| 场景 | 行为 |
|---|---|
| 正文出现清单外占位符 `[[M99]]` | 记录 warning，原地降级为 `[待补充]` |
| 材料池为空 | 清单为空，正文自然全 `[待补充]`，不抛异常 |
| 模型不守约、直接编造 URL | 仅记录 warning，不硬改（保留兼容） |
| 索引/打分过程抛异常 | 捕获后返回空 digest（对齐技术标 `_collect_credit_sections` 现有行为） |
| URL 含 `)` 致 Markdown 链接截断 | 回填时转义或尖括号包裹 |

## 5. 测试

- **词表单测**：喂真实 41 条商务标章节标题，断言路由类别，含 `体系认证`→`qualification`、`ISO14001环境管理体系认证证书`→`qualification` 等回归点
- **打分单测**：`体系认证` 命中 `q_type='体系认证'` 的条目；`营业执照` 命中 `CompanyInfo`
- **回填单测**：正常替换、未知占位符降级、URL 含 `)` 边界
- **索引单测**：名称去噪（`.png`、`]N`）、`file_type` 反查为中文 label、`search_text` 含 OCR/`content` 文本、缓存命中不重复查库
- **规模单测**：构造含 50 条同名 `型式试验合格证书` 的索引，断言同标题限流生效且其他类别仍能进入 Top-K（验证分类别配额）
- **回归**：`zhibiao.tests.test_write_integration`、`zhibiao.tests.test_copilot_tools`、`credit_library.tests` 必须通过

## 6. 非目标（本次不做）

- **不改动资信库数据**。人员重复行（张海斌在 lib=1 有两行、身份证号相同、`bidder_identity` 一为 法人 一为 授权代表）与人员证书串库（`StaffCertificate` 名称为「2026年人工智能大会召开时间.png」等非执业证书内容）仅输出补录清单交需求方处理。
- **不补人员/业绩数据**。`Performance` 表 0 行、`Staff` 仅 4 行属数据缺失，代码无法解决；对应章节仍输出 `[待补充]`。
- **不做资信库完备度体检功能**（写作前提示缺失类别）。
- **不引入 jieba 等新依赖**。
- **不修改知识库检索链路**（`knowledge_base/retrieval/`）—— 其 `BM25Reranker` 按整段连续中文切 token，不适用于短标题↔短材料名匹配，故本次不复用，但也不改动它。

## 7. 资信库数据维护约定

检索**只依赖元数据字段**（名称/编号/类型/有效期/用途 + `content`/`ocr_result` 摘要），不解析文件本身内容。因此文件传 PDF 还是 JPG 不影响检索效果，**命名与类型选择才是决定因素**。

### 7.1 命名要求

| 表.字段 | 要求 | 反面样本（实测） |
|---|---|---|
| `OtherMaterial.title` | 填中文可读名称，不带扩展名、不带批传序号 | `'一般纳税人证明.png'`（后缀）、`'试验合格证书]6'`（批传残留） |
| `StaffCertificate.name` | 填真实证书名，**不是文件名** | `'职业证书.png'`（零信息量）、`'2026年人工智能大会召开时间.png'`（内容串库） |
| `StaffCertificate.certificate_type` | 填证书类型，收敛取值 | 4 条全为 `'职业证书'` |
| `Qualification.name` | 带年份区分多年度版本 | 现状良好（如 `'2025年度纳税缴费信用评价信息'`） |

代码会对 `title`/`name` 做去噪（剥 `.png` 等后缀、剥 `]N`），但这只是止损——去噪后各条目往往变得同名，反而触发同标题限流而降低召回。

### 7.2 类型字段要求（收益最大）

`Qualification.q_type`、`HonorCertificate.h_type`、`Patent.certificate_type`、`OtherMaterial.o_type` 目前是自由文本 `CharField`，实测取值混乱：

- `q_type` 有 18 种取值，且 `'ISO9001质量管理体系'` 与 `'体系认证'` 并存（粒度不一致）
- 存在 `'资质证书'`、`'资质认证'` 这类零信息量取值
- `o_type` 被填入 `'★★★★★（五星级）'`，语义上根本不是类型

建议改为 **choices 枚举 + 前端下拉**（`FinanceFile.file_type` 已是此模式，仅工具读取有 bug，由本次代码修复）。这是数据侧改动，但直接决定路由与类内过滤的准确率。

### 7.3 增益项：OCR 文本

给证明材料跑 OCR 并把文本写入 `content`（`OtherMaterial`）或 `ocr_result`（`Qualification`/`StaffCertificate`）。纯图片材料目前只能靠标题匹配；有 OCR 文本后，`search_text` 可命中正文里的报告编号、产品型号等，召回显著改善。`OtherMaterial.content` 已有此类内容（如「报告编号：00901-22TAS01P28D32-30097」）。

### 7.4 数据增删的兼容性

`build_index` 每次从库实时读取，无任何硬编码材料清单 —— **新增、删除、改名、改类型均自动生效**，无需改动代码。索引缓存 TTL 10 分钟，若需在写作过程中立即反映数据变更，重启后端或等待 TTL 过期。

## 8. 交付顺序

1. `credit_index.py` + 名称去噪 —— 可独立验证：打印索引，人工比对 323 条资质 / 39 条其他材料
2. `credit_routing.py` + 词表单测 —— **产出「41 条真实标题 → 材料类别」对照表交需求方确认**（词表定错则后续白做）
3. 工具层修 bug（财务 key/label、示例值、条数上限）+ 新增 `query_other_materials`
4. `credit_digest.py` + 占位符回填
5. 接入 `copilot_writer.py`，端到端跑一个真实商务标章节
6. `write_full_content.py` 去重改稳定 key
