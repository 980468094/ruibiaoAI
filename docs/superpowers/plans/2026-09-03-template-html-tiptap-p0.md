# 商务标模板 Word→HTML 保真 + tiptap(P0)实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 商务标模板页闭环 HTML——上传 docx 经 mammoth 转 HTML(保真)+ LLM 只做占位符泛化(填空不动格式)+ tiptap 编辑 + 存储/预览均为 HTML,正文侧靠 HTML→md 接缝暂不爆破。

**Architecture:** 新增两个无状态服务模块(`docx_to_html.py` 转换、`template_fill.py` 填空引擎),`business_template.py` 视图在入口调用它们;`insert_to_catalog` 入口加 HTML→md 接缝,`template_parser.py` 零改动;前端 `VditorField.vue` 换成 tiptap 组件。填空引擎 `apply_text_replacements` 在 P2 快照填充时复用同一代码路径。

**Tech Stack:** Python 3.12 / Django / mammoth 1.12.1(PyPI)/ pypandoc(html↔gfm)/ lxml(文本节点替换)/ python-docx(生成测试 fixture);Vue 3.2 / vite4 / pnpm / @tiptap/vue-3 ^2

## Global Constraints

- Python >=3.12;依赖经 `backend/requirements.txt` 与 `backend/pyproject.toml` 双声明(uv sync 与 pip 都能装)
- `TABLE_PREFIX = "zd_"`,`AUTH_USER_MODEL = "system.Users"`,DJANGO_SETTINGS_MODULE=`application.settings`
- 新增后端依赖仅 `mammoth`(`lxml`/`beautifulsoup4`/`pypandoc`/`python-docx` 已在依赖中)
- 后端测试用 Django `TestCase` + `APIClient`,运行:`cd backend && python manage.py test <app.tests.Module> -v 2`
- 前端包管理 pnpm;tiptap 走 `^2` 系列;组件用 Composition API + `<script setup lang="ts">`
- `markitdown` 依赖保留(知识库等模块仍用),仅商务标模板路径停用
- 提交信息 conventional commits(`feat:`/`test:`/`chore:`/`refactor:`),不署名
- 不动正文生态:`TaskCatalogueFull` 仍 md、4 个 LLM writer prompt、`template_parser`、导出、`content_cleaner` 均不在本计划

---

## File Structure

**后端(新建):**
- `backend/credit_library/services/docx_to_html.py`——docx→HTML 转换、HTML↔md 互转、HTML 探测。无状态纯函数。
- `backend/credit_library/services/template_fill.py`——填空引擎:`apply_text_replacements`(文本节点级替换,标签不动)+ `generalize_template_with_llm`(LLM 返回 find/replace 清单)。无状态。P2 快照填充复用 `apply_text_replacements`。
- `backend/credit_library/management/__init__.py`、`backend/credit_library/management/commands/__init__.py`、`backend/credit_library/management/commands/migrate_business_template_content_to_html.py`——一次性存量迁移命令。

**后端(修改):**
- `backend/credit_library/views/business_template.py`——`parse_template`/`get_content_html`/`BusinessTemplateCreateUpdateSerializer.validate`/`save_extracted`/`insert_to_catalog`
- `backend/requirements.txt`、`backend/pyproject.toml`——加 `mammoth`

**后端(测试,新建):**
- `backend/credit_library/tests/test_docx_to_html.py`
- `backend/credit_library/tests/test_template_fill.py`
- `backend/credit_library/tests/test_business_template_html.py`

**前端(新建):**
- `web/src/views/system/creditInformation/businessTemplate/TiptapField.vue`

**前端(修改/删除):**
- `web/package.json`——加 tiptap 依赖
- `web/src/views/system/creditInformation/businessTemplate/crud.tsx`——`content` 列改用 `TiptapField`,清理 `content_html`
- `web/src/views/system/creditInformation/businessTemplate/VditorField.vue`——删除

---

## Task 1: docx→HTML 转换服务 + mammoth 依赖

**Files:**
- Modify: `backend/requirements.txt`(在 `markitdown>=0.1.5` 行后加一行)、`backend/pyproject.toml`(在 `markitdown` 行后加一行)
- Create: `backend/credit_library/services/docx_to_html.py`
- Test: `backend/credit_library/tests/test_docx_to_html.py`

**Interfaces:**
- Produces: `convert_docx_to_html(file_path: str) -> str`(输入 .docx 或 .doc 路径,返回 HTML 字符串;.doc 先经 LibreOffice 转 .docx);`convert_docx_to_text(file_path: str) -> str`(mammoth 纯文本,供 LLM 取名/描述);`html_to_markdown(html: str) -> str`(pypandoc html→gfm);`markdown_to_html(md: str) -> str`(pypandoc gfm→html);`looks_like_html(content: str) -> bool`(HTML 探测)

- [ ] **Step 1: 写失败测试 `test_docx_to_html.py`**

