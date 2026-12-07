"""图名 / 表名（题注）识别与居中测试。

背景：正文里图名、表名的居中依赖"它被识别成题注"。原判定只看图/表紧邻的段落
且要求文本 <= 30 字，导致：
- 名称过长（如「表1：110kV三相双绕组油浸自冷式有载调压变压器（SZ□-25000/110）组部件清单」）
  原样保留正文样式，左对齐；
- 图/表与名称之间隔了空段落时，生成只有"表N"的空题注，真名留在原地不居中。
"""
import base64
import os
import tempfile

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Cm
from django.test import SimpleTestCase

from zhibiao.Util.export_styles import (
    _caption_like,
    _caption_name,
    apply_table_captions,
    center_and_resize_images,
    ensure_captions_centered,
    _convert_placeholders,
)

_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

LONG_TABLE_NAME = (
    '表1：110kV三相双绕组油浸自冷式有载调压变压器（SZ□-25000/110）组部件清单'
)


def _jc(para):
    pPr = para._element.pPr
    if pPr is None:
        return None
    jc = pPr.find(qn('w:jc'))
    return jc.get(qn('w:val')) if jc is not None else None


def _captions(doc):
    return [p for p in doc.paragraphs if p.style.name.lower() == 'caption']


def _doc_with_table(pre_texts):
    doc = Document()
    for t in pre_texts:
        doc.add_paragraph() if t is None else doc.add_paragraph(t)
    doc.add_table(rows=2, cols=2)
    return doc


class TestCaptionLike(SimpleTestCase):
    def test_numbered_long_name_is_caption(self):
        self.assertTrue(_caption_like(LONG_TABLE_NAME))

    def test_numbered_figure_caption(self):
        self.assertTrue(_caption_like('图 2-1 智能配电系统整体架构'))
        self.assertTrue(_caption_like('图3 110kV变压器制造工艺流程图'))

    def test_guide_sentence_is_not_caption(self):
        self.assertFalse(_caption_like('设备清单如下表所示：'))
        self.assertFalse(_caption_like('主要技术参数详见下表：'))
        self.assertFalse(_caption_like('产品设计技术路线如下图所示'))

    def test_body_text_is_not_caption(self):
        self.assertFalse(_caption_like('我方严格按照招标文件要求组织生产，确保交付质量满足现场需求。'))

    def test_short_noun_phrase_is_caption(self):
        self.assertTrue(_caption_like('设备配置说明一览表'))

    def test_empty_is_not_caption(self):
        self.assertFalse(_caption_like(''))
        self.assertFalse(_caption_like(None))

    def test_caption_name_strips_existing_number(self):
        self.assertEqual(_caption_name(LONG_TABLE_NAME), LONG_TABLE_NAME.split('：', 1)[1])
        self.assertEqual(_caption_name('图 2-1 系统架构'), '系统架构')
        self.assertEqual(_caption_name('设备清单'), '设备清单')


class TestApplyTableCaptions(SimpleTestCase):
    def test_plain_name_becomes_centered_caption(self):
        doc = _doc_with_table(['110kV变压器主要技术参数响应表'])
        apply_table_captions(doc)
        caps = _captions(doc)
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].text, '表1 110kV变压器主要技术参数响应表')
        self.assertEqual(_jc(caps[0]), 'center')
        self.assertEqual(caps[0].paragraph_format.first_line_indent.pt, 0)
        # 原标题段落已被并入题注
        self.assertNotIn('110kV变压器主要技术参数响应表', [p.text.strip() for p in doc.paragraphs])

    def test_long_numbered_name_now_becomes_caption(self):
        """原逻辑：45 字 > 30 字阈值 → 不处理，表名左对齐。"""
        doc = _doc_with_table([LONG_TABLE_NAME])
        apply_table_captions(doc)
        caps = _captions(doc)
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].text, f'表1 {LONG_TABLE_NAME.split("：", 1)[1]}')
        self.assertNotIn('表1 表1', caps[0].text)  # 原有编号被去掉，不重复
        self.assertEqual(_jc(caps[0]), 'center')

    def test_empty_paragraph_before_table_still_finds_name(self):
        doc = _doc_with_table(['产品设计团队人员表', None])
        apply_table_captions(doc)
        caps = _captions(doc)
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].text, '表1 产品设计团队人员表')

    def test_guide_sentence_is_left_alone(self):
        doc = _doc_with_table(['设备清单如下表所示：'])
        apply_table_captions(doc)
        self.assertEqual(_captions(doc), [])
        # 引导语段落保留，不会被删掉
        self.assertIn('设备清单如下表所示：', [p.text.strip() for p in doc.paragraphs])

    def test_numbering_follows_table_order(self):
        doc = Document()
        doc.add_paragraph('第一张表名称')
        doc.add_table(rows=2, cols=2)
        doc.add_paragraph('第二张表名称')
        doc.add_table(rows=2, cols=2)
        apply_table_captions(doc)
        self.assertEqual([p.text for p in _captions(doc)], ['表1 第一张表名称', '表2 第二张表名称'])

    def test_table_without_name_is_skipped(self):
        doc = Document()
        doc.add_table(rows=2, cols=2)
        apply_table_captions(doc)
        self.assertEqual(_captions(doc), [])


