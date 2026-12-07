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
from .base import get_file_url, mask_id_number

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
    for c in CompanyInfo.objects.filter(library=library).select_related("file_list"):
        items.append(_make_item(
            key=f"company:{c.id}", category="company",
            title=c.company_name or "营业执照", number=c.unified_social_credit_code or "",
            # 必须把「营业执照」写进可读文本：CompanyInfo 这条材料就是营业执照扫描件，
            # 但原先整行只有公司名 + "企业基本信息"，**不含"营业执照"三字**。于是
            # 回填一致性体检里，合法的 `![营业执照]([[M×]])` 与材料名 2-gram 重叠为 0，
            # 会被误判成错图；同时模型在清单里也看不出这条就是营业执照。
            type_label="营业执照 / 企业基本信息",
            content=c.business_scope or "",
            file_url=get_file_url(c.file_list),
        ))
    return items


def _qualification_items(library) -> list[MaterialItem]:
    items = []
    qs = Qualification.objects.filter(
        library=library, is_enabled=True
    ).select_related("file_list")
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
    qs = Performance.objects.filter(
        library=library, is_enabled=True
    ).select_related("file_list")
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
    qs = FinanceFile.objects.filter(
        library=library, is_enabled=True
    ).select_related("file_list")
    for f in qs:
        # file_type 存的是 choices key（实测全为 '1'），必须反查为中文 label，
        # 否则按中文过滤/打分永远不命中
        type_label = f.get_file_type_display()
        items.append(_make_item(
            key=f"finance:{f.id}", category="finance",
            title=f.file_name, number=f.certificate_no or "",
            type_label=type_label or "", valid_to=f.validity_end,
            content=(f.ocr_result or ""), file_url=get_file_url(f.file_list),
        ))
    return items


def _honor_items(library) -> list[MaterialItem]:
    items = []
    qs = HonorCertificate.objects.filter(
        library=library, is_enabled=True
    ).select_related("file_list")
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
    qs = Patent.objects.filter(
        library=library, is_enabled=True
    ).select_related("file_list")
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
    qs = OtherMaterial.objects.filter(
        library=library, is_enabled=True
    ).select_related("file_list")
    for o in qs:
        items.append(_make_item(
            key=f"other_material:{o.id}", category="other_material",
            title=o.title or _excerpt(o.content, 40),
            number=o.number or "", type_label=o.o_type or "",
            valid_to=o.valid_to, content=(o.content or o.ocr_result or ""),
            file_url=get_file_url(o.file_list),
        ))
    return items


def _personnel_items(library) -> list[MaterialItem]:
    """人员（在职员工）。

    原先人员只经 staff_certificate 的 purpose 间接暴露，没有证书的员工完全不可见；
    本类为 人员配备/项目经理/技术负责人/社保/职称/授权代表 等章节提供直接召回入口。

    注：Staff 的三个文件字段是各自独立的 FK（非 file_list），
    每个有值的文件各生成一个独立条目（身份证正面/反面/社保），
    使所有附件都可被正文引用。
    """
    items = []
    qs = Staff.objects.filter(
        library=library, is_enabled=True
    ).select_related("social_security_file", "id_card_front", "id_card_back")
    for s in qs:
        # 身份证号脱敏后才进 prompt：该条目的 number 会随资信材料清单
        # 注入章节 prompt 并发往外部 LLM。标书正文引用的是随附的身份证
        # 扫描件，模型不需要号码原文（policy 见 base.mask_id_number）。
        masked_id = mask_id_number(s.id_number)
        position = s.position or ""
        identity = str(s.get_bidder_identity_display() or "")
        purpose = f"{position} {identity}".strip()

        # 每个有值的文件各生成一个独立条目
        file_fields = (
            ("id_card_front", "身份证正面", s.id_card_front),
            ("id_card_back", "身份证反面", s.id_card_back),
            ("social_security", "社保文件", s.social_security_file),
        )
        has_any_file = False
        for field_name, file_label, file_obj in file_fields:
            file_url = get_file_url(file_obj)
            if not file_url:
                continue
            has_any_file = True
            items.append(_make_item(
                key=f"personnel:{s.id}:{field_name}", category="personnel",
                title=s.name or "人员", number=masked_id,
                type_label=file_label, valid_to=None,
                purpose=purpose, content="", file_url=file_url,
            ))
        # 没有任何文件时仍生成一个条目，保持人员在清单中的可见性
        if not has_any_file:
            items.append(_make_item(
                key=f"personnel:{s.id}", category="personnel",
                title=s.name or "人员", number=masked_id,
                type_label=position, valid_to=None,
                purpose=purpose, content="", file_url="",
            ))
    return items


def _staff_certificate_items(library) -> list[MaterialItem]:
    """人员证书。经 staff 反向关联取所属人员姓名，便于按人检索。"""
    items = []
    qs = StaffCertificate.objects.filter(
        staff__library=library, is_enabled=True
    ).select_related("staff", "file_list")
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
    # 返回副本：下游会原地 sort/rerank，若交出缓存本体，会被写穿到后续所有调用方
    return list(items)


def _cache_set(company_id: int, items: list[MaterialItem]) -> None:
    # 存副本：build_index 会把同一个 list 返回给调用方，
    # 若缓存持同一引用，首次调用方原地排序同样会写穿缓存。
    _CACHE[company_id] = (time.monotonic(), list(items))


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
        _company_items, _qualification_items, _personnel_items,
        _performance_items, _finance_items, _honor_items, _patent_items,
        _other_material_items, _staff_certificate_items,
    ):
        try:
            items.extend(builder(library))
        except Exception:
            # 保持 fail-open（跳过该类继续），但必须记录堆栈：
            # 字段改名会让整类静默清空并把这次"成功"缓存 600s。
            logger.exception(
                f"[credit_index] {builder.__name__} 构建失败，跳过"
            )

    _cache_set(company_id, items)
    logger.info(f"[credit_index] 资信库 {company_id} 索引 {len(items)} 条")
    return items
