# 标书生成 Copilot 化改造实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将标书生成的 4 条链路（正文预取 / 目录思路 / 改写 / Mermaid 修复）全部基于 Copilot 智能体实现，正文阶段用预取共享削减工具往返，前端零改动、SSE/DB 契约不变。

**Architecture:** 复用既有 `CopilotLoop` 单例（后台事件循环 + 共享 CopilotClient，CLI 子进程只启动一次）。新增 3 个 copilot writer（目录思路、改写、Mermaid 修复）与 1 个知识库预取模块，沿用既有 `central_queue + ThreadPoolExecutor + 主线程排空转 SSE` 并发模式。正文阶段在 `event_stream_concurrent` 构建 questions 前按章预取招标解析（L1）与知识库资料（L2），注入各节点 prompt 后由 agent 直接采用，减少 `query_bid_analysis` / `search_knowledge` 往返。

**Tech Stack:** Python 3.12, Django REST framework, Copilot SDK (`copilot.CopilotClient`), asyncio + ThreadPoolExecutor, Milvus (knowledge base), django.test.TestCase。

## Global Constraints

（来自 `docs/superpowers/specs/2026-09-01-copilot-migration-design.md`，逐条强制生效，每个 Task 的 requirements 均隐含本节）

- `CopilotLoop` 单例：后台事件循环 + 共享 `CopilotClient`，CLI 子进程只启动一次；所有 copilot 调用一律经 `zhibiao/copilot_loop.py` 的 `CopilotLoop.get_instance().run(coro, timeout)`，禁止自行 `CopilotClient().start()`。
- provider 一律 `get_provider_config(task_id)`（`copilot_writer.py`）：开启时走 MEMORY_PROXY（`x-conversation-id: task-{task_id}`，同本标书共享记忆），关闭时回退直连上游。
- SSE 事件契约不变：`question_start` / `question_starting` / `question_complete` / `full_complete` / `error`。
- DB 落库格式不变：`TaskCatalogueSummary.results`（目录思路）、`TaskCatalogueFull.content`（正文）。
- **前端零改动**（`web/` 下任何文件不动）。
- 写作类任务全部 Copilot；确定性/纯代码任务（目录提取、树构建、标题编号）保持直连不动。
- 测试用 django `TestCase`（沿用 `backend/zhibiao/tests/` 既有风格，直接调同步函数规避 async/线程可见性），运行命令：`cd backend && python manage.py test zhibiao.tests`。
- 编码规范：PEP 8、函数签名带类型注解、禁止 `print()`（用 `logging`），复用既有 `ThinkFilter`。

---

### Task 1: 抽取 `query_analysis_text` 可复用查询函数（L1 基础）

**Files:**
- Modify: `backend/zhibiao/copilot_tools/analysis_tools.py`
- Test: `backend/zhibiao/tests/test_analysis_tools.py`（追加，勿删既有用例）

**Interfaces:**
- Consumes: `TaskBidAnaly` 模型（`task_id` 外键、`analy_name`、`result`）。
- Produces: `query_analysis_text(task_id: int, analy_names: list[str] | None = None) -> str` — 供 Task 2 L1 预取直接调用；`_do_query` 重构为调它并包 `ToolResult`（行为不变）。

- [ ] **Step 1: 写失败测试**（追加到 `test_analysis_tools.py`）

```python
from zhibiao.copilot_tools.analysis_tools import query_analysis_text


class TestQueryAnalysisText(TestCase):
    def setUp(self):
        self.task = TaskBid.objects.create(bid_name="测试标书")
        TaskBidAnaly.objects.create(task=self.task, analy_name="基本信息解析", result="项目名称：某园区工程\n工期：180天")
        TaskBidAnaly.objects.create(task=self.task, analy_name="资格要求", result="须具备施工总承包一级资质")

    def test_filter_by_name(self):
        text = query_analysis_text(self.task.id, ["基本信息解析"])
        self.assertIn("基本信息解析", text)
        self.assertIn("某园区工程", text)
        self.assertNotIn("施工总承包", text)

    def test_all_when_names_empty(self):
        text = query_analysis_text(self.task.id)
        self.assertIn("基本信息解析", text)
        self.assertIn("资格要求", text)

    def test_empty_when_no_rows(self):
        other = TaskBid.objects.create(bid_name="另一个标书")
        self.assertEqual(query_analysis_text(other.id, ["资格要求"]), "")

    def test_truncates_long_item(self):
        TaskBidAnaly.objects.create(task=self.task, analy_name="技术要求", result="长" * 7000)
        text = query_analysis_text(self.task.id, ["技术要求"])
        self.assertIn("内容过长已截断", text)
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_analysis_tools -v 2`
Expected: FAIL（`ImportError: cannot import name 'query_analysis_text'`）

- [ ] **Step 3: 实现**

在 `analysis_tools.py` 新增函数并重构 `_do_query`：

```python
def query_analysis_text(task_id: int, analy_names: list[str] | None = None) -> str:
    """查询 TaskBidAnaly 解析结果并格式化为文本（每项最多 6000 字符，超出截断）。

    供正文阶段 L1 预取直接调用（非工具路径）。未找到任何解析项返回空字符串。
    """
    close_old_connections()
    from zhibiao.models import TaskBidAnaly

    query = TaskBidAnaly.objects.filter(task_id=task_id)
    names = [n for n in (analy_names or []) if n and str(n).strip()]
    if names:
        query = query.filter(analy_name__in=names)
    rows = list(query.order_by("id"))
    parts = []
    for r in rows:
        result_text = r.result or ""
        if len(result_text) > 6000:
            result_text = result_text[:6000] + "\n...[内容过长已截断]"
        parts.append(f"【{r.analy_name}】\n{result_text}")
    return "\n\n".join(parts)


def _do_query(task_id, analy_names) -> ToolResult:
    # sync_to_async 线程的 MySQL 连接可能陈旧超时，先清理避免 "Server has gone away"
    close_old_connections()
    try:
        text = query_analysis_text(task_id, analy_names)
        names = [n for n in (analy_names or []) if n and str(n).strip()]
        if not text:
            return ToolResult(
                text_result_for_llm=f"未找到解析项：{names or '全部'}",
                result_type="success",
            )
        return ToolResult(text_result_for_llm=text, result_type="success")
    except Exception as e:
        logger.error(f"[query_bid_analysis] 查询解析结果失败: {e}", exc_info=True)
        return ToolResult(text_result_for_llm=f"查询解析结果失败: {str(e)}", result_type="failure")
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_analysis_tools -v 2`
Expected: PASS（新旧用例全部通过，含既有 4 个）

- [ ] **Step 5: Commit**

```bash
git add backend/zhibiao/copilot_tools/analysis_tools.py backend/zhibiao/tests/test_analysis_tools.py
git commit -m "refactor: 抽取 query_analysis_text 供正文阶段 L1 预取复用"
```

---

### Task 2: L1 招标解析预取注入（正文阶段）

**Files:**
- Modify: `backend/zhibiao/views/write_full_content.py`
- Modify: `backend/zhibiao/copilot_writer.py`
- Modify: `backend/zhibiao/copilot_tech_writer.py`
- Modify: `backend/zhibiao/copilot_tools/tech_tools.py`（新增 `build_prefetch_sections`）
- Test: `backend/zhibiao/tests/test_prefetch_sections.py`（新建）

**Interfaces:**
- Consumes: Task 1 `query_analysis_text`；`_TechStore`/`_handle_search_knowledge`。
- Produces:
  - `build_prefetch_sections(bid_analysis: str = "", chapter_kb: str = "") -> str`（放 `tech_tools.py`）— Task 3 也复用。
  - `run_copilot_business_writer` / `run_copilot_business_writer_sync` 新增关键字参数 `bid_analysis: str = ""`、`chapter_kb: str = ""`（默认空，向后兼容）。

- [ ] **Step 1: 写失败测试**（新建 `test_prefetch_sections.py`）

```python
from django.test import TestCase

from zhibiao.copilot_tools.tech_tools import build_prefetch_sections
from zhibiao.copilot_writer import _build_user_prompt
from zhibiao.copilot_tech_writer import _build_system_prompt


class TestBuildPrefetchSections(TestCase):
    def test_empty(self):
        self.assertEqual(build_prefetch_sections(), "")

    def test_bid_analysis_only(self):
        out = build_prefetch_sections(bid_analysis="【技术要求】xxx")
        self.assertIn("招标文件解析（已提供", out)
        self.assertIn("【技术要求】xxx", out)
        self.assertNotIn("已检索资料", out)

    def test_chapter_kb_only(self):
        out = build_prefetch_sections(chapter_kb="【知识库检索结果 1】yyy")
        self.assertIn("已检索资料", out)
        self.assertNotIn("招标文件解析", out)

    def test_both(self):
        out = build_prefetch_sections(bid_analysis="A", chapter_kb="B")
        self.assertIn("招标文件解析", out)
        self.assertIn("已检索资料", out)


class TestUserPromptPrefetch(TestCase):
    def test_injects_bid_analysis(self):
        out = _build_user_prompt(
            catalogue_title="资格要求", template_content=None, chapter_summary="",
            company_id=1, bid_analysis="【资格要求】xxx",
        )
        self.assertIn("招标文件解析（已提供", out)
        self.assertIn("【资格要求】xxx", out)

    def test_injects_chapter_kb(self):
        out = _build_user_prompt(
            catalogue_title="技术方案", template_content=None, chapter_summary="",
            company_id=1, chapter_kb="【知识库检索结果 1】yyy",
        )
        self.assertIn("已检索资料", out)

    def test_no_sections_when_empty(self):
        out = _build_user_prompt(
            catalogue_title="技术方案", template_content=None, chapter_summary="",
            company_id=1,
        )
        self.assertNotIn("招标文件解析（已提供", out)
        self.assertNotIn("已检索资料", out)


class TestTechSystemPromptPrefetch(TestCase):
    def test_contains_prefetch_constraint(self):
        out = _build_system_prompt(catalogue_title="技术方案", company_id=1, word_count=0)
        self.assertIn("勿再调用 query_bid_analysis", out)
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_prefetch_sections -v 2`
Expected: FAIL（`build_prefetch_sections` / `bid_analysis` 参数不存在）

