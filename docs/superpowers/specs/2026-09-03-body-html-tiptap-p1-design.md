# P1 设计:正文「全 HTML 化 + tiptap 编辑器 + 导出适配」

日期:2026-09-03
状态:待用户认可

## 1. 目标与背景

P0 已落地:商务标模板(`BusinessTemplate`)上传 Word → mammoth HTML + 排版回填 + tiptap 编辑,content 统一为 HTML。

P1 把**正文生态**从 markdown 统一为 HTML,同时把你主诉的「正文编辑难用」一并解决:
- `TaskCatalogueFull.content` 存储格式 md → **HTML**
- 正文编辑器(documentSet `stpeFourMenu`)vditor → **tiptap**(编辑 HTML)
- 导出链路适配:md 中转 → **HTML 直出 docx**
- 拆掉 P0 的 `insert_to_catalog` 临时接缝(html→md),模板 HTML 直通正文树

## 2. 范围

**P1 做:**
- 写入链统一 HTML:AI 生成/改写/手动保存三条写入口,落库前归一化为 HTML(`looks_like_html` 门控 + md→html 兜底)
- AI prompt(5 处)改写:输出格式 md → HTML(`<img>` / `<pre><code class="language-mermaid">` / `<p data-placeholder="[图：]">` / `<table>`)
- 清洗器:新增 `sanitize_html_chapter_content`(DOM + 白名单 class,替掉行级 md 正则的 `content_cleaner`)
- MinIO 签名:`sign_minio_links_in_markdown` 扩展为同时处理 `<img src>`(或更名 `sign_media_links`)
- 正文编辑器 vditor→tiptap:移植图库插入 / mermaid 预渲染 / 附件链接 / 字数统计
- 导出:`generate_markdown` + pandoc-md → `convert_html_to_docx_bytes` + pandoc-html(利用 `paste_md/pastemd` 既有设施)
- 拆 `insert_to_catalog` 接缝:模板 HTML 直通 `parse_template_to_tree`(需树解析器加 HTML 分支,或模板插入前仍转 md——见 §4 决策)
- 存量迁移:一次性 md→html 命令(复用 P0 `migrate` 模式)

**P1 不做(留 P2):**
- node_type 词表 / 招标解析打类型 / 企业模板库按类型重组
- 快照绑定 / B 档槽位填充引擎 / 来源规划屏
- 「提取模板」(扫描)链路保真重做(它依赖 prompt 改写,但业务逻辑独立,留 P2)

## 3. 关键架构决策(已获用户认可:1A, 2A, 3B)

### 3.1 AI 输出格式:直接出 HTML ✅

5 处 prompt 改写,LLM 吐 `<img>` / `<pre><code class="language-mermaid">` / `<p data-placeholder="[图：…]">` / `<table>`。端到端单一格式,无转换损耗,与 tiptap/导出天然对齐。LLM 偶出标签不闭合由清洗器(§4.1)兜底。

### 3.2 mermaid:编辑态完整 code-block 渲染 ✅

- 后端 `process_mermaid_charts` 匹配器扩展为**同时识别 md fence 和 HTML `<pre><code class="language-mermaid">`**(过渡期两种格式并存);输出统一为 `<img src="…/media/mermaid/…png">`。
- **前端 tiptap 自定义 mermaid code-block 扩展**(完整编辑态渲染):编辑态显示代码块(带语法高亮/实时预览),预览/保存前可选渲染为 `<img>`。P1 即交付完整编辑态,不留 P2。

### 3.3 正文树(parse_template_to_tree)加 HTML 分支 ✅

新增 `parse_html_to_tree(content, title)`(用 BeautifulSoup 按 `<h1>`~`<h6>` 拆树,非 md `#`);模板插入走 HTML 分支,正文 md 行仍走 md 分支(兼容存量未迁移行)。`insert_to_catalog` 按 `looks_like_html` 分发。

## 4. 技术方案

### 4.1 写入链统一 HTML
- 写入口归一:在 `TaskContentDetailCreateUpdateSerializer.validate`(手动保存)和 `write_full_content` 的 done/改写落库前,加统一规范化:
  ```python
  if content and not looks_like_html(content):
      content = markdown_to_html(content)  # pypandoc gfm→html
  ```
