"""
catalogue_normalize 单元测试

测试目录格式确定性规范化：
- normalize_catalogue: 编号清理、注释剥离、markdown 前缀容错、中文编号转阿拉伯、
  「（一）」式括号编号按上下文挂为子级（task 204 层级压平修复）
- has_numbering_regression: 顶层编号回跳检测（解析链路重生成兜底的判据）
- extract_first_level_outline: 确定性提取一级目录、自由文本返回 None
"""
from django.test import SimpleTestCase

from zhibiao.Util.catalogue_normalize import (
    normalize_catalogue,
    has_numbering_regression,
    extract_first_level_outline,
    extract_chapter_catalog,
)


class TestNormalizeCatalogue(SimpleTestCase):
    def test_clean_list_unchanged(self):
        text = "1 资格审查资料\n1.1 企业营业执照\n1.2 法定代表人身份证明\n2 报价文件\n2.1 投标函"
        self.assertEqual(normalize_catalogue(text), text)

    def test_strip_annotations(self):
        text = (
            "1.1 企业营业执照（强制性提供）\n"
            "1.2 法定代表人身份证明【原件扫描】\n"
            "2 报价文件（含分项报价）"
        )
        out = normalize_catalogue(text)
        self.assertNotIn("（强制性提供）", out)
        self.assertNotIn("【原件扫描】", out)
        self.assertNotIn("（含分项报价）", out)
        self.assertIn("1.1 企业营业执照", out)
        self.assertIn("1.2 法定代表人身份证明", out)
        self.assertIn("2 报价文件", out)

    def test_markdown_prefix(self):
        out = normalize_catalogue("### 1 资格审查资料\n## 1.1 企业营业执照")
        self.assertEqual(out, "1 资格审查资料\n1.1 企业营业执照")

    def test_chinese_numbering(self):
        """「一、」一级 +「（一）」子级：括号编号必须挂为子级，不能拍平成平级。

        task 204 实例：模型镜像招标文件「一、（一）」风格输出，旧逻辑把两者都转成
        平级阿拉伯数字，18 个二级子项全部变成一级章节。
        """
        out = normalize_catalogue("一、资格审查资料\n（一）企业营业执照\n二、报价文件")
        self.assertEqual(out, "1 资格审查资料\n1.1 企业营业执照\n2 报价文件")

    def test_chinese_numbering_ten(self):
        out = normalize_catalogue("十一、其他要求\n二十三、附件")
        self.assertEqual(out, "11 其他要求\n23 附件")

    def test_numbering_with_separator(self):
        out = normalize_catalogue("1、资格审查资料\n1.1、企业营业执照")
        self.assertEqual(out, "1 资格审查资料\n1.1 企业营业执照")

    def test_unparseable_returns_original(self):
        text = "这是一段普通描述文字，没有任何编号目录。"
        self.assertEqual(normalize_catalogue(text), text)

    def test_empty(self):
        self.assertEqual(normalize_catalogue(""), "")
        self.assertIsNone(normalize_catalogue(None))

    def test_drops_prose_lines(self):
        text = "以下为商务标目录：\n1 资格审查资料\n1.1 企业营业执照"
        out = normalize_catalogue(text)
        self.assertNotIn("以下为商务标目录", out)
        self.assertIn("1 资格审查资料", out)
        self.assertIn("1.1 企业营业执照", out)

    def test_markdown_bold_heading(self):
        """模型常把一级标题写成 **1. 项目概况**，不能被静默丢弃"""
        text = "**1. 项目概况**\n1.1 编制依据\n**2. 设计方案**\n2.1 技术特点"
        out = normalize_catalogue(text)
        self.assertEqual(out, "1 项目概况\n1.1 编制依据\n2 设计方案\n2.1 技术特点")

    def test_markdown_bold_with_hash_prefix(self):
        text = "### **1、封面**\n1.1 营业执照"
        self.assertEqual(normalize_catalogue(text), "1 封面\n1.1 营业执照")

    def test_markdown_bold_chinese_numbering(self):
        text = "**一、资格审查资料**\n1.1 企业营业执照"
        self.assertEqual(normalize_catalogue(text), "1 资格审查资料\n1.1 企业营业执照")

    def test_chapter_style_numbering(self):
        """「第一章 xxx」式一级标题必须转成「1 xxx」，不能被静默丢弃。

        模型偶发用「第X章」编号（如 task 177 输出六个第一章～第六章，
        全部落入无法识别分支被丢弃，目录只剩 1.1~6.5 子项）。
        """
        out = normalize_catalogue(
            "第一章 变压器技术参数与性能\n1.1 额定参数与电气性能\n"
            "第二章 供货与运输方案\n2.1 包装与防护措施"
        )
        self.assertEqual(out, "1 变压器技术参数与性能\n1.1 额定参数与电气性能\n"
                              "2 供货与运输方案\n2.1 包装与防护措施")

    def test_chapter_style_with_chinese_ten(self):
        out = normalize_catalogue("第十一章 其他要求\n第十二章 附件")
        self.assertEqual(out, "11 其他要求\n12 附件")

    def test_chapter_style_with_arabic_numeral(self):
        """「第1章」式（第字+阿拉伯数字）同样要收编（task 178 实例）"""
        out = normalize_catalogue("第1章 项目概述与编制说明\n第2章 变压器选型设计\n2.1 选型原则")
        self.assertEqual(out, "1 项目概述与编制说明\n2 变压器选型设计\n2.1 选型原则")

    def test_clause_style_not_chapter(self):
        """「第一条」是合同条款行，不是章节，绝不转编号（防止条款正文混进目录）。"""
        text = "第一条 甲方应按约定支付价款\n第二条 乙方负责运输"
        self.assertEqual(normalize_catalogue(text), text)

    def test_chapter_mixed_with_arabic(self):
        """第一章 + 阿拉伯子项混合目录不再丢行"""
        text = "第一章 总则\n1.1 编制依据\n第二章 技术方案\n2.1 施工工艺"
        out = normalize_catalogue(text)
        self.assertEqual(out, "1 总则\n1.1 编制依据\n2 技术方案\n2.1 施工工艺")


