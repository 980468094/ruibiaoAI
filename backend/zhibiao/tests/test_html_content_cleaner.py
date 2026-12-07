from django.test import SimpleTestCase

from zhibiao.Util.html_content_cleaner import sanitize_html_chapter_content


class SanitizeHtmlChapterContentTest(SimpleTestCase):
    def test_strips_leading_meta_paragraph(self):
        """开头元话语段落被剔除，正文保留"""
        html = "<p>好的,以下是正文</p><p>项目概况</p>"
        cleaned = sanitize_html_chapter_content(html)
        self.assertNotIn("好的", cleaned)
        self.assertIn("项目概况", cleaned)

    def test_keeps_pre_code_block(self):
        """<pre> 代码块保留，不扫描内部"""
        html = '<p>以下是正文</p><pre class="language-mermaid">graph TD; A-->B;</pre>'
        cleaned = sanitize_html_chapter_content(html)
        self.assertIn("<pre", cleaned)
        self.assertIn("graph TD", cleaned)

    def test_keeps_data_placeholder(self):
        """带 data-* 属性的元素保留（如图库占位符）"""
        html = '<p data-placeholder="[图：]">占位</p><p>项目概况</p>'
        cleaned = sanitize_html_chapter_content(html)
        self.assertIn("data-placeholder", cleaned)
        self.assertIn("项目概况", cleaned)

    def test_strips_trailing_wordcount(self):
        """结尾字数统计段落被剔除"""
        html = "<p>项目概况</p><p>字数:100</p>"
        cleaned = sanitize_html_chapter_content(html)
        self.assertIn("项目概况", cleaned)
        self.assertNotIn("字数", cleaned)

    def test_returns_original_if_cleaned_empty(self):
        """清洗后为空则返回原文"""
        html = "<p>好的，以下是正文</p><p>字数:100</p>"
        cleaned = sanitize_html_chapter_content(html)
        self.assertEqual(cleaned, html)

    def test_keeps_table_untouched(self):
        """表格作为结构性标签保留，不被误扫"""
        html = (
            "<table><tr><th>名称</th></tr><tr><td>工程</td></tr></table>"
            "<p>如需调整请告诉我</p>"
        )
        cleaned = sanitize_html_chapter_content(html)
        self.assertIn("<table>", cleaned)
        self.assertIn("工程", cleaned)
        # 结尾元话语仍应被剔除
        self.assertNotIn("请告诉我", cleaned)

    def test_empty_input(self):
        self.assertEqual(sanitize_html_chapter_content(""), "")
        self.assertIsNone(sanitize_html_chapter_content(None))


class SoftBreakBlobSplitTest(SimpleTestCase):
    """整章塌陷成单个 <p>（内含软换行）时按换行拆回多段。

    回归点（任务 169 node 4824「诚信承诺书」）：标书解析阶段把模板压成"单行 + 字面 \\n"，
    写作模型照着"一行一条款、行间不留空行"输出；而 markdown 里单个换行不分段，pandoc 便把
    整章 23 行并进同一个 <p>，页面与导出都塌成一坨（HTML 里 <p> 内的换行会被折叠成空格）。
    """

    def test_single_blob_is_split(self):
        html = "<p>甲：\n1、第一条；\n2、第二条；\n（1）子项；</p>"
        self.assertEqual(sanitize_html_chapter_content(html).count("<p>"), 4)

    def test_heading_beside_blob_still_split(self):
        """标题不算正文块，旁边仍是塌陷 <p> 时照样拆。"""
        html = "<h2>承诺书</h2><p>1、第一条；\n2、第二条；\n3、第三条；</p>"
        self.assertEqual(sanitize_html_chapter_content(html).count("<p>"), 3)

    def test_wrapped_line_merged_back(self):
        """行尾无终止标点 → 是被折行切断的续行，应并回上一段，不得拆成两句。"""
        html = "<p>我方参加你方的\n东南大学110kV变电站新建工程采购\n（以下简称本项目）投标：\n1、第一条；</p>"
        out = sanitize_html_chapter_content(html)
        self.assertEqual(out.count("<p>"), 2)
        self.assertIn("我方参加你方的东南大学110kV变电站新建工程采购（以下简称本项目）投标：", out)

    def test_normal_multi_paragraph_untouched(self):
        """正常多段落章节里的零星折行不得被拆（实测全库 82/162 个节点有此现象）。"""
        html = "<p>第一段\n续行</p><p>第二段</p>"
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_two_paragraphs_not_blob(self):
        html = "<p>甲\n乙</p><p>丙\n丁</p>"
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_newline_inside_tag_not_split(self):
        """换行落在标签内部时不拆，避免把标签切断。"""
        html = '<p>甲；\n<a href="http://x\ny">链接</a>\n乙；</p>'
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_is_soft_break_blob_shares_predicate(self):
        """存量扫描命令用的判定必须与清洗逻辑同源，否则坏数据扫不到。"""
        from zhibiao.Util.html_content_cleaner import is_soft_break_blob

        self.assertTrue(is_soft_break_blob("<p>甲\n乙\n丙</p>"))
        self.assertFalse(is_soft_break_blob("<p>甲</p><p>乙</p>"))
        self.assertFalse(is_soft_break_blob(""))


