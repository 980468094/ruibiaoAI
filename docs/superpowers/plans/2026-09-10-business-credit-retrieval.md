# 商务标资信材料检索链路重构 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把商务标正文编写的资信材料检索从"LLM 驱动的两阶段转录"改为"确定性直查 + 材料占位符回填"，消除图片 URL 转录失真、补齐 `OtherMaterial` 召回缺口、修掉过滤参数错位。

**Architecture:** 新增三个纯函数模块（`credit_index` 归一化材料条目、`credit_routing` 路由加权 + n-gram 打分、`credit_digest` Top-K 选取与占位符回填），`copilot_writer` 删除 LLM researcher 阶段改为直调 digest，模型只输出 `[[M1]]` 占位符、URL 由代码回填。

**Tech Stack:** Django 6.0.3 / Python 3.12 / Django `TestCase`（无 pytest）/ Copilot SDK / MiniMax 上游

## Global Constraints

- 工作目录：所有命令在 `backend/` 下执行
- 测试运行方式：`.venv/Scripts/python.exe manage.py test <module>`（项目无 pytest/conftest）
- 中文输出环境：跑任何打印脚本前设 `PYTHONIOENCODING=utf-8`
- **不引入新依赖**（spec 第 6 节）：尤其不引入 jieba
- **不修改 `knowledge_base/retrieval/`**（含 `BM25Reranker`）
- **不改动资信库数据**（spec 第 6 节）：只做只读容错
- **打分只用表单名称字段**：上传文件原始文件名不参与检索，`file_url` 仅用于回填
- 新建模块在 `zhibiao/copilot_tools/`，测试在 `zhibiao/tests/`

---

### Task 1: `credit_index.py` — 材料条目池

**Files:**
- Create: `zhibiao/copilot_tools/credit_index.py`
- Test: `zhibiao/tests/test_credit_index.py`

**Interfaces:**
- Consumes: `credit_library.models`（9 个模型）、`.base.get_file_url`
- Produces:
  - `MaterialItem`（frozen dataclass，字段：`key: str`、`category: str`、`title: str`、`number: str`、`type_label: str`、`valid_to: date | None`、`purpose: str`、`content_excerpt: str`、`file_url: str`、`search_text: str`）
  - `build_index(company_id: int) -> list[MaterialItem]`
  - `_denoise_title(raw: str) -> str`
  - `clear_index_cache() -> None`
  - category 取值：`company` / `qualification` / `personnel` / `staff_certificate` / `performance` / `finance` / `honor` / `patent` / `other_material`

- [ ] **Step 1: 写失败的测试**

创建 `zhibiao/tests/test_credit_index.py`：

```python
"""credit_index 单元测试：材料归一化、名称去噪、索引缓存。"""
from datetime import date

from django.test import TestCase

from credit_library.models import (
    CreditLibrary, CompanyInfo, Qualification, OtherMaterial, FinanceFile,
)
from zhibiao.copilot_tools.credit_index import (
    build_index, clear_index_cache, _denoise_title,
)


class TestDenoiseTitle(TestCase):
    def test_strips_image_extension(self):
        self.assertEqual(_denoise_title("一般纳税人证明.png"), "一般纳税人证明")

    def test_strips_pdf_extension(self):
        self.assertEqual(_denoise_title("2023年财务审计报告.pdf"), "2023年财务审计报告")

    def test_strips_batch_suffix(self):
        self.assertEqual(_denoise_title("试验合格证书]6"), "试验合格证书")

    def test_strips_both(self):
        self.assertEqual(_denoise_title("型式试验报告]12.png"), "型式试验报告")

    def test_leaves_clean_title_untouched(self):
        self.assertEqual(_denoise_title("质量管理体系认证证书"), "质量管理体系认证证书")

    def test_empty(self):
        self.assertEqual(_denoise_title(""), "")


class TestBuildIndex(TestCase):
    def setUp(self):
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="测试资信库")

    def _company(self, **kw):
        defaults = dict(
            library=self.lib, company_name="测试公司", legal_person="张三",
            established_at=date(2020, 1, 1), unified_social_credit_code="91110000MA0000000X",
            enterprise_type="2",
        )
        defaults.update(kw)
        return CompanyInfo.objects.create(**defaults)

    def test_empty_for_missing_library(self):
        self.assertEqual(build_index(999999), [])

    def test_empty_for_falsy_company_id(self):
        self.assertEqual(build_index(0), [])

    def test_company_item_key_and_category(self):
        self._company()
        items = build_index(self.lib.id)
        company = [i for i in items if i.category == "company"]
        self.assertEqual(len(company), 1)
        self.assertTrue(company[0].key.startswith("company:"))
        self.assertEqual(company[0].title, "测试公司")

    def test_qualification_denoised_and_keyed(self):
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="ISO9001质量管理体系", valid_from=date(2023, 1, 1),
            valid_to=date(2027, 1, 1),
        )
        items = build_index(self.lib.id)
        quals = [i for i in items if i.category == "qualification"]
        self.assertEqual(len(quals), 1)
        self.assertTrue(quals[0].key.startswith("qualification:"))
        self.assertEqual(quals[0].title, "质量管理体系认证证书")
        self.assertIn("质量管理体系认证证书", quals[0].search_text)

    def test_other_material_included_with_denoised_title(self):
        OtherMaterial.objects.create(
            library=self.lib, title="一般纳税人证明.png", number="001",
            o_type="其他", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            content="国家税务总局证明",
        )
        items = build_index(self.lib.id)
        others = [i for i in items if i.category == "other_material"]
        self.assertEqual(len(others), 1)
        self.assertEqual(others[0].title, "一般纳税人证明")
        self.assertTrue(others[0].key.startswith("other_material:"))

    def test_finance_type_label_reverse_lookup(self):
        """file_type 存 key '1'，type_label 必须是中文 '审计报告'。"""
        FinanceFile.objects.create(
            library=self.lib, file_name="2023年财务审计报告.pdf", file_type="1",
        )
        items = build_index(self.lib.id)
        fins = [i for i in items if i.category == "finance"]
        self.assertEqual(len(fins), 1)
        self.assertEqual(fins[0].type_label, "审计报告")
        self.assertEqual(fins[0].title, "2023年财务审计报告")
        self.assertIn("审计报告", fins[0].search_text)

    def test_content_excerpt_capped_at_200(self):
        OtherMaterial.objects.create(
            library=self.lib, title="检测报告", number="",
            o_type="质量检测报告类", valid_from=date(2020, 1, 1),
            valid_to=date(2099, 1, 1), content="报告编号：00901 " * 100,
        )
        items = build_index(self.lib.id)
        other = [i for i in items if i.category == "other_material"][0]
        self.assertLessEqual(len(other.content_excerpt), 200)
        self.assertIn("报告编号", other.search_text)

    def test_cache_avoids_second_query(self):
        self._company()
        build_index(self.lib.id)
        with self.assertNumQueries(0):
            build_index(self.lib.id)

    def test_clear_cache_forces_refetch(self):
        self._company()
        build_index(self.lib.id)
        clear_index_cache()
        with self.assertNumQueries(1):
            build_index(self.lib.id)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_credit_index -v 2
```

Expected: FAIL — `ModuleNotFoundError: No module named 'zhibiao.copilot_tools.credit_index'`

- [ ] **Step 3: 实现 `credit_index.py`**

创建 `zhibiao/copilot_tools/credit_index.py`：

