"""
字数分配单元测试

字数分配已改为**纯结构**（spec §4.4）：章节预算只跟叶子数走，
不再看「撰写思路」文本长度（旧的思路加权函数已随本任务删除）。

- allocate_by_structure: 按叶子数占比切预算，单叶目标 = chapter_words // L
- _collect_leaves: 收集章节树叶子
"""
from django.test import SimpleTestCase

from zhibiao.services.word_budget import allocate_by_structure
from zhibiao.views.write_full_catalogue import WriteCatalogueFullJson
from zhibiao.views.write_full_content import WriteContent

_inst = WriteCatalogueFullJson()


class TestMarkerCompat(SimpleTestCase):
    RESULTS = (
        "8 资格及业绩证明文件\n"
        "8.1 营业执照 [写作要点：直接放营业执照扫描件图片，不展开论述]\n"
        "8.2 认证证书 [写作要点：直接放认证证书图片]"
    )

    def test_extract_leaf_ideas_chapter_level(self):
        # 章节即叶子：整章一条要点时也能提取（正文编写按章节叶子取思路）
        results = "8 资格及业绩证明文件 [写作要点：直接放营业执照扫描件图片，不展开论述]"
        leaf = WriteContent._extract_leaf_ideas(results, "资格及业绩证明文件")
        self.assertIn("写作要点", leaf)
        self.assertIn("直接放营业执照扫描件图片", leaf)

    def test_extract_leaf_ideas_new_marker(self):
        leaf = WriteContent._extract_leaf_ideas(self.RESULTS, "营业执照")
        self.assertIn("写作要点", leaf)
        self.assertIn("直接放营业执照扫描件图片", leaf)


class TestCollectLeaves(SimpleTestCase):
    def test_single_leaf(self):
        node = {"title": "a", "children": []}
        self.assertEqual(_inst._collect_leaves(node), ["a"])

    def test_nested(self):
        node = {
            "title": "root",
            "children": [
                {"title": "l1", "children": []},
                {"title": "l2", "children": [{"title": "l2.1", "children": []}]},
            ],
        }
        self.assertEqual(_inst._collect_leaves(node), ["l1", "l2.1"])


class TestStructuralAllocation(SimpleTestCase):
    """分配改为纯结构：只看叶子数（spec §4.4）。"""

    def test_chapter_budget_tracks_leaf_count(self):
        alloc = allocate_by_structure(19440, {"1": 3, "2": 3})
        self.assertEqual(alloc["1"]["chapter_words"], 9720)
        self.assertEqual(alloc["2"]["chapter_words"], 9720)

    def test_all_leaves_get_same_target(self):
        alloc = allocate_by_structure(19440, {"1": 3, "2": 1})
        self.assertEqual(alloc["1"]["leaf_words"], alloc["2"]["leaf_words"])

    def test_no_dependency_on_idea_text(self):
        # 同样的结构必须得到同样的分配，与撰写思路无关
        a = allocate_by_structure(12000, {"1": 2})
        b = allocate_by_structure(12000, {"1": 2})
        self.assertEqual(a, b)
