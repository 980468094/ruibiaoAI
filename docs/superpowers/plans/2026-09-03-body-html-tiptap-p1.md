# P1 正文「全 HTML 化 + tiptap」实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 正文生态(TaskCatalogueFull)从 markdown 统一为 HTML——写入链归一、AI prompt 出 HTML、清洗/签名/导出适配、正文编辑器 vditor→tiptap(含 mermaid 编辑态/图库)、存量迁移。

**Architecture:** 写入链落库前用 `looks_like_html` 门控 + `markdown_to_html` 兜底,确保存量 md 行和新 HTML 行都正确存储;5 处 AI prompt 改写直出 HTML(清洗器兜底标签闭合);导出切到 pandoc `-f html`(复用 paste_md 既有 `convert_html_to_docx_bytes`);前端 tiptap 自定义 MermaidCodeBlock 扩展实现编辑态完整渲染。

**Tech Stack:** Python 3.12 / Django / pypandoc(html↔gfm) / BeautifulSoup4(HTML 清洗+签名) / lxml;Vue 3.2 / vite4 / @tiptap/vue-3 ^2 / mermaid(客户端渲染)

## Global Constraints

- Python >=3.12;项目 python = `backend/.venv/Scripts/python.exe`(system python 无 django,禁用 bare python);后端测试 `cd backend && .venv/Scripts/python.exe manage.py test <module> -v 2`
- 前端 pnpm;`pnpm build` 收口;组件 Composition API + `<script setup lang="ts">`
- P0 已落地:docx_to_html.py(looks_like_html/markdown_to_html/html_to_markdown)、template_fill.py(apply_text_replacements/generalize_template_with_llm)、template_typography.py(排版回填)、mammoth 依赖
- 新增后端依赖仅 BeautifulSoup4(已在 requirements);前端新增 tiptap mermaid 相关
- 不触碰 正文生态外:模板页(BusinessTemplate)P0 已定不动、documentSet 非正文页(stpeTwo 不动)
- Conventional commits(feat:/fix:/test:/refactor:),无署名;每任务只提交本任务文件,不 stage 仓库既有未跟踪 WIP
- AI prompt 测试 mock LLM(不发真实调用);mermaid 测试用 fixture,不调 mmdc(环境可能缺二进制)

---

## 依赖图

```
T1 写入链 HTML 归一 ─┬─ T2 MinIO 签名扩展 ─┬─ T6 parse_html_to_tree + 接缝拆除 ─ T8 存量迁移命令
                    │                      │
                    ├─ T3 HTML 清洗器        └─ T7 导出 HTML 适配
                    │
                    └─ T4 AI prompt 改写 ×5 ─ T5 mermaid 匹配器扩展

T9 前端 tiptap 正文编辑器(独立,可与 T1-8 并行启动)
```

接口契约(跨任务共享,先定义):
- `looks_like_html(content) -> bool`(P0 已有,docx_to_html.py:22)
- `markdown_to_html(md) -> str`(P0 已有,docx_to_html.py:63)
- `sign_media_links(content) -> str`(T2 产出;HTML 签 `<img>`/`<a>`,md 签 `![]()`)
- `sanitize_html_chapter_content(html) -> str`(T3 产出;DOM 清洗)
- `parse_html_to_tree(content, title) -> dict`(T6 产出;按 h1~h6 拆树,节点格式同 parse_template_to_tree)

---

## Task 1: 写入链 HTML 归一

**Files:**
- Modify: `backend/zhibiao/views/write_full_content.py`(写入口 619-627 done、1399-1401 改写、1207-1237 save_content 的 serializer)
- Test: `backend/zhibiao/tests/test_write_html_normalize.py`(新建)

**Interfaces:**
- Consumes: P0 `looks_like_html` / `markdown_to_html`(docx_to_html.py)
- Produces: 归一化写入口(落库前 md→html 兜底);AI 生成/改写/手动保存三条路径均出 HTML

