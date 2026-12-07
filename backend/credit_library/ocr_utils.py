import json
import logging
import os
import re
from datetime import date
from typing import Literal, Optional

from langchain_core.messages import SystemMessage, HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from rapidocr_onnxruntime import RapidOCR

from application.settings import MODEL_NAME, API_KEY, MODEL_SERVER

logger = logging.getLogger(__name__)

THINK_TAG_RE = re.compile(r"<think>[\s\S]*?</think>\s*", re.IGNORECASE)

# 初始化 RapidOCR（模块级别单例）
_rapid_ocr = RapidOCR()


# ---------- Pydantic 结构化输出 schema ----------
# 字段与 CompanyInfo 模型完全一致

class CompanyLicenseInfo(BaseModel):
    """营业执照识别结果，字段与 CompanyInfo 模型一一对应。"""

    company_name: str = Field(default="", description="企业名称")
    unified_social_credit_code: str = Field(default="", description="统一社会信用代码")
    legal_person: str = Field(default="", description="法定代表人")
    enterprise_type: Literal["1", "2", "3", "4", "5", "6", "7", "8", "9", ""] = Field(
        default="",
        description="企业类型编号：1=国有企业, 2=有限责任公司, 3=私营企业, 4=联营企业, 5=外商投资企业, 6=集体所有制, 7=个人独资企业, 8=股份有限公司, 9=有限合伙企业",
    )
    established_at: str = Field(default="", description="成立日期，格式 YYYY-MM-DD")
    registered_capital_10k: str = Field(default="", description="注册资本（万元），只填数字，如 1000")
    company_address: str = Field(default="", description="企业住所/注册地址")
    registration_authority: str = Field(default="", description="登记机关")
    business_term_start: str = Field(default="", description="营业期限起，格式 YYYY-MM-DD")
    business_term_end: str = Field(default="", description="营业期限止，格式 YYYY-MM-DD")
    bank_name: str = Field(default="", description="开户银行")
    bank_account: str = Field(default="", description="开户账号")
    business_scope: str = Field(default="", description="经营范围")


# ---------- LLM 调用容错 ----------

def _structured_invoke(llm, schema, messages):
    """
    调用 structured_llm.invoke，若模型返回 <think> 标签导致 JSON 解析失败，
    则回退到普通 invoke + 手动提取 JSON。
    """
    structured_llm = llm.with_structured_output(schema)
    try:
        return structured_llm.invoke(messages)
    except Exception as e:
        logger.warning("structured output 解析失败，回退手动提取: %s", e)

    # 回退：追加 JSON 输出指令后普通调用
    fields = ", ".join(f'"{f}"' for f in schema.model_fields)
    json_hint = HumanMessage(content=(
        "请严格以 JSON 格式输出，不要输出任何其他文字、解释或 markdown 标记。"
        f"JSON 字段：{{{fields}}}。"
        "只输出一个 JSON 对象，不要用 ```json 代码块包裹。"
    ))
    raw = llm.invoke(messages + [json_hint])
    content = raw.content if hasattr(raw, "content") else str(raw)
    # 去除 <think> 标签
    content = THINK_TAG_RE.sub("", content).strip()
    # 提取 JSON（支持 ```json 块或裸 JSON 对象/数组）
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", content)
    if m:
        content = m.group(1).strip()
    else:
        # 取第一个 { 或 [ 到最后一个对应的 } 或 ]
        first_obj, last_obj = content.find("{"), content.rfind("}")
        first_arr, last_arr = content.find("["), content.rfind("]")
        if first_obj >= 0 and last_obj > first_obj and (first_arr < 0 or first_obj <= first_arr):
            content = content[first_obj : last_obj + 1]
        elif first_arr >= 0 and last_arr > first_arr:
            content = content[first_arr : last_arr + 1]
    return schema.model_validate_json(content)


# ---------- 内部工具 ----------

_OCR_MAX_SIDE = 1600  # 图片长边超过此值时等比压缩，减少 RapidOCR 推理耗时


def _ocr_image(file_path: str) -> str:
    """使用 RapidOCR 识别图片文字，返回拼接后的纯文本。
    对过大图片先等比压缩到长边 <= _OCR_MAX_SIDE，避免大图推理耗时过长。"""
    from PIL import Image

    img = Image.open(file_path)
    w, h = img.size
    max_side = max(w, h)
    if max_side > _OCR_MAX_SIDE:
        scale = _OCR_MAX_SIDE / max_side
        new_size = (int(w * scale), int(h * scale))
        logger.info("[OCR] 图片过大 %dx%d，压缩至 %s 后再识别", w, h, new_size)
        img = img.resize(new_size, Image.LANCZOS)
        img = img.convert("RGB")
        tmp_path = file_path + ".ocr_tmp.jpg"
        img.save(tmp_path, "JPEG", quality=90)
        try:
            result, elapse = _rapid_ocr(tmp_path)
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    else:
        result, elapse = _rapid_ocr(file_path)

    logger.info("[OCR] RapidOCR 耗时 %s, 原图尺寸 %dx%d", elapse, w, h)
    if not result:
        return ""
    lines = []
    for box, item, score in result:
        lines.append(str(item))
    return "\n".join(lines)


