"""通过企查查 MCP 查询企业工商信息。

调用 qcc-company 服务的 `get_company_registration_info` 工具，返回结构化字段
供 CompanyInfo 自动填充。协议为 MCP Streamable HTTP，服务器无状态，直接 POST
tools/call JSON-RPC 请求并从 SSE 事件流中提取 result 即可。

字段映射详见 `_FIELD_MAP` 与 `_normalize_result`。
"""
import json
import logging
import re
from typing import Any, Dict, Optional

import requests

from application.settings import QCC_MCP_BASE_URL, QCC_MCP_TIMEOUT, QCC_MCP_TOKEN

logger = logging.getLogger(__name__)

# 企查查返回字段 → CompanyInfo 模型字段
_FIELD_MAP = {
    "企业名称": "company_name",
    "统一社会信用代码": "unified_social_credit_code",
    "法定代表人": "legal_person",
    "成立日期": "established_at",
    "注册资本": "registered_capital_10k",
    "注册地址": "company_address",
    "登记机关": "registration_authority",
    "经营范围": "business_scope",
    "营业期限": "business_term",
    "企业类型": "enterprise_type_raw",
}

# 企查查企业类型（中文） → 系统 ENTERPRISE_TYPES choices key
# 系统选项：1国有 / 2有限责任公司 / 3私营 / 4联营 / 5外商投资 / 6集体 / 7个人独资 / 8股份有限公司 / 9有限合伙
def _map_enterprise_type(raw: str) -> Optional[str]:
    if not raw:
        return None
    text = raw.strip()
    # 顺序敏感：先具体后通用
    if "股份有限公司" in text:
        return "8"
    if "有限合伙" in text or "普通合伙" in text or "合伙企业" in text:
        return "9"
    if "个人独资" in text:
        return "7"
    if "外商" in text or "港澳台" in text or "外资" in text or "中外合作" in text or "中外合资" in text:
        return "5"
    if "国有" in text and "独资" in text:
        return "1"
    if "集体" in text:
        return "6"
    if "联营" in text:
        return "4"
    if "有限责任公司" in text or "有限公司" in text:
        # 有限责任公司（国有独资）单独归 1
        if "国有独资" in text:
            return "1"
        return "2"
    return "3"  # 兜底按私营企业


