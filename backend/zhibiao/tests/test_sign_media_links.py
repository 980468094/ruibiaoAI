# zhibiao/tests/test_sign_media_links.py
"""MinIO 签名扩展：统一入口 sign_media_links 对 HTML <img>/<a> 与 markdown ![]() 均签名。"""
from unittest.mock import patch

from django.test import TestCase

from dvadmin.utils.minio_storage import sign_media_links


def _fake_sign(url, *args, **kwargs):
    """伪签名：仅追加 ?token=SIGNED，便于断言。"""
    return f"{url}?token=SIGNED"


class SignMediaLinksTest(TestCase):
    """(a) md、(b) HTML、(c) 外部链接不动、(d) 空/None 原样返回。"""

    def test_markdown_img_signed(self):
        md = "![a](/media/x.png)"
        with patch(
            "dvadmin.utils.minio_storage._sign_one_link", side_effect=_fake_sign
        ):
            out = sign_media_links(md)
        self.assertIn("?token=SIGNED", out)

    def test_html_img_signed(self):
        html = '<p><img src="/media/x.png"></p>'
        with patch(
            "dvadmin.utils.minio_storage._sign_one_link", side_effect=_fake_sign
        ):
            out = sign_media_links(html)
        self.assertIn("?token=SIGNED", out)
        self.assertNotIn('src="/media/x.png"', out)

    def test_html_a_signed(self):
        html = '<p><a href="/media/x.png">下载</a></p>'
        with patch(
            "dvadmin.utils.minio_storage._sign_one_link", side_effect=_fake_sign
        ):
            out = sign_media_links(html)
        self.assertIn("?token=SIGNED", out)
        self.assertNotIn('href="/media/x.png"', out)

    def test_external_http_untouched(self):
        html = '<p><img src="http://example.com/x.png"></p>'
        out = sign_media_links(html)
        self.assertIn('src="http://example.com/x.png"', out)

    def test_external_md_untouched(self):
        md = "![a](https://example.com/x.png)"
        out = sign_media_links(md)
        self.assertIn("https://example.com/x.png", out)
        self.assertNotIn("?token=", out)

    def test_empty_string_unchanged(self):
        self.assertEqual(sign_media_links(""), "")

    def test_none_unchanged(self):
        self.assertIsNone(sign_media_links(None))
