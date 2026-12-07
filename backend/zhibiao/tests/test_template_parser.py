# zhibiao/tests/test_template_parser.py
from django.test import SimpleTestCase
from zhibiao.Util.template_parser import parse_template_to_tree


class ParseTemplateToTreeTest(SimpleTestCase):
    MD = (
        "## 投标函致词\n"
        "尊敬的招标人：\n"
        "感谢贵方给予投标机会。\n"
        "\n"
        "### 项目承诺\n"
        "我方承诺按期交付。\n"
        "\n"
        "## 投标报价\n"
        "本工程投标总价为人民币壹仟万元整。"
    )

    def test_structure(self):
        tree = parse_template_to_tree(self.MD, "投标函")
        self.assertEqual(tree['title'], '投标函')
        self.assertEqual(tree['level'], 1)
        self.assertEqual(len(tree['children']), 2)
        self.assertEqual(tree['children'][0]['title'], '投标函致词')
        self.assertEqual(tree['children'][0]['level'], 2)
        self.assertEqual(tree['children'][1]['title'], '投标报价')

    def test_leaf_content(self):
        tree = parse_template_to_tree(self.MD, "投标函")
        self.assertIn('感谢贵方给予投标机会', tree['children'][0]['content'])
        self.assertIn('壹仟万元整', tree['children'][1]['content'])

    def test_nested_level3(self):
        tree = parse_template_to_tree(self.MD, "投标函")
        child = tree['children'][0]
        self.assertEqual(len(child['children']), 1)
        self.assertEqual(child['children'][0]['title'], '项目承诺')
        self.assertEqual(child['children'][0]['level'], 3)

    def test_empty_content(self):
        tree = parse_template_to_tree("", "空模板")
        self.assertEqual(tree['title'], '空模板')
        self.assertEqual(tree['content'], '')
        self.assertEqual(tree['children'], [])

    def test_text_without_heading_goes_to_root(self):
        tree = parse_template_to_tree("仅有一段说明文字", "说明模板")
        self.assertIn('仅有一段说明文字', tree['content'])

    def test_redundant_same_title_heading_merged_into_root(self):
        """内容开头与模板同名的文档标题应并入根节点，不产生两级同名目录"""
        md = "# 法定代表人身份证明\n投标人名称：xx公司\n姓名：张三"
        tree = parse_template_to_tree(md, "法定代表人身份证明")
        self.assertEqual(tree['title'], '法定代表人身份证明')
        self.assertEqual(tree['children'], [])
        self.assertIn('投标人名称：xx公司', tree['content'])
        self.assertIn('姓名：张三', tree['content'])

    def test_redundant_heading_children_promoted(self):
        """同名标题节点下的子标题应提升为根的子节点"""
        md = "# 投标函\n## 致词\n内容A"
        tree = parse_template_to_tree(md, "投标函")
        self.assertEqual(len(tree['children']), 1)
        self.assertEqual(tree['children'][0]['title'], '致词')

    def test_numbered_same_title_heading_merged(self):
        """带编号前缀的同名标题也应视为冗余"""
        md = "## 1、法定代表人身份证明\n正文内容"
        tree = parse_template_to_tree(md, "法定代表人身份证明")
        self.assertEqual(tree['children'], [])
        self.assertIn('正文内容', tree['content'])

    def test_different_headings_kept(self):
        """与模板名不同的标题不受影响，仍作为子节点"""
        md = "# 法定代表人身份证明\n正文\n## 附件清单\n附件内容"
        tree = parse_template_to_tree(md, "法定代表人身份证明")
        self.assertIn('正文', tree['content'])
        self.assertEqual(len(tree['children']), 1)
        self.assertEqual(tree['children'][0]['title'], '附件清单')

    def test_suffix_same_title_heading_merged(self):
        """模板名加常见格式词（如"书"）的文档标题同样视为冗余并入根节点，
        修复真实模板"法定代表人身份证明"内容以"# 法定代表人身份证明书"开头产生两级目录的问题"""
        md = "# 法定代表人身份证明书\n投标人名称：xx公司\n姓名：张三"
        tree = parse_template_to_tree(md, "法定代表人身份证明")
        self.assertEqual(tree['children'], [])
        self.assertIn('投标人名称：xx公司', tree['content'])
        self.assertIn('姓名：张三', tree['content'])

    def test_suffix_title_children_promoted(self):
        """格式词后缀标题下的子标题提升为根的子节点"""
        md = "# 法定代表人身份证明书\n## 附件清单\n附件内容"
        tree = parse_template_to_tree(md, "法定代表人身份证明")
        self.assertEqual(len(tree['children']), 1)
        self.assertEqual(tree['children'][0]['title'], '附件清单')
        self.assertIn('附件内容', tree['children'][0]['content'])

    def test_same_prefix_heading_kept(self):
        """模板名仅是标题前缀但剩余部分不是格式词时，不合并（如"投标函" vs "投标函致词"）"""
        md = "# 投标函致词\n感谢贵方。"
        tree = parse_template_to_tree(md, "投标函")
        self.assertEqual(len(tree['children']), 1)
        self.assertEqual(tree['children'][0]['title'], '投标函致词')
        self.assertIn('感谢贵方。', tree['children'][0]['content'])

    def test_markdown_bold_title_merged(self):
        """带 markdown 加粗标记的冗余标题也应归一化后合并"""
        md = "# **法定代表人身份证明**\n正文内容"
        tree = parse_template_to_tree(md, "法定代表人身份证明")
        self.assertEqual(tree['children'], [])
        self.assertIn('正文内容', tree['content'])