def _clean_capital(value: str) -> str:
    """清洗注册资本：去除非数字字符（保留小数点）。"""
    if not value:
        return ""
    value = re.sub(r'[万亿\s整元]', '', str(value)).replace(",", "")
    try:
        float(value)
        return value
    except ValueError:
        return ""


def _convert_enterprise_type(value: str) -> str:
    """将 OCR 识别到的企业类型文字映射为编号（与后端 ENTERPRISE_TYPES 一致）。"""
    if not value:
        return ""
    v = value.strip()
    if v in [str(i) for i in range(1, 10)]:
        return v

    # 按优先级匹配
    mapping = [
        ("有限责任", "2"),
        ("股份", "8"),
        ("国有", "1"),
        ("集体", "6"),
        ("私营", "3"),
        ("民营", "3"),
        ("外商", "5"), ("外资", "5"), ("中外合资", "5"), ("中外合作", "5"),
        ("联营", "4"),
        ("个人独资", "7"),
        ("独资", "7"),
        ("合伙", "9"),
    ]
    for keyword, code in mapping:
        if keyword in value:
            return code
    return ""


# ---------- 身份证正面 schema ----------

class IdCardFrontInfo(BaseModel):
    """身份证正面（人像面）识别结果，字段与 Staff 模型一一对应。"""

    name: str = Field(default="", description="姓名")
    gender: Literal["1", "2", "3"] = Field(
        default="3",
        description="性别编号：1=男, 2=女, 3=未知",
    )
    nation: str = Field(default="", description="民族")
    birthday: str = Field(default="", description="出生日期，格式 YYYY-MM-DD")
    address: str = Field(default="", description="住址")
    id_number: str = Field(default="", description="身份证号码，18位")


# ---------- 资质证书 schema ----------

class QualificationInfo(BaseModel):
    """资质证书识别结果，字段与 Qualification 模型一一对应。"""

    name: str = Field(default="", description="证书名称")
    number: str = Field(default="", description="证书编号")
    q_type: str = Field(default="", description="证书类型，如建筑业企业资质、安全生产许可证等")
    valid_from: str = Field(default="", description="有效期起始日期，格式 YYYY-MM-DD")
    valid_to: str = Field(default="", description="有效期截止日期，格式 YYYY-MM-DD")
    purpose: str = Field(default="", description="资质用途/适用范围")


# ---------- 主函数 ----------

def ocr_business_license(file_path: str) -> dict:
    """
    识别营业执照并返回结构化数据。

    流程: RapidOCR 识别文字 → LangChain + Pydantic 结构化提取 → 返回 dict

    返回值字段与 CompanyInfo 模型一致，前端可直接用于表单填充。
    """
    try:
        # Step 1: RapidOCR 识别
        raw_text = _ocr_image(file_path)
        if not raw_text.strip():
            logger.error("OCR 未识别到任何文字: %s", file_path)
            return {"ocr_raw": ""}

        logger.info("OCR 识别结果 (%d 字符): %s", len(raw_text), raw_text[:300])

        # Step 2: LangChain + Pydantic 结构化提取
        llm = ChatOpenAI(
            model=MODEL_NAME,
            api_key=API_KEY,
            base_url=MODEL_SERVER,
            temperature=0,
            max_tokens=4000,
        )
        messages = [
            SystemMessage(content="你是一个营业执照信息提取助手。从 OCR 文字中提取结构化信息。所有字段都必须填写，找不到的填空字符串。"),
            HumanMessage(content=f"以下是从营业执照图片中 OCR 识别出来的文字：\n\n{raw_text}"),
        ]

        result_obj = _structured_invoke(llm, CompanyLicenseInfo, messages)
        result = result_obj.model_dump()

        # Step 3: 后处理
        # 企业类型映射
        if result.get("enterprise_type"):
            result["enterprise_type"] = _convert_enterprise_type(result["enterprise_type"])

        # 注册资本清洗
        if result.get("registered_capital_10k"):
            result["registered_capital_10k"] = _clean_capital(result["registered_capital_10k"])

        # 保存原始 OCR 文本
        result["ocr_raw"] = raw_text

        logger.info("结构化提取结果: %s", json.dumps(result, ensure_ascii=False)[:300])
        return result

    except Exception as e:
        logger.error("营业执照 OCR 识别失败: %s", str(e), exc_info=True)
        return {"ocr_raw": f"识别失败: {str(e)}"}


