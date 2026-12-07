"""
material_resolver 单元测试

覆盖：链接解析（含带空格/尖括号形式）、FileList 反查、类型判定、
PDF 补零转图（排序回归）、缓存去重、临时目录清理、缺图标记、generate_markdown 集成。
"""
import base64
import hashlib
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pypdfium2 as pdfium
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from dvadmin.system.models import FileList
from zhibiao.Util.export_styles import generate_markdown
from zhibiao.Util.material_resolver import (
    IMG_LINK_RE,
    MaterialContext,
    _cached_convert,
    _content_cache_key,
    classify_material,
    collect_material_urls,
    lookup_file_list,
    lookup_file_list_by_proxy,
    pdf_to_images_padded,
    pre_resolve_materials,
    resolve_content_images,
)

# 1x1 透明 PNG
_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _links(text):
    """返回 (alt, url) 列表，方便断言。"""
    return [(m.group(1), m.group(3)) for m in IMG_LINK_RE.finditer(text)]


def _make_pdf(path, pages, size=(595, 842)):
    doc = pdfium.PdfDocument.new()
    try:
        for _ in range(pages):
            doc.new_page(*size)
        doc.save(str(path))
    finally:
        doc.close()


# ---------- 链接解析 ----------

class TestParseLinks(SimpleTestCase):
    def test_spaced(self):
        self.assertEqual(_links("![]( media/files/x.pdf )"), [("", "media/files/x.pdf")])

    def test_alt(self):
        self.assertEqual(_links("![证书](a.pdf)"), [("证书", "a.pdf")])

    def test_angle(self):
        self.assertEqual(_links("![证书](<https://x/y.pdf>)"), [("证书", "https://x/y.pdf")])

    def test_no_image(self):
        self.assertEqual(_links("纯文本没有图片"), [])

    def test_multiple(self):
        text = "![a](1.png)\n![b](2.pdf)"
        self.assertEqual(_links(text), [("a", "1.png"), ("b", "2.pdf")])


# ---------- 类型判定 ----------

class TestClassify(SimpleTestCase):
    def test_mime_pdf(self):
        class F:
            mime_type = "application/pdf"
        self.assertEqual(classify_material("x", F()), "pdf")

    def test_mime_image(self):
        class F:
            mime_type = "image/png"
        self.assertEqual(classify_material("x", F()), "image")

    def test_ext(self):
        self.assertEqual(classify_material("a.pdf", None), "pdf")
        self.assertEqual(classify_material("a.png", None), "image")

    def test_magic_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "noext"
            p.write_bytes(b"%PDF-1.7 fake")
            self.assertEqual(classify_material("noext", None, p), "pdf")


# ---------- PDF 补零转图（排序回归） ----------

