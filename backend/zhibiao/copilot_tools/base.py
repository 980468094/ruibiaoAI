"""
公共工具函数
"""
import logging
from datetime import timedelta
from typing import Optional
from urllib.parse import urlparse, unquote

from credit_library.models import CreditLibrary

logger = logging.getLogger(__name__)


def get_file_url(file_list_obj) -> str:
    """
    从 FileList 对象或 dict 获取文件 URL。

    按产品全局引擎配置返回链接：配 MinIO 走预签名 URL，配本地走原始 file_url。
    所有 copilot 工具共用此处，保证 LLM 写入正文的附件链接可直接访问。

    支持两种输入：
    - ORM 对象（有 file_url 属性）
    - 序列化后的 dict（有 "file_url" 键）
    """
    if not file_list_obj:
        return ""
    # 统一获取 file_url：兼容 dict 和 ORM 对象
    if isinstance(file_list_obj, dict):
        url = file_list_obj.get("file_url")
    else:
        if not hasattr(file_list_obj, "file_url"):
            return ""
        url = file_list_obj.file_url
    if url:
        from application import dispatch
        from dvadmin.utils.minio_storage import minio_get_object_url, is_http_url
        file_engine = dispatch.get_system_config_values("file_storage.file_engine") or 'local'
        # 配置为 minio，或者 URL 是 MinIO 链接时，进行签名
        # 这样即使配置为 local，但实际文件在 MinIO 上，也能正确签名
        if file_engine == 'minio' or (is_http_url(url) and _is_minio_endpoint(url)):
            from dvadmin.utils.minio_storage import minio_get_object_url
            # 正文中插入的附件链接需要较长有效期，避免用户隔段时间查看时链接失效
            # MinIO 预签名 URL 最长有效期 7 天
            # preview=False 生成不带 response-content-disposition 的短 URL，
            # 避免中文文件名导致 URL 过长而在存储过程中被截断
            return minio_get_object_url(url, expires=timedelta(days=7), preview=False)
        return url
    return ""


def _is_minio_endpoint(url: str) -> bool:
    """判断 URL 是否是 MinIO 端点（通过常见 MinIO 端口或路径特征判断）"""
    try:
        parsed = urlparse(url)
        # 常见 MinIO API 端口：9000
        if parsed.port in (9000, 9001):
            return True
        # 检查 URL 主机是否是 MinIO 服务器（通过配置判断）
        from application import dispatch
        minio_host = dispatch.get_system_config_values("file_storage.minio_host") or ""
        if minio_host and parsed.hostname and parsed.hostname in minio_host:
            return True
    except Exception:
        logger.debug("MinIO host 判断失败(按非 MinIO 处理): %s", url, exc_info=True)
    return False


def join_within_budget(parts: list[str], total: int, max_chars: int) -> str:
    """把条目拼成给模型的文本，超预算时**整条丢弃，绝不切断单条**。

    为什么不能对 join 后的整串做 `body[:max_chars]`：那会把最后一条从中间切断，
    在实际数据上就是切断 `![]( <预签名URL> )` 里的 URL。截断的 URL 比省略更糟——
    它看起来仍是一个格式完好的 markdown 图片链接，模型会原样抄进生成标书，
    产出一张永远加载不出来的图。故此处只累加**完整**条目，装不下的一条整条丢弃
    （返回条数因此可能少于预算允许的最大条数，这是预期行为）。

    Args:
        parts: 已渲染好的条目文本（每条一段，内部可含多行）。
        total: 数据库中的真实总条数（用于表头提示还有多少条未列出）。
        max_chars: **正文**字符预算，不含表头。

    Returns:
        total > 实际列出条数 时（省略可能来自条数上限，也可能仅来自字符预算）
        为 `共 {total} 条，已列出前 {实际列出条数} 条。\\n\\n`
        加已装入条目的拼接结果；否则仅为拼接结果。parts 为空且 total 为 0 时返回 ""。
    """
    shown: list[str] = []
    used = 0
    for part in parts:
        # 分隔符 "\n\n" 只在已有条目时计入，与最终 join 结果一致
        cost = len(part) + (2 if shown else 0)
        if used + cost > max_chars:
            break       # 装不下就停在这里，本条及后续整条丢弃
        shown.append(part)
        used += cost
    # 表头判据必须是"真的省略了条目"，即 total > len(shown)，而不是 total > len(parts)。
    # 用 len(parts) 会在**正好卡在字符预算**时漏报表头：调用方传来的 parts 已被条数上限
    # 截过，total 与 len(parts) 相等（例如 50 条上限装下 20 条），于是明明丢了 30 条却
    # 一声不吭。消费端（技术标 prompt 中标题为"(资信库查询结果,可直接采用)"）会把残缺
    # 清单当成完整结果。
    header = (
        f"共 {total} 条，已列出前 {len(shown)} 条。\n\n"
        if total > len(shown) else ""
    )
    return header + "\n\n".join(shown)


def mask_id_number(value: str) -> str:
    """脱敏身份证号，使其可安全进入发往外部 LLM 的提示词。

    为什么必须脱敏：人员数据会被拼进章节 prompt（资信材料清单、query_staff 工具
    结果），而 prompt 是发给**外部** LLM 服务的。模型从来不需要逐位读到号码原文——
    标书正文引用的是随附的身份证扫描件（id_card_front / id_card_back 链接），
    不是一段转抄出来的数字。因此保留首尾便于人工核对是哪一人的证件，
    中间一律打码。

    规则（输出与原值等长，便于调用方按列宽对齐）：
    - 标准 18 位 CN 身份证保留前 6 后 4，中间等长打码：
      '110101199003071234' -> '110101********1234'
    - 8 <= len < 18：保留前 2 后 2，中间等长打码（仍隐藏大部分）
    - len < 8：整体打码为 '*' * len
    - 空值 / None -> ''；非数字输入走同一长度规则，绝不抛错
      （该字段在库里是自由文本，历史脏数据是常态）

    Args:
        value: 身份证号原文，可能为空或格式不合法。

    Returns:
        脱敏后的等长字符串；空值返回 ""。
    """
    if not value:
        return ""
    n = len(value)
    if n < 8:
        return "*" * n
    # 18 位是标准 CN 身份证长度；更长的非法值同样按此比例处理，
    # 避免"越长反而露得越多"
    keep_head, keep_tail = (6, 4) if n >= 18 else (2, 2)
    return f"{value[:keep_head]}{'*' * (n - keep_head - keep_tail)}{value[n - keep_tail:]}"


def resolve_company_id(company_name_or_id) -> Optional[int]:
    """
    解析 company_id

    支持两种输入：
    - 数字 ID：直接返回
    - 名称字符串：通过 CreditLibrary.name 查找

    Returns:
        int: 资信库 ID，未找到返回 None
    """
    if not company_name_or_id:
        return None
    if isinstance(company_name_or_id, int):
        return company_name_or_id
    try:
        return int(company_name_or_id)
    except (ValueError, TypeError):
        pass
    try:
        library = CreditLibrary.objects.filter(
            name=company_name_or_id, is_deleted=False
        ).first()
        if library:
            return library.id
    except Exception as e:
        logger.error(f"按名称查找资信库失败: {e}")
    return None
