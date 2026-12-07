"""胶连 Markdown 表格修复器单元测试。

用例直接取自线上坏节点（task_cataloguefull 6668/6658/6662/4742）的真实损坏形态：
模型把表名+表头挤一行、分隔行+全部数据行挤一行，pandoc gfm 无法识别，
整表退化为带竖线的普通段落。修复后必须能被 pandoc 转成 <table>。
"""
from django.test import SimpleTestCase

from credit_library.services.docx_to_html import markdown_to_html, repair_markdown_tables


class RepairGluedTableTest(SimpleTestCase):
    def test_two_line_form_node6668(self):
        """表名+表头一行、分隔行+全部数据行一行（node 6668 实测形态）。"""
        md = (
            "表：基础方案技术经济比选表 | 比选维度 | 天然地基（独立基础） | 筏形基础 | 桩基础（PHC管桩） |\n"
            "|---------|------------------|----------|----------------| | 适用建筑 | 体育馆、饭堂 | "
            "地下停车场 | 教学综合楼 | | 造价 | 低 | 中 | 较高 |"
        )
        out = repair_markdown_tables(md)
        # 表名独立成行且与表格之间有空行
        self.assertIn("表：基础方案技术经济比选表\n\n| 比选维度 |", out)
        # 分隔行独占一行
        self.assertIn("\n| --- | --- | --- | --- |\n", out)
        # 数据行逐行拆开
        self.assertIn("| 适用建筑 | 体育馆、饭堂 | 地下停车场 | 教学综合楼 |\n", out)
        self.assertIn("| 造价 | 低 | 中 | 较高 |", out)
        self.assertNotIn(" | | ", out)
        # 修复后 pandoc 能转成真表格
        html = markdown_to_html(out)
        self.assertIn("<table>", html)
        self.assertEqual(html.count("<tr>"), 3)  # 表头 + 2 数据行

    def test_one_line_form_node6658(self):
        """孤儿竖线、表头缺行尾 |、末行缺行尾 |（node 6658 实测形态）。"""
        md = (
            "表：项目主要技术经济指标一览表 | 序号 | 指标名称 | 单位 | 数值 | 备注 | "
            "|---|---|---|---|---| | 1 | 总用地面积 | ㎡ | 25670 | 以规划要点为准 | "
            "| 2 | 容积率 | — | ≤1.5 | 上限控制 | | 3 | 绿地率 | % | ≥25 | 下限控制 |"
        )
        out = repair_markdown_tables(md)
        self.assertIn("表：项目主要技术经济指标一览表\n\n", out)
        self.assertIn("| 序号 | 指标名称 | 单位 | 数值 | 备注 |\n", out)
        self.assertIn("| 1 | 总用地面积 | ㎡ | 25670 | 以规划要点为准 |\n", out)
        # em-dash 单元格不被当成分隔行
        self.assertIn("| 2 | 容积率 | — | ≤1.5 | 上限控制 |\n", out)
        html = markdown_to_html(out)
        self.assertIn("<table>", html)
        self.assertEqual(html.count("<tr>"), 4)

    def test_colon_delim_form_node4742(self):
        """分隔行含纯冒号列 ::（node 4742 实测形态），无表名行。"""
        md = (
            "| 响应等级 | 故障描述 | 电话响应时间 | 现场到达时间 | "
            "|:---:|---|:---:|::| | 一级（紧急） | 严重故障 | 15分钟内 | 1小时内 | "
            "| 二级（重大） | 主要功能异常 | 30分钟内 | 2小时内 |"
        )
        out = repair_markdown_tables(md)
        self.assertIn("| 响应等级 | 故障描述 | 电话响应时间 | 现场到达时间 |\n", out)
        # 对齐冒号保留、:: 视作居中
        self.assertIn("| :---: | --- | :---: | :---: |\n", out)
        html = markdown_to_html(out)
        self.assertIn("<table>", html)
        self.assertEqual(html.count("<tr>"), 3)

    def test_caption_without_blank_line_gets_one(self):
        """表名与表格之间缺空行（即使各行独立）也必须补上，否则 pandoc 不认。"""
        md = "表：对比表\n| 维度 | 方案A |\n|---|---|\n| 造价 | 低 |"
        out = repair_markdown_tables(md)
        self.assertEqual(out, "表：对比表\n\n| 维度 | 方案A |\n| --- | --- |\n| 造价 | 低 |")
        self.assertIn("<table>", markdown_to_html(out))

    def test_well_formed_table_untouched(self):
        """本就合法的表格语义不变（仅允许空格规范化），且修复幂等。"""
        md = "上文段落。\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n下文段落。"
        out = repair_markdown_tables(md)
        self.assertEqual(markdown_to_html(out), markdown_to_html(md))
        self.assertEqual(repair_markdown_tables(out), out)  # 幂等

    def test_trailing_paragraph_glued_to_last_row(self):
        """表尾胶连的段落文字拆出独立成行，不被吞进最后一个单元格。"""
        md = "| A | B |\n|---|---| | 1 | 2 | 经综合比选采用方案A。"
        out = repair_markdown_tables(md)
        self.assertIn("| 1 | 2 |\n经综合比选采用方案A。", out)
        html = markdown_to_html(out)
        self.assertIn("<table>", html)
        self.assertIn("经综合比选采用方案A。", html.split("</table>")[1])

    def test_prose_with_pipes_untouched(self):
        """正文里偶发的竖线（非表格）原样保留。"""
        md = "参数格式为 A|B|C，请按顺序填写。"
        self.assertEqual(repair_markdown_tables(md), md)

    def test_fenced_code_block_untouched(self):
        """代码块里的表格语法原样保留。"""
        md = "```markdown\n| A | B |\n|---|---|\n```\n正文"
        self.assertEqual(repair_markdown_tables(md), md)

    def test_unparseable_returns_original(self):
        """表头列数与分隔行对不上等解析不了的情况，原样返回（fail-safe）。"""
        md = "| 只有一列 |\n|---|---|\n| a | b |"
        self.assertEqual(repair_markdown_tables(md), md)

    def test_no_table_fast_path(self):
        self.assertEqual(repair_markdown_tables(""), "")
        self.assertEqual(repair_markdown_tables("普通段落，没有竖线。"), "普通段落，没有竖线。")
