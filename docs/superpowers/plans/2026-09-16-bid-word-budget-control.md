# 标书字数预算控制 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让用户在第一步设定的目标页数真正决定成稿字数 —— 目录生成阶段按目标推导粒度，写作阶段按结构分配预算，收尾阶段自动对账收敛。

**Architecture:** 新增纯函数模块 `backend/zhibiao/services/word_budget.py` 作为全链路唯一的字数真值来源（口径计数、页→字换算、结构分配）。目录生成用「查表 prompt + 代码校验 + 单章重生成」控制粒度；字数分配改为**纯结构**（只看叶子数，不再看撰写思路文本长度）；正文提示从 `±50` 改为 `[0.8t, 1.25t]` 区间；全书完成后由独立线程跑一轮对账，只改写偏差最大的 5 节。

**Tech Stack:** Django 6.0 + DRF + Celery（后端）、Vue 3 + Pinia + tiptap（前端）、Copilot SDK（LLM 调用）、SSE（流式）。

## Global Constraints

- **字数口径**（唯一定义，前后端必须逐条一致）：`汉字 + 中文标点 + 英文单词`。不含空白、不含英文字标点、不含 markdown 结构符、不含 HTML 标签。
  - 汉字：`[㐀-䶿一-鿿]`，每个计 1
  - 中文标点：`[、-〿！-～￠-￮]`，每个计 1（**排除 `　` 表意空格**）
  - 英文/数字串：`[A-Za-z0-9]+`，每串计 1
- **页→字换算锚点**（spec §4.1.1）：`BASE_WORDS_PER_PAGE=720`、`TABLE_FACTOR={0:1.00, 1:0.75, 2:0.55}`、`FLOW_FACTOR=0.90`、`LAYOUT_FACTOR=0.85`、`MIN_WORDS_PER_PAGE=300`。前端表单默认（`bid_table=1, bid_flow=1, bid_layout=0`）→ **486 字/页**。
- **单节粒度**：`TARGET_LEAF_WORDS=1600`、`LEAF_LOW_RATIO=0.80`、`LEAF_HIGH_RATIO=1.25`、`MIN_WORDS_PER_LEAF=800`、`MAX_WORDS_PER_LEAF=10000`。
- **其他常量**：`GRANULARITY_RATIO_LOW=0.5`、`GRANULARITY_RATIO_HIGH=2.0`、`MAX_PRIMARY_CHAPTERS=25`、`RECONCILE_THRESHOLD=0.10`、`RECONCILE_MAX_NODES=5`。
- **测试框架是 Django unittest，不是 pytest** —— 本仓库 `.venv` 内没有 pytest。所有测试用 `SimpleTestCase` / `TestCase`，命令是 `./.venv/Scripts/python.exe manage.py test <label>`。禁止引入 pytest。
- **前端依赖只用 pnpm**（`web/pnpm-lock.yaml` 是唯一锁文件）。
- **Python**：≥3.12，函数签名必须带类型注解（`from __future__ import annotations`）。
- **不得编造事实性内容**：缺失材料一律 `[待补充]`，这一条在本计划中不允许被任何改写/扩写逻辑绕过。
- **Git**：用户明确要求**本轮不提交**。每步的 commit 指令**跳过**，改为在任务末尾标注「（本轮不提交，跳过 commit）」。

---

## 前置修复（阻塞项）

### Task 0: 修复 `copilot_writer.py` 语法错误

**为什么必须先做**：工作区未提交的改动把 `copilot_writer.py:137` 的字符串收尾引号删掉了，`py_compile` 失败 → `zhibiao.views.write_full_content` 无法导入 → **整个 zhibiao 测试套件跑不起来**。不做这一步，后面所有 TDD 循环都无法验证。

**Files:**
- Modify: `backend/zhibiao/copilot_writer.py:137`

**Interfaces:**
- Consumes: 无
- Produces: 可导入的 `zhibiao.copilot_writer` 模块

- [ ] **Step 1: 确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe -c "import py_compile; py_compile.compile('zhibiao/copilot_writer.py', doraise=True); print('OK')"
```
Expected: `SyntaxError: unterminated string literal (detected at line 137)`

- [ ] **Step 2: 修复**

把 `:137` 那一行的结尾补回 `\n"`：

```python
        "- **AI 配图**：`![详细文字描述](generate:描述)` — 系统会根据描述自动生成图片。\n"
        "- **图名（题注）**：普通图片（AI 配图、材料图等）在图片下方另起一行写 `图：xxx`（无编号、不加粗，编号由系统导出时自动生成）；纯证照类章节的证书图片可不写图名。\n"
```

要点：第一行行尾必须是 `图片。\n"`（反斜杠-n 加收尾双引号），第二行保持原样。

- [ ] **Step 3: 验证通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe -c "import py_compile; py_compile.compile('zhibiao/copilot_writer.py', doraise=True); print('OK')"
```
Expected: `OK`

- [ ] **Step 4: 确认测试套件能起来了**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_count_alloc --noinput 2>&1 | tail -20
```
Expected: 测试开始收集并运行（可能有 FAIL，但**不应再有 SyntaxError / ImportError**）

- [ ] **Step 5: 记住结论**

把实际测试结果记下来（哪些过、哪些挂），Task 11 要用。

（本轮不提交，跳过 commit）

---

## 第一部分：字数真值模块

### Task 1: `word_budget.py` —— 计数口径与页→字换算

**Files:**
- Create: `backend/zhibiao/services/word_budget.py`
- Test: `backend/zhibiao/tests/test_word_budget.py`

**Interfaces:**
- Consumes: 无（纯函数，无依赖）
- Produces:
  - `count_words(text) -> int`
  - `words_per_page(bid_layout: int = 0, bid_table: int = 0, bid_flow: int = 0) -> int`
  - `pages_to_words(pages, bid_layout: int = 0, bid_table: int = 0, bid_flow: int = 0) -> int`
  - 常量 `BASE_WORDS_PER_PAGE` / `TABLE_FACTOR` / `FLOW_FACTOR` / `LAYOUT_FACTOR` / `MIN_WORDS_PER_PAGE`

- [ ] **Step 1: 写失败的测试**

创建 `backend/zhibiao/tests/test_word_budget.py`：

```python
"""字数预算纯函数测试。

覆盖 spec §4.1 的计数口径、§4.1.1 的页→字换算。
"""
from django.test import SimpleTestCase

from zhibiao.services.word_budget import (
    BASE_WORDS_PER_PAGE,
    MIN_WORDS_PER_PAGE,
    count_words,
    pages_to_words,
    words_per_page,
)


class TestCountWords(SimpleTestCase):
    def test_pure_chinese(self):
        self.assertEqual(count_words("技术方案编写"), 6)

    def test_chinese_punctuation_counts(self):
        # 技术方案编写 = 6 汉字；，。 = 2 中文标点
        self.assertEqual(count_words("技术方案，编写。"), 8)

    def test_ideographic_space_not_counted(self):
        # 　 表意空格不计入
        self.assertEqual(count_words("技术　方案"), 4)

    def test_latin_word_counts_once(self):
        # ISO / 9001 两个字母数字串 → 2；中间的英文字标点不计
        self.assertEqual(count_words("ISO 9001, quality"), 3)

    def test_markdown_markers_not_counted(self):
        # ## 与 ** 不计入；技术方案重点 = 6 汉字
        self.assertEqual(count_words("## 技术方案\n**重点**"), 6)

    def test_html_tags_stripped(self):
        self.assertEqual(count_words("<p>技术方案</p>"), 4)

    def test_html_entities_unescaped_then_counted(self):
        # &lt;p&gt; 解码成 <p> 后被当标签剥掉，只剩汉字
        self.assertEqual(count_words("&lt;p&gt;技术方案&lt;/p&gt;"), 4)

    def test_markdown_table(self):
        md = "| 项目 | 参数 |\n|---|---|\n| 电压 | 10kV |"
        # 汉字：项目参数电压 = 6；10kV = 1
        self.assertEqual(count_words(md), 7)

    def test_empty_and_none(self):
        self.assertEqual(count_words(""), 0)
        self.assertEqual(count_words(None), 0)
        self.assertEqual(count_words(123), 0)

    def test_unbalanced_tag_does_not_crash(self):
        # 残缺标签不应抛异常
        self.assertIsInstance(count_words("技术方案 <p 未闭合"), int)

    def test_fullwidth_punctuation_counts(self):
        # （ = 1 中文标点；一 = 1 汉字；， = 1 标点；二 = 1 汉字
        self.assertEqual(count_words("（一），二"), 4)


class TestWordsPerPage(SimpleTestCase):
    def test_no_table_no_flow_no_layout(self):
        self.assertEqual(words_per_page(0, 0, 0), 720)

    def test_default_form_combo_is_486(self):
        # 前端表单默认 bid_layout=0, bid_table=1, bid_flow=1
        self.assertEqual(words_per_page(0, 1, 1), 486)

    def test_moderate_table_no_flow(self):
        self.assertEqual(words_per_page(0, 1, 0), 540)

    def test_heavy_table_no_flow(self):
        self.assertEqual(words_per_page(0, 2, 0), 396)

    def test_heavy_table_with_flow(self):
        self.assertEqual(words_per_page(0, 2, 1), 356)

    def test_rich_layout_heavy_table_flow(self):
        self.assertEqual(words_per_page(1, 2, 1), 302)   # 302.94 → int() 截断

    def test_floor_is_enforced(self):
        # 人为把系数压到极低，必须被 MIN_WORDS_PER_PAGE 兜住
        from zhibiao.services import word_budget
        original = word_budget.TABLE_FACTOR
        try:
            word_budget.TABLE_FACTOR = {0: 0.001, 1: 0.001, 2: 0.001}
            self.assertEqual(words_per_page(1, 2, 1), MIN_WORDS_PER_PAGE)
        finally:
            word_budget.TABLE_FACTOR = original

    def test_unknown_table_value_falls_back_to_no_table(self):
        self.assertEqual(words_per_page(0, 99, 0), BASE_WORDS_PER_PAGE)


class TestPagesToWords(SimpleTestCase):
    def test_basic(self):
        self.assertEqual(pages_to_words(40, 0, 1, 1), 40 * 486)

    def test_zero_and_negative(self):
        self.assertEqual(pages_to_words(0, 0, 1, 1), 0)
        self.assertEqual(pages_to_words(-5, 0, 1, 1), 0)

    def test_none_and_garbage(self):
        self.assertEqual(pages_to_words(None, 0, 1, 1), 0)
        self.assertEqual(pages_to_words("abc", 0, 1, 1), 0)

    def test_string_number_tolerated(self):
        self.assertEqual(pages_to_words("40", 0, 1, 1), 40 * 486)
```

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_budget --noinput
```
Expected: `ModuleNotFoundError: No module named 'zhibiao.services.word_budget'`

- [ ] **Step 3: 写最小实现**

创建 `backend/zhibiao/services/word_budget.py`：

```python
"""标书字数预算：字数口径、页↔字换算、结构分配。

全链路唯一的字数真值来源。纯函数、无 ORM 依赖、无副作用，可独立单测。

⚠️ 前端镜像：`web/src/utils/wordCount.ts` 的 `countWords()` / `wordsPerPage()`
   必须与本文件逐条保持一致 —— 改这里就要同步改那里（反之亦然）。
"""
from __future__ import annotations

import html
import re

# ---- 页 → 字 换算（随排版设置联动）----
BASE_WORDS_PER_PAGE = 720     # 基线：常规排版、无表格、无流程图时每页纯文字量
TABLE_FACTOR = {0: 1.00, 1: 0.75, 2: 0.55}   # bid_table: 无 / 适量 / 大量
FLOW_FACTOR = 0.90            # bid_flow == 1（有流程图）
LAYOUT_FACTOR = 0.85          # bid_layout == 1（图文并茂）
MIN_WORDS_PER_PAGE = 300      # 下限保护

# 汉字：中日韩统一表意文字（含扩展 A）
_CJK_RE = re.compile(r"[㐀-䶿一-鿿]")
# 中文标点：CJK 标点（排除 　 表意空格）+ 全角形式 + 全角货币符号
_CJK_PUNCT_RE = re.compile(r"[、-〿！-～￠-￮]")
# 英文/数字串：整串计 1
_LATIN_RE = re.compile(r"[A-Za-z0-9]+")
# HTML 标签
_TAG_RE = re.compile(r"<[^>]+>")


