# zhibiao/tests/test_write_html_normalize.py
"""写入链 HTML 归一：AI 生成(done)、改写(rewrite)、手动保存(serializer)三条路径
在落库前统一把 markdown 转为 HTML，已是 HTML / 空 / None 则不二次转换。

正文标题降级（2026-09）：markdown 标题（## 标题）归一后不再保留 <h2>，
而是降级为加粗正文段 <p><strong>标题</strong></p>——全文导航结构（Word 导航
窗格/自动目录）只由目录树节点标题构成，正文内部标题混进 <hN> 会把导航搅乱。"""
import asyncio
import json
from unittest.mock import patch

from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from dvadmin.system.models import Users
from zhibiao.models import TaskBid, TaskCatalogueFull, TaskCatalogueSummary
from zhibiao.views.write_full_content import (
    RewriteContent,
    WriteContent,
    TaskContentDetailSerializer,
    _normalize_content_to_html,
)

_MD = "## 标题\n\n正文"
_MD_DEMOTED = "<p><strong>标题</strong></p>"
_HTML = "<p>x</p>"


def _join_stream(resp):
    """WriteContent/RewriteContent 现为 async View，streaming_content 是 async 生成器，
    需异步收集完整 SSE 流。"""
    async def _collect():
        out = b""
        async for chunk in resp.streaming_content:
            out += chunk
        return out

    return asyncio.run(_collect())


class NormalizeHelperTest(TestCase):
    """(a)(b)(c) 直接测归一化 helper：md→html、html 不动、空/None 不动。"""

    def test_md_converts_to_html(self):
        out = _normalize_content_to_html(_MD)
        # markdown 标题降级为加粗正文段（导航结构只保留目录树标题）
        self.assertIn(_MD_DEMOTED, out)
        self.assertNotIn("<h2", out)
        self.assertIn("正文", out)

    def test_html_unchanged(self):
        self.assertEqual(_normalize_content_to_html(_HTML), _HTML)

    def test_html_with_structure_unchanged(self):
        html = "<ul><li>项目</li></ul>"
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_empty_string_unchanged(self):
        self.assertEqual(_normalize_content_to_html(""), "")

    def test_none_unchanged(self):
        self.assertIsNone(_normalize_content_to_html(None))

    def test_leading_meta_speech_stripped_md(self):
        """markdown 输入含开头叙述性消息：md→html 后元话语段落被剥离。"""
        md = "我先查询资信库获取投标人公司名称、法定代表人等必要信息。\n\n## 标题\n\n正文"
        out = _normalize_content_to_html(md)
        self.assertIn(_MD_DEMOTED, out)
        self.assertNotIn("我先查询", out)

    def test_leading_meta_speech_stripped_html(self):
        """已是 HTML 的输入：首部叙述段落被剥离，正文保留。"""
        html = "<p>我先查询资信库获取必要信息。</p><p>本投标文件为商务标封面页。</p>"
        out = _normalize_content_to_html(html)
        self.assertIn("封面页", out)
        self.assertNotIn("我先查询", out)

    def test_normal_body_not_stripped(self):
        """正常正文不被误伤。"""
        html = "<p>我方承诺严格按照招标文件要求执行。</p>"
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_leading_genxinjujinfo_variant_stripped(self):
        """"根据资信库信息，现输出…"变体开头被剥离。"""
        html = ("<p>根据资信库信息，现输出「1.1. 封面」章节正文：</p><hr/>"
                "<h1>1.1. 封面</h1><p>正本</p>")
        out = _normalize_content_to_html(html)
        self.assertNotIn("根据资信库信息", out)
        self.assertIn("正本", out)

    def test_trailing_shuoming_block_stripped(self):
        """结尾「说明：…」解释块被剥离。"""
        html = ("<h1>封面</h1><p style='text-align:center;'>投 标 文 件</p>"
                "<blockquote><p><strong>说明：</strong>本页为封面正本格式，副本仅需替换字样。</p></blockquote>")
        out = _normalize_content_to_html(html)
        self.assertIn("投 标 文 件", out)
        self.assertNotIn("说明：", out)

    def test_text_placeholder_upgraded_to_protocol(self):
        """流式链路的 markdown 占位符整行 `[图：xxx]` → data-placeholder 协议形态。"""
        out = _normalize_content_to_html("<p>正文段落</p><p>[图：污水处理厂现场照片]</p>")
        self.assertIn('<p data-placeholder="[图：污水处理厂现场照片]"></p>', out)
        self.assertIn("<p>正文段落</p>", out)

    def test_text_placeholder_md_input(self):
        """markdown 输入同样生效：pandoc 先转 <p>[图：xxx]</p>，再升级协议。"""
        out = _normalize_content_to_html("[图：设备照片]\n\n正文第一段")
        self.assertIn('<p data-placeholder="[图：设备照片]"></p>', out)
        self.assertIn("正文第一段", out)

    def test_placeholder_upgrade_idempotent(self):
        """协议形态二次归一不再变化（<p> 带属性不匹配文本变体正则）。"""
        html = '<p data-placeholder="[图：设备照片]"></p>'
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_inline_placeholder_mention_untouched(self):
        """占位符嵌在句子里（非整段）不升级，避免误伤正文。"""
        html = "<p>现场布置详见[图：施工总平面]所示。</p>"
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_generate_img_degraded_to_placeholder(self):
        """`![描述](generate:描述)` 落成 generate: src 破图 → 降级为图库占位符。"""
        html = '<p><img src="generate:施工总平面布置图" alt="施工总平面布置图" /></p>'
        out = _normalize_content_to_html(html)
        self.assertIn('data-placeholder="[图：施工总平面布置图]"', out)
        self.assertNotIn("generate:", out)