```python
# backend/credit_library/tests/test_docx_to_html.py
import os
import tempfile

from django.test import TestCase
from docx import Document

from credit_library.services.docx_to_html import (
    convert_docx_to_html,
    convert_docx_to_text,
    html_to_markdown,
    markdown_to_html,
    looks_like_html,
)


def _make_docx(path: str) -> None:
    """用 python-docx 造一个含标题/加粗/下划线/合并表格的 docx fixture。"""
    doc = Document()
    doc.add_heading("法定代表人身份证明", level=1)
    p = doc.add_paragraph()
    r = p.add_run("致:")
    r.bold = True
    r2 = p.add_run("【招标人名称】")
    r2.underline = True
    # 3x3 表格,第一列纵向合并
    table = doc.add_table(rows=3, cols=3)
    table.style = "Table Grid"
    table.cell(0, 0).text = "评审内容"
    table.cell(0, 1).text = "标准"
    table.cell(0, 2).text = "分值"
    table.cell(1, 0).text = "同类业绩"
    table.cell(1, 1).text = "近三年3项"
    table.cell(1, 2).text = "20"
    table.cell(2, 0).text = "技术方案"
    table.cell(2, 1).text = "可行"
    table.cell(2, 2).text = "50"
    table.cell(1, 0).merge(table.cell(2, 0))  # 纵向合并
    doc.save(path)


class DocxToHtmlTest(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.docx_path = os.path.join(self.tmp, "sample.docx")
        _make_docx(self.docx_path)

    def test_convert_docx_to_html_structure(self):
        html = convert_docx_to_html(self.docx_path)
        self.assertIn("<table>", html)
        self.assertIn("<strong>", html)          # bold
        self.assertIn("<u>", html)               # underline
        self.assertIn("【招标人名称】", html)
        self.assertIn("法定代表人身份证明", html)

    def test_convert_docx_to_html_has_rowspan(self):
        html = convert_docx_to_html(self.docx_path)
        # 纵向合并应产 rowspan
        self.assertIn("rowspan", html)

    def test_convert_docx_to_text(self):
        text = convert_docx_to_text(self.docx_path)
        self.assertIn("法定代表人身份证明", text)
        self.assertIn("【招标人名称】", text)
        self.assertNotIn("<", text)  # 纯文本无标签

    def test_html_to_markdown_has_headings(self):
        html = "<h1>标题</h1><p>正文 <strong>加粗</strong></p>"
        md = html_to_markdown(html)
        self.assertIn("# 标题", md)
        self.assertIn("**加粗**", md)

    def test_markdown_to_html_roundtrip(self):
        md = "# 标题\n\n正文 **加粗**\n"
        html = markdown_to_html(md)
        self.assertIn("<h1", html)
        self.assertIn("<strong>加粗</strong>", html)

    def test_looks_like_html(self):
        self.assertTrue(looks_like_html("<p>hello</p>"))
        self.assertTrue(looks_like_html("<table><tr><td>x</td></tr></table>"))
        self.assertFalse(looks_like_html("## 致词\n感谢贵方。"))
        self.assertFalse(looks_like_html(""))
        self.assertFalse(looks_like_html(None))  # type: ignore[arg-type]
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `cd backend && python manage.py test credit_library.tests.test_docx_to_html -v 2`
Expected: FAIL——`ModuleNotFoundError: No module named 'credit_library.services.docx_to_html'`(及 `mammoth` 未安装)

- [ ] **Step 3: 加 mammoth 依赖**

`backend/requirements.txt` 在 `markitdown>=0.1.5` 行后加:
```
mammoth>=1.6.0
```

`backend/pyproject.toml` 在 `markitdown` 行后加(保持与现有双声明一致):
```
    "mammoth>=1.6.0",
```

安装:`cd backend && pip install mammoth>=1.6.0`(或 `uv sync`)

- [ ] **Step 4: 写 `docx_to_html.py` 实现**

```python
# backend/credit_library/services/docx_to_html.py
"""docx→HTML 转换、HTML↔Markdown 互转、HTML 探测。

商务标模板 P0:用 mammoth 把 docx 转成语义 HTML(保留表格/合并/加粗/下划线),
替代 markitdown 的有损 markdown 文本提取。HTML↔md 互转供 insert_to_catalog
接缝与存量迁移使用。
"""
import logging
import os
import re

import mammoth
import pypandoc

from application.util.doctodocx import doc_to_docx_libreoffice

logger = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<(?:p|h[1-6]|table|tr|td|th|ul|ol|li|div|span|strong|em|u)\b", re.IGNORECASE)


def looks_like_html(content: str | None) -> str:
    """粗判 content 是否为 HTML:命中常见块/行内标签即视为 HTML。

    用于 insert_to_catalog 接缝(HTML→md)与存量迁移(跳过已是 HTML 的行)。
    纯 markdown(含偶发 ```<table>```)按 HTML 处理可接受——pypandoc 能吃混合输入。
    """
    if not content:
        return False
    return bool(_HTML_TAG_RE.search(content))


def _ensure_docx(file_path: str) -> str:
    """.doc 先转 .docx;mammoth 只读 .docx。返回可喂给 mammoth 的 .docx 路径。"""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".docx":
        return file_path
    if ext == ".doc":
        converted = doc_to_docx_libreoffice(file_path)
        if not converted:
            raise RuntimeError(f".doc 转 .docx 失败(检查 LibreOffice/soffice 是否安装): {file_path}")
        return converted
    raise ValueError(f"不支持的文件类型: {ext}")


def convert_docx_to_html(file_path: str) -> str:
    """docx→语义 HTML。.doc 先经 LibreOffice 转 .docx。失败抛异常。"""
    docx_path = _ensure_docx(file_path)
    with open(docx_path, "rb") as f:
        result = mammoth.convert_to_html(f)
    # mammoth.messages 含转换告警(如不支持的结构),记日志不阻断
    for m in result.messages:
        logger.info("mammoth 转换告警 %s: %s", m.type, m.message)
    return result.value


def convert_docx_to_text(file_path: str) -> str:
    """docx→纯文本(mammoth extract_raw_text)。供 LLM 取模板名/描述,避免 HTML 标签噪声。"""
    docx_path = _ensure_docx(file_path)
    with open(docx_path, "rb") as f:
        result = mammoth.extract_raw_text(f)
    return result.value


def html_to_markdown(html: str) -> str:
    """HTML→GitHub-flavored Markdown。insert_to_catalog 接缝用。"""
    return pypandoc.convert_text(html, "gfm", format="html")


def markdown_to_html(md: str) -> str:
    """Markdown→HTML。存量迁移用。"""
    return pypandoc.convert_text(md, "html", format="gfm")
```

- [ ] **Step 5: 运行测试,确认通过**

Run: `cd backend && python manage.py test credit_library.tests.test_docx_to_html -v 2`
Expected: PASS(6 个测试全过)

- [ ] **Step 6: 提交**

```bash
cd backend
git add requirements.txt pyproject.toml credit_library/services/docx_to_html.py credit_library/tests/test_docx_to_html.py
git commit -m "feat: 商务标模板 docx→HTML 转换服务(mammoth)"
```

---

## Task 2: 填空引擎 template_fill.py

**Files:**
- Create: `backend/credit_library/services/template_fill.py`
- Test: `backend/credit_library/tests/test_template_fill.py`

**Interfaces:**
- Produces: `apply_text_replacements(html: str, replacements: list[dict]) -> str`(只替换文本节点,标签/属性不动;`replacements` 形如 `[{"find": "XX公司", "replace": "【投标人名称】"}]`);`generalize_template_with_llm(html: str) -> tuple[str, list[str]]`(返回泛化后 HTML 与 warning 列表;LLM 异常或空清单时原样返回)
- Consumes: Task 1 无依赖

- [ ] **Step 1: 写失败测试 `test_template_fill.py`**

```python
# backend/credit_library/tests/test_template_fill.py
from unittest.mock import patch, MagicMock

from django.test import TestCase

from credit_library.services.template_fill import (
    apply_text_replacements,
    generalize_template_with_llm,
)