class TestImageCaption(SimpleTestCase):
    def _doc_with_image(self, trailing):
        tmp = tempfile.mkdtemp()
        png = os.path.join(tmp, 't.png')
        with open(png, 'wb') as f:
            f.write(_PNG_BYTES)
        doc = Document()
        para = doc.add_paragraph()
        para.add_run().add_picture(png, width=Cm(4))
        for t in trailing:
            doc.add_paragraph() if t is None else doc.add_paragraph(t)
        return doc, tmp

    def test_caption_found_after_empty_paragraph(self):
        doc, tmp = self._doc_with_image([None, '图1 系统架构图'])
        try:
            center_and_resize_images(doc)
            caps = _captions(doc)
            self.assertEqual(len(caps), 1)
            self.assertEqual(caps[0].text, '图1 系统架构图')
            self.assertEqual(_jc(caps[0]), 'center')
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_no_caption_when_following_text_is_body(self):
        doc, tmp = self._doc_with_image(
            ['我方严格按照招标文件要求组织生产，确保交付质量满足现场需求。'])
        try:
            center_and_resize_images(doc)
            self.assertEqual(_captions(doc), [])
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


class TestEnsureCaptionsCentered(SimpleTestCase):
    def test_body_styled_figure_name_is_converted(self):
        doc = Document()
        para = doc.add_paragraph('图1 系统架构图')
        para.style = doc.styles['Body Text']
        para.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
        para.paragraph_format.first_line_indent = Cm(0.7)

        fixed = ensure_captions_centered(doc)
        self.assertEqual(fixed, 1)
        self.assertEqual(para.style.name, 'Caption')
        self.assertEqual(_jc(para), 'center')
        self.assertEqual(para.paragraph_format.first_line_indent.pt, 0)

    def test_existing_caption_is_forced_center(self):
        doc = Document()
        para = doc.add_paragraph('表1 设备配置说明一览表')
        para.style = doc.styles['Caption']
        para.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT

        ensure_captions_centered(doc)
        self.assertEqual(_jc(para), 'center')

    def test_body_text_untouched(self):
        doc = Document()
        body = doc.add_paragraph('表1所示，我方严格按照招标文件要求组织生产，确保交付质量。')
        body.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY
        ensure_captions_centered(doc)
        self.assertNotEqual(body.style.name, 'Caption')

    def test_paragraph_with_image_is_untouched(self):
        tmp = tempfile.mkdtemp()
        png = os.path.join(tmp, 't.png')
        with open(png, 'wb') as f:
            f.write(_PNG_BYTES)
        doc = Document()
        doc.add_paragraph('图1 系统架构图')
        img_para = doc.add_paragraph()
        img_para.add_run().add_picture(png, width=Cm(3))
        try:
            ensure_captions_centered(doc)
            self.assertEqual(len(_captions(doc)), 1)  # 只有图名那条被转换
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)



class TestCaptionLabelProtocol(SimpleTestCase):
    """生成端统一协议「表：xxx / 图：xxx」的识别。"""

    def test_label_table_name_is_caption(self):
        self.assertTrue(_caption_like('表：110kV三相双绕组油浸自冷式有载调压变压器（SZ□-25000/110）组部件清单'))

    def test_label_figure_name_is_caption(self):
        self.assertTrue(_caption_like('图：系统架构图'))
        self.assertTrue(_caption_like('图：污水处理厂现场照片'))

    def test_label_with_inline_punct_is_not_caption(self):
        self.assertFalse(_caption_like('图：污水处理厂现场照片。'))
        self.assertFalse(_caption_like('表：主要技术参数，详见下文'))

    def test_label_guide_sentence_is_not_caption(self):
        self.assertFalse(_caption_like('表：主要技术参数如下表所示'))
        self.assertFalse(_caption_like('图：系统架构如下图所示'))

    def test_caption_name_strips_label_prefix(self):
        self.assertEqual(_caption_name('图：系统架构图'), '系统架构图')
        self.assertEqual(_caption_name('表：主要技术参数响应表'), '主要技术参数响应表')