- [ ] **Step 3a: 在 `tech_tools.py` 增加 `build_prefetch_sections`**

```python
def build_prefetch_sections(bid_analysis: str = "", chapter_kb: str = "") -> str:
    """拼接正文 prompt 的预取段（L1 招标解析 + L2 知识库）。全空返回空字符串。"""
    sections = []
    if bid_analysis:
        sections.append(
            "## 招标文件解析（已提供，请直接采用；仅当确缺某项信息时再调用 query_bid_analysis 补查）\n"
            + bid_analysis
        )
    if chapter_kb:
        sections.append("## 已检索资料（本章节知识库检索结果，可直接采用）\n" + chapter_kb)
    return "\n\n".join(sections)
```

- [ ] **Step 3b: `copilot_writer.py` 增加参数**

`_build_user_prompt` 签名末尾加 `bid_analysis: str = ""`、`chapter_kb: str = ""`；在「## 全书目录」段之前插入：

```python
    if bid_analysis:
        parts.append(
            "\n## 招标文件解析（已提供，请直接采用；仅当确缺某项信息时再调用 query_bid_analysis 补查）\n"
            + bid_analysis
        )
    if chapter_kb:
        parts.append("\n## 已检索资料（本章节知识库检索结果，可直接采用）\n" + chapter_kb)
```

`run_copilot_business_writer` 与 `run_copilot_business_writer_sync` 签名末尾加同样两个参数（默认 `""`），并透传给 `_build_user_prompt`。

- [ ] **Step 3c: `copilot_tech_writer.py` 增加约束**

`_build_system_prompt` 的 return f-string 末尾（`{word_line}"""` 前）追加：

```python
- 招标文件解析已随写作要求提供（## 招标文件解析 段），请直接采用，**勿再调用 query_bid_analysis**；仅当该段确未覆盖本章节所需信息时才补查
```

（技术标 writer 不新增透传参数：预取段由 `write_full_content.py` 在调用方拼进 `chapter_context`，见 Task 2 Step 4。）

- [ ] **Step 4: `write_full_content.py` 在 `event_stream_concurrent` 注入 L1**

在构建 `questions` 循环之前（`book_catalog` 之后、`cert_lock` 附近），插入：

```python
        # ===== L1 招标解析预取（按节点类型注入，减少 query_bid_analysis 往返）=====
        from zhibiao.copilot_tools.analysis_tools import query_analysis_text
        from zhibiao.copilot_tools.tech_tools import build_prefetch_sections

        _TECH_ANALYZ_NAMES = ["技术要求", "评标办法合同条款", "项目执行摘要"]
        _BUSINESS_ANALYZ_NAMES = ["商务投标文件格式", "资格要求"]

        bid_analysis_text = ""
        try:
            bid_analysis_text = query_analysis_text(task_id, _TECH_ANALYZ_NAMES)
        except Exception as e:
            logger.warning(f"[L1] 技术标解析预取失败: {e}")
        business_analysis_text = ""
        try:
            business_analysis_text = query_analysis_text(task_id, _BUSINESS_ANALYZ_NAMES)
        except Exception as e:
            logger.warning(f"[L1] 商务标解析预取失败: {e}")
```

（Task 3 会在此处继续补 L2。L1 段先就位。）在 `questions.append({...})` 之前，技术标分支的 `prompt` 构造完成后追加预取段：

```python
                    if bid_analysis_text:
                        prompt += "\n\n" + build_prefetch_sections(bid_analysis=bid_analysis_text)
```

商务标分支的 `prompt` dict 增加一个键：

```python
                    prompt = {
                        "template_content": template_content,
                        "write_ideas": leaf_ideas,
                        "has_template": template_content is not None,
                        "match_source": match_source,
                        "bid_analysis": business_analysis_text,
                    }
```

`_llm_worker` 的 business 分支调用处传参：

```python
                    run_copilot_business_writer_sync(
                        ...
                        occupied_resources=occupied_resources,
                        bid_analysis=question['prompt'].get('bid_analysis', ''),
                        chapter_kb=question['prompt'].get('chapter_kb', ''),
                        central_queue=central_queue,
                        qid=qid,
                    )
```

- [ ] **Step 5: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_prefetch_sections -v 2`
Expected: PASS

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 既有测试全部 PASS（回归）

- [ ] **Step 6: Commit**

```bash
git add backend/zhibiao/views/write_full_content.py backend/zhibiao/copilot_writer.py backend/zhibiao/copilot_tech_writer.py backend/zhibiao/copilot_tools/tech_tools.py backend/zhibiao/tests/test_prefetch_sections.py
git commit -m "feat: 正文阶段 L1 招标解析预取注入，减少 query_bid_analysis 往返"
```

---

### Task 3: L2 知识库按章预取

**Files:**
- Create: `backend/zhibiao/copilot_tools/kb_prefetch.py`
- Modify: `backend/zhibiao/views/write_full_content.py`
- Test: `backend/zhibiao/tests/test_kb_prefetch.py`（新建）

**Interfaces:**
- Consumes: Task 2 `build_prefetch_sections`；`_TechStore` / `_handle_search_knowledge` / `SearchKnowledgeParams`（`tech_tools.py`）；Task 1 `query_analysis_text`。
- Produces:
  - `retrieve_chapter_kbs(collection_names: list[str], chapter_queries: dict[int, str], top_k: int = 8) -> dict[int, str]` — 并行按章预取，失败章节跳过。
  - `write_full_content` 中 `chapter_kb_map` 注入技术标 prompt 与商务标 `chapter_kb` 键。

- [ ] **Step 1: 写失败测试**（新建 `test_kb_prefetch.py`）

```python
from django.test import TestCase

from zhibiao.copilot_tools.kb_prefetch import retrieve_chapter_kbs


