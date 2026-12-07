# 商务标「模板保真 + 逐节点三源定稿」架构设计

日期:2026-09-02(2026-09-03 更新目标架构与阶段路线)
状态:目标架构已获用户认可;P0(阶段一)详述待实施

## 1. 背景与痛点

睿标AI 商务标模板管理(`BusinessTemplate`)与正文编辑(documentSet)目前基于 vditor + markdown:

1. **Word 保真丢失**:上传商务标 docx 提取模板走 `markitdown`(docx→markdown 文本),黑体标题、字号、对齐、带边框/合并单元格的表格、下划线、红字 `【占位符】` 基本全丢。
2. **编辑体验差**:vditor 在模板页与正文页展示/编辑体验不佳。
3. **格式不继承**(用户新增的核心诉求):商务标节点生成时,格式应遵守「招标文件规定格式」或「企业内部模板」,当前流程没有这种能力——AI 写全文,格式无从继承。
4. **企业自有模板无处安放**:招标未要求的节点(如法定代表人授权书),企业常用内部模板"本节直接套用",当前无此机制。

## 2. 目标架构:逐节点三源定稿 + 快照

### 2.1 三源优先级

每个商务标节点定稿时,按优先级取格式源:

| 优先级 | 来源 | 何时用 | 产物 |
|---|---|---|---|
| 1 | **招标文件规定格式**(投标函格式、授权书格式等附录) | 招标文件规定了该节点格式 | 该格式填空定稿(否则可能废标) |
| 2 | **企业自有节点模板**(内部 docx/html,带 `【】` 槽) | 招标未硬性规定,或企业坚持用自家的 | 企业模板填空定稿 |
| 3 | **AI 生成** | 纯散文/说明类节点,无固定格式 | AI 起草 + 统一节点样式 |

技术标节点天然无格式源 → 仍走 AI 散文 + pandoc,两套并存。

### 2.2 节点类型识别:招标解析驱动(不另起 AI 归类)

目录来源 = 招标文件解析产出的目录 + 隐含量化节点;用户在目录确认模式可追加企业节点。故 `node_type` 识别挂在已在跑的"招标解析→初步目录"那一步,几乎零额外成本:

- **招标要求节点**:解析时顺手打标准商务标类型码;若招标附了「投标函格式/授权书格式」页 → 挂招标格式源。招标解析识别"该节点需哪些证明材料"→ 顺带挂资信库/图库材料位。
- **用户追加节点**:在目录确认模式追加,选企业模板即绑定类型(拖即绑定)。
- **受控类型词表**:商务标标准章节一二十个(身份证明/授权书/投标函/开标一览表/营业执照/资质/业绩/财务报表/承诺类…),招标提取端与企业模板端共对同一张词表,否则匹配不上。

### 2.3 快照:存两份 + 一个引用

绑定了模板的节点存:

| 字段 | 含义 | 可变性 |
|---|---|---|
| `template_snapshot` | 绑定时冻结的模板原件(带 `【】` 槽,未填值) | 冻结,仅"重同步"覆盖 |
| `content` | 槽填了真值的定稿(编辑/导出那份) | 可编辑、可重填 |
| `source_ref` | 指回模板库原模板(`BusinessTemplate.id` 或招标格式附录) | 只读,溯源/重同步 |
| `source_type` | 招标格式 / 企业模板 / AI | — |
| `node_type` | 受控类型码 | — |
| `snapshot_at` | 快照时间 | — |

不变式:**`content` 永远能从 `template_snapshot` + 槽位值重生成**。

三个操作:

1. **绑定**(用户拖模板 / 招标解析自动挂):拷模板 → `template_snapshot`(冻结)+ `source_ref`。此刻不填值。
2. **填充**(生成时,值已齐):`template_snapshot` + 槽位真值 → 文本节点替换(标签不动)→ `content`。值改了重跑,`template_snapshot` 不动。
3. **重同步**(显式罕见):从 `source_ref` 重拉 → 覆盖 `template_snapshot` → 再 fill。平时永不自动触发,历史标书不漂。

