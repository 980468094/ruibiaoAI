"""media_gallery.views.gallery_search.GallerySearchView 单元测试

覆盖：必须传 gallery_ids、keyword 模糊匹配、无 keyword 返回全部、代理 URL 形态。
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from dvadmin.system.models import FileList
from media_gallery.models import Gallery, GalleryImage

User = get_user_model()


class GallerySearchViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tester", password="x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.gallery = Gallery.objects.create(name="现场图库", creator=self.user)
        # FileList.save() 无文件时会访问 url 字段计算 md5/size，测试里预置跳过
        f1 = FileList.objects.create(name="a.jpg", file_url="ruibiao/a.jpg", md5sum="d41d8cd98f00b204e9800998ecf8427e", size="0")
        f2 = FileList.objects.create(name="b.jpg", file_url="ruibiao/b.jpg", md5sum="d41d8cd98f00b204e9800998ecf8427e", size="0")
        self.img1 = GalleryImage.objects.create(
            gallery=self.gallery, title="污水处理现场", file_list=f1, parse_status="解析成功")
        self.img2 = GalleryImage.objects.create(
            gallery=self.gallery, title="设备照片", file_list=f2, parse_status="解析成功")

    def test_requires_gallery_ids(self):
        resp = self.client.get("/api/gallery/search/")
        self.assertEqual(resp.data["code"], 500)

    def test_keyword_filters_by_title(self):
        resp = self.client.get(
            "/api/gallery/search/",
            {"gallery_ids": str(self.gallery.id), "keyword": "现场"},
        )
        self.assertEqual(resp.data["code"], 2000)
        data = resp.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["title"], "污水处理现场")

    def test_no_keyword_returns_all_images(self):
        resp = self.client.get("/api/gallery/search/", {"gallery_ids": str(self.gallery.id)})
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(len(resp.data["data"]), 2)

    def test_returns_proxy_url(self):
        resp = self.client.get("/api/gallery/search/", {"gallery_ids": str(self.gallery.id)})
        data = resp.data["data"]
        # 排序为 -update_datetime，同秒创建顺序不定，按 id 定位 img1
        img1_entry = next((x for x in data if x["id"] == self.img1.id), None)
        self.assertIsNotNone(img1_entry)
        # proxy 端点强制验签，返回的 URL 必须带 sig 参数（2026-09 P1）
        self.assertTrue(
            img1_entry["url"].split("?")[0].endswith(f"/api/system/file/{self.img1.file_list_id}/proxy/")
        )
        self.assertIn("sig=", img1_entry["url"])

    def test_placeholder_description_ranks_ngram_match(self):
        """占位符描述与图库标题措辞不必一致：2-gram 重叠即可命中并按分值排序。

        "污水处理厂现场照片" 对 "污水处理现场"（分高，排前）与 "设备照片"
        （仅"照片"一格，分低，排后）都应召回。
        """
        resp = self.client.get(
            "/api/gallery/search/",
            {"gallery_ids": str(self.gallery.id), "keyword": "污水处理厂现场照片"},
        )
        self.assertEqual(resp.data["code"], 2000)
        titles = [x["title"] for x in resp.data["data"]]
        self.assertEqual(len(titles), 2)
        self.assertEqual(titles[0], "污水处理现场")

    def test_no_overlap_keyword_returns_empty(self):
        resp = self.client.get(
            "/api/gallery/search/",
            {"gallery_ids": str(self.gallery.id), "keyword": "桥梁"},
        )
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(resp.data["data"], [])
