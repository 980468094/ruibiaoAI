"""模板提取服务单元测试（LLM 打桩）"""
import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from credit_library.services.template_extraction import (
    _MAX_SECTION_CHARS,
    _parse_json,
    classify_sections,
    extract_template,
    section_cache,
)


def _fake_llm(content_text: str) -> MagicMock:
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content=content_text)
    return llm


class TestParseJson(SimpleTestCase):
    def test_plain_object(self):
        self.assertEqual(_parse_json('{"name": "a"}'), {"name": "a"})

    def test_code_fenced_object(self):
        out = _parse_json('```json\n{"name": "a"}\n```')
        self.assertEqual(out, {"name": "a"})

    def test_array(self):
        out = _parse_json('[{"index": 0, "is_template": true}]')
        self.assertEqual(out, [{"index": 0, "is_template": True}])

    def test_trailing_noise(self):
        out = _parse_json('好的，以下是结果：{"name": "投标函"} 完毕')
        self.assertEqual(out, {"name": "投标函"})

    def test_leading_prose_before_array(self):
        out = _parse_json('好的，分类结果如下：[{"index": 0, "is_template": true}] 请查收')
        self.assertEqual(out, [{"index": 0, "is_template": True}])

    def test_invalid(self):
        self.assertIsNone(_parse_json("无法解析的内容"))


class TestClassifySections(SimpleTestCase):
    def test_classify_merges_by_index(self):
        sections = [
            {"index": 0, "title": "投标函", "text": "致：xx"},
            {"index": 1, "title": "技术方案", "text": "施工组织设计..."},
        ]
        payload = [
            {"index": 0, "is_template": True, "suggested_name": "投标函", "reason": "通用"},
            {"index": 1, "is_template": False, "suggested_name": "", "reason": "项目专属"},
        ]
        with patch(
            "credit_library.services.template_extraction._get_llm",
            return_value=_fake_llm(json.dumps(payload, ensure_ascii=False)),
        ):
            out = classify_sections(sections)
        self.assertEqual(len(out), 2)
        self.assertTrue(out[0]["is_template"])
        self.assertEqual(out[0]["suggested_name"], "投标函")
        self.assertFalse(out[1]["is_template"])

    def test_classify_fallback_when_llm_throws(self):
        sections = [{"index": 0, "title": "投标函", "text": "x"}]
        with patch(
            "credit_library.services.template_extraction._get_llm",
            side_effect=Exception("boom"),
        ):
            out = classify_sections(sections)
        self.assertFalse(out[0]["is_template"])

    def test_classify_skips_malformed_index(self):
        sections = [{"index": 0, "title": "投标函", "text": "x"}]
        payload = [
            {"index": "abc", "is_template": True, "suggested_name": "", "reason": "坏index"},
            {"index": 0, "is_template": True, "suggested_name": "投标函", "reason": "通用"},
        ]
        with patch(
            "credit_library.services.template_extraction._get_llm",
            return_value=_fake_llm(json.dumps(payload, ensure_ascii=False)),
        ):
            out = classify_sections(sections)
        self.assertTrue(out[0]["is_template"])  # 有效项保留，整批未被丢弃
        self.assertEqual(out[0]["suggested_name"], "投标函")


class TestExtractTemplate(SimpleTestCase):
    def test_extract_returns_cleaned(self):
        section = {"index": 0, "title": "投标函", "text": "全文"}
        payload = {
            "name": "投标函",
            "description": "用于投标报价阶段",
            "content": "# 投标函\n致【招标人名称】：",
        }
        with patch(
            "credit_library.services.template_extraction._get_llm",
            return_value=_fake_llm(json.dumps(payload, ensure_ascii=False)),
        ):
            out = extract_template(section)
        self.assertEqual(out["index"], 0)
        self.assertEqual(out["name"], "投标函")
        self.assertIn("【招标人名称】", out["content"])

    def test_extract_raises_on_bad_json(self):
        with patch(
            "credit_library.services.template_extraction._get_llm",
            return_value=_fake_llm("抱歉，无法解析"),
        ):
            with self.assertRaises(ValueError):
                extract_template({"index": 0, "title": "x", "text": "y"})

    def test_extract_truncates_long_section(self):
        section = {"index": 0, "title": "投标函", "text": "字" * 20000}
        payload = {"name": "投标函", "description": "d", "content": "# 投标函"}
        llm = _fake_llm(json.dumps(payload, ensure_ascii=False))
        with patch(
            "credit_library.services.template_extraction._get_llm",
            return_value=llm,
        ):
            extract_template(section)
        prompt = llm.invoke.call_args[0][0][0].content
        self.assertIn("字" * _MAX_SECTION_CHARS, prompt)
        self.assertNotIn("字" * (_MAX_SECTION_CHARS + 1), prompt)


class TestSectionCache(SimpleTestCase):
    def test_cache_roundtrip(self):
        key = "file_999"
        section_cache.set(key, [{"index": 0, "title": "t"}])
        self.assertEqual(section_cache.get(key)[0]["title"], "t")

    def test_cache_miss(self):
        self.assertIsNone(section_cache.get("file_never_set"))