### 2.4 B档槽位取值

- **简单槽** → 项目信息表自动取:`【招标人名称】`→项目.招标人、`【投标人名称】`→本企业名、`【日期】`→投标截止日、`【项目编号】`→项目.编号
- **材料槽** → 系统按节点类型**推荐**候选(这节要营业执照 → 带出最近一份),用户确认;`【营业执照】`/`【资质证书】`/`【业绩证明】` 等
- **文字槽** → AI 起草或人工填
- **槽位注册表**:把 `【】` 名 → 取值来源 映射死,fill 时按表查
- 材料槽不自动选(选错废标),必须人确认

### 2.5 内容格式:统一 HTML

`BusinessTemplate.content` 与 `TaskCatalogueFull.content` 终态均为 HTML。理由:保真转换器(mammoth)目标即 HTML;tiptap 原生 HTML;快照定稿需可编辑可导出。markdown 仅作为 P0 阶段接缝临时存在(见 3.5)。

### 2.6 把"填空不动格式"从 XML 层搬到 HTML 层

对照调研(DeepSeek 方案)的正解:保真最高 = 不动格式,在 docx OOXML 里把项目词替换成占位符,复用即填空,100% 保真。

编辑器路线下目标必须是 HTML,故保留该思路内核、换作用层:**不让 LLM 重打正文**(重打 = 格式死)。docx → mammoth 转 HTML(格式进入 HTML)→ LLM 只返回「把哪些词替换成哪个 `【占位符】`」清单 → 代码在 HTML 文本节点上确定性替换,标签与属性不动 → 存 HTML。LLM 只"认词",不"写字"。"模型输出 markdown 导致格式丢失"在设计上消失。

## 3. 阶段路线

| 阶段 | 范围 | 验收出口 |
|---|---|---|
| **P0(本文详述)** | 模板页 Word→HTML(mammoth)+ 填空引擎 + tiptap 模板页 + HTML 存储 + html→md 接缝 | 拖商务标 docx 进模板库 → 存/编/预览皆 Word 原样 HTML;插入正文树节点为 HTML |
| **P1** | 正文 `TaskCatalogueFull` 全 HTML 化 + 正文 tiptap(移植 mermaid/图库/附件/字数)+ 导出 HTML→docx 适配(`<img>` 分支) | 全站内容统一 HTML,无 md/HTML 混合态 |
| **P2** | node_type 词表 + 招标解析打类型 + 企业模板库按类型重组 + 快照绑定 + B档填充引擎 + 槽位注册表/取值管道 + 来源规划屏 | 真正的"三源填空生成"产品能力 |

P0 的填空引擎 = P2 快照填充的同一代码路径(泛化时填 `【】`、定稿时填真值),P0 是地基非过渡品。

## 4. P0 详述(阶段一)

### 4.1 范围

**P0 做**:
- `BusinessTemplate.content` = HTML;docx→HTML(mammoth,含 `.doc` 预处理)
- LLM 填空清单 + 代码确定性替换(文本节点级)= 填空引擎雏形
- `VditorField.vue` → tiptap(HTML 编辑)
- `get_content_html` 直出原始 HTML;存量 md 迁移命令
- `insert_to_catalog` 入口 HTML→md 接缝
- 服务端测试

**P0 不做(留 P1/P2)**:
- `TaskCatalogueFull.content` 转 HTML、4 个 LLM writer/rewrite/extract prompt 改写
- `template_parser` 原生 HTML 拆树(接缝已够)
- mermaid / 图库插入 / 附件改写 / 字数统计 的 tiptap 移植(stpeFourMenu)
- 导出 `material_resolver` 的 `<img>` 分支
- `content_cleaner`、`sign_minio_links_in_markdown` 的 HTML 化
- stpeTwo.vue 只读预览
- node_type 词表、快照绑定、B档填充、槽位管道、来源规划屏(均 P2)

