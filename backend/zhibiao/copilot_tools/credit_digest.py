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

# ── 占位符词法（FIX A4：容错匹配，fail-closed 降级）────────────────
# 匹配必须容忍大小写（[[m1]]）、内部空格（[[M 1]]）与全角数字（[[M１]]）：
# 只认大写 [[M\d+]] 时，这些变体既躲过 render_placeholders 的回填，又躲过
# copilot_writer 的最后一道兜底清洗，会原样落进导出的 Word——恰好是本功能
# 要消灭的产物。
#
# 关键：捕获组返回**原样文本**（不做大小写/全角归一化）。回填时按
# `[[{name}]]` 精确查 mapping/keys，查不到即降级 [待补充]（既有 fail-closed
# 语义）。因此 [[m1]] 既不会被当成 [[M1]] 命中、也不会在 used_keys 里误报。
_WS_NOT_NL = r"[^\S\n]"          # 空白但排除换行：占位符不跨行
_DIGIT = r"[0-9０-９]"             # 半角 + 全角数字
# 允许 `[[M]]` 这种无号变体也被吃掉（M 后面可跟任意空白/数字）。
# 用非贪婪 `*?`：否则 `[[M1 ]]` 会把尾随空格吞进捕获组，规范 token 变成
# `[[M1 ]]` 而查表 miss；非贪婪下捕获组恒为 `M1`，与 keys 精确对齐。
_PLACEHOLDER_BODY = rf"[Mm](?:{_WS_NOT_NL}|{_DIGIT})*?"

# 两条正则都只捕获**名字**（方括号外的空白不算名字的一部分），故 `[[ M1 ]]`
# 与 `[[M1]]` 等价（外层空白归一），而 `[[M 1]]`（名字内部空白）仍 miss →
# 降级 [待补充]。
PLACEHOLDER_RE = re.compile(
    rf"\[\[{_WS_NOT_NL}*(?P<name>{_PLACEHOLDER_BODY}){_WS_NOT_NL}*\]\]"
)

# 图片语法 ![alt](dest)，且 dest 正好是清单占位符。用于"已知但无附件"时整段删除。
# alt 用 [^\]\n]* 而非 .*?：后者在 '![a](b) ![c]([[M5]])' 这类文本上会跨过前一个
# 图片的 '](' 一路回溯，把两张图连成一张删掉；[^\]\n]* 不允许 alt 含 ']' 或换行。
# 同样按**名字**查表（而非整 token）：否则 `![x]([[ M5 ]])` 这类外层带空格的
# 已知无附件条目会被整段删除漏掉，留下 `![x]()` 破图。
# 同时捕获 alt 与占位符名：alt 供回填前的错图拦截用（见 render_placeholders
# 的 _guard_image）。
_IMAGE_PLACEHOLDER_RE = re.compile(
    rf"!\[(?P<alt>[^\]\n]*)\]\s*\(\s*\[\[{_WS_NOT_NL}*"
    rf"(?P<name>{_PLACEHOLDER_BODY}){_WS_NOT_NL}*\]\]\s*\)"
)

# alt 与材料名的 2-gram 重叠率下限。实测标定：
#   必须拦下：型式试验报告 vs 示例变压器股份有限公司    → 0.154 / 0.118
#   必须放行：营业执照 vs 同名材料 1.000、企业营业执照 0.800、
#             型式试验报告 vs 型式试验报告材料 0.385
# 0.25 落在 0.154 与 0.385 之间。
# 注意：**不能拿 3-gram 命中当"相关"的旁证**——公司名里的"变压器"与产品名
# 共享该 3-gram，实测该判据对**全部**样本恒为 True（含两个必须拦下的错配）。
_ALT_MATERIAL_MIN_BIGRAM = 0.25


def _is_pdf_url(url: str) -> bool:
    """URL 指向 PDF 吗（忽略 ?X-Amz-… 预签名查询串）。"""
    from urllib.parse import urlsplit

    try:
        path = urlsplit(url or "").path
    except ValueError:
        return False
    return path.lower().endswith(".pdf")