class TestApplyTableCaptionsLabel(SimpleTestCase):
    def test_label_table_name_becomes_centered_caption(self):
        doc = _doc_with_table(['表：110kV变压器主要技术参数响应表'])
        apply_table_captions(doc)
        caps = _captions(doc)
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].text, '表1 110kV变压器主要技术参数响应表')
        self.assertEqual(_jc(caps[0]), 'center')
        self.assertNotIn('表：110kV变压器主要技术参数响应表', [p.text.strip() for p in doc.paragraphs])


class TestImageCaptionLabel(TestImageCaption):
    def test_label_caption_after_image(self):
        doc, tmp = self._doc_with_image(['图：系统架构图'])
        try:
            center_and_resize_images(doc)
            caps = _captions(doc)
            self.assertEqual(len(caps), 1)
            self.assertEqual(caps[0].text, '图1 系统架构图')
            self.assertEqual(_jc(caps[0]), 'center')
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


class TestEnsureCaptionsCenteredLabel(SimpleTestCase):
    def test_label_figure_name_renumbered(self):
        doc = Document()
        para = doc.add_paragraph('图：系统架构图')
        para.style = doc.styles['Body Text']
        fixed = ensure_captions_centered(doc, start_caption_count=2)
        self.assertEqual(fixed, 1)
        self.assertEqual(para.text, '图3 系统架构图')
        self.assertEqual(para.style.name, 'Caption')
        self.assertEqual(_jc(para), 'center')

    def test_renumbered_old_figure_name(self):
        doc = Document()
        para = doc.add_paragraph('图2-1 系统架构图')
        ensure_captions_centered(doc, start_caption_count=1)
        self.assertEqual(para.text, '图2 系统架构图')

    def test_figure_name_above_image_moves_below(self):
        tmp = tempfile.mkdtemp()
        png = os.path.join(tmp, 't.png')
        with open(png, 'wb') as f:
            f.write(_PNG_BYTES)
        doc = Document()
        cap = doc.add_paragraph('图：系统架构图')
        img_para = doc.add_paragraph()
        img_para.add_run().add_picture(png, width=Cm(3))
        try:
            ensure_captions_centered(doc)
            paras = doc.paragraphs
            self.assertEqual(paras[-1].text, '图1 系统架构图')
            self.assertEqual(paras[-1].style.name, 'Caption')
            # 图片段在题注之前
            self.assertTrue(paras[-2]._element.xpath('.//a:blip'))
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_leftover_table_name_not_renumbered(self):
        doc = Document()
        para = doc.add_paragraph('表1 设备配置说明一览表')
        para.style = doc.styles['Body Text']
        fixed = ensure_captions_centered(doc)
        self.assertEqual(fixed, 1)
        self.assertEqual(para.text, '表1 设备配置说明一览表')  # 表号不在此重排
        self.assertEqual(para.style.name, 'Caption')


class TestConvertPlaceholders(SimpleTestCase):
    def test_placeholder_converted_to_visible_text(self):
        html = '<p data-placeholder="[图：污水处理厂现场照片]"></p>'
        out = _convert_placeholders(html)
        self.assertIn('【待插入图片：污水处理厂现场照片】', out)
        self.assertNotIn('data-placeholder', out)

    def test_normal_html_untouched(self):
        html = '<p>正文段落</p><p data-placeholder="[图：设备照片]"></p>'
        out = _convert_placeholders(html)
        self.assertIn('<p>正文段落</p>', out)
        self.assertIn('【待插入图片：设备照片】', out)

    def test_empty_input(self):
        self.assertEqual(_convert_placeholders(''), '')

    def test_text_variant_placeholder_converted(self):
        """历史脏数据（pandoc 转出的纯文本形态 <p>[图：xxx]</p>）同样转为可见提示。"""
        html = '<p>正文段落</p><p>[图：污水处理厂现场照片]</p>'
        out = _convert_placeholders(html)
        self.assertIn('<p>正文段落</p>', out)
        self.assertIn('【待插入图片：污水处理厂现场照片】', out)
        self.assertNotIn('[图：', out)