def ocr_qualification(file_path: str) -> dict:
    """
    识别资质证书并返回结构化数据。

    流程: RapidOCR 识别文字 → LangChain + Pydantic 结构化提取 → 返回 dict

    返回值字段与 Qualification 模型一致，前端可直接用于表单填充。
    """
    try:
        # Step 1: RapidOCR 识别
        raw_text = _ocr_image(file_path)
        if not raw_text.strip():
            logger.error("OCR 未识别到任何文字: %s", file_path)
            return {"ocr_raw": ""}

        logger.info("资质证书 OCR 识别结果 (%d 字符): %s", len(raw_text), raw_text[:300])

        # Step 2: LangChain + Pydantic 结构化提取
        llm = ChatOpenAI(
            model=MODEL_NAME,
            api_key=API_KEY,
            base_url=MODEL_SERVER,
            temperature=0,
            max_tokens=4000,
        )
        today_str = date.today().strftime("%Y-%m-%d")

        messages = [
            SystemMessage(content=(
                "你是一个资质证书信息提取助手。从 OCR 文字中提取结构化信息。"
                "所有字段都必须填写，找不到的填空字符串。"
                f"今天的日期是 {today_str}。"
            )),
            HumanMessage(content=f"以下是从资质证书图片中 OCR 识别出来的文字：\n\n{raw_text}"),
        ]

        result_obj = _structured_invoke(llm, QualificationInfo, messages)
        result = result_obj.model_dump()

        # 保存原始 OCR 文本
        result["ocr_raw"] = raw_text

        logger.info("资质证书结构化提取结果: %s", json.dumps(result, ensure_ascii=False)[:300])
        return result

    except Exception as e:
        logger.error("资质证书 OCR 识别失败: %s", str(e), exc_info=True)
        return {"ocr_raw": f"识别失败: {str(e)}"}


def _convert_gender(value: str) -> str:
    """将 OCR 识别到的性别文字映射为编号（与后端 GENDER 一致）。"""
    if not value:
        return "3"
    v = value.strip()
    if v in ["1", "2", "3"]:
        return v
    if "男" in v:
        return "1"
    if "女" in v:
        return "2"
    return "3"


def ocr_id_card_front(file_path: str) -> dict:
    """
    识别身份证正面（人像面）并返回结构化数据。

    流程: RapidOCR 识别文字 → LangChain + Pydantic 结构化提取 → 返回 dict

    返回值字段与 Staff 模型一致，前端可直接用于表单填充。
    """
    try:
        # Step 1: RapidOCR 识别
        raw_text = _ocr_image(file_path)
        if not raw_text.strip():
            logger.error("OCR 未识别到任何文字: %s", file_path)
            return {"ocr_raw": ""}

        logger.info("身份证正面 OCR 识别结果 (%d 字符): %s", len(raw_text), raw_text[:300])

        # Step 2: LangChain + Pydantic 结构化提取
        llm = ChatOpenAI(
            model=MODEL_NAME,
            api_key=API_KEY,
            base_url=MODEL_SERVER,
            temperature=0,
            max_tokens=4000,
        )
        messages = [
            SystemMessage(content=(
                "你是一个身份证信息提取助手。从 OCR 文字中提取结构化信息。"
                "所有字段都必须填写，找不到的填空字符串。"
                "性别映射：男=1，女=2，未知=3。"
                "出生日期格式：YYYY-MM-DD。"
                "身份证号码必须是18位。"
            )),
            HumanMessage(content=f"以下是从身份证正面图片中 OCR 识别出来的文字：\n\n{raw_text}"),
        ]

        result_obj = _structured_invoke(llm, IdCardFrontInfo, messages)
        result = result_obj.model_dump()

        # Step 3: 后处理
        # 性别映射
        if result.get("gender"):
            result["gender"] = _convert_gender(result["gender"])

        # 保存原始 OCR 文本
        result["ocr_raw"] = raw_text

        logger.info("身份证正面结构化提取结果: %s", json.dumps(result, ensure_ascii=False)[:300])
        return result

    except Exception as e:
        logger.error("身份证正面 OCR 识别失败: %s", str(e), exc_info=True)
        return {"ocr_raw": f"识别失败: {str(e)}"}