def search_company_info(company_name: str) -> Dict[str, Any]:
    """
    调用企查查 MCP `get_company_registration_info` 获取企业工商登记信息。

    Args:
        company_name: 企业完整名称或 18 位统一社会信用代码

    Returns:
        dict: 已规范化、可直接创建 CompanyInfo 的字段。查询失败或无数据返回 {}。
    """
    if not company_name or not company_name.strip():
        return {}
    if not QCC_MCP_TOKEN:
        logger.error("企查查 MCP 未配置 token（config.ini [qcc] token）")
        return {}

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "get_company_registration_info",
            "arguments": {"searchKey": company_name.strip()},
        },
    }
    url = f"{QCC_MCP_BASE_URL.rstrip('/')}/company/stream"
    headers = {
        "Authorization": f"Bearer {QCC_MCP_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=QCC_MCP_TIMEOUT)
    except requests.RequestException as e:
        logger.exception("企查查 MCP 请求失败: %s", e)
        return {}

    if resp.status_code != 200:
        logger.error("企查查 MCP HTTP %s: %s", resp.status_code, resp.text[:200])
        return {}

    # SSE 响应头未带 charset，requests 默认 latin-1 会弄乱中文；强制 UTF-8
    resp.encoding = "utf-8"
    qcc_data = _extract_sse_result(resp.text)
    if not qcc_data:
        logger.warning("企查查 MCP 未返回有效结果: %s", resp.text[:300])
        return {}

    return _normalize_result(qcc_data)


def _extract_sse_result(sse_text: str) -> Dict[str, Any]:
    """从 SSE 事件流中提取 tools/call 返回的 JSON 数据。

    响应格式：
        event: message
        data: {"result":{"content":[{"type":"text","text":"<JSON str>"}]},"jsonrpc":"2.0","id":3}
    """
    for line in sse_text.splitlines():
        if not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        # JSON-RPC error
        if "error" in obj:
            logger.error("企查查 MCP JSON-RPC 错误: %s", obj["error"])
            return {}
        result = obj.get("result") or {}
        # MCP 返回结构：result.content[] 每项 type=text 时 text 内是 JSON 字符串
        for item in result.get("content", []) or []:
            if item.get("type") != "text":
                continue
            text = item.get("text") or ""
            if not text:
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                # 企查查某些情况直接返回文本描述而非 JSON
                logger.info("企查查返回非 JSON 文本: %s", text[:200])
                return {}
            if isinstance(parsed, dict):
                return parsed
        # 部分情况直接跳过 content 返回结构化 result
        if isinstance(result, dict) and result and "content" not in result:
            return result
    return {}


def _normalize_result(qcc: Dict[str, Any]) -> Dict[str, Any]:
    """将企查查原始返回字段映射并规范化为 CompanyInfo 可用字段。"""
    out: Dict[str, Any] = {}

    for cn_key, en_key in _FIELD_MAP.items():
        v = qcc.get(cn_key)
        if v is None or v == "":
            continue
        out[en_key] = str(v).strip()

    # 注册资本：如 "4114113.182万元" → 提取数字（单位万元）
    cap = out.get("registered_capital_10k")
    if cap:
        num = _parse_capital_wan(cap)
        if num is not None:
            out["registered_capital_10k"] = num
        else:
            out.pop("registered_capital_10k", None)

    # 营业期限："1987-09-15至2040-04-09" 或 "xxxx年xx月xx日至xxxx年xx月xx日" 或 "无固定期限"
    term = out.get("business_term")
    if term:
        start, end = _split_business_term(term)
        if start:
            out["business_term_start"] = start
        if end:
            out["business_term_end"] = end
        out.pop("business_term", None)

    # 成立日期：企查查已返回 YYYY-MM-DD，保险起见再归一化
    est = out.get("established_at")
    if est:
        norm = _normalize_date(est)
        if norm:
            out["established_at"] = norm
        else:
            out.pop("established_at", None)

    # 企业类型：中文 → choices key，同时保留原字符串供前端展示
    etype_raw = out.pop("enterprise_type_raw", "")
    mapped = _map_enterprise_type(etype_raw)
    if mapped:
        out["enterprise_type"] = mapped

    # 统一社会信用代码：18 位大写
    uscc = out.get("unified_social_credit_code")
    if uscc:
        uscc = uscc.upper().replace(" ", "")
        if len(uscc) == 18:
            out["unified_social_credit_code"] = uscc
        else:
            out.pop("unified_social_credit_code", None)

    return out


def _parse_capital_wan(text: str) -> Optional[str]:
    """注册资本字符串转万元数值字符串。企查查默认已按万元给出。"""
    m = re.search(r"([\d,]+\.?\d*)", text)
    if not m:
        return None
    val_str = m.group(1).replace(",", "")
    try:
        val = float(val_str)
    except ValueError:
        return None
    # "亿"换算到"万"
    if "亿" in text and "万" not in text:
        val *= 10000
    return str(val)


def _normalize_date(text: str) -> Optional[str]:
    """把 YYYY年MM月DD日 / YYYY/MM/DD / YYYY-MM-DD 统一成 YYYY-MM-DD。"""
    if not text:
        return None
    t = text.strip().replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if not m:
        return None
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def _split_business_term(text: str):
    """拆分 "YYYY-MM-DD至YYYY-MM-DD"。无固定期限或格式异常时返回 (None, None)。"""
    if not text:
        return None, None
    t = text.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-").strip()
    if "至" not in t:
        return None, None
    parts = t.split("至", 1)
    start = _normalize_date(parts[0])
    end = _normalize_date(parts[1]) if len(parts) > 1 else None
    return start, end