```python
"""商务标资信材料索引。

把 9 类资信数据归一为可打分的 MaterialItem 列表。

关键约定：打分只用**表单名称字段**（title/type_label/purpose/content_excerpt），
上传文件的原始文件名**不参与检索**——file_url 仅用于正文回填。
名称字段被录入为文件名属数据问题，这里只做去噪止损。
"""
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Optional

from credit_library.models import (
    CreditLibrary, CompanyInfo, Qualification, Performance, FinanceFile,
    Staff, StaffCertificate, HonorCertificate, Patent, OtherMaterial,
)
from .base import get_file_url

logger = logging.getLogger(__name__)

# 文件扩展名（FinanceFile.file_name 实测含 '2023年财务审计报告.pdf'）
_EXT_RE = re.compile(
    r'\.(png|jpe?g|gif|bmp|webp|tiff?|pdf|docx?|xlsx?|pptx?)$', re.IGNORECASE
)
# 批传残留序号（'试验合格证书]6'）
_BATCH_SUFFIX_RE = re.compile(r'\]\d+$')

_CONTENT_EXCERPT_LEN = 200
_CACHE_TTL_SECONDS = 600


@dataclass(frozen=True)
class MaterialItem:
    """归一化后的资信材料条目。"""
    key: str            # 稳定标识，如 "qualification:123"
    category: str       # 见模块 docstring
    title: str          # 去噪后的名称
    number: str
    type_label: str     # choices 反查后的中文类型
    valid_to: Optional[date]
    purpose: str
    content_excerpt: str
    file_url: str
    search_text: str    # title + type_label + purpose + content_excerpt


def _denoise_title(raw: str) -> str:
    """剥掉文件扩展名与批传序号残留。

    '一般纳税人证明.png' -> '一般纳税人证明'
    '试验合格证书]6'      -> '试验合格证书'
    '型式试验报告]12.png' -> '型式试验报告'
    """
    t = (raw or "").strip()
    t = _BATCH_SUFFIX_RE.sub("", t).strip()
    t = _EXT_RE.sub("", t).strip()
    t = _BATCH_SUFFIX_RE.sub("", t).strip()
    return t


def _excerpt(text: str, limit: int = _CONTENT_EXCERPT_LEN) -> str:
    return (text or "").strip()[:limit]


def _make_item(
    *, key: str, category: str, title: str, number: str = "",
    type_label: str = "", valid_to: Optional[date] = None, purpose: str = "",
    content: str = "", file_url: str = "",
) -> MaterialItem:
    """构造条目并拼 search_text。search_text 顺序即字段重要度顺序。"""
    title = _denoise_title(title)
    content_excerpt = _excerpt(content)
    search_text = " ".join(
        p for p in (title, type_label, purpose, content_excerpt) if p
    )
    return MaterialItem(
        key=key, category=category, title=title, number=(number or "").strip(),
        type_label=type_label, valid_to=valid_to, purpose=purpose or "",
        content_excerpt=content_excerpt, file_url=file_url, search_text=search_text,
    )


# ── 各类材料归一 ──────────────────────────────────────────────


def _company_items(library) -> list[MaterialItem]:
    items = []
    for c in CompanyInfo.objects.filter(library=library):
        items.append(_make_item(
            key=f"company:{c.id}", category="company",
            title=c.company_name or "营业执照", number=c.unified_social_credit_code or "",
            type_label="企业基本信息",
            content=c.business_scope or "",
            file_url=get_file_url(c.file_list),
        ))
    return items


def _qualification_items(library) -> list[MaterialItem]:
    items = []
    qs = Qualification.objects.filter(library=library, is_enabled=True)
    for q in qs:
        items.append(_make_item(
            key=f"qualification:{q.id}", category="qualification",
            title=q.name, number=q.number or "", type_label=q.q_type or "",
            valid_to=q.valid_to, purpose=q.purpose or "",
            content=(q.ocr_result or ""), file_url=get_file_url(q.file_list),
        ))
    return items


def _performance_items(library) -> list[MaterialItem]:
    items = []
    qs = Performance.objects.filter(library=library, is_enabled=True)
    for p in qs:
        items.append(_make_item(
            key=f"performance:{p.id}", category="performance",
            title=p.contract_name, number="",
            type_label=p.project_category or "项目业绩",
            valid_to=None,
            purpose=p.project_overview or "",
            content=f"甲方:{p.party_a_name or ''} 金额:{p.contract_amount_10k}万元 "
                    f"地点:{p.project_location or ''} 设备:{p.core_equipment or ''}",
            file_url=get_file_url(p.file_list),
        ))
    return items


def _finance_items(library) -> list[MaterialItem]:
    items = []
    qs = FinanceFile.objects.filter(library=library, is_enabled=True)
    for f in qs:
        # file_type 存的是 choices key（实测全为 '1'），必须反查为中文 label，
        # 否则按中文过滤/打分永远不命中
        type_label = f.get_file_type_display() if hasattr(f, "get_file_type_display") else ""
        items.append(_make_item(
            key=f"finance:{f.id}", category="finance",
            title=f.file_name, number=f.certificate_no or "",
            type_label=type_label or "", valid_to=f.validity_end,
            content=(f.ocr_result or ""), file_url=get_file_url(f.file_list),
        ))
    return items


def _honor_items(library) -> list[MaterialItem]:
    items = []
    qs = HonorCertificate.objects.filter(library=library, is_enabled=True)
    for h in qs:
        items.append(_make_item(
            key=f"honor:{h.id}", category="honor",
            title=h.name, number=h.number or "", type_label=h.h_type or "",
            valid_to=h.valid_to, purpose=h.purpose or "",
            content=(h.ocr_result or ""), file_url=get_file_url(h.file_list),
        ))
    return items


def _patent_items(library) -> list[MaterialItem]:
    items = []
    qs = Patent.objects.filter(library=library, is_enabled=True)
    for p in qs:
        items.append(_make_item(
            key=f"patent:{p.id}", category="patent",
            title=p.name, number=p.patent_no or "",
            type_label=p.certificate_type or "", valid_to=p.valid_to,
            purpose=p.purpose or "", content=(p.ocr_result or ""),
            file_url=get_file_url(p.file_list),
        ))
    return items


def _other_material_items(library) -> list[MaterialItem]:
    """其他材料（实测 39 条原先无任何查询入口）。"""
    items = []
    qs = OtherMaterial.objects.filter(library=library, is_enabled=True)
    for o in qs:
        items.append(_make_item(
            key=f"other_material:{o.id}", category="other_material",
            title=o.title or _excerpt(o.content, 40),
            number=o.number or "", type_label=o.o_type or "",
            valid_to=o.valid_to, content=(o.content or o.ocr_result or ""),
            file_url=get_file_url(o.file_list),
        ))
    return items


def _staff_certificate_items(library) -> list[MaterialItem]:
    """人员证书。经 staff 反向关联取所属人员姓名，便于按人检索。"""
    items = []
    qs = StaffCertificate.objects.filter(
        staff__library=library, is_enabled=True
    ).select_related("staff")
    for c in qs:
        staff = c.staff
        owner = getattr(staff, "name", "") or ""
        position = getattr(staff, "position", "") or ""
        items.append(_make_item(
            key=f"staff_certificate:{c.id}", category="staff_certificate",
            title=c.name or c.certificate_type or "人员证书",
            number="", type_label=c.certificate_type or "",
            valid_to=None, purpose=f"{owner} {position}".strip(),
            content=(c.ocr_result or ""), file_url=get_file_url(c.file_list),
        ))
    return items


# ── 索引构建与缓存 ────────────────────────────────────────────


_CACHE: dict[int, tuple[float, list[MaterialItem]]] = {}


def clear_index_cache() -> None:
    _CACHE.clear()


def _cache_get(company_id: int) -> Optional[list[MaterialItem]]:
    hit = _CACHE.get(company_id)
    if not hit:
        return None
    ts, items = hit
    if time.monotonic() - ts > _CACHE_TTL_SECONDS:
        _CACHE.pop(company_id, None)
        return None
    return items


def _cache_set(company_id: int, items: list[MaterialItem]) -> None:
    _CACHE[company_id] = (time.monotonic(), items)


def build_index(company_id: int) -> list[MaterialItem]:
    """构建（或取缓存的）资信材料索引。

    TTL 10 分钟内复用，避免每章重复拉全表；库数据增删改在 TTL 过期后自动生效。
    任何异常均返回空列表，不向调用方抛错。
    """
    if not company_id:
        return []
    cached = _cache_get(company_id)
    if cached is not None:
        return cached
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        logger.warning(f"[credit_index] 资信库不存在: {company_id}")
        return []

    items: list[MaterialItem] = []
    for builder in (
        _company_items, _qualification_items, _performance_items,
        _finance_items, _honor_items, _patent_items,
        _other_material_items, _staff_certificate_items,
    ):
        try:
            items.extend(builder(library))
        except Exception as e:
            logger.warning(f"[credit_index] {builder.__name__} 构建失败，跳过: {e}")

    _cache_set(company_id, items)
    logger.info(f"[credit_index] 资信库 {company_id} 索引 {len(items)} 条")
    return items
```

- [ ] **Step 4: 跑测试确认通过**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_credit_index -v 2
```

Expected: PASS（全绿）

- [ ] **Step 5: 对真实库做一次人工核验**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','application.settings'); django.setup()
from zhibiao.copilot_tools.credit_index import build_index
from collections import Counter
for cid in (1, 7):
    items = build_index(cid)
    print(f'=== company_id={cid}: {len(items)} 条 ===')
    print(dict(Counter(i.category for i in items)))
    for i in items:
        if i.category in ('other_material','staff_certificate','finance'):
            print(f'  [{i.category}] {i.title!r} | {i.type_label!r} | {i.key}')
"
```

Expected: `company_id=1` 约 390 条（含 39 条 `other_material`、12 条 `finance`）；`company_id=7` 约 30 条。`other_material` 与 `staff_certificate` 两类必须非空。**把输出贴给需求方确认。**

- [ ] **Step 6: 提交**

```bash
git add zhibiao/copilot_tools/credit_index.py zhibiao/tests/test_credit_index.py
git commit -m "feat: 新增资信材料索引 credit_index（含名称去噪与索引缓存）"
```

---

### Task 2: `credit_routing.py` — 路由词表 + n-gram 打分

**Files:**
- Create: `zhibiao/copilot_tools/credit_routing.py`
- Test: `zhibiao/tests/test_credit_routing.py`

**Interfaces:**
- Consumes: Task 1 的 `MaterialItem`
- Produces:
  - `CATEGORY_KEYWORDS: dict[str, list[str]]`
  - `route_categories(query_text: str) -> set[str]`
  - `score_items(title: str, context_text: str, items: list[MaterialItem]) -> list[tuple[MaterialItem, float]]`（按分数降序）
  - `_ngrams(text: str, n: int) -> set[str]`
  - `REAL_BUSINESS_TITLES: list[str]`（测试模块导出，供 Step 5 对照表使用）

**设计要点：** 路由**只做加权、不做硬过滤**——词表未覆盖时退化为纯 n-gram 打分，保证不会一条不取。

- [ ] **Step 1: 写失败的测试**

创建 `zhibiao/tests/test_credit_routing.py`：