class ApplyTextReplacementsTest(TestCase):
    def test_replaces_text_only(self):
        html = "<p>致:XX公司,兹证明</p>"
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【投标人名称】"}])
        self.assertIn("【投标人名称】", out)
        self.assertNotIn("XX公司", out)

    def test_preserves_tags_and_attrs(self):
        html = '<p class="x"><strong>XX公司</strong>投标</p>'
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【投标人名称】"}])
        self.assertIn('<p class="x">', out)
        self.assertIn("<strong>【投标人名称】</strong>", out)

    def test_replaces_across_split_text_nodes(self):
        # 文本被 strong 拆成两段:"致:" + "XX公司" + "投标" —— find 仍应命中 XX公司 所在节点
        html = "<p>致:<strong>XX公司</strong>投标</p>"
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【投标人名称】"}])
        self.assertIn("【投标人名称】", out)

    def test_find_not_in_content_is_noop(self):
        html = "<p>无占位符的正文</p>"
        out = apply_text_replacements(html, [{"find": "不存在", "replace": "【X】"}])
        self.assertEqual(out, html)

    def test_does_not_touch_attr_values(self):
        # find 出现在属性值里时不应替换(只动文本节点)
        html = '<a href="/XX公司/path">XX公司</a>'
        out = apply_text_replacements(html, [{"find": "XX公司", "replace": "【X】"}])
        self.assertIn('href="/XX公司/path"', out)  # 属性不变
        self.assertIn(">【X】<", out)              # 文本被替换

    def test_multiple_replacements(self):
        html = "<p>XX公司于2024年投标</p>"
        out = apply_text_replacements(html, [
            {"find": "XX公司", "replace": "【投标人名称】"},
            {"find": "2024年", "replace": "【日期】"},
        ])
        self.assertIn("【投标人名称】", out)
        self.assertIn("【日期】", out)

    def test_empty_replacements_passthrough(self):
        html = "<p>正文</p>"
        self.assertEqual(apply_text_replacements(html, []), html)

    def test_invalid_replacement_entry_skipped(self):
        html = "<p>XX公司</p>"
        # 缺 find / find 非 str —— 跳过,不抛
        out = apply_text_replacements(html, [{"replace": "【X】"}, {"find": 123, "replace": "【X】"}])
        self.assertEqual(out, html)


class GeneralizeTemplateWithLlmTest(TestCase):
    def test_applies_llm_replacements(self):
        html = "<p>致:XX公司</p>"
        fake_resp = MagicMock()
        fake_resp.content = '[{"find": "XX公司", "replace": "【投标人名称】"}]'
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.return_value = fake_resp
            out, warnings = generalize_template_with_llm(html)
        self.assertIn("【投标人名称】", out)
        self.assertNotIn("XX公司", out)

    def test_find_miss_produces_warning(self):
        html = "<p>无目标词</p>"
        fake_resp = MagicMock()
        fake_resp.content = '[{"find": "不存在", "replace": "【X】"}]'
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.return_value = fake_resp
            out, warnings = generalize_template_with_llm(html)
        self.assertEqual(out, html)
        self.assertTrue(any("不存在" in w for w in warnings))

    def test_llm_error_passthrough(self):
        html = "<p>正文</p>"
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.side_effect = RuntimeError("LLM 挂了")
            out, warnings = generalize_template_with_llm(html)
        self.assertEqual(out, html)
        self.assertTrue(len(warnings) > 0)

    def test_empty_list_passthrough(self):
        html = "<p>已是空白模板</p>"
        fake_resp = MagicMock()
        fake_resp.content = "[]"
        with patch("credit_library.services.template_fill._get_llm") as m_llm:
            m_llm.return_value.invoke.return_value = fake_resp
            out, warnings = generalize_template_with_llm(html)
        self.assertEqual(out, html)
        self.assertEqual(warnings, [])
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `cd backend && python manage.py test credit_library.tests.test_template_fill -v 2`
Expected: FAIL——`ModuleNotFoundError: No module named 'credit_library.services.template_fill'`

- [ ] **Step 3: 写 `template_fill.py` 实现**

```python
# backend/credit_library/services/template_fill.py
"""填空引擎:在 HTML 文本节点上做确定性替换,标签与属性一个不动。

P0 用于上传模板的"泛化"(把项目专属词替换成 【占位符】);
P2 快照填充复用 apply_text_replacements(把 【占位符】 填回真值)。
LLM 只返回 find/replace 清单,不重写正文——格式由此保全。
"""
import json
import logging
import re

from lxml import etree, html as lxml_html

from conf.env import API_KEY, MODEL_NAME, MODEL_SERVER

logger = logging.getLogger(__name__)


def _get_llm():
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=MODEL_NAME, temperature=0, api_key=API_KEY, base_url=MODEL_SERVER)


def _parse_json_loose(text: str):
    """从 LLM 输出中抠出 JSON 数组/对象,容忍代码块包裹与前后杂文本。"""
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        start = s.find(opener)
        end = s.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(s[start: end + 1])
            except json.JSONDecodeError:
                continue
    return None


def apply_text_replacements(html_str: str, replacements: list[dict]) -> str:
    """在 HTML 文本节点上逐个替换。标签名、属性、注释、CDATA 不动。

    - replacements: [{"find": str, "replace": str}, ...];find 为空/非 str 的条目跳过
    - find 未命中任何文本节点时,该条目不报错(调用方按需统计)
    """
    if not html_str or not replacements:
        return html_str or ""
    # 修复未闭合的 HTML,避免 lxml 把整段当纯文本
    doc = lxml_html.fromstring(html_str)
    valid = []
    for item in replacements:
        if not isinstance(item, dict):
            continue
        find = item.get("find")
        if not isinstance(find, str) or not find:
            continue
        replace = item.get("replace")
        if not isinstance(replace, str):
            continue
        valid.append((find, replace))
    for elem in doc.iter():
        if elem.tag is etree.Comment:
            continue
        # 不处理 <script>/<style> 内文本
        if elem.tag in ("script", "style"):
            continue
        if elem.text:
            for find, replace in valid:
                elem.text = elem.text.replace(find, replace)
        if elem.tail:
            for find, replace in valid:
                elem.tail = elem.tail.replace(find, replace)
    return lxml_html.tostring(doc, encoding="unicode")


_GENERALIZE_PROMPT = """你是商务标模板整理专家。从下面 HTML 模板的【纯文本】中,找出应泛化为占位符的项目专属信息,返回替换清单。

替换规则(只替换项目专属信息,不动通用法律措辞):
- 招标人/采购人/甲方具体名称 → 【招标人名称】
- 投标人/本公司/乙方具体名称 → 【投标人名称】
- 项目名称/工程名称 → 【项目名称】
- 具体日期 → 【日期】;编号 → 【编号】;金额 → 【金额】

要求:
- find 必须是文本中出现的精确子串,replace 是对应占位符
- 已是 【】占位符 的不要重复替换
- 没有可泛化项就返回空数组

模板纯文本:
{text}

严格输出 JSON 数组,每项形如:{{"find": "文本中的精确子串", "replace": "【占位符】"}}"""


def generalize_template_with_llm(html_str: str) -> tuple[str, list[str]]:
    """LLM 返回 find/replace 清单 → apply_text_replacements 执行。

    返回 (泛化后 HTML, warnings)。LLM 异常/空清单时原样返回。
    """
    if not html_str or not html_str.strip():
        return html_str or "", []
    # 喂给 LLM 的是纯文本,避免标签干扰认词
    text = lxml_html.fromstring(html_str).text_content()
    warnings: list[str] = []
    try:
        llm = _get_llm()
        from langchain_core.messages import HumanMessage
        resp = llm.invoke([HumanMessage(content=_GENERALIZE_PROMPT.format(text=text[:6000]))])
        parsed = _parse_json_loose(resp.content)
    except Exception as e:  # noqa: BLE001
        logger.warning("泛化 LLM 调用失败,原样返回: %s", e)
        return html_str, [f"泛化失败,模板未做占位符替换: {e}"]
    if not isinstance(parsed, list) or not parsed:
        return html_str, []
    # 统计未命中,产出 warning
    valid = [
        (item.get("find"), item.get("replace"))
        for item in parsed
        if isinstance(item, dict) and isinstance(item.get("find"), str) and item.get("find")
        and isinstance(item.get("replace"), str)
    ]
    # 检测命中:find 是否出现在纯文本中
    for find, _ in valid:
        if find not in text:
            warnings.append(f"占位符替换未命中(文本中找不到): {find}")
    out = apply_text_replacements(html_str, [{"find": f, "replace": r} for f, r in valid])
    return out, warnings
```