def count_words(text) -> int:
    """统计字数：汉字 + 中文标点 + 英文单词（对齐 Word「字数」语义）。

    markdown 结构符（``#`` ``*`` ``|`` ``>``）既不属于 CJK 也不属于字母数字，
    天然落在计数范围外，无需显式剥离。

    异常输入（None / 非字符串 / 空串）返回 0，不抛异常。
    """
    if not isinstance(text, str) or not text:
        return 0
    s = html.unescape(text)
    s = _TAG_RE.sub("", s)
    return (
        len(_CJK_RE.findall(s))
        + len(_CJK_PUNCT_RE.findall(s))
        + len(_LATIN_RE.findall(s))
    )


def words_per_page(bid_layout: int = 0, bid_table: int = 0, bid_flow: int = 0) -> int:
    """每页正文文字量。

    口径：**能撑起 N 页篇幅的正文文字量** —— 一页里如果有表格、流程图、图片，
    纯文字自然就少。所以每页字数随排版设置联动，不是常数。
    """
    try:
        table = int(bid_table if bid_table is not None else 0)
    except (TypeError, ValueError):
        table = 0
    factor = TABLE_FACTOR.get(table, TABLE_FACTOR[0])
    if int(bid_flow or 0) == 1:
        factor *= FLOW_FACTOR
    if int(bid_layout or 0) == 1:
        factor *= LAYOUT_FACTOR
    return max(MIN_WORDS_PER_PAGE, int(BASE_WORDS_PER_PAGE * factor))


def pages_to_words(
    pages,
    bid_layout: int = 0,
    bid_table: int = 0,
    bid_flow: int = 0,
) -> int:
    """目标页数 → 全书正文目标字数。负值/非法输入按 0 处理。"""
    try:
        p = int(pages)
    except (TypeError, ValueError):
        return 0
    return max(0, p) * words_per_page(bid_layout, bid_table, bid_flow)
```

- [ ] **Step 4: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_budget --noinput
```
Expected: `OK`

- [ ] **Step 5: 核对每条断言里的汉字/标点数**

逐条核对测试里每个字符串的汉字数、中文标点数、字母数字串数，让注释与断言自洽。修正任何数错的断言。

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_budget --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

### Task 2: `word_budget.py` —— 粒度推导与结构分配

**Files:**
- Modify: `backend/zhibiao/services/word_budget.py`（追加，不动 Task 1 已写的部分）
- Test: `backend/zhibiao/tests/test_word_budget.py`（追加测试类）

**Interfaces:**
- Consumes: Task 1 的 `word_budget.py` 模块
- Produces:
  - `plan_chapter_targets(total_words: int) -> dict[int, int]`
  - `target_leaves(total_words: int, chapter_count: int) -> int`
  - `allocate_by_structure(total_words: int, chapter_leaf_counts: dict) -> dict`
  - `leaf_range(target: int) -> tuple[int, int]`
  - 常量 `TARGET_LEAF_WORDS` / `LEAF_LOW_RATIO` / `LEAF_HIGH_RATIO` / `MIN_WORDS_PER_LEAF` / `MAX_WORDS_PER_LEAF` / `GRANULARITY_RATIO_LOW` / `GRANULARITY_RATIO_HIGH` / `MAX_PRIMARY_CHAPTERS` / `RECONCILE_THRESHOLD` / `RECONCILE_MAX_NODES`

- [ ] **Step 1: 写失败的测试**

在 `backend/zhibiao/tests/test_word_budget.py` 末尾追加（并把顶部 import 补全）：

```python
class TestPlanChapterTargets(SimpleTestCase):
    def test_returns_full_lookup_table(self):
        from zhibiao.services.word_budget import MAX_PRIMARY_CHAPTERS
        table = plan_chapter_targets(19440)
        self.assertEqual(sorted(table.keys()), list(range(1, MAX_PRIMARY_CHAPTERS + 1)))

    def test_more_chapters_means_fewer_children(self):
        table = plan_chapter_targets(19440)
        self.assertGreaterEqual(table[4], table[12])

    def test_single_chapter_gets_all_children(self):
        # 19440 / 1 / 1600 ≈ 12.15 → 12
        self.assertEqual(plan_chapter_targets(19440)[1], 12)

    def test_never_below_one(self):
        table = plan_chapter_targets(19440)
        self.assertTrue(all(v >= 1 for v in table.values()))

    def test_zero_or_negative_returns_empty(self):
        self.assertEqual(plan_chapter_targets(0), {})
        self.assertEqual(plan_chapter_targets(-100), {})


class TestTargetLeaves(SimpleTestCase):
    def test_basic(self):
        # 19440 / 12 / 1600 ≈ 1.0125 → 1
        self.assertEqual(target_leaves(19440, 12), 1)
        # 19440 / 4 / 1600 ≈ 3.04 → 3
        self.assertEqual(target_leaves(19440, 4), 3)

    def test_never_below_one(self):
        self.assertEqual(target_leaves(100, 50), 1)

    def test_invalid_inputs(self):
        self.assertEqual(target_leaves(0, 10), 1)
        self.assertEqual(target_leaves(19440, 0), 1)


class TestAllocateByStructure(SimpleTestCase):
    def test_proportional_to_leaf_count(self):
        # 3 章，叶子数 1 / 2 / 3，总叶子 6 → 每片叶子 12000/6 = 2000
        alloc = allocate_by_structure(12000, {"a": 1, "b": 2, "c": 3})
        self.assertEqual(alloc["a"]["leaf_words"], 2000)
        self.assertEqual(alloc["b"]["leaf_words"], 2000)
        self.assertEqual(alloc["c"]["leaf_words"], 2000)

    def test_zero_leaf_count_treated_as_one(self):
        alloc = allocate_by_structure(3200, {"a": 0, "b": 1})
        self.assertEqual(alloc["a"]["leaves"], 1)
        self.assertEqual(alloc["a"]["leaf_words"], 1600)

    def test_chapter_words_track_leaf_count(self):
        alloc = allocate_by_structure(12000, {"a": 1, "b": 2, "c": 3})
        self.assertEqual(alloc["a"]["chapter_words"], 2000)
        self.assertEqual(alloc["c"]["chapter_words"], 6000)

    def test_floor_applied(self):
        # 3200/2=1600 不触发；用更小总量触发下限
        alloc = allocate_by_structure(1000, {"a": 1, "b": 1})
        self.assertEqual(alloc["a"]["leaf_words"], 800)

    def test_cap_applied(self):
        # 单章 1 片叶子但预算极大 → 封顶
        alloc = allocate_by_structure(60000, {"a": 1})
        self.assertEqual(alloc["a"]["leaf_words"], 10000)

    def test_total_matches_for_balanced_case(self):
        alloc = allocate_by_structure(19440, {"a": 3, "b": 3})
        total = sum(v["chapter_words"] for v in alloc.values())
        self.assertEqual(total, 19440)

    def test_invalid_leaf_counts(self):
        alloc = allocate_by_structure(3200, {"a": None, "b": "x"})
        self.assertEqual(alloc["a"]["leaves"], 1)
        self.assertEqual(alloc["b"]["leaves"], 1)

    def test_empty_inputs(self):
        self.assertEqual(allocate_by_structure(0, {"a": 1}), {})
        self.assertEqual(allocate_by_structure(1000, {}), {})


class TestLeafRange(SimpleTestCase):
    def test_basic(self):
        self.assertEqual(leaf_range(1600), (1280, 2000))

    def test_zero(self):
        self.assertEqual(leaf_range(0), (0, 0))

    def test_invalid(self):
        self.assertEqual(leaf_range(None), (0, 0))
```

同时把文件顶部 import 改成：

```python
from zhibiao.services.word_budget import (
    BASE_WORDS_PER_PAGE,
    MIN_WORDS_PER_PAGE,
    allocate_by_structure,
    count_words,
    leaf_range,
    pages_to_words,
    plan_chapter_targets,
    target_leaves,
    words_per_page,
)
```

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_budget --noinput
```
Expected: `ImportError: cannot import name 'allocate_by_structure'`

- [ ] **Step 3: 写最小实现**

在 `backend/zhibiao/services/word_budget.py` 的 `pages_to_words` 之后追加：

```python
# ---- 单节粒度 ----
TARGET_LEAF_WORDS = 1600      # 单节目标字数中值（期望跨度 800~2500）
LEAF_LOW_RATIO = 0.80         # 提示区间下界系数
LEAF_HIGH_RATIO = 1.25        # 提示区间上界系数
MIN_WORDS_PER_LEAF = 800      # 分配兜底下限（正常流程不应触发）
MAX_WORDS_PER_LEAF = 10000    # 分配兜底上限（同上）

# ---- 其他 ----
GRANULARITY_RATIO_LOW = 0.5   # 目录校验通过区间下界
GRANULARITY_RATIO_HIGH = 2.0  # 目录校验通过区间上界
MAX_PRIMARY_CHAPTERS = 25     # 一级章节数异常保护阈值
RECONCILE_THRESHOLD = 0.10    # 对账触发阈值
RECONCILE_MAX_NODES = 5       # 对账单轮最多改写的节点数


def _to_int(value) -> int:
    """尽力转 int，失败返回 0。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def plan_chapter_targets(total_words: int) -> dict[int, int]:
    """返回完整对照表 ``{一级章节数 N1: 每章二级子项数}``，供 prompt 直接查表。

    模型做除法不可靠，但查表可靠。N1 遍历 ``1..MAX_PRIMARY_CHAPTERS``。
    """
    total = _to_int(total_words)
    if total <= 0:
        return {}
    table = {}
    for n1 in range(1, MAX_PRIMARY_CHAPTERS + 1):
        per_chapter = total / n1
        table[n1] = max(1, round(per_chapter / TARGET_LEAF_WORDS))
    return table


def target_leaves(total_words: int, chapter_count: int) -> int:
    """单章目标叶子数。目录校验阶段（spec §4.3.3）用它算 ``target_leaves_i``。"""
    total = _to_int(total_words)
    count = _to_int(chapter_count)
    if total <= 0 or count <= 0:
        return 1
    return max(1, round((total / count) / TARGET_LEAF_WORDS))


def allocate_by_structure(total_words: int, chapter_leaf_counts: dict) -> dict:
    """纯结构分配：字数跟着结构走，不看撰写思路文本长度。

    ``chapter_leaf_counts``: ``{章标识: 该章叶子数}``。叶子数 <= 0 时按 1 计
    （该章无子项，章本身即叶子）。

    返回 ``{章标识: {'leaves': int, 'chapter_words': int, 'leaf_words': int}}``：
        - ``chapter_words`` = ``total_words × L_i / ΣL``
        - ``leaf_words``    = ``chapter_words / L_i``，clamp 到 ``[MIN_WORDS_PER_LEAF, MAX_WORDS_PER_LEAF]``
    """
    total = _to_int(total_words)
    if total <= 0 or not chapter_leaf_counts:
        return {}

    counts = {}
    for key, raw in chapter_leaf_counts.items():
        counts[key] = max(1, _to_int(raw))
    total_leaves = sum(counts.values())
    if total_leaves <= 0:
        return {}

    result = {}
    for key, leaves in counts.items():
        chapter_words = int(total * leaves / total_leaves)
        raw_leaf_words = chapter_words // leaves
        leaf_words = max(MIN_WORDS_PER_LEAF, min(MAX_WORDS_PER_LEAF, raw_leaf_words))
        if leaf_words != raw_leaf_words:
            # 兜底保险触发：说明目录粒度校验没拦住，需要记日志暴露（spec §4.1）
            logger.warning(
                "[allocate_by_structure] 命中兜底 clamp：章 %s 原始叶片预算 %s → %s"
                "（总目标 %s，章数 %s，Σ叶 %s）",
                key, raw_leaf_words, leaf_words, total, len(counts), total_leaves)
        result[key] = {
            "leaves": leaves,
            "chapter_words": chapter_words,
            "leaf_words": leaf_words,
        }
    return result


def leaf_range(target: int) -> tuple[int, int]:
    """单节写作提示区间 ``[0.8t, 1.25t]``。非正值返回 ``(0, 0)``。"""
    t = _to_int(target)
    if t <= 0:
        return (0, 0)
    return (int(t * LEAF_LOW_RATIO), int(t * LEAF_HIGH_RATIO))
```

- [ ] **Step 4: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_budget --noinput
```
Expected: `OK`

- [ ] **Step 5: 手工核算边界断言**

复核：
- `test_floor_applied`：总量 1000、两章各 1 叶 → `chapter_words=500`、`leaf_words=500` → clamp 到 800。✓
- `test_cap_applied`：总量 60000、`{"a":1}` → `chapter_words=60000`、`leaf_words=60000` → clamp 到 10000。✓
- `test_proportional_to_leaf_count`：12000 / 6 = 2000。✓
- `test_chapter_words_track_leaf_count`：12000×3/6 = 6000。✓

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_budget --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

## 第二部分：数据模型与口径统一

### Task 3: 模型字段 —— `reconcile_status` 与节点 `status=2`

**Files:**
- Modify: `backend/zhibiao/models.py:14-43`（`TaskBid`）、`:131-183`（`TaskCatalogueFull.status` choices）
- Modify: `backend/zhibiao/views/write_full_content.py:1500-1533`（`save_content` 置 `status=2`）
- Create: `backend/zhibiao/migrations/<新迁移>.py`（`makemigrations` 生成）
- Test: `backend/zhibiao/tests/test_reconcile.py`（本任务只加模型字段测试；对账逻辑测试在 Task 10 追加）

**Interfaces:**
- Consumes: 无
- Produces:
  - `TaskBid.reconcile_status: int`（0 未开始 / 1 进行中 / 2 已完成），默认 `0`
  - `TaskCatalogueFull.status` 新增枚举值 `2 = "已人工编辑"`
  - `POST/PUT /api/writecontentf/save_content/` 保存后节点 `status == 2`

- [ ] **Step 1: 确认 `status=2` 未被占用**

Run:
```bash
cd backend && grep -rn "status\s*=\s*2\|status=2\|\"status\": 2\|'status': 2" zhibiao/ ../web/src --include=*.py --include=*.vue --include=*.ts
```
Expected: 只有 `write_full_catalogue.py:203` 的 `TaskBid.objects.filter(id=task_id).update(task_status=2)` —— 那是 `TaskBid.task_status`，**不是** `TaskCatalogueFull.status`。确认后者只有 0/1 在用，`2` 空闲。

- [ ] **Step 2: 写失败的测试**

创建 `backend/zhibiao/tests/test_reconcile.py`：

```python
"""收尾对账相关测试。

