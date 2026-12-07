# 技术标「基础信息」确定性注入 + RAG 检索质量修复 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让技术标写作用确定性资信查询取到企业硬事实(资质/业绩/专利/荣誉/财务/人员),并修复 RAG 检索质量(重排/文档类型过滤/权重)。

**Architecture:** ① 资信工具补 `query_*_text` 确定性直查;② 技术标 agent 链路挂 6 个资信 query 工具;③ stream 阶段1 按 `classify_node_type` 确定性注入硬事实;④ RAG 三处修复(BM25 重排进 `HybridSearcher`、检索后剔除 `file_type=='tender'` 文档、关键词权重可配)。

**Tech Stack:** Django 3.2, pymilvus MilvusClient, Copilot SDK (`copilot.tools`), pytest。测试在 `backend/` 下跑(`python manage.py test`)。

## Global Constraints

- 类型标注:所有函数签名加类型标注(PEP 8)。
- 中文注释/docstring,与仓库现状一致。
- stream 链路容错:取数失败 try/except 跳过注入(仿 `_collect_staff_section`)。
- 不改 Milvus schema、不重入库;文档类型过滤用检索后 Django 反查剔除。
- 硬事实**不得**走 RAG、不得由 LLM 编造;查不到标 `[待补充]`。
- `file_type` 剔除范围仅 `tender`(标书全文),product/history 保留。
- technical/other 节点不强取硬事实(走 L2 知识库预取)。
- 现有测试不回归;新增测试覆盖新函数。

---

### Task 1: HybridSearcher 接入 BM25 重排 + 关键词权重可配

**Files:**
- Modify: `backend/knowledge_base/retrieval/hybrid_search.py` (类 `HybridSearcher`)
- Test: `backend/knowledge_base/tests/test_retrieval_weight.py` (新建)

**Interfaces:**
- Produces: `HybridSearcher.search(...)` 返回结果每项含 `final_score`(BM25 融合后),供下游排序;权重读环境变量 `HYBRID_TERM_WEIGHT`(默认 "0.3")/`HYBRID_VECTOR_WEIGHT`(默认 "0.7")。

- [ ] **Step 1: Write the failing test**

```python
# backend/knowledge_base/tests/test_retrieval_weight.py
import os
from unittest.mock import patch
from django.test import SimpleTestCase
from knowledge_base.retrieval.hybrid_search import HybridSearcher


class _FakeHit:
    """模拟 pymilvus search 返回的单条命中(r.id/r.distance/r.entity.get)。"""

    def __init__(self, hit_id, distance, entity):
        self.id = hit_id
        self.distance = distance
        self.entity = entity


class _FakeMilvus:
    """search 返回一条向量命中,query(关键词)为空 → 走向量→融合→rerank 路径。"""

    def search(self, **kwargs):
        entity = {
            "data_text": "水处理 工艺 出水水质 描述",
            "doc_id": "1", "mom_id": "", "heading": "工艺方案",
            "chunk_order": 0, "level_int": 1, "keywords": "水处理",
            "important_kwd": "", "tag_kwd": "", "root_id": "",
        }
        return [[_FakeHit(1, 0.1, entity)]]

    def query(self, **kwargs):
        return []


class TestHybridRerankAndWeight(SimpleTestCase):
    def test_search_attaches_final_score(self):
        # 一条向量命中经融合 → rerank。rerank 未接入则该结果无 final_score 键 → 红
        searcher = HybridSearcher(_FakeMilvus())
        results = searcher.search(
            collection_name="c", query_text="水处理",
            query_vector=[0.1] * 8, top_k=5, similarity_threshold=0.0,
        )
        self.assertEqual(len(results), 1)
        self.assertIn("final_score", results[0])
        # rerank 后的最终排序键需存在且可比较
        self.assertIsInstance(results[0]["final_score"], float)

    def test_weight_from_env(self):
        with patch.dict(os.environ, {"HYBRID_TERM_WEIGHT": "0.5", "HYBRID_VECTOR_WEIGHT": "0.5"}):
            s = HybridSearcher(_FakeMilvus())
            self.assertAlmostEqual(s.term_weight, 0.5)
            self.assertAlmostEqual(s.vector_weight, 0.5)
```