class _BaseApi(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="norm_admin", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name="归一测试标书")
        self.node = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="测试章节", level=1, sort_order=0, index=1,
        )


class _BaseApiTransaction(TransactionTestCase):
    """线程内(SSE 桥接线程)写 DB 需无外层事务包裹，改回才可见 → TransactionTestCase。"""

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="norm_admin_tx", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name="归一测试标书")
        self.node = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="测试章节", level=1, sort_order=0, index=1,
        )


class ManualSaveNormalizeTest(_BaseApi):
    """手动保存 serializer 路径：PUT save_content 落库后 md→html。"""

    def test_manual_save_normalizes_md(self):
        resp = self.client.put(
            "/api/writecontentf/save_content/",
            {"id": self.node.id, "content": _MD},
            format="json",
        )
        self.assertEqual(resp.json()["code"], 2000, resp.json())
        self.node.refresh_from_db()
        self.assertIn(_MD_DEMOTED, self.node.content)

    def test_manual_save_html_unchanged(self):
        resp = self.client.put(
            "/api/writecontentf/save_content/",
            {"id": self.node.id, "content": _HTML},
            format="json",
        )
        self.assertEqual(resp.json()["code"], 2000, resp.json())
        self.node.refresh_from_db()
        self.assertEqual(self.node.content, _HTML)

    def test_manual_save_empty_unchanged(self):
        resp = self.client.put(
            "/api/writecontentf/save_content/",
            {"id": self.node.id, "content": ""},
            format="json",
        )
        self.assertEqual(resp.json()["code"], 2000, resp.json())
        self.node.refresh_from_db()
        self.assertEqual(self.node.content, "")