class MergedBulletParagraphSplitTest(SimpleTestCase):
    """多个项目符号条目（●■◆▶）被压进单个 <p> 时拆回独立段落。

    背景（「4.2 绝缘材料」实测）：markdown 里单个换行不分段，模型逐行输出的多个
    ● 资信条目（行间无空行）被 pandoc 全并进同一个 <p>，页面与导出塌成一行。
    """

    def test_multi_bullet_paragraph_split(self):
        html = (
            "<p>● 营业执照（统一社会信用代码：91310000607200000X）"
            " ● ISO 9001质量管理体系认证证书（有效期至2027年12月）"
            " ● 产品RoHS环保认证证书</p>"
        )
        out = sanitize_html_chapter_content(html)
        self.assertEqual(out.count("<p>"), 3)
        self.assertTrue(out.startswith("<p>● 营业执照"))

    def test_lead_in_becomes_own_paragraph(self):
        """首个符号前的引导语独立成段。"""
        html = "<p>本节主要认证清单如下：● ISO 9001证书 ● ISO 14001证书</p>"
        out = sanitize_html_chapter_content(html)
        self.assertEqual(out.count("<p>"), 3)
        self.assertIn("<p>本节主要认证清单如下：</p>", out)

    def test_single_bullet_not_split(self):
        """单个符号可能是正常行内强调，不拆。"""
        html = "<p>关键控制点：● 进场验收必须在监理见证下进行并留存记录</p>"
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_bullet_inside_tag_not_split(self):
        """符号只出现在标签属性内部时不算行首符号，不拆。"""
        html = '<p><span data-note="● ●">甲</span></p>'
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_paragraph_with_img_not_split(self):
        html = '<p>● 甲证书 ● 乙证书 <img src="a.png"/></p>'
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_bullet_in_table_cell_not_split(self):
        html = "<table><tr><td><p>● 甲 ● 乙</p></td></tr></table><p>正文段落</p>"
        self.assertEqual(sanitize_html_chapter_content(html), html)

    def test_blob_with_bullets_ends_up_split(self):
        """塌陷段按换行拆时无终止标点的符号行会先被并回，再由符号拆分兜底。"""
        html = "<p>主要资质：\n● ISO 9001证书\n● ISO 14001证书</p>"
        out = sanitize_html_chapter_content(html)
        self.assertEqual(out.count("<p>"), 3)
        self.assertIn("<p>主要资质：</p>", out)
        self.assertIn("<p>● ISO 9001证书</p>", out)
        self.assertIn("<p>● ISO 14001证书</p>", out)

    def test_split_is_idempotent(self):
        html = "<p>● 甲证书 ● 乙证书 ● 丙证书</p>"
        once = sanitize_html_chapter_content(html)
        self.assertEqual(sanitize_html_chapter_content(once), once)


class HasMergedBulletParagraphTest(SimpleTestCase):
    """存量扫描命令 needs_normalize 用的同源判定。"""

    def test_detects_and_rejects(self):
        from zhibiao.Util.html_content_cleaner import has_merged_bullet_paragraph

        self.assertTrue(has_merged_bullet_paragraph("<p>● 甲 ● 乙</p>"))
        self.assertFalse(has_merged_bullet_paragraph("<p>● 甲</p>"))
        self.assertFalse(has_merged_bullet_paragraph("<p>普通段落</p>"))
        self.assertFalse(has_merged_bullet_paragraph("<table><tr><td><p>● 甲 ● 乙</p></td></tr></table>"))
        self.assertFalse(has_merged_bullet_paragraph(""))