class TestPdfToImagesPadded(SimpleTestCase):
    def test_order(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "multi.pdf"
            _make_pdf(pdf, 12)
            out = Path(d) / "out"
            out.mkdir()
            pages = pdf_to_images_padded(str(pdf), out)
            self.assertEqual(len(pages), 12)
            names = sorted(os.path.basename(p) for p in pages)
            self.assertEqual(names, [f"page_{i:02d}.png" for i in range(1, 13)])

    def test_not_pdf_no_placeholder(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.pdf"
            bad.write_bytes(b"this is not a pdf")
            out = Path(d) / "out"
            out.mkdir()
            self.assertEqual(pdf_to_images_padded(str(bad), out), [])


# ---------- FileList 反查 ----------

class TestLookup(TestCase):
    def setUp(self):
        self.f = FileList.objects.create(
            name="cert.pdf",
            file_url="media/files/a/b/cert.pdf",
            engine="local",
            mime_type="application/pdf",
            md5sum="d41d8cd98f00b204e9800998ecf8427e",
            size="100",
        )

    def test_exact(self):
        self.assertEqual(lookup_file_list("media/files/a/b/cert.pdf"), self.f)

    def test_leading_slash(self):
        self.assertEqual(lookup_file_list("/media/files/a/b/cert.pdf"), self.f)

    def test_presigned_endswith(self):
        url = "http://minio.host/zd-bucket/media/files/a/b/cert.pdf?X-Amz-Signature=abc"
        self.assertEqual(lookup_file_list(url), self.f)

    def test_not_found(self):
        self.assertIsNone(lookup_file_list("media/files/x/y/other.pdf"))


class TestProxyImageExport(TestCase):
    """手动上传/图库插入的正文图片（代理 URL）导出时按 id 反查 FileList，不丢图。

    前端存正文的 <img src> 是 /api/system/file/{id}/proxy/（可带 host 或 /zd-api/ 前缀）。
    导出 resolve_content_images 必须把它解析成本地文件，而不是标记【材料缺失】。
    """

    def setUp(self):
        from application.settings import MEDIA_ROOT

        self.sub = f"px_{uuid.uuid4().hex[:8]}"
        self.files_dir = Path(MEDIA_ROOT) / "files" / self.sub
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.mkdtemp()
        self.ctx = MaterialContext(tmp_root=self.tmp)
        (self.files_dir / "shot.png").write_bytes(_PNG_BYTES)
        self.fl = FileList.objects.create(
            name="shot.png",
            file_url=f"media/files/{self.sub}/shot.png",
            engine="local",
            mime_type="image/png",
            md5sum=hashlib.md5(b"shot").hexdigest(),
            size="68",
        )

    def tearDown(self):
        shutil.rmtree(self.files_dir, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().tearDown()

    def test_lookup_by_proxy_relative(self):
        self.assertEqual(lookup_file_list_by_proxy(f"/api/system/file/{self.fl.id}/proxy/"), self.fl)

    def test_lookup_by_proxy_absolute(self):
        self.assertEqual(
            lookup_file_list_by_proxy(f"http://host:8041/api/system/file/{self.fl.id}/proxy/"),
            self.fl,
        )

    def test_lookup_by_proxy_prefixed(self):
        self.assertEqual(
            lookup_file_list_by_proxy(f"/zd-api/api/system/file/{self.fl.id}/proxy/"),
            self.fl,
        )

    def test_lookup_by_proxy_missing(self):
        self.assertIsNone(lookup_file_list_by_proxy("/api/system/file/999999/proxy/"))

    def test_resolve_proxy_img_to_local_file(self):
        """相对代理 URL 的 <img> 导出应解析成本地文件(而非【材料缺失】)。"""
        html = f'<p>现场图<img src="/zd-api/api/system/file/{self.fl.id}/proxy/" alt="现场"></p>'
        out = resolve_content_images(html, self.ctx, "章节")
        self.assertIn("<img", out)
        self.assertNotIn("【材料缺失", out)
        import re

        m = re.search(r'<img[^>]*src="([^"]+)"', out)
        self.assertTrue(m, "output should contain <img src=...>")
        self.assertTrue(os.path.exists(m.group(1)))
        self.assertEqual(len(self.ctx.ok), 1)
        self.assertEqual(len(self.ctx.missing), 0)


class TestPdfMaterialLinkExport(TestCase):
    """PDF 材料在正文里是链接（或旧的 `<embed>`），导出必须换成页图嵌入。

    背景（任务 169 节点 4840）：材料是 PDF 时 pandoc 把 `![x](y.pdf)` 输出成
    `<embed>` —— 编辑器渲染不了（整章显示空白），而导出层只遍历 `<img>`，于是
    证书**两头都不见**。写作层因此改写成 `[名称（PDF）](url)` 链接，
    本类验证导出会把这类链接还原成页图。
    """

    def setUp(self):
        from application.settings import MEDIA_ROOT

        self.sub = f"pdf_{uuid.uuid4().hex[:8]}"
        self.files_dir = Path(MEDIA_ROOT) / "files" / self.sub
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.mkdtemp()
        self.ctx = MaterialContext(tmp_root=self.tmp)

        _make_pdf(self.files_dir / "cert.pdf", 1)

        self.fl = FileList.objects.create(
            name="cert.pdf",
            file_url=f"media/files/{self.sub}/cert.pdf",
            engine="local",
            mime_type="application/pdf",
            md5sum=hashlib.md5(b"cert").hexdigest(),
            size="10",
        )

    def tearDown(self):
        shutil.rmtree(self.files_dir, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().tearDown()

    def test_pdf_link_becomes_page_image(self):
        """写作层写出的 `[名称（PDF）](url)` 必须还原成页图，否则证书进不了 Word。"""
        import re

        html = (f'<p><a href="media/files/{self.sub}/cert.pdf">'
                "ISO9001质量管理体系认证证书（PDF）</a></p>")
        out = resolve_content_images(html, self.ctx, "4.12 ISO9001")
        self.assertNotIn("【材料缺失", out)
        m = re.search(r'<img[^>]*src="([^"]+)"', out)
        self.assertTrue(m, f"链接未被换成页图: {out!r}")
        self.assertTrue(os.path.exists(m.group(1)))
        self.assertTrue(m.group(1).lower().endswith(".png"))

    def test_legacy_embed_becomes_page_image(self):
        """旧正文里残留的 pandoc `<embed>` 同样要换掉（修存量数据，无需重跑）。"""
        html = f'<p><embed src="media/files/{self.sub}/cert.pdf"/></p>'
        out = resolve_content_images(html, self.ctx, "4.12 ISO9001")
        self.assertNotIn("<embed", out)
        self.assertNotIn("【材料缺失", out)
        self.assertIn("<img", out)

    def test_ordinary_link_is_left_alone(self):
        """普通外链（招标文件里的网址）不是材料，不得被换成页图。"""
        html = '<p><a href="http://www.gsxt.gov.cn">查询网站</a></p>'
        out = resolve_content_images(html, self.ctx, "1.7")
        self.assertIn("http://www.gsxt.gov.cn", out)
        self.assertNotIn("【材料缺失", out)


# ---------- 缓存 + 清理 ----------

class TestCachedConvertAndCleanup(SimpleTestCase):
    def test_dedup_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            pdf = Path(d) / "doc.pdf"
            _make_pdf(pdf, 2)
            ctx = MaterialContext(tmp_root=str(Path(d) / "tmp"))
            url = "http://x/1.pdf"
            key = hashlib.md5(url.encode("utf-8")).hexdigest()

            pages1 = _cached_convert(str(pdf), None, url, ctx)
            self.assertEqual(len(pages1), 2)
            self.assertTrue((ctx.tmp_root / key / "manifest.json").exists())

            before = set(ctx.created_dirs)
            pages2 = _cached_convert(str(pdf), None, url, ctx)
            self.assertEqual(pages1, pages2)
            # 命中缓存不新建目录
            self.assertEqual(set(ctx.created_dirs), before)

            ctx.cleanup()
            # 内容缓存跨导出保留（重复导出免重新下载/转图），cleanup 只删本次临时目录
            self.assertTrue((ctx.tmp_root / key / "manifest.json").exists())
            # 新上下文直接命中已有缓存
            ctx2 = MaterialContext(tmp_root=str(ctx.tmp_root))
            pages3 = _cached_convert(str(pdf), None, url, ctx2)
            self.assertEqual(pages1, pages3)
            self.assertEqual(ctx2.created_dirs, set())

    def test_cache_key_stable_for_presigned_url(self):
        """content 序列化时 MinIO 链接每次重签（url 变），缓存键必须取 FileList 稳定标识。"""

        class F:
            id = 42
            md5sum = ""

        k1 = _content_cache_key(F(), "http://minio/obj/cert.png?X-Amz-Signature=aaa")
        k2 = _content_cache_key(F(), "http://minio/obj/cert.png?X-Amz-Signature=bbb")
        self.assertEqual(k1, k2)
        self.assertEqual(k1, "fid-42")

    def test_cleanup_only_mine(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "tmp"
            root.mkdir()
            mine = root / "mine"
            other = root / "other"
            mine.mkdir()
            other.mkdir()
            ctx = MaterialContext(tmp_root=str(root))
            ctx.created_dirs.add(mine)
            ctx.cleanup()
            self.assertFalse(mine.exists())
            self.assertTrue(other.exists())

    def test_cleanup_stale(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "tmp"
            root.mkdir()
            old = root / "old"
            old.mkdir()
            ts = time.time() - 100 * 3600
            os.utime(old, (ts, ts))
            ctx = MaterialContext(tmp_root=str(root), ttl_hours=24)
            ctx.cleanup_stale()
            self.assertFalse(old.exists())

    def test_cleanup_stale_size_cap(self):
        """缓存总大小超上限时按 mtime 从最旧淘汰，且跳过最近仍在写入的目录。"""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "tmp"
            root.mkdir()
            old_a = root / "cache_a"
            old_b = root / "cache_b"
            fresh = root / "cache_fresh"
            for sub in (old_a, old_b, fresh):
                sub.mkdir()
                (sub / "blob.bin").write_bytes(b"x" * 200)
            old_ts = time.time() - 2 * 3600
            os.utime(old_a, (old_ts, old_ts))
            os.utime(old_b, (old_ts + 60, old_ts + 60))
            # fresh 不改 mtime（最近写入，视为可能被并发导出使用）

            ctx = MaterialContext(tmp_root=str(root))
            with patch("zhibiao.Util.material_resolver.CACHE_MAX_TOTAL_BYTES", 450):
                ctx.cleanup_stale()
            self.assertFalse(old_a.exists())   # 最旧且超限 → 先淘汰
            self.assertTrue(old_b.exists())    # 淘汰 old_a 后已回到上限内
            self.assertTrue(fresh.exists())    # 最近写入的目录不淘汰


# ---------- resolve_content_images 集成（本地图片 / PDF 展开 / 缺失） ----------

class TestResolveContent(TestCase):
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

    def test_image_local(self):
        (self.files_dir / "logo.png").write_bytes(_PNG_BYTES)
        url = f"media/files/{self.sub}/logo.png"
        self._mk_filelist(url, "image/png")
        out = resolve_content_images(f"![logo]( {url} )", self.ctx, "章节")
        self.assertIn("![logo](", out)
        path = out.split("](")[1].rstrip(")")
        self.assertTrue(os.path.isabs(path))
        self.assertTrue(os.path.exists(path))
        self.assertEqual(len(self.ctx.ok), 1)
        self.assertEqual(self.ctx.ok[0].kind, "image")
        self.assertEqual(self.ctx.missing, [])

    def test_pdf_expands(self):
        pdf = self.files_dir / "cert.pdf"
        _make_pdf(pdf, 2)
        url = f"media/files/{self.sub}/cert.pdf"
        self._mk_filelist(url, "application/pdf")
        out = resolve_content_images(f"![资质]( {url} )", self.ctx, "资质")
        self.assertEqual(out.count("![资质]("), 2)
        self.assertEqual(len(self.ctx.ok), 1)
        self.assertEqual(self.ctx.ok[0].kind, "pdf")
        self.assertEqual(self.ctx.ok[0].pages, 2)

    @patch("zhibiao.Util.download_file.download_file", return_value=False)
    def test_missing(self, _m):
        url = f"media/files/{self.sub}/missing.pdf"
        out = resolve_content_images(f"![证书]( {url} )", self.ctx, "资质")
        self.assertIn("【材料缺失：证书】", out)
        self.assertEqual(len(self.ctx.missing), 1)
        self.assertEqual(self.ctx.missing[0].reason, "未找到对应文件或下载失败")

    @patch("zhibiao.Util.download_file.download_file", return_value=False)
    def test_missing_dedup_no_repeat_download(self, mock_dl):
        """同一缺失 URL 被多处引用时只实际解析一次，正文占位与报告逐处记录。"""
        url = f"media/files/{self.sub}/missing.pdf"
        content = f"![证书一]( {url} )\n\n![证书二]( {url} )"
        out = resolve_content_images(content, self.ctx, "资质")
        self.assertEqual(out.count("【材料缺失："), 2)
        self.assertEqual(len(self.ctx.missing), 2)
        self.assertEqual(mock_dl.call_count, 1)  # 失败去重：不再重复尝试下载

    @patch("zhibiao.Util.download_file.download_file", return_value=False)
    def test_generate_markdown_ctx(self, _m):
        children_map = {
            None: [{
                "id": 1,
                "parent_id": None,
                "sort_order": 1,
                "catalogue_title": "企业资质",
                "title": "企业资质",
                "content": "本章附证照：\n![资质证书]( media/files/%s/missing.pdf )" % self.sub,
            }],
        }
        out = generate_markdown(children_map, [1], ctx=self.ctx)
        self.assertIn("企业资质", out)
        self.assertIn("【材料缺失：资质证书】", out)
        self.assertEqual(len(self.ctx.missing), 1)


# ---------- 并发预解析（线程池看不到 TestCase 事务内数据，用 TransactionTestCase） ----------

class TestPreResolveMaterials(TransactionTestCase):
    def setUp(self):
        from application.settings import MEDIA_ROOT

        self.sub = f"pre_{uuid.uuid4().hex[:8]}"
        self.files_dir = Path(MEDIA_ROOT) / "files" / self.sub
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.files_dir, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)
        FileList.objects.filter(file_url__startswith=f"media/files/{self.sub}/").delete()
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

    def test_pre_resolve_fills_resolved_and_render_backfills_report(self):
        """预解析填充 ctx.resolved；渲染阶段命中后补记材料清单（含章节归属）。"""
        (self.files_dir / "logo.png").write_bytes(_PNG_BYTES)
        url = f"media/files/{self.sub}/logo.png"
        self._mk_filelist(url, "image/png")

        items = [{"content": f'<p>现场照片<img src="{url}" alt="现场"></p>'},
                 {"content": ""}]
        ctx = MaterialContext(tmp_root=self.tmp)
        n = pre_resolve_materials(items, ctx)
        self.assertEqual(n, 1)
        self.assertIn(url, ctx.resolved)
        self.assertEqual(ctx.ok, [])  # 预解析阶段不记报告

        # 渲染阶段即查即用，并补记报告（归属 = 渲染时的章节标题/alt）
        out = resolve_content_images(f'<p>现场照片<img src="{url}" alt="现场"></p>', ctx, "4.1 业绩")
        self.assertNotIn("【材料缺失", out)
        self.assertEqual(len(ctx.ok), 1)
        self.assertEqual(ctx.ok[0].node, "4.1 业绩")
        self.assertEqual(ctx.ok[0].alt, "现场")

    def test_pre_resolve_collects_pdf_links_and_expands_pages(self):
        """HTML 正文里的资信材料 PDF 链接会被收集并预解析成页图。"""
        _make_pdf(self.files_dir / "cert.pdf", 2)
        url = f"media/files/{self.sub}/cert.pdf"
        self._mk_filelist(url, "application/pdf")

        html = f'<p><a href="{url}">ISO9001证书（PDF）</a></p>'
        items = [{"content": html}]
        ctx = MaterialContext(tmp_root=self.tmp)

        collected = collect_material_urls(items, ctx)
        self.assertEqual(collected, [url])

        n = pre_resolve_materials(items, ctx)
        self.assertEqual(n, 1)
        self.assertEqual(len(ctx.resolved[url]), 2)  # 2 页 → 2 张页图

        out = resolve_content_images(html, ctx, "4.12 ISO9001")
        self.assertNotIn("【材料缺失", out)
        self.assertEqual(out.count("<img"), 2)

    def test_pre_resolve_skips_data_uri_and_ordinary_links(self):
        """data URI 与普通外链不进预解析。"""
        html = ('<p><img src="data:image/png;base64,AAAA"></p>'
                '<p><a href="http://www.gsxt.gov.cn">查询网站</a></p>')
        ctx = MaterialContext(tmp_root=self.tmp)
        collected = collect_material_urls([{"content": html}], ctx)
        self.assertEqual(collected, [])