def _alt_matches_material(alt: str, material_name: str) -> bool:
    """图片 alt 文本与材料名是否指向同一样东西。判不准时放行（fail-open）。"""
    from .credit_routing import _ngrams, _overlap

    alt = (alt or "").strip()
    material_name = (material_name or "").strip()
    if not alt or not material_name:
        return True                      # 无从比较，不拦
    return _overlap(_ngrams(alt, 2), material_name) >= _ALT_MATERIAL_MIN_BIGRAM


# 渲染字段里的 URL 清洗：title/type_label/number/valid_to 都是自由文本表单字段，
# 用户把 URL 粘进「编号」就会把预签名 URL 直接带进清单，破坏"URL 零次经过模型"。
_URL_RE = re.compile(r"https?://")

# 路由命中类别在本库没有材料时，注入清单位置的提示行。
# 刻意不含任何 `[[Mn]]`：它只是说"没有"，不会被 render_placeholders 当成占位符，
# 也不会被 used_keys 计入。返回空串则与"清单就是全部"在 prompt 里无法区分，
# 模型只能从一屏无关材料里硬挑一个当兜底。
_NO_MATERIAL_HINT = (
    "（本章无可匹配的资信材料：凡需证书/报告图片处一律输出 [待补充]，"
    "不得引用其他材料的占位符编号）"
)

MAX_PER_TITLE = 5           # 同标题在预算内最多占几条（防同类报告挤爆预算）
_ROUTE_MIN_QUOTA = 3        # 路由命中的类别至少保底几条
_LINE_SEP = "\n"            # 清单行分隔符
_LINE_SEP_COST = len(_LINE_SEP)     # 除首条外每条都要多付一个分隔符
# 清单行内 content_excerpt 的截断长度（FIX A1）。OCR 正文动辄上千字符，
# 整段渲染会让一条材料吃掉整个预算；60-80 字足以让模型看到"注册资本/甲方/
# 合同金额/经营范围"这类唯一正确答案的事实。同名常量便于按需调档。
_EXCERPT_RENDER_LEN = 70
# 占位符宽度上界 dummy：真实占位符 [[M1]]..[[M99]] 为 5-6 字符，[[M00]] 为 7 字符，
# 故用它估出的行宽恒 >= 真实行宽（预算估算偏保守，不会超支）。
_DUMMY_PLACEHOLDER = "[[M00]]"

# 渲染字段内的空白折叠：清单约定**一条材料一行**，OCR 正文里的换行若原样渲染，
# 行数会与占位符数脱节（调用方按行解析/计数），且 `有效期至\n2099` 之类会被拆行。
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class MaterialDigest:
    text: str = ""
    mapping: dict[str, str] = field(default_factory=dict)
    keys: dict[str, str] = field(default_factory=dict)
    # 占位符 → 材料可读名（title + type_label），供回填前的一致性体检。
    # 回填原先只认"编号存不存在"，不认"这条材料是不是本章要的"——正文里
    # `![110kV变压器型式试验报告]([[M1]])` 的 M1 是营业执照时照旧回填，
    # 报告章节于是贴满了营业执照。有名字才能比。
    names: dict[str, str] = field(default_factory=dict)


def _scrub(value) -> str:
    """字段级 URL 清洗：含 http(s):// 的自由文本字段整项丢弃。

    这些字段是表单自由文本，来源不可控——用户把预签名 URL 粘进「编号」或把附件
    链接写进「名称」，URL 就会绕过 mapping 直接落进清单正文，被模型原样抄进标书
    （而且预签名会失效）。宁缺勿滥：丢字段，保「清单里绝不出现 URL」这条不变量。
    """
    text = "" if value is None else str(value)
    return "" if _URL_RE.search(text) else text


