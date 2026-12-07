import base64, logging
import os
import re
import requests
from openai import OpenAI
from PIL import Image
from io import BytesIO

from application.settings import MODEL_SERVER_VL, API_KEY_VL, MODEL_NAME_VL

logger = logging.getLogger(__name__)


def compress_image_to_base64(image_data: bytes, image_ext: str, max_size: int = 1024) -> str:
    """
    压缩图片并转为Base64

    Args:
        image_data: 图片二进制数据
        image_ext: 图片扩展名
        max_size: 最大边长（像素），超过则等比压缩
    """
    try:
        # 打开图片
        img = Image.open(BytesIO(image_data))

        # 转换为 RGB（如果是 RGBA 或其他模式）
        if img.mode not in ('RGB', 'L'):
            img = img.convert('RGB')

        # 如果图片太大，等比压缩
        if max(img.size) > max_size:
            ratio = max_size / max(img.size)
            new_width = int(img.width * ratio)
            new_height = int(img.height * ratio)
            img = img.resize((new_width, new_height), Image.LANCZOS)
            logger.info(f"图片压缩: {img.width}x{img.height}")

        # 保存到 BytesIO
        output = BytesIO()
        save_ext = image_ext.lower() if image_ext.lower() in ['jpeg', 'jpg', 'png'] else 'jpeg'
        img.save(output, format=save_ext.upper(), quality=85)
        output.seek(0)

        # 转 Base64
        base64_str = base64.b64encode(output.read()).decode("utf-8")
        return f"data:image/{save_ext};base64,{base64_str}"

    except Exception as e:
        logger.error(f"图片压缩失败: {e}")
        # 压缩失败时返回原始 base64
        base64_str = base64.b64encode(image_data).decode("utf-8")
        return f"data:image/{image_ext};base64,{base64_str}"


def image_to_base64(image_source: str) -> str:
    """图片转Base64编码（带格式前缀），支持本地路径和远程URL（阿里云OSS、腾讯云COS、MinIO等）"""
    # 检查是否为URL格式
    is_url = re.match(r'^https?://', image_source)

    if is_url:
        # 远程URL图片处理
        try:
            # 下载图片内容
            response = requests.get(image_source, timeout=300)
            response.raise_for_status()  # 检查请求是否成功
            image_data = response.content

            # 从URL中提取图片格式
            # 方法1：从URL路径中提取扩展名
            image_ext = os.path.splitext(image_source.split('?')[0])[-1].lower().lstrip('.')

            # 方法2：如果URL没有扩展名，从响应头的Content-Type获取
            if not image_ext or image_ext not in ["jpg", "jpeg", "png"]:
                content_type = response.headers.get('Content-Type', '')
                if 'image/jpeg' in content_type:
                    image_ext = 'jpeg'
                elif 'image/png' in content_type:
                    image_ext = 'png'
                else:
                    # 如果都无法确定，默认使用jpeg
                    image_ext = 'jpeg'
                    logger.warning(f"无法从URL {image_source} 确定图片格式，默认使用jpeg")

        except requests.exceptions.RequestException as e:
            raise ConnectionError(f"下载远程图片失败：{image_source}，错误信息：{str(e)}")

    else:
        # 本地图片处理
        if not os.path.exists(image_source):
            raise FileNotFoundError(f"本地图片不存在：{image_source}")

        # 获取图片格式
        image_ext = os.path.splitext(image_source)[-1].lower().lstrip(".")

        # 读取图片
        with open(image_source, "rb") as f:
            image_data = f.read()

    # 验证图片格式
    if image_ext not in ["jpg", "jpeg", "png"]:
        raise ValueError(f"仅支持JPG/JPEG/PNG格式图片，当前格式：{image_ext}")

    # 压缩图片并转Base64
    return compress_image_to_base64(image_data, image_ext)


def classify_image(file_path: str, prompt: str | None = None) -> str:
    """
    调用 Qwen3VL 对图片做图文识别。

    :param file_path: 本地图片路径
    :param prompt: 可选，自定义提示词。
                   - None 时使用默认说明性问题（原有逻辑）
                   - 非 None 时使用调用方传入的业务提示词（如营业执照字段抽取等）
    """
    # 图片转 data:image/...;base64,...
    image_base64 = image_to_base64(file_path)
    logger.info("✅ 图片 %s 转Base64成功", file_path)

    # 没有传 prompt，沿用原有默认
    if not prompt:
        prompt = "这张图片的内容是什么？要求输出为中文，且不超过200字。"

    # 调用模型
    client = OpenAI(
        base_url=MODEL_SERVER_VL,
        api_key=API_KEY_VL,
    )
    response = client.chat.completions.create(
        model=MODEL_NAME_VL,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_base64}},
                    {"type": "text", "text": prompt},
                ],
            }
        ],
        max_tokens=2000,
        temperature=0.3,
    )

    content = response.choices[0].message.content
    logger.info("图文推理结果：%s", content)
    return content