- AI prompt 改写后,模型直出 HTML,同上兜底。
- `content_cleaner` 保留(md 兼容),新增 `sanitize_html_chapter_content`(BeautifulSoup DOM:删元话语 class `.ai-meta`、保 `<pre.mermaid-placeholder>`/`<p data-gallery-placeholder>`);写入时按格式分发。

### 4.2 MinIO 签名扩展
`sign_minio_links_in_markdown` → `sign_media_links(content)`:
- 若 `looks_like_html`:用 BeautifulSoup 找 `<img src>` + `<a href>` 签 MinIO;
- 否则走原 md `![]()` 正则。

### 4.3 导出链路切 HTML
- `generate_markdown` 保留标题现拼(`#` 不读 content),节点 content 处理栈中 `resolve_content_images` 改为 DOM 版(找 `<img src>`),`remove_markdown_headers` 对 HTML 直接跳过。
- `markdown_to_docx` → `convert_html_to_docx_bytes`(既有 `paste_md/pastemd/service/document/generator.py:195`),走 pandoc `-f html -t docx` + 同套 `beautify_docx_with_config`。

### 4.4 正文编辑器 vditor→tiptap
- `stpeFourMenu` 重写为 tiptap:`StarterKit`(paragraph/heading 注册 style,同 P0)+ `Image`(base64+url)+ `Underline` + `Table` + `TableRow/Cell/Header` + 自定义 **MermaidCodeBlock** 扩展。
- **Mermaid 编辑态完整渲染**(决策 3B):自定义 code-block 扩展,language=`mermaid`;编辑态显示代码 + 实时预览面板(用 mermaid.js 渲染),保存时可选保留代码块或渲染为 `<img>`。移植 vditor 的 `mmdc` 预渲染 + `fix_mermaid_with_llm` 修复链路。
- 图库插入:自定义 `insert-gallery` 工具栏按钮 → 弹图库对话框 → 选图后 `editor.chain().focus().setImage({src, alt}).run()` 插 `<img>`(替换 `[图：xxx]` 占位符)。
- 附件链接:非图片附件用 tiptap link 扩展渲染为可点 `[name](url)`。
- 字数统计:按 DOM `innerText` 计(非 md 符号剥离)。
- 保存:`editor.getHTML()` → `Updatecontent`(PUT HTML)。
- 加载:`editor.commands.setContent(html)` + `processImages`(HTML `<img>` URL 改写,兼容 md 分支留到存量迁移完)。

### 4.5 存量迁移
- 管理命令 `migrate_task_catalogue_full_content_to_html`(复用 P0 模式):TaskCatalogueFull 存量 md→html,幂等,记数。

## 5. 迁移/测试

- 迁移命令幂等(已 HTML 跳过),记录受影响行数。
- 测试改写:
  - 写入链:`looks_like_html` 门控 + md→html 兜底往返。
  - 清洗器:HTML 版保 `<pre>`/`<p data-*>`,删元话语。
  - 导出:`convert_html_to_docx_bytes` 对 HTML 表格/图片/material 链接产 docx 字节断言非空。
  - 树解析:`parse_html_to_tree` 按 h1~h6 拆树,等价 md 输入。
  - prompt 改写:LLM 输出含 `<img>`/`<pre><code>`(mock 断言,不发真实 LLM)。
- 前端:tiptap 加载/保存 HTML 往返 + 图库插入 + mermaid 预渲染(手工验收)。

## 6. 风险

| 风险 | 缓解 |
|---|---|
| LLM 出 HTML 标签不闭合 | `sanitize_html_chapter_content`(BeautifulSoup 容错解析)+ 单元测 |
| mermaid 过渡期 md/HTML 两种格式并存 | 匹配器同时识别 md fence + HTML code-block;存量迁移后只剩 HTML |
| prompt 改写后模型输出漂移 | 保留 md→html 兜底(写入链),即使模型仍出 md 也正确存储 |
| tiptap 图片 base64 体积 | 暂保留(同 P0);P1 不做图库上传(留 P2) |
| 存量 md 行在迁移前被新编辑器打开 | 读取侧 `looks_like_html` 兜底转 HTML(同 §4.1);迁移命令部署时跑 |