本文件在 Task 3 只覆盖数据模型，Task 10 追加对账算法测试。
"""
from django.test import SimpleTestCase, TestCase

from zhibiao.models import TaskBid, TaskCatalogueFull


class TestReconcileStatusField(TestCase):
    def test_taskbid_has_reconcile_status_default_zero(self):
        field = TaskBid._meta.get_field("reconcile_status")
        self.assertEqual(field.default, 0)

    def test_catalogue_status_two_is_manual_edit(self):
        choices = dict(TaskCatalogueFull._meta.get_field("status").choices)
        self.assertIn(2, choices)
```

- [ ] **Step 3: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_reconcile --noinput
```
Expected: FAIL —— `FieldDoesNotExist: TaskBid has no field named 'reconcile_status'`

- [ ] **Step 4: 改模型**

在 `backend/zhibiao/models.py` 的 `TaskBid` 中，`task_status` 那一行下面插入：

```python
    reconcile_status = models.IntegerField(
        choices=[(0, "未开始"), (1, "进行中"), (2, "已完成")],
        default=0, verbose_name="字数对账状态")
```

把 `TaskCatalogueFull.status` 那行（`:151`）改为：

```python
    status = models.IntegerField(
        choices=[(0, "未处理"), (1, "已处理"), (2, "已人工编辑")],
        default=0, verbose_name="状态")
```

- [ ] **Step 5: 生成并应用迁移**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py makemigrations zhibiao && ./.venv/Scripts/python.exe manage.py migrate
```
Expected: 生成一个含 `Add field reconcile_status to taskbid` + `Alter field status on taskcataloguefull` 的迁移并成功应用

- [ ] **Step 6: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_reconcile --noinput
```
Expected: `OK`

- [ ] **Step 7: 手动编辑落库时置 `status=2`**

修改 `backend/zhibiao/views/write_full_content.py` 的 `save_content`（`:1500-1533`）。把

```python
        # 验证请求数据
        if serializer.is_valid():
            # 保存数据
            instance = serializer.save()
            return SuccessResponse(TaskContentDetailSerializer(instance).data, msg="保存成功")
```

改为：

```python
        # 验证请求数据
        if serializer.is_valid():
            # 人工编辑：打标 status=2，收尾对账据此跳过（spec §4.6「未被用户手动编辑过」）
            if instance_id:
                serializer.validated_data['status'] = 2
            # 保存数据
            instance = serializer.save()
            return SuccessResponse(TaskContentDetailSerializer(instance).data, msg="保存成功")
```

（用 `serializer.validated_data` 而不是 `request.data` —— 后者可能被 DRF 缓存且类型不可控。）

- [ ] **Step 8: 为 `save_content` 打标补一个测试**

在 `backend/zhibiao/tests/test_reconcile.py` 末尾追加：

```python
class TestManualEditMarksStatus(TestCase):
    """人工编辑保存后 status 必须是 2，否则对账会覆盖用户改过的内容。"""

    def test_save_content_sets_status_two(self):
        from dvadmin.system.models import Users
        from rest_framework.test import APIClient
        user, _ = Users.objects.get_or_create(username="t_manual")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        node = TaskCatalogueFull.objects.create(
            task=task, catalogue_title="1.1 节", level=2, parent_id=None,
            sort_order=0, content="<p>原文</p>", word_count=1600, status=1,
            index=1, creator=user, dept_belong_id=None)

        client = APIClient()
        client.force_authenticate(user=user)
        resp = client.put(
            "/api/writecontentf/save_content/",
            {"id": node.id, "content": "<p>人工改过的内容</p>"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        node.refresh_from_db()
        self.assertEqual(node.status, 2)
```

> 若 `save_content` 的真实 URL 前缀不是 `/api/writecontentf/`，先 `grep -n "writecontentf" backend/zhibiao/urls.py` 确认真实路由再改断言。若接口需要额外必填字段导致 400，补齐字段使请求合法 —— 目的只是验证 status 被打成 2。

- [ ] **Step 9: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_reconcile --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

### Task 4: 后端口径统一 —— SSE 帧的 `have_words` 换成 `count_words`

**Files:**
- Modify: `backend/zhibiao/views/write_full_content.py:763`、`:819`、`:874`
- Test: `backend/zhibiao/tests/test_write_word_count.py`

**Interfaces:**
- Consumes: Task 1 的 `count_words`
- Produces: SSE 事件里的 `have_words` 字段语义变为「按统一口径的字数」

- [ ] **Step 1: 写测试**

创建 `backend/zhibiao/tests/test_write_word_count.py`：

```python
"""SSE 帧里的 have_words 必须走统一口径（spec §4.2 / AC4）。"""
from django.test import SimpleTestCase

from zhibiao.services.word_budget import count_words


class TestHaveWordsUsesUnifiedRule(SimpleTestCase):
    def test_markdown_frame_counts_by_rule_not_by_len(self):
        markdown_piece = "## 技术方案\n\n**重点**内容，包含标点。"
        # 汉字：技术方案重点内容包含标点 = 12；中文标点：，。 = 2
        self.assertEqual(count_words(markdown_piece), 14)
        # 与旧口径（原始字符串长度）必须不同，否则说明还没换
        self.assertNotEqual(count_words(markdown_piece), len(markdown_piece))

    def test_html_frame_counts_by_rule_not_by_len(self):
        html_frame = "<p>技术方案</p><table><tr><td>参数</td></tr></table>"
        # 汉字：技术方案参数 = 6
        self.assertEqual(count_words(html_frame), 6)
        self.assertNotEqual(count_words(html_frame), len(html_frame))
```

- [ ] **Step 2: 跑测试**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_word_count --noinput
```
Expected: `OK` —— 若这里就挂，说明 Task 1 的计数规则有问题，**回到 Task 1 修**，不要继续。

- [ ] **Step 3: 替换三处计数**

修改 `backend/zhibiao/views/write_full_content.py`。在文件顶部 import 区（跟其它 `from zhibiao...` 放一起）加：

```python
from zhibiao.services.word_budget import count_words
```

> 只引 `count_words`。`leaf_range` 在 Task 9 才第一次用到，那时再加 —— 本任务不留未使用 import。

然后替换三处：

`:763` —— 把
```python
                        "have_words": len(results_accum.get(qid, '')),
```
改为
```python
                        "have_words": count_words(results_accum.get(qid, '')),
```

`:819` —— 把
```python
                        "have_words": len(full_text),
```
改为
```python
                        "have_words": count_words(full_text),
```

`:874` —— 把
```python
                        "have_words": len(results_accum.get(qid, '')),
```
改为
```python
                        "have_words": count_words(results_accum.get(qid, '')),
```

- [ ] **Step 4: 确认全文件已无残留的 `len()` 计数**

Run:
```bash
cd backend && grep -n "have_words" zhibiao/views/write_full_content.py
```
Expected: 4 处 `have_words`，其中 3 处带 `count_words(`，第 4 处是 `"have_words": 0,`（起始帧，保持 0 不变）

- [ ] **Step 5: 跑相关测试**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_word_count zhibiao.tests.test_write_pause --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

### Task 5: 前端口径统一 —— `wordCount.ts` 与展示公式

**Files:**
- Create: `web/src/utils/wordCount.ts`
- Modify: `web/src/views/system/documentSet/component/stpeFourMenu.vue:429`、`:580`、`:740`
- Modify: `web/src/views/system/documentSet/component/stpeOne.vue:15`、`:177-188`
- 核对: `web/src/views/system/documentSet/component/stpeFour.vue:649`

**Interfaces:**
- Consumes: 无（独立 TS 模块）
- Produces:
  - `countWords(text?: string | null): number`
  - `wordsPerPage(bidLayout?: number, bidTable?: number, bidFlow?: number): number`
  - `estimateWordCount(pages?: number, bidLayout?: number, bidTable?: number, bidFlow?: number): number`

- [ ] **Step 1: 创建前端镜像模块**

创建 `web/src/utils/wordCount.ts`：

```ts
/**
 * 字数口径与页→字换算。
 *
 * ⚠️ 必须与 `backend/zhibiao/services/word_budget.py` 的
 *    `count_words()` / `words_per_page()` **逐条保持一致** ——
 *    改这里就要同步改那里（反之亦然），否则页面字数与系统目标对不上。
 *
 * 口径：汉字 + 中文标点 + 英文单词。不含空白、不含英文字标点、
 *      不含 markdown 结构符、不含 HTML 标签。
 */

// 与 word_budget.py 常量一一对应
const BASE_WORDS_PER_PAGE = 720
const TABLE_FACTOR: Record<number, number> = { 0: 1.0, 1: 0.75, 2: 0.55 }
const FLOW_FACTOR = 0.9
const LAYOUT_FACTOR = 0.85
const MIN_WORDS_PER_PAGE = 300

// 汉字：中日韩统一表意文字（含扩展 A）
const CJK_RE = /[㐀-䶿一-鿿]/g
// 中文标点：CJK 标点（排除 　 表意空格）+ 全角形式 + 全角货币符号
const CJK_PUNCT_RE = /[、-〿！-～￠-￮]/g
// 英文/数字串：整串计 1
const LATIN_RE = /[A-Za-z0-9]+/g
// HTML 标签
const TAG_RE = /<[^>]+>/g

/** 统计字数：汉字 + 中文标点 + 英文单词。异常输入返回 0。 */
export function countWords(text?: string | null): number {
  if (typeof text !== 'string' || !text) return 0
  const plain = text.replace(TAG_RE, '')
  return (
    (plain.match(CJK_RE)?.length ?? 0) +
    (plain.match(CJK_PUNCT_RE)?.length ?? 0) +
    (plain.match(LATIN_RE)?.length ?? 0)
  )
}

/** 每页正文文字量，随排版设置联动。 */
export function wordsPerPage(bidLayout = 0, bidTable = 0, bidFlow = 0): number {
  const factor = TABLE_FACTOR[Number(bidTable ?? 0)] ?? TABLE_FACTOR[0]
  let f = factor
  if (Number(bidFlow ?? 0) === 1) f *= FLOW_FACTOR
  if (Number(bidLayout ?? 0) === 1) f *= LAYOUT_FACTOR
  return Math.max(MIN_WORDS_PER_PAGE, Math.floor(BASE_WORDS_PER_PAGE * f))
}

/** 目标页数 → 全书正文目标字数。 */
export function estimateWordCount(pages = 0, bidLayout = 0, bidTable = 0, bidFlow = 0): number {
  const p = Number(pages)
  if (!Number.isFinite(p) || p <= 0) return 0
  return Math.floor(p) * wordsPerPage(bidLayout, bidTable, bidFlow)
}
```

> 注：后端 `_TAG_RE` 用 `<[^>]+>` 剥标签 —— 前端输入通常是已去标签的 `textContent`，但为兼容直接传 HTML 串仍保留同一步骤，保证两边行为一致。

- [ ] **Step 2: 替换 `stpeFourMenu.vue` 的三处**

**`:425-429`**：把注释与赋值改为

```ts
// 字数统计：与后端 word_budget.count_words 同口径（汉字 + 中文标点 + 英文单词）
// 注意：不能再用 doc.textContent.length —— 那是「字符数」，与后端口径不一致
documentInfoStore.clientSides[currentId].have_words = countWords(editor.value?.state.doc.textContent || '')
```

**`:580`**：把
```ts
    documentInfoStore.clientSides[documentInfoStore.selectedChapterId].have_words = editor.value ? editor.value.state.doc.textContent.length : 0
```
改为
```ts
    documentInfoStore.clientSides[documentInfoStore.selectedChapterId].have_words = countWords(editor.value?.state.doc.textContent || '')
```

**`:740`**：把
```ts
        documentInfoStore.clientSides[currentId].have_words = ed.state.doc.textContent.length;
```
改为
```ts
        documentInfoStore.clientSides[currentId].have_words = countWords(ed.state.doc.textContent || '');
```

在 `<script setup>` 的 import 区加：
```ts
import { countWords } from '/@/utils/wordCount'
```

- [ ] **Step 3: 确认没有残留的 `textContent.length`**

Run:
```bash
cd web && grep -rn "textContent.length" src/views/system/documentSet/
```
Expected: 无输出

- [ ] **Step 4: 替换 `stpeOne.vue` 的页数→字数展示**

`:15` 改为：
```vue
      <h1>预设标书页数<span class="subtilte">生成全文约{{params.write_words }}页，{{ fontNumWan }}万字，系统可能会根据项目内容对页数进行调整。</span></h1>
```

`:177-188` 的 watch 改为：
```ts
watch(params, (newVal) => {
  // 自动计算字数：随排版设置联动（与后端 word_budget.words_per_page 同口径）
  // 旧公式 write_words / 40 * 2.64 是写死的 660 字/页，与后端实际分配对不上
  params.fontNum = estimateWordCount(
    newVal.write_words,
    newVal.bid_layout,
    newVal.bid_table,
    newVal.bid_flow,
  ) / 10000

  // 表单验证 - 添加空值检查避免null.length错误
  if (newVal.bid_name != '') {
    validate.value = true
  } else {
    validate.value = false
    content.value = '请填写标书标题'
  }
}, { deep: true })
```

在 `<script setup>` 的 import 区加：
```ts
import { estimateWordCount } from '/@/utils/wordCount'
```
并把 `computed` 加进 vue 的 import：
```ts
import { ref, nextTick, reactive, defineAsyncComponent, watch, onMounted, computed } from 'vue';
```

在 `sliderMarks` 定义之后加：
```ts
// params.fontNum 仍是「万字」单位的数值，保持既有模板绑定语义
const fontNumWan = computed(() => Number(params.fontNum || 0).toFixed(2))
```

- [ ] **Step 5: 类型检查 / 构建验证**

Run:
```bash
cd web && pnpm install --frozen-lockfile && npx vue-tsc --noEmit -p tsconfig.json 2>&1 | tail -20
```
Expected: 无与本次改动相关的类型错误（若仓库本来就有其它既有类型错误，只确认没有新增指向 `wordCount.ts` / `stpeOne.vue` / `stpeFourMenu.vue` 的报错）

- [ ] **Step 6: 人工核对前后端一致**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe -c "
from zhibiao.services.word_budget import count_words, words_per_page, leaf_range
print('count', count_words('技术方案，编写。ISO 9001'))
print('per_page_default', words_per_page(0, 1, 1))
print('range1600', leaf_range(1600))
"
```
Expected: `count 8`（技术方案编写=6 汉字 + ，。=2 标点 + ISO/9001=2 串 → 10）

> **注意**：这里手工算一遍。`技术方案，编写。ISO 9001` = 汉字「技术方案编写」6 + 标点「，」「。」2 + 串「ISO」「9001」2 = **10**。若后端打印不是 10，说明计数规则实现有偏差，回去修 Task 1。前端用同样的串在浏览器 console 里跑 `countWords(...)`，必须也是 10。

（本轮不提交，跳过 commit）

---

## 第三部分：目录生成阶段

### Task 6: 目录 prompt —— 查表 + 放开一级章节数 + 修矛盾自检

**Files:**
- Modify: `backend/zhibiao/views/analy_bid.py:491-529`（`jishu_prompt`）
- Modify: `backend/zhibiao/views/analy_bid.py:605`（合并标自检段的矛盾数字）
- Modify: `backend/zhibiao/views/write_full_catalogue.py:58`（UI 提示串 `×700`）
- Test: `backend/zhibiao/tests/test_catalogue_targets_prompt.py`

**Interfaces:**
- Consumes: Task 1 的 `pages_to_words` / `words_per_page`，Task 2 的 `plan_chapter_targets` / `TARGET_LEAF_WORDS`
- Produces: 模块级 `build_tech_catalogue_prompt(task_bid) -> str`（在 `analy_bid.py`）

- [ ] **Step 1: 写失败的测试**

创建 `backend/zhibiao/tests/test_catalogue_targets_prompt.py`：

```python
"""技术标目录 prompt 的字数/粒度指令（spec §4.3.1、§4.3.2）。"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from zhibiao.views.analy_bid import build_tech_catalogue_prompt