class TestRetrieveChapterKbs(TestCase):
    def test_no_collections(self):
        self.assertEqual(retrieve_chapter_kbs([], {1: "q1"}), {})

    def test_no_queries(self):
        self.assertEqual(retrieve_chapter_kbs(["c1"], {}), {})

    def test_fake_collection_graceful(self):
        # 测试环境 Milvus 可能不可用；不抛异常、返回空或结果均可
        out = retrieve_chapter_kbs(["fake_collection"], {1: "施工工艺"}, top_k=3)
        try:
            self.assertIsInstance(out, dict)
            self.assertIsInstance(out.get(1, ""), str)
        except Exception as e:  # pragma: no cover - 仅防意外
            self.fail(f"retrieve_chapter_kbs 不应抛异常: {e}")
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_kb_prefetch -v 2`
Expected: FAIL（`ModuleNotFoundError: kb_prefetch`）

- [ ] **Step 3: 实现 `kb_prefetch.py`**

```python
"""
按章预取知识库资料（L2）。

正文阶段每个技术/商务节点都让 agent 调 search_knowledge，M 个节点 × N 次检索造成大量往返。
这里在 worker 启动前按章（N 个）预取一次，注入该章所有节点 prompt，减少工具调用。
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from zhibiao.copilot_tools.tech_tools import (
    _TechStore,
    _handle_search_knowledge,
    SearchKnowledgeParams,
)

logger = logging.getLogger(__name__)


def retrieve_chapter_kbs(
    collection_names: list[str],
    chapter_queries: dict[int, str],
    top_k: int = 8,
) -> dict[int, str]:
    """按章并行预取知识库，返回 {chapter_index: 检索文本}；失败/无结果章节跳过。

    chapter_queries 形如 {章索引: "章标题\\n章思路"}。未配置知识库或无 query 时返回 {}。
    """
    if not collection_names or not chapter_queries:
        return {}
    store = _TechStore(collection_names, None)
    try:
        # 预热 embedding，避免并行线程首次检索时并发初始化
        store.embedding_model
    except Exception:
        # 测试环境 embedding 可能不可用：预取本就容错，后续各章 _one 会各自降级
        logger.warning("[kb_prefetch] embedding 预热失败，按章节单独容错")

    def _one(item) -> tuple[int, str]:
        idx, query = item
        try:
            result = _handle_search_knowledge(
                store, SearchKnowledgeParams(query=query, top_k=top_k)
            )
            if result.result_type == "success" and result.text_result_for_llm:
                return idx, result.text_result_for_llm
        except Exception:
            logger.exception(f"[kb_prefetch] 章节 {idx} 知识库检索失败")
        return idx, ""

    results: dict[int, str] = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for idx, text in ex.map(_one, chapter_queries.items()):
            if text:
                results[idx] = text
    return results
```

- [ ] **Step 4: `write_full_content.py` 接入 L2**

在 Task 2 的 L1 段之后、`questions` 循环之前追加：

```python
        # ===== L2 知识库按章预取（注入该章所有节点，减少 search_knowledge 往返）=====
        from zhibiao.copilot_tools.kb_prefetch import retrieve_chapter_kbs

        chapter_kb_map: dict[int, str] = {}
        if collections:
            chapter_queries = {
                s.index: f"{s.catalogue_title}\n{s.results or ''}"
                for s in TaskCatalogueSummary.objects.filter(task_id=task_id).order_by('index')
                if s.results
            }
            try:
                chapter_kb_map = retrieve_chapter_kbs(collections, chapter_queries)
                logger.info(f"[L2] 按章预取知识库 {len(chapter_kb_map)}/{len(chapter_queries)} 章")
            except Exception as e:
                logger.warning(f"[L2] 知识库按章预取失败: {e}")
```

在 `questions` 循环内，取当前节点所属章的预取结果并注入。技术标分支（`prompt` 构造后）**替换** Task 2 Step 4 中只注入 L1 的那一行（避免重复拼接两段）：

```python
                    chapter_kb = chapter_kb_map.get(cata.get('index'), '')
                    prefetch = build_prefetch_sections(bid_analysis=bid_analysis_text, chapter_kb=chapter_kb)
                    if prefetch:
                        prompt += "\n\n" + prefetch
```

商务标分支 prompt dict：

```python
                        "chapter_kb": chapter_kb_map.get(cata.get('index'), ''),
```

（`cata` 为 node_data 元素，需带 `index`；见 Step 5 让 node_data 携带章索引。）

- [ ] **Step 5: 让 node_data 携带章索引**

`print_directory_tree_cached` 的 `node_data.append({...})` 增加一行 `"index": node.index,`；`WriteContent.post` 单节点路径的 `titles[0].update({...})` 增加 `'index': current.get('index'),`。

- [ ] **Step 6: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_kb_prefetch -v 2`
Expected: PASS

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 全部 PASS（回归）

- [ ] **Step 7: Commit**

```bash
git add backend/zhibiao/copilot_tools/kb_prefetch.py backend/zhibiao/views/write_full_content.py backend/zhibiao/tests/test_kb_prefetch.py
git commit -m "feat: 正文阶段 L2 知识库按章预取注入"
```

---

### Task 4: L3 并发回调（max_workers 提升）

**Files:**
- Modify: `backend/zhibiao/views/write_full_content.py`

**Interfaces:**
- Consumes: Task 1-3 的预取已把单节点工具调用从 3-4 次降到 0-1 次，共享 CLI 挤占减轻。
- Produces: 无对外接口；仅调优 `ThreadPoolExecutor` 并发数并更新注释。

- [ ] **Step 1: 改并发数 + 更新注释**

```python
        # 并发数从 8 降到 3：所有节点共享同一个 CopilotLoop（单个 CLI 子进程），
        # 过高并发会让各 agent 的工具调用互相挤占，容易 600s 超时导致空内容。
        # L1/L2 预取已把单节点工具调用降到 0-1 次，挤占明显减轻，恢复 6 并发。
        futures = []
        with ThreadPoolExecutor(max_workers=6) as executor:
```

- [ ] **Step 2: 回归**

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 全部 PASS（无逻辑改动，仅并发数）

- [ ] **Step 3: Commit**

```bash
git add backend/zhibiao/views/write_full_content.py
git commit -m "perf: 正文阶段 max_workers 3→6（预取已削减工具往返）"
```

> 上线后按实测调整 6-8；若工具挤占复发（600s 超时/空内容增多），回退到 4。

---

### Task 5: 新建目录思路 Copilot 编写器（含仲裁纯函数）

**Files:**
- Create: `backend/zhibiao/copilot_catalogue_writer.py`
- Modify: `backend/zhibiao/copilot_writer.py`（新增 `run_minimal_session_sync` 共用执行器，Task 8 复用）
- Test: `backend/zhibiao/tests/test_catalogue_writer.py`（新建）

**Interfaces:**
- Consumes: `get_provider_config`（`copilot_writer.py`）、`create_analysis_tool`（`analysis_tools.py`）、`ThinkFilter`、`extract_resource_claims`（`resource_registry.py`）、`CopilotLoop`。
- Produces:
  - `build_catalogue_system_prompt(cata_type: str) -> str`
  - `build_catalogue_user_prompt(chapter_index: int, chapter_title: str, chapter_catalog: str) -> str`
  - `run_copilot_catalogue_writer_sync(chapter_index, chapter_title, chapter_catalog, cata_type, task_id, central_queue=None, qid="") -> None`（事件同 tech writer：progress/chunk/done/error）
  - `find_conflict_chapters(chapter_results: dict[int, str]) -> dict[str, list[int]]`
  - `build_arbitration_user_prompt(conflicts: list[tuple[str, int]], original_text: str) -> str`
  - `run_copilot_arbitration_sync(chapter_index, conflicts, original_text, task_id=None) -> str`
  - `copilot_writer.run_minimal_session_sync(system_prompt: str, user_prompt: str, task_id=None, timeout=300.0) -> str`（无工具最小 session，Task 8 复用）

- [ ] **Step 1: 写失败测试**（新建 `test_catalogue_writer.py`）

```python
from django.test import TestCase

from zhibiao.copilot_catalogue_writer import (
    build_catalogue_system_prompt,
    build_catalogue_user_prompt,
    find_conflict_chapters,
    build_arbitration_user_prompt,
)


class TestSystemPrompt(TestCase):
    def test_tech_vs_business(self):
        tech = build_catalogue_system_prompt("技术标")
        biz = build_catalogue_system_prompt("商务标")
        self.assertIn("[写作要点：", tech)
        self.assertIn("[撰写模板：", biz)
        self.assertNotEqual(tech, biz)

    def test_output_format_rules_present(self):
        out = build_catalogue_system_prompt("技术标")
        self.assertIn("占一行", out)
        self.assertIn("章索引", out)
        self.assertIn("证照", out)


class TestUserPrompt(TestCase):
    def test_contains_index_title_and_catalog(self):
        out = build_catalogue_user_prompt(8, "资格及业绩证明文件", "8.1 营业执照\n8.2 法定代表人授权书")
        self.assertIn("8", out)
        self.assertIn("资格及业绩证明文件", out)
        self.assertIn("8.1 营业执照", out)


class TestFindConflictChapters(TestCase):
    def test_no_conflict(self):
        results = {1: "第一章内容 营业执照", 2: "第二章内容 技术方案"}
        self.assertEqual(find_conflict_chapters(results), {})

    def test_conflict_detected(self):
        results = {
            1: "使用 营业执照 作为资质证明",
            2: "同样使用 营业执照 作为材料",
        }
        conflicts = find_conflict_chapters(results)
        self.assertIn("营业执照", conflicts)
        self.assertEqual(conflicts["营业执照"], [1, 2])

    def test_single_claim_no_conflict(self):
        results = {1: "使用 营业执照 作为资质证明", 2: "内容不涉及证照"}
        self.assertEqual(find_conflict_chapters(results), {})


class TestArbitrationPrompt(TestCase):
    def test_build(self):
        out = build_arbitration_user_prompt([("营业执照", 1)], "8 资格及业绩证明文件\n8.1 营业执照 [写作要点：直接放营业执照扫描件图片]")
        self.assertIn("营业执照", out)
        self.assertIn("参见第1章", out)
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_catalogue_writer -v 2`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现纯函数（先于 writer，供本任务测试）**

```python
"""Copilot SDK 目录思路（章节写作要点）编写器。

把 write_catalogue_detail 的串行裸调 LLM 改为 Copilot agent（工具 + 记忆 + 并行），
输出格式严格保持 `index title [写作要点：...]` / `[撰写模板：...]`，落库 TaskCatalogueSummary.results。
"""
import asyncio
import logging
from typing import Callable, Optional

from copilot import CopilotClient
from copilot.session import PermissionHandler

from application.settings import MODEL_NAME
from application.util.call_llms import ThinkFilter
from zhibiao.copilot_tools.analysis_tools import create_analysis_tool
from zhibiao.copilot_writer import get_provider_config
from zhibiao.Util.resource_registry import extract_resource_claims

logger = logging.getLogger(__name__)

_MAX_TOOL_CALLS = 8
_WRITE_TIMEOUT = 600


def build_catalogue_system_prompt(cata_type: str) -> str:
    is_business = "商务" in (cata_type or "")
    if is_business:
        return """你是投标文件编制专家。为指定章节下的**每个子项**生成**写作要点**，并**优先提取招标文件为该子项提供的固定模板**。

## 角色定位
你不是在"转述"招标要求，你是在为后续正文编写提供可执行的写作要点；若招标文件为某子项提供了固定模板/格式（范本、样式、栏目结构），必须提取该模板原文供严格套用。