class TestChineseSubLevelHierarchy(SimpleTestCase):
    """「（一）」式括号编号按上下文挂为子级（task 204 层级压平修复）"""

    def test_full_chinese_hierarchy(self):
        """task 204 实际形态：一、+（一）（二）+ 二、+（一）（二）"""
        raw = (
            "一、项目理解与设计说明\n"
            "（一）项目概况与设计范围\n"
            "（二）设计依据与主要技术经济指标\n"
            "二、规划设计方案\n"
            "（一）总平面布置与交通组织\n"
            "（二）场地竖向与管线综合"
        )
        out = normalize_catalogue(raw)
        self.assertEqual(
            out,
            "1 项目理解与设计说明\n"
            "1.1 项目概况与设计范围\n"
            "1.2 设计依据与主要技术经济指标\n"
            "2 规划设计方案\n"
            "2.1 总平面布置与交通组织\n"
            "2.2 场地竖向与管线综合",
        )

    def test_chinese_sub_under_arabic_top(self):
        """阿拉伯一级 + 中文括号子级混排"""
        out = normalize_catalogue("1 设计说明\n（一）项目概况\n（二）设计依据\n2 规划方案\n（一）总平面")
        self.assertEqual(out, "1 设计说明\n1.1 项目概况\n1.2 设计依据\n2 规划方案\n2.1 总平面")

    def test_chinese_sub_under_dotted_parent(self):
        """括号子级挂在最近一个编号行下（含点位的 x.y 行）"""
        out = normalize_catalogue("1 设计说明\n1.1 项目概况\n（一）建设地点\n（二）建设规模")
        self.assertEqual(out, "1 设计说明\n1.1 项目概况\n1.1.1 建设地点\n1.1.2 建设规模")

    def test_chapter_style_with_paren_sub(self):
        out = normalize_catalogue("第一章 总则\n（一）编制依据\n第二章 技术方案\n（一）施工工艺")
        self.assertEqual(out, "1 总则\n1.1 编制依据\n2 技术方案\n2.1 施工工艺")

    def test_markdown_prefix_paren_sub(self):
        out = normalize_catalogue("### 一、资格审查资料\n## （一）企业营业执照")
        self.assertEqual(out, "1 资格审查资料\n1.1 企业营业执照")

    def test_no_anchor_falls_back_flat(self):
        """目录以（一）起头（无父级锚点）：退化为平级数字，由回跳检测兜底"""
        out = normalize_catalogue("（一）企业营业执照\n一、资格审查资料")
        self.assertEqual(out, "1 企业营业执照\n1 资格审查资料")

    def test_converted_chinese_keeps_first_level_extractable(self):
        """转换后的一级/子级必须能被下游两个确定性消费端正确消费"""
        text = normalize_catalogue("一、资格审查资料\n（一）企业营业执照\n（二）授权委托书\n二、报价文件")
        outline = extract_first_level_outline(text)
        self.assertEqual([o["index"] for o in outline], ["1", "2"])
        self.assertEqual(outline[0]["title"], "资格审查资料")
        sliced = extract_chapter_catalog(text, "资格审查资料")
        self.assertEqual(sliced, "1 资格审查资料\n1.1 企业营业执照\n1.2 授权委托书")