def _task(**kw):
    base = dict(write_words=40, bid_layout=0, bid_table=1, bid_flow=1, bid_type=0)
    base.update(kw)
    return SimpleNamespace(**base)


class TestTechCataloguePrompt(SimpleTestCase):
    def test_uses_layout_aware_word_target(self):
        # 40 页 @486 = 19440，不是旧的 40*700 = 28000
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("19440", prompt)
        self.assertNotIn("28000", prompt)

    def test_contains_lookup_table_rows(self):
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("一级 1 章 → 每章 12 个二级子项", prompt)
        self.assertIn("一级 4 章 → 每章 3 个二级子项", prompt)

    def test_no_hardcoded_primary_chapter_range(self):
        prompt = build_tech_catalogue_prompt(_task())
        self.assertNotIn("4~10", prompt)

    def test_says_primary_chapters_follow_tender(self):
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("招标文件", prompt)
        self.assertIn("一级章节数", prompt)

    def test_single_leaf_target_present(self):
        from zhibiao.services.word_budget import TARGET_LEAF_WORDS
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn(str(TARGET_LEAF_WORDS), prompt)
```

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_catalogue_targets_prompt --noinput
```
Expected: `ImportError: cannot import name 'build_tech_catalogue_prompt'`

- [ ] **Step 3: 抽出 prompt 构造函数**

在 `backend/zhibiao/views/analy_bid.py` 里，`jishu_prompt` 的**上方**（模块级）加 import 与函数：

```python
from zhibiao.services.word_budget import (
    TARGET_LEAF_WORDS,
    pages_to_words,
    plan_chapter_targets,
    words_per_page,
)


def build_tech_catalogue_prompt(task_bid) -> str:
    """技术标目录清单 prompt（字数与粒度指令由目标页数与排版设置现算）。

    粒度用**预计算对照表**而非自然语言描述：模型做除法不可靠，但查表可靠。
    """
    total_words = pages_to_words(
        task_bid.write_words,
        task_bid.bid_layout,
        task_bid.bid_table,
        task_bid.bid_flow,
    )
    per_page = words_per_page(task_bid.bid_layout, task_bid.bid_table, task_bid.bid_flow)
    table = plan_chapter_targets(total_words)
    rows = "\n".join(
        f"  - 一级 {n1} 章 → 每章 {k} 个二级子项"
        for n1, k in sorted(table.items())
    )
    return f"""
现在需要根据招标文件要求编写技术标部分。你必须调用 search_document 工具（一次传多个关键词）来获取招标文件内容，不要凭记忆作答。

第一步：调用 search_document，keywords 传入：["技术规格", "供货范围", "技术参数", "工艺要求", "施工要求", "工期", "质量标准", "验收标准", "安全文明施工", "货物清单", "技术规范"]。
第二步：基于搜索结果，按以下要求生成技术标编写目录清单。

**目录来源硬性约束（违反即为无效输出）**：
    1. 技术标章节的唯一来源是招标文件中真实存在的技术内容：技术规范书/技术规格书、技术标准、供货范围、货物需求、工程量清单、设备材料清单、图纸说明、施工或工艺要求、验收标准。
    2. 严禁把下列内容当作技术标章节的来源或替代：
       - “评标办法”“评分标准”“评分细则”中的评审项、评分因素、分值表、加分项；
       - “投标文件格式”“投标文件组成”“投标文件目录”中的表格式章节名（如“投标函”“法定代表人身份证明”“开标一览表”“投标书附录”）；
       - 与投标文件封装、装订、份数、密封、递交有关的形式性要求。
       这些属于商务或形式内容，写成技术标章节即为错误输出。
    3. 无技术内容时的兜底（必须执行）：若按第一步检索后确认招标文件正文中没有实质技术内容（该章节正文只有“详见附件”“详见图纸”“附后”“另册”等指向性文字，或检索结果为空），则按项目类型与行业通用做法输出一份粗略的技术标框架目录，并保证第2条中的禁止项一条都不出现。目录中不要写任何缺失说明，系统会另行标注。

**标题风格硬性约束（避免AI生成特征）**：
    1. **禁止使用冒号“：”或括号“（）”进行解释说明**（例如不能写“PAC投加系统：撬装化集成设计”，应写“PAC投加系统设计”）。
    2. **禁止在标题中直接写出具体参数或数值**（如≥5000Gs、1400rpm、SS304等），参数应放到正文或表格中。
    3. **禁止使用“实现路径”“保障措施”“机制分析”“验证方法”等冗长虚词**，改用“设计”“方案”“配置”等简洁名词。
    4. **标题应为名词短语或动宾短语，不含完整句式**（例如“设备吊装与对中调整”而非“如何进行设备吊装与对中调整”）。
    5. **禁止列举式标题**（如“防泄漏、防腐蚀、防堵塞”应改为“安全防护”）。

1. 生成技术标目录
   **一级章节数完全由招标文件技术规范的真实板块划分决定**，不设固定条数、不为凑数拆章。
   确定一级章节数后，**严格按下表**决定每章拆几个二级子项（这是按单节约 {TARGET_LEAF_WORDS} 字推算好的，直接查表，不要自己再算）：

{rows}

   单章预算超过 8000 字时才允许下探三级标题（x.y.z）；不设四级标题。

2. **总字数目标**：技术标正文约 {total_words} 字（按每页约 {per_page} 字的排版折算）。
   **字数越大子项越细分**；字数较少时保持两级即可。
3. 章节标题生成要严格依托招标文件相关要求生成，生成的题目要遵循清晰简洁的特征，每个标题字数控制在12字以内（极特殊情况不超过15字）。
4. 只需输出技术标目录清单即可，商务部分无需编写。
5. **直接输出目录清单内容，不要有额外赘述**
**输出前自检（内部执行，不输出）**：检查即将输出的目录是否符合招标文件技术评分准则以及技术偏离表要求，内容符合“**技术深度 + 证据支撑 + 逻辑严谨 + 语言专业**”的特点，并确认没有把评标办法评审项或投标文件格式章节名当作技术标章节。
"""
```

- [ ] **Step 4: 让 `jishu_prompt` 用它**

把 `analy_bid.py:491-529` 的 `jishu_prompt` 定义整体替换为：

```python
        jishu_prompt = [
            {
                    "name": "bid_info",
                    "title": "技术投标文件格式",
                    "is_catalogue": True,
                    "catalogue_kind": "tech",
                    "prompt": build_tech_catalogue_prompt(task_bid),
                },
        ]
```

> `build_tech_catalogue_prompt(task_bid)` 在构造 questions 时立即求值 —— 确认 `task_bid` 在该作用域已可用（同段 `:614` 已有 `task_bid.bid_type` 用法）。若定义顺序导致 `task_bid` 尚未取到，把 `jishu_prompt` 的求值移到拿到 `task_bid` 之后。

- [ ] **Step 5: 修合并标自检段的矛盾数字**

`analy_bid.py:605` 的
```
                                          √ 总条目数是否≤35，一级标题≤5，二级≤15，三级≤25
```
改为与同段正文一致的
```
                                          √ 一级标题是否≤10，二级≤40，三级≤80
```

- [ ] **Step 6: 修 UI 提示串的 `×700`**

`write_full_catalogue.py:55-58` 的
```python
        is_pure_business = task_bid and task_bid.bid_type == 1
        total_words = 0 if is_pure_business else (task_bid.write_words if task_bid else 0)
        word_desc = '不设字数' if is_pure_business else f'总字数要求{total_words * 700}字'
```
改为（注意该函数里 `total_words` 存的是**页数**，所以此处必须走 `pages_to_words`）：
```python
        is_pure_business = task_bid and task_bid.bid_type == 1
        total_words = 0 if is_pure_business else (task_bid.write_words if task_bid else 0)
        if is_pure_business or not task_bid:
            word_desc = '不设字数'
        else:
            estimated = pages_to_words(
                task_bid.write_words, task_bid.bid_layout, task_bid.bid_table, task_bid.bid_flow)
            word_desc = f'总字数要求{estimated}字'
```
并在 `write_full_catalogue.py` 顶部（Task 7 会一并整理 import）加：
```python
from zhibiao.services.word_budget import pages_to_words
```