```python
"""credit_routing 单元测试：路由词表与 n-gram 打分。

词表回归用生产库实测的 42 条真实商务标章节标题。
"""
from datetime import date

from django.test import TestCase

from zhibiao.copilot_tools.credit_index import MaterialItem
from zhibiao.copilot_tools.credit_routing import (
    route_categories, score_items, _ngrams,
)

# 生产库 zd_bid_doc 实测的真实商务标章节标题（去重后）
REAL_BUSINESS_TITLES = [
    "ISO14001环境管理体系认证证书", "ISO45001职业健康安全管理体系认证证书",
    "ISO9001质量管理体系认证证书", "业绩", "业绩汇总表", "业绩证明材料",
    "主要元器件及控制设备等部件质量", "仪器仪表及二次回路材质、性能及加工工艺",
    "价格标", "体系认证", "体系认证证书", "厂房和车间情况说明", "厂房和车间环境",
    "响应承诺函", "售后服务", "售后服务承诺", "商务技术标", "商务条款偏离表",
    "对应发票", "封面", "工装设备", "工装设备清单", "应急响应时间承诺",
    "开标一览表", "技术条款偏离表", "技术规范响应情况", "技术规范响应证明材料",
    "投标函", "提供中标设备基础图的响应承诺函", "柜体及母线材质、性能及加工工艺",
    "生产线及工艺流程", "生产线及工艺流程说明", "索引表", "组部件、配套件及材质",
    "设备配置说明一览表", "试验设备与试验能力", "试验设备型式试验能力证明",
    "资源实力", "资源实力证明材料", "销售合同", "销售合同及对应发票",
    "资格证明材料审查包",
]


def _item(title, category="qualification", type_label="", valid_to=None):
    return MaterialItem(
        key=f"{category}:1", category=category, title=title, number="",
        type_label=type_label, valid_to=valid_to, purpose="",
        content_excerpt="", file_url="http://x/y.jpg",
        search_text=f"{title} {type_label}".strip(),
    )


class TestNgrams(TestCase):
    def test_bigrams(self):
        self.assertEqual(_ngrams("体系认证", 2), {"体系", "系认", "认证"})

    def test_trigrams(self):
        self.assertEqual(_ngrams("体系认证", 3), {"体系认", "系认证"})

    def test_whitespace_ignored(self):
        self.assertEqual(_ngrams("体系 认证", 2), {"体系", "系认", "认证"})

    def test_short_text_falls_back_to_whole(self):
        self.assertEqual(_ngrams("证", 2), {"证"})

    def test_empty(self):
        self.assertEqual(_ngrams("", 2), set())


class TestRouteCategories(TestCase):
    def test_体系认证_routes_to_qualification(self):
        """回归点：'体系认证' 在原 classify_node_type 里落 other。"""
        self.assertIn("qualification", route_categories("体系认证"))

    def test_iso_env_cert_routes_to_qualification(self):
        """回归点：'ISO14001环境管理体系认证证书' 原被'管理体系'误吞成 management。"""
        self.assertIn("qualification", route_categories("ISO14001环境管理体系认证证书"))

    def test_资格证明材料审查包_routes_to_qualification(self):
        self.assertIn("qualification", route_categories("资格证明材料审查包"))

    def test_业绩_routes_to_performance(self):
        self.assertIn("performance", route_categories("业绩证明材料"))

    def test_销售合同及对应发票_routes_to_performance(self):
        self.assertIn("performance", route_categories("销售合同及对应发票"))

    def test_型式试验能力证明_routes_to_other_material(self):
        self.assertIn("other_material", route_categories("试验设备型式试验能力证明"))

    def test_资源实力_routes_to_multi(self):
        cats = route_categories("资源实力证明材料")
        self.assertTrue({"qualification", "personnel", "performance"} & cats)

    def test_unknown_title_returns_empty(self):
        self.assertEqual(route_categories("封面"), set())

    def test_all_real_titles_route_without_error(self):
        """41 条真实标题全跑一遍，不得抛异常。"""
        for t in REAL_BUSINESS_TITLES:
            route_categories(t)


class TestScoreItems(TestCase):
    def test_体系认证_ranks_matching_type_higher(self):
        items = [
            _item("质量管理体系认证证书", type_label="体系认证"),
            _item("营业执照", type_label="许可执照类"),
        ]
        ranked = score_items("体系认证", "", items)
        self.assertEqual(ranked[0][0].title, "质量管理体系认证证书")

    def test_营业执照_matches_company_item(self):
        items = [
            _item("营业执照", category="company", type_label="企业基本信息"),
            _item("型式试验报告", category="other_material", type_label="质量检测报告类"),
        ]
        ranked = score_items("营业执照", "", items)
        self.assertEqual(ranked[0][0].category, "company")

    def test_empty_items(self):
        self.assertEqual(score_items("体系认证", "", []), [])

    def test_no_match_still_returns_all_items(self):
        """路由与 n-gram 都不中时仍返回全部条目，由上层预算截断。"""
        items = [_item("完全不相关的东西"), _item("另一个无关材料")]
        self.assertEqual(len(score_items("封面", "", items)), 2)

    def test_context_text_contributes(self):
        items = [
            _item("型式试验合格证书", category="other_material"),
            _item("营业执照", category="company"),
        ]
        ranked = score_items("证明材料", "需要附型式试验报告", items)
        self.assertEqual(ranked[0][0].category, "other_material")

    def test_expired_item_ranked_below_valid_peer(self):
        items = [
            _item("体系认证证书A", type_label="体系认证", valid_to=date(2020, 1, 1)),
            _item("体系认证证书B", type_label="体系认证", valid_to=date(2099, 1, 1)),
        ]
        ranked = score_items("体系认证", "", items)
        self.assertEqual(ranked[0][0].title, "体系认证证书B")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_credit_routing -v 2
```

Expected: FAIL — `ModuleNotFoundError: No module named 'zhibiao.copilot_tools.credit_routing'`

- [ ] **Step 3: 实现 `credit_routing.py`**

创建 `zhibiao/copilot_tools/credit_routing.py`：

```python
"""商务标资信材料的路由加权与本地 n-gram 打分。

为什么不复用 knowledge_base 的 BM25Reranker：其 _tokenize 用
re.findall(r'[\\u4e00-\\u9fff]+', text) 把**整段连续中文当成一个 token**，
标题 'ISO14001环境管理体系认证证书' 会切成 '环境管理体系认证证书' 整体，
无法与库中 '质量管理体系认证证书' 匹配。它面向长文本块设计，不适用于
短标题↔短材料名。故此处自建 2-gram/3-gram 重叠打分，无新依赖。

设计约束：路由**只做加权、不做硬过滤**——词表未覆盖时退化为纯 n-gram
打分，保证不会一条不取。
"""
import re
from datetime import date

from .credit_index import MaterialItem

# 章节标题/模板文本 → 材料类别关键词表。
# 依据生产库实测的 41 条真实商务标章节标题重建，覆盖原 classify_node_type
# 落 other 的项（体系认证/资源实力/资格证明材料/型式试验能力/销售合同及发票）。
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "company": [
        "营业执照", "企业基本信息", "公司概况", "公司简介", "企业简介",
        "开户许可", "基本存款账户", "法人签章", "公章",
    ],
    "qualification": [
        "资质", "资格", "体系认证", "管理体系", "认证证书", "许可证",
        "许可执照", "ISO", "CNAS", "资信等级", "信用等级", "资信证明",
        "资格证明材料", "证明文件", "安标", "型式认可", "安全生产许可证",
        "资格证明材料审查包",
    ],
    "personnel": [
        "人员", "项目经理", "负责人", "技术负责人", "拟派", "拟投入",
        "项目班子", "人员配备", "人员配置", "授权代表", "法定代表人",
        "身份证明", "职称", "执业", "社保", "组织架构", "资源实力",
    ],
    "performance": [
        "业绩", "类似项目", "工程业绩", "合同", "销售合同", "供货业绩",
        "业绩证明", "发票", "中标通知", "验收", "资源实力",
    ],
    "finance": [
        "财务", "审计报告", "审计", "纳税", "完税", "财务报表",
        "资产负债表", "利润表", "现金流量表", "银行资信",
    ],
    "honor": [
        "荣誉", "获奖", "奖项", "表彰", "先进", "优秀", "示范",
        "守合同重信用", "专精特新", "高新技术",
    ],
    "patent": [
        "专利", "知识产权", "软件著作权", "软著", "发明", "实用新型",
        "外观设计",
    ],
    "other_material": [
        "检测报告", "试验报告", "型式试验", "试验合格", "合格证", "检验",
        "质量检测", "产品认证", "试验能力", "试验设备", "仪器仪表",
        "材质", "性能", "工艺", "工装设备", "生产线", "厂房", "车间",
        "一般纳税人", "信用中国", "裁判文书", "经营异常", "失信",
    ],
    "staff_certificate": [
        "人员证书", "执业资格", "职业资格", "建造师", "工程师", "证件",
    ],
}

# 字段权重：title 最高，content_excerpt 最低
_FIELD_WEIGHTS = {
    "title": 1.0,
    "type_label": 0.5,
    "purpose": 0.3,
    "content_excerpt": 0.2,
}
_GRAM_WEIGHTS = {2: 1.0, 3: 1.6}   # 3-gram 命中比 2-gram 更有信息量
_TITLE_QUERY_WEIGHT = 2.0          # 章节标题比模板正文更重要
_CONTEXT_QUERY_WEIGHT = 1.0
_ROUTE_BOOST = 1.5                 # 路由命中类别的加权
_VALID_BONUS = 0.1                 # 未过期条目的轻微加权
_EXPIRED_PENALTY = 0.9             # 已过期条目降权（不剔除）
_ROUTE_FLOOR = 0.01                # 路由命中但无字面重叠时的基准分

_WS_RE = re.compile(r"\s+")


def _ngrams(text: str, n: int) -> set[str]:
    """生成字符 n-gram。去空白、转小写；文本短于 n 时退化为整串。"""
    t = _WS_RE.sub("", (text or "").lower())
    if not t:
        return set()
    if len(t) < n:
        return {t}
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def _overlap(query_grams: set[str], doc_text: str) -> float:
    """query n-gram 在 doc_text 中的命中比例。"""
    if not query_grams:
        return 0.0
    doc = _WS_RE.sub("", (doc_text or "").lower())
    if not doc:
        return 0.0
    hit = sum(1 for g in query_grams if g in doc)
    return hit / len(query_grams)


def route_categories(query_text: str) -> set[str]:
    """按关键词表判定材料类别。不做硬过滤，仅作打分加权来源。"""
    text = query_text or ""
    if not text:
        return set()
    lower = text.lower()
    hit: set[str] = set()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in lower:
                hit.add(category)
                break
    return hit


def score_items(
    title: str, context_text: str, items: list[MaterialItem],
) -> list[tuple[MaterialItem, float]]:
    """对全部条目打分，按分数降序返回 (item, score)。

    章节标题权重高于 context_text（模板/写作要点）。分数可为 0；不做任何
    过滤，保证不会一条不取，由调用方按预算截断。
    """
    if not items:
        return []
    title_grams = {n: _ngrams(title, n) for n in _GRAM_WEIGHTS}
    ctx_grams = {n: _ngrams(context_text, n) for n in _GRAM_WEIGHTS}
    routed = route_categories(f"{title}\n{context_text}")
    today = date.today()

    scored: list[tuple[MaterialItem, float]] = []
    for item in items:
        # 查询侧权重：标题 > context
        score = 0.0
        for n, gram_weight in _GRAM_WEIGHTS.items():
            score += gram_weight * (
                _TITLE_QUERY_WEIGHT * _overlap(title_grams[n], item.search_text)
                + _CONTEXT_QUERY_WEIGHT * _overlap(ctx_grams[n], item.search_text)
            )
        # 字段侧权重：title > type_label > purpose > content_excerpt
        for field_name, field_weight in _FIELD_WEIGHTS.items():
            doc_text = getattr(item, field_name, "") or ""
            if not doc_text:
                continue
            field_score = 0.0
            for n, gram_weight in _GRAM_WEIGHTS.items():
                q_grams = title_grams[n] | ctx_grams[n]
                if q_grams:
                    field_score += gram_weight * _overlap(q_grams, doc_text)
            score += field_weight * field_score

        if item.category in routed:
            score *= _ROUTE_BOOST
            if score == 0:
                score = _ROUTE_FLOOR   # 路由命中但无字面重叠，避免被完全淹没

        if item.valid_to:
            if item.valid_to >= today:
                score += _VALID_BONUS
            else:
                score *= _EXPIRED_PENALTY

        scored.append((item, score))

    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored
```

