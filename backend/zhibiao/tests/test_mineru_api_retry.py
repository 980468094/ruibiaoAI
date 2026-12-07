"""mineru_api 网络重试与结果图片落盘测试（纯 mock，不触网）。"""
import io
import os
import shutil
import tempfile
import unittest.mock
import zipfile

import requests

from django.test import SimpleTestCase

from zhibiao.Util import mineru_api
from zhibiao.Util.mineru_api import (
    MineruApiException,
    _download_and_extract_markdown,
    _request_with_retry,
)


def _http_error(status: int) -> requests.exceptions.HTTPError:
    resp = requests.models.Response()
    resp.status_code = status
    return requests.exceptions.HTTPError(f"{status}", response=resp)


class RequestWithRetryTests(SimpleTestCase):
    def test_retries_on_connection_error_then_succeeds(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise requests.exceptions.ConnectionError("boom")
            return "ok"

        with unittest.mock.patch.object(mineru_api.time, "sleep"):
            self.assertEqual(_request_with_retry(flaky, desc="t"), "ok")
        self.assertEqual(calls["n"], 3)

    def test_raises_after_exhausting_retries(self):
        calls = {"n": 0}

        def always_fail():
            calls["n"] += 1
            raise requests.exceptions.Timeout("t")

        with unittest.mock.patch.object(mineru_api.time, "sleep"):
            with self.assertRaises(requests.exceptions.Timeout):
                _request_with_retry(always_fail, retries=2)
        self.assertEqual(calls["n"], 3)  # 首次 + 2 次重试

    def test_client_error_not_retried(self):
        calls = {"n": 0}

        def fn():
            calls["n"] += 1
            raise _http_error(404)

        with unittest.mock.patch.object(mineru_api.time, "sleep"):
            with self.assertRaises(requests.exceptions.HTTPError):
                _request_with_retry(fn)
        self.assertEqual(calls["n"], 1)  # 4xx 确定性故障，不重试

    def test_server_error_retried(self):
        calls = {"n": 0}

        def fn():
            calls["n"] += 1
            raise _http_error(502)

        with unittest.mock.patch.object(mineru_api.time, "sleep"):
            with self.assertRaises(requests.exceptions.HTTPError):
                _request_with_retry(fn, retries=2)
        self.assertEqual(calls["n"], 3)


def _fake_zip_bytes(md_text: str = "正文 ![](images/pic1.jpg) 结尾") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("full.md", md_text)
        zf.writestr("images/pic1.jpg", b"fake-png-bytes")
        zf.writestr("images/pic2.jpg", b"fake-jpg-bytes")
    return buf.getvalue()


class DownloadAndExtractTests(SimpleTestCase):
    def setUp(self):
        self.zip_bytes = _fake_zip_bytes()
        patcher = unittest.mock.patch.object(
            mineru_api.requests, "get",
            return_value=unittest.mock.Mock(content=self.zip_bytes))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_md_only_by_default(self):
        md = _download_and_extract_markdown("http://zip")
        # 不传 assets_dir 时保持 MinerU 原样相对引用
        self.assertIn("![](images/pic1.jpg)", md)

    def test_missing_md_raises(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("other.txt", "x")
        with unittest.mock.patch.object(mineru_api.requests, "get",
                                        return_value=unittest.mock.Mock(content=buf.getvalue())):
            with self.assertRaises(MineruApiException):
                _download_and_extract_markdown("http://zip")

    def test_assets_extracted_and_links_rewritten(self):
        tmp = tempfile.mkdtemp(prefix="mineru_assets_test_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        assets_dir = os.path.join(tmp, "images_42")

        md = _download_and_extract_markdown("http://zip", assets_dir=assets_dir,
                                            assets_link_prefix="images_42")
        self.assertTrue(os.path.isfile(os.path.join(assets_dir, "pic1.jpg")))
        self.assertTrue(os.path.isfile(os.path.join(assets_dir, "pic2.jpg")))
        self.assertIn("](images_42/pic1.jpg)", md)
        self.assertNotIn("](images/pic1.jpg)", md)

    def test_assets_link_prefix_defaults_to_dirname(self):
        tmp = tempfile.mkdtemp(prefix="mineru_assets_test_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        assets_dir = os.path.join(tmp, "imgs")

        md = _download_and_extract_markdown("http://zip", assets_dir=assets_dir)
        self.assertIn("](imgs/pic1.jpg)", md)