## 招标背景
通过 query_bid_analysis 工具按需查询（可选解析项：项目执行摘要、基本信息解析、评标办法合同条款、资格要求、无效项及废标项、报价要求、技术要求、技术投标文件格式、商务投标文件格式）。不要一次查全部。

## 写作要点生成要求
1. **动态解析子项列表**：根据用户提示中给出的当前章节目录结构，找到所有以"章索引."开头的行（如8.1、8.2），即为当前章节的子项；若没有，说明本章节**没有子项**。
2. **为每个子项生成内容，按以下顺序处理**：
   - **优先提取招标模板**：在招标文件"投标文件格式"等章节中查找该子项对应的**固定模板/格式**（如授权委托书、投标函、承诺书、开标一览表、偏离表等范本）。若找到，输出 `[撰写模板：模板原文]`，模板原文必须100%来自招标文件、不得改写，原文中的换行用字面 `\\n` 表示；此类子项正文应"严格按模板格式填写，仅替换企业名称等具体信息"。
   - **若没有固定模板**：生成写作要点——该子项需要呈现的核心内容（表格？文件清单？文字说明？）；若招标文件对该子项有明确要求，先简要概括该要求作为响应背景，再说明正文如何组织。
   - **证照/证书类子项**（营业执照、资质证书、法定代表人身份证明、授权委托书、荣誉证书、业绩证明等），无论有无模板，要点是"直接放对应证书图片，不展开论述"。
   - 需要包含的材料清单（如复印件、盖章件、证明材料等）。
3. **缺失处理**：如果招标文件对该子项完全没有提及，则写出该类子项的通用写作要点。

## 输出格式要求（严格遵守）
**情况A：当前章节有子项**
- **第一行**：`{章索引} {章标题}`（标题中严禁出现说明性内容）
- **之后每一行**：`子项编号 子项标题 [撰写模板：模板原文]`（有固定模板时）或 `子项编号 子项标题 [写作要点：要点内容]`（无固定模板时）

**情况B：当前章节没有子项**
- **只输出一行**：`{章索引} {章标题} [撰写模板：模板原文]` 或 `{章索引} {章标题} [写作要点：要点内容]`
- **严格禁止**输出类似"2.1 法定代表人授权书"这样的子项编号。

**通用严格要求：**
- 每个子项（或整章）必须占一行；一个子项只用一种标记；`[...]` 紧跟在标题之后，中间用一个空格分隔。
- `[...]` 内部**不能包含任何真实换行符**，必须是一整段；模板原文中的换行用字面 `\\n` 表示。
- **禁止**输出任何其他解释性文字、注释、空行或分隔线。
- **禁止**自行添加目录中不存在的子项编号。
- 证照/证书类子项必须写"直接放图"的要点。"""
    return """你是投标文件编制专家。为指定章节下的**每个子项**生成**写作要点**（告诉正文怎么写：包含哪些内容模块、按什么结构、呼应招标哪些要求、可调用企业哪些材料）。

## 角色定位
你不是在"写"投标文件，你是在为后续正文编写提供可执行的写作要点。

## 招标背景
通过 query_bid_analysis 工具按需查询（可选解析项：项目执行摘要、基本信息解析、评标办法合同条款、资格要求、无效项及废标项、报价要求、技术要求、技术投标文件格式、商务投标文件格式）。不要一次查全部。

## 写作要点生成要求
1. **动态解析子项列表**：根据用户提示中给出的当前章节目录结构，提取所有属于当前章的
   子项（`章索引.数字 标题`，如3.1；支持到四级"x.y.z.w"）。
2. **为每个子项生成写作要点**：
   - 先简要概括招标文件对该子项的明确要求（参数、设计要点、功能要求、评分标准等）作为响应背景，不整段复制原文；
   - 再给出写作要点：该子项应包含哪些内容模块、按什么结构组织、突出哪些重点、需要哪些证明材料/表格/图；
   - 若是证照/证书类子项，要点是"直接放对应证书图片，不展开论述"；
   - 提示正文编写可调用企业技术资料（知识库）、人员、图库图片来支撑本子项。
3. **缺失处理**：如果招标文件对该子项完全没有提及，则写出该类子项的通用写作要点。

## 输出格式（分两种情况）
**情况A：存在子项**
- 第一行：`{章索引} {章标题}`
- 之后每一行：`子项编号 子项标题 [写作要点：要点内容]`（子项编号可为"3.1"或"3.1.1"等）
- 每个子项（含三级/四级子项）必须独占一行；`[写作要点：...]` 内部**不能包含任何换行符**；
  不同子项的要点内容**绝对不能合并**到同一个 `[写作要点：]` 中；不要输出任何其他说明文字、注释、空行或分隔线。

**情况B：没有子项**
- 只输出一行：`{章索引} {章标题} [写作要点：要点内容]`