- [ ] **Step 4: 跑测试确认通过**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_credit_routing -v 2
```

Expected: PASS

- [ ] **Step 5: 产出路由对照表交给需求方确认（关键检查点）**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "
from zhibiao.copilot_tools.credit_routing import route_categories
from zhibiao.tests.test_credit_routing import REAL_BUSINESS_TITLES
for title in REAL_BUSINESS_TITLES:
    cats = sorted(route_categories(title))
    shown = ', '.join(cats) if cats else '(无路由，走 n-gram 兜底)'
    print(f'{title:38s} -> {shown}')
"
```

Expected: 42 行对照表。**把输出贴给需求方，确认词表无误再进 Task 3。** 若某类章节路由明显不对，只改 `CATEGORY_KEYWORDS` 并重跑本步骤与 Step 4。

- [ ] **Step 6: 提交**

```bash
git add zhibiao/copilot_tools/credit_routing.py zhibiao/tests/test_credit_routing.py
git commit -m "feat: 新增资信材料路由词表与 n-gram 打分 credit_routing"
```

---

### Task 3: 工具层修复与 `query_other_materials` 新增

**Files:**
- Modify: `zhibiao/copilot_tools/finance_tools.py`（`_do_query` 的 `file_type` 过滤）
- Modify: `zhibiao/copilot_tools/qualification_tools.py`（description 示例值 + 条数上限）
- Modify: `zhibiao/copilot_tools/honor_tools.py`、`patent_tools.py`（同上）
- Modify: `zhibiao/copilot_tools/company_tools.py`、`staff_tools.py`、`performance_tools.py`（Step 5b：返回上限）
- Create: `zhibiao/copilot_tools/other_material_tools.py`
- Modify: `zhibiao/copilot_tools/__init__.py`（注册第 8 个工具）
- Modify: `zhibiao/tests/test_copilot_tools.py:15-31`（`TestGetBusinessTools` 断言 7 → 8）
- Test: `zhibiao/tests/test_copilot_tools.py`（追加用例）

**Interfaces:**
- Consumes: `credit_library.models.OtherMaterial`、`credit_library.choices.FINANCE_TYPES`、`.base.get_file_url`
- Produces:
  - `query_other_materials`（Tool）、`query_other_materials_text(company_id, o_type=None) -> str`
  - 常量 `_MAX_ITEMS = 50`、`_MAX_CHARS = 8000`（各工具模块内）

- [ ] **Step 1: 写失败的测试**

把 `zhibiao/tests/test_copilot_tools.py:15-31` 的 `TestGetBusinessTools` 整体替换为：

```python
class TestGetBusinessTools(TestCase):
    def test_returns_8_tools(self):
        from zhibiao.copilot_tools import get_business_tools
        tools = get_business_tools()
        self.assertEqual(len(tools), 8)

    def test_includes_other_materials(self):
        from zhibiao.copilot_tools import get_business_tools
        names = [t.name for t in get_business_tools()]
        self.assertIn("query_other_materials", names)

    def test_names_are_unique(self):
        from zhibiao.copilot_tools import get_business_tools
        names = [t.name for t in get_business_tools()]
        self.assertEqual(len(names), len(set(names)))

    def test_all_tools_have_name_description_handler(self):
        from zhibiao.copilot_tools import get_business_tools
        for t in get_business_tools():
            self.assertTrue(t.name)
            self.assertTrue(t.description)
            self.assertIsNotNone(t.handler)
```

在文件末尾追加：

```python
class TestFinanceFileTypeFilter(TestCase):
    """回归点：file_type 存 choices key '1'，按中文 label 过滤原先恒返回 0 条。"""

    def setUp(self):
        from credit_library.models import CreditLibrary, FinanceFile
        self.lib = CreditLibrary.objects.create(name="财务过滤测试库")
        FinanceFile.objects.create(library=self.lib, file_name="审计报告A", file_type="1")
        FinanceFile.objects.create(library=self.lib, file_name="纳税证明B", file_type="5")

    def test_filter_by_chinese_label_matches(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        out = query_finance_text(self.lib.id, "审计报告")
        self.assertIn("审计报告A", out)
        self.assertNotIn("纳税证明B", out)

    def test_filter_by_key_still_works(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        self.assertIn("审计报告A", query_finance_text(self.lib.id, "1"))

    def test_no_filter_returns_all(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        out = query_finance_text(self.lib.id)
        self.assertIn("审计报告A", out)
        self.assertIn("纳税证明B", out)


class TestOtherMaterialTools(TestCase):
    def setUp(self):
        from datetime import date
        from credit_library.models import CreditLibrary, OtherMaterial
        self.lib = CreditLibrary.objects.create(name="其他材料测试库")
        OtherMaterial.objects.create(
            library=self.lib, title="一般纳税人证明.png", number="001", o_type="其他",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        OtherMaterial.objects.create(
            library=self.lib, title="型式试验合格证书", number="", o_type="质量检测报告类",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            content="报告编号：00901-22TAS01P28D32-30097",
        )

    def test_returns_all_materials(self):
        from zhibiao.copilot_tools.other_material_tools import query_other_materials_text
        out = query_other_materials_text(self.lib.id)
        self.assertIn("一般纳税人证明", out)
        self.assertIn("型式试验合格证书", out)

    def test_filter_by_o_type(self):
        from zhibiao.copilot_tools.other_material_tools import query_other_materials_text
        out = query_other_materials_text(self.lib.id, "质量检测报告类")
        self.assertIn("型式试验合格证书", out)
        self.assertNotIn("一般纳税人证明", out)

    def test_missing_library_message(self):
        from zhibiao.copilot_tools.other_material_tools import query_other_materials_text
        self.assertIn("未找到", query_other_materials_text(999999))


class TestResultTruncation(TestCase):
    """回归点：无过滤全量返回实测 65334 字符（约 21.8k tokens）。"""

    def setUp(self):
        from datetime import date
        from credit_library.models import CreditLibrary, Qualification
        self.lib = CreditLibrary.objects.create(name="截断测试库")
        for i in range(60):
            Qualification.objects.create(
                library=self.lib, name=f"证书{i}", number=f"N{i}",
                q_type="体系认证", valid_from=date(2020, 1, 1),
                valid_to=date(2099, 1, 1),
            )

    def test_qualifications_capped(self):
        from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
        out = query_qualifications_text(self.lib.id)
        self.assertLessEqual(len(out), 9000)
        self.assertIn("共 60 条", out)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_copilot_tools -v 2
```

Expected: FAIL — `AssertionError: 7 != 8`、`ModuleNotFoundError: other_material_tools`、`AssertionError: '纳税证明B' unexpectedly found`

- [ ] **Step 3: 修 `finance_tools.py` 的 key/label 双向匹配**

在 `zhibiao/copilot_tools/finance_tools.py` 顶部加：

```python
from django.db.models import Q

from credit_library.choices import FINANCE_TYPES

_MAX_ITEMS = 50
```

把 `_do_query` 中：

```python
    query = FinanceFile.objects.filter(library=library, is_enabled=True)
    if file_type:
        query = query.filter(file_type__icontains=file_type)
    files = query.order_by("-update_datetime")
    if not files.exists():
        type_hint = f"（类型: {file_type}）" if file_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到财务文件信息{type_hint}",
            result_type="success",
        )
```

替换为：

```python
    query = FinanceFile.objects.filter(library=library, is_enabled=True)
    if file_type:
        # file_type 是 choices 字段，DB 存 key（实测全为 '1'）。
        # LLM 通常传中文 label（'审计报告'），必须反查回 key 再过滤，
        # 否则 file_type__icontains='审计报告' 恒命中 0 条。
        needle = file_type.strip()
        keys = [k for k, label in FINANCE_TYPES
                if needle == k or needle in label or label in needle]
        if keys:
            cond = Q()
            for k in keys:
                cond |= Q(file_type=k)
            query = query.filter(cond)
    files = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not files:
        type_hint = f"（类型: {file_type}）" if file_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到财务文件信息{type_hint}",
            result_type="success",
        )
```

- [ ] **Step 4: 改 `qualification_tools.py` 的示例值与条数上限**

在顶部加常量：

```python
_MAX_ITEMS = 50
_MAX_CHARS = 8000
```

把 `q_type` 的 description 从：

```python
        description="资质类型过滤，如'施工资质'、'设计资质'，不传则返回全部",
```