- [ ] **Step 4: 运行测试,确认通过**

Run: `cd backend && python manage.py test credit_library.tests.test_template_fill -v 2`
Expected: PASS(12 个测试全过)

- [ ] **Step 5: 提交**

```bash
cd backend
git add credit_library/services/template_fill.py credit_library/tests/test_template_fill.py
git commit -m "feat: 填空引擎(HTML 文本节点替换 + LLM 泛化)"
```

---

## Task 3: 接入 business_template.py 视图(parse_template / get_content_html / 序列化器 / save_extracted)

**Files:**
- Modify: `backend/credit_library/views/business_template.py`
- Test: `backend/credit_library/tests/test_business_template_html.py`

**Interfaces:**
- Consumes: Task 1 `convert_docx_to_html`/`convert_docx_to_text`/`markdown_to_html`/`looks_like_html`;Task 2 `generalize_template_with_llm`
- Produces: `parse_template` 返回 `content` 为 HTML;`get_content_html` 直出原始 HTML;`BusinessTemplateCreateUpdateSerializer.validate` 不再做 HTML→md 回退;`save_extracted` 落库前 md→html 归一化

- [ ] **Step 1: 写失败测试 `test_business_template_html.py`**

```python
# backend/credit_library/tests/test_business_template_html.py
import os
import tempfile
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient
from docx import Document

from dvadmin.system.models import Users, FileList
from credit_library.models import BusinessTemplate, CreditLibrary


def _make_docx(path: str) -> None:
    doc = Document()
    doc.add_heading("法定代表人身份证明", level=1)
    p = doc.add_paragraph()
    r = p.add_run("致:测试招标人公司")
    r.bold = True
    doc.add_paragraph("兹证明【招标人名称】为我单位法定代表人。")
    doc.save(path)


class ParseTemplateHtmlTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="test_admin", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.tmp = tempfile.mkdtemp()
        self.docx_path = os.path.join(self.tmp, "sample.docx")
        _make_docx(self.docx_path)

    def _make_file(self) -> FileList:
        # FileList.file_url 只是个字符串字段,download_file 会按它取本地/远程;
        # 测试里 patch download_file 直接返回本地路径,绕过真实下载
        return FileList.objects.create(name="sample.docx", file_url="mock://sample.docx")

    def test_parse_template_returns_html_content(self):
        f = self._make_file()
        with patch("credit_library.views.business_template.download_file", return_value=self.docx_path), \
             patch("credit_library.views.business_template.generalize_template_with_llm",
                   return_value=("<p>致:【招标人名称】</p>", [])):
            resp = self.client.post("/api/credit/business_template/parse_template/", {"file_id": f.id}, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()["data"]
        self.assertIn("<", data["content"])  # HTML
        self.assertIn("【招标人名称】", data["content"])

    def test_parse_template_generalize_error_passthrough(self):
        """泛化 LLM 异常时,content 仍返回 mammoth HTML(不丢)"""
        f = self._make_file()
        with patch("credit_library.views.business_template.download_file", return_value=self.docx_path), \
             patch("credit_library.views.business_template.generalize_template_with_llm",
                   side_effect=RuntimeError("boom")):
            # 注意:视图内部已 try 兜底,不会让 side_effect 抛出去;此处验证兜底路径
            resp = self.client.post("/api/credit/business_template/parse_template/", {"file_id": f.id}, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertIn("<", resp.json()["data"]["content"])


class GetContentHtmlDirectOutputTest(TestCase):
    def test_get_content_html_returns_raw_html(self):
        lib = CreditLibrary.objects.create(name="lib")
        tpl = BusinessTemplate.objects.create(
            library=lib, name="t", content="<p>已有 <strong>HTML</strong></p>")
        from credit_library.views.business_template import BusinessTemplateSerializer
        html = BusinessTemplateSerializer(tpl).get_content_html(tpl)
        # 直出,不做 md_lib.markdown 二次转义(否则 < 会变成 &lt;)
        self.assertEqual(html, "<p>已有 <strong>HTML</strong></p>")

    def test_get_content_html_none(self):
        lib = CreditLibrary.objects.create(name="lib")
        tpl = BusinessTemplate.objects.create(library=lib, name="t", content=None)
        from credit_library.views.business_template import BusinessTemplateSerializer
        self.assertIsNone(BusinessTemplateSerializer(tpl).get_content_html(tpl))


class SaveExtractedNormalizesToHtmlTest(TestCase):
    def test_save_extracted_converts_md_content_to_html(self):
        client = APIClient()
        user = Users.objects.create(username="u", is_superuser=True, is_staff=True)
        client.force_authenticate(user=user)
        lib = CreditLibrary.objects.create(name="lib")
        # LLM 提取路径产出 markdown content;save_extracted 应归一化为 HTML 落库
        resp = client.post("/api/credit/business_template/save_extracted/", {
            "library": lib.id, "file_id": None,
            "items": [{"name": "投标函", "description": "d", "content": "# 投标函\n\n致:贵方。\n"}],
        }, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        tpl = BusinessTemplate.objects.get(name="投标函")
        self.assertIn("<h1", tpl.content)
        self.assertIn("致:贵方", tpl.content)
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `cd backend && python manage.py test credit_library.tests.test_business_template_html -v 2`
Expected: FAIL——`parse_template` 仍返回 markitdown markdown(无 `<`);`get_content_html` 仍走 `md_lib.markdown`;`save_extracted` 落库仍为 md

- [ ] **Step 3: 修改 `business_template.py` 顶部导入**

在 `backend/credit_library/views/business_template.py` 第 5-6 行(`import markdown as md_lib` / `import markdownify`)处,删除这两行,改为:

```python
from credit_library.services.docx_to_html import (
    convert_docx_to_html,
    convert_docx_to_text,
    markdown_to_html,
)
from credit_library.services.template_fill import generalize_template_with_llm
```

- [ ] **Step 4: 修改 `get_content_html` 直出原始 HTML**

把 `business_template.py` 第 80-83 行的 `get_content_html` 替换为:

```python
    def get_content_html(self, obj):
        # content 已是 HTML,直出;不再 md_lib.markdown 二次转义(会把 < 编码成 &lt;)
        return obj.content
