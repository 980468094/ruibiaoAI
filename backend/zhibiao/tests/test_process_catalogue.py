"""
process_catalogue 单元测试

回归点：outline 的 index 必须与落库的 TaskCatalogueSummary.index（位置序号 i+1）一致。
目录编写思路接口（writecatalougedetail）以该序号作为 SSE 事件的 name，
前端 stpeThree 用 `item.name == left[].index` 匹配并回填内容；
若 index 直接沿用 catalog_extract 的返回（可能是 "1.1" 这类子项编号），
匹配恒失败，表现为"后端在写、前端无内容输出"。
"""
from copy import deepcopy
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from zhibiao.models import TaskBid, TaskCatalogueSummary
from zhibiao.views.write_catalogue import process_catalogue, _replace_catalogue_rows


class _TaskInfo:
    def __init__(self, bid_type: int):
        self.bid_type = bid_type


def _analy(name: str, result: str = "1 资格审查资料\n1.1 企业营业执照"):
    return {"analy_name": name, "result": result}


# catalog_extract 的 LLM 回退可能返回子项编号而非一级序号
_LLM_OUTLINE = {
    "outline": [
        {"index": "1.1", "title": "技术规范书逐条响应"},
        {"index": "1.2", "title": "产品性能指标承诺"},
        {"index": "2.1", "title": "变压器本体材质及工艺"},
    ]
}


def _llm_outline() -> dict:
    """process_catalogue 会原地改写 outline 条目，每次返回独立副本避免用例间污染"""
    return deepcopy(_LLM_OUTLINE)


def _patch_catalog_extract():
    """catalog_extract 每节调用一次且返回全新对象，用 side_effect 还原该行为"""
    return patch("zhibiao.views.write_catalogue.catalog_extract",
                 side_effect=lambda *a, **k: _llm_outline())


class TestProcessCatalogueIndex(SimpleTestCase):
    def _indices(self, bid_type: int, content: list) -> list:
        with _patch_catalog_extract():
            result = process_catalogue(_TaskInfo(bid_type), content)
        return [c["index"] for c in result["outline"]]

    def test_tech_bid_renumbered_to_position(self):
        """技术标：index 重编号为 1..n，与落库序号一致"""
        self.assertEqual(self._indices(0, [_analy("技术投标文件格式")]), [1, 2, 3])

    def test_business_bid_renumbered_to_position(self):
        """商务标：index 重编号为 1..n"""
        self.assertEqual(self._indices(1, [_analy("商务投标文件格式")]), [1, 2, 3])

    def test_both_bid_renumbered_across_sections(self):
        """技术+商务：合并后统一重编号，商务在前技术在后"""
        content = [_analy("技术投标文件格式"), _analy("商务投标文件格式")]
        with _patch_catalog_extract():
            result = process_catalogue(_TaskInfo(2), content)
        self.assertEqual([c["index"] for c in result["outline"]], [1, 2, 3, 4, 5, 6])
        self.assertEqual([c["type"] for c in result["outline"]],
                         ["商务标"] * 3 + ["技术标"] * 3)

    def test_empty_content_fails_fast_without_llm_call(self):
        """空解析结果必须在生成前报错，且绝不调用 catalog_extract（空输入会打爆 LLM）"""
        with _patch_catalog_extract() as mock_extract:
            result = process_catalogue(_TaskInfo(0), [])
        mock_extract.assert_not_called()
        self.assertIsInstance(result, str)
        self.assertIn("技术投标文件格式", result)
        self.assertIn("重新解析", result)

    def test_whitespace_result_treated_as_missing(self):
        """解析项存在但结果为空白，等同缺失（历史 bug：空行入库后此处拿到空串）"""
        with _patch_catalog_extract() as mock_extract:
            result = process_catalogue(
                _TaskInfo(0), [_analy("技术投标文件格式", result="  \n ")])
        mock_extract.assert_not_called()
        self.assertIsInstance(result, str)
        self.assertIn("技术投标文件格式", result)

    def test_bid_type2_missing_one_side_names_it(self):
        """技术+商务：缺任一侧都要点名缺失项，不允许只生成半份目录"""
        with _patch_catalog_extract():
            result = process_catalogue(_TaskInfo(2), [_analy("技术投标文件格式")])
        self.assertIsInstance(result, str)
        self.assertIn("商务投标文件格式", result)

    def test_no_matching_analy_name_fails_fast(self):
        """解析项名称对不上（解析从未跑过或被删）时给出可行动的错误"""
        result = process_catalogue(_TaskInfo(1), [_analy("技术投标文件格式")])
        self.assertIsInstance(result, str)
        self.assertIn("商务投标文件格式", result)

    def test_empty_extracted_outline_fails_fast(self):
        """catalog_extract 返回空 outline 也不能清库重建（删光旧目录=静默丢数据）"""
        with patch("zhibiao.views.write_catalogue.catalog_extract",
                   return_value={"outline": []}):
            result = process_catalogue(_TaskInfo(0), [_analy("技术投标文件格式")])
        self.assertIsInstance(result, str)
        self.assertIn("未能从招标文件解析结果中提取到章节目录", result)

    def test_unknown_bid_type_returns_message(self):
        result = process_catalogue(_TaskInfo(9), [])
        self.assertEqual(result, "标书类型9不存在")


def _outline(*titles: str) -> list:
    return [{"index": i, "title": t, "type": "技术标", "ideas": "", "score": "0分"}
            for i, t in enumerate(titles, 1)]


class TestReplaceCatalogueRows(TestCase):
    """幂等：重复生成同一任务时替换而非追加（并发重叠曾导致章节翻倍）"""

    def setUp(self):
        self.task = TaskBid.objects.create(bid_name="测试标书")

    def test_second_run_replaces_instead_of_appending(self):
        _replace_catalogue_rows(self.task, _outline("A", "B"))
        _replace_catalogue_rows(self.task, _outline("C", "D", "E"))

        rows = TaskCatalogueSummary.objects.filter(task=self.task).order_by("index")
        self.assertEqual([r.catalogue_title for r in rows], ["C", "D", "E"])
        self.assertEqual([r.index for r in rows], [1, 2, 3])

    def test_rows_are_scoped_to_the_task(self):
        other = TaskBid.objects.create(bid_name="另一个标书")
        _replace_catalogue_rows(self.task, _outline("A"))
        _replace_catalogue_rows(other, _outline("B", "C"))

        self.assertEqual(
            TaskCatalogueSummary.objects.filter(task=self.task).count(), 1)
        self.assertEqual(
            TaskCatalogueSummary.objects.filter(task=other).count(), 2)

    def test_empty_outline_rejected_without_touching_rows(self):
        """空 outline 直接拒绝执行，已有目录原样保留"""
        _replace_catalogue_rows(self.task, _outline("A"))
        with self.assertRaises(ValueError):
            _replace_catalogue_rows(self.task, [])
        self.assertEqual(
            TaskCatalogueSummary.objects.filter(task=self.task).count(), 1)