改为：

```python
        description="资质类型过滤，不传则返回全部。取值示例（库中实际值）："
                    "'体系认证'、'许可执照类'、'安全生产许可证'、'AAA资信证明'",
```

把 `quals = query.order_by("-update_datetime")` 与其后的 `if not quals.exists():` 改为：

```python
    total = query.count()
    quals = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not quals:
```

并保留原 `type_hint` + `ToolResult` 返回体不变。最后把 return 处：

```python
    return ToolResult(text_result_for_llm="\n\n".join(parts), result_type="success")
```

替换为：

```python
    header = f"共 {total} 条，已列出前 {len(quals)} 条。\n\n" if total > len(quals) else ""
    body = "\n\n".join(parts)
    return ToolResult(
        text_result_for_llm=header + body[:_MAX_CHARS], result_type="success",
    )
```

- [ ] **Step 5: 给 `honor_tools.py` / `patent_tools.py` 套用同样三处改动**

两文件各加 `_MAX_ITEMS = 50`、`_MAX_CHARS = 8000` 常量；description 示例值改为库中真实值；`order_by` 后加 `[: _MAX_ITEMS]` 并在返回前加 `header` + 字符截断，写法与 Step 4 完全一致。

- `honor_tools.py` 的 `h_type` description 改为：`"荣誉类型过滤，不传则返回全部。取值示例（库中实际值）：'荣誉证书'、'科技与管理奖项'、'行业协会任职'、'守合同重信用'"`
- `patent_tools.py` 的 `cert_type` description 改为：`"专利类型过滤，不传则返回全部。取值示例（库中实际值）：'发明专利'、'实用新型专利'、'软件著作权'、'外观设计专利'"`

- [ ] **Step 5b: 给 `company_tools.py` / `staff_tools.py` / `performance_tools.py` 加同类上限**

spec 3.3 要求「**全部** `query_*` 工具加返回条数/字符上限」。这三个模块数据量当前虽小（实测 `Staff` 4 行、`Performance` 0 行、`CompanyInfo` 2 行），但企业人员数可增长到数百，且 `query_staff` 每条会展开身份证/社保/多份证书链接，体积线性放大，必须一并封顶。

三文件各加常量：

```python
_MAX_ITEMS = 50
_MAX_CHARS = 8000
```

- `staff_tools.py`：把 `staff_list = staff_query.order_by("-update_datetime")` 与其后的 `if not staff_list.exists():` 改为：

```python
    total = staff_query.count()
    staff_list = list(staff_query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not staff_list:
```

  并把结尾的 `return ToolResult(text_result_for_llm="\n\n".join(parts), result_type="success")` 改为：

```python
    header = f"共 {total} 条，已列出前 {len(staff_list)} 条。\n\n" if total > len(staff_list) else ""
    body = "\n\n".join(parts)
    return ToolResult(
        text_result_for_llm=header + body[:_MAX_CHARS], result_type="success",
    )
```

- `performance_tools.py`：同样三处（`order_by` 后加 `[: _MAX_ITEMS]`、`exists()` 改 `if not perfs:`、返回前加 `header` + 截断），变量名为 `perfs`。
- `company_tools.py`：`CompanyInfo` 是 `filter(...).first()` 语义（每库一条），无需条数上限；但 `business_scope` 已截断 300 字符，保持不变，仅确认无回归。

补测：在 `zhibiao/tests/test_copilot_tools.py` 的 `TestResultTruncation` 中追加：

```python
    def test_staff_capped(self):
        from datetime import date
        from credit_library.models import Staff
        for i in range(60):
            Staff.objects.create(
                library=self.lib, name=f"员工{i}", id_number="110101199003071234",
                position="项目经理",
            )
        from zhibiao.copilot_tools.staff_tools import query_staff_text
        out = query_staff_text(self.lib.id)
        self.assertLessEqual(len(out), 9000)
        self.assertIn("共 60 条", out)
```

- [ ] **Step 6: 新建 `other_material_tools.py`**

创建 `zhibiao/copilot_tools/other_material_tools.py`：

```python
"""其他材料查询工具（材料库第 8 类，原先无任何查询入口）。"""
import logging
from typing import Optional

from asgiref.sync import sync_to_async
from pydantic import BaseModel, Field
from copilot.tools import define_tool, ToolResult

from credit_library.models import CreditLibrary, OtherMaterial
from .base import get_file_url

logger = logging.getLogger(__name__)

_MAX_ITEMS = 50
_MAX_CHARS = 8000


class QueryOtherMaterialsParams(BaseModel):
    company_id: int = Field(description="资信库ID")
    o_type: Optional[str] = Field(
        default=None,
        description="材料类型过滤，不传则返回全部。取值示例（库中实际值）："
                    "'质量检测报告类'、'其他'、'银行资信证明'",
    )


def _do_query(company_id: int, o_type: Optional[str] = None) -> ToolResult:
    try:
        library = CreditLibrary.objects.get(id=company_id)
    except CreditLibrary.DoesNotExist:
        return ToolResult(
            text_result_for_llm=f"未找到ID为 {company_id} 的资信库",
            result_type="failure",
        )
    query = OtherMaterial.objects.filter(library=library, is_enabled=True)
    if o_type:
        query = query.filter(o_type__icontains=o_type)
    total = query.count()
    materials = list(query.order_by("-update_datetime")[:_MAX_ITEMS])
    if not materials:
        type_hint = f"（类型: {o_type}）" if o_type else ""
        return ToolResult(
            text_result_for_llm=f"未找到其他材料信息{type_hint}",
            result_type="success",
        )
    parts = []
    for m in materials:
        part = [
            f"【{m.title}】",
            f"  - 类型: {m.o_type or ''}",
            f"  - 编号: {m.number or ''}",
            f"  - 有效期: {m.valid_from} 至 {m.valid_to}",
        ]
        if m.content:
            part.append(f"  - 内容: {m.content[:200]}")
        url = get_file_url(m.file_list)
        if url:
            part.append(f"  - 材料文件: ![]( {url} )")
        parts.append("\n".join(part))
    header = f"共 {total} 条，已列出前 {len(materials)} 条。\n\n" if total > len(materials) else ""
    body = "\n\n".join(parts)
    return ToolResult(
        text_result_for_llm=header + body[:_MAX_CHARS], result_type="success",
    )


def query_other_materials_text(company_id: int, o_type: Optional[str] = None) -> str:
    """同步直查其他材料文本（供阶段1 材料组装直调，不经 copilot 工具层）。"""
    result = _do_query(company_id, o_type)
    return getattr(result, "text_result_for_llm", "") or ""


@define_tool(
    description="查询企业其他材料：质量检测报告、型式试验报告、合格证、一般纳税人证明、"
                "信用查询证明等。包含名称、类型、编号、有效期、内容摘要、材料文件链接。"
                "可通过o_type过滤特定类型",
    skip_permission=True,
    defer="never",
)
async def query_other_materials(params: QueryOtherMaterialsParams) -> ToolResult:
    return await sync_to_async(_do_query)(params.company_id, params.o_type)
```

- [ ] **Step 7: 注册第 8 个工具**

把 `zhibiao/copilot_tools/__init__.py` 改为：

```python
"""商务标 Copilot SDK 工具集

提供 8 个只读数据库查询工具，用于 Copilot SDK 智能体按需获取企业资信数据。
每个工具使用 @define_tool 装饰器定义，Pydantic 模型自动生成 JSON Schema。

使用方式:
    from zhibiao.copilot_tools import get_business_tools
    tools = get_business_tools()
    session = await client.create_session(tools=tools, ...)
"""

from copilot.tools import Tool

from .company_tools import query_company_basic
from .qualification_tools import query_qualifications
from .finance_tools import query_finance
from .staff_tools import query_staff
from .honor_tools import query_honors
from .patent_tools import query_patents
from .performance_tools import query_performance
from .other_material_tools import query_other_materials


def get_business_tools() -> list[Tool]:
    """获取商务标编写的全部数据库查询工具"""
    return [
        query_company_basic,
        query_qualifications,
        query_finance,
        query_staff,
        query_honors,
        query_patents,
        query_performance,
        query_other_materials,
    ]
```

- [ ] **Step 8: 跑测试确认通过**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_copilot_tools -v 2
```

Expected: PASS

- [ ] **Step 9: 提交**

```bash
git add zhibiao/copilot_tools/__init__.py zhibiao/copilot_tools/finance_tools.py \
        zhibiao/copilot_tools/qualification_tools.py zhibiao/copilot_tools/honor_tools.py \
        zhibiao/copilot_tools/patent_tools.py zhibiao/copilot_tools/other_material_tools.py \
        zhibiao/copilot_tools/staff_tools.py zhibiao/copilot_tools/performance_tools.py \
        zhibiao/tests/test_copilot_tools.py
git commit -m "fix: 修财务类型 key/label 过滤、工具返回条数上限，新增 query_other_materials"
```

---

### Task 4: `credit_digest.py` — Top-K、占位符与回填

**Files:**
- Create: `zhibiao/copilot_tools/credit_digest.py`
- Test: `zhibiao/tests/test_credit_digest.py`

**Interfaces:**
- Consumes: Task 1 `MaterialItem` / `build_index`；Task 2 `route_categories` / `score_items`
- Produces:
  - `MaterialDigest`（frozen dataclass：`text: str`、`mapping: dict[str, str]`、`keys: dict[str, str]`）
  - `collect_credit_digest(company_id, title, context_text="", budget=8000) -> MaterialDigest`
  - `render_placeholders(text: str, digest: MaterialDigest) -> str`
  - `used_keys(text: str, digest: MaterialDigest) -> set[str]`
  - 常量 `MAX_PER_TITLE = 5`、`PLACEHOLDER_RE`

- [ ] **Step 1: 写失败的测试**

创建 `zhibiao/tests/test_credit_digest.py`：

```python
"""credit_digest 单元测试：Top-K 配额与限流、占位符回填。"""
from datetime import date