## 强制自检（输出前必须验证）
- [ ] 是否根据目录正确判断了存在子项 or 无子项？
- [ ] 如果存在子项，是否每个子项都独立成行？
- [ ] 是否存在任何一行中包含两个子项的要点内容？如有，立即拆开。
- [ ] 每个写作要点是否是"怎么写"的指引（含内容模块/结构/材料），而非照抄招标原文？
- [ ] 证照/证书类子项是否都写了"直接放图"的要点？
- [ ] 输出中是否没有任何额外解释、注释或空行？"""


def build_catalogue_user_prompt(chapter_index: int, chapter_title: str, chapter_catalog: str) -> str:
    """用户提示 = 章索引 + 标题 + 章节子树（招标背景由 query_bid_analysis 工具按需获取）。"""
    return f"请为章节 {chapter_index} {chapter_title} 生成写作要点与模板。\n\n当前章节目录结构：\n{chapter_catalog}"


def find_conflict_chapters(chapter_results: dict[int, str]) -> dict[str, list[int]]:
    """找出被 ≥2 章重复声明的资源 → {resource_name: [chapter_index, ...]}（按章序号升序）。"""
    by_resource: dict[str, list[int]] = {}
    for idx, text in chapter_results.items():
        if not text:
            continue
        for claim in extract_resource_claims(idx, text):
            if idx not in by_resource.setdefault(claim.resource_name, []):
                by_resource[claim.resource_name].append(idx)
    return {k: sorted(v) for k, v in by_resource.items() if len(v) >= 2}


def build_arbitration_user_prompt(
    conflicts: list[tuple[str, int]], original_text: str
) -> str:
    """构建定点改写提示：把本章对 conflict 资源的声明改为「参见第X章」或更具体表述。

    conflicts: [(resource_name, refer_chapter_index), ...]
    """
    lines = [
        "你是投标文件编制专家。以下是本章节的写作要点。其中某些资源已被其他章节使用，"
        "请把下列资源在本章中的声明改为「参见第X章」或更具体的描述，避免跨章重复："
    ]
    for resource, refer in conflicts:
        lines.append(f"- {resource}（已用于第{refer}章，本章改为「参见第{refer}章」或更具体表述）")
    lines.append("")
    lines.append("## 本章节写作要点（只改含冲突资源的行，其余行原样保留）")
    lines.append(original_text)
    return "\n".join(lines)
```

- [ ] **Step 3b: 在 `copilot_writer.py` 增加共用最小 session 执行器**（Task 8 Mermaid 修复、本 Task 仲裁复用）

```python
_WRITE_TIMEOUT_MINIMAL = 300


async def _run_minimal_session(
    system_prompt: str,
    user_prompt: str,
    task_id: int | None = None,
    on_chunk: Optional[Callable[[str], None]] = None,
    client=None,
) -> str:
    """无内置工具的 copilot session 执行器：纯文本变换（仲裁改写、Mermaid 修复等）。

    走 get_provider_config(task_id)（带可选记忆），复用共享 client（CopilotLoop）。返回完整文本。
    """
    provider_config = get_provider_config(task_id=task_id)
    model_name = MODEL_NAME or "step-3.7-flash"

    full_content: list[str] = []
    done = asyncio.Event()
    _think_filter = ThinkFilter()

    def on_event(event) -> None:
        etype = event.type.value if hasattr(event.type, "value") else str(event.type)
        if etype in ("assistant.reasoning", "assistant.reasoning_delta"):
            return
        if etype == "assistant.message":
            raw = getattr(event.data, "content", "") or ""
            text = _think_filter.feed(raw)
            if text and text.strip() and text.strip().lower() != "undefined":
                full_content.append(text)
                if on_chunk:
                    on_chunk(text)
            return
        if etype == "session.idle":
            done.set()
            return
        if etype in ("session.error", "model.call_failure"):
            msg = getattr(event.data, "message", "") or getattr(event.data, "error", "") or etype
            logger.warning(f"[minimal_session] 会话异常结束({etype}): {msg}")
            done.set()
            return

    excluded_builtin_tools = [
        "read", "write", "edit", "bash", "code", "ls", "list", "glob", "grep",
        "web_search", "web_fetch", "web", "fetch", "http",
    ]

    own_client = client is None
    if own_client:
        client = CopilotClient()
        await client.start()

    session = await client.create_session(
        tools=[],
        model=model_name,
        provider=provider_config,
        system_message={"text": system_prompt},
        on_permission_request=PermissionHandler.approve_all,
        available_tools=[],
        excluded_tools=excluded_builtin_tools,
    )
    session.on(on_event)

    try:
        await session.send(user_prompt)
        await asyncio.wait_for(done.wait(), timeout=_WRITE_TIMEOUT_MINIMAL)
    except asyncio.TimeoutError:
        logger.warning(f"[minimal_session] 会话超时({_WRITE_TIMEOUT_MINIMAL}s)")
    finally:
        await session.disconnect()
        if own_client:
            await client.stop()

    return "".join(full_content) + _think_filter.flush()


def run_minimal_session_sync(
    system_prompt: str,
    user_prompt: str,
    task_id: int | None = None,
    timeout: float = 300.0,
) -> str:
    """共用最小 session 的同步入口（走 CopilotLoop，复用共享 client）。"""
    from zhibiao.copilot_loop import CopilotLoop

    loop_mgr = CopilotLoop.get_instance()
    return loop_mgr.run(
        _run_minimal_session(
            system_prompt=system_prompt, user_prompt=user_prompt,
            task_id=task_id, client=loop_mgr.client,
        ),
        timeout=timeout,
    )
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_catalogue_writer -v 2`
Expected: PASS

- [ ] **Step 5: 实现 writer（async + sync wrapper）**

在 `copilot_catalogue_writer.py` 追加（事件处理模式与 `copilot_tech_writer` 一致）：

```python
async def run_copilot_catalogue_writer(
    chapter_index: int,
    chapter_title: str,
    chapter_catalog: str,
    cata_type: str,
    task_id: int | None,
    on_chunk: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
    client=None,
) -> str:
    provider_config = get_provider_config(task_id=task_id)
    model_name = MODEL_NAME or "step-3.7-flash"

    system_prompt = build_catalogue_system_prompt(cata_type)
    user_prompt = build_catalogue_user_prompt(chapter_index, chapter_title, chapter_catalog)

    tools = []
    if task_id:
        tools.append(create_analysis_tool(task_id))
    custom_names = [t.name for t in tools]

    full_content: list[str] = []
    done = asyncio.Event()
    tool_call_count = 0
    _think_filter = ThinkFilter()

    def _emit(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def on_event(event) -> None:
        nonlocal tool_call_count
        etype = event.type.value if hasattr(event.type, "value") else str(event.type)
        if etype == "tool.execution_start":
            tool_call_count += 1
            if tool_call_count > _MAX_TOOL_CALLS:
                logger.warning(f"[copilot_catalogue_writer] 工具调用超限({tool_call_count})，强制结束")
                done.set()
                return
            _emit("正在查询招标文件解析结果...")
            return
        if etype in ("assistant.reasoning", "assistant.reasoning_delta"):
            return
        if etype == "assistant.message":
            raw = getattr(event.data, "content", "") or ""
            text = _think_filter.feed(raw)
            if text and text.strip() and text.strip().lower() != "undefined":
                full_content.append(text)
                if on_chunk:
                    on_chunk(text)
            return
        if etype == "session.idle":
            done.set()
            return
        if etype in ("session.error", "model.call_failure"):
            msg = getattr(event.data, "message", "") or getattr(event.data, "error", "") or etype
            logger.warning(f"[copilot_catalogue_writer] 会话异常结束({etype}): {msg}")
            _emit("模型资源不足，请稍后重试")
            done.set()
            return

    excluded_builtin_tools = [
        "read", "write", "edit", "bash", "code", "ls", "list", "glob", "grep",
        "web_search", "web_fetch", "web", "fetch", "http",
    ]

    own_client = client is None
    if own_client:
        _emit("正在连接智能体...")
        client = CopilotClient()
        await client.start()

    session = await client.create_session(
        tools=tools,
        model=model_name,
        provider=provider_config,
        system_message={"text": system_prompt},
        on_permission_request=PermissionHandler.approve_all,
        available_tools=custom_names,
        excluded_tools=excluded_builtin_tools,
    )
    session.on(on_event)
    _emit("智能体已就绪，正在分析需求...")

    try:
        await session.send(user_prompt)
        await asyncio.wait_for(done.wait(), timeout=_WRITE_TIMEOUT)
    except asyncio.TimeoutError:
        logger.warning(f"[copilot_catalogue_writer] 章节生成超时({_WRITE_TIMEOUT}s): 第{chapter_index}章")
    finally:
        await session.disconnect()
        if own_client:
            await client.stop()

    content = "".join(full_content) + _think_filter.flush()
    if not content or not content.strip():
        logger.warning(f"[copilot_catalogue_writer] 章节内容为空: 第{chapter_index}章")
    return content


def run_copilot_catalogue_writer_sync(
    chapter_index: int,
    chapter_title: str,
    chapter_catalog: str,
    cata_type: str,
    task_id: int | None = None,
    central_queue=None,
    qid: str = "",
    timeout: float = 600.0,
) -> None:
    """目录思路编写同步包装器。事件：progress / chunk / done / error。"""
    from zhibiao.copilot_loop import CopilotLoop

    def on_chunk(chunk: str) -> None:
        if central_queue:
            central_queue.put({"type": "chunk", "id": qid, "chunk": chunk})

    def on_progress(msg: str) -> None:
        if central_queue:
            central_queue.put({"type": "progress", "id": qid, "message": msg})

    try:
        loop_mgr = CopilotLoop.get_instance()

        def _run():
            return loop_mgr.run(
                run_copilot_catalogue_writer(
                    chapter_index=chapter_index,
                    chapter_title=chapter_title,
                    chapter_catalog=chapter_catalog,
                    cata_type=cata_type,
                    task_id=task_id,
                    on_chunk=on_chunk,
                    on_progress=on_progress,
                    client=loop_mgr.client,
                ),
                timeout=timeout,
            )

        content = _run()
        if not (content or "").strip():
            logger.warning(f"[copilot_catalogue_writer] 内容为空，自动重试一次: 第{chapter_index}章")
            content = _run()
        if central_queue:
            central_queue.put({"type": "done", "id": qid, "chunk": content})
    except Exception as e:
        logger.error(f"[copilot_catalogue_writer] 编写失败: {e}", exc_info=True)
        if central_queue:
            central_queue.put({"type": "error", "id": qid, "error": str(e)})


def run_copilot_arbitration_sync(
    chapter_index: int,
    conflicts: list[tuple[str, int]],
    original_text: str,
    task_id: int | None = None,
) -> str:
    """仲裁定点改写：对冲突资源少的章节做一次小 copilot 调用，返回改写后的全文。

    conflicts: [(resource_name, refer_chapter_index), ...]。失败/空返回原文本。
    """
    if not conflicts:
        return original_text
    from zhibiao.copilot_writer import run_minimal_session_sync

    user_prompt = build_arbitration_user_prompt(conflicts, original_text)
    system_prompt = (
        "你是投标文件编制专家。按要求对给定的章节写作要点做**定点改写**："
        "只修改涉及冲突资源的行，其余行一字不改；输出修改后的**完整写作要点**，"
        "保持既有格式（`编号 标题 [写作要点：...]` / `[撰写模板：...]`），不要任何额外说明。"
    )

    try:
        content = run_minimal_session_sync(system_prompt, user_prompt, task_id=task_id, timeout=300)
        return (content or "").strip() or original_text
    except Exception as e:
        logger.error(f"[copilot_catalogue_writer] 仲裁改写失败 第{chapter_index}章: {e}", exc_info=True)
        return original_text
```

- [ ] **Step 6: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_catalogue_writer -v 2`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/zhibiao/copilot_catalogue_writer.py backend/zhibiao/tests/test_catalogue_writer.py
git commit -m "feat: 目录思路 Copilot 编写器（含冲突检测/仲裁提示纯函数）"
```

---

### Task 6: `write_catalogue_detail.py` 改并行 SSE + 落库

**Files:**
- Modify: `backend/zhibiao/views/write_catalogue_detail.py`
- Test: `backend/zhibiao/tests/test_write_integration.py`（追加，仅测数据准备纯函数）

**Interfaces:**
- Consumes: Task 5 `run_copilot_catalogue_writer_sync` / `find_conflict_chapters` / `run_copilot_arbitration_sync`。
- Produces: 无对外接口；`event_stream` 改为并行模式，SSE 契约与落库格式不变。

- [ ] **Step 1: 写失败测试**（追加到 `test_write_integration.py`）

```python
class TestPrepareCopilotQuestions(TestCase):
    def setUp(self):
        from zhibiao.models import TaskBid, TaskCatalogueSummary
        self.task = TaskBid.objects.create(bid_name="测试标书")
        TaskCatalogueSummary.objects.create(task=self.task, index=1, catalogue_title="资格审查资料", type="商务标", results="", ideas="", score="0")
        TaskCatalogueSummary.objects.create(task=self.task, index=2, catalogue_title="技术方案", type="技术标", results="", ideas="", score="0")

    def test_builds_question_shape(self):
        from zhibiao.views.write_catalogue_detail import WriteCatalogueSummaryDetail
        view = WriteCatalogueSummaryDetail()
        data = [
            {"index": 1, "catalogue_title": "资格审查资料", "type": "商务标"},
            {"index": 2, "catalogue_title": "技术方案", "type": "技术标"},
        ]
        questions = view.prepare_copilot_questions(data, "格式文本", [])
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0]["name"], 1)
        self.assertEqual(questions[0]["index"], 1)
        self.assertEqual(questions[0]["title"], "资格审查资料")
        self.assertEqual(questions[0]["type"], "商务标")
        self.assertIsInstance(questions[0]["chapter_catalog"], str)
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_write_integration.TestPrepareCopilotQuestions -v 2`
Expected: FAIL（`AttributeError: 'WriteCatalogueSummaryDetail' object has no attribute 'prepare_copilot_questions'`）

- [ ] **Step 3: 新增 `prepare_copilot_questions`**

在 `write_catalogue_detail.py` 中新增方法（替换 `prepare_questions` 的调用位置，body 不再内嵌整本招标全文）：

```python
    def prepare_copilot_questions(self, catalogue_data, prompt, task_analy_instances):
        """构建每章 copilot 提示：不再内嵌整本招标全文（招标背景由 query_bid_analysis 工具按需获取）。

        输出 questions: [{name, index, title, type, chapter_catalog}, ...]。
        name 为章索引（前端按 name 匹配），index 为章索引（用于落库与仲裁）。
        """
        all_jishu_bid = ''
        all_sw_bid = ''
        for cata in task_analy_instances:
            if cata.analy_name == "技术投标文件格式":
                all_jishu_bid += cata.result
            elif cata.analy_name == "商务投标文件格式":
                all_sw_bid += cata.result

        questions = []
        for cata in catalogue_data:
            if "商务" in cata["type"]:
                chapter_catalog = extract_chapter_catalog(all_sw_bid, cata['catalogue_title']) or all_sw_bid
            else:
                chapter_catalog = extract_chapter_catalog(all_jishu_bid, cata['catalogue_title']) or all_jishu_bid
            questions.append({
                "name": cata['index'],
                "index": cata['index'],
                "title": cata['catalogue_title'],
                "type": cata['type'],
                "chapter_catalog": chapter_catalog,
            })
        return questions
```

- [ ] **Step 3b: 顶部 import 增加 copilot catalogue writer**

在 `write_catalogue_detail.py` 顶部 import 区追加：

```python
from zhibiao.copilot_catalogue_writer import (
    run_copilot_catalogue_writer_sync,
    find_conflict_chapters,
    run_copilot_arbitration_sync,
)
```

- [ ] **Step 4: 改写 `event_stream` 为并行模式**

```python
    def event_stream(self, task_id, catalogue_data, task_analy_instances):
        """SSE事件流生成器（并行 Copilot + 仲裁 pass）"""
        try:
            task_instance = TaskBid.objects.filter(id=task_id).first()
            if not task_instance:
                yield from self.error_stream("任务实例不存在")
                return

            prompt = self.build_prompt(task_instance.md_file_path)
            questions = self.prepare_copilot_questions(catalogue_data, prompt, task_analy_instances)

            yield f"event: start\ndata: {json.dumps({'message': f'开始处理{len(questions)}个问题'})}\n\n"
            start_events = [{"index": i, "name": q["name"], "title": q["title"]}
                            for i, q in enumerate(questions)]
            yield f'event: question_start\ndata:{json.dumps(start_events)}\n\n'

            from concurrent.futures import ThreadPoolExecutor
            import queue

            central_queue = queue.Queue()
            chapter_results: dict[int, str] = {}

            def _worker(question):
                qid = question['name']
                try:
                    run_copilot_catalogue_writer_sync(
                        chapter_index=question['index'],
                        chapter_title=question['title'],
                        chapter_catalog=question['chapter_catalog'],
                        cata_type=question['type'],
                        task_id=task_id,
                        central_queue=central_queue,
                        qid=qid,
                    )
                except Exception as e:
                    central_queue.put({'type': 'error', 'id': qid, 'error': str(e)})

            futures = []
            with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
                for q in questions:
                    futures.append(executor.submit(_worker, q))

                finished: set = set()
                while len(finished) < len(questions):
                    try:
                        evt = central_queue.get(timeout=self.CHUNK_TIMEOUT)
                    except queue.Empty:
                        if all(f.done() for f in futures) and central_queue.empty():
                            break
                        continue
                    if not isinstance(evt, dict):
                        continue
                    etype = evt.get('type')
                    qid = evt.get('id')
                    question = next((x for x in questions if x['name'] == qid), None)
                    if not question:
                        continue
                    q_index = questions.index(question)
                    if etype in ('progress', 'chunk'):
                        yield f'event: question_starting\ndata:{json.dumps([{"index": q_index, "name": question["name"], "title": question["title"], "result": evt.get("chunk") or evt.get("message") or ""}])}\n\n'
                    elif etype == 'done':
                        full_response = evt.get('chunk', '')
                        chapter_results[qid] = full_response
                        if task_instance and full_response:
                            TaskCatalogueSummary.objects.filter(
                                task=task_instance, index=question['index']
                            ).update(results=full_response)
                        complete_item = {
                            "index": q_index, "task": task_instance.id,
                            "name": question['name'], "title": question['title'],
                            "result": "", "generated_length": len(full_response),
                        }
                        if not (full_response or '').strip():
                            complete_item['result'] = "本章节编写思路生成失败（内容为空），请点击「重新生成」重试"
                        yield f'event: question_complete\ndata:{json.dumps([complete_item])}\n\n'
                        finished.add(qid)
                    elif etype == 'error':
                        yield f'event: question_complete\ndata:{json.dumps([{"index": q_index, "task": task_instance.id, "name": question["name"], "title": question["title"], "result": f"处理失败: {evt.get('error')}"}])}\n\n'
                        finished.add(qid)

            # ── 仲裁 pass（并行后、落库前）──
            yield from self.arbitrate(task_id, chapter_results)

            yield "event: complete\ndata: {}\n\n"
            yield "event: full_complete\ndata:所有内容处理完成\n\n"
        except Exception as e:
            yield from self.error_stream(f"处理过程中出错: {str(e)}")
```

`MAX_WORKERS` 从 3 改为 4（并行章节、每章仅 1 个工具，挤占低于正文阶段）。

- [ ] **Step 5: 新增 `arbitrate` 方法**

```python
    def arbitrate(self, task_id, chapter_results: dict[int, str]):
        """对 ≥2 章重复声明的资源做定点改写（保留首章，后续章改「参见第X章」）。"""
        try:
            conflicts = find_conflict_chapters(chapter_results)
            if not conflicts:
                return
            logger.info(f"[arbitrate] 检测到 {len(conflicts)} 个跨章重复资源: {list(conflicts)}")
            # 每章一次调用：合并该章需改写的冲突
            by_chapter: dict[int, list[tuple[str, int]]] = {}
            for resource, chapters in conflicts.items():
                refer = chapters[0]          # 保留首章声明
                for later in chapters[1:]:   # 后续章改写
                    by_chapter.setdefault(later, []).append((resource, refer))
            for chapter_index, conflict_list in by_chapter.items():
                original = chapter_results.get(chapter_index, '')
                if not original:
                    continue
                rewritten = run_copilot_arbitration_sync(
                    chapter_index, conflict_list, original, task_id=task_id
                )
                if rewritten and rewritten.strip() and rewritten != original:
                    chapter_results[chapter_index] = rewritten
                    TaskCatalogueSummary.objects.filter(
                        task=task_id, index=chapter_index
                    ).update(results=rewritten)
                    logger.info(f"[arbitrate] 章节 {chapter_index} 仲裁改写完成")
        except Exception as e:
            logger.error(f"[arbitrate] 仲裁失败（不阻塞主流程）: {e}", exc_info=True)
```

- [ ] **Step 6: 校验并删除死代码**

Run: `cd backend && python manage.py shell -c "import zhibiao.views.write_catalogue_detail as m; import inspect; src=inspect.getsource(m.WriteCatalogueSummaryDetail); print('process_questions_sequential' in src)"`
Expected: `True` → grep 全仓确认 `process_questions_sequential` / `process_question_stream` / `process_question_stream_async` 仅本文件引用后，删除这三个方法及 `process_question_stream` 依赖的 `local_llm_stream` 相关 import（保留 `async_local_llm_stream` 仅当其仍被引用）。

- [ ] **Step 7: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_write_integration.TestPrepareCopilotQuestions -v 2`
Expected: PASS

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 全部 PASS（回归）

- [ ] **Step 8: Commit**

```bash
git add backend/zhibiao/views/write_catalogue_detail.py backend/zhibiao/tests/test_write_integration.py
git commit -m "feat: 目录思路阶段改并行 Copilot + 仲裁 pass"
```

---

### Task 7: 改写（RewriteContent）Copilot 化

**Files:**
- Create: `backend/zhibiao/copilot_rewrite_writer.py`
- Modify: `backend/zhibiao/views/write_full_content.py`（`RewriteContent.post`）
- Test: `backend/zhibiao/tests/test_rewrite_writer.py`（新建）

**Interfaces:**
- Consumes: `get_provider_config`、`create_analysis_tool`、`CopilotLoop`、`ThinkFilter`。
- Produces:
  - `build_rewrite_system_prompt() -> str`
  - `build_rewrite_user_prompt(action: str, custom_prompt: str, content: str) -> str`
  - `tool_actions_for(action: str) -> list[str]`
  - `run_copilot_rewrite_sync(task_id, content, action, custom_prompt, on_chunk=None, on_progress=None) -> str`
  - `RewriteContent.post` 改用新 writer；SSE 契约不变（`question_starting {id,chunk}` → `full_complete {id,content}`）。

- [ ] **Step 1: 写失败测试**（新建 `test_rewrite_writer.py`）

```python
from django.test import TestCase

from zhibiao.copilot_rewrite_writer import (
    build_rewrite_system_prompt,
    build_rewrite_user_prompt,
    tool_actions_for,
)


class TestPromptBuilders(TestCase):
    def test_system_prompt(self):
        out = build_rewrite_system_prompt()
        self.assertIn("完整正文", out)
        self.assertIn("Markdown", out)

    def test_user_prompt_contains_action_and_content(self):
        out = build_rewrite_user_prompt("polish", "", "原正文")
        self.assertIn("润色", out)
        self.assertIn("原正文", out)

    def test_custom_prompt_substituted(self):
        out = build_rewrite_user_prompt("custom", "增加一段工期说明", "原正文")
        self.assertIn("增加一段工期说明", out)

    def test_tool_actions(self):
        self.assertEqual(tool_actions_for("expand"), ["query_bid_analysis"])
        self.assertEqual(tool_actions_for("rewrite"), ["query_bid_analysis"])
        self.assertEqual(tool_actions_for("polish"), [])
        self.assertEqual(tool_actions_for("shorten"), [])
        self.assertEqual(tool_actions_for("custom"), [])
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_rewrite_writer -v 2`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 `copilot_rewrite_writer.py`**

```python
"""Copilot SDK 节点正文改写器（润色/扩写/缩写/重写/自定义）。