def _clean(value, limit: int = 0) -> str:
    """清单行字段渲染：折叠空白（一行一条）→ 按需截断 → URL 清洗。

    截断放在清洗**之前**：清洗只对"将要渲染出去的文本"负责，被截掉的尾部不会
    进入清单，其中纵有 URL 也无从泄漏；反过来先清洗，会让尾部一个 URL 罚掉整段
    本可用的正文（OCR 长文里常见），白白丢掉注册资本/甲方法定代表人等硬事实。
    """
    text = _WS_RE.sub(" ", "" if value is None else str(value)).strip()
    if limit and len(text) > limit:
        text = text[:limit]
    return _scrub(text)


def _line(item: MaterialItem, placeholder: str) -> str:
    """单条材料清单行。不含 URL——URL 只在 mapping 里。

    除名称/类型/编号/有效期外，还渲染 purpose 与**截断后**的 content_excerpt
    （FIX A1）：阶段2 无工具，本清单是模型唯一的资信材料来源；只给名称时，
    模型面对「法定代表人姓名/注册资本/住所/经营范围/合同金额/甲方/报告编号」
    这类唯一正确答案的字段，只能写 [待补充] 或编造——违反硬事实纪律。
    """
    parts = [placeholder]
    title = _clean(item.title)
    if title:
        parts.append(title)
    type_label = _clean(item.type_label)
    if type_label:
        parts.append(type_label)
    number = _clean(item.number)
    if number:
        parts.append(f"编号{number}")
    valid_to = _clean(item.valid_to)
    if valid_to:
        parts.append(f"有效期至{valid_to}")
    purpose = _clean(item.purpose)
    if purpose:
        parts.append(purpose)
    excerpt = _clean(item.content_excerpt, limit=_EXCERPT_RENDER_LEN)
    if excerpt:
        parts.append(excerpt)
    return " · ".join(parts)


def _select(
    scored: list[tuple[MaterialItem, float]], routed: set[str], budget: int,
) -> list[MaterialItem]:
    """按分类别配额 + 同标题限流选出条目，累计字符不超预算。"""
    per_title: dict[str, int] = {}
    picked: list[MaterialItem] = []
    used_chars = 0
    seen: set[str] = set()   # 已选条目的稳定 key，防止两轮之间重复取中

    def _try_add(item: MaterialItem) -> bool:
        nonlocal used_chars
        # 同一条目只能出现一次：round1 的路由保底已取走的条目，
        # round2 按全局分数填充时 _try_add 会**再次**命中它（只查了同标题计数），
        # 使同一条材料拿到两个占位符 —— 模型据此把同一张证书插图两次。
        if item.key in seen:
            return False
        if per_title.get(item.title, 0) >= MAX_PER_TITLE:
            return False
        # 成本必须等于**真实渲染后的整行**再加分隔符，而不是 title+type_label 的估算：
        # 行里还有 '编号{number}' 与 '有效期至{valid_to}'，且 number 往往是长串
        # （统一社会信用代码 18 位、专利号、身份证号 18-23 字符）。旧估算漏掉这两项，
        # 于是 budget=8000 实际能堆出近 12000 字符的清单。
        # 这里直接调用 _line 本身（而非手写求和），所以 FIX A1 新增的 purpose /
        # 截断 content_excerpt 自动计入成本，无需再改本处；_DUMMY_PLACEHOLDER 是
        # 宽度上界，估算恒不低报。
        # 注意 _line 内含 FIX 5 的 URL 清洗，cost 随之少算被丢弃的字段——与渲染一致。
        cost = len(_line(item, _DUMMY_PLACEHOLDER)) + _LINE_SEP_COST
        if used_chars + cost > budget:
            return False
        per_title[item.title] = per_title.get(item.title, 0) + 1
        seen.add(item.key)
        picked.append(item)
        used_chars += cost
        return True

    # 第一轮：给路由命中的类别各分配保底配额。
    # 必须 sorted：routed 是 set[str]，迭代顺序随 PYTHONHASHSEED 逐进程变化，
    # 谁先拿到配额会直接改变 [[M1]]..[[Mn]] 的编号与最终入选集合——同一章
    # 两次运行产出不同清单（只有预算不绑定时才碰巧稳定）。
    for category in sorted(routed):
        quota = 0
        for item, _score in scored:
            if quota >= _ROUTE_MIN_QUOTA:
                break
            if item.category != category:
                continue
            if _try_add(item):
                quota += 1

    # 第二轮：剩余预算按全局分数填充（已选条目由 seen 挡下，不再重复）
    for item, _score in scored:
        _try_add(item)

    return picked