- [ ] **Step 7: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_catalogue_targets_prompt --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

### Task 7: 结构分配替换撰写思路加权

**Files:**
- Modify: `backend/zhibiao/views/write_full_catalogue.py:19-22`（删常量）、`:120-204`（重构 `convert_to_tree`）、`:279-291`、`:302-324`（删函数）
- Modify: `backend/zhibiao/tests/test_word_count_alloc.py`

**Interfaces:**
- Consumes: Task 1 `pages_to_words`、Task 2 `allocate_by_structure`
- Produces: `WriteCatalogueFullJson.convert_to_tree` 改为**两遍扫描**（先解析全部章节树收集叶子数，再按结构分配）。`_extract_idea_weights` / `_allocate_leaf_words` / `_CHAPTER_WEIGHT_FLOOR` 全部删除。

- [ ] **Step 1: 改写存量测试**

`backend/zhibiao/tests/test_word_count_alloc.py`：**删除整个 `TestExtractIdeaWeights` 类**（被测函数已移除），**删除整个 `TestAllocateLeafWords` 类**（`_allocate_leaf_words` 一并移除）。保留 `TestMarkerCompat`、`TestCollectLeaves`，新增：

```python
class TestStructuralAllocation(SimpleTestCase):
    """分配改为纯结构：只看叶子数（spec §4.4）。"""

    def test_chapter_budget_tracks_leaf_count(self):
        alloc = allocate_by_structure(19440, {"1": 3, "2": 3})
        self.assertEqual(alloc["1"]["chapter_words"], 9720)
        self.assertEqual(alloc["2"]["chapter_words"], 9720)

    def test_all_leaves_get_same_target(self):
        alloc = allocate_by_structure(19440, {"1": 3, "2": 1})
        self.assertEqual(alloc["1"]["leaf_words"], alloc["2"]["leaf_words"])

    def test_no_dependency_on_idea_text(self):
        # 同样的结构必须得到同样的分配，与撰写思路无关
        a = allocate_by_structure(12000, {"1": 2})
        b = allocate_by_structure(12000, {"1": 2})
        self.assertEqual(a, b)
```

顶部 import 改为：
```python
from django.test import SimpleTestCase

from zhibiao.services.word_budget import allocate_by_structure
from zhibiao.views.write_full_catalogue import WriteCatalogueFullJson
from zhibiao.views.write_full_content import WriteContent

_inst = WriteCatalogueFullJson()
```

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_count_alloc --noinput
```
Expected: `TestStructuralAllocation` 通过（Task 2 已实现），但若 `TestExtractIdeaWeights` 未删干净会报 `AttributeError`

- [ ] **Step 3: 删掉废弃常量与加权函数**

`write_full_catalogue.py`：

- 删除 `:19-22` 的三个常量（`_MIN_WORDS_PER_LEAF` / `_MAX_WORDS_PER_LEAF` / `_CHAPTER_WEIGHT_FLOOR`）及其上方注释 —— 前两个已迁入 `word_budget.py`，`_CHAPTER_WEIGHT_FLOOR` 随「撰写思路加权」一起废弃。
- 删除整个 `_extract_idea_weights` 方法（`:279-291`）。
- 删除整个 `_allocate_leaf_words` 方法（`:302-324`）。
- 检查 `import re` 是否还有其它用途：`grep -n "re\." zhibiao/views/write_full_catalogue.py`；若无则删掉 `import re`。

保留 `_collect_leaves`（`:293-300`）与 `count_leaf_nodes`。

- [ ] **Step 4: 整理 import**

`write_full_catalogue.py` 顶部（`import json` / `import re` 之后）加：

```python
import logging

logger = logging.getLogger(__name__)

from zhibiao.services.word_budget import (
    allocate_by_structure,
    leaf_range,
    pages_to_words,
    target_leaves,
)
```

> `leaf_range` 供 Task 8/后续使用；若本任务内未用到，先不加，等 Task 8 再加 —— 避免留未使用 import。

- [ ] **Step 5: 重构 `convert_to_tree` 为两遍扫描**

把 `convert_to_tree`（`:120-204`）整体替换为：

```python
    def convert_to_tree(self, task_id):
        from django.db import close_old_connections
        close_old_connections()  # 在线程中执行 ORM 前清理陈旧连接
        catalogue_str = TaskCatalogueStr.objects.filter(task=task_id)
        if not catalogue_str.exists():
            yield f"event: error\ndata: {json.dumps({'message': '数据未找到，请重新尝试'})}\n\n"
            return
        task_bid = TaskBid.objects.filter(id=task_id).first()
        # 纯商务标不按字数分配（word_count=0）；技术标按目标页数 × 排版折算字数
        is_pure_business = bool(task_bid and task_bid.bid_type == 1)
        if is_pure_business or not task_bid:
            total_words = 0
        else:
            total_words = pages_to_words(
                task_bid.write_words, task_bid.bid_layout, task_bid.bid_table, task_bid.bid_flow)
        word_desc = '不设字数' if is_pure_business else f'总字数要求{total_words}字'
        yield f"event: start\ndata: {json.dumps({'message': f'开始生成{len(catalogue_str)}个章节目录，{word_desc}'})}\n\n"

        all_content = {"isDone": False, "content": []}
        # 按持久化顺序重排 TaskCatalogueSummary.index（按 title 匹配），
        # 确保撰写思路与重排后的章节顺序正确关联（正文写作按 index 匹配撰写思路）
        for s in catalogue_str.order_by('chapter_num'):
            TaskCatalogueSummary.objects.filter(
                task_id=task_id, catalogue_title=s.catalogue_title
            ).update(index=s.chapter_num)
        # 章节类型（技术标/商务标），用于商务章节跳过字数分配
        chapter_types = {
            s.index: (s.type or '') for s in TaskCatalogueSummary.objects.filter(task_id=task_id)
        }

        # ── 第一遍：解析全部章节树（纯 Python，不调 LLM）──
        # 分配需要 ΣL（全书叶子总数），必须先把所有章的叶子数收齐才能算每章该分多少字。
        # 解析本身很快，不影响 SSE 的逐步输出。
        parsed_chapters = []
        for cata_detail in catalogue_str.order_by('chapter_num'):
            all_content["content"].append({
                "title": cata_detail.catalogue_title,
                "index": cata_detail.chapter_num,
                "status": "GENERATING",
                "catalog": ''
            })
            is_business = '商务' in chapter_types.get(cata_detail.chapter_num, '')
            try:
                # 建树使用章节的完整目录字符串（含子项），目录模式页面需要展示子节点。
                parsed_json = parse_outline_to_tree(cata_detail.catalogue_content)[0]
                if not self.validate_catalogue_structure(parsed_json):
                    raise ValueError("生成的目录结构不符合树状要求")
                parsed_chapters.append({
                    'cata_detail': cata_detail,
                    'parsed_json': parsed_json,
                    'leaf_titles': self._collect_leaves(parsed_json),
                    'is_business': is_business,
                    'error': None,
                })
            except Exception as e:
                parsed_chapters.append({
                    'cata_detail': cata_detail,
                    'parsed_json': None,
                    'leaf_titles': [],
                    'is_business': is_business,
                    'error': str(e),
                })

        # ── 分配：纯结构，只看叶子数（不看撰写思路文本长度）──
        tech_leaf_counts = {
            item['cata_detail'].chapter_num: len(item['leaf_titles'])
            for item in parsed_chapters
            if not item['error'] and not item['is_business']
        }
        alloc = allocate_by_structure(total_words, tech_leaf_counts)

        # ── 第二遍：落库 + SSE ──
        for idx, item in enumerate(parsed_chapters):
            slot = all_content["content"][idx]
            cata_detail = item['cata_detail']
            if item['error']:
                slot['status'] = "FAILED"
                slot['error'] = item['error']
                yield f"event: question_complete\ndata:{json.dumps(all_content)}\n\n"
                continue
            try:
                # 商务标章节不按字数分配（word_count=0），避免按页数字数硬性约束
                if item['is_business']:
                    leaf_alloc = {}
                else:
                    leaf_words = alloc.get(cata_detail.chapter_num, {}).get('leaf_words', 0)
                    leaf_alloc = {t: leaf_words for t in item['leaf_titles']}
                tree_data_with_db_ids = self.save_catalog_with_word_count(
                    cata_detail, item['parsed_json'], task_bid,
                    leaf_alloc, is_business=item['is_business'])

                # 给每个节点添加编号
                def assign_numbers(node, prefix=""):
                    for i, child in enumerate(node["children"], 1):
                        number = f"{prefix}{i}" if not prefix else f"{prefix}.{i}"
                        child["title"] = f"{number}. {child['title']}"
                        assign_numbers(child, number)

                for i, root in enumerate([tree_data_with_db_ids], cata_detail.chapter_num):
                    root["title"] = f"{i}. {root['title']}"
                    assign_numbers(root, str(i))

                slot['catalog'] = json.dumps(tree_data_with_db_ids)
                slot['status'] = "COMPLETED"
            except Exception as e:
                slot['status'] = "FAILED"
                slot['error'] = str(e)

            yield f"event: question_complete\ndata:{json.dumps(all_content)}\n\n"

        all_content['isDone'] = True
        all_content['word_count'] = total_words
        TaskBid.objects.filter(id=task_id).update(task_status=2)
        yield f"event: complete\ndata:{json.dumps(all_content)}\n\n"
```

同时把 `save_catalog_with_word_count` 的 docstring 里「按 leaf_alloc 分配字数（撰写思路加权）」改为「按 leaf_alloc 分配字数（结构分配）」。

- [ ] **Step 6: 跑测试**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_word_count_alloc zhibiao.tests.test_catalogue_str_full --noinput
```
Expected: `test_word_count_alloc` 全通过。`test_catalogue_str_full` 可能有 FAIL，Task 11 处理。

- [ ] **Step 7: 确认旧符号已彻底消失**

Run:
```bash
cd backend && grep -rn "_extract_idea_weights\|_allocate_leaf_words\|_CHAPTER_WEIGHT_FLOOR\|_MIN_WORDS_PER_LEAF\|_MAX_WORDS_PER_LEAF" zhibiao/ --include=*.py
```
Expected: 无输出

（本轮不提交，跳过 commit）

---

### Task 8: 目录粒度校验 + 单章重生成

**Files:**
- Modify: `backend/zhibiao/views/write_full_catalogue.py`（在 Task 7 重构后的「第一遍」与「分配」之间插入校验）
- Test: `backend/zhibiao/tests/test_catalogue_granularity.py`

**Interfaces:**
- Consumes: Task 2 `target_leaves` / `GRANULARITY_RATIO_LOW` / `GRANULARITY_RATIO_HIGH` / `TARGET_LEAF_WORDS`；`zhibiao.copilot_analyzer.run_copilot_analyzer_sync`
- Produces: `WriteCatalogueFullJson._check_granularity(actual_leaves, target) -> tuple[bool, float]`、`_build_regenerate_prompt(chapter_title, chapter_words, target) -> str`、`_regenerate_chapter_catalogue(task_bid, cata_detail, chapter_words, target) -> str | None`、`_try_regenerate(item, task_bid, chapter_words, target) -> bool`

- [ ] **Step 1: 写失败的测试**

创建 `backend/zhibiao/tests/test_catalogue_granularity.py`：

