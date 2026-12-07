"""media_gallery.views.gallery_per_images._clean_upload_filename 单元测试

dvadmin 上传把 FileList.name 存成 "uuid + 原始文件名"，图库图片标题需要还原原始文件名，
否则标题搜索无法按用户可见的图片名称命中。
"""
from django.test import SimpleTestCase

from dvadmin.system.models import FileList
from media_gallery.views.gallery_per_images import _clean_upload_filename


class CleanUploadFilenameTests(SimpleTestCase):
    def _file(self, name):
        return FileList(name=name)

    def test_strips_uuid_with_hyphens(self):
        self.assertEqual(
            _clean_upload_filename(self._file("70de6fc1-0b2f-4d2a-8f09-b40ffd9303f7image95_2.png")),
            "image95_2.png",
        )

    def test_strips_uuid_without_hyphens(self):
        self.assertEqual(
            _clean_upload_filename(self._file("70de6fc10b2f4d2a8f09b40ffd9303f7现场照片.jpg")),
            "现场照片.jpg",
        )

    def test_plain_filename_untouched(self):
        self.assertEqual(_clean_upload_filename(self._file("image95_2.png")), "image95_2.png")

    def test_name_with_leading_hex_shorter_than_uuid_kept(self):
        # 32 位以下十六进制开头（如 "abc123.jpg"）是用户真实文件名，不能误剥
        self.assertEqual(_clean_upload_filename(self._file("abc123.jpg")), "abc123.jpg")

    def test_empty_name(self):
        self.assertEqual(_clean_upload_filename(self._file("")), "")