(旧默认 `term_weight=0.05`/`vector_weight=0.95` 的断言若存在其它测试引用,一并按新 env 默认更新;`search` 内 rerank 以 try/except 包裹,测试只在 `final_score` 存在性上断言接入行为。)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python manage.py test knowledge_base.tests.test_retrieval_weight -v 1`
Expected: FAIL(`term_weight` 仍为旧值 0.05)。

- [ ] **Step 3: Implement env weights + rerank hook**

在 `backend/knowledge_base/retrieval/hybrid_search.py`:

```python
import os
from knowledge_base.retrieval.reranker import BM25Reranker

class HybridSearcher:
    def __init__(self, milvus_client):
        self.milvus_client = milvus_client
        self.vector_weight = float(os.getenv("HYBRID_VECTOR_WEIGHT", "0.7"))
        self.term_weight = float(os.getenv("HYBRID_TERM_WEIGHT", "0.3"))
        self._reranker = BM25Reranker()
```

并在 `search()` 的融合排序后、阈值过滤前插入:

```python
        # 3. 融合结果 + BM25 重排(关键词加权)
        fused_results = self._fusion(vector_results, term_results, top_k * 2)
        try:
            reranked = self._reranker.rerank(
                query_text, fused_results,
                vector_weight=self.vector_weight, term_weight=self.term_weight)
            fused_results = reranked
        except Exception:
            # rerank 失败不影响主流程,退回融合结果
            pass
        # 4. 过滤和返回
        filtered_results = [r for r in fused_results
                            if r.get('score', r.get('final_score', 0)) >= similarity_threshold][:top_k]