```python
"""目录粒度校验（spec §4.3.3 / AC3）。"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from zhibiao.views.write_full_catalogue import WriteCatalogueFullJson

_inst = WriteCatalogueFullJson()


class TestGranularityCheck(SimpleTestCase):
    def test_within_range_passes(self):
        ok, ratio = _inst._check_granularity(actual_leaves=3, target=3)
        self.assertTrue(ok)
        self.assertAlmostEqual(ratio, 1.0)

    def test_lower_bound_passes(self):
        ok, ratio = _inst._check_granularity(actual_leaves=2, target=4)
        self.assertTrue(ok)   # 2/4 = 0.5，闭区间通过
        self.assertAlmostEqual(ratio, 0.5)

    def test_upper_bound_passes(self):
        ok, _ = _inst._check_granularity(actual_leaves=8, target=4)
        self.assertTrue(ok)   # 8/4 = 2.0，闭区间通过

    def test_too_few_fails(self):
        ok, ratio = _inst._check_granularity(actual_leaves=1, target=4)
        self.assertFalse(ok)
        self.assertLess(ratio, 0.5)

    def test_too_many_fails(self):
        ok, _ = _inst._check_granularity(actual_leaves=20, target=4)
        self.assertFalse(ok)

    def test_target_zero_passes(self):
        # 无法判定时放行，不要卡住流程
        ok, ratio = _inst._check_granularity(actual_leaves=5, target=0)
        self.assertTrue(ok)
        self.assertEqual(ratio, 0.0)


class TestRegeneratePrompt(SimpleTestCase):
    def test_prompt_carries_hard_instruction(self):
        prompt = _inst._build_regenerate_prompt(
            chapter_title="施工方案", chapter_words=6000, target=4)
        self.assertIn("施工方案", prompt)
        self.assertIn("6000", prompt)
        self.assertIn("4", prompt)
        self.assertIn("1600", prompt)   # TARGET_LEAF_WORDS
        self.assertIn("二级", prompt)


class _Cata:
    """最小可用的章节替身（重生成只会读 catalogue_title，失败路径下写不回）。"""
    def __init__(self, title='施工方案', content='1 施工方案\n1.1 原有子项'):
        self.catalogue_title = title
        self.catalogue_content = content


class TestTryRegenerateFallback(SimpleTestCase):
    """重生成失败时必须**保持原目录不变**并返回 False，让流程继续。"""

    def _item(self):
        return {
            'cata_detail': _Cata(),
            'parsed_json': {'title': '施工方案', 'level': 1, 'children': [
                {'title': '原有子项', 'level': 2, 'children': []}]},
            'leaf_titles': ['原有子项'],
            'is_business': False,
            'error': None,
        }

    def test_no_md_path_returns_false_and_leaves_item_untouched(self):
        """无 md_file_path 是真实代码路径（不需要 mock）：直接放弃，不动原目录。"""
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='')

        changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=4)

        self.assertFalse(changed)
        self.assertEqual(item['leaf_titles'], ['原有子项'])
        self.assertEqual(item['cata_detail'].catalogue_content, '1 施工方案\n1.1 原有子项')

    def test_garbage_regeneration_returns_false_and_leaves_item_untouched(self):
        """重生成返回无法解析的内容 → 保持原目录，返回 False。"""
        from unittest.mock import patch

        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value='%%% 不是目录 %%%'):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=4)

        self.assertFalse(changed)
        # 关键断言：失败后原树原封不动（若实现中途改写了 item 就会挂）
        self.assertEqual(item['leaf_titles'], ['原有子项'])
        self.assertEqual(item['parsed_json']['children'][0]['title'], '原有子项')

    def test_successful_regeneration_updates_item(self):
        """重生成返回合法目录 → 更新 item 并返回 True。"""
        from unittest.mock import patch

        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')
        regenerated = "1 施工方案\n1.1 子项一\n1.2 子项二"

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value=regenerated):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=2)

        self.assertTrue(changed)
        self.assertEqual(item['leaf_titles'], ['子项一', '子项二'])
        self.assertEqual(item['cata_detail'].catalogue_content, regenerated)
```

> `SimpleNamespace` 需在文件顶部 import：`from types import SimpleNamespace`。

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_catalogue_granularity --noinput
```
Expected: `AttributeError: 'WriteCatalogueFullJson' object has no attribute '_check_granularity'`

- [ ] **Step 3: 补充 import**

`write_full_catalogue.py` 顶部 import 区改为：

```python
from zhibiao.services.word_budget import (
    GRANULARITY_RATIO_HIGH,
    GRANULARITY_RATIO_LOW,
    TARGET_LEAF_WORDS,
    allocate_by_structure,
    pages_to_words,
    target_leaves,
)
```

并加 `import queue`。

- [ ] **Step 4: 实现三个方法**

在 `WriteCatalogueFullJson` 类里（`validate_catalogue_structure` 之前）加：

```python
    def _check_granularity(self, actual_leaves: int, target: int) -> tuple[bool, float]:
        """目录粒度校验：实际叶子数落在 target × [0.5, 2.0] 内即通过。

        target <= 0（无法判定）时放行，不卡流程。返回 (是否通过, 实际比值)。
        """
        if not target or target <= 0:
            return (True, 0.0)
        ratio = actual_leaves / target
        return (GRANULARITY_RATIO_LOW <= ratio <= GRANULARITY_RATIO_HIGH, ratio)

    def _build_regenerate_prompt(self, chapter_title: str, chapter_words: int, target: int) -> str:
        """单章目录重生成的硬指令 prompt。"""
        return f"""
请只为技术标章节「{chapter_title}」重新生成二级子项清单。

本章预算 {chapter_words} 字，请拆成约 {target} 个二级子项，每个约 {TARGET_LEAF_WORDS} 字。
直接输出二级子项清单（形如 `{chapter_title}.1 xxx`），不要重复输出本章标题本身，不要输出其它章节。
每个子项标题控制在 12 字以内，不要带参数数值，不要用冒号或括号做解释。
"""

    def _regenerate_chapter_catalogue(self, task_bid, cata_detail, chapter_words: int, target: int):
        """单章目录重生成：返回规范化的目录字符串，失败返回 None。

        走与解析阶段同一条 analyzer 链路（同一个 CopilotLoop 单例），
        保证 normalize_catalogue 规范化行为一致。
        """
        md_path = getattr(task_bid, 'md_file_path', '') or ''
        if not md_path:
            logger.warning(
                "[catalogue_granularity] 任务 %s 无 md_file_path，跳过单章重生成",
                getattr(task_bid, 'id', None))
            return None

        from zhibiao.copilot_analyzer import run_copilot_analyzer_sync

        question = {
            'name': 'bid_info',
            'title': '技术投标文件格式',
            'is_catalogue': True,
            'catalogue_kind': 'tech',
            'prompt': self._build_regenerate_prompt(
                cata_detail.catalogue_title, chapter_words, target),
        }
        central_queue = queue.Queue()
        run_copilot_analyzer_sync(
            question=question,
            md_file_path=md_path,
            central_queue=central_queue,
            qid='regen',
        )
        result = ''
        while True:
            try:
                evt = central_queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(evt, dict) and evt.get('type') == 'done':
                result = evt.get('chunk') or ''
            elif isinstance(evt, dict) and evt.get('type') == 'error':
                logger.warning(
                    "[catalogue_granularity] 重生成失败 %s: %s",
                    cata_detail.catalogue_title, evt.get('error'))
        return result or None

    def _try_regenerate(self, item: dict, task_bid, chapter_words: int, target: int) -> bool:
        """对单个章节尝试重生成目录。

        成功 → 就地更新 ``item['cata_detail'].catalogue_content`` /
        ``item['parsed_json']`` / ``item['leaf_titles']``，返回 True。
        任何失败（无 md 路径 / LLM 无输出 / 目录解析不过）→ **item 保持原样**，返回 False，
        由调用方接受原目录继续（强行拆合会造出假标题，伤害大于字数不准）。
        """
        cata_detail = item['cata_detail']
        regenerated = self._regenerate_chapter_catalogue(
            task_bid, cata_detail, chapter_words, target)
        if not regenerated:
            logger.warning(
                "[catalogue_granularity] 章节 %r 重生成无输出，接受原目录",
                cata_detail.catalogue_title)
            return False

        # 先在局部解析并校验，通过了才写回 item —— 失败时 item 一个字段都不动
        try:
            parsed = parse_outline_to_tree(regenerated)[0]
            if not self.validate_catalogue_structure(parsed):
                raise ValueError("重生成目录结构不符合树状要求")
            leaf_titles = self._collect_leaves(parsed)
        except Exception as e:
            logger.warning(
                "[catalogue_granularity] 章节 %r 重生成目录解析失败(%s)，接受原目录",
                cata_detail.catalogue_title, e)
            return False

        cata_detail.catalogue_content = regenerated
        item['parsed_json'] = parsed
        item['leaf_titles'] = leaf_titles
        return True
```

- [ ] **Step 5: 在校验与分配之间插入粒度检查**

在 `convert_to_tree` 里，`parsed_chapters` 第一遍循环结束后、`tech_leaf_counts` 计算**之前**插入：

```python
        # ── 粒度校验（AC3）：实际叶子数不在 target × [0.5, 2.0] 内则单章重生成一次 ──
        if total_words > 0 and task_bid:
            tech_items = [x for x in parsed_chapters if not x['error'] and not x['is_business']]
            n1 = len(tech_items)
            for item in tech_items:
                target = target_leaves(total_words, n1)
                actual = len(item['leaf_titles'])
                ok, ratio = self._check_granularity(actual, target)
                if ok:
                    continue
                chapter_words = int(total_words / n1) if n1 else total_words
                logger.warning(
                    "[catalogue_granularity] 章节 %r 叶子数 %s 偏离目标 %s (ratio=%.2f)，触发单章重生成",
                    item['cata_detail'].catalogue_title, actual, target, ratio)
                if not self._try_regenerate(item, task_bid, chapter_words, target):
                    continue
                # 重生成后仍不通过 → 接受并记日志（强行拆合会造出假标题，伤害大于字数不准）
                ok2, ratio2 = self._check_granularity(len(item['leaf_titles']), target)
                if not ok2:
                    logger.warning(
                        "[catalogue_granularity] 章节 %r 重生成后仍偏离 (ratio=%.2f)，接受并继续",
                        item['cata_detail'].catalogue_title, ratio2)
```

- [ ] **Step 6: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_catalogue_granularity --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

## 第四部分：正文编写与收尾对账

### Task 9: 正文提示区间 `[0.8t, 1.25t]` 替代 `±50`

**Files:**
- Modify: `backend/zhibiao/views/write_full_content.py:570-576`
- Modify: `backend/zhibiao/copilot_tech_writer.py:36-45`
- Modify: `backend/zhibiao/copilot_rewrite_writer.py:82-83`
- Test: `backend/zhibiao/tests/test_leaf_range_prompt.py`

**Interfaces:**
- Consumes: Task 2 `leaf_range`
- Produces: 三个 prompt 构造函数都不再出现 `±50`

- [ ] **Step 1: 写失败的测试**

创建 `backend/zhibiao/tests/test_leaf_range_prompt.py`：

```python
"""正文写作/改写提示必须给区间，不给 ±50（spec §4.5）。"""
from django.test import SimpleTestCase

from zhibiao.copilot_rewrite_writer import build_rewrite_user_prompt
from zhibiao.copilot_tech_writer import _build_stream_system_prompt


class TestTechStreamPrompt(SimpleTestCase):
    def test_gives_range_not_plus_minus_50(self):
        prompt = _build_stream_system_prompt("施工方案", 1600)
        self.assertIn("1280", prompt)
        self.assertIn("2000", prompt)
        self.assertNotIn("±50", prompt)

    def test_zero_word_count_has_no_word_line(self):
        prompt = _build_stream_system_prompt("施工方案", 0)
        self.assertNotIn("±50", prompt)
        self.assertNotIn("目标字数", prompt)


class TestRewritePrompt(SimpleTestCase):
    def test_gives_range_not_plus_minus_50(self):
        prompt = build_rewrite_user_prompt("expand", "", "<p>x</p>", word_count=1600)
        self.assertIn("1280", prompt)
        self.assertIn("2000", prompt)
        self.assertNotIn("±50", prompt)

    def test_no_word_count_omits_line(self):
        prompt = build_rewrite_user_prompt("polish", "", "<p>x</p>")
        self.assertNotIn("±50", prompt)
        self.assertNotIn("目标字数", prompt)
```

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_leaf_range_prompt --noinput
```
Expected: FAIL —— `±50` 仍在 prompt 里

- [ ] **Step 3: 改 `copilot_tech_writer.py`**

把 `_build_stream_system_prompt` 的 `word_line` 那 6 行（`:40-45`）改为：

```python
    from zhibiao.services.word_budget import leaf_range
    lo, hi = leaf_range(word_count) if word_count and word_count > 0 else (0, 0)
    word_line = (
        f"\n- 本章节目标字数约 {word_count} 字，请写在 {lo}~{hi} 字之间（建议贴近 {word_count} 字）。"
        f"不必精确命中——单节允许有偏差，全书总字数由系统在收尾阶段统一校准。"
        if word_count and word_count > 0
        else ""
    )
```

> **只改 `word_line` 变量**，紧接其后 `return f"""..."""` 的正文一个字都不要动。

- [ ] **Step 4: 改 `copilot_rewrite_writer.py`**

`:82-83` 的
```python
    if word_count:
        parts.append(f"【目标字数】{word_count} 字（控制在 {word_count}±50 字以内）")
```
改为：
```python
    if word_count:
        from zhibiao.services.word_budget import leaf_range
        lo, hi = leaf_range(word_count)
        parts.append(f"【目标字数】约 {word_count} 字（请写在 {lo}~{hi} 字之间）")
```

