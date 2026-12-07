"""技术标目录 prompt 的字数/粒度指令（spec §4.3.1、§4.3.2）。"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from zhibiao.views.analy_bid import build_tech_catalogue_prompt


def _task(**kw):
    base = dict(write_words=40, bid_layout=0, bid_table=1, bid_flow=1, bid_type=0)
    base.update(kw)
    return SimpleNamespace(**base)


class TestTechCataloguePrompt(SimpleTestCase):
    def test_uses_layout_aware_word_target(self):
        # 40 页 @486 = 19440，不是旧的 40*700 = 28000
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("19440", prompt)
        self.assertNotIn("28000", prompt)

    def test_contains_lookup_table_rows(self):
        prompt = build_tech_catalogue_prompt(_task())
        # 19440 总字数：n1=4 → 每章 4860 字 → 3 个二级子项（未达三级门槛，保持两级）
        self.assertIn("一级 4 章 → 每章 3 个二级子项（两级即可）", prompt)

    def test_lookup_table_gives_three_level_structure_over_threshold(self):
        # 19440 总字数：n1=1 → 每章 19440 字 → 12 叶子节，超过三级门槛（>8000 字/章），
        # 表里必须直接给出三级分组结构，而不是让模型自己算 8000 字门槛
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("一级 1 章 → 每章 12 个叶子节，拆为 3 个二级分组、每组约 4 个三级子项", prompt)

    def test_no_uncomputable_word_threshold_gate(self):
        # 旧的「单章预算超过 8000 字时才允许下探三级」需要模型自己做除法，已删除
        prompt = build_tech_catalogue_prompt(_task())
        self.assertNotIn("8000", prompt)

    def test_numbering_example_covers_three_levels(self):
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("2.1.1", prompt)

    def test_prefers_fewer_deeper_chapters(self):
        # 2026-10-08 需求：章节数少点、深度做深点 —— prompt 必须硬性引导
        # 归并成少数大板块（3~6 章、最多 8），并把查表升级为逐章强制对齐
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("3~6 章", prompt)
        self.assertIn("最多不超过 8 章", prompt)
        self.assertIn("必须与下表该行完全一致", prompt)
        self.assertIn("逐章核对查表", prompt)

    def test_says_primary_chapters_follow_tender(self):
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn("招标文件", prompt)
        self.assertIn("一级章节数", prompt)

    def test_single_leaf_target_present(self):
        from zhibiao.services.word_budget import TARGET_LEAF_WORDS
        prompt = build_tech_catalogue_prompt(_task())
        self.assertIn(str(TARGET_LEAF_WORDS), prompt)