```

注意 `_fusion` 当前签名只取 `top_k`;把调用处改传 `top_k * 2` 以避免重排后被截得太少(见上面代码)。

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python manage.py test knowledge_base.tests.test_retrieval_weight -v 1`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add backend/knowledge_base/retrieval/hybrid_search.py backend/knowledge_base/tests/test_retrieval_weight.py
git commit -m "feat: HybridSearcher 接入 BM25 重排 + 权重环境变量可配"
```

---

### Task 2: 六个资信工具补 `query_*_text` 确定性直查

**Files:**
- Modify: `backend/zhibiao/copilot_tools/company_tools.py`
- Modify: `backend/zhibiao/copilot_tools/qualification_tools.py`
- Modify: `backend/zhibiao/copilot_tools/performance_tools.py`
- Modify: `backend/zhibiao/copilot_tools/patent_tools.py`
- Modify: `backend/zhibiao/copilot_tools/honor_tools.py`
- Modify: `backend/zhibiao/copilot_tools/finance_tools.py`
- Test: `backend/zhibiao/tests/test_copilot_tools.py`(追加)

**Interfaces:**
- Produces: 每模块一个同步函数,返回 str(空串=查无/无公司):
  - `query_company_basic_text(company_id: int) -> str`
  - `query_qualifications_text(company_id: int, q_type: Optional[str] = None) -> str`
  - `query_performance_text(company_id: int) -> str`
  - `query_patents_text(company_id: int, cert_type: Optional[str] = None) -> str`
  - `query_honors_text(company_id: int, h_type: Optional[str] = None) -> str`
  - `query_finance_text(company_id: int, file_type: Optional[str] = None) -> str`

- [ ] **Step 1: Write the failing test**

在 `backend/zhibiao/tests/test_copilot_tools.py` 末尾**新增独立测试类**(不要改动已有各 `TestXxxTools` 的 `setUp`,它们已被各自 `_do_query` 测试使用)。每个 `query_*_text` 各建一个只含该子表数据的库,断言文本命中、`999999` 返回"未找到":

```python
class TestTextDirectQueries(TestCase):
    """query_*_text 确定性直查(两阶段写作阶段1 材料组装用)。"""

    def _make_lib(self, *factories):
        from credit_library.models import CreditLibrary
        lib = CreditLibrary.objects.create(name="text-测试库")
        for make in factories:
            make(lib)
        return lib.id

    def test_company_text(self):
        from zhibiao.copilot_tools.company_tools import query_company_basic_text
        from credit_library.models import CompanyInfo

        def mk(lib):
            CompanyInfo.objects.create(
                library=lib, company_name="某某建设集团", legal_person="张三",
                unified_social_credit_code="91310000MA1FL12345",
                registered_capital_10k=Decimal("1000.00"),
                enterprise_type="2", established_at=date(2010, 1, 1))

        self.assertIn("某某建设集团", query_company_basic_text(self._make_lib(mk)))
        self.assertIn("未找到", query_company_basic_text(999999))

    def test_qualifications_text(self):
        from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
        from credit_library.models import Qualification

        def mk(lib):
            Qualification.objects.create(
                library=lib, name="建筑工程施工总承包壹级", q_type="施工资质",
                number="D123456789", valid_from=date(2024, 1, 1),
                valid_to=date(2027, 1, 1), is_enabled=True)

        self.assertIn("建筑工程施工总承包壹级", query_qualifications_text(self._make_lib(mk)))

    def test_performance_text(self):
        from zhibiao.copilot_tools.performance_tools import query_performance_text
        from credit_library.models import Performance

        def mk(lib):
            Performance.objects.create(
                library=lib, contract_name="某污水厂扩建工程",
                party_a_name="某单位", contract_amount_10k=Decimal("8000.00"),
                project_status="2")

        self.assertIn("某污水厂扩建工程", query_performance_text(self._make_lib(mk)))

    def test_patents_text(self):
        from zhibiao.copilot_tools.patent_tools import query_patents_text
        from credit_library.models import Patent

        def mk(lib):
            Patent.objects.create(
                library=lib, name="一种污水处理装置", patent_no="ZL202010000000.0",
                certificate_type="实用新型", valid_from=date(2020, 6, 1),
                valid_to=date(2030, 6, 1), is_enabled=True)

        self.assertIn("一种污水处理装置", query_patents_text(self._make_lib(mk)))

    def test_honors_text(self):
        from zhibiao.copilot_tools.honor_tools import query_honors_text
        from credit_library.models import HonorCertificate

        def mk(lib):
            HonorCertificate.objects.create(
                library=lib, name="某省科技进步奖", number="2020-001",
                h_type="科技进步奖", valid_from=date(2020, 1, 1),
                valid_to=date(2023, 1, 1), is_enabled=True)

        self.assertIn("某省科技进步奖", query_honors_text(self._make_lib(mk)))

    def test_finance_text(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        from credit_library.models import FinanceFile

        def mk(lib):
            FinanceFile.objects.create(
                library=lib, file_name="2023年度审计报告", file_type="1",
                certificate_no="SJ2023001", is_enabled=True)

        self.assertIn("2023年度审计报告", query_finance_text(self._make_lib(mk)))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python manage.py test zhibiao.tests.test_copilot_tools -v 1`
Expected: FAIL(`query_company_basic_text` 不存在)。

- [ ] **Step 3: Implement each `query_*_text`**

在 `company_tools.py`(公司基本信息需先看 `_do_query` 返回的是否含"公司名称",见 `company_tools.py:31` 当前用中文前缀组装,补函数):

```python
def query_company_basic_text(company_id: int) -> str:
    """同步直查企业基本信息文本(供两阶段写作阶段1 材料组装直调,不经 copilot 工具层)。"""
    result = _do_query(company_id)
    return getattr(result, "text_result_for_llm", "") or ""
```

其余五个同构(参数对齐各自 `_do_query`):

```python
def query_qualifications_text(company_id: int, q_type: Optional[str] = None) -> str:
    result = _do_query(company_id, q_type)
    return getattr(result, "text_result_for_llm", "") or ""


def query_performance_text(company_id: int) -> str:
    result = _do_query(company_id)
    return getattr(result, "text_result_for_llm", "") or ""


def query_patents_text(company_id: int, cert_type: Optional[str] = None) -> str:
    result = _do_query(company_id, cert_type)
    return getattr(result, "text_result_for_llm", "") or ""


def query_honors_text(company_id: int, h_type: Optional[str] = None) -> str:
    result = _do_query(company_id, h_type)
    return getattr(result, "text_result_for_llm", "") or ""


def query_finance_text(company_id: int, file_type: Optional[str] = None) -> str:
    result = _do_query(company_id, file_type)
    return getattr(result, "text_result_for_llm", "") or ""
```

注意:各 `_do_query` 参数名要与实际文件一致(company=`company_id`;qualification=`q_type`;performance 无过滤;patent=`cert_type`;honor=`h_type`;finance=`file_type`)。为 `_do_query` 及 `_collect_staff_section` 同文件保持一致,每处加完整 docstring。

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python manage.py test zhibiao.tests.test_copilot_tools -v 1`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add backend/zhibiao/copilot_tools/ backend/zhibiao/tests/test_copilot_tools.py
git commit -m "feat: 六个资信工具补 query_*_text 确定性直查"
```

---

### Task 3: 检索后按 doc_type 剔除 tender 文档

**Files:**
- Modify: `backend/knowledge_base/retrieval/search_service.py`(kb_semantic_search)
- Modify: `backend/zhibiao/copilot_tools/tech_tools.py`(_handle_search_knowledge)
- Test: `backend/zhibiao/tests/test_tech_tools.py` 或 `test_kb_prefetch.py`(追加)

**Interfaces:**
- Consumes: `KBDocument.file_type`(`tender/product/history/unknown`),检索结果 `doc_id`(KBDocument PK)。
- Produces: 模块级 helper `drop_tender_doc_results(results: list[dict]) -> list[dict]`(放 `search_service.py`,tech_tools 复用)。
- 行为:任一结果 `doc_id` 对应 `KBDocument.file_type == 'tender'` 则从返回集中剔除。

- [ ] **Step 1: Write the failing test**

在 `backend/zhibiao/tests/test_tech_tools.py` 追加:

```python
class TestDropTenderDocs(TestCase):
    def test_drop_tender_keep_product(self):
        from knowledge_base.models import KnowledgeBase, KBDocument
        from knowledge_base.retrieval.search_service import drop_tender_doc_results
        kb = KnowledgeBase.objects.create(name="kb", kb_type="personal", status="success")
        d_tender = KBDocument.objects.create(kb=kb, file_name="招标书.pdf", file_type="tender")
        d_prod = KBDocument.objects.create(kb=kb, file_name="产品手册.docx", file_type="product")
        results = [
            {"score": 0.8, "doc_id": str(d_tender.id), "data_text": "xx"},
            {"score": 0.7, "doc_id": str(d_prod.id), "data_text": "yy"},
        ]
        out = drop_tender_doc_results(results)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["doc_id"], str(d_prod.id))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python manage.py test zhibiao.tests.test_tech_tools -v 1`
Expected: FAIL(`drop_tender_doc_results` 不存在)。

- [ ] **Step 3: Implement helper + wire into both paths**

`backend/knowledge_base/retrieval/search_service.py` 顶部加 helper(同步上下文,Django ORM):

```python
from knowledge_base.models import KBDocument