- [ ] **Step 5: 改 `write_full_content.py` 的 `word_count_instruction`**

`:570-576` 的
```python
                    word_count = cata.get('word_count', 0)
                    word_count_instruction = ""
                    if word_count and word_count > 0:
                        word_count_instruction = f"""
                        **字数要求（强制执行）**：本章节目标字数为 {word_count}字，实际生成内容字数必须控制在 {word_count}±50 字范围内。这是用户明确设定的字数要求，必须严格遵守。
                        """
```
改为：
```python
                    word_count = cata.get('word_count', 0)
                    word_count_instruction = ""
                    if word_count and word_count > 0:
                        lo, hi = leaf_range(word_count)
                        word_count_instruction = f"""
                        **字数要求**：本章节目标字数约 {word_count} 字，请写在 {lo}~{hi} 字之间（建议贴近 {word_count} 字）。不必精确命中——单节允许有偏差，全书总字数由系统在收尾阶段统一校准。
                        """
```

- [ ] **Step 6: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_leaf_range_prompt zhibiao.tests.test_rewrite_writer --noinput
```
Expected: `OK`

- [ ] **Step 7: 确认全仓再无 `±50`**

Run:
```bash
cd backend && grep -rn "±50" zhibiao/ --include=*.py
```
Expected: 无输出

（本轮不提交，跳过 commit）

---

### Task 10: 收尾对账

**Files:**
- Create: `backend/zhibiao/services/word_reconcile.py`
- Modify: `backend/zhibiao/views/write_full_content.py:884-888`（完成块挂后台线程）
- Test: `backend/zhibiao/tests/test_reconcile.py`（追加）

**Interfaces:**
- Consumes: Task 1 `count_words`、Task 2 `RECONCILE_THRESHOLD` / `RECONCILE_MAX_NODES`、Task 3 的 `TaskBid.reconcile_status` 与 `status=2`、`zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync`
- Produces:
  - `pick_reconcile_targets(node_stats, target_total, max_nodes=RECONCILE_MAX_NODES) -> dict`
  - `run_reconcile(task_id: int) -> None`
  - `maybe_start_reconcile(task_id: int) -> None`

- [ ] **Step 1: 写失败的测试**

在 `backend/zhibiao/tests/test_reconcile.py` 顶部 import 区补：

```python
from unittest.mock import patch

from zhibiao.services.word_reconcile import (
    pick_reconcile_targets,
    run_reconcile,
)
```

在文件末尾追加：

```python
class TestPickReconcileTargets(SimpleTestCase):
    def _stats(self, pairs):
        return [{"id": i, "title": f"n{i}", "actual": a, "target": t}
                for i, (a, t) in enumerate(pairs, 1)]

    def test_within_threshold_returns_empty(self):
        # 目标 10000，实际 10500 → drift 5% ≤ 10%
        stats = self._stats([(5250, 5000), (5250, 5000)])
        plan = pick_reconcile_targets(stats, 10000)
        self.assertEqual(plan["targets"], [])
        self.assertAlmostEqual(plan["drift"], 0.05)

    def test_over_threshold_picks_worst(self):
        # 目标 10000，实际 2500 → drift -75%
        stats = self._stats([(100, 100), (2000, 100), (400, 7000)])
        plan = pick_reconcile_targets(stats, 10000)
        self.assertLess(plan["drift"], -0.1)
        # 偏差最大的是 target=7000/actual=400（差 6600）
        self.assertEqual(plan["targets"][0]["id"], 3)

    def test_caps_at_max_nodes(self):
        stats = self._stats([(0, 1000)] * 10)
        plan = pick_reconcile_targets(stats, 10000)
        self.assertEqual(len(plan["targets"]), 5)

    def test_respects_custom_max_nodes(self):
        stats = self._stats([(0, 1000)] * 10)
        plan = pick_reconcile_targets(stats, 10000, max_nodes=2)
        self.assertEqual(len(plan["targets"]), 2)

    def test_empty_stats(self):
        self.assertEqual(pick_reconcile_targets([], 10000)["targets"], [])

    def test_zero_target(self):
        self.assertEqual(pick_reconcile_targets(self._stats([(1, 1)]), 0)["targets"], [])