class TestHasNumberingRegression(SimpleTestCase):
    def test_flat_restart_is_regression(self):
        """每章内部从 1 重新编号（task 204 的另一种可能形态）"""
        text = "1 项目理解与设计说明\n1 项目概况与设计范围\n2 设计依据\n2 规划设计方案\n1 总平面布置"
        self.assertTrue(has_numbering_regression(text))

    def test_normal_hierarchy_passes(self):
        text = "1 资格审查资料\n1.1 企业营业执照\n1.2 授权委托书\n2 报价文件\n2.1 投标函\n3 技术方案"
        self.assertFalse(has_numbering_regression(text))

    def test_single_chapter_passes(self):
        self.assertFalse(has_numbering_regression("1 项目概况\n1.1 编制依据"))

    def test_sub_only_text_passes(self):
        """只有子级行（1.1/1.2…）没有顶层行：无可判定，放行"""
        self.assertFalse(has_numbering_regression("1.1 企业营业执照\n1.2 授权委托书"))

    def test_empty_passes(self):
        self.assertFalse(has_numbering_regression(""))
        self.assertFalse(has_numbering_regression(None))

    def test_prose_lines_ignored(self):
        """非编号行（如缺料标记）不参与判定"""
        text = "【技术规范缺失：仅供参考】\n1 项目概况\n1.1 编制依据\n2 设计方案"
        self.assertFalse(has_numbering_regression(text))


class TestExtractFirstLevelOutline(SimpleTestCase):
    def test_only_first_level(self):
        text = "1 资格审查资料\n1.1 企业营业执照\n1.2 法定代表人身份证明\n2 报价文件\n2.1 投标函"
        outline = extract_first_level_outline(text)
        self.assertIsNotNone(outline)
        self.assertEqual([o["index"] for o in outline], ["1", "2"])
        self.assertEqual(outline[0]["title"], "资格审查资料")
        self.assertEqual(outline[1]["title"], "报价文件")

    def test_with_annotations(self):
        text = "1 资格审查资料（强制性提供）\n1.1 企业营业执照\n2 报价文件"
        outline = extract_first_level_outline(text)
        self.assertIsNotNone(outline)
        self.assertEqual(outline[0]["title"], "资格审查资料")

    def test_bold_headings_yield_first_level(self):
        """加粗一级标题也要能提取出一级目录（否则整份目录退化成 x.y 子项）"""
        text = "**1. 项目概况**\n1.1 编制依据\n**2. 设计方案**\n2.1 技术特点"
        outline = extract_first_level_outline(text)
        self.assertIsNotNone(outline)
        self.assertEqual([o["index"] for o in outline], ["1", "2"])
        self.assertEqual(outline[0]["title"], "项目概况")

    def test_free_text_returns_none(self):
        self.assertIsNone(extract_first_level_outline("普通描述，没有目录"))

    def test_empty_returns_none(self):
        self.assertIsNone(extract_first_level_outline(""))
        self.assertIsNone(extract_first_level_outline(None))