class RewriteNormalizeTest(_BaseApiTransaction):
    """改写路径：mock run_copilot_rewrite_sync 返回 md，落库后应为 html。
    用 TransactionTestCase：改写走 async 桥接线程落库，TestCase 事务包裹下线程写不可见。"""

    @patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync")
    def test_rewrite_normalizes_md(self, mock_rewrite):
        mock_rewrite.return_value = _MD
        resp = self.client.post(
            "/api/rewritecontent/",
            {"id": self.node.id, "content": "原文内容", "action": "polish"},
            format="json",
        )
        # 消费完整 SSE 流，让生成器跑到落库
        body = _join_stream(resp)
        self.assertIn(b"full_complete", body)
        self.node.refresh_from_db()
        self.assertIn(_MD_DEMOTED, self.node.content)

    @patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync")
    def test_rewrite_html_unchanged(self, mock_rewrite):
        mock_rewrite.return_value = _HTML
        resp = self.client.post(
            "/api/rewritecontent/",
            {"id": self.node.id, "content": "原文内容", "action": "polish"},
            format="json",
        )
        _join_stream(resp)
        self.node.refresh_from_db()
        self.assertEqual(self.node.content, _HTML)

    @patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync")
    def test_rewrite_streams_progress(self, mock_rewrite):
        """on_progress 回调消息应透传为 rewrite_progress SSE 事件（前端改写状态条数据源）。"""
        def _side_effect(*args, **kwargs):
            on_progress = kwargs.get("on_progress")
            if on_progress:
                on_progress("正在查询招标文件解析结果...")
            return "改写后的正文"
        mock_rewrite.side_effect = _side_effect
        resp = self.client.post(
            "/api/rewritecontent/",
            {"id": self.node.id, "content": "原文内容", "action": "polish"},
            format="json",
        )
        body = _join_stream(resp)
        # json.dumps 默认 ensure_ascii，中文以 \uXXXX 落在流里，解一层再比对文案
        body_text = body.decode("utf-8")
        self.assertIn("event: rewrite_progress", body_text)
        self.assertIn("event: full_complete", body_text)
        data_line = next(
            line[len("data:"):] for line in body_text.splitlines()
            if line.startswith("data:[") and "progress" in line
        )
        self.assertEqual(json.loads(data_line)[0]["progress"], "正在查询招标文件解析结果...")


class _DummyFuture:
    """同步 future：无异常、即刻完成。"""

    def done(self):
        return True

    def exception(self, timeout=None):
        return None


class _InlineExecutor:
    """把 ThreadPoolExecutor 替换为同步内联执行，避免测试用多线程并发访问同一个
    MySQL 连接导致 TransactionManagementError / MySQL 2006。

    仍完整走过：worker → central_queue → 主循环 → 归一 → 落库。"""

    def __init__(self, max_workers=None):
        pass

    def submit(self, fn, *args, **kwargs):
        fn(*args, **kwargs)
        return _DummyFuture()

    def shutdown(self, wait=True):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class DoneEventNormalizeTest(TransactionTestCase):
    """AI 生成 done 事件路径：mock tech writer 发出含 md 的 done 事件，落库后应为 html。

    用 TransactionTestCase：SSE 生成器在 test client 的 atomic 块内惰性求值，
    内部异常会把事务标记为 broken 导致后续查询失败；TransactionTestCase 不做
    atomic 包裹，避免该问题。
    """

    def setUp(self):
        self.client = APIClient()
        self.user = Users.objects.create(username="done_admin", is_superuser=True, is_staff=True)
        self.client.force_authenticate(user=self.user)
        self.task = TaskBid.objects.create(bid_name="done测试标书")
        self.node = TaskCatalogueFull.objects.create(
            task=self.task, catalogue_title="测试章节", level=1, sort_order=0, index=1,
        )

    def _fake_tech_writer(self, **kwargs):
        """模拟 run_copilot_tech_writer_sync：直接往 central_queue 发 done 事件。"""
        qid = kwargs["qid"]
        kwargs["central_queue"].put({"type": "done", "id": qid, "chunk": _MD})

    @patch("zhibiao.views.write_full_content.ThreadPoolExecutor", _InlineExecutor)
    @patch("zhibiao.views.write_full_content.run_copilot_tech_writer_sync")
    def test_done_event_normalizes_md(self, mock_tech):
        mock_tech.side_effect = self._fake_tech_writer
        # 单节点编写：需要对应 index 的 summary
        # type 不含"商务" → bid_type="tech" → 走 run_copilot_tech_writer_sync（被 mock）
        TaskCatalogueSummary.objects.create(
            task=self.task, index=1, catalogue_title="测试章节", type="技术标", results="要点",
        )
        resp = self.client.post(
            "/api/writecontent/",
            {
                "task_id": self.task.id,
                "current": {
                    "id": self.node.id, "title": "测试章节", "level": 1,
                    "parent_id": None, "sort_order": 0, "word_count": 1000, "index": 1,
                },
                "data": {"parent_id": None, "title": "测试章节"},
            },
            format="json",
        )
        body = _join_stream(resp)
        self.assertIn(b"full_complete", body)
        self.node.refresh_from_db()
        self.assertIn(_MD_DEMOTED, self.node.content)