- [ ] **Step 1: 写失败测试**
测试:`test_write_normalize`——(a)md 输入 `## 标题\n\n正文` 落库后 content 含 `<h1>`/`<h2`(被转 HTML);(b)HTML 输入 `<p>x</p>` 落库后仍是 `<p>x</p>`(不二次转);(c)空/None 不转。测试 done 事件(619-627)、改写(1399-1401)、手动保存(1207-1237)三个入口。

- [ ] **Step 2: 运行测试确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_html_normalize -v 2`
Expected: FAIL(md 输入落库仍是 md)

- [ ] **Step 3: 实现归一化**
在三个写入口落库前加统一规范化(抽 helper `_normalize_content_to_html(content)`):
```python
from credit_library.services.docx_to_html import looks_like_html, markdown_to_html
def _normalize_content_to_html(content):
    if content and not looks_like_html(content):
        try:
            return markdown_to_html(content)
        except Exception:
            return content
    return content
```
- done 事件(619-627):`full_text = _normalize_content_to_html(full_text)` 在 mermaid 处理(736-850)之后、落库之前。
- 改写(1399-1401):同。
- 手动保存 serializer(`TaskContentDetailCreateUpdateSerializer.validate`,write_full_content.py 附近):对 `content` 字段调 `_normalize_content_to_html`。

- [ ] **Step 4: 运行测试确认通过**
Run: 同 Step 2
Expected: PASS

- [ ] **Step 5: 回归既有测试**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_integration zhibiao.tests.test_rewrite_writer -v 2`
Expected: 既有测试若断言 md 输出,可能需补 `.update(content=...)` 的 HTML 化断言;记录差异但不阻塞(后续 T4 改 prompt 后统一)。

- [ ] **Step 6: 提交**
```bash
git add backend/zhibiao/views/write_full_content.py backend/zhibiao/tests/test_write_html_normalize.py
git commit -m "feat: 正文写入链 HTML 归一(md→html 兜底)"
```

---

## Task 2: MinIO 签名扩展

**Files:**
- Modify: `backend/dvadmin/utils/minio_storage.py`(sign_minio_links_in_markdown:205-255,正则 178)
- Test: `backend/zhibiao/tests/test_sign_media_links.py`(新建)

**Interfaces:**
- Produces: `sign_media_links(content) -> str`(对外统一入口;内部分发 HTML/md)

- [ ] **Step 1: 失败测试**
测试 `test_sign_media_links`:(a)md `![a](/media/x.png)` → 签名后含 `?token=`;(b)HTML `<img src="/media/x.png">` → 含 `?token=`;(c)外链 `http://` 不动;(d)空/None 原样。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_sign_media_links -v 2`

- [ ] **Step 3: 实现**
保留原 `sign_minio_links_in_markdown` 函数(名+行为不动,其它调用方安全),新增分发器:
```python
from bs4 import BeautifulSoup
def sign_media_links(content):
    if not content:
        return content
    if looks_like_html(content):
        soup = BeautifulSoup(content, "html.parser")
        changed = False
        for tag in soup.find_all(["img", "a"]):
            src = tag.get("src") or tag.get("href")
            if src and _is_minio_path(src):  # 复用原函数的路径判定
                new = _sign_one_link(src)     # 复用原函数的签名
                if tag.get("src"): tag["src"] = new
                else: tag["href"] = new
                changed = True
        return str(soup) if changed else content
    return sign_minio_links_in_markdown(content)
```
把原 md 正则签名逻辑抽成 `_is_minio_path`/`_sign_one_link` 复用。

- [ ] **Step 4-5: 测试通过 + 回归**
Run: 同 Step 2 → PASS;回归 `dvadmin/tests/` 若有 minio 测试。

- [ ] **Step 6: 提交**
```bash
git add backend/dvadmin/utils/minio_storage.py backend/zhibiao/tests/test_sign_media_links.py
git commit -m "feat: MinIO 签名扩展支持 HTML <img>/<a>"
```

---

## Task 3: HTML 清洗器

**Files:**
- Create: `backend/zhibiao/Util/html_content_cleaner.py`
- Test: `backend/zhibiao/tests/test_html_content_cleaner.py`

**Interfaces:**
- Produces: `sanitize_html_chapter_content(html) -> str`

- [ ] **Step 1: 失败测试**
(a)输入 `<p>好的,以下是正文</p><p>项目概况</p>` → 删首段元话语,保 `项目概况`;(b)输入 `<pre class="language-mermaid">…</pre>` → 保 pre;(c)输入 `<p data-placeholder="[图：]">占位</p>` → 保;(d)末尾 `<p>字数:100</p>` → 删;(e)清洗后为空返回原文。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_html_content_cleaner -v 2`

