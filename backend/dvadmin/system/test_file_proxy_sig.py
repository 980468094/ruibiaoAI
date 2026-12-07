# -*- coding: utf-8 -*-
"""
文件代理签名（2026-09 P1）回归测试

proxy 端点强制校验 ?sig=<HMAC>，防止按自增 id 匿名枚举读取全部上传文件。
覆盖：签名/验签工具、append_file_proxy_sig 幂等、proxy 视图 403/200、
FileSerializer.proxy_url、回填命令 transform_text。
"""
import os
import shutil
import tempfile

from django.conf import settings
from django.core.files.base import ContentFile
from django.test import TestCase

from dvadmin.system.models import FileList
from dvadmin.system.management.commands.backfill_file_proxy_sig import transform_text
from dvadmin.utils.url_util import (
    append_file_proxy_sig,
    file_proxy_signature,
    verify_file_proxy_signature,
)


class SignatureUtilTest(TestCase):
    def test_signature_deterministic_and_verifiable(self):
        sig = file_proxy_signature(123)
        self.assertEqual(sig, file_proxy_signature(123))
        self.assertEqual(len(sig), 32)
        self.assertTrue(verify_file_proxy_signature(123, sig))

    def test_signature_differs_by_file_id(self):
        self.assertNotEqual(file_proxy_signature(1), file_proxy_signature(2))

    def test_tampered_or_missing_sig_rejected(self):
        sig = file_proxy_signature(123)
        self.assertFalse(verify_file_proxy_signature(123, sig[:-1] + ("0" if sig[-1] != "0" else "1")))
        self.assertFalse(verify_file_proxy_signature(123, None))
        self.assertFalse(verify_file_proxy_signature(124, sig))

    def test_append_sig_relative_url(self):
        url = append_file_proxy_sig("/api/system/file/9/proxy/")
        self.assertEqual(url, f"/api/system/file/9/proxy/?sig={file_proxy_signature(9)}")

    def test_append_sig_idempotent(self):
        once = append_file_proxy_sig("/api/system/file/9/proxy/")
        self.assertEqual(append_file_proxy_sig(once), once)

    def test_append_sig_skips_non_proxy_url(self):
        self.assertEqual(append_file_proxy_sig("/api/system/other/1/"), "/api/system/other/1/")


class ProxyEnforcementTest(TestCase):
    def setUp(self):
        # 本地引擎 + MEDIA_ROOT 下真实小文件，走 proxy 的本地分支
        tmp_dir = os.path.join(settings.MEDIA_ROOT, "test_proxy_sig")
        os.makedirs(tmp_dir, exist_ok=True)
        self.tmp_dir = tmp_dir
        # url FileField 必须先挂真实文件再保存（模型层 create 会读取 url）
        self.file = FileList(name="a.txt", engine="local", mime_type="text/plain")
        self.file.url.save("sig-test.txt", ContentFile(b"hello"))
        rel = self.file.url.name
        self.file.file_url = f"media/{rel}"
        self.file.save()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_proxy_without_sig_403(self):
        resp = self.client.get(f"/api/system/file/{self.file.id}/proxy/")
        self.assertEqual(resp.status_code, 403)

    def test_proxy_with_wrong_sig_403(self):
        resp = self.client.get(f"/api/system/file/{self.file.id}/proxy/", {"sig": "deadbeef" * 4})
        self.assertEqual(resp.status_code, 403)

    def test_proxy_with_valid_sig_200(self):
        url = append_file_proxy_sig(f"/api/system/file/{self.file.id}/proxy/")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(b"".join(resp.streaming_content), b"hello")

    def test_serializer_returns_signed_proxy_url(self):
        from dvadmin.system.views.file_list import FileSerializer
        data = FileSerializer(self.file).data
        self.assertEqual(data["proxy_url"], append_file_proxy_sig(f"/api/system/file/{self.file.id}/proxy/"))


class BackfillTransformTest(TestCase):
    def test_transforms_unsigned_embedded_urls(self):
        sig = file_proxy_signature(7)
        html = '<p><img src="/api/system/file/7/proxy/" alt="a"></p>'
        out, count = transform_text(html)
        self.assertEqual(count, 1)
        self.assertEqual(out, f'<p><img src="/api/system/file/7/proxy/?sig={sig}" alt="a"></p>')

    def test_keeps_existing_query_and_adds_sig(self):
        sig = file_proxy_signature(7)
        out, count = transform_text('src="/api/system/file/7/proxy/?x=1"')
        self.assertEqual(count, 1)
        self.assertEqual(out, f'src="/api/system/file/7/proxy/?x=1&sig={sig}"')

    def test_idempotent(self):
        once, n1 = transform_text('<img src="/api/system/file/7/proxy/">')
        self.assertEqual(n1, 1)
        twice, n2 = transform_text(once)
        self.assertEqual(n2, 0)
        self.assertEqual(once, twice)

    def test_unrelated_text_untouched(self):
        out, count = transform_text("<p>普通正文，无图片</p>")
        self.assertEqual(count, 0)
        self.assertEqual(out, "<p>普通正文，无图片</p>")