from django.test import TestCase

from zhibiao.copilot_tools.credit_index import MaterialItem, clear_index_cache
from zhibiao.copilot_tools.credit_digest import (
    MaterialDigest, MAX_PER_TITLE, PLACEHOLDER_RE,
    collect_credit_digest, render_placeholders, used_keys,
)


def _item(key, title, category="other_material", type_label="", url="http://x/a.jpg"):
    return MaterialItem(
        key=key, category=category, title=title, number="", type_label=type_label,
        valid_to=None, purpose="", content_excerpt="", file_url=url,
        search_text=f"{title} {type_label}".strip(),
    )


class TestPlaceholderRegex(TestCase):
    def test_matches(self):
        self.assertEqual(
            PLACEHOLDER_RE.findall("![a]([[M1]]) ![]( [[M12]] )"), ["M1", "M12"])

    def test_ignores_other_text(self):
        self.assertEqual(PLACEHOLDER_RE.findall("正文没有占位符"), [])


class TestRenderPlaceholders(TestCase):
    def setUp(self):
        self.digest = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/a.jpg"},
            keys={"[[M1]]": "qualification:1"},
        )

    def test_replaces_known(self):
        self.assertEqual(
            render_placeholders("![营业执照]([[M1]])", self.digest),
            "![营业执照](http://minio/a.jpg)")

    def test_unknown_degrades_to_pending(self):
        """清单外占位符（如模型编造 [[M99]]）降级为 [待补充]。"""
        out = render_placeholders("![x]([[M99]])", self.digest)
        self.assertIn("[待补充]", out)
        self.assertNotIn("[[M99]]", out)

    def test_leaves_plain_text_untouched(self):
        self.assertEqual(render_placeholders("普通正文", self.digest), "普通正文")

    def test_leaves_ai_generated_image_untouched(self):
        text = "![描述](generate:一张图)"
        self.assertEqual(render_placeholders(text, self.digest), text)

    def test_url_with_paren_is_wrapped(self):
        digest = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/a(1).jpg"},
            keys={"[[M1]]": "qualification:1"},
        )
        self.assertIn("<http://minio/a(1).jpg>",
                      render_placeholders("![x]([[M1]])", digest))

    def test_empty_text(self):
        self.assertEqual(render_placeholders("", self.digest), "")


class TestUsedKeys(TestCase):
    def test_returns_stable_keys(self):
        digest = MaterialDigest(
            text="", mapping={"[[M1]]": "u1", "[[M2]]": "u2"},
            keys={"[[M1]]": "qualification:1", "[[M2]]": "patent:9"},
        )
        self.assertEqual(
            used_keys("![]( [[M1]] ) 和 ![x]([[M2]])", digest),
            {"qualification:1", "patent:9"})

    def test_ignores_unknown(self):
        digest = MaterialDigest(text="", mapping={}, keys={})
        self.assertEqual(used_keys("![]( [[M99]] )", digest), set())

    def test_empty_text(self):
        digest = MaterialDigest(text="", mapping={}, keys={})
        self.assertEqual(used_keys("", digest), set())


