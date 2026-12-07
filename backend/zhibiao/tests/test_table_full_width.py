"""表格宽度撑满版心测试。

pandoc 生成的表格是 tblW=auto + 等宽 tblGrid（总宽固定 7920twips ≈ 13.97cm，
与页面版心无关），Word 打开后还会按内容自适应，导致导出文档里表格比版心窄、
各表宽窄不一。set_table_full_width 需把这些表格统一撑满版心。
"""
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm
from django.test import SimpleTestCase

from zhibiao.Util.export_styles import (
    _TBLPR_TAG_ORDER,
    TWIPS_PER_CM,
    _distribute_column_widths,
    _usable_width_cm,
    set_table_borders,
    set_table_full_width,
)

# pandoc 默认表格网格：5.5 inch = 7920 twips，按列数等分
PANDOC_TABLE_TWIPS = 7920


def _make_doc(left_cm=3, right_cm=3, page_width_cm=21):
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(page_width_cm)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(left_cm)
    section.right_margin = Cm(right_cm)
    return doc


def _add_pandoc_table(doc, rows, cols):
    """建一个近似 pandoc 输出的表格：tblW=auto、等宽网格、无 tcW。"""
    table = doc.add_table(rows=rows, cols=cols)
    tbl = table._element
    grid = tbl.find(qn('w:tblGrid'))
    col_twips = PANDOC_TABLE_TWIPS // cols
    for col in grid.findall(qn('w:gridCol')):
        col.set(qn('w:w'), str(col_twips))
    return table


def _grid_twips(table):
    grid = table._element.find(qn('w:tblGrid'))
    return sum(int(c.get(qn('w:w')) or 0) for c in grid.findall(qn('w:gridCol')))


def _row_tc_twips(table):
    """每行 tcW 之和（含 gridSpan 合并单元格按跨度累加）。"""
    out = []
    for tr in table._element.findall(qn('w:tr')):
        total = 0
        for tc in tr.findall(qn('w:tc')):
            tcPr = tc.find(qn('w:tcPr'))
            tcW = tcPr.find(qn('w:tcW')) if tcPr is not None else None
            total += int(tcW.get(qn('w:w')) or 0)
        out.append(total)
    return out


class TestUsableWidth(SimpleTestCase):
    def test_usable_width_from_section(self):
        doc = _make_doc(left_cm=3, right_cm=3)
        self.assertAlmostEqual(_usable_width_cm(doc), 15.0, places=1)

    def test_usable_width_follows_margins(self):
        doc = _make_doc(left_cm=2, right_cm=2)
        self.assertAlmostEqual(_usable_width_cm(doc), 17.0, places=1)

    def test_usable_width_landscape(self):
        doc = _make_doc(left_cm=3, right_cm=3, page_width_cm=29.7)
        self.assertAlmostEqual(_usable_width_cm(doc), 23.7, places=1)


class TestDistributeColumnWidths(SimpleTestCase):
    def test_keeps_original_ratio(self):
        # 首列窄、次列宽 → 缩放后仍保持 1:3
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 2)
        cols = list(table._element.find(qn('w:tblGrid')).findall(qn('w:gridCol')))
        cols[0].set(qn('w:w'), '1000')
        cols[1].set(qn('w:w'), '3000')
        widths = _distribute_column_widths(cols, 16000)
        self.assertEqual(sum(widths), 16000)
        self.assertAlmostEqual(widths[1] / widths[0], 3.0, delta=0.05)

    def test_zero_grid_falls_back_to_even(self):
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 4)
        cols = list(table._element.find(qn('w:tblGrid')).findall(qn('w:gridCol')))
        for c in cols:
            c.set(qn('w:w'), '0')
        widths = _distribute_column_widths(cols, 8000)
        self.assertEqual(sum(widths), 8000)
        self.assertEqual(len(set(widths)), 1)


class TestSetTableFullWidth(SimpleTestCase):
    def test_expands_pandoc_table_to_full_width(self):
        doc = _make_doc()
        table = _add_pandoc_table(doc, 3, 5)
        self.assertEqual(_grid_twips(table), PANDOC_TABLE_TWIPS)  # 处理前比版心窄

        usable = _usable_width_cm(doc)
        set_table_full_width(table, usable)

        target = int(round(usable * TWIPS_PER_CM))
        self.assertEqual(_grid_twips(table), target)
        for total in _row_tc_twips(table):
            self.assertEqual(total, target)

        tblPr = table._element.tblPr
        tblW = tblPr.find(qn('w:tblW'))
        self.assertEqual(tblW.get(qn('w:type')), 'pct')
        self.assertEqual(tblW.get(qn('w:w')), '5000')
        self.assertEqual(tblPr.find(qn('w:tblLayout')).get(qn('w:type')), 'fixed')
        self.assertFalse(table.autofit)

    def test_grid_span_cell_spans_columns(self):
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 4)
        table.cell(0, 0).merge(table.cell(0, 2))  # 第一行前三列合并

        usable = _usable_width_cm(doc)
        set_table_full_width(table, usable)
        target = int(round(usable * TWIPS_PER_CM))

        merged = table._element.findall(qn('w:tr'))[0].findall(qn('w:tc'))[0]
        tcW = merged.find(qn('w:tcPr')).find(qn('w:tcW'))
        # 合并单元格宽度 = 所跨各列之和，且每行总宽仍等于版心
        self.assertGreater(int(tcW.get(qn('w:w'))), target // 4)
        for total in _row_tc_twips(table):
            self.assertEqual(total, target)

    def test_clears_table_indent(self):
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 3)
        tblPr = table._element.tblPr
        ind = OxmlElement('w:tblInd')
        ind.set(qn('w:type'), 'dxa')
        ind.set(qn('w:w'), '1134')
        tblPr.append(ind)

        set_table_full_width(table, _usable_width_cm(doc))
        ind = table._element.tblPr.find(qn('w:tblInd'))
        self.assertEqual(ind.get(qn('w:w')), '0')

    def test_follows_custom_margins(self):
        doc = _make_doc(left_cm=2.5, right_cm=2.5)
        table = _add_pandoc_table(doc, 2, 4)
        usable = _usable_width_cm(doc)
        set_table_full_width(table, usable)
        self.assertEqual(_grid_twips(table), int(round(usable * TWIPS_PER_CM)))
        self.assertAlmostEqual(_grid_twips(table) / TWIPS_PER_CM, 16.0, places=1)

    def test_no_grid_does_not_raise(self):
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 2)
        table._element.remove(table._element.find(qn('w:tblGrid')))
        set_table_full_width(table, _usable_width_cm(doc))  # 不抛异常即可

    def test_repeated_call_is_idempotent(self):
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 5)
        usable = _usable_width_cm(doc)
        set_table_full_width(table, usable)
        first = _grid_twips(table)
        set_table_full_width(table, usable)
        self.assertEqual(_grid_twips(table), first)

    def test_tblPr_children_in_schema_order(self):
        """set_table_borders 追加边框后 tblPr 可能乱序，重排后需符合 schema 顺序。"""
        doc = _make_doc()
        table = _add_pandoc_table(doc, 2, 3)
        set_table_borders(table)
        set_table_full_width(table, _usable_width_cm(doc))

        rank = {tag: i for i, tag in enumerate(_TBLPR_TAG_ORDER)}
        fallback = len(_TBLPR_TAG_ORDER)
        ranks = []
        for child in table._element.tblPr:
            name = child.tag.split('}')[-1]
            ranks.append(rank.get(f'w:{name}', fallback))
        self.assertEqual(ranks, sorted(ranks))
