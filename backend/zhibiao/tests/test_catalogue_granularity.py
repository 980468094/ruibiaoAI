"""目录粒度校验（spec §4.3.3 / AC3）。"""
import json
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TransactionTestCase

from zhibiao.models import TaskBid, TaskCatalogueFull, TaskCatalogueStr, TaskCatalogueSummary
from zhibiao.services.word_budget import allocate_by_structure
from zhibiao.views.write_full_catalogue import WriteCatalogueFullJson

_inst = WriteCatalogueFullJson()


class TestGranularityCheck(SimpleTestCase):
    def test_within_range_passes(self):
        ok, ratio = _inst._check_granularity(actual_leaves=3, target=3)
        self.assertTrue(ok)
        self.assertAlmostEqual(ratio, 1.0)

    def test_lower_bound_passes(self):
        ok, ratio = _inst._check_granularity(actual_leaves=2, target=4)
        self.assertTrue(ok)   # 2/4 = 0.5，闭区间通过
        self.assertAlmostEqual(ratio, 0.5)

    def test_upper_bound_passes(self):
        ok, _ = _inst._check_granularity(actual_leaves=8, target=4)
        self.assertTrue(ok)   # 8/4 = 2.0，闭区间通过

    def test_too_few_fails(self):
        ok, ratio = _inst._check_granularity(actual_leaves=1, target=4)
        self.assertFalse(ok)
        self.assertLess(ratio, 0.5)

    def test_too_many_fails(self):
        ok, _ = _inst._check_granularity(actual_leaves=20, target=4)
        self.assertFalse(ok)

    def test_target_zero_passes(self):
        # 无法判定时放行，不要卡住流程
        ok, ratio = _inst._check_granularity(actual_leaves=5, target=0)
        self.assertTrue(ok)
        self.assertEqual(ratio, 0.0)


class TestRegeneratePrompt(SimpleTestCase):
    def test_prompt_carries_hard_instruction(self):
        prompt = _inst._build_regenerate_prompt(
            chapter_title="施工方案", chapter_words=6000, target=4)
        self.assertIn("施工方案", prompt)
        self.assertIn("6000", prompt)
        self.assertIn("4", prompt)
        self.assertIn("1600", prompt)   # TARGET_LEAF_WORDS
        self.assertIn("二级", prompt)

    def test_over_threshold_keeps_three_level_structure(self):
        # target=8（单章预算 >8000 字）时必须要求三级结构，
        # 否则粒度校验会把解析阶段生成的三级目录压平回两级
        prompt = _inst._build_regenerate_prompt(
            chapter_title="施工方案", chapter_words=12800, target=8)
        self.assertIn("三级", prompt)
        self.assertIn("分组", prompt)
        self.assertNotIn("重新生成二级子项清单", prompt)


class _Cata:
    """最小可用的章节替身（重生成只会读 catalogue_title，失败路径下写不回）。"""
    def __init__(self, title='施工方案', content='1 施工方案\n1.1 原有子项'):
        self.catalogue_title = title
        self.catalogue_content = content