def drop_tender_doc_results(results: list[dict]) -> list[dict]:
    """剔除 file_type=='tender'(招标文件全文)的检索结果。

    检索落库时未在 Milvus 存 file_type(doc_id=KBDocument PK),
    故用 Django 反查 doc_id → file_type,命中 tender 即剔除。
    失败时返回原结果(容错)。
    """
    if not results:
        return results
    try:
        doc_ids = [str(r.get("doc_id", "")) for r in results if r.get("doc_id")]
        if not doc_ids:
            return results
        tender_ids = set(
            KBDocument.objects.filter(id__in=doc_ids, file_type="tender")
            .values_list("id", flat=True)
        )
        if not tender_ids:
            return results
        tender_set = {str(i) for i in tender_ids}
        return [r for r in results if str(r.get("doc_id", "")) not in tender_set]
    except Exception:
        return results
```

在 `kb_semantic_search` 返回前(last return 处)改为:

```python
    normalized.sort(key=lambda x: x["score"], reverse=True)
    return drop_tender_doc_results(normalized[:top_k])
```

`tech_tools._handle_search_knowledge` 的 final 返回前同样调用 `drop_tender_doc_results(final_results[: params.top_k])`(import 自 `knowledge_base.retrieval.search_service`)。

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python manage.py test zhibiao.tests.test_tech_tools -v 1`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add backend/knowledge_base/retrieval/search_service.py backend/zhibiao/copilot_tools/tech_tools.py backend/zhibiao/tests/test_tech_tools.py
git commit -m "feat: 知识库检索结果剔除 tender 类招标全文"
```

---

### Task 4: 技术标 agent 链路挂资信 query 工具

**Files:**
- Modify: `backend/zhibiao/copilot_tools/tech_tools.py`(`create_tech_tools` 加 `company_id`)
- Modify: `backend/zhibiao/copilot_tech_writer.py`(system prompt + 传参)
- Test: `backend/zhibiao/tests/test_tech_tools.py`(追加)

**Interfaces:**
- Consumes: 6 个 `query_*` 工具函数(company/qualification/performance/patent/honor/finance),`query_staff`。
- Produces: `create_tech_tools(collection_names, gallery_id, company_id: int | None = None) -> list[Tool]`;company_id 非空时返回集含资信工具。

- [ ] **Step 1: Write the failing test**

在 `test_tech_tools.py` 追加:

```python
class TestCreateTechToolsCompany(TestCase):
    def test_with_company_id_includes_credit_tools(self):
        from zhibiao.copilot_tools.tech_tools import create_tech_tools
        tools = create_tech_tools([], None, company_id=1)
        names = [t.name for t in tools]
        for expect in ("query_company_basic", "query_qualifications", "query_performance",
                       "query_patents", "query_honors", "query_finance"):
            self.assertIn(expect, names)

    def test_without_company_excludes_credit_tools(self):
        from zhibiao.copilot_tools.tech_tools import create_tech_tools
        tools = create_tech_tools([], None, company_id=None)
        names = [t.name for t in tools]
        self.assertNotIn("query_qualifications", names)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python manage.py test zhibiao.tests.test_tech_tools -v 1`
Expected: FAIL(`create_tech_tools` 不接受 `company_id`)。

- [ ] **Step 3: Implement**

`tech_tools.py` 改签名并在工厂内按 company_id 追加资信工具:

```python
from zhibiao.copilot_tools.company_tools import query_company_basic
from zhibiao.copilot_tools.qualification_tools import query_qualifications
from zhibiao.copilot_tools.performance_tools import query_performance
from zhibiao.copilot_tools.patent_tools import query_patents
from zhibiao.copilot_tools.honor_tools import query_honors
from zhibiao.copilot_tools.finance_tools import query_finance


