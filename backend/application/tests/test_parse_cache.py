"""parse_cache 单元测试：sha256 缓存读写、空结果不缓存、失败容忍、版本隔离。"""
import hashlib
import os
import shutil
import tempfile
import unittest.mock

from django.test import SimpleTestCase

from application.util import parse_cache


class ParseCacheTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="parse_cache_test_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        patcher = unittest.mock.patch.dict(os.environ, {"PARSE_CACHE_DIR": tmp})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cache_dir = tmp

    def _write_source(self, content: bytes) -> str:
        path = os.path.join(self.cache_dir, "src.bin")
        with open(path, "wb") as f:
            f.write(content)
        return path

    def test_file_sha256_matches_hashlib(self):
        path = self._write_source(b"hello \xe4\xb8\xad\xe6\x96\x87")
        with open(path, "rb") as f:
            expected = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(parse_cache.file_sha256(path), expected)

    def test_roundtrip(self):
        sha = "a" * 64
        parse_cache.store_markdown(sha, "# 标题\n\n正文", "样例.docx")
        self.assertEqual(parse_cache.get_cached_markdown(sha), "# 标题\n\n正文")

    def test_miss_returns_none(self):
        self.assertIsNone(parse_cache.get_cached_markdown("b" * 64))

    def test_empty_result_not_cached(self):
        sha = "c" * 64
        parse_cache.store_markdown(sha, "")
        self.assertIsNone(parse_cache.get_cached_markdown(sha))

    def test_store_failure_swallowed(self):
        """写缓存失败（如磁盘问题）不能抛异常影响解析主流程。"""
        sha = "d" * 64
        with unittest.mock.patch.object(parse_cache.os, "replace", side_effect=OSError("disk full")):
            parse_cache.store_markdown(sha, "内容")
        self.assertIsNone(parse_cache.get_cached_markdown(sha))

    def test_parser_version_invalidates_old_cache(self):
        sha = "e" * 64
        parse_cache.store_markdown(sha, "旧版本结果")
        self.assertEqual(parse_cache.get_cached_markdown(sha), "旧版本结果")
        with unittest.mock.patch.object(parse_cache, "PARSER_VERSION", "v2"):
            self.assertIsNone(parse_cache.get_cached_markdown(sha))