class TestTryRegenerateFallback(SimpleTestCase):
    """重生成失败时必须**保持原目录不变**并返回 False，让流程继续。"""

    def _item(self):
        return {
            'cata_detail': _Cata(),
            'parsed_json': {'title': '施工方案', 'level': 1, 'children': [
                {'title': '原有子项', 'level': 2, 'children': []}]},
            'leaf_titles': ['原有子项'],
            'is_business': False,
            'error': None,
        }

    def test_no_md_path_returns_false_and_leaves_item_untouched(self):
        """无 md_file_path 是真实代码路径（不需要 mock）：直接放弃，不动原目录。"""
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='')

        changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=4)

        self.assertFalse(changed)
        self.assertEqual(item['leaf_titles'], ['原有子项'])
        self.assertEqual(item['cata_detail'].catalogue_content, '1 施工方案\n1.1 原有子项')

    def test_garbage_regeneration_returns_false_and_leaves_item_untouched(self):
        """重生成返回无法解析的内容 → 保持原目录，返回 False。"""
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value='%%% 不是目录 %%%'):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=4)

        self.assertFalse(changed)
        # 关键断言：失败后原树原封不动（若实现中途改写了 item 就会挂）
        self.assertEqual(item['leaf_titles'], ['原有子项'])
        self.assertEqual(item['parsed_json']['children'][0]['title'], '原有子项')

    def test_successful_regeneration_updates_item(self):
        """重生成返回合法目录 → 更新 item 并返回 True。"""
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')
        regenerated = "1 施工方案\n1.1 子项一\n1.2 子项二"

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value=regenerated):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=2)

        self.assertTrue(changed)
        self.assertEqual(item['leaf_titles'], ['子项一', '子项二'])
        self.assertEqual(item['cata_detail'].catalogue_content, regenerated)


def _events(gen):
    """把 SSE 生成器按事件名 → data(JSON 或原文) 整理为 dict（同名事件后者覆盖前者）"""
    out = {}
    for chunk in gen:
        lines = chunk.strip().splitlines()
        name = lines[0].removeprefix("event: ").strip()
        data = "\n".join(lines[1:]).removeprefix("data:").strip()
        try:
            out[name] = json.loads(data)
        except (ValueError, TypeError):
            out[name] = data
    return out


class _ConvertToTreeFixture(TransactionTestCase):
    """convert_to_tree 需要的真实 DB 现场。

    TransactionTestCase：convert_to_tree 内部 close_old_connections 会关闭
    TestCase 事务包裹的连接（与 test_catalogue_str_full 同样的原因）。

    write_words=10 → total_words = 10 × 720 = 7200，单技术标章 →
    target_leaves(7200, 1) = 4，故通过区间是叶子数 ∈ [2, 8]。
    """

    chapter_content: str = ""

    def setUp(self):
        self.task = TaskBid.objects.create(bid_type=2, write_words=10)
        TaskCatalogueSummary.objects.create(
            task=self.task, index=1, catalogue_title="施工方案", type="技术标",
            results="", ideas="", score="0分", creator_id=1, dept_belong_id="1",
        )
        TaskCatalogueStr.objects.create(
            task=self.task, catalogue_title="施工方案",
            catalogue_content=self.chapter_content,
            chapter_num=1, sort_order=1,
        )

    def _run_convert_to_tree(self, inst):
        """跑一遍 convert_to_tree，并记录 allocate_by_structure 实际收到的叶子数。"""
        seen_counts = []

        def spy(total_words, counts):
            seen_counts.append(dict(counts))
            return allocate_by_structure(total_words, counts)

        with patch('zhibiao.views.write_full_catalogue.allocate_by_structure', side_effect=spy):
            events = _events(inst.convert_to_tree(self.task.id))
        return seen_counts, events


class TestGranularityReachesAllocation(_ConvertToTreeFixture):
    """重生成后的新叶子数必须反馈进 allocate_by_structure（否则校验等于白做）。"""

    chapter_content = "1 施工方案\n1.1 原有子项"   # 1 叶 → ratio 0.25，必然触发重生成

    def test_regenerated_leaf_count_reaches_allocation(self):
        inst = WriteCatalogueFullJson()
        regenerated = "1 施工方案\n1.1 子项一\n1.2 子项二\n1.3 子项三\n1.4 子项四"

        with patch.object(inst, '_regenerate_chapter_catalogue',
                          return_value=regenerated) as m:
            seen_counts, events = self._run_convert_to_tree(inst)

        # 前提：确实触发了重生成，否则本测试什么也没证明
        self.assertEqual(m.call_count, 1, "重生成未被触发，测试无效")
        # 核心：分配看到的是重生成后的 4，而不是原来的 1
        self.assertEqual(seen_counts, [{1: 4}],
                         f"分配拿到的叶子数应为重生成后的 4，实际 {seen_counts}")
        # 正文编写单元仍是「章节」一个（沿用既有行为：子项只在目录页展示）
        self.assertEqual(
            TaskCatalogueFull.objects.filter(task=self.task, parent_id=None).count(), 1)
        self.assertTrue(events["complete"]["isDone"])


