"""业务类型（bid_kind）自动识别

用户不再手选业务类型（原表单项已下线），改为在招标文件解析完成后自动判断：
  1. 关键词规则（快速路径，零成本、确定性强）
  2. LLM 结构化输出兜底（with_structured_output 模式）

识别结果写回 TaskBid.bid_kind，并在写作 prompt 中注入业务类型提示。

取值与 TaskBid.bid_kind 保持一致：
  0=工程类  1=投资类  2=设备采购类
"""
import logging

logger = logging.getLogger(__name__)

BID_KIND_LABELS = {0: "工程类", 1: "投资类", 2: "设备采购类"}

# 分类依据（送 LLM 时也用这段定义）
_KIND_DEFINITIONS = """0=工程类：建设工程施工、安装工程、EPC/DB总承包、土建、市政、水利水电、
装饰装修、工程量清单计价等，核心交付物是工程实体或施工服务；
1=投资类：投资开发、投融资+建设运营一体化（BOT/PPP/特许经营）、项目投资建设方招标等，核心是投资与融资能力；
2=设备采购类：货物采购、设备/材料/仪器采购及供货、供货范围与货物清单、设备选型与供货安装调试等，核心交付物是货物产品。"""

# 关键词规则：按业务特征词计数，命中最多的胜出；并列或全零返回 None 走 LLM
_KIND_KEYWORDS = {
    0: ["施工", "总承包", "工程量清单", "土建", "安装工程", "市政", "水利水电", "装饰装修",
        "施工组织设计", "工期", "竣工验收", "建设规模", "安全生产许可证", "建造师"],
    1: ["投资", "融资", "BOT", "PPP", "特许经营", "运营维护一体化", "社会资本方", "投资建设方"],
    2: ["货物采购", "设备采购", "供货", "货物清单", "采购清单", "设备选型", "供货范围",
        "交货期", "质保期", "原厂授权", "产品参数", "品牌要求", "供货安装调试"],
}

# 送 LLM 的招标文件截断长度：业务类型信号集中在公告/项目概况部分，头部即可覆盖
_MAX_HEAD_CHARS = 12000


def classify_bid_kind(md_text: str) -> tuple[int, str] | None:
    """根据招标文件文本判断业务类型。

    Returns:
        (bid_kind, source)：source 为 'rule'（关键词规则）或 'llm'；
        无法判断时返回 None（调用方保持原值不动）。
    """
    if not md_text or not md_text.strip():
        return None

    head = md_text[:_MAX_HEAD_CHARS]

    rule_result = _classify_by_rules(head)
    if rule_result is not None:
        return rule_result

    return _classify_by_llm(head)


def _classify_by_rules(text: str) -> tuple[int, str] | None:
    """关键词计数规则。唯一最高分才采纳，避免模糊信号误判。"""
    scores = {kind: sum(1 for kw in kws if kw in text) for kind, kws in _KIND_KEYWORDS.items()}
    best_kind = max(scores, key=scores.get)
    best_score = scores[best_kind]
    if best_score == 0:
        return None
    # 并列最高分视为模糊信号，交 LLM 兜底
    if list(scores.values()).count(best_score) > 1:
        return None
    return best_kind, "rule"


def _classify_by_llm(text: str) -> tuple[int, str] | None:
    """LLM 结构化输出兜底。任何异常都吞掉并返回 None，绝不阻塞解析主流程。"""
    schema = {
        "title": "BidKindClassifier",
        "type": "object",
        "description": "招标文件业务类型分类结果",
        "properties": {
            "bid_kind": {
                "type": "integer",
                "description": "业务类型：0=工程类，1=投资类，2=设备采购类",
            },
        },
        "required": ["bid_kind"],
    }

    try:
        from zhibiao import chat_model

        structured_llm = chat_model.with_structured_output(schema)
        prompt = f"""你是招投标领域专家。请根据以下招标文件内容判断项目的业务类型。

## 业务类型定义
{_KIND_DEFINITIONS}

## 招标文件内容（节选）
{text}

## 要求
1. 只依据文件内容判断，不要臆测
2. 只输出一个 bid_kind 整数值"""

        result = structured_llm.invoke(prompt)
        kind = result.get("bid_kind")
        if kind in BID_KIND_LABELS:
            return int(kind), "llm"
    except Exception as e:
        logger.warning(f"[bid_kind] LLM 分类失败，保持原值: {e}")
    return None


def build_bid_kind_note(bid_kind: int) -> str:
    """生成注入写作 prompt 的业务类型提示段。kind 非法时返回空串。"""
    label = BID_KIND_LABELS.get(bid_kind)
    if not label:
        return ""
    return (
        f"## 项目业务类型\n"
        f"系统根据招标文件自动判断本项目为「{label}」。"
        f"请确保章节内容符合该类项目的行业惯例与表达习惯"
        f"（工程类侧重施工组织与工艺，投资类侧重投融资与运营能力，"
        f"设备采购类侧重供货、选型与售后服务）。"
    )