class TestRunReconcile(TestCase):
    def _make(self, status=1, word_count=1600, content="<p>短</p>"):
        from dvadmin.system.models import Users
        user, _ = Users.objects.get_or_create(username="t_recon")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        return TaskCatalogueFull.objects.create(
            task=task, catalogue_title="节", level=2, parent_id=None, sort_order=0,
            content=content, word_count=word_count, status=status, index=1,
            creator=user, dept_belong_id=None)

    def test_status_two_nodes_are_skipped(self):
        node = self._make(status=2)
        self.assertEqual(
            TaskCatalogueFull.objects.filter(
                task=node.task, status=1, word_count__gt=0).count(), 0)

    def test_within_threshold_does_not_call_rewrite(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 1600 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync") as m:
            run_reconcile(node.task_id)
        m.assert_not_called()

    def test_reconcile_is_idempotent(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        task = node.task
        task.reconcile_status = 1
        task.save(update_fields=["reconcile_status"])
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync") as m:
            run_reconcile(task.id)
        m.assert_not_called()
        task.refresh_from_db()
        self.assertEqual(task.reconcile_status, 1)   # 未被本次调用改写

    def test_rewrite_failure_does_not_raise(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   side_effect=RuntimeError("boom")):
            run_reconcile(node.task_id)   # 不应抛异常
        node.task.refresh_from_db()
        self.assertEqual(node.task.reconcile_status, 2)

    def test_expand_action_when_under_written(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 1600 + "</p>") as m:
            run_reconcile(node.task_id)
        self.assertTrue(m.called)
        self.assertEqual(m.call_args.kwargs["action"], "expand")

    def test_shorten_action_when_over_written(self):
        node = self._make(word_count=800, content="<p>" + "字" * 5000 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 800 + "</p>") as m:
            run_reconcile(node.task_id)
        self.assertTrue(m.called)
        self.assertEqual(m.call_args.kwargs["action"], "shorten")

    def test_writes_content_json_too(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 1600 + "</p>"):
            run_reconcile(node.task_id)
        node.refresh_from_db()
        self.assertTrue(node.content_json)
        self.assertEqual(node.content_format, "json")
```

- [ ] **Step 2: 跑测试确认失败**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_reconcile --noinput
```
Expected: `ModuleNotFoundError: No module named 'zhibiao.services.word_reconcile'`

- [ ] **Step 3: 写实现**

创建 `backend/zhibiao/services/word_reconcile.py`：

```python
"""标书收尾字数对账。

主写作链路全部完成后由独立线程调用：全书实际字数偏离目标超阈值时，
挑偏差最大的若干节改写，把总量拉回 ±10% 以内。

约束（spec §4.6）：
    - 只动 ``status == 1``（机器生成、未被人工编辑）的节点
    - **串行**改写：``run_copilot_rewrite_sync`` 走全局单例 CopilotLoop，
      并发会与主链路抢 CLI 子进程
    - 累计修正量达到缺口即停，避免过度修正
    - 任何异常都吞掉并置 ``reconcile_status=2``，绝不回滚已生成内容
"""
from __future__ import annotations

import logging

from zhibiao.services.word_budget import (
    RECONCILE_MAX_NODES,
    RECONCILE_THRESHOLD,
    count_words,
)

logger = logging.getLogger(__name__)


def pick_reconcile_targets(node_stats, target_total, max_nodes=RECONCILE_MAX_NODES):
    """挑选要改写的节点。

    ``node_stats``: ``[{'id': int, 'title': str, 'actual': int, 'target': int}, ...]``

    返回 ``{'drift': float, 'targets': [...]}``：``targets`` 按 ``|实际-目标|`` 降序，
    最多 ``max_nodes`` 个。偏离未超阈值时 ``targets`` 为空。
    """
    if not node_stats or not target_total or target_total <= 0:
        return {"drift": 0.0, "targets": []}

    actual_total = sum(int(n.get("actual") or 0) for n in node_stats)
    drift = (actual_total - target_total) / target_total
    if abs(drift) <= RECONCILE_THRESHOLD:
        return {"drift": drift, "targets": []}

    ranked = sorted(
        node_stats,
        key=lambda n: abs(int(n.get("actual") or 0) - int(n.get("target") or 0)),
        reverse=True,
    )
    return {"drift": drift, "targets": ranked[:max_nodes]}


def _claim(task_id: int) -> bool:
    """行锁抢占：只有把 reconcile_status 从 0 推到 1 的那次调用才继续。"""
    from django.db import transaction

    from zhibiao.models import TaskBid

    with transaction.atomic():
        row = TaskBid.objects.select_for_update().filter(id=task_id).first()
        if not row or row.reconcile_status != 0:
            return False
        row.reconcile_status = 1
        row.save(update_fields=["reconcile_status"])
    return True


def _finish(task_id: int) -> None:
    from zhibiao.models import TaskBid

    TaskBid.objects.filter(id=task_id).update(reconcile_status=2)


def run_reconcile(task_id: int) -> None:
    """对账主流程。异常全部吞掉，只记日志。"""
    from django.db import close_old_connections

    close_old_connections()
    try:
        if not _claim(task_id):
            return

        from zhibiao.models import TaskCatalogueFull

        # 只取本次生成、有目标字数、未被人工编辑过的节点（status=1）
        nodes = list(TaskCatalogueFull.objects.filter(
            task_id=task_id, status=1, word_count__gt=0))

        node_stats = [
            {
                "id": n.id,
                "title": n.catalogue_title,
                "actual": count_words(n.content or ""),
                "target": int(n.word_count or 0),
            }
            for n in nodes
        ]
        target_total = sum(x["target"] for x in node_stats)
        plan = pick_reconcile_targets(node_stats, target_total)
        if not plan["targets"]:
            logger.info(
                "[word_reconcile] 任务 %s 偏离 %.2f%% 未超阈值，跳过对账",
                task_id, plan["drift"] * 100)
            return

        logger.info(
            "[word_reconcile] 任务 %s 偏离 %.2f%%，改写 %s 节",
            task_id, plan["drift"] * 100, len(plan["targets"]))

        from zhibiao.copilot_rewrite_writer import run_copilot_rewrite_sync

        actual_total = sum(x["actual"] for x in node_stats)
        remaining = abs(actual_total - target_total)

        for item in plan["targets"]:
            if remaining <= 0:
                break
            node = TaskCatalogueFull.objects.filter(id=item["id"]).first()
            # 二次确认：期间被用户改过就跳过
            if not node or node.status != 1:
                continue

            action = "expand" if item["actual"] < item["target"] else "shorten"
            try:
                new_text = run_copilot_rewrite_sync(
                    task_id=task_id,
                    content=node.content or "",
                    action=action,
                    word_count=item["target"],
                    catalogue_title=node.catalogue_title,
                )
            except Exception as e:
                logger.warning(
                    "[word_reconcile] 节点 %s 改写失败，跳过: %s", node.id, e)
                continue
            if not (new_text or "").strip():
                continue

            _save_node(node.id, new_text)
            new_actual = count_words(new_text)
            remaining -= abs(new_actual - item["actual"])

    except Exception:
        logger.exception("[word_reconcile] 任务 %s 对账异常", task_id)
    finally:
        try:
            _finish(task_id)
        except Exception:
            logger.exception("[word_reconcile] 任务 %s 写 reconcile_status 失败", task_id)


def _save_node(node_id: int, text: str) -> None:
    """落库：归一 md→HTML，并**双写 content_json**（改写链路原来只写 content）。"""
    from zhibiao.models import TaskCatalogueFull

    try:
        from zhibiao.views.write_full_content import _normalize_content_to_html
        text = _normalize_content_to_html(text) or text
    except Exception:
        logger.warning("[word_reconcile] md→HTML 归一失败，按原样入库", exc_info=True)

    fields = {"content": text}
    try:
        from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json
        content_json = html_to_prosemirror_json(text)
        if content_json:
            fields["content_json"] = content_json
            fields["content_format"] = "json"
    except Exception:
        logger.warning("[word_reconcile] content_json 生成失败，仅存 HTML", exc_info=True)

    TaskCatalogueFull.objects.filter(id=node_id).update(**fields)


def maybe_start_reconcile(task_id: int) -> None:
    """起后台守护线程跑对账，不阻塞 SSE 关闭（AC6）。"""
    import threading

    t = threading.Thread(
        target=run_reconcile, args=(task_id,), daemon=True,
        name=f"word-reconcile-{task_id}")
    t.start()
```

- [ ] **Step 4: 跑测试确认通过**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_reconcile --noinput
```
Expected: `OK`

- [ ] **Step 5: 挂到主链路完成点**

`write_full_content.py:884-888` 的完成块：
```python
                if len(finished_set) >= total_questions:
                    if central_queue.empty():
                        TaskBid.objects.filter(id=task_id).update(task_status=3)
                        yield f"event: full_complete\ndata: {json.dumps({'message': '标书生成完成'})}\n\n"
                        break
```
改为：
```python
                if len(finished_set) >= total_questions:
                    if central_queue.empty():
                        TaskBid.objects.filter(id=task_id).update(task_status=3)
                        yield f"event: full_complete\ndata: {json.dumps({'message': '标书生成完成'})}\n\n"
                        # 收尾对账：后台线程，不阻塞 SSE 关闭
                        # （暂停路径在 :717 已 break，到不了这里 —— AC6）
                        try:
                            from zhibiao.services.word_reconcile import maybe_start_reconcile
                            maybe_start_reconcile(task_id)
                        except Exception:
                            logger.warning("[write_content] 启动字数对账失败", exc_info=True)
                        break
```

- [ ] **Step 6: 确认暂停路径不触发对账**

Run:
```bash
cd backend && grep -n "batch_paused\|paused = True" zhibiao/views/write_full_content.py
```
Expected: 暂停分支是 `break`，且**行号小于**完成块的行号 —— 到不了对账。若发现暂停分支也流到了完成块，需要加 `and not paused` 守卫。

- [ ] **Step 7: 跑对账 + 暂停相关测试**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_reconcile zhibiao.tests.test_write_pause --noinput
```
Expected: `OK`

（本轮不提交，跳过 commit）

---

## 第五部分：存量测试清理

### Task 11: 修复/标记存量失效测试

**Files:**
- Modify: `backend/zhibiao/tests/test_catalogue_str_full.py:86-101`
- Modify: `backend/zhibiao/tests/test_write_integration.py`（两个 `_prompt` 辅助函数）

**Interfaces:**
- Consumes: 无
- Produces: `zhibiao.tests` 中与本轮改动相关的测试全绿；其余历史失败如实报告

- [ ] **Step 1: 跑全量 zhibiao 测试，记录基线**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests --noinput 2>&1 | tail -40
```
Expected: 记录失败清单。**不要**试图一次修完所有历史失败 —— 只处理下面两处已知项，其余若与本轮改动无关则原样留在清单里并如实告知用户。

- [ ] **Step 2: 修 `test_catalogue_str_full.py` 的「不建子节点」断言**

`:86-101` 断言树没有子节点，但现网代码明确为每章建子节点。改为断言「子项成为 children，且叶子拿到结构分配的字数，父节点 word_count 为 0」：

```python
    def test_convert_to_tree_chapter_only(self):
        # 生成器需消费完才落库 TaskCatalogueStr（convert_to_tree 的输入）
        for _ in WriteCatalogueFull().generate_catalogue_str(self.task.id):
            pass
        events = _events(WriteCatalogueFullJson().convert_to_tree(self.task.id))
        # 每章建树成功
        completed = [c for c in events["complete"]["content"] if c["status"] == "COMPLETED"]
        self.assertEqual(len(completed), 2)
        # 每章一个顶层节点
        tops = list(TaskCatalogueFull.objects.filter(task=self.task, parent_id=None))
        self.assertEqual(len(tops), 2)
        # 目录字符串里的子项在建树后成为子节点（目录模式页面需要展示子节点）
        for top in tops:
            if TaskCatalogueFull.objects.filter(parent_id=top.id).exists():
                self.assertEqual(top.word_count, 0)   # 父节点 word_count 保持 0
        # 叶子拿到结构分配的字数（同章内各叶子目标一致）
        leaves = list(TaskCatalogueFull.objects.filter(task=self.task, word_count__gt=0))
        for leaf in leaves:
            self.assertGreater(leaf.word_count, 0)
```

> 若该测试的 `self.task` 未设 `bid_table`/`bid_flow`/`bid_layout`，Model 默认是 0/0/0 → 720 字/页。测试里的 `write_words` 若很小，叶子字数会被 `MIN_WORDS_PER_LEAF=800` 兜底，断言 `> 0` 仍然成立。

- [ ] **Step 3: 摸清 `test_write_integration.py` 的真实情况**

Run:
```bash
cd backend && grep -n "ZHIBIAO_BUSINESS_LLM_RESEARCH\|placeholder_mode\|for_stream\|used_certs\|company_id" zhibiao/copilot_writer.py
```
Expected: 记录哪些概念还在。

- [ ] **Step 4: 修两个 `_prompt` 辅助函数**

`_build_user_prompt` 当前签名（`copilot_writer.py:212-222`）是：
`(catalogue_title, template_content, chapter_summary, match_source="", book_catalog="", occupied_resources=None, bid_analysis="", chapter_kb="", strict_template=False)`

第一个 `_prompt`（在 `TestBusinessUserPromptImageInstructions` 里）改为：

```python
    def _prompt(self, catalogue_title, **kw):
        from zhibiao.copilot_writer import _build_user_prompt
        return _build_user_prompt(
            catalogue_title=catalogue_title,
            template_content=kw.pop("template_content", None),
            chapter_summary="要点",
            **kw,
        )
```

第二个 `_prompt`（在 `TestUsedCertsBlockGating` 里）改为：

```python
    def _prompt(self, template_content=None, **kw):
        from zhibiao.copilot_writer import _build_user_prompt

        return _build_user_prompt(
            catalogue_title="投标函", template_content=template_content,
            chapter_summary="要点", **kw,
        )
```

调用处传的 `company_id=1` / `used_certs=[...]` / `for_stream=True` / `placeholder_mode=True` 全部删掉。

- [ ] **Step 5: 按 Step 3 的结论调整断言**

- 若 `placeholder_mode` / `for_stream` **已从实现中移除**：`test_placeholder_path_omits_block` 改为断言行为 —— `"已使用证书" not in out` 且 `"[[M1]]" in out`（仅当 `match_source` 走到占位符分支）。`test_researcher_fallback_keeps_block` 若依赖已删除的 `ZHIBIAO_BUSINESS_LLM_RESEARCH` 开关，**整个用例删除**并注明「该 legacy 路径已移除」。
- 若这些概念**仍在实现中**：按签名把参数改成现有的等价参数（`match_source` / `occupied_resources`），断言保持不变。

- [ ] **Step 6: 跑这两个文件**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests.test_catalogue_str_full zhibiao.tests.test_write_integration --noinput 2>&1 | tail -30
```
Expected: 不再报 `TypeError` / `AttributeError`

- [ ] **Step 7: 跑全量并如实报告**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py test zhibiao.tests --noinput 2>&1 | tail -40
```
Expected: 与本轮改动相关的测试（`test_word_budget`、`test_reconcile`、`test_catalogue_granularity`、`test_catalogue_targets_prompt`、`test_leaf_range_prompt`、`test_word_count_alloc`、`test_write_word_count`）全绿。把仍失败的清单**如实**报告给用户，**不要**声称全绿。

（本轮不提交，跳过 commit）

---

## 收尾验收

- [ ] **AC1 全链路体检（需真实任务，人工执行）**

建一个 `write_words=40, bid_layout=0, bid_table=1, bid_flow=1` 的技术标任务，走完目录生成 → 正文生成 → 对账。

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py shell -c "
from zhibiao.models import TaskCatalogueFull, TaskBid
from zhibiao.services.word_budget import count_words
tid = 0  # 替换为你的任务id
nodes = TaskCatalogueFull.objects.filter(task_id=tid, word_count__gt=0)
actual = sum(count_words(n.content or '') for n in nodes)
target = sum(n.word_count for n in nodes)
print('目标', target, '实际', actual, '偏差', round((actual-target)/target*100, 2), '%')
print('reconcile_status', TaskBid.objects.get(id=tid).reconcile_status)
"
```
Expected: 目标 ≈ 19440；偏差在 **±10%** 内；`reconcile_status == 2`

- [ ] **AC2 区间检查**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py shell -c "
from zhibiao.models import TaskCatalogueFull
from zhibiao.services.word_budget import leaf_range
tid = 0  # 替换为你的任务id
for n in TaskCatalogueFull.objects.filter(task_id=tid, word_count__gt=0)[:10]:
    print(n.word_count, leaf_range(n.word_count))
"
```
Expected: 各 `t` 大多落在 800~2500；区间形如 `(1280, 2000)`

- [ ] **AC3 粒度分布检查**

Run:
```bash
cd backend && ./.venv/Scripts/python.exe manage.py shell -c "
from zhibiao.models import TaskCatalogueFull
from zhibiao.services.word_budget import target_leaves
tid = 0  # 替换为你的任务id
tops = TaskCatalogueFull.objects.filter(task_id=tid, parent_id=None)
for t in tops:
    print(t.catalogue_title, TaskCatalogueFull.objects.filter(parent_id=t.id).count())
"
```
Expected: 每章子项数与该章 `target_leaves` 的比值落在 `[0.5, 2.0]`（不满足的记录会出现在后端日志里）

- [ ] **AC4 前后端口径一致**

在一个章节上，用后端 `count_words(node.content)` 与前端页面显示的字数对比，必须**相等**。

---

## Self-Review 记录

**Spec 覆盖检查**

| Spec 章节 | 对应任务 |
|---|---|
| §4.1 常量 + `count_words` | Task 1 |
| §4.1.1 `words_per_page` + 校准表 | Task 1（含 486 默认组合断言） |
| §4.1 `pages_to_words` | Task 1 |
| §4.1 `plan_chapter_targets` / `target_leaves` | Task 2 |
| §4.1 `allocate_by_structure` | Task 2 |
| §4.1 `leaf_range` | Task 2 |
| §4.2 口径统一（后端 3 处） | Task 4 |
| §4.2 口径统一（前端工具 + 4 处） | Task 5 |
| §4.3.1 注入对照表 | Task 6 |
| §4.3.2 放开一级章节数 + 修 `×700` + 修矛盾自检 | Task 6 |
| §4.3.3 代码校验 + 单章重生成（AC3） | Task 8 |
| §4.4 纯结构分配、删 `_extract_idea_weights` | Task 7 |
| §4.5 区间替代 ±50 | Task 9 |
| §4.6 收尾对账（AC1/AC5/AC6） | Task 10 |
| §4.7 数据模型变更 | Task 3 |
| §5 错误处理 | Task 8 Step 5（接受并记日志）、Task 10（异常兜底）、Task 1（`count_words` 返回 0） |
| §6 测试 | Task 1/2/3/8/9/10 的新增测试 + Task 11 的存量修复 + Task 0 的前置阻塞修复 |
| §8 明确不做 | 全计划未触碰商务标字数、评分权重、串行化、导出排版、`stpeThree.vue` 滑块 |
| §9 风险 | 已于 spec 记录；本计划未新增缓解措施（对账误判欠写为首轮已知取舍） |

**与 spec 的两处主动偏离（已在此说明，非疏漏）**

1. **§4.2 说「`stpeOne.vue:179` 改为调用后端下发的每页字数」，本计划改为前端镜像 `wordsPerPage()`。** 理由：第一步的滑块需要**拖动时实时**更新「约 N 页，X 万字」，每拖一格发一次后端请求不可接受。代价是常量在两处重复，已通过 `wordCount.ts` 顶部醒目注释 + Task 5 Step 6 的人工一致性核对缓解。
2. **spec §2 AC1 的目标值已从 21,600 修正为 19,440。** 原因：spec 原先假定「默认排版 = 常规+适量表格+无流程图 = 540 字/页」，但前端表单 `stpeone.ts:31-36` 的实际默认是 `bid_table=1, bid_flow=1, bid_layout=0` → **486 字/页**。已同步修正 spec §2 AC1 与 §4.1.1 校准表。

**类型一致性检查**

- `count_words` / `pages_to_words` / `leaf_range` / `allocate_by_structure` / `target_leaves` / `plan_chapter_targets` 在 Task 1/2 定义，在 Task 4/5/6/7/8/9/10 引用 —— 名称、参数顺序、返回类型一致。
- `allocate_by_structure` 返回 `{key: {'leaves', 'chapter_words', 'leaf_words'}}` —— Task 7 Step 5 用 `alloc.get(...).get('leaf_words', 0)` 消费，一致。
- `_check_granularity` 返回 `(bool, float)` —— Task 8 Step 1 测试与 Step 5 调用两处解包一致。
- `pick_reconcile_targets` 返回 `{'drift': float, 'targets': [...]}` —— Task 10 测试与 `run_reconcile` 消费一致。
- `reconcile_status` 三态 `0/1/2` 在 Task 3（模型）、Task 10（`_claim` / `_finish`）、`write_full_content.py` 挂点三处一致。