class TestOnTargetDoesNotRegenerate(_ConvertToTreeFixture):
    """对照：目录本来就达标时不得触发重生成。"""

    chapter_content = "1 施工方案\n1.1 甲\n1.2 乙\n1.3 丙\n1.4 丁"   # 4 叶 → ratio 1.0

    def test_on_target_does_not_regenerate(self):
        inst = WriteCatalogueFullJson()

        with patch.object(inst, '_regenerate_chapter_catalogue') as m:
            seen_counts, _ = self._run_convert_to_tree(inst)

        self.assertEqual(m.call_count, 0, "达标目录不应触发重生成")
        self.assertEqual(seen_counts, [{1: 4}])


class TestTryRegenerateAnchoredParse(SimpleTestCase):
    """重生成文本省略了本章标题 —— 解析必须补锚点，不能把子项截断成一个。

    `_build_regenerate_prompt` 明确要求模型「不要重复输出本章标题本身」，
    合规输出形如 `1.1 子项一 / 1.2 子项二 / …`。这些行 level=2 且没有一级父节点，
    parse_outline_to_tree 会把它们全部作为并列根节点返回，取 [0] 只剩第一个。
    """

    def _item(self):
        return {
            'cata_detail': _Cata(),
            'parsed_json': {'title': '施工方案', 'level': 1, 'children': [
                {'title': '原有子项', 'level': 2, 'children': []}]},
            'leaf_titles': ['原有子项'],
            'is_business': False,
            'error': None,
        }

    def test_heading_less_multi_item_keeps_all_leaves(self):
        """回归：省略本章标题的 3 个子项必须全部保留，而不是只剩 1 个。"""
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')
        regenerated = "1.1 子项一\n1.2 子项二\n1.3 子项三"

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value=regenerated):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=3)

        self.assertTrue(changed)
        self.assertEqual(item['leaf_titles'], ['子项一', '子项二', '子项三'])
        # 解析出的树确实是「一个本章节点 + 3 个子节点」，而不是 3 个平铺根节点
        self.assertEqual(len(item['parsed_json']['children']), 3)

    def test_repeated_chapter_heading_keeps_children(self):
        """模型无视指令仍旧输出了本章标题 → 仍须取到带子项的那棵树，不得取成空树。"""
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')
        regenerated = "1 施工方案\n1.1 子项一\n1.2 子项二\n1.3 子项三"

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value=regenerated):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=3)

        self.assertTrue(changed)
        self.assertEqual(item['leaf_titles'], ['子项一', '子项二', '子项三'])
        self.assertEqual(len(item['parsed_json']['children']), 3)

    def test_unparseable_regeneration_returns_false_and_leaves_item_untouched(self):
        """正文一行编号都解析不出（只剩合成锚点）→ 返回 False，item 一个字段都不动。

        若把只剩锚点的解析结果写回，整章会被删成一个空节点。
        """
        inst = WriteCatalogueFullJson()
        item = self._item()
        task_bid = SimpleNamespace(id=1, md_file_path='x.md')
        regenerated = "本章子项如下：\n子项一\n子项二"

        with patch.object(inst, '_regenerate_chapter_catalogue', return_value=regenerated):
            changed = inst._try_regenerate(item, task_bid, chapter_words=6000, target=3)

        self.assertFalse(changed)
        self.assertEqual(item['leaf_titles'], ['原有子项'])
        self.assertEqual(item['parsed_json']['children'][0]['title'], '原有子项')
        self.assertEqual(item['cata_detail'].catalogue_content, '1 施工方案\n1.1 原有子项')
