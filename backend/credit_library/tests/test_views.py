"""商务模板提取接口测试（下载与 LLM 打桩）"""
from datetime import date
from unittest.mock import patch

from rest_framework.test import APITestCase

from credit_library.models import BusinessTemplate, CreditLibrary, Qualification
from credit_library.views.business_template import BusinessTemplateViewSet
from dvadmin.system.models import FileList, Users


def _mk_file():
    return FileList.objects.create(
        name="标书.docx",
        file_url="media/标书.docx",
        md5sum="abc123",
        size="1024",
    )


class TestScanTemplates(APITestCase):
    def setUp(self):
        self.user = Users.objects.create(username="scan_user", is_superuser=True, is_staff=True)

    def test_scan_returns_candidates(self):
        f = _mk_file()
        fake_sections = [
            {"index": 0, "title": "投标函", "text": "致：xx", "char_start": 0, "char_end": 10}
        ]
        fake_classified = [
            {"index": 0, "title": "投标函", "suggested_name": "投标函", "is_template": True, "reason": "通用"}
        ]
        with (
            patch("credit_library.views.business_template.download_file", return_value="/tmp/x.docx"),
            patch.object(BusinessTemplateViewSet, "_read_file_content", return_value="# 投标函\n内容"),
            patch("credit_library.views.business_template.split_sections", return_value=fake_sections),
            patch("credit_library.views.business_template.classify_sections", return_value=fake_classified),
        ):
            self.client.force_authenticate(self.user)
            resp = self.client.post(
                "/api/credit/business_template/scan_templates/", {"file_id": f.id}, format="json"
            )
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(resp.data["data"][0]["title"], "投标函")

    def test_scan_missing_file(self):
        self.client.force_authenticate(self.user)
        resp = self.client.post("/api/credit/business_template/scan_templates/", {}, format="json")
        self.assertEqual(resp.data["code"], 500)


class TestExtractTemplates(APITestCase):
    def setUp(self):
        self.user = Users.objects.create(username="extract_user", is_superuser=True, is_staff=True)

    def test_extract_returns_results_and_errors(self):
        f = _mk_file()
        library = CreditLibrary.objects.create(name="测试公司")
        fake_sections = [
            {"index": 0, "title": "投标函", "text": "致：xx", "char_start": 0, "char_end": 10},
            {"index": 1, "title": "技术方案", "text": "方案", "char_start": 0, "char_end": 10},
        ]
        fake_extract = {"index": 0, "name": "投标函", "description": "d", "content": "# 投标函"}
        with (
            patch(
                "credit_library.views.business_template.section_cache.get",
                return_value=fake_sections,
            ),
            patch(
                "credit_library.views.business_template.extract_template",
                side_effect=[fake_extract, Exception("fail")],
            ),
            patch("credit_library.views.business_template.dedup_templates", side_effect=lambda x, y: x),
        ):
            self.client.force_authenticate(self.user)
            resp = self.client.post(
                "/api/credit/business_template/extract_templates/",
                {"file_id": f.id, "indexes": [0, 1], "library": library.id},
                format="json",
            )
        data = resp.data["data"]
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(len(data["errors"]), 1)
        self.assertEqual(data["errors"][0]["index"], 1)


class TestSaveExtracted(APITestCase):
    def setUp(self):
        self.user = Users.objects.create(username="test_admin", is_superuser=True, is_staff=True)
        self.library = CreditLibrary.objects.create(name="测试公司")
        self.existing = BusinessTemplate.objects.create(
            library=self.library, name="旧承诺书", content="旧内容"
        )

    def test_anonymous_rejected(self):
        resp = self.client.post(
            "/api/credit/business_template/save_extracted/",
            {"library": self.library.id, "items": []},
            format="json",
        )
        self.assertNotEqual(resp.data["code"], 2000)

    def test_save_creates_and_skips(self):
        self.client.force_authenticate(self.user)
        items = [
            {"name": "投标函", "description": "d", "content": "# 投标函", "action": "use_new"},
            {"name": "承诺书", "description": "", "content": "", "action": "skip"},
            {"name": "不保存", "description": "", "content": "", "action": "keep_old"},
        ]
        resp = self.client.post(
            "/api/credit/business_template/save_extracted/",
            {"library": self.library.id, "items": items},
            format="json",
        )
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(resp.data["data"]["created"], 1)
        self.assertTrue(BusinessTemplate.objects.filter(name="投标函").exists())

    def test_use_new_replaces_existing(self):
        self.client.force_authenticate(self.user)
        items = [
            {
                "name": "承诺书",
                "description": "",
                "content": "新内容",
                "action": "use_new",
                "existing_template_id": self.existing.id,
            }
        ]
        resp = self.client.post(
            "/api/credit/business_template/save_extracted/",
            {"library": self.library.id, "items": items},
            format="json",
        )
        self.assertEqual(resp.data["code"], 2000)
        self.assertFalse(BusinessTemplate.objects.filter(id=self.existing.id).exists())
        # save_extracted 落库前会把 content 归一化为 HTML（P0-3），故纯文本会被 <p> 包裹
        tpl = BusinessTemplate.objects.get(name="承诺书")
        self.assertIn("新内容", tpl.content)
        self.assertIn("<p>", tpl.content)