class CaptionCenteringHtmlTest(TestCase):
    """题注段（图名/表名）居中：写入归一给题注 <p> 补 text-align: center 行内样式。

    背景：Word 导出侧题注早已居中（export_styles.ensure_captions_centered），
    但网页编辑器里题注段是普通 <p>、左对齐展示。行内样式经 tiptap
    ParagraphWithStyle 注册的 style 属性往返不丢，编辑器直接居中。
    """

    def test_label_caption_centered(self):
        out = _normalize_content_to_html('<p>表：110kV变压器主要技术参数响应表</p>')
        self.assertIn('<p style="text-align: center">表：110kV变压器主要技术参数响应表</p>', out)

    def test_numbered_caption_centered(self):
        out = _normalize_content_to_html('<p>图 2-1 智能配电系统整体架构</p>')
        self.assertIn('style="text-align: center">图 2-1 智能配电系统整体架构</p>', out)

    def test_guide_sentence_not_centered(self):
        html = '<p>设备清单如下表所示：</p>'
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_body_text_not_centered(self):
        html = '<p>我方严格按照招标文件要求组织生产，确保交付质量。</p>'
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_plain_text_starting_with_biao_not_centered(self):
        """「表明…」这类以图表开头但无编号/冒号的正文段落不居中。"""
        html = '<p>表明我方诚意</p>'
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_explicit_align_preserved(self):
        """用户手动对齐过（已有 text-align）的段落保持原样。"""
        html = '<p style="text-align: left">表：设备清单</p>'
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_existing_style_appends_align(self):
        """已有其他 style（如行距）时追加对齐声明，不覆盖。"""
        out = _normalize_content_to_html('<p style="line-height: 2">表：设备清单</p>')
        self.assertIn('style="line-height: 2; text-align: center">表：设备清单</p>', out)

    def test_centering_idempotent(self):
        once = _normalize_content_to_html('<p>表：设备清单</p>')
        self.assertEqual(_normalize_content_to_html(once), once)

    def test_table_cell_caption_skipped(self):
        """表格单元格/列表项内的段落不是顶层题注，不居中。"""
        html = ('<table><tbody><tr><td><p>表：设备清单</p></td>'
                '<td><p>参数</p></td></tr></tbody></table>'
                '<ul><li><p>图：系统架构图</p></li></ul>')
        out = _normalize_content_to_html(html)
        self.assertNotIn('text-align', out)

    def test_placeholder_untouched(self):
        """图库占位符段无可见文本，不处理。"""
        html = '<p data-placeholder="[图：污水处理厂现场照片]"></p>'
        self.assertEqual(_normalize_content_to_html(html), html)

    def test_caption_and_body_mixed(self):
        """同章节里题注居中、正文段落不受影响。"""
        out = _normalize_content_to_html(
            '<p>设备配置如下：</p><p>表：主要技术参数响应表</p><p>正文段落。</p>'
        )
        self.assertIn('<p>设备配置如下：</p>', out)
        self.assertIn('<p style="text-align: center">表：主要技术参数响应表</p>', out)
        self.assertIn('<p>正文段落。</p>', out)


class ReadPathCaptionCenteringTest(_BaseApi):
    """读取侧兜底：写入链上线前入库的旧正文没有对齐样式，不重存也应立即居中。"""

    def test_get_catalogue_content_centers_legacy_captions(self):
        self.node.content = '<p>表：设备配置说明一览表</p><p>我方严格按照招标文件要求组织生产。</p>'
        self.node.save()
        resp = self.client.get(f"/api/writecontentf/get_catalogue_content/?id={self.node.id}")
        self.assertEqual(resp.json()["code"], 2000, resp.json())
        content = resp.json()["data"][0]["content"]
        self.assertIn('<p style="text-align: center">表：设备配置说明一览表</p>', content)
        self.assertIn('<p>我方严格按照招标文件要求组织生产。</p>', content)

    def test_serializer_get_content_idempotent(self):
        self.node.content = '<p style="text-align: center">图：系统架构图</p>'
        self.node.save()
        data = TaskContentDetailSerializer(self.node).data
        self.assertEqual(data["content"], '<p style="text-align: center">图：系统架构图</p>')