def _normalize_exclude_keys(exclude_keys) -> frozenset:
    """把 exclude_keys 归一为可 O(1) 查的 frozenset。

    入参放宽：None / set / list / tuple / 生成器等**任意字符串可迭代**都接受；
    单个字符串按"一个 key"处理（否则会被逐字符拆开，静默失效）。
    不可迭代时由调用方 try/except 兜底（fail-open 返回空清单）。
    """
    if not exclude_keys:
        return frozenset()
    if isinstance(exclude_keys, str):
        return frozenset({exclude_keys})
    return frozenset(str(k) for k in exclude_keys)


def collect_credit_digest(
    company_id: Optional[int], title: str, context_text: str = "",
    budget: int = 8000, exclude_keys=None,
) -> MaterialDigest:
    """构建材料清单。无 company_id、无材料或任何异常时返回空 digest。

    exclude_keys: 需要剔除的材料稳定 key（如 {"qualification:12"}），用于跨章
    去重（FIX A2，服务端确定性排除，不再靠 prompt 里的 opaque key 让模型自己猜）。
    None（默认）或空集合 = 不排除任何材料。剔除发生在**打分之前**，被排除的
    条目既不占预算、也拿不到占位符、更不可能被 round2 重新选中。
    """
    if not company_id:
        return MaterialDigest()
    try:
        excluded = _normalize_exclude_keys(exclude_keys)
        items = build_index(company_id)
        if excluded:
            items = [it for it in items if it.key not in excluded]
        if not items:
            return MaterialDigest()
        routed = route_categories(f"{title}\n{context_text}", title_text=title)
        scored = score_items(title, context_text, items)
        # 路由命中即**硬过滤**到命中类别（原设计为"只加权、不做硬过滤"）。
        # 只加权时 round2 会把无关类别按分数一路填满预算——实测任务 169 一章
        # 80/80 全进、预算 8000 只用了 5503，模型面对一屏无关材料时无从判断
        # "清单里没有"，只能抓第一个占位符兜底：营业执照就是这样被贴进
        # 「110kV变压器型式试验报告」章节的。
        # 路由为空（词表未覆盖）才退回全量 Top-K，保留原"不会一条不取"的兜底。
        if routed:
            pool = [pair for pair in scored if pair[0].category in routed]
            if not pool:
                # 命中类别在本库一条材料都没有：这是"没有"，不是"清单就是全部"。
                return MaterialDigest(text=_NO_MATERIAL_HINT)
        else:
            pool = scored
        picked = _select(pool, routed, budget)
        if not picked:
            return MaterialDigest()

        lines, mapping, keys, names = [], {}, {}, {}
        for idx, item in enumerate(picked, start=1):
            placeholder = f"[[M{idx}]]"
            lines.append(_line(item, placeholder))
            keys[placeholder] = item.key
            names[placeholder] = " ".join(
                p for p in (item.title, item.type_label) if p)
            if item.file_url:
                # 有附件的才建立 URL 映射；无附件的条目仅可供文字引用
                mapping[placeholder] = item.file_url

        text = "\n".join(lines)
        logger.info(
            f"[credit_digest] 资信库 {company_id} 选中 {len(picked)}/{len(items)} 条 "
            f"(路由类别={sorted(routed) or '无'})"
        )
        return MaterialDigest(text=text, mapping=mapping, keys=keys, names=names)
    except Exception as e:
        # fail-open（返回空清单，绝不抛）。但必须留栈：这是静默降级，
        # 与 credit_index.build_index 的 logger.exception 一致，
        # 否则线上"清单突然空了"只能看到一行无栈信息，无从定位。
        logger.exception(f"[credit_digest] 材料清单构建失败，返回空: {e}")
        return MaterialDigest()