- [ ] **Step 3: 实现**
BeautifulSoup 解析,规则:
- 首/末各扫 6 个块元素,命中元话语(正则列表,同 content_cleaner 的 LEADING/TRAILING)则 decompose。
- 保 `<pre>`/`<code>`/`<table>`/带 `data-*` 的标签(不删、不扫内部)。
- 空回退:清洗后 text 为空返回原文。

- [ ] **Step 4-5: 通过 + 回归**
- [ ] **Step 6: 提交**
```bash
git add backend/zhibiao/Util/html_content_cleaner.py backend/zhibiao/tests/test_html_content_cleaner.py
git commit -m "feat: HTML 正文清洗器(DOM + 白名单)"
```

---

## Task 4: AI prompt 改写 ×5(直出 HTML)

**Files:**
- Modify: `backend/zhibiao/copilot_writer.py`(system 71-142, user 155-227)、`backend/zhibiao/copilot_tech_writer.py`(38-88)、`backend/zhibiao/copilot_rewrite_writer.py`(33-38)、`backend/zhibiao/views/write_full_content.py`(技术标 user prompt 328-419)
- Test: `backend/zhibiao/tests/test_prompts_html.py`(新建, mock LLM)

**Interfaces:**
- Produces: 5 处 prompt 输出格式 md → HTML(`<img>`/`<pre><code class="language-mermaid">`/`<p data-placeholder="[图：…]">`/`<table>`)