class TestExtractChapterCatalog(SimpleTestCase):
    FORMAT = (
        "1 资格审查资料\n"
        "1.1 企业营业执照\n"
        "1.2 法定代表人身份证明\n"
        "2 报价文件\n"
        "2.1 投标函\n"
        "2.2 分项报价表\n"
        "3 技术方案\n"
        "3.1 施工组织设计\n"
        "3.1.1 施工部署\n"
    )

    def test_match_and_slice(self):
        out = extract_chapter_catalog(self.FORMAT, "报价文件")
        self.assertEqual(out, "2 报价文件\n2.1 投标函\n2.2 分项报价表")

    def test_preserve_levels(self):
        out = extract_chapter_catalog(self.FORMAT, "技术方案")
        self.assertIn("3 技术方案", out)
        self.assertIn("3.1 施工组织设计", out)
        self.assertIn("3.1.1 施工部署", out)

    def test_first_chapter(self):
        out = extract_chapter_catalog(self.FORMAT, "资格审查资料")
        self.assertEqual(out, "1 资格审查资料\n1.1 企业营业执照\n1.2 法定代表人身份证明")

    def test_not_found_returns_empty(self):
        self.assertEqual(extract_chapter_catalog(self.FORMAT, "不存在的章节"), "")

    def test_empty_input(self):
        self.assertEqual(extract_chapter_catalog("", "章节"), "")
        self.assertEqual(extract_chapter_catalog(None, "章节"), "")


class TestNoticeLineOrderingInvariant(SimpleTestCase):
    """锁住「缺料标记必须拼接在 normalize_catalogue 之后」这一顺序不变量。

    tech_spec_probe 的缺料标记是非编号行，会被 normalize_catalogue 丢弃，因此
    copilot_analyzer 必须在 normalize 之后再拼接。谁把顺序调反过来（或让模型自己
    在输出里写标记），这批用例就会失败。
    """

    NOTICE = (
        "【技术规范缺失：招标文件正文的「第五章 货物需求及技术规范」等章节仅为附件指引，"
        "未包含技术规格/技术参数等实质内容；下方目录为通用框架，仅供参考】"
    )
    CATALOGUE = "1 项目概况\n1.1 编制依据\n2 设计方案\n2.1 技术特点"

    def test_normalize_drops_notice_line(self):
        """标记行会被规范化丢弃——这正是它必须在 normalize 之后拼接的原因"""
        out = normalize_catalogue(self.NOTICE + "\n\n" + self.CATALOGUE)
        self.assertNotIn("缺失", out)
        self.assertIn("1 项目概况", out)

    def test_extract_first_level_outline_ignores_notice_prefix(self):
        outline = extract_first_level_outline(self.NOTICE + "\n\n" + self.CATALOGUE)
        self.assertIsNotNone(outline)
        self.assertEqual([o["index"] for o in outline], ["1", "2"])
        for item in outline:
            self.assertNotIn("缺失", item["title"])

    def test_extract_chapter_catalog_never_includes_notice(self):
        text = self.NOTICE + "\n\n" + TestExtractChapterCatalog.FORMAT
        self.assertEqual(
            extract_chapter_catalog(text, "报价文件"),
            "2 报价文件\n2.1 投标函\n2.2 分项报价表",
        )
        self.assertNotIn("缺失", extract_chapter_catalog(text, "资格审查资料"))
        self.assertNotIn("缺失", extract_chapter_catalog(text, "技术方案"))
