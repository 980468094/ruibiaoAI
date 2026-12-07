from django.test import SimpleTestCase

from zhibiao.services.bid_kind_classifier import (
    BID_KIND_LABELS,
    build_bid_kind_note,
    classify_bid_kind,
)


class BidKindRuleTest(SimpleTestCase):
    def test_engineering_keywords_win(self):
        """施工/工程类特征词明显时判为工程类（0）"""
        text = "本项目为某污水处理厂提标改造工程施工招标，采用工程量清单计价，" \
               "投标人须具备施工总承包一级资质及安全生产许可证，计划工期360日历天。"
        self.assertEqual(classify_bid_kind(text), (0, "rule"))

    def test_goods_procurement_keywords_win(self):
        """货物/设备采购特征词明显时判为设备采购类（2）"""
        text = "本项目为水泵设备采购及供货安装调试，详见货物清单，交货期90天，" \
               "质保期24个月，需提供原厂授权及品牌要求响应文件。"
        self.assertEqual(classify_bid_kind(text), (2, "rule"))

    def test_ambiguous_signals_return_none(self):
        """两类关键词并列最高分视为模糊信号，返回 None 交给 LLM 兜底"""
        text = "本项目包含施工与设备采购两部分，既有工期要求又有交货期要求。"
        self.assertIsNone(classify_bid_kind(text))

    def test_no_signal_returns_none(self):
        """无任何关键词命中时返回 None"""
        self.assertIsNone(classify_bid_kind("这是一段完全无关的文本。"))
        self.assertIsNone(classify_bid_kind(""))
        self.assertIsNone(classify_bid_kind(None))


class BidKindNoteTest(SimpleTestCase):
    def test_note_contains_label_for_valid_kind(self):
        note = build_bid_kind_note(2)
        self.assertIn("设备采购类", note)
        self.assertIn("## 项目业务类型", note)

    def test_note_empty_for_invalid_kind(self):
        self.assertEqual(build_bid_kind_note(99), "")
        self.assertEqual(build_bid_kind_note(None), "")

    def test_labels_complete(self):
        self.assertEqual(BID_KIND_LABELS, {0: "工程类", 1: "投资类", 2: "设备采购类"})