- [ ] **Step 1: 失败测试**
mock LLM 返回 prompt 里规定的 HTML 片段,断言 prompt 文本含 `<img>`/`<pre><code`/`<table>`(而非 `![](url)`/` ```mermaid `)。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_prompts_html -v 2`

- [ ] **Step 3: 改写 5 处 prompt**
- 商务 `copilot_writer.py`:`![](url)` → `<img src="url" alt="name">`;证照/模板示例同步改。
- 技术 `copilot_tech_writer.py` + write_full_content 技术标 user prompt:` ![img](url) `→ `<img src="url">`;` ```mermaid ` → `<pre><code class="language-mermaid">`:`[图：xxx]` → `<p data-placeholder="[图：xxx]"></p>`;表格示例→ HTML `<table>`。
- 改写 `copilot_rewrite_writer.py`:"保持 Markdown 格式" → "保持 HTML 格式"。

- [ ] **Step 4-5: 通过 + 回归**
- [ ] **Step 6: 提交**
```bash
git add backend/zhibiao/copilot_writer.py backend/zhibiao/copilot_tech_writer.py backend/zhibiao/copilot_rewrite_writer.py backend/zhibiao/views/write_full_content.py backend/zhibiao/tests/test_prompts_html.py
git commit -m "feat: 正文 AI prompt 改写直出 HTML"
```

---

## Task 5: mermaid 匹配器扩展

**Files:**
- Modify: `backend/zhibiao/views/write_full_content.py`(process_mermaid_charts:736-850)
- Test: `backend/zhibiao/tests/test_mermaid_matcher.py`(新建)

**Interfaces:**
- Produces: `process_mermaid_charts` 同时识别 md fence + HTML code-block

- [ ] **Step 1: 失败测试**
(a)输入含 `<pre><code class="language-mermaid">graph TD;A-->B</code></pre>` → 输出含 `<img src="…/media/mermaid/…png">` 且 code-block 被替换;(b)原 md fence 仍生效(向后兼容)。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_mermaid_matcher -v 2`

- [ ] **Step 3: 实现**
在 `process_mermaid_charts` 的 md fence 正则(736-850)前,加 HTML code-block 匹配:
```python
html_block_re = re.compile(r'<pre><code class="language-mermaid">\s*(.*?)\s*</code></pre>', re.DOTALL)
```
匹配到则抽内容走同样的 mmdc 渲染 + 替换逻辑,输出 `<img src="…/media/mermaid/…png">`。md fence 分支保留(存量兼容)。

- [ ] **Step 4-5: 通过 + 回归**
- [ ] **Step 6: 提交**
```bash
git add backend/zhibiao/views/write_full_content.py backend/zhibiao/tests/test_mermaid_matcher.py
git commit -m "feat: mermaid 匹配器扩展支持 HTML code-block"
```

---

## Task 6: parse_html_to_tree + 接缝拆除

**Files:**
- Create: `backend/zhibiao/Util/html_template_parser.py`
- Modify: `backend/credit_library/views/business_template.py`(insert_to_catalog 462-533)
- Test: `backend/zhibiao/tests/test_html_template_parser.py`

**Interfaces:**
- Produces: `parse_html_to_tree(content, title) -> dict`(按 h1~h6 拆树,节点格式{title,level,content,children}同 md 版)

- [ ] **Step 1: 失败测试**
(a)`<h1>标书</h1><h2>致词</h2><p>感谢</p><h2>报价</h2><p>100万</p>` → 树:根"标书"+2 子(h2 致词/报价),各带正文 p;(b)冗余文档标题合并(同 md 版 `_merge_redundant_title_nodes`)。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_html_template_parser -v 2`

- [ ] **Step 3: 实现**
BeautifulSoup 解析,按 h1~h6 建栈拆树(算法同 md 版 `parse_template_to_tree`,只是把 `##` 正则换成 hN 标签遍历)。

- [ ] **Step 4: 接 insert_to_catalog**
在 `insert_to_catalog`(462-533)把 `looks_like_html` 门控分发:
```python
if looks_like_html(content):
    tree = parse_html_to_tree(content, template.name)
else:
    tree = parse_template_to_tree(content, template.name)
```
(去掉 html_to_md 转换,模板 HTML 直通正文树。)

- [ ] **Step 5-6: 通过 + 回归 + 提交**
```bash
git add backend/zhibiao/Util/html_template_parser.py backend/credit_library/views/business_template.py backend/zhibiao/tests/test_html_template_parser.py
git commit -m "feat: parse_html_to_tree + insert_to_catalog 接缝拆除(模板 HTML 直通正文树)"
```

---

## Task 7: 导出 HTML 适配

**Files:**
- Modify: `backend/zhibiao/Util/export_styles.py`(generate_markdown:64-125、convert_table、remove_markdown_headers)、`backend/zhibiao/views/export_bid.py`(markdown_to_docx→html)
- Test: `backend/zhibiao/tests/test_export_html.py`(新建)

**Interfaces:**
- Consumes: paste_md `convert_html_to_docx_bytes`(generator.py:195)
- Produces: 导出链路吃 HTML

- [ ] **Step 1: 失败测试**
(a)节点 content 给 HTML `<table><tr><td>x</td></tr></table>` + `<img src="media/x.png">` → 导出函数返回非空 docx bytes;(b)`resolve_content_images` 处理 `<img src>` → 本地路径。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_export_html -v 2`

- [ ] **Step 3: 实现**
- `generate_markdown`(64-125):标题现拼不动(98 行);节点 content 处理栈中 `remove_markdown_headers` 对 HTML 直接跳过;`resolve_content_images` 改 DOM 版(BeautifulSoup 找 `<img src>`,分 data URI/外链/MinIO 三类处理,复用 material_resolver 的下载逻辑);`convert_table` 保留(HTML→md 表格,后续 pandoc 再转)。
- `export_bid.py`:`markdown_to_docx` → 改调 `convert_html_to_docx_bytes`(paste_md/pastemd/service/document/generator.py:195),走 pandoc `-f html -t docx` + 同套 `beautify_docx_with_config`。

- [ ] **Step 4-5: 通过 + 回归**
- [ ] **Step 6: 提交**
```bash
git add backend/zhibiao/Util/export_styles.py backend/zhibiao/views/export_bid.py backend/zhibiao/tests/test_export_html.py
git commit -m "feat: 导出链路适配 HTML(pandoc -f html)"
```

---

## Task 8: 存量迁移命令

**Files:**
- Create: `backend/zhibiao/management/__init__.py`、`backend/zhibiao/management/commands/__init__.py`、`backend/zhibiao/management/commands/migrate_task_catalogue_full_content_to_html.py`
- Test: `backend/zhibiao/tests/test_migrate_body_html.py`

**Interfaces:**
- Produces: 一次性幂等迁移命令

- [ ] **Step 1: 失败测试**
(a)TaskCatalogueFull 存 md `# 标题` → 跑命令后 content 含 `<h1>`;(b)已是 HTML 不动;(c)二次运行幂等(不再转)。

- [ ] **Step 2: 运行确认失败**
Run: `cd backend && .venv/Scripts/python.exe manage.py test zhibiao.tests.test_migrate_body_html -v 2`

- [ ] **Step 3: 实现**
复用 P0 `migrate_business_template_content_to_html` 模式:遍历 TaskCatalogueFull,`looks_like_html` 跳过,否则 `markdown_to_html`,`update_fields=["content"]`,记 total/converted/skipped/failed。

- [ ] **Step 4-5: 通过 + 回归**
- [ ] **Step 6: 提交**
```bash
git add backend/zhibiao/management backend/zhibiao/tests/test_migrate_body_html.py
git commit -m "feat: TaskCatalogueFull 存量 md→HTML 迁移命令"
```

---

## Task 9: 前端 tiptap 正文编辑器

**Files:**
- Modify: `web/src/views/system/documentSet/component/stpeFourMenu.vue`(vditor→tiptap 重写)、`web/src/views/system/documentSet/component/stpeFour.vue`(getCatalogue 加载)、`web/src/views/system/documentSet/component/data.ts`(processMarkdownImages→processImages)
- Create: `web/src/views/system/documentSet/component/tiptap-mermaid.ts`(自定义 MermaidCodeBlock 扩展)
- Test: 无自动化测试;`pnpm build` + 手工验收收口

**Interfaces:**
- Produces: tiptap 正文编辑器(HTML 编辑 + 图库插入 + mermaid 编辑态 + 附件链接 + 字数)

- [ ] **Step 1: 装依赖**
`web/package.json` 加(与 P0 模板页 tiptap 同系列)`^2.10.0`:
- `@tiptap/extension-link`(附件链接)
- `mermaid`(客户端渲染,devDependencies 或 dependencies)
`cd web && pnpm install --registry=https://registry.npmmirror.com`

- [ ] **Step 2: 自定义 MermaidCodeBlock 扩展**
`tiptap-mermaid.ts`:基于 code-block-lowlight 或原生 CodeBlock扩展,注册 `language: 'mermaid'`;渲染:编辑态显示代码 + 侧/底预览面板(用 `mermaid.render` 渲染为 SVG);保存时可选保留 code-block 或渲染为 `<img>`。

- [ ] **Step 3: 重写 stpeFourMenu.vue**
- 替换 vditor 为 tiptap `Editor` + `EditorContent`。
- 扩展:`StarterKit`(paragraph/heading 注册 `style` 属性——同 P0 模板页,保排版)+ `Image`(inline+base64)+ `Underline` + `Table`+`TableRow/TableCell/TableHeader` + `Link`(openOnBlank) + `MermaidCodeBlock`。
- 自定义工具栏:加粗/斜体/下划线/删除线/H1/H2/无序/有序/插入表格 + **insert-gallery**(自定义按钮,弹图库对话框 → `editor.chain().focus().setImage({src, alt}).run()`)。
- 附件链接:vditor 的 `transformAttachmentLinks`(md `![](url)`→`[name](url)`)不再需要(HTML 化后附件已是 `<a>` 或 `<img>`);若遇 md 残留走 link 扩展渲染。
- 字数:`editor.state.doc.textContent.length`(DOM innerText,非 md 符号剥离)。
- 保存:`editor.getHTML()` → `Updatecontent`(PUT HTML)。
- 加载:`editor.commands.setContent(html)` + `processImages`(data.ts,HTML `<img>` URL 改写)。
- mermaid 预渲染:不再直接操作 vditor DOM(已无);改由 MermaidCodeBlock 扩展的预览面板承担。

- [ ] **Step 4: 改 stpeFour.vue getCatalogue**
`processMarkdownImages(res.data[0].content)` → `processImages(...)`(data.ts 重命名/改写:去 md `![]()` 分支,留 `<img>` + mermaid DOM 处理)。SSE 流式累积同。

- [ ] **Step 5: 构建校验**
Run: `cd web && pnpm build`
Expected: 绿。

- [ ] **Step 6: 手工验收(无自动化测试)**
启动:`cd web && pnpm dev`(后端 `python manage.py runserver 0.0.0.0:8041`)
验收点:
1. 打开一份标书正文 → tiptap 加载 HTML 内容(排版/图片/mermaid 可见)
2. 编辑(改字/加表格/插图库图)→ 保存 → 重开,内容往返一致
3. mermaid 代码块编辑态显示代码 + 预览面板渲染图
4. 字数统计实时更新

- [ ] **Step 7: 提交**
```bash
git add web/package.json web/pnpm-lock.yaml web/src/views/system/documentSet/component/stpeFourMenu.vue web/src/views/system/documentSet/component/stpeFour.vue web/src/views/system/documentSet/component/data.ts web/src/views/system/documentSet/component/tiptap-mermaid.ts
git commit -m "feat: 正文编辑器 vditor→tiptap(HTML + mermaid 编辑态 + 图库)"
```

---

## Self-Review

**1. Spec 覆盖:** 逐项核对 §2 "P1 做"清单——写入链(T1)、prompt(T4)、清洗器(T3)、签名(T2)、编辑器(T9)、导出(T7)、接缝拆除(T6)、迁移(T8)全有对应任务。✅

**2. 占位符扫描:** 无 TBD/TODO;"既有测试若断言 md 输出可能需补"已明确记录为 T5/T6 回归时的已知项,非占位。mermaid 实现细节(`tiptap-mermaid.ts`)在 Step 2 给了技术路径(code-block 扩展 + mermaid.render),implementer 需落地。✅

**3. 类型/接口一致性:**
- `looks_like_html(content) -> bool`(P0)被 T1/T2/T6/T8 消费,签名一致。
- `markdown_to_html(md) -> str`(P0)被 T1/T8 消费。
- `sign_media_links(content) -> str`(T2 产出)被后续导出/前端加载消费(通过 `TaskContentDetailSerializer.get_content`,T2 改)。
- `sanitize_html_chapter_content(html) -> str`(T3 产出)被 T1 写入链调用(需在 T1 Step 3 实现中加入对 HTML 内容调用 T3 清洗器——T1 implementer 注意:md 行走 `_normalize_content_to_html`、AI 直出 HTML 行走 `sanitize_html_chapter_content`)。
- `parse_html_to_tree(content, title) -> dict`(T6 产出)节点格式{title,level,content,children}同 md 版。✅

**4. 依赖:** T2/3/4/5 依赖 T1(写入链先通);T6/7 依赖 T1;T8 依赖 T6;T9 独立。T4(prompt)实际可与 T1 并行(prompt 改写不依赖写入链),但为保守标为依赖。✅

**5. 风险:** mermaid 编辑态完整渲染(决策 3B)是 P1 前端最大难点——`tiptap-mermaid.ts` 需自定义 NodeView 渲染预览面板,implementer 若遇困难应降级为"编辑态只显示 code-block + 保存时渲染 img"并上报 DONE_WITH_CONCERNS。✅ 已在 Task 9 标注。