class TestCollectCreditDigest(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary, Qualification, OtherMaterial
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="digest测试库")
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        OtherMaterial.objects.create(
            library=self.lib, title="型式试验合格证书", number="", o_type="质量检测报告类",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )

    def test_empty_for_falsy_company_id(self):
        digest = collect_credit_digest(0, "体系认证", "")
        self.assertEqual(digest.text, "")
        self.assertEqual(digest.mapping, {})

    def test_empty_for_missing_library(self):
        digest = collect_credit_digest(999999, "体系认证", "")
        self.assertEqual(digest.text, "")

    def test_digest_contains_placeholder_list_without_urls(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertIn("[[M1]]", digest.text)
        self.assertIn("质量管理体系认证证书", digest.text)
        self.assertNotIn("http", digest.text)   # 清单里不得出现 URL

    def test_mapping_maps_placeholder_to_url(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertTrue(digest.mapping)         # 测试数据有 file_list 时非空
        for placeholder in digest.mapping:
            self.assertTrue(placeholder.startswith("[[M"))
            self.assertIn(placeholder, digest.text)

    def test_keys_are_stable_ids(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "")
        self.assertTrue(digest.keys)
        for key in digest.keys.values():
            self.assertRegex(key, r"^[a-z_]+:\d+$")

    def test_budget_truncates(self):
        digest = collect_credit_digest(self.lib.id, "体系认证", "", budget=40)
        self.assertLessEqual(len(digest.text), 200)

    def test_max_per_title_limits_flood(self):
        from credit_library.models import Qualification
        for _ in range(20):
            Qualification.objects.create(
                library=self.lib, name="同名字段证书", number="",
                q_type="体系认证", valid_from=date(2020, 1, 1),
                valid_to=date(2099, 1, 1),
            )
        clear_index_cache()
        digest = collect_credit_digest(self.lib.id, "体系认证", "", budget=100000)
        self.assertLessEqual(digest.text.count("同名字段证书"), MAX_PER_TITLE)

    def test_other_material_reachable_via_digest(self):
        """回归点：OtherMaterial 原先无查询入口，必须能进清单。"""
        digest = collect_credit_digest(
            self.lib.id, "试验设备型式试验能力证明", "")
        self.assertIn("型式试验合格证书", digest.text)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_credit_digest -v 2
```

Expected: FAIL — `ModuleNotFoundError: No module named 'zhibiao.copilot_tools.credit_digest'`

- [ ] **Step 3: 实现 `credit_digest.py`**

创建 `zhibiao/copilot_tools/credit_digest.py`：

```python
"""资信材料清单组装与占位符回填。

核心机制：给模型的清单**不含 URL**，每条材料分配占位符 [[M1]]..[[Mn]]；
模型只输出 ![名称]([[M1]])，真实 URL 由 render_placeholders 回填。
这样 398 字符的预签名 URL 零次经过模型，抄错/截断在机制上不可能发生；
跨章去重也改按稳定 key（qualification:123）比对，不再受预签名随时间变化影响。
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from .credit_index import MaterialItem, build_index
from .credit_routing import route_categories, score_items

logger = logging.getLogger(__name__)

PLACEHOLDER_RE = re.compile(r"\[\[(M\d+)\]\]")

MAX_PER_TITLE = 5           # 同标题在预算内最多占几条（防同类报告挤爆预算）
_ROUTE_MIN_QUOTA = 3        # 路由命中的类别至少保底几条
_BASE_COST = 24             # 每条清单行的固定开销估算（占位符 + 分隔符）


@dataclass(frozen=True)
class MaterialDigest:
    text: str = ""
    mapping: dict[str, str] = field(default_factory=dict)
    keys: dict[str, str] = field(default_factory=dict)


def _line(item: MaterialItem, placeholder: str) -> str:
    """单条材料清单行。不含 URL——URL 只在 mapping 里。"""
    parts = [placeholder, item.title]
    if item.type_label:
        parts.append(item.type_label)
    if item.number:
        parts.append(f"编号{item.number}")
    if item.valid_to:
        parts.append(f"有效期至{item.valid_to}")
    return " · ".join(parts)


def _select(
    scored: list[tuple[MaterialItem, float]], routed: set[str], budget: int,
) -> list[MaterialItem]:
    """按分类别配额 + 同标题限流选出条目，累计字符不超预算。"""
    per_title: dict[str, int] = {}
    picked: list[MaterialItem] = []
    used_chars = 0

    def _try_add(item: MaterialItem) -> bool:
        nonlocal used_chars
        if per_title.get(item.title, 0) >= MAX_PER_TITLE:
            return False
        cost = _BASE_COST + len(item.title) + len(item.type_label or "")
        if used_chars + cost > budget:
            return False
        per_title[item.title] = per_title.get(item.title, 0) + 1
        picked.append(item)
        used_chars += cost
        return True

    # 第一轮：给路由命中的类别各分配保底配额
    for category in routed:
        quota = 0
        for item, _score in scored:
            if quota >= _ROUTE_MIN_QUOTA:
                break
            if item.category != category:
                continue
            if _try_add(item):
                quota += 1

    # 第二轮：剩余预算按全局分数填充
    for item, _score in scored:
        _try_add(item)

    return picked


def collect_credit_digest(
    company_id: Optional[int], title: str, context_text: str = "",
    budget: int = 8000,
) -> MaterialDigest:
    """构建材料清单。无 company_id、无材料或任何异常时返回空 digest。"""
    if not company_id:
        return MaterialDigest()
    try:
        items = build_index(company_id)
        if not items:
            return MaterialDigest()
        routed = route_categories(f"{title}\n{context_text}")
        scored = score_items(title, context_text, items)
        picked = _select(scored, routed, budget)
        if not picked:
            return MaterialDigest()

        lines, mapping, keys = [], {}, {}
        for idx, item in enumerate(picked, start=1):
            placeholder = f"[[M{idx}]]"
            lines.append(_line(item, placeholder))
            keys[placeholder] = item.key
            if item.file_url:
                # 有附件的才建立 URL 映射；无附件的条目仅可供文字引用
                mapping[placeholder] = item.file_url

        text = "\n".join(lines)
        logger.info(
            f"[credit_digest] 资信库 {company_id} 选中 {len(picked)}/{len(items)} 条 "
            f"(路由类别={sorted(routed) or '无'})"
        )
        return MaterialDigest(text=text, mapping=mapping, keys=keys)
    except Exception as e:
        logger.warning(f"[credit_digest] 材料清单构建失败，返回空: {e}")
        return MaterialDigest()


def render_placeholders(text: str, digest: MaterialDigest) -> str:
    """把正文中的 [[Mn]] 回填为真实 URL。

    - 已知且有附件 → 真实 URL；URL 含 ')' 时用尖括号包裹，避免截断 Markdown 链接
    - 已知但无附件 → 替换为空串（上下文自然表达）
    - 未知（模型编造）→ 降级为 [待补充]，并记 warning
    """
    if not text:
        return text
    unknown: set[str] = set()

    def _sub(match: re.Match) -> str:
        placeholder = f"[[{match.group(1)}]]"
        url = digest.mapping.get(placeholder)
        if url:
            return f"<{url}>" if ")" in url else url
        if placeholder in digest.keys:
            return ""
        unknown.add(placeholder)
        return "[待补充]"

    result = PLACEHOLDER_RE.sub(_sub, text)
    if unknown:
        logger.warning(f"[credit_digest] 正文出现清单外占位符: {sorted(unknown)}")
    return result


def used_keys(text: str, digest: MaterialDigest) -> set[str]:
    """提取正文实际用到的材料稳定 key，供跨章去重。"""
    if not text:
        return set()
    out: set[str] = set()
    for name in PLACEHOLDER_RE.findall(text):
        key = digest.keys.get(f"[[{name}]]")
        if key:
            out.add(key)
    return out
```

- [ ] **Step 4: 跑测试确认通过**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_credit_digest -v 2
```

Expected: PASS

- [ ] **Step 5: 端到端冒烟——对真实库打一份清单**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','application.settings'); django.setup()
from zhibiao.copilot_tools.credit_digest import collect_credit_digest, render_placeholders
for t in ('体系认证', '试验设备型式试验能力证明', '资源实力证明材料', '业绩'):
    d = collect_credit_digest(1, t, '')
    print(f'=== {t} ===')
    print(d.text[:600])
    print('回填样例:', render_placeholders('![x]([[M1]])', d)[:120])
    print('URL 条数:', len(d.mapping))
    print()
"
```

Expected: 四个章节各产出清单；末尾 `业绩` 因 `Performance` 表为空**不应崩溃**（可能只有其他类别兜底条目或空清单）。`试验设备型式试验能力证明` 应命中 `other_material`。**贴给需求方确认。**

- [ ] **Step 6: 提交**

```bash
git add zhibiao/copilot_tools/credit_digest.py zhibiao/tests/test_credit_digest.py
git commit -m "feat: 新增材料清单组装与占位符回填 credit_digest"
```

---

### Task 5: 接入 `copilot_writer.py`

**Files:**
- Modify: `zhibiao/copilot_writer.py`（`_build_stream_system_prompt` 图片约定；常量区加开关）
- Modify: `zhibiao/copilot_writer.py:645-712`（`run_copilot_business_writer_sync` 两阶段分支）
- Test: `zhibiao/tests/test_write_integration.py`（追加用例）

**Interfaces:**
- Consumes: Task 4 `collect_credit_digest` / `render_placeholders` / `used_keys`
- Produces:
  - 环境变量 `ZHIBIAO_BUSINESS_LLM_RESEARCH`（默认 `0`；置 `1` 回退旧 LLM researcher）
  - `done` 事件新增 `cert_keys` 字段（Task 6 消费）
  - `_render_and_collect_cert_keys(content, digest) -> tuple[str, list[str]]`

- [ ] **Step 1: 写失败的测试**

在 `zhibiao/tests/test_write_integration.py` 末尾追加：

```python
class TestBusinessDeterministicDigest(TestCase):
    """商务标阶段1 改为确定性 digest：不再调用 LLM researcher。"""

    def setUp(self):
        from datetime import date
        from credit_library.models import CreditLibrary, Qualification
        from zhibiao.copilot_tools.credit_index import clear_index_cache
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="写作接入测试库")
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )

    def _run(self, fake_stream):
        import queue
        from unittest.mock import patch
        from zhibiao.copilot_writer import run_copilot_business_writer_sync

        q = queue.Queue()
        with patch("zhibiao.stream_writer.stream_write_chapter", fake_stream):
            run_copilot_business_writer_sync(
                company_id=self.lib.id, task_id=None, catalogue_title="体系认证",
                central_queue=q, qid="t1",
            )
        events = []
        while not q.empty():
            events.append(q.get())
        return events

    def test_llm_researcher_not_called(self):
        from unittest.mock import patch
        captured = {}

        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            captured["user_prompt"] = user_prompt
            return "![质量管理体系认证证书]([[M1]])"

        with patch("zhibiao.copilot_writer.run_copilot_business_writer") as mock_research:
            self._run(_fake_stream)
            mock_research.assert_not_called()

    def test_digest_injected_into_user_prompt(self):
        captured = {}

        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            captured["user_prompt"] = user_prompt
            return "![证书]([[M1]])"

        self._run(_fake_stream)
        self.assertIn("质量管理体系认证证书", captured["user_prompt"])
        self.assertIn("[[M1]]", captured["user_prompt"])

    def test_placeholder_rendered_in_done_event(self):
        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            return "![证书]([[M1]])"

        events = self._run(_fake_stream)
        done = [e for e in events if e["type"] == "done"]
        self.assertEqual(len(done), 1)
        # 测试数据无 file_list，占位符有 key 无 URL → 回填为空串；不得残留 [[M1]]
        self.assertNotIn("[[M1]]", done[0]["chunk"])

    def test_done_event_carries_cert_keys(self):
        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            return "![证书]([[M1]])"

        events = self._run(_fake_stream)
        done = [e for e in events if e["type"] == "done"][0]
        self.assertIn("cert_keys", done)
        self.assertTrue(done["cert_keys"])
        self.assertTrue(all(k.startswith("qualification:") for k in done["cert_keys"]))

    def test_llm_research_flag_falls_back(self):
        """ZHIBIAO_BUSINESS_LLM_RESEARCH=1 时恢复旧的 researcher 链路。"""
        from unittest.mock import patch
        import importlib
        import zhibiao.copilot_writer as cw

        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            return "正文"

        with patch.dict("os.environ", {"ZHIBIAO_BUSINESS_LLM_RESEARCH": "1"}):
            importlib.reload(cw)
            try:
                with patch.object(cw, "run_copilot_business_writer") as mock_research:
                    mock_research.return_value = "【材料汇总】"
                    q = __import__("queue").Queue()
                    with patch("zhibiao.stream_writer.stream_write_chapter", _fake_stream):
                        cw.run_copilot_business_writer_sync(
                            company_id=self.lib.id, task_id=None,
                            catalogue_title="体系认证", central_queue=q, qid="t2",
                        )
                    mock_research.assert_called()
            finally:
                importlib.reload(cw)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_integration.TestBusinessDeterministicDigest -v 2
```

Expected: FAIL — `mock_research.assert_not_called()` 不成立（当前仍走 researcher）；`KeyError: 'cert_keys'`

- [ ] **Step 3: 改 `_build_stream_system_prompt` 的图片输出约定**

在 `zhibiao/copilot_writer.py` 的 `_build_stream_system_prompt` 中，把：

```
## 图片输出约定
- **证书/证照类图片**：`![证书名称](图片URL)` — 从随附材料中的图片链接里选取对应证书
- **AI 配图**：`![详细文字描述](generate:描述)` — 系统会根据描述自动生成图片，不要编造图片链接
- **严禁编造、猜测任何图片 URL**，材料中未提供的证书图片用 `[待补充]` 标注
```

替换为：

```
## 图片输出约定（强制）
- **证书/证照类图片必须使用材料清单中的占位符**：写成 `![证书名称]([[M1]])`
  —— 方括号里的编号就是清单中给该材料的编号，**只填编号，不要写任何 URL**。
- **AI 配图**：`![详细文字描述](generate:描述)` — 系统会根据描述自动生成图片。
- **严禁输出任何 http/https 链接**：材料 URL 由系统在成文后自动回填，
  你写出的任何链接都会被当作错误处理。
- 清单中没有的证书：用 `[待补充]` 标注。
```

同时把该 prompt 中的「从随附【企业资信材料】中选取本章节所需数据与证书图片」类表述统一改为「从随附【企业资信材料清单】中选取」，并说明清单中只有占位符、无 URL。

- [ ] **Step 4: 改 `run_copilot_business_writer_sync` 的两阶段分支**

在 `zhibiao/copilot_writer.py` 顶部常量区（`_STREAM_WRITE_ENABLED` 之后）加入：

```python
# 商务标阶段1 是否回退旧的 LLM researcher（默认 0 = 用确定性 digest）
_LLM_RESEARCH_ENABLED = os.getenv(
    "ZHIBIAO_BUSINESS_LLM_RESEARCH", "0"
).lower() not in ("0", "false", "")
```

在 `run_copilot_business_writer_sync` 内新增一个模块级辅助函数（放在 `run_copilot_business_writer_sync` 之前）：

```python
def _render_and_collect_cert_keys(content: str, digest) -> tuple[str, list[str]]:
    """回填占位符并提回本章实际使用的材料稳定 key（供跨章去重）。"""
    from zhibiao.copilot_tools.credit_digest import render_placeholders, used_keys

    if digest is None:
        return content, []
    keys = sorted(used_keys(content, digest))
    return render_placeholders(content, digest), keys
```

把 `if _STREAM_WRITE_ENABLED:` 分支内、`_research()` 到 `content = _write_once(digest)` 的整段替换为：

```python
        cert_keys: list[str] = []

        if _STREAM_WRITE_ENABLED:
            from zhibiao.copilot_tools.credit_digest import collect_credit_digest

            # ── 两阶段流式写作（默认）──
            if _LLM_RESEARCH_ENABLED:
                # 回退路径：旧的 LLM researcher（ZHIBIAO_BUSINESS_LLM_RESEARCH=1）
                def _stage1() -> tuple[str, object]:
                    text = loop_mgr.run(
                        run_copilot_business_writer(
                            company_id=company_id, task_id=task_id,
                            catalogue_title=catalogue_title,
                            template_content=template_content,
                            match_source=match_source,
                            chapter_summary=chapter_summary,
                            provider_config=provider_config,
                            on_progress=on_progress, forward_chunks=False,
                            system_prompt_override=_build_research_system_prompt(
                                catalogue_title, company_id),
                            user_prompt_override=_build_research_user_prompt(
                                catalogue_title, template_content, chapter_summary),
                            client=loop_mgr.client,
                        )
                    )
                    return text, None
            else:
                # 默认路径：确定性直查（无 LLM 参与）
                def _stage1() -> tuple[str, object]:
                    digest_obj = collect_credit_digest(
                        company_id=company_id, title=catalogue_title,
                        context_text=template_content or chapter_summary or "",
                    )
                    return digest_obj.text, digest_obj

            def _write(digest_text: str) -> str:
                from zhibiao.stream_writer import stream_write_chapter

                user_prompt = _build_user_prompt(
                    catalogue_title=catalogue_title,
                    template_content=template_content,
                    chapter_summary=chapter_summary,
                    company_id=company_id,
                    match_source=match_source,
                    book_catalog=book_catalog,
                    used_certs=used_certs,
                    occupied_resources=occupied_resources,
                    bid_analysis=bid_analysis,
                    chapter_kb=chapter_kb,
                    for_stream=True,
                )
                if digest_text and digest_text.strip():
                    user_prompt += (
                        "\n\n## 企业资信材料清单（图片请用其中的编号占位符，不要写 URL）\n"
                        + digest_text
                    )
                on_progress and on_progress("材料就绪，正在撰写内容...")
                return stream_write_chapter(
                    system_prompt=_build_stream_system_prompt(
                        catalogue_title, bool(template_content), match_source),
                    user_prompt=user_prompt,
                    on_chunk=on_chunk,
                )

            def _write_once(digest_text: str) -> str:
                """阶段2 单次写作；上游瞬时异常（StreamWriteError）记录后重试一次。"""
                from zhibiao.stream_writer import StreamWriteError

                try:
                    return _write(digest_text)
                except StreamWriteError:
                    logger.warning(
                        f"[copilot_writer] 阶段2流式写作上游异常，自动重试一次: {catalogue_title}")
                    return _write(digest_text)

            on_progress and on_progress("正在准备企业资信材料...")
            digest_text, digest = _stage1()
            content = _write_once(digest_text)

            if not (content or "").strip():
                logger.warning(f"[copilot_writer] 章节内容为空，自动重试一次: {catalogue_title}")
                if not (digest_text or "").strip():
                    digest_text, digest = _stage1()
                content = _write_once(digest_text)

            # 占位符回填：URL 由此处注入正文，全程未经模型转录
            content, cert_keys = _render_and_collect_cert_keys(content, digest)
```

把该函数末尾的 `central_queue.put({"type": "done", "id": qid, "chunk": content})` 改为：

```python
        if central_queue:
            central_queue.put({
                "type": "done", "id": qid, "chunk": content, "cert_keys": cert_keys,
            })
```

并把 `cert_keys` 初始化提到 `try` 之前，确保异常路径下也有该变量。

- [ ] **Step 5: 跑测试确认通过**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_integration -v 2
```

Expected: PASS（含既有用例，确认未回归）

- [ ] **Step 6: 端到端真跑一个商务标章节**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "
import os, django, queue
os.environ.setdefault('DJANGO_SETTINGS_MODULE','application.settings'); django.setup()
from zhibiao.copilot_writer import run_copilot_business_writer_sync
q = queue.Queue()
run_copilot_business_writer_sync(
    company_id=7, task_id=None, catalogue_title='体系认证', central_queue=q, qid='smoke')
done = None
while not q.empty():
    ev = q.get()
    if ev['type'] == 'done':
        done = ev
    elif ev['type'] == 'error':
        print('ERROR:', ev['error'])
if done:
    text = done['chunk']
    print(text[:1500])
    print('--- 残留占位符:', text.count('[[M'), '个')
    print('--- cert_keys:', done.get('cert_keys'))
"
```

Expected: 正文含真实 MinIO 链接；`残留占位符: 0 个`；`cert_keys` 非空。日志出现 `[credit_digest] 资信库 7 选中 N/M 条`。

- [ ] **Step 7: 提交**

```bash
git add zhibiao/copilot_writer.py zhibiao/tests/test_write_integration.py
git commit -m "feat: 商务标阶段1 改为确定性材料清单，阶段2 后回填占位符"
```

---

### Task 6: 跨章去重改稳定 key

**Files:**
- Modify: `zhibiao/views/write_full_content.py:420-421`（新增 `used_cert_keys`）
- Modify: `zhibiao/views/write_full_content.py:556-583`（商务标分支读取稳定 key）
- Modify: `zhibiao/views/write_full_content.py:697-698`（消费 `done` 事件的 `cert_keys`）
- Test: `zhibiao/tests/test_write_dedup.py`

**Interfaces:**
- Consumes: Task 4 `used_keys`；Task 5 的 `done` 事件 `cert_keys` 字段
- Produces: `used_cert_keys: set[str]`（元素形如 `qualification:123`）

- [ ] **Step 1: 写测试**

创建 `zhibiao/tests/test_write_dedup.py`：

```python
"""跨章证书去重：按材料稳定 key 而非 URL 比对。"""
from django.test import TestCase

from zhibiao.copilot_tools.credit_digest import MaterialDigest, used_keys


class TestStableKeyDedup(TestCase):
    def test_same_file_different_presigned_urls_same_key(self):
        """回归点：同一文件两次预签名 URL 不同（实测差异始于第 269 字符），
        按 URL 去重恒失效；按稳定 key 去重必须命中。"""
        digest_a = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/x.jpg?X-Amz-Signature=aaa"},
            keys={"[[M1]]": "qualification:123"},
        )
        digest_b = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/x.jpg?X-Amz-Signature=bbb"},
            keys={"[[M1]]": "qualification:123"},
        )
        self.assertEqual(
            used_keys("![x]([[M1]])", digest_a),
            used_keys("![x]([[M1]])", digest_b))
        self.assertEqual(used_keys("![x]([[M1]])", digest_a), {"qualification:123"})

    def test_accumulates_across_chapters(self):
        used_cert_keys: set[str] = set()
        d1 = MaterialDigest(text="", mapping={}, keys={"[[M1]]": "qualification:1"})
        d2 = MaterialDigest(text="", mapping={}, keys={"[[M1]]": "patent:9"})
        used_cert_keys.update(used_keys("![a]([[M1]])", d1))
        used_cert_keys.update(used_keys("![b]([[M1]])", d2))
        self.assertEqual(used_cert_keys, {"qualification:1", "patent:9"})
```

- [ ] **Step 2: 跑测试**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_dedup -v 2
```

Expected: PASS（Task 4 已提供 `used_keys`；本用例锁定跨章累积语义）

- [ ] **Step 3: 改 `write_full_content.py` 的去重载体**

把 `zhibiao/views/write_full_content.py:420-421` 的：

```python
        cert_lock = Lock()
        used_cert_urls = set()
```

改为：

```python
        cert_lock = Lock()
        used_cert_urls = set()   # 兼容：按 URL 的粗略去重（保留既有提示词）
        used_cert_keys = set()   # 按材料稳定 key 去重（不受预签名变化影响）
```

把 `_llm_worker` 中商务标分支（约 556-561 行）的：

```python
                with cert_lock:
                    used_certs = list(used_cert_urls)
```

改为：

```python
                with cert_lock:
                    # 稳定 key 优先：URL 每次预签名都不同，按 URL 去重恒失效
                    used_certs = list(used_cert_keys) or list(used_cert_urls)
```

把 `write_full_content.py:697-698` 的（该处 `done` 事件变量名为 `evt`）：

```python
                    with cert_lock:
                        used_cert_urls.update(re.findall(r'!\[[^\]]*\]\(([^)]+)\)', full_text))
```

改为：

```python
                    with cert_lock:
                        used_cert_urls.update(
                            re.findall(r'!\[[^\]]*\]\(([^)]+)\)', full_text))
                        # 商务标：消费 writer 回传的材料稳定 key，避免预签名变化致去重失效
                        for key in (evt.get('cert_keys') or []):
                            used_cert_keys.add(key)
```

- [ ] **Step 4: 跑测试确认通过**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test zhibiao.tests.test_write_dedup -v 2
```

Expected: PASS

- [ ] **Step 5: 全量回归**

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe manage.py test \
  zhibiao.tests.test_credit_index zhibiao.tests.test_credit_routing \
  zhibiao.tests.test_credit_digest zhibiao.tests.test_copilot_tools \
  zhibiao.tests.test_write_integration zhibiao.tests.test_write_dedup \
  credit_library knowledge_base -v 2
```

Expected: 全绿。若有既有用例依赖 `query_*` 返回全量（未截断）或工具数为 7，需同步更新断言——这类失败属预期内的接口变更，修断言而非回退实现。

- [ ] **Step 6: 提交**

```bash
git add zhibiao/views/write_full_content.py zhibiao/tests/test_write_dedup.py
git commit -m "fix: 商务标跨章证书去重改按材料稳定 key，修复预签名变化致去重失效"
```

---

## 附：数据侧补录清单（本次不改数据，交需求方处理）

| 表 | 问题 | 实测样本 |
|---|---|---|
| `Staff` | 同一人重复行，身份证号相同、`bidder_identity` 冲突 | 张海斌在 lib=1 有两行（一为法人、一为授权代表），lib=7 又一行 |
| `StaffCertificate` | 名称是文件名，且内容串库（非执业证书） | `'职业证书.png'`、`'2026年人工智能大会召开时间.png'`、`'世界低碳环境…100强…'` |
| `OtherMaterial` | 标题带扩展名/批传序号 | `'一般纳税人证明.png'`、`'试验合格证书]6'` |
| `OtherMaterial` | `o_type` 被填成非类型值 | `o_type = '★★★★★（五星级）'` |
| `Qualification` | `q_type` 自由文本、粒度不一 | `'ISO9001质量管理体系'` 与 `'体系认证'` 并存；存在 `'资质证书'` 零信息量值 |
| `Performance` | **空表** | 业绩类章节必然全 `[待补充]` |
