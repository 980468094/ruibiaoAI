"""商务标模板提取服务：扫描分类、去歧义提取、查重、章节缓存。"""
import json
import logging
import re
import time

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from conf.env import API_KEY, MODEL_NAME, MODEL_SERVER

logger = logging.getLogger(__name__)


# ---------- LLM ----------

def _get_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=MODEL_NAME, temperature=0, api_key=API_KEY, base_url=MODEL_SERVER
    )


def _parse_json(response_text: str):
    """从容错场景中提取 JSON：剥代码块、容忍前置/后置杂文本（数组与对象均支持）。"""
    text = (response_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    # 数组优先：即使前方有提示语，也取第一个 '[' 到最后一个 ']'
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass  # 可能是对象内容中混入的方括号，继续尝试对象解析
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None


# ---------- 扫描分类 ----------

_CLASSIFY_TEMPLATE = """你是商务标模板识别专家。判断标书章节是否可作为"可复用商务模板"。

判定为模板（is_template=true）的典型内容：通用法律/声明/承诺类文档——
投标函、投标函附录、法定代表人授权书、法人身份证明、各类承诺书（供货/质保/售后
服务/不转包/人员到位等）、声明、澄清函、开标一览表（仅结构可复用）。

判定为不算模板（is_template=false）的典型内容：技术方案、施工组织设计、报价明细表
（含项目专属数据）、业绩合同、资质证书/证件复印件、封面、目录、针对本项目的专述、
图片说明。

章节列表（JSON 数组）：
{payload}

严格输出 JSON 数组，每项对应一个章节：
{{"index": 章节序号, "is_template": true或false, "suggested_name": "建议模板名(不算则填'')", "reason": "判断理由20字以内", "node_type": "资质/业绩/人员/技术方案/商务/项目管理/其他"}}"""


def classify_sections(sections: list[dict], batch_size: int = 15) -> list[dict]:
    """分批分类章节，返回 [{index, title, suggested_name, is_template, reason}]。"""
    by_index: dict[int, dict] = {}
    for start in range(0, len(sections), batch_size):
        batch = sections[start : start + batch_size]
        payload = [
            {"index": s["index"], "title": s["title"], "excerpt": s["text"][:300]}
            for s in batch
        ]
        try:
            llm = _get_llm()
            resp = llm.invoke(
                [HumanMessage(content=_CLASSIFY_TEMPLATE.format(payload=json.dumps(payload, ensure_ascii=False)))]
            )
            parsed = _parse_json(resp.content)
            if isinstance(parsed, list):
                for item in parsed:
                    try:
                        idx = int(item.get("index"))
                    except (TypeError, ValueError):
                        logger.warning("分类结果 index 非法，跳过: %s", item)
                        continue
                    by_index[idx] = item
            else:
                logger.warning("分类结果格式异常: %s", str(parsed)[:200])
        except Exception as e:  # noqa: BLE001
            logger.error("章节分类失败: %s", e, exc_info=True)

    out = []
    for s in sections:
        r = by_index.get(s["index"], {})
        out.append(
            {
                "index": s["index"],
                "title": s["title"],
                "suggested_name": r.get("suggested_name", ""),
                "is_template": bool(r.get("is_template", False)),
                "reason": r.get("reason", ""),
                "node_type": r.get("node_type") or None,
            }
        )
    return out


# ---------- 去歧义提取 ----------

_MAX_SECTION_CHARS = 8000  # 提取时章节文本截断上限，防止超长章节撑爆 prompt


_EXTRACT_META_TEMPLATE = """你是商务标模板整理专家。根据以下章节内容，给出模板元信息。

要求：
- 模板名称简洁准确，去掉"模板/文件"等冗余后缀
- 描述说明用途与适用场景，50 字以内

章节标题：{title}

章节内容（纯文本摘要）：
{content}

严格输出 JSON：{{"name": "模板名称", "description": "用途与适用场景50字以内"}}"""


_EXTRACT_TEMPLATE = """你是商务标模板整理专家。从标书章节中提取可复用模板，去掉会造成误用的歧义信息。

处理规则：
1. 保留通用法律/承诺/声明文本的结构与措辞。
2. 用占位符替换项目专属信息：
   招标人/采购人/甲方名称 → 【招标人名称】
   投标人/本公司/乙方名称 → 【投标人名称】
   项目名称/工程名称 → 【项目名称】
   日期 → 【日期】；编号 → 【编号】；金额 → 【金额】
3. 删除图片引用（如"图1"、"见下图"）与图片说明，删除项目专属的表格数据。
4. 输出 HTML：标题用 <h1>/<h2>，段落用 <p>，表格用 <table><tr><td>，列表用 <ul><li>/<ol><li>，强调用 <strong>/<em>。保留原文的表格与层级结构，不要输出 markdown。

章节标题：{title}

章节内容：
{content}

严格输出 JSON：{{"name": "模板名称", "description": "用途与适用场景50字以内", "content": "HTML模板内容"}}"""


def extract_template(section: dict) -> dict:
    """对单个章节去歧义提取。返回 {index, name, description, content, node_type}。

    HTML 节(docx 保真链路):内容走 generalize_template_with_llm 外科手术式
    find/replace,标签结构/表格/图片原样保留——与新增模板链路同源。
    纯文本节(pdf/txt 退化路径):LLM 整篇重写为 HTML(低保真兜底)。
    解析失败抛 ValueError。
    """
    if section.get("html"):
        return _extract_template_html(section)
    return _extract_template_text(section)


def _extract_template_html(section: dict) -> dict:
    """HTML 节保真提取:元信息一次 LLM 调用,内容走泛化替换不重写。"""
    from credit_library.services.template_fill import generalize_template_with_llm

    llm = _get_llm()
    meta_prompt = _EXTRACT_META_TEMPLATE.format(
        title=section.get("title") or "", content=section.get("text", "")[:1000]
    )
    resp = llm.invoke([HumanMessage(content=meta_prompt)])
    parsed = _parse_json(resp.content)
    if not isinstance(parsed, dict):
        raise ValueError("模型输出无法解析为 JSON")

    # 泛化:LLM 只返回 find/replace 清单,apply 到 HTML 文本节点,结构不动
    generalized, warnings = generalize_template_with_llm(section["html"])
    for w in warnings:
        logger.info("模板泛化告警: %s", w)

    # node_type 用关键词分类器(确定性,不依赖 LLM)
    from zhibiao.services.tender_node_classifier import classify_node_type
    node_type = classify_node_type(section.get("title") or "", section.get("text", ""))

    return {
        "index": section["index"],
        "name": str(parsed.get("name", "")).strip() or (section.get("title") or ""),
        "description": str(parsed.get("description", "")).strip(),
        "content": generalized,
        "node_type": node_type,
    }


def _extract_template_text(section: dict) -> dict:
    """纯文本节提取(LLM 整篇重写为 HTML)。pdf/txt 无结构化 HTML 时的兜底路径。"""
    llm = _get_llm()
    prompt = _EXTRACT_TEMPLATE.format(
        title=section["title"], content=section["text"][:_MAX_SECTION_CHARS]
    )
    resp = llm.invoke([HumanMessage(content=prompt)])
    parsed = _parse_json(resp.content)
    if not isinstance(parsed, dict):
        raise ValueError("模型输出无法解析为 JSON")
    from zhibiao.services.tender_node_classifier import classify_node_type
    return {
        "index": section["index"],
        "name": str(parsed.get("name", "")).strip(),
        "description": str(parsed.get("description", "")).strip(),
        "content": str(parsed.get("content", "")).strip(),
        "node_type": classify_node_type(section.get("title") or "", section.get("text", "")),
    }


# ---------- 查重 ----------

def _normalize_name(name: str) -> str:
    return re.sub(r"[\s（）()【】\[\]_\-—、，。]+", "", name or "")


_DEDUP_TEMPLATE = """以下是模板库中已有的模板，和本次新提取的模板。判断新提取模板是否与库中已有模板功能重复
（即两者是同一类可复用文档）。

已有模板：
{existing}

新提取模板：
{candidates}

严格输出 JSON 数组，每项对应一个新提取模板：
{{"index": 序号, "duplicate": true/false, "matched_id": 已有模板id或null, "matched_name": "对应已有模板名或null"}}"""


def dedup_templates(candidates: list[dict], library_id: int) -> list[dict]:
    """对候选与当前资信库模板查重，给每项附加 conflict 信息。"""
    from credit_library.models import BusinessTemplate

    existing = list(BusinessTemplate.objects.filter(library_id=library_id))
    for c in candidates:
        c["conflict"] = {
            "exists": False,
            "existing_template_id": None,
            "existing_template_name": None,
            "suggested_action": "none",
        }

    # 1) 确定性名称匹配（归一化后互相包含）
    for c in candidates:
        cn = _normalize_name(c.get("name", ""))
        if not cn:
            continue
        for t in existing:
            en = _normalize_name(t.name)
            if en and (cn in en or en in cn):
                c["conflict"] = {
                    "exists": True,
                    "existing_template_id": t.id,
                    "existing_template_name": t.name,
                    "suggested_action": "keep_old",
                }
                break

    # 2) 名称未命中的交给 LLM 语义比对
    pending = [c for c in candidates if not c["conflict"]["exists"]]
    if pending and existing:
        _semantic_dedup(pending, existing)
    return candidates


def _semantic_dedup(candidates: list[dict], existing: list) -> None:
    """LLM 语义比对，就地更新 candidates 的 conflict。"""
    existing_payload = [
        {"id": t.id, "name": t.name, "excerpt": (t.content or "")[:200]} for t in existing
    ]
    cand_payload = [
        {"index": c["index"], "name": c["name"], "excerpt": (c["content"] or "")[:300]}
        for c in candidates
    ]
    try:
        llm = _get_llm()
        prompt = _DEDUP_TEMPLATE.format(
            existing=json.dumps(existing_payload, ensure_ascii=False),
            candidates=json.dumps(cand_payload, ensure_ascii=False),
        )
        resp = llm.invoke([HumanMessage(content=prompt)])
        parsed = _parse_json(resp.content)
        if isinstance(parsed, list):
            matched = {
                int(item.get("index")): item for item in parsed if item.get("duplicate")
            }
            for c in candidates:
                m = matched.get(c["index"])
                if m:
                    c["conflict"] = {
                        "exists": True,
                        "existing_template_id": m.get("matched_id"),
                        "existing_template_name": m.get("matched_name"),
                        "suggested_action": "keep_old",
                    }
    except Exception as e:  # noqa: BLE001
        logger.error("语义查重失败: %s", e, exc_info=True)


# ---------- 章节缓存 ----------

class _SectionCache:
    """按 file_id 缓存切分后的章节，带 TTL。"""

    TTL = 30 * 60  # 30 分钟

    def __init__(self) -> None:
        self._data: dict = {}
        self._ts: dict = {}

    def set(self, file_id: str, sections: list[dict]) -> None:
        self._data[file_id] = sections
        self._ts[file_id] = time.time()
        self._prune()

    def get(self, file_id: str) -> list[dict] | None:
        ts = self._ts.get(file_id)
        if ts is None:
            return None
        if time.time() - ts > self.TTL:
            self._data.pop(file_id, None)
            self._ts.pop(file_id, None)
            return None
        return self._data.get(file_id)

    def _prune(self) -> None:
        now = time.time()
        stale = [k for k, t in self._ts.items() if now - t > self.TTL]
        for k in stale:
            self._data.pop(k, None)
            self._ts.pop(k, None)


section_cache = _SectionCache()
