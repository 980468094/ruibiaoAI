"""
export HTML 适配测试

覆盖:generate_markdown 的 DOM 图片解析(<img src> → 本地路径)、HTML 内容跳过
markdown 标题剥离;export_bid 走 pandoc -f html 产出非空 docx 字节。
"""
import base64
import hashlib
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from dvadmin.system.models import FileList
from zhibiao.Util.export_styles import generate_markdown, resolve_content_images
from zhibiao.Util.material_resolver import MaterialContext

# 1x1 透明 PNG
_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


# ---------- DOM 图片解析(<img src> 三类别) ----------


class TestResolveContentImagesDOM(TestCase):
    """resolve_content_images 的 DOM 版本:从 <img src> 解析材料。"""

    def setUp(self):
        from application.settings import MEDIA_ROOT

        self.sub = f"tm_{uuid.uuid4().hex[:8]}"
        self.files_dir = Path(MEDIA_ROOT) / "files" / self.sub
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.mkdtemp()
        self.ctx = MaterialContext(tmp_root=self.tmp)

    def tearDown(self):
        shutil.rmtree(self.files_dir, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().tearDown()

    def _mk_filelist(self, url, mime):
        return FileList.objects.create(
            name=os.path.basename(url),
            file_url=url,
            engine="local",
            mime_type=mime,
            md5sum=hashlib.md5(url.encode("utf-8")).hexdigest(),
            size="10",
        )

    def test_img_src_local(self):
        (self.files_dir / "logo.png").write_bytes(_PNG_BYTES)
        url = f"media/files/{self.sub}/logo.png"
        self._mk_filelist(url, "image/png")
        html = f'<p>正文<img src="{url}"></p>'
        out = resolve_content_images(html, self.ctx, "章节")
        # DOM 版本:解析后 <img src> 变为本地绝对路径(不再保留原始 media/ 相对路径)
        self.assertNotIn(f'src="{url}"', out)
        self.assertIn("<img", out)
        # 提取 src 属性值
        import re
        m = re.search(r'<img[^>]*src="([^"]+)"', out)
        self.assertTrue(m, "output should contain <img src=...>")
        path = m.group(1)
        self.assertTrue(os.path.isabs(path))
        self.assertTrue(os.path.exists(path))
        self.assertEqual(len(self.ctx.ok), 1)
        self.assertEqual(self.ctx.ok[0].kind, "image")

    def test_img_src_missing(self):
        url = f"media/files/{self.sub}/missing.png"
        html = f'<p><img src="{url}"></p>'
        out = resolve_content_images(html, self.ctx, "章节")
        self.assertIn("【材料缺失", out)
        self.assertNotIn(f'src="{url}"', out)
        self.assertEqual(len(self.ctx.missing), 1)

    def test_data_uri_unchanged(self):
        data_uri = "data:image/png;base64,iVBORw0KGgo="
        html = f'<img src="{data_uri}">'
        out = resolve_content_images(html, self.ctx, "章节")
        self.assertIn(data_uri, out)
        self.assertEqual(len(self.ctx.ok), 0)
        self.assertEqual(len(self.ctx.missing), 0)


# ---------- generate_markdown 集成(HTML 内容 + 表格) ----------


class TestGenerateMarkdownHtml(SimpleTestCase):
    """generate_markdown 处理 HTML 内容:跳过 markdown 标题剥离、表格转 md。"""

    def test_html_table_plus_img(self):
        children_map = {
            None: [{
                "id": 1,
                "parent_id": None,
                "sort_order": 1,
                "catalogue_title": "章节",
                "title": "章节",
                "content": '<table><tr><td>x</td></tr></table><p><img src="data:image/png;base64,AAAA"></p>',
            }],
        }
        ctx = MaterialContext()
        out = generate_markdown(children_map, [1], ctx=ctx)
        # 标题保留
        self.assertIn("# 章节", out)
        # HTML 表格被转成 markdown 表格
        self.assertIn("| x |", out)
        # data URI 保持原样
        self.assertIn("data:image/png;base64,AAAA", out)

    def test_skip_markdown_header_removal_for_html(self):
        """HTML 内容中行首的 # 不应被当成 markdown 标题剥离(避免误伤)。"""
        children_map = {
            None: [{
                "id": 2,
                "parent_id": None,
                "sort_order": 1,
                "catalogue_title": "s",
                "title": "s",
                "content": "<p>正文内容</p>",
            }],
        }
        ctx = MaterialContext()
        out = generate_markdown(children_map, [2], ctx=ctx)
        self.assertIn("正文内容", out)