def render_placeholders(
    text: str, digest: MaterialDigest, node_title: str = "",
) -> str:
    """把正文中的 [[Mn]] 回填为真实 URL。

    - **说明与材料对不上（错图）→ 降级 [待补充]，并记 warning**
    - 已知且有附件 → 真实 URL；URL 含 ')' 时用尖括号包裹，避免截断 Markdown 链接
    - 已知但无附件 → 连整段 ![alt]([[Mn]]) 一并删除，不留破图
    - 未知（模型编造）→ 降级为 [待补充]，并记 warning

    匹配是容错的（FIX A4：大小写/内部空格/全角数字变体一律命中），但查表按
    原样的 `[[{name}]]` 精确比对——变体查不到即降级 [待补充]，不猜测、不归一化：
    fail-closed 优先于"猜中模型想写哪条"。
    """
    if not text:
        return text
    unknown: set[str] = set()

    def _guard_image(match: re.Match) -> str:
        """图片语法的统一闸口，优先级：错图 > 无附件 > 正常回填。

        **错图拦截**是本函数的重点：占位符只校验"编号存不存在"时，模型可以拿
        清单里**任何**一条材料的编号顶替——实测任务 169 的「110kV变压器型式试验
        报告」章节就是这样贴满了营业执照。这里比对 alt 与材料名，对不上就降级
        [待补充]：宁可少一张图（评标人一眼看出待补），也不能贴错图（构成实质性
        偏离）。判不准时 `_alt_matches_material` fail-open，不误伤。

        "已知但无附件"仍走整段删除：只把 [[Mn]] 换成 "" 会留下 `![证书名]()`，
        空目标图片在导出的 Word 里是一张破图，整段删掉才是"什么都没插"。
        查表用规范化后的 `[[{name}]]`（外层空白不计入名字），与回填同一口径。
        """
        placeholder = f"[[{match.group('name')}]]"
        material = digest.names.get(placeholder)
        if material and not _alt_matches_material(match.group("alt"), material):
            logger.warning(
                "[credit_digest] 图片说明与材料不匹配，已降级为[待补充]（错图拦截）: "
                "章节=%r alt=%r → %s = %r",
                node_title, match.group("alt"), placeholder, material)
            return "[待补充]"
        url = digest.mapping.get(placeholder)
        if url and _is_pdf_url(url):
            # PDF 材料不能走图片语法：pandoc 把 `![x](y.pdf)` 输出成 `<embed>`，
            # 编辑器渲染不了（表现为整章空白），导出层的 material_resolver 又只遍历
            # `<img>`，于是证书**两头都不见**（任务 169 节点 4840 实测）。
            # 改写成普通链接：编辑器里可点击、浏览器可直接预览；
            # 导出层再把这类链接转成页图嵌入 Word（见 material_resolver）。
            logger.info(
                "[credit_digest] PDF 材料改写为链接: 章节=%r %s = %r",
                node_title, placeholder, material)
            return f"[{match.group('alt')}（PDF）]({url})"
        if url or placeholder not in digest.keys:
            return match.group(0)
        return ""

    text = _IMAGE_PLACEHOLDER_RE.sub(_guard_image, text)

    def _sub(match: re.Match) -> str:
        placeholder = f"[[{match.group('name')}]]"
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
    """提取正文实际用到的材料稳定 key，供跨章去重。

    容错匹配（FIX A4）下 `[[m1]]`/`[[M 1]]` 也会被 findall 命中，但捕获组是
    **原样文本**，按 `[[{name}]]` 查表必然 miss —— 不计入、不误报（`[[m1]]`
    不得被算成 `[[M1]]` 用掉了，否则会错误地把该材料从后续章节里排除）。
    """
    if not text:
        return set()
    out: set[str] = set()
    for name in PLACEHOLDER_RE.findall(text):
        key = digest.keys.get(f"[[{name}]]")
        if key:
            out.add(key)
    return out