def create_tech_tools(collection_names, gallery_id, company_id=None) -> list[Tool]:
    store = _TechStore(collection_names, gallery_id)
    tools: list[Tool] = []
    if store.collection_names:
        ...  # 保留 search_knowledge 定义(见现文件 224-235)
    if store.gallery_id:
        ...  # 保留 query_gallery_images 定义(见现文件 239-250)
    if company_id:
        for t in (query_company_basic, query_qualifications, query_performance,
                  query_patents, query_honors, query_finance):
            tools.append(t)
    return tools
```

`copilot_tech_writer.py` 调用处 `run_copilot_tech_writer` 传 `company_id=company_id`,并给 `_build_system_prompt` 增加公司行(把 `company_line` 文案改为含资信工具提示):

```python
company_line = (
    f"\n- 用 query_company_basic / query_qualifications / query_performance / "
    f"query_patents / query_honors / query_finance / query_staff 查询企业资信数据"
    f"(资信库ID: {company_id});查不到标 [待补充],禁止编造证书/业绩/编号/有效期"
    if company_id else ""
)
```

注意 `create_tech_tools(collection_names, gallery_id)` 其它调用点(`copilot_tech_writer.py:254`)改传 `company_id`;`chapter_writing_agent.py` 等旧调用点因关键字安全,参数用位置仍兼容——请 grep 所有调用点逐一确认不破坏。

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python manage.py test zhibiao.tests.test_tech_tools -v 1`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add backend/zhibiao/copilot_tools/tech_tools.py backend/zhibiao/copilot_tech_writer.py backend/zhibiao/tests/test_tech_tools.py
git commit -m "feat: 技术标 agent 链路挂资信 query 工具"
```

---

### Task 5: 技术标 stream 阶段1 按节点类型确定性注入硬事实

**Files:**
- Modify: `backend/zhibiao/copilot_tech_writer.py`(`_collect_staff_section` → 新 `_collect_credit_sections`,system prompt 增约束)
- Test: `backend/zhibiao/tests/test_write_integration.py` 或 `test_rewrite_writer.py`(追加)

**Interfaces:**
- Consumes: `classify_node_type(title, content)`(`zhibiao.services.tender_node_classifier`),6 个 `query_*_text`,`query_staff_text`。
- Produces: `_collect_credit_sections(company_id: int | None, node_type: str, catalogue_title: str = "") -> str`(非空时拼 `## 企业资信材料(已查询,可直接采用)\n...`)。