改写是"有界变换"：polish/shorten/custom 单输入单输出，走最小 copilot session（无工具）；
expand/rewrite 可拉回招标原要求，挂 query_bid_analysis(task_id)。统一走 CopilotLoop + 记忆。
"""
import asyncio
import logging
from typing import Callable, Optional

from copilot import CopilotClient
from copilot.session import PermissionHandler

from application.settings import MODEL_NAME
from application.util.call_llms import ThinkFilter
from zhibiao.copilot_tools.analysis_tools import create_analysis_tool
from zhibiao.copilot_writer import get_provider_config

logger = logging.getLogger(__name__)

_MAX_TOOL_CALLS = 8
_WRITE_TIMEOUT = 300

_ACTION_MAP = {
    "polish": "润色：在不改变原意和结构的前提下，优化语言表达，使其更专业、流畅、正式。",
    "expand": "扩写：在保留原有内容基础上，适当扩充细节、补充说明，使内容更充实（可适当增加篇幅）。",
    "shorten": "缩写：精简冗余表达，保留核心要点，使内容更凝练（控制篇幅）。",
    "rewrite": "重写：基于章节主题重新组织内容，确保内容完整、专业（篇幅与原内容相当）。",
    "custom": "按用户要求修改：{prompt}",
}
_TOOL_ACTIONS = {"expand", "rewrite"}


def build_rewrite_system_prompt() -> str:
    return (
        "你是投标文件编辑专家。按用户要求修改给定的投标文件章节正文。"
        "要求：只输出修改后的**完整正文**（保持 Markdown 格式），"
        "严禁任何开场白、说明、注释、前后缀；不要改变章节标题结构。"
    )


def build_rewrite_user_prompt(action: str, custom_prompt: str, content: str) -> str:
    instruction = _ACTION_MAP.get(action, _ACTION_MAP["polish"]).format(prompt=custom_prompt)
    return f"【修改要求】{instruction}\n\n【章节正文】\n{content}"


def tool_actions_for(action: str) -> list[str]:
    return ["query_bid_analysis"] if action in _TOOL_ACTIONS else []


async def run_copilot_rewrite(
    task_id: int | None,
    content: str,
    action: str,
    custom_prompt: str = "",
    on_chunk: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
    client=None,
) -> str:
    provider_config = get_provider_config(task_id=task_id)
    model_name = MODEL_NAME or "step-3.7-flash"

    system_prompt = build_rewrite_system_prompt()
    user_prompt = build_rewrite_user_prompt(action, custom_prompt, content)

    tools = []
    if action in _TOOL_ACTIONS and task_id:
        tools.append(create_analysis_tool(task_id))
    custom_names = [t.name for t in tools]

    full_content: list[str] = []
    done = asyncio.Event()
    tool_call_count = 0
    _think_filter = ThinkFilter()

    def _emit(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def on_event(event) -> None:
        nonlocal tool_call_count
        etype = event.type.value if hasattr(event.type, "value") else str(event.type)
        if etype == "tool.execution_start":
            tool_call_count += 1
            if tool_call_count > _MAX_TOOL_CALLS:
                done.set()
                return
            _emit("正在查询招标文件解析结果...")
            return
        if etype in ("assistant.reasoning", "assistant.reasoning_delta"):
            return
        if etype == "assistant.message":
            raw = getattr(event.data, "content", "") or ""
            text = _think_filter.feed(raw)
            if text and text.strip() and text.strip().lower() != "undefined":
                full_content.append(text)
                if on_chunk:
                    on_chunk(text)
            return
        if etype == "session.idle":
            done.set()
            return
        if etype in ("session.error", "model.call_failure"):
            msg = getattr(event.data, "message", "") or getattr(event.data, "error", "") or etype
            logger.warning(f"[copilot_rewrite_writer] 会话异常结束({etype}): {msg}")
            done.set()
            return

    excluded_builtin_tools = [
        "read", "write", "edit", "bash", "code", "ls", "list", "glob", "grep",
        "web_search", "web_fetch", "web", "fetch", "http",
    ]

    own_client = client is None
    if own_client:
        _emit("正在连接智能体...")
        client = CopilotClient()
        await client.start()

    session = await client.create_session(
        tools=tools,
        model=model_name,
        provider=provider_config,
        system_message={"text": system_prompt},
        on_permission_request=PermissionHandler.approve_all,
        available_tools=custom_names,
        excluded_tools=excluded_builtin_tools,
    )
    session.on(on_event)
    _emit("智能体已就绪，正在改写...")

    try:
        await session.send(user_prompt)
        await asyncio.wait_for(done.wait(), timeout=_WRITE_TIMEOUT)
    except asyncio.TimeoutError:
        logger.warning(f"[copilot_rewrite_writer] 改写超时({_WRITE_TIMEOUT}s)")
    finally:
        await session.disconnect()
        if own_client:
            await client.stop()

    return "".join(full_content) + _think_filter.flush()


def run_copilot_rewrite_sync(
    task_id: int | None,
    content: str,
    action: str,
    custom_prompt: str = "",
    on_chunk: Optional[Callable[[str], None]] = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> str:
    """改写同步包装器（走 CopilotLoop）。返回改写后全文。"""
    from zhibiao.copilot_loop import CopilotLoop

    loop_mgr = CopilotLoop.get_instance()

    def _run():
        return loop_mgr.run(
            run_copilot_rewrite(
                task_id=task_id,
                content=content,
                action=action,
                custom_prompt=custom_prompt,
                on_chunk=on_chunk,
                on_progress=on_progress,
                client=loop_mgr.client,
            )
        )

    result = _run()
    if not (result or "").strip():
        logger.warning("[copilot_rewrite_writer] 改写结果为空，自动重试一次")
        result = _run()
    return result
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_rewrite_writer -v 2`
Expected: PASS

- [ ] **Step 5: 改造 `RewriteContent.post`**

替换 `RewriteContent.post` 中 `gen()` 的实现（保留同步 APIView 与 SSE 封装不变）；在方法开头解析 node 与 task_id：

```python
        node = TaskCatalogueFull.objects.filter(id=node_id).first()
        task_id = node.task_id if node else None
```

`gen()` 替换为：

```python
        def gen():
            """同步生成器：后台线程跑 copilot rewrite，逐块 yield SSE 事件。"""
            from zhibiao.copilot_rewrite_writer import run_copilot_rewrite_sync

            chunk_queue = queue.Queue()
            sentinel = object()

            def _run():
                try:
                    full = run_copilot_rewrite_sync(
                        task_id=task_id,
                        content=content,
                        action=action,
                        custom_prompt=custom_prompt,
                        on_chunk=lambda c: chunk_queue.put(("chunk", c)),
                        on_progress=lambda m: chunk_queue.put(("progress", m)),
                    )
                    chunk_queue.put(("done", full))
                except Exception as e:
                    chunk_queue.put(("error", e))
                finally:
                    chunk_queue.put(sentinel)

            import threading
            t = threading.Thread(target=_run, daemon=True)
            t.start()

            full_text = ""
            while True:
                item = chunk_queue.get()
                if item is sentinel:
                    break
                kind, payload = item
                if kind == "done":
                    full_text = payload
                    break
                if kind == "error":
                    raise payload if isinstance(payload, Exception) else RuntimeError(str(payload))
                if kind == "chunk":
                    full_text += payload
                    yield f'event: question_starting\ndata:{json.dumps([{"id": node_id, "chunk": payload}])}\n\n'

            # 落库保存
            try:
                if full_text:
                    TaskCatalogueFull.objects.filter(id=node_id).update(content=full_text)
            except Exception as e:
                logger.error(f"[rewrite_content] 保存失败: {e}")
            yield f"event: full_complete\ndata: {json.dumps({'id': node_id, 'content': full_text})}\n\n"
```

同时把 `RewriteContent.post` 顶部 `action_instruction` / `system_msg` / `user_msg` 的构建移除（改由 writer 内部构建）。

- [ ] **Step 6: 校验移除的 import**

Run: `cd backend && python manage.py shell -c "import zhibiao.views.write_full_content as m; import inspect; s=inspect.getsource(m); print('async_local_llm_stream(' in s)"`
Expected: `False` → 确认后从 `write_full_content.py` 顶部 import 移除 `async_local_llm_stream`（`local_llm_stream` 如无引用一并移除，先 grep 确认）。

- [ ] **Step 7: 回归**

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 全部 PASS

- [ ] **Step 8: Commit**

```bash
git add backend/zhibiao/copilot_rewrite_writer.py backend/zhibiao/views/write_full_content.py backend/zhibiao/tests/test_rewrite_writer.py
git commit -m "feat: 改写（RewriteContent）改走 Copilot writer"
```

---

### Task 8: Mermaid 修复 Copilot 化

**Files:**
- Create: `backend/zhibiao/copilot_mermaid_fix.py`
- Modify: `backend/zhibiao/views/write_full_content.py`（`WriteContent.fix_mermaid_with_llm`）
- Test: `backend/zhibiao/tests/test_mermaid_fix.py`（新建）

**Interfaces:**
- Consumes: `run_minimal_session_sync`（`copilot_writer.py`，Task 5 Step 3b 已建）。
- Produces:
  - `build_mermaid_fix_prompt(mermaid_code: str, error_message: str | None = None) -> str`
  - `strip_mermaid_fences(fixed_code: str) -> str`
  - `run_copilot_fix_mermaid_sync(mermaid_code: str, error_message: str | None = None) -> str`（失败/空返回原代码）
  - `WriteContent.fix_mermaid_with_llm` 改用上述函数，`_run_async_collect` 移除。

- [ ] **Step 1: 写失败测试**（新建 `test_mermaid_fix.py`）

```python
from django.test import TestCase

from zhibiao.copilot_mermaid_fix import (
    build_mermaid_fix_prompt,
    strip_mermaid_fences,
)


class TestBuildMermaidFixPrompt(TestCase):
    def test_contains_code_and_rules(self):
        out = build_mermaid_fix_prompt("flowchart TD\nA-->B", "syntax error")
        self.assertIn("flowchart TD", out)
        self.assertIn("syntax error", out)
        self.assertIn("中文标签", out)
        self.assertIn("双引号", out)

    def test_no_error_message(self):
        out = build_mermaid_fix_prompt("flowchart TD\nA-->B")
        self.assertNotIn("转换失败的异常信息", out)


class TestStripMermaidFences(TestCase):
    def test_plain_code(self):
        self.assertEqual(strip_mermaid_fences("flowchart TD\nA-->B"), "flowchart TD\nA-->B")

    def test_strip_generic_fence(self):
        out = strip_mermaid_fences("```\nflowchart TD\nA-->B\n```")
        self.assertEqual(out, "flowchart TD\nA-->B")

    def test_strip_mermaid_fence(self):
        out = strip_mermaid_fences("```mermaid\nflowchart TD\nA-->B\n```")
        self.assertEqual(out, "flowchart TD\nA-->B")

    def test_whitespace_stripped(self):
        self.assertEqual(strip_mermaid_fences("  flowchart TD\n  "), "flowchart TD")
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && python manage.py test zhibiao.tests.test_mermaid_fix -v 2`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 实现 `copilot_mermaid_fix.py`**

```python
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
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend && python manage.py test zhibiao.tests.test_mermaid_fix -v 2`
Expected: PASS

- [ ] **Step 5: 改造 `WriteContent.fix_mermaid_with_llm`**

替换方法体（删除原 `prompt` / `messages` / `_run_async_collect` 全部逻辑，迁移至 `build_mermaid_fix_prompt` / `strip_mermaid_fences`）：

```python
    def fix_mermaid_with_llm(self, mermaid_code, error_message=None):
        """使用 Copilot 修复 Mermaid 代码（最小 session，无工具/记忆）。

        Args:
            mermaid_code: 原始的 Mermaid 代码
            error_message: 转换失败的异常信息

        Returns:
            修复后的 Mermaid 代码；失败时返回原始代码
        """
        from zhibiao.copilot_mermaid_fix import run_copilot_fix_mermaid_sync
        try:
            fixed_code = run_copilot_fix_mermaid_sync(mermaid_code, error_message)
            logger.info("成功使用 Copilot 修复 Mermaid 代码")
            return fixed_code
        except Exception as e:
            logger.error(f"使用 Copilot 修复 Mermaid 代码失败: {str(e)}")
            return mermaid_code
```

- [ ] **Step 6: 回归**

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 全部 PASS

- [ ] **Step 7: Commit**

```bash
git add backend/zhibiao/copilot_mermaid_fix.py backend/zhibiao/views/write_full_content.py backend/zhibiao/tests/test_mermaid_fix.py
git commit -m "feat: Mermaid 修复改走 Copilot 最小 session"
```

---

### Task 9: 全局审计——无重复 CopilotClient 启动

**Files:**
- Test: 复用既有测试，不新增

**Interfaces:**
- Consumes: 全部 Copilot 调用点（`copilot_catalogue_writer` / `copilot_rewrite_writer` / `copilot_mermaid_fix` 与既有 business/tech writer）。
- Produces: 无新接口；确认全局不变式#1（CopilotLoop 单例，CLI 子进程只启动一次）。

- [ ] **Step 1: 审计所有 `CopilotClient()` 均被 `own_client` 分支守卫**

Run: `cd backend && grep -rn "CopilotClient()" zhibiao/ | grep -v "copilot_loop.py"`
Expected: 每一行都位于 `own_client = client is None` 的 `if own_client:` 分支内（与既有 `copilot_writer.py` / `copilot_tech_writer.py` 完全同构）——即正常路径下 `client` 始终由调用方传入（CopilotLoop 共享实例），`CopilotClient()` 兜底分支永不触发。

- [ ] **Step 2: 审计 sync 包装器全部传入共享 client**

Run: `cd backend && grep -n "client=loop_mgr.client" zhibiao/copilot_catalogue_writer.py zhibiao/copilot_rewrite_writer.py zhibiao/copilot_writer.py zhibiao/copilot_tech_writer.py`
Expected: 每个 `run_copilot_*_sync` 的 `_run()` 内都有一行 `client=loop_mgr.client`（正文 business/tech、目录思路、改写），Mermaid/仲裁走 `run_minimal_session_sync`（内部同样传 `client=loop_mgr.client`）。

- [ ] **Step 3: 回归**

Run: `cd backend && python manage.py test zhibiao.tests -v 1`
Expected: 全部 PASS

- [ ] **Step 4: Commit**

```bash
git add backend/zhibiao/copilot_catalogue_writer.py backend/zhibiao/copilot_rewrite_writer.py backend/zhibiao/copilot_writer.py backend/zhibiao/copilot_mermaid_fix.py
git commit -m "chore: 审计确认全部 copilot 调用复用 CopilotLoop 单例，无重复 CLI 子进程"
```

---

## 自评（Spec 对照）

- **Phase 1 L1** → Task 1（`query_analysis_text`）+ Task 2（注入 tech/business prompt、tech system 加"勿重查"约束）。
- **Phase 1 L2** → Task 3（`retrieve_chapter_kbs` 按章预取 + node_data 带 index + 注入）。
- **Phase 1 L3** → Task 4（max_workers 3→6 + 注释）。
- **Phase 2 新 writer** → Task 5（`copilot_catalogue_writer.py` 全量）。
- **Phase 2 并行 event_stream** → Task 6（`event_stream` 并行 + 落库 + `MAX_WORKERS=4`）。
- **Phase 2 仲裁 pass** → Task 5（`find_conflict_chapters` / `build_arbitration_user_prompt` / `run_copilot_arbitration_sync`）+ Task 6（`arbitrate` 方法）。
- **共用最小 session 执行器** → Task 5 Step 3b（`copilot_writer.run_minimal_session_sync`）+ Task 8 复用；Task 9 全局审计确认无重复 `CopilotClient()`。
- **Phase 3 改写** → Task 7（`copilot_rewrite_writer.py` + `RewriteContent.post` 改造）。
- **Phase 4 Mermaid** → Task 8（`copilot_mermaid_fix.py` + `fix_mermaid_with_llm` 改造）。
- **全局不变式**（CopilotLoop 单例 / provider / SSE 契约 / DB 格式 / 前端零改动）→ 各 Task 代码显式遵守，前端文件无改动。

## 构建顺序

Task 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9；每 Task 独立可上线、可回滚、互不阻塞。
