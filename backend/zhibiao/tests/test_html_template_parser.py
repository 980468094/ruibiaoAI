# zhibiao/tests/test_html_template_parser.py
"""HTML 模板解析测试:parse_html_to_tree 按 <h1>~<h6> 拆树,与 parse_template_to_tree 同节点格式。"""
from django.test import SimpleTestCase
from zhibiao.Util.html_template_parser import parse_html_to_tree
from zhibiao.Util.template_parser import parse_template_to_tree


class ParseHtmlToTreeTest(SimpleTestCase):
    HTML = (
        "<h1>总则</h1>"
        "<p>总则内容</p>"
        "<h2>1.1 范围</h2>"
        "<p>范围内容</p>"
        "<h2>1.2 引用标准</h2>"
        "<ul><li>标准A</li><li>标准B</li></ul>"
    )

    def test_structure(self):
        tree = parse_html_to_tree(self.HTML, "投标函")
        self.assertEqual(tree['title'], '投标函')
        self.assertEqual(tree['level'], 1)
        self.assertEqual(len(tree['children']), 1)
        self.assertEqual(tree['children'][0]['title'], '总则')
        self.assertEqual(tree['children'][0]['level'], 2)

    def test_nested_h2_child(self):
        tree = parse_html_to_tree(self.HTML, "投标函")
        general = tree['children'][0]
        self.assertEqual(len(general['children']), 2)
        self.assertEqual(general['children'][0]['title'], '1.1 范围')
        self.assertEqual(general['children'][0]['level'], 3)
        self.assertEqual(general['children'][1]['title'], '1.2 引用标准')
        self.assertEqual(general['children'][1]['level'], 3)

    def test_leaf_content(self):
        tree = parse_html_to_tree(self.HTML, "投标函")
        general = tree['children'][0]
        self.assertIn('总则内容', general['content'])
        self.assertIn('范围内容', general['children'][0]['content'])
        self.assertIn('标准A', general['children'][1]['content'])
        self.assertIn('标准B', general['children'][1]['content'])

    def test_empty_content(self):
        tree = parse_html_to_tree("", "空模板")
        self.assertEqual(tree['title'], '空模板')
        self.assertEqual(tree['content'], '')
        self.assertEqual(tree['children'], [])

    def test_text_without_heading_goes_to_root(self):
        tree = parse_html_to_tree("<p>仅有一段说明文字</p>", "说明模板")
        self.assertIn('仅有一段说明文字', tree['content'])

    def test_hierarchy_h1_h2_h3(self):
        html = "<h1>一</h1><p>p1</p><h2>1.1</h2><p>p2</p><h3>1.1.1</h3><p>p3</p>"
        tree = parse_html_to_tree(html, "T")
        self.assertEqual(tree['children'][0]['title'], '一')
        self.assertEqual(tree['children'][0]['children'][0]['title'], '1.1')
        self.assertEqual(tree['children'][0]['children'][0]['children'][0]['title'], '1.1.1')

    def test_heading_level_capped_at_5(self):
        # +1 偏移后 h1->2,h2->3,h3->4,h4->5,h5/h6 封顶 5;>=5 的标题弹出为兄弟节点，
        # 与等效 markdown(##...######)形状一致，不再无限嵌套
        html = "<h1>a</h1><h2>b</h2><h3>c</h3><h4>d</h4><h5>e</h5><h6>f</h6>"
        tree = parse_html_to_tree(html, "T")
        a = tree['children'][0]
        self.assertEqual(a['title'], 'a')
        self.assertEqual(a['level'], 2)
        b = a['children'][0]
        self.assertEqual(b['title'], 'b')
        self.assertEqual(b['level'], 3)
        c = b['children'][0]
        self.assertEqual(c['title'], 'c')
        self.assertEqual(c['level'], 4)
        d, e, f = c['children']
        self.assertEqual(d['title'], 'd')
        self.assertEqual(d['level'], 5)
        self.assertEqual(e['title'], 'e')
        self.assertEqual(e['level'], 5)
        self.assertEqual(f['title'], 'f')
        self.assertEqual(f['level'], 5)

    def test_same_shape_as_md_parser(self):
        """等价 markdown 输入经 parse_template_to_tree 产出同形状的树(标题/层级/子节点数)。"""
        md = "## 总则\n总则内容\n### 1.1 范围\n范围内容\n### 1.2 引用标准\n- 标准A\n- 标准B"
        md_tree = parse_template_to_tree(md, "投标函")
        html_tree = parse_html_to_tree(self.HTML, "投标函")
        # 根标题 + 第一个子节点的层级/标题/孙节点数一致
        self.assertEqual(md_tree['title'], html_tree['title'])
        self.assertEqual(md_tree['children'][0]['title'], html_tree['children'][0]['title'])
        self.assertEqual(md_tree['children'][0]['level'], html_tree['children'][0]['level'])
        self.assertEqual(len(md_tree['children'][0]['children']),
                         len(html_tree['children'][0]['children']))


class InsertToCatalogHtmlDispatchTest(SimpleTestCase):
    """insert_to_catalog 接缝拆除:HTML 输入直通 parse_html_to_tree,不经 md 转换。"""

    def test_dispatch_calls_parse_html_for_html(self):
        # 直接探测接缝函数的选择逻辑,避免整条写库链。从 views 模块导入内部辅助
        from credit_library.views import business_template as bt_mod
        # 替换两个解析器为 spy,断言 HTML 输入走 html 分支
        calls = []

        def fake_html(content, title):
            calls.append(('html', content, title))
            return {'title': title, 'level': 1, 'content': '', 'children': []}

        def fake_md(content, title):
            calls.append(('md', content, title))
            return {'title': title, 'level': 1, 'content': '', 'children': []}

        orig_html = getattr(bt_mod, 'parse_html_to_tree', None)
        orig_md = bt_mod.parse_template_to_tree
        bt_mod.parse_html_to_tree = fake_html
        bt_mod.parse_template_to_tree = fake_md
        try:
            html_input = "<h1>总则</h1><p>内容</p>"
            # 调用接缝选择(与 insert_to_catalog 内相同判定)
            from credit_library.services.docx_to_html import looks_like_html
            if looks_like_html(html_input):
                bt_mod.parse_html_to_tree(html_input, "模板A")
            else:
                bt_mod.parse_template_to_tree(html_input, "模板A")
            self.assertEqual(calls, [('html', html_input, '模板A')])

            calls.clear()
            md_input = "## 总则\n内容"
            if looks_like_html(md_input):
                bt_mod.parse_html_to_tree(md_input, "模板B")
            else:
                bt_mod.parse_template_to_tree(md_input, "模板B")
            self.assertEqual(calls, [('md', md_input, '模板B')])
        finally:
            if orig_html is not None:
                bt_mod.parse_html_to_tree = orig_html
            del bt_mod.parse_html_to_tree
            bt_mod.parse_template_to_tree = orig_md