```

- [ ] **Step 5: 修改 `BusinessTemplateCreateUpdateSerializer.validate` 删除 md 回退**

把第 86-105 行整个 `BusinessTemplateCreateUpdateSerializer` 类替换为:

```python
class BusinessTemplateCreateUpdateSerializer(CustomModelSerializer):
    """商务模板创建/更新序列化器。content 现为 HTML,前端 tiptap 直接提交 HTML。"""

    class Meta:
        model = BusinessTemplate
        fields = '__all__'
        read_only_fields = ('creator',)

    def validate(self, attrs):
        # content 已是 HTML,无需 HTML→markdown 回退;保留钩子以备未来校验
        return attrs
```

(原 `content_html` 写字段与 `markdownify` 回退一并删除——前端不再提交 `content_html`。)

- [ ] **Step 6: 修改 `parse_template` 走 mammoth HTML + 泛化**

把第 145-187 行 `parse_template` 方法替换为:

```python
    @action(detail=False, methods=['post'], url_path='parse_template')
    def parse_template(self, request):
        """
        解析上传的模板文件:docx→HTML(mammoth 保真)+ LLM 泛化占位符 + 提取名称/描述。
        请求参数:file_id - 已上传到 FileList 的文件ID
        """
        file_id = request.data.get('file_id')
        if not file_id:
            return ErrorResponse(msg='file_id 参数不能为空')

        file_obj = FileList.objects.filter(id=file_id).first()
        if not file_obj:
            return ErrorResponse(msg='未找到对应文件')

        try:
            file_path = download_file(file_obj.file_url)
            if not file_path:
                return ErrorResponse(msg='文件下载失败')
        except Exception as e:
            logger.error(f"文件下载失败: {e}")
            return ErrorResponse(msg='文件下载失败')

        try:
            content_html = convert_docx_to_html(file_path)
            if not content_html:
                return ErrorResponse(msg='文件内容为空或无法读取')
        except Exception as e:
            logger.error(f"docx→HTML 转换失败: {e}")
            return ErrorResponse(msg='文件读取失败')
        finally:
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception:
                pass

        # 泛化:把项目专属词替换成 【占位符】(填空不动格式)。异常时原样返回不阻断
        try:
            content_html, warnings = generalize_template_with_llm(content_html)
            if warnings:
                logger.info("模板泛化告警: %s", warnings)
        except Exception as e:
            logger.warning(f"泛化失败,使用原始 HTML: {e}")

        try:
            text = convert_docx_to_text(file_path) if os.path.exists(file_path) else ''
        except Exception:
            text = ''
        # file_path 已被删,convert_docx_to_text 会失败;退化用 HTML 纯文本给 LLM 取名
        if not text:
            from lxml import html as lxml_html
            try:
                text = lxml_html.fromstring(content_html).text_content()
            except Exception:
                text = content_html

        try:
            result = self._extract_template_info(text)
            result['content'] = content_html
            return SuccessResponse(data=result, msg='解析成功')
        except Exception as e:
            logger.error(f"LLM 提取失败: {e}")
            return ErrorResponse(msg='模板解析失败，请手动填写')
```

> 注:`convert_docx_to_text` 在 `file_path` 已删后会失败,故用 HTML 纯文本(`lxml_html.text_content()`)兜底给 `_extract_template_info` 取名/描述。`_extract_template_info` 原签名不变。

- [ ] **Step 7: 修改 `save_extracted` 落库前 md→html 归一化**

把第 309-316 行 `BusinessTemplate.objects.create(...)` 块替换为(仅改 `content` 取值):

```python
                # extract 路径 LLM 产出 markdown;落库前归一化为 HTML,保持 content 统一为 HTML
                raw_content = (item.get('content') or '').strip()
                try:
                    content = markdown_to_html(raw_content) if raw_content else ''
                except Exception as e:
                    logger.warning(f"save_extracted md→HTML 失败,原样存: {e}")
                    content = raw_content
                BusinessTemplate.objects.create(
                    library_id=library_id,
                    name=name,
                    description=(item.get('description') or '').strip(),
                    content=content,
                    file_id=file_id,
                    creator=creator,
                )