class TestPermissionGuard(APITestCase):
    """匿名访问防护：读操作匿名可读，写/LLM付费操作一律拒绝（code != 2000 且无副作用）。"""

    def setUp(self):
        self.library = CreditLibrary.objects.create(name="测试公司")
        self.template = BusinessTemplate.objects.create(
            library=self.library, name="投标函", content="内容"
        )

    def test_anonymous_read_allowed(self):
        resp = self.client.get(f"/api/credit/business_template/{self.template.id}/")
        self.assertEqual(resp.data["code"], 2000)

    def test_anonymous_get_by_ids_allowed(self):
        resp = self.client.post(
            "/api/credit/business_template/get_by_ids/",
            {"ids": [self.template.id]},
            format="json",
        )
        self.assertEqual(resp.data["code"], 2000)

    def test_anonymous_create_rejected(self):
        resp = self.client.post(
            "/api/credit/business_template/",
            {"library": self.library.id, "name": "x", "content": "c"},
            format="json",
        )
        self.assertNotEqual(resp.data["code"], 2000)
        self.assertEqual(BusinessTemplate.objects.count(), 1)  # 未创建新模板

    def test_anonymous_update_rejected(self):
        resp = self.client.put(
            f"/api/credit/business_template/{self.template.id}/",
            {"library": self.library.id, "name": "x", "content": "c"},
            format="json",
        )
        self.assertNotEqual(resp.data["code"], 2000)
        self.assertEqual(BusinessTemplate.objects.get(id=self.template.id).name, "投标函")  # 未被修改

    def test_anonymous_destroy_rejected(self):
        resp = self.client.delete(f"/api/credit/business_template/{self.template.id}/")
        self.assertNotEqual(resp.data["code"], 2000)
        self.assertTrue(BusinessTemplate.objects.filter(id=self.template.id).exists())  # 未被删除

    def test_anonymous_multiple_delete_rejected(self):
        resp = self.client.delete(
            "/api/credit/business_template/multiple_delete/",
            {"keys": [self.template.id]},
            format="json",
        )
        self.assertNotEqual(resp.data["code"], 2000)
        self.assertTrue(BusinessTemplate.objects.filter(id=self.template.id).exists())  # 未被删除

    def test_anonymous_parse_rejected(self):
        resp = self.client.post(
            "/api/credit/business_template/parse_template/", {"file_id": 1}, format="json"
        )
        self.assertNotEqual(resp.data["code"], 2000)

    def test_anonymous_scan_rejected(self):
        resp = self.client.post(
            "/api/credit/business_template/scan_templates/", {"file_id": 1}, format="json"
        )
        self.assertNotEqual(resp.data["code"], 2000)

    def test_anonymous_extract_rejected(self):
        resp = self.client.post(
            "/api/credit/business_template/extract_templates/",
            {"file_id": 1, "indexes": [0]},
            format="json",
        )
        self.assertNotEqual(resp.data["code"], 2000)


class TestQualificationLibraryFilter(APITestCase):
    """企业资质列表必须按当前资信库过滤（回归：filter_fields 曾漏掉 library，导致新建空库显示别的库的数据）。"""

    def setUp(self):
        self.user = Users.objects.create(username="qual_user", is_superuser=True, is_staff=True)
        self.lib_a = CreditLibrary.objects.create(name="库A")
        self.lib_b = CreditLibrary.objects.create(name="库B")
        self.qual_a = Qualification.objects.create(
            library=self.lib_a,
            name="建筑资质",
            number="Q001",
            q_type="施工",
            valid_from=date(2020, 1, 1),
            valid_to=date(2030, 1, 1),
        )

    def test_empty_library_returns_no_qualifications(self):
        """新建空资信库不应返回其他库的资质。"""
        self.client.force_authenticate(self.user)
        resp = self.client.get(f"/api/credit/qualifications/?library={self.lib_b.id}")
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(resp.data["total"], 0)
        self.assertEqual(resp.data["data"], [])

    def test_library_filter_returns_only_that_library(self):
        """带 library 过滤时只返回该库的资质。"""
        self.client.force_authenticate(self.user)
        resp = self.client.get(f"/api/credit/qualifications/?library={self.lib_a.id}")
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(resp.data["total"], 1)
        self.assertEqual(resp.data["data"][0]["id"], self.qual_a.id)