### 4.2 架构组成

**转换(docx → HTML)**
- 后端新增依赖 `mammoth`(PyPI 1.12.1,官方 Python 端口)。
- `credit_library/views/business_template.py` 的 `_read_file_content`(约 :320)不再用 `markitdown`,改 `mammoth.convert_to_html`。
- `.doc` 旧格式:mammoth 只读 `.docx`,先经服务器已有 LibreOffice `soffice --convert-to docx` 再转。
- `markitdown` 依赖保留(知识库等其它模块仍在用),仅商务标模板路径停用。

**填空/泛化(LLM 只注释)**
- 新增一步可选「泛化」:LLM 读 mammoth HTML 的文本,返回 JSON 清单 `[{find, replace}]`(例:具体招标人/公司/日期 → `【招标人名称】`/`【日期】`)。
- 后端用 HTML 解析(lxml/html.parser)只替换文本节点内容,标签/属性不变。
- `find` 未命中 → warning 留待编辑器人工复查;命中异常 → 提示。tiptap 作兜底人工纠错界面。
- 上传即空白模板(无项目专属信息)→ 清单为空,原样入库。

**编辑器(vditor → tiptap)**
- `web/src/views/system/creditInformation/businessTemplate/VditorField.vue` 替换为 tiptap,直接编辑 HTML;保存走既有 `content` 字段(PUT HTML)。
- 编辑器内 `【】` 高亮/decorator 属锦上添花,不在 P0 必做范围。

**预览**
- 模板预览活跃消费点 `stpeFour.vue:1077`(v-html)+ `crud.tsx:122` content_html 列:content 即 HTML,后端直接给原始 HTML,前端不再二次渲染。
- 清理 `markdownify` HTML→md 回退路径(business_template.py:96-105 已基本失效)。

**HTML↔md 接缝(不炸正文生态的关键)**
- `parse_template_to_tree`(`zhibiao/Util/template_parser.py`,仅认 md `#`)+ `insert_to_catalog`(`business_template.py:407`)是模板→正文树入口。
- P0 在入口先 HTML→gfm/pandoc(栈里已带 `html→gfm`),转 md 后原 md 拆树/落库代码零改动;正文节点 P0 阶段仍为 md。
- 该接缝临时,P1 正文全 HTML 化后改直通并删除。
- 临时代价:模板富格式(合并表格)进正文降级为 md 表,与"正文生态现为 md"一致;P1 消除。

### 4.3 数据迁移

- 管理命令:将 `BusinessTemplate.content` 存量 markdown → HTML(`pandoc gfm→html`),一次执行;记录受影响行数与失败项。

### 4.4 测试

- docx fixture(可复用 demo `make_sample.py` 思路):断言 mammoth HTML 含 `<table>/rowspan/<strong>/<u>/【】` 等。
- 填空替换:只改文本、标签/属性不变;find 未命中走 warning。
- 接缝:同一模板 HTML→md 后拆树结果与纯 md 输入等价。
- 迁移幂等、序列化 content 往返一致。
- 前端:tiptap 加载/保存 HTML 往返(手工验收)。

### 4.5 风险与缓解

| 风险 | 缓解 |
|---|---|
| mammoth 对文本框/浮动元素/极端版式有天花板 | 商务标多为表格/列表/字体,覆盖度高;超范围文档由编辑器人工修订 |
| `.doc` 依赖 LibreOffice | 栈内已有 soffice;转换失败给明确错误 |
| 填空 find 需精确匹配文本 | 编辑器人工复查兜底 + 未命中 warning |
| P0 期正文出现 md 为主 + 模板 HTML 节点短暂混合 | 接缝强制 HTML→md,正文侧不出现 HTML 节点;P1 再统一 |
| mammoth 默认丢字号/字体/对齐(语义 HTML) | 商务标模板可接受;若需逼近 90%,后续加 mammoth styleMap + 排版 CSS(P0 之后增强项) |