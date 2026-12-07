# backend/credit_library/tests/test_business_template_html.py
import os
import tempfile
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient
from docx import Document

from dvadmin.system.models import Users, FileList
from credit_library.models import BusinessTemplate, CreditLibrary
from credit_library.views.business_template import BusinessTemplateViewSet


def _make_docx(path: str) -> None:
    doc = Document()
    doc.add_heading("法定代表人身份证明", level=1)
    p = doc.add_paragraph()
    r = p.add_run("致:测试招标人公司")
    r.bold = True
    doc.add_paragraph("兹证明【招标人名称】为我单位法定代表人。")
    doc.save(path)


class ParseTemplateHtmlTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="test_admin", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.tmp = tempfile.mkdtemp()
        self.docx_path = os.path.join(self.tmp, "sample.docx")
        _make_docx(self.docx_path)

    def _make_file(self) -> FileList:
        # FileList.file_url 只是个字符串字段,download_file 会按它取本地/远程;
        # 测试里 patch download_file 直接返回本地路径,绕过真实下载
        return FileList.objects.create(
            name="sample.docx", file_url="mock://sample.docx",
            md5sum="abc123", size="1024",
        )

    def test_parse_template_returns_html_content(self):
        f = self._make_file()
        with patch.object(BusinessTemplateViewSet, '_extract_template_info',
                          return_value={'name': '法定代表人身份证明', 'description': 'd'}), \
             patch("credit_library.views.business_template.download_file",
                   return_value=self.docx_path), \
             patch("credit_library.views.business_template.generalize_template_with_llm",
                   return_value=("<p>致:【招标人名称】</p>", [])):
            resp = self.client.post("/api/credit/business_template/parse_template/", {"file_id": f.id}, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()["data"]
        self.assertIn("<", data["content"])  # HTML
        self.assertIn("【招标人名称】", data["content"])

    def test_parse_template_generalize_error_passthrough(self):
        """泛化 LLM 异常时,content 仍返回 mammoth HTML(不丢)"""
        f = self._make_file()
        with patch.object(BusinessTemplateViewSet, '_extract_template_info',
                          return_value={'name': '法定代表人身份证明', 'description': 'd'}), \
             patch("credit_library.views.business_template.download_file",
                   return_value=self.docx_path), \
             patch("credit_library.views.business_template.generalize_template_with_llm",
                   side_effect=RuntimeError("boom")):
            # 视图内部已 try 兜底,不会让 side_effect 抛出去;此处验证兜底路径
            resp = self.client.post("/api/credit/business_template/parse_template/", {"file_id": f.id}, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertIn("<", resp.json()["data"]["content"])


class GetContentHtmlDirectOutputTest(TestCase):
    def test_get_content_html_returns_raw_html(self):
        lib = CreditLibrary.objects.create(name="lib")
        tpl = BusinessTemplate.objects.create(
            library=lib, name="t", content="<p>已有 <strong>HTML</strong></p>")
        from credit_library.views.business_template import BusinessTemplateSerializer
        html = BusinessTemplateSerializer(tpl).get_content_html(tpl)
        # 直出,不做 md_lib.markdown 二次转义(否则 < 会变成 &lt;)
        self.assertEqual(html, "<p>已有 <strong>HTML</strong></p>")

    def test_get_content_html_none(self):
        lib = CreditLibrary.objects.create(name="lib")
        tpl = BusinessTemplate.objects.create(library=lib, name="t", content=None)
        from credit_library.views.business_template import BusinessTemplateSerializer
        self.assertIsNone(BusinessTemplateSerializer(tpl).get_content_html(tpl))


class SaveExtractedNormalizesToHtmlTest(TestCase):
    def test_save_extracted_converts_md_content_to_html(self):
        client = APIClient()
        user = Users.objects.create(username="u", is_superuser=True, is_staff=True)
        client.force_authenticate(user=user)
        lib = CreditLibrary.objects.create(name="lib")
        # LLM 提取路径产出 markdown content;save_extracted 应归一化为 HTML 落库
        resp = client.post("/api/credit/business_template/save_extracted/", {
            "library": lib.id, "file_id": None,
            "items": [{"name": "投标函", "description": "d", "content": "# 投标函\n\n致:贵方。\n", "action": "use_new"}],
        }, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        tpl = BusinessTemplate.objects.get(name="投标函")
        self.assertIn("<h1", tpl.content)
        self.assertIn("致:贵方", tpl.content)


class InsertToCatalogSeamTest(TestCase):
    """HTML 模板插入正文树:接缝先 HTML→md,原 parse_template_to_tree 零改动。"""

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="u", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        from zhibiao.models import TaskBid, TaskCatalogueFull
        self.task = TaskBid.objects.create(bid_name="t")
        self.ch1 = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="第一章 商务", level=1, sort_order=0, index=1)
        lib = CreditLibrary.objects.create(name="lib")
        # HTML 模板:两节 + 正文。等价 md 为 "# 致词\n感谢贵方。\n# 报价\n总价壹千万元。"
        self.tpl = BusinessTemplate.objects.create(
            library=lib, name="投标函",
            content="<h1>致词</h1><p>感谢贵方。</p><h1>报价</h1><p>总价壹千万元。</p>")

    def test_html_template_insert_child_builds_tree(self):
        from zhibiao.models import TaskCatalogueFull
        resp = self.client.post(
            f"/api/credit/business_template/{self.tpl.id}/insert_to_catalog/",
            {"task_id": self.task.id, "target_id": self.ch1.id, "position": "child"},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()["data"]
        # 两节挂到 ch1 下
        self.assertEqual(len(data), 2)
        titles = [d["title"] for d in data]
        self.assertEqual(titles, ["致词", "报价"])
        for d in data:
            node = TaskCatalogueFull.objects.get(id=d["id"])
            self.assertEqual(node.parent_id, self.ch1.id)
            self.assertEqual(node.level, 2)
        # 正文落到对应节点
        zc = TaskCatalogueFull.objects.get(catalogue_title="致词")
        self.assertIn("感谢贵方", zc.content)

    def test_html_template_flat_insert_after(self):
        """扁平 HTML 模板(无子标题)同级插入:单叶子节点,正文为全文"""
        from zhibiao.models import TaskCatalogueFull
        self.tpl.content = "<h1>法定代表人身份证明</h1><p>投标人名称:xx公司</p>"
        self.tpl.name = "法定代表人身份证明"
        self.tpl.save()
        resp = self.client.post(
            f"/api/credit/business_template/{self.tpl.id}/insert_to_catalog/",
            {"task_id": self.task.id, "target_id": self.ch1.id, "position": "after"},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()["data"]
        new_root = TaskCatalogueFull.objects.get(id=data["id"])
        self.assertEqual(new_root.catalogue_title, "法定代表人身份证明")
        self.assertEqual(new_root.level, 1)
        self.assertIn("投标人名称:xx公司", new_root.content)


class MigrateContentToHtmlTest(TestCase):
    def test_migrate_converts_md_to_html(self):
        from credit_library.management.commands.migrate_business_template_content_to_html import (
            Command,
        )
        lib = CreditLibrary.objects.create(name="lib")
        t1 = BusinessTemplate.objects.create(library=lib, name="t1", content="# 标题\n\n正文 **加粗**\n")
        t2 = BusinessTemplate.objects.create(library=lib, name="t2", content="<p>已是 HTML</p>")
        t3 = BusinessTemplate.objects.create(library=lib, name="t3", content=None)

        cmd = Command()
        cmd.handle()

        t1.refresh_from_db()
        t2.refresh_from_db()
        t3.refresh_from_db()
        self.assertIn("<h1", t1.content)
        self.assertIn("<strong>加粗</strong>", t1.content)
        # 已是 HTML 不动
        self.assertEqual(t2.content, "<p>已是 HTML</p>")
        self.assertIsNone(t3.content)

    def test_migrate_idempotent(self):
        from credit_library.management.commands.migrate_business_template_content_to_html import (
            Command,
        )
        lib = CreditLibrary.objects.create(name="lib")
        t = BusinessTemplate.objects.create(library=lib, name="t", content="# 标题\n正文\n")
        cmd = Command()
        cmd.handle()
        cmd.handle()  # 二次运行
        t.refresh_from_db()
        self.assertIn("<h1", t.content)
        # 二次运行不应把 HTML 再转一遍(不会再出现 ## 等 md 残留)
        self.assertNotIn("# 标题", t.content)
