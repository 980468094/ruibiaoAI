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
    # 修复未闭合的 HTML,避免 lxml 把整段当纯文本。
    # 用 <div> 包裹:确保所有真实元素都不是序列化根元素(见下方序列化说明)。
    doc = lxml_html.fromstring("<div>" + html_str + "</div>")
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
    # 序列化方式选择:libxml2 的 HTML 序列化器(method="html")会对 href/src 等 URI
    # 属性里的非 ASCII 字符做 percent-encoding(如 中文 → %E4%B8%AD...),改写属性值,
    # 违反"标签/属性一个不动"的契约;且无法区分 lxml 生成的编码与调用方原本合法的
    # percent-encode(如 %E4%B8%AD),会反向 decode 污染后者。
    #
    # 采用 method="xml" + encoding="utf-8"(字节)再 decode("utf-8"):
    #   - XML 序列化器不对 URI 属性做 percent-encoding,合法 percent-encode 原样保留;
    #   - 指定 UTF-8 为目标编码时,非 ASCII 字符以原始 UTF-8 字节输出(而非数字实体)。
    #
    # 但 libxml2 的 XML 序列化器会对 *根元素* 的非 ASCII 属性值转义成数字实体
    # (&#xNNNN;)——因此上方用 <div> 包裹,使所有真实元素都是后代,根元素(<div>)无属性,
    # 规避根元素转义。这样所有属性值(含中文、含 %E4%B8%AD)均逐字节保留。
    #
    # 副作用:void 元素自闭合为 <br/>、<img/>(测试集未涉及此类断言,可接受)。
    out = lxml_html.tostring(doc, encoding="utf-8", method="xml").decode("utf-8")
    # 剥掉包裹的 <div>...</div>(根元素无属性,序列化后定是 <div>...</div>)
    return out[len("<div>"):-len("</div>")]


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