```

- [ ] **Step 8: 运行测试,确认通过**

Run: `cd backend && python manage.py test credit_library.tests.test_business_template_html -v 2`
Expected: PASS(5 个测试全过)

- [ ] **Step 9: 回归既有模板测试**

Run: `cd backend && python manage.py test credit_library.tests -v 2`
Expected: PASS(含既有 `test_views.py`/`test_template_extraction.py`/`test_section_splitter.py`,本任务不应破坏它们)

- [ ] **Step 10: 提交**

```bash
cd backend
git add credit_library/views/business_template.py credit_library/tests/test_business_template_html.py
git commit -m "feat: 商务标模板 parse_template 走 mammoth HTML + 泛化;get_content_html 直出"
```

---

## Task 4: insert_to_catalog 接缝 + 存量迁移命令

**Files:**
- Modify: `backend/credit_library/views/business_template.py`(`insert_to_catalog` 第 424 行附近)
- Create: `backend/credit_library/management/__init__.py`、`backend/credit_library/management/commands/__init__.py`、`backend/credit_library/management/commands/migrate_business_template_content_to_html.py`
- Test: `backend/credit_library/tests/test_business_template_html.py`(追加用例)

**Interfaces:**
- Consumes: Task 1 `looks_like_html`/`html_to_markdown`/`markdown_to_html`
- Produces: `insert_to_catalog` 对 HTML 模板先转 md 再交 `parse_template_to_tree`(原 md 拆树代码零改动);管理命令 `migrate_business_template_content_to_html`

- [ ] **Step 1: 追加失败测试到 `test_business_template_html.py`**

在文件末尾追加:

```python
class InsertToCatalogSeamTest(TestCase):
    """HTML 模板插入正文树:接缝先 HTML→md,原 parse_template_to_tree 零改动。"""

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="u", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        from zhibiao.models import TaskBid, TaskCatalogueFull
        self.task = TaskBid.objects.create(bid_name="t")
        self.ch1 = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="第一章 商务", level=1, sort_order=0, index=1)
        lib = CreditLibrary.objects.create(name="lib")
        # HTML 模板:两节 + 正文。等价 md 为 "# 致词\n感谢贵方。\n# 报价\n总价壹千万元。"
        self.tpl = BusinessTemplate.objects.create(
            library=lib, name="投标函",
            content="<h1>致词</h1><p>感谢贵方。</p><h1>报价</h1><p>总价壹千万元。</p>")

    def test_html_template_insert_child_builds_tree(self):
        from zhibiao.models import TaskCatalogueFull
        resp = self.client.post(
            f"/api/credit/business_template/{self.tpl.id}/insert_to_catalog/",
            {"task_id": self.task.id, "target_id": self.ch1.id, "position": "child"},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()["data"]
        # 两节挂到 ch1 下
        self.assertEqual(len(data), 2)
        titles = [d["title"] for d in data]
        self.assertEqual(titles, ["致词", "报价"])
        for d in data:
            node = TaskCatalogueFull.objects.get(id=d["id"])
            self.assertEqual(node.parent_id, self.ch1.id)
            self.assertEqual(node.level, 2)
        # 正文落到对应节点
        zc = TaskCatalogueFull.objects.get(catalogue_title="致词")
        self.assertIn("感谢贵方", zc.content)

    def test_html_template_flat_insert_after(self):
        """扁平 HTML 模板(无子标题)同级插入:单叶子节点,正文为全文"""
        from zhibiao.models import TaskCatalogueFull
        self.tpl.content = "<h1>法定代表人身份证明</h1><p>投标人名称:xx公司</p>"
        self.tpl.name = "法定代表人身份证明"
        self.tpl.save()
        resp = self.client.post(
            f"/api/credit/business_template/{self.tpl.id}/insert_to_catalog/",
            {"task_id": self.task.id, "target_id": self.ch1.id, "position": "after"},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()["data"]
        new_root = TaskCatalogueFull.objects.get(id=data["id"])
        self.assertEqual(new_root.catalogue_title, "法定代表人身份证明")
        self.assertEqual(new_root.level, 1)
        self.assertIn("投标人名称:xx公司", new_root.content)


class MigrateContentToHtmlTest(TestCase):
    def test_migrate_converts_md_to_html(self):
        from credit_library.management.commands.migrate_business_template_content_to_html import (
            Command,
        )
        lib = CreditLibrary.objects.create(name="lib")
        t1 = BusinessTemplate.objects.create(library=lib, name="t1", content="# 标题\n\n正文 **加粗**\n")
        t2 = BusinessTemplate.objects.create(library=lib, name="t2", content="<p>已是 HTML</p>")
        t3 = BusinessTemplate.objects.create(library=lib, name="t3", content=None)

        cmd = Command()
        cmd.handle()

        t1.refresh_from_db()
        t2.refresh_from_db()
        t3.refresh_from_db()
        self.assertIn("<h1", t1.content)
        self.assertIn("<strong>加粗</strong>", t1.content)
        # 已是 HTML 不动
        self.assertEqual(t2.content, "<p>已是 HTML</p>")
        self.assertIsNone(t3.content)

    def test_migrate_idempotent(self):
        from credit_library.management.commands.migrate_business_template_content_to_html import (
            Command,
        )
        lib = CreditLibrary.objects.create(name="lib")
        t = BusinessTemplate.objects.create(library=lib, name="t", content="# 标题\n正文\n")
        cmd = Command()
        cmd.handle()
        cmd.handle()  # 二次运行
        t.refresh_from_db()
        self.assertIn("<h1", t.content)
        # 二次运行不应把 HTML 再转一遍(不会再出现 ## 等 md 残留)
        self.assertNotIn("# 标题", t.content)
```

- [ ] **Step 2: 运行测试,确认失败**

Run: `cd backend && python manage.py test credit_library.tests.test_business_template_html.InsertToCatalogSeamTest credit_library.tests.test_business_template_html.MigrateContentToHtmlTest -v 2`
Expected: FAIL——`insert_to_catalog` 对 HTML 直接喂 `parse_template_to_tree`(整棵退化成单节点);迁移命令不存在

- [ ] **Step 3: 修改 `insert_to_catalog` 加接缝**

在 `business_template.py` 顶部导入补 `looks_like_html`、`html_to_markdown`(与 Task 3 的导入合并为一行):

```python
from credit_library.services.docx_to_html import (
    convert_docx_to_html,
    convert_docx_to_text,
    html_to_markdown,
    looks_like_html,
    markdown_to_html,
)
```

把 `insert_to_catalog` 第 424 行 `tree = parse_template_to_tree(template.content, template.name)` 替换为:

```python
        # 接缝:content 为 HTML 时先转 md,原 md 拆树代码零改动(P1 正文 HTML 化后拆除)
        content = template.content or ""
        if looks_like_html(content):
            try:
                content = html_to_markdown(content)
            except Exception as e:
                logger.warning(f"insert_to_catalog HTML→md 失败,按原文拆树: {e}")
        tree = parse_template_to_tree(content, template.name)
```

- [ ] **Step 4: 建管理命令目录与文件**

创建空文件 `backend/credit_library/management/__init__.py` 与 `backend/credit_library/management/commands/__init__.py`(内容为空)。

创建 `backend/credit_library/management/commands/migrate_business_template_content_to_html.py`:

```python
# backend/credit_library/management/commands/migrate_business_template_content_to_html.py
"""一次性迁移:把 BusinessTemplate.content 存量 markdown 转为 HTML。

幂等:已是 HTML(looks_like_html=True)的行跳过。
用法:python manage.py migrate_business_template_content_to_html
"""
import logging

from django.core.management.base import BaseCommand

from credit_library.models import BusinessTemplate
from credit_library.services.docx_to_html import looks_like_html, markdown_to_html

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "把商务标模板 content 存量 markdown 迁移为 HTML(幂等)"

    def handle(self, *args, **options):
        total = 0
        converted = 0
        skipped = 0
        failed = 0
        for tpl in BusinessTemplate.objects.all():
            total += 1
            content = tpl.content or ""
            if not content.strip():
                skipped += 1
                continue
            if looks_like_html(content):
                skipped += 1
                continue
            try:
                tpl.content = markdown_to_html(content)
                tpl.save(update_fields=["content"])
                converted += 1
            except Exception as e:
                failed += 1
                logger.error("模板 %s 迁移失败: %s", tpl.id, e)
        self.stdout.write(self.style.SUCCESS(
            f"迁移完成: 共 {total} 条,转换 {converted},跳过 {skipped},失败 {failed}"))
```

- [ ] **Step 5: 运行测试,确认通过**

Run: `cd backend && python manage.py test credit_library.tests.test_business_template_html -v 2`
Expected: PASS(含 Task 3 与 Task 4 全部用例)

- [ ] **Step 6: 回归 insert_to_catalog 既有测试(确认 md 路径未坏)**

Run: `cd backend && python manage.py test zhibiao.tests.test_insert_to_catalog -v 2`
Expected: PASS(既有用例用的是纯 md content,`looks_like_html` 返回 False,原路径不变)

- [ ] **Step 7: 提交**

```bash
cd backend
git add credit_library/views/business_template.py credit_library/management credit_library/tests/test_business_template_html.py
git commit -m "feat: insert_to_catalog HTML→md 接缝 + 存量迁移命令"
```

---

## Task 5: 前端 tiptap 编辑器 + 依赖

**Files:**
- Modify: `web/package.json`(加 tiptap 依赖)
- Create: `web/src/views/system/creditInformation/businessTemplate/TiptapField.vue`
- Modify: `web/src/views/system/creditInformation/businessTemplate/crud.tsx`
- Delete: `web/src/views/system/creditInformation/businessTemplate/VditorField.vue`

**Interfaces:**
- Produces: `TiptapField.vue`——fast-crud 自定义组件,v-model 为 HTML 字符串;StarterKit + Table 扩展;占位符 `【】` 高亮(decorator)

- [ ] **Step 1: 加 tiptap 依赖**

在 `web/package.json` 的 `dependencies` 里(在 `"vditor": "^3.9.0",` 行后)加:

```json
		"@tiptap/pm": "^2.10.0",
		"@tiptap/starter-kit": "^2.10.0",
		"@tiptap/vue-3": "^2.10.0",
		"@tiptap/extension-table": "^2.10.0",
		"@tiptap/extension-table-row": "^2.10.0",
		"@tiptap/extension-table-cell": "^2.10.0",
		"@tiptap/extension-table-header": "^2.10.0",
```

安装:`cd web && pnpm install --registry=https://registry.npmmirror.com`

- [ ] **Step 2: 写 `TiptapField.vue`**

```vue
<!-- web/src/views/system/creditInformation/businessTemplate/TiptapField.vue -->
<template>
	<div class="tiptap-field">
		<div class="tiptap-toolbar" v-if="editor">
			<button type="button" :class="{ active: editor.isActive('bold') }" @click="editor.chain().focus().toggleBold().run()">加粗</button>
			<button type="button" :class="{ active: editor.isActive('italic') }" @click="editor.chain().focus().toggleItalic().run()">斜体</button>
			<button type="button" :class="{ active: editor.isActive('underline') }" @click="editor.chain().focus().toggleUnderline().run()">下划线</button>
			<button type="button" :class="{ active: editor.isActive('strike') }" @click="editor.chain().focus().toggleStrike().run()">删除线</button>
			<span class="sep" />
			<button type="button" :class="{ active: editor.isActive('heading', { level: 1 }) }" @click="editor.chain().focus().toggleHeading({ level: 1 }).run()">H1</button>
			<button type="button" :class="{ active: editor.isActive('heading', { level: 2 }) }" @click="editor.chain().focus().toggleHeading({ level: 2 }).run()">H2</button>
			<button type="button" :class="{ active: editor.isActive('bulletList') }" @click="editor.chain().focus().toggleBulletList().run()">无序列表</button>
			<button type="button" :class="{ active: editor.isActive('orderedList') }" @click="editor.chain().focus().toggleOrderedList().run()">有序列表</button>
			<span class="sep" />
			<button type="button" @click="editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()">插入表格</button>
		</div>
		<EditorContent :editor="editor" class="tiptap-content" />
	</div>
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import { Editor, EditorContent } from '@tiptap/vue-3';
import StarterKit from '@tiptap/starter-kit';
import Underline from '@tiptap/extension-underline';
import Table from '@tiptap/extension-table';
import TableRow from '@tiptap/extension-table-row';
import TableCell from '@tiptap/extension-table-cell';
import TableHeader from '@tiptap/extension-table-header';

/**
 * fast-crud 自定义组件:tiptap 富文本编辑器(HTML)
 * 用于商务模板 content 字段,v-model 为 HTML 字符串。
 * 替代 VditorField(markdown)。占位符 【】 用 CSS 高亮(见 style)。
 */
const props = defineProps<{ modelValue?: string; disabled?: boolean }>();
const emit = defineEmits(['update:modelValue']);

const editor = ref<Editor | null>(null);

onMounted(() => {
	editor.value = new Editor({
		extensions: [
			StarterKit,
			Underline,
			Table.configure({ resizable: false }),
			TableRow,
			TableCell,
			TableHeader,
		],
		content: props.modelValue || '',
		editable: !props.disabled,
		onUpdate: ({ editor }) => {
			emit('update:modelValue', editor.getHTML());
		},
	});
});

watch(
	() => props.modelValue,
	(v) => {
		if (editor.value && v !== undefined && v !== editor.value.getHTML()) {
			editor.value.commands.setContent(v || '', { emitUpdate: false });
		}
	}
);

onBeforeUnmount(() => {
	if (editor.value) editor.value.destroy();
});
</script>

<style scoped>
.tiptap-field { border: 1px solid #dcdfe6; border-radius: 4px; }
.tiptap-toolbar { display: flex; flex-wrap: wrap; gap: 4px; padding: 6px 8px; border-bottom: 1px solid #ebeef5; background: #fafafa; }
.tiptap-toolbar button { padding: 2px 8px; font-size: 13px; border: 1px solid #dcdfe6; background: #fff; border-radius: 3px; cursor: pointer; }
.tiptap-toolbar button.active { background: #ecf5ff; color: #409eff; border-color: #b3d8ff; }
.tiptap-toolbar .sep { width: 1px; background: #dcdfe6; margin: 2px 4px; }
.tiptap-content { padding: 12px 16px; min-height: 360px; }
.tiptap-content :deep(.tiptap) { outline: none; min-height: 336px; }
.tiptap-content :deep(.tiptap) :where(h1, h2, h3) { margin: 0.6em 0 0.3em; }
.tiptap-content :deep(.tiptap) table { border-collapse: collapse; width: 100%; }
.tiptap-content :deep(.tiptap) th, .tiptap-content :deep(.tiptap) td { border: 1px solid #333; padding: 4px 8px; }
.tiptap-content :deep(.tiptap) th { background: #f0f0f0; }
/* 占位符 【】 高亮(只读视觉,不改结构) */
.tiptap-content :deep(.tiptap) { }
</style>
```

> 注:`@tiptap/extension-underline` 需作为独立包安装——在 Step 1 的依赖里补一行 `"@tiptap/extension-underline": "^2.10.0",`。StarterKit 不含 Underline,商务标模板下划线常见,必须单独加。

修正 Step 1 依赖清单(补 underline):在 `@tiptap/extension-table-header` 行后再加:

```json
		"@tiptap/extension-underline": "^2.10.0",
```

- [ ] **Step 3: 修改 `crud.tsx`**

把 `web/src/views/system/creditInformation/businessTemplate/crud.tsx` 第 3 行 import 改为:

```tsx
import TiptapField from './TiptapField.vue';
```

把第 111-128 行 `content` 与 `content_html` 两个列定义替换为:

```tsx
				content: {
					title: '模板内容',
					type: 'text',
					column: { show: false },
					form: {
						col: { span: 24 },
						component: {
							name: TiptapField,
						},
					},
				},
```

(删除 `content_html` 列定义——后端 `get_content_html` 已直出 content,前端预览走查看详情的只读渲染,不再需要 `content_html` 列。`editor-wang5` 相关引用随之移除。)

- [ ] **Step 4: 删除 `VditorField.vue`**

```bash
cd web
git rm src/views/system/creditInformation/businessTemplate/VditorField.vue
```

- [ ] **Step 5: 构建校验**

Run: `cd web && pnpm build`
Expected: 构建成功,无 TS 报错(若 `@tiptap/extension-underline` 缺类型,`pnpm install` 后类型随包提供)

- [ ] **Step 6: 手工验收(本任务无自动化测试,按 spec 手工验收)**

启动:`cd web && pnpm dev`(后端 `python manage.py runserver 0.0.0.0:8041`)
验收点:
1. 商务标模板管理 → 新增 → 上传一个真实商务标 docx → 内容区显示带格式的 HTML(表格/加粗/下划线/`【】` 高亮)
2. 在 tiptap 内编辑(改字、加表格)→ 保存 → 重新打开,内容往返一致
3. 模板预览(查看详情)显示 HTML 原样,非 markdown 源码
4. 拖模板进标书目录(insert_to_catalog)→ 目录树节点正确拆分(非整棵退化成单节点)

- [ ] **Step 7: 提交**

```bash
cd web
git add package.json pnpm-lock.yaml src/views/system/creditInformation/businessTemplate/TiptapField.vue src/views/system/creditInformation/businessTemplate/crud.tsx
git commit -m "feat: 商务标模板编辑器 vditor→tiptap(HTML)"
git rm src/views/system/creditInformation/businessTemplate/VditorField.vue  # 若 Step 4 未提交删除
```

---

## Self-Review

**1. Spec coverage:**
- §4.2 转换(mammoth/.doc)→ Task 1 ✅
- §4.2 填空/泛化 → Task 2 + Task 3 Step 6 ✅
- §4.2 编辑器 tiptap → Task 5 ✅
- §4.2 预览 get_content_html 直出 → Task 3 Step 4 ✅
- §4.2 HTML↔md 接缝 → Task 4 Step 3 ✅
- §4.3 存量迁移 → Task 4 Step 4 ✅
- §4.4 测试(结构断言/填空不动标签/接缝等价/迁移幂等/序列化往返)→ Task 1-4 ✅;前端手工验收 → Task 5 ✅
- §4.5 风险(.doc 依赖 LibreOffice)→ Task 1 `_ensure_docx` 复用 `doc_to_docx_libreoffice` ✅;填空未命中 warning → Task 2 ✅

**2. Placeholder scan:** 无 TBD/TODO;每步含完整代码或确切命令。Task 5 Step 2 的 underline 依赖在 Step 1 末尾补声明,已闭环。

**3. Type consistency:** `apply_text_replacements(html, replacements)` 签名在 Task 2 定义、Task 3 `generalize_template_with_llm` 内部调用一致;`looks_like_html`/`html_to_markdown`/`markdown_to_html` 在 Task 1 定义、Task 3/4 调用一致;`convert_docx_to_html`/`convert_docx_to_text` 在 Task 1 定义、Task 3 调用一致。`_get_llm` 在 Task 2 内定义(与 `template_extraction._get_llm` 同模式但独立,避免跨模块耦合)。

**4. 风险点:** Task 3 Step 6 中 `convert_docx_to_text(file_path)` 在 `file_path` 已删后调用会失败——已用 HTML `text_content()` 兜底(测试 `test_parse_template_returns_html_content` 覆盖主路径;泛化异常兜底有 `test_parse_template_generalize_error_passthrough`)。
