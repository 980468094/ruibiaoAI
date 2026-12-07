"""跨章证书去重：按材料稳定 key 而非 URL 比对。"""
from django.test import TestCase

from zhibiao.copilot_tools.credit_digest import MaterialDigest, used_keys


class TestStableKeyDedup(TestCase):
    def test_same_file_different_presigned_urls_same_key(self):
        """回归点：同一文件两次预签名 URL 不同（实测差异始于第 269 字符），
        按 URL 去重恒失效；按稳定 key 去重必须命中。"""
        digest_a = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/x.jpg?X-Amz-Signature=aaa"},
            keys={"[[M1]]": "qualification:123"},
        )
        digest_b = MaterialDigest(
            text="", mapping={"[[M1]]": "http://minio/x.jpg?X-Amz-Signature=bbb"},
            keys={"[[M1]]": "qualification:123"},
        )
        self.assertEqual(
            used_keys("![x]([[M1]])", digest_a),
            used_keys("![x]([[M1]])", digest_b))
        self.assertEqual(used_keys("![x]([[M1]])", digest_a), {"qualification:123"})

    def test_accumulates_across_chapters(self):
        used_cert_keys: set[str] = set()
        d1 = MaterialDigest(text="", mapping={}, keys={"[[M1]]": "qualification:1"})
        d2 = MaterialDigest(text="", mapping={}, keys={"[[M1]]": "patent:9"})
        used_cert_keys.update(used_keys("![a]([[M1]])", d1))
        used_cert_keys.update(used_keys("![b]([[M1]])", d2))
        self.assertEqual(used_cert_keys, {"qualification:1", "patent:9"})