- [ ] **Step 1: Write the failing test**

在 `backend/zhibiao/tests/test_write_integration.py` 追加(仅验证映射与容错,不打 LLM):

```python
class TestCollectCreditSections(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="技术标测试库")

    def test_personnel_calls_staff(self):
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        text = _collect_credit_sections(self.lib.id, "personnel", "拟派项目人员")
        # 无人员数据 → 返回空或含"未找到",不抛错
        self.assertIsInstance(text, str)

    def test_none_company_returns_empty(self):
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        self.assertEqual(_collect_credit_sections(None, "qualification", "资质"), "")

    def test_technical_node_no_force(self):
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        self.assertEqual(_collect_credit_sections(self.lib.id, "technical", "施工方案"), "")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python manage.py test zhibiao.tests.test_write_integration -v 1`
Expected: FAIL(`_collect_credit_sections` 不存在)。

- [ ] **Step 3: Implement**

`copilot_tech_writer.py`:

```python
from zhibiao.services.tender_node_classifier import classify_node_type
from zhibiao.copilot_tools.company_tools import query_company_basic_text
from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
from zhibiao.copilot_tools.performance_tools import query_performance_text
from zhibiao.copilot_tools.patent_tools import query_patents_text
from zhibiao.copilot_tools.honor_tools import query_honors_text
from zhibiao.copilot_tools.finance_tools import query_finance_text
from zhibiao.copilot_tools.staff_tools import query_staff_text


def _collect_credit_sections(company_id: int | None, node_type: str, catalogue_title: str = "") -> str:
    """阶段1 材料组装:按节点类型确定性取企业硬事实,拼为 prompt 段。

    qualification→资质+公司概览;performance→业绩;personnel→人员;patents→专利;
    honors→荣誉;management→人员+资质;finance→财务;technical/other→不强取。
    无 company_id 或节点类型不需要硬事实时返回空串。
    """
    if not company_id:
        return ""
    if not node_type:
        node_type = classify_node_type(catalogue_title, "")
    sections = []
    try:
        if node_type in ("qualification", "management"):
            q = query_qualifications_text(company_id)
            if q and "未找到" not in q:
                sections.append("## 资质证书(资信库查询结果,可直接采用)\n" + q)
        if node_type in ("performance",):
            p = query_performance_text(company_id)
            if p and "未找到" not in p:
                sections.append("## 项目业绩(资信库查询结果,可直接采用)\n" + p)
        if node_type in ("personnel", "management"):
            s = query_staff_text(company_id)
            if s and "未找到" not in s:
                sections.append("## 企业人员信息(资信库查询结果,可直接采用)\n" + s)
        if node_type == "patents":
            pt = query_patents_text(company_id)
            if pt and "未找到" not in pt:
                sections.append("## 专利(资信库查询结果,可直接采用)\n" + pt)
        if node_type == "honors":
            h = query_honors_text(company_id)
            if h and "未找到" not in h:
                sections.append("## 荣誉证书(资信库查询结果,可直接采用)\n" + h)
        if node_type == "finance":
            f = query_finance_text(company_id)
            if f and "未找到" not in f:
                sections.append("## 财务文件(资信库查询结果,可直接采用)\n" + f)
    except Exception:
        logger.warning(f"[tech_writer] 资信材料查询失败,跳过注入: {catalogue_title}")
        return ""
    if not sections:
        return ""
    return "\n\n## 企业资信材料(已查询,可直接采用)\n" + "\n\n".join(sections)
```

