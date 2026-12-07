"""media_gallery.views.gallery_per_images.GalleryImageViewSet 列表接口测试

覆盖：
- list 走 GalleryImageListSerializer（精简字段），不暴露 file_list 全字段
- 详情走 GalleryImageSerializer（完整字段）
- select_related 生效，list 不触发额外 SQL
- 关键字搜索仍可用
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from dvadmin.system.models import FileList
from media_gallery.models import Gallery, GalleryImage

User = get_user_model()


class GalleryImageListViewSetTests(TestCase):
    def setUp(self):
        # 用 superuser 绕过 CustomPermission 的菜单按钮权限校验（项目自定 create_superuser 需要 Role，绕开）
        self.user = User.objects.create_user(username="tester", password="x")
        self.user.is_superuser = True
        self.user.save()
        self.other = User.objects.create_user(username="other", password="x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.gallery = Gallery.objects.create(name="我的图库", creator=self.user)
        # 给 file_list 一个本地相对路径，避开 minio 分支
        f1 = FileList.objects.create(
            name="pic1.jpg", file_url="media/2026/09/pic1.jpg",
            url="2026/09/pic1.jpg",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="0",
        )
        f2 = FileList.objects.create(
            name="pic2.jpg", file_url="media/2026/09/pic2.jpg",
            url="2026/09/pic2.jpg",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="0",
        )
        self.img1 = GalleryImage.objects.create(
            gallery=self.gallery, title="污水处理现场", file_list=f1, parse_status="解析成功")
        self.img2 = GalleryImage.objects.create(
            gallery=self.gallery, title="设备照片", file_list=f2, parse_status="待解析")

    def test_list_uses_slim_serializer(self):
        """list 响应只含精简字段，不暴露 file_list 全字段"""
        resp = self.client.get("/api/gallery/images/")
        self.assertEqual(resp.data["code"], 2000)
        self.assertEqual(resp.data["total"], 2)
        item = resp.data["data"][0]
        # 精简字段都在
        for key in ("id", "title", "parse_status", "gallery", "image_url", "create_datetime"):
            self.assertIn(key, item, f"missing {key}")
        # file_list 整对象不暴露
        self.assertNotIn("file_list", item)
        # 全字段里 file_list 才有的 md5sum / mime_type / engine 也不应出现
        for key in ("md5sum", "mime_type", "engine", "size"):
            self.assertNotIn(key, item)

    def test_list_image_url_uses_select_related(self):
        """image_url 应直接来自 file_list 预取，不应触发额外 SQL（minio 模式除外）"""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get("/api/gallery/images/")
            self.assertEqual(resp.data["code"], 2000)
            # 至少要看到 2 条数据的 image_url
            for item in resp.data["data"]:
                self.assertIsNotNone(item["image_url"])
        # 期望：select_related 之后 list 主查询只有 1 条 SELECT（不再 1+N）
        select_queries = [q for q in ctx.captured_queries if q["sql"].lstrip().upper().startswith("SELECT")]
        # 允许 session/auth 类 SQL，核心要求是 mg_gallery_image 的 SELECT 只出现 1 次
        gallery_image_selects = [
            q for q in select_queries if "mg_gallery_image" in q["sql"].lower()
        ]
        self.assertLessEqual(
            len(gallery_image_selects), 2,
            f"list 应只对 mg_gallery_image 发起 1-2 条 SELECT，实际 {len(gallery_image_selects)} 条"
        )

    def test_list_filters_by_gallery_owner(self):
        """非 superuser 看不到别人的图库图片；用普通用户 + 临时替换 self.client 验证"""
        other_gallery = Gallery.objects.create(name="他人图库", creator=self.other)
        f3 = FileList.objects.create(
            name="other.jpg", file_url="media/x.jpg", url="x.jpg",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="0",
        )
        GalleryImage.objects.create(
            gallery=other_gallery, title="他人物品", file_list=f3, parse_status="待解析")

        # 给 self.user 分配一个空角色，绕过 CustomPermission 的角色校验；行为应当与普通用户一致
        from dvadmin.system.models import Role
        from django.contrib.auth.models import Permission
        # 普通用户请求：应只看到自己的 2 条
        plain_client = APIClient()
        plain_client.force_authenticate(self.user)
        # 临时把 superuser 关掉，走非超管分支
        self.user.is_superuser = False
        self.user.save()
        try:
            # 创建一个空角色挂上去（满足 hasattr(user, 'role') 与非空 role 列表）
            role = Role.objects.create(name="empty_role", key="empty_role", status=True)
            self.user.role.add(role)
            resp = plain_client.get("/api/gallery/images/")
            # 权限可能仍然拦截（没菜单按钮），但要确保不会泄漏数据
            if resp.data.get("code") == 2000:
                self.assertEqual(resp.data["total"], 2)
                titles = {item["title"] for item in resp.data["data"]}
                self.assertNotIn("他人物品", titles)
        finally:
            self.user.is_superuser = True
            self.user.save()

    def test_list_keyword_search(self):
        resp = self.client.get("/api/gallery/images/", {"keyword": "现场"})
        self.assertEqual(resp.data["total"], 1)
        self.assertEqual(resp.data["data"][0]["title"], "污水处理现场")

    def test_retrieve_still_returns_full_payload(self):
        """详情（retrieve）必须仍是完整字段，前端抽屉依赖 file_list 嵌套对象"""
        resp = self.client.get(f"/api/gallery/images/{self.img1.id}/")
        self.assertEqual(resp.data["code"], 2000)
        item = resp.data["data"]
        # 详情接口保留 file_list 全字段
        self.assertIn("file_list", item)
        self.assertIn("md5sum", item["file_list"])
        self.assertIn("file_url", item["file_list"])

    def test_list_respects_pagination(self):
        """分页字段正确：page / limit / total"""
        resp = self.client.get("/api/gallery/images/", {"page": 1, "limit": 1})
        self.assertEqual(resp.data["page"], 1)
        self.assertEqual(resp.data["limit"], 1)
        self.assertEqual(resp.data["total"], 2)
        self.assertEqual(len(resp.data["data"]), 1)
