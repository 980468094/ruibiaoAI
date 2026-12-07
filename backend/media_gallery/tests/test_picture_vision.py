"""media_gallery.picture_vision.image_to_base64 单元测试

覆盖三条读取路径：MinIO 对象键（file_engine=minio 时 file_url 存对象键）、
本地磁盘路径、远程 http(s) URL。
"""
import base64
import os
import tempfile
from io import BytesIO
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from PIL import Image

from media_gallery.picture_vision import _strip_think, classify_image, image_to_base64


class _FakeMinioResponse:
    """模拟 minio_open_object 返回的响应流"""

    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def close(self):
        pass

    def release_conn(self):
        pass


class _FakeHttpResponse:
    def __init__(self, body: bytes, content_type: str):
        self.content = body
        self.headers = {"Content-Type": content_type}

    def raise_for_status(self):
        pass


def _make_png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (16, 16), (255, 0, 0)).save(buf, "PNG")
    return buf.getvalue()


def _make_jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (16, 16), (0, 128, 255)).save(buf, "JPEG")
    return buf.getvalue()


def _decode_data_uri(data_uri: str) -> bytes:
    return base64.b64decode(data_uri.split(",", 1)[1])


class TestImageToBase64MinioObjectKey(SimpleTestCase):
    """MinIO 引擎下，file_url 存的是对象键（如 ruibiao/xxx.jpg），应从 MinIO 直接读取"""

    def test_reads_object_key_from_minio(self):
        jpeg = _make_jpeg_bytes()
        object_key = "ruibiao/f2b581b1-ea49-4504-9b88-a6ed2481b70aSpace02-Default.jpg"
        with (
            patch("media_gallery.picture_vision._is_minio_engine", return_value=True),
            patch("dvadmin.utils.minio_storage.minio_open_object", return_value=_FakeMinioResponse(jpeg)) as m_open,
        ):
            result = image_to_base64(object_key)
        m_open.assert_called_once_with(object_key)
        self.assertTrue(result.startswith("data:image/jpg;base64,"))
        self.assertEqual(Image.open(BytesIO(_decode_data_uri(result))).format, "JPEG")

    def test_raises_when_local_engine_and_not_found(self):
        """非 MinIO 引擎且本地路径不存在时，仍应抛出原有 FileNotFoundError"""
        with patch("media_gallery.picture_vision._is_minio_engine", return_value=False):
            with self.assertRaisesRegex(FileNotFoundError, "本地图片不存在"):
                image_to_base64("ruibiao/not-exists.jpg")


class TestImageToBase64LocalPath(SimpleTestCase):
    def test_reads_local_absolute_path(self):
        png = _make_png_bytes()
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(png)
            path = f.name
        try:
            result = image_to_base64(path)
        finally:
            os.unlink(path)
        self.assertTrue(result.startswith("data:image/png;base64,"))
        self.assertEqual(Image.open(BytesIO(_decode_data_uri(result))).format, "PNG")


class TestImageToBase64HttpUrl(SimpleTestCase):
    def test_downloads_remote_url(self):
        png = _make_png_bytes()
        with patch("media_gallery.picture_vision.requests.get", return_value=_FakeHttpResponse(png, "image/png")):
            result = image_to_base64("https://example.com/a.png")
        self.assertTrue(result.startswith("data:image/png;base64,"))
        self.assertEqual(Image.open(BytesIO(_decode_data_uri(result))).format, "PNG")


class TestStripThink(SimpleTestCase):
    """模型输出中的 <think> 思维链内容应从最终描述中剥离"""

    def test_strips_leading_think_block(self):
        raw = "<think>用户希望我用中文描述这张图片。</think>\n\n这是一幅抽象3D艺术图像。"
        self.assertEqual(_strip_think(raw), "这是一幅抽象3D艺术图像。")

    def test_strips_multiline_think_block(self):
        raw = "<think>\n第一行思考\n第二行思考\n</think>\n\n最终答案"
        self.assertEqual(_strip_think(raw), "最终答案")

    def test_keeps_content_without_think(self):
        self.assertEqual(_strip_think("这是一幅图片的描述。"), "这是一幅图片的描述。")

    def test_empty_input(self):
        self.assertEqual(_strip_think(""), "")

    def test_only_think_falls_back_to_original(self):
        self.assertEqual(_strip_think("<think>只有思考没有回答</think>"), "<think>只有思考没有回答</think>")


class TestClassifyImageStripsThink(SimpleTestCase):
    def test_classify_image_returns_clean_description(self):
        fake_content = "<think>这是内部推理</think>\n\n最终答案：这是一张图"
        with (
            patch("media_gallery.picture_vision.image_to_base64", return_value="data:image/jpg;base64,xx"),
            patch("media_gallery.picture_vision.OpenAI") as m_openai,
        ):
            client = m_openai.return_value
            resp = MagicMock()
            resp.choices[0].message.content = fake_content
            client.chat.completions.create.return_value = resp
            result = classify_image("ruibiao/test.jpg")
        self.assertEqual(result, "最终答案：这是一张图")