在 `_run_stream_write` 中把 `staff_section = _collect_staff_section(company_id)` 替换为基于节点类型的调用(需把 node_type 或 catalogue_title 传进来;`_run_stream_write` 现无 node_type,可在上层先 `classify_node_type(catalogue_title, chapter_context or "")` 算好传入)。

在 `_build_stream_system_prompt` 加硬事实约束:

```python
- 企业硬事实(资质/业绩/专利/荣誉/财务/人员证书编号与有效期)只能采用随附「企业资信材料」或已检索资料;未提供的标 [待补充],不得编造。
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python manage.py test zhibiao.tests.test_write_integration -v 1`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add backend/zhibiao/copilot_tech_writer.py backend/zhibiao/tests/test_write_integration.py
git commit -m "feat: 技术标 stream 阶段1 按节点类型确定性注入资信硬事实"
```

---

### Task 6: 检索结果引用来源约束进 prompt(收尾)

**Files:**
- Modify: `backend/zhibiao/copilot_tools/tech_tools.py`(`_format_knowledge_results` 末尾加提示)

**Interfaces:**
- Consumes: 现有检索结果格式化。
- Produces: 格式化文本末尾追加引用约束句。

- [ ] **Step 1: Write the failing test**

在 `test_tech_tools.py` 追加:

```python
    def test_format_includes_source_constraint(self):
        from zhibiao.copilot_tools.tech_tools import _format_knowledge_results
        out = _format_knowledge_results([
            {"data_text": "工艺描述", "heading": "", "score": 0.9,
             "doc_id": "1", "chunk_order": 0}])
        self.assertIn("编造", out)
        self.assertIn("待补充", out)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && python manage.py test zhibiao.tests.test_tech_tools -v 1`
Expected: FAIL(断言"编造"不在输出中)。

- [ ] **Step 3: Implement**

`_format_knowledge_results` 末尾返回前追加一行:

```python
    formatted.append("提示: 以上资料可改写润色后采用,但不得自行编造其中的具体数字、证书编号、有效期等事实;未出现的具体事实一律标 [待补充]。")
    return "\n".join(formatted)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && python manage.py test zhibiao.tests.test_tech_tools -v 1`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add backend/zhibiao/copilot_tools/tech_tools.py backend/zhibiao/tests/test_tech_tools.py
git commit -m "feat: 知识库检索结果加引用来源约束提示"
```

---

## Self-Review 结果

- **Spec 覆盖**:§4.1→Task2;§4.2→Task4;§4.3→Task5;§4.4.1→Task1;§4.4.2→Task3;§4.4.3→Task1;§4.4.4→Task6。§8 决策(默认)均已落入对应 Task。全链 reranker 接入点取 `HybridSearcher.search` 内(Task1),权重环境变量(Task1)。✓
- **占位扫描**:无 TBD/TODO;每步含真实代码与命令。
- **类型一致性**:`query_*_text` 命名全链统一;`create_tech_tools(collection_names, gallery_id, company_id=None)` 在所有引用点更新;`drop_tender_doc_results` 两处调用签名一致。
- **已注明需执行时 grep 确认的调用点**:`create_tech_tools` 其它调用方、`_run_stream_write` 的 node_type 传递链路——计划中已显式提示。
