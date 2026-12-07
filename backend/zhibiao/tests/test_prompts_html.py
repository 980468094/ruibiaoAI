# zhibiao/tests/test_prompts_html.py
"""AI 编写 prompt 的格式约定测试（不调用真实 LLM，直接取 prompt 文本断言）。

约定：
- 商务/技术标流式 system+user prompt 一律要求 Markdown，证书图片用材料清单
  占位符 `[[Mn]]`（真实 URL 由 render_placeholders 成文后回填）、图库配图占位符
  用 `[图：xxx]`、mermaid 用 ```mermaid 代码块围栏。
  正文写入链落库前统一 md→HTML（write_full_content._normalize_content_to_html）。
- 例外（确为 HTML 直出）：write_full_content._build_tech_user_prompt 的
  表格/Mermaid/占位符示例；rewrite prompt 对已存 HTML 正文保持 HTML 格式。
"""
from django.test import TestCase

from zhibiao.copilot_rewrite_writer import (
    build_rewrite_system_prompt,
    build_rewrite_user_prompt,
)
from zhibiao.copilot_tech_writer import (
    _build_stream_system_prompt as build_tech_system_prompt,
)
from zhibiao.copilot_writer import (
    _build_stream_system_prompt as build_business_system_prompt,
    _build_user_prompt as build_business_user_prompt,
)
from zhibiao.views.write_full_content import _build_tech_user_prompt


class BusinessPromptHtmlTest(TestCase):
    """商务标 writer prompt：图片一律 [[Mn]] 占位符（URL 由系统回填，零 URL 进模型）。"""

    def test_system_prompt_uses_placeholder_not_url(self):
        out = build_business_system_prompt(
            catalogue_title="营业执照",
            has_template=False,
            match_source="",
        )
        self.assertIn("[[Mn]]", out)
        # 严禁 URL：清单只给编号，真实链接系统回填
        self.assertIn("严禁输出任何 http/https 链接", out)

    def test_system_prompt_template_branch_uses_placeholder(self):
        out = build_business_system_prompt(
            catalogue_title="授权委托书",
            has_template=True,
            match_source="semantic",
        )
        self.assertIn("[[Mn]]", out)
        self.assertIn("(附图片)", out)

    def test_user_prompt_uses_placeholder(self):
        out = build_business_user_prompt(
            catalogue_title="营业执照",
            template_content=None,
            chapter_summary="要点",
            match_source="",
        )
        # 无真模板证照类：只输出 Markdown 证书图引用（占位符语法），不写 URL
        self.assertIn("![证书名称]([[Mn]])", out)
        self.assertNotIn("![](url)", out)

    def test_user_prompt_cert_branch_uses_placeholder(self):
        # 纯证照类 + 无真模板 → 强制只放图分支
        out = build_business_user_prompt(
            catalogue_title="资质证书",
            template_content=None,
            chapter_summary="要点",
            match_source="",
        )
        self.assertIn("章节类型", out)
        self.assertIn("![证书名称]([[Mn]])", out)
        self.assertNotIn("![](url)", out)


class TechPromptHtmlTest(TestCase):
    """技术标 system prompt：Markdown 图 / ```mermaid 围栏 / `[图：]` 占位符。"""

    def test_system_prompt_mermaid_uses_fence(self):
        out = build_tech_system_prompt(
            catalogue_title="施工组织设计",
            word_count=1000,
        )
        self.assertIn("```mermaid", out)
        self.assertNotIn("<pre><code", out)

    def test_system_prompt_placeholder_uses_bracket(self):
        out = build_tech_system_prompt(
            catalogue_title="施工组织设计",
            word_count=1000,
        )
        self.assertIn("[图：", out)
        self.assertNotIn("data-placeholder", out)
        # 默认无清单：不出现占位符清单语法
        self.assertNotIn("[[Mn]]", out)

    def test_system_prompt_with_digest_uses_placeholder(self):
        out = build_tech_system_prompt(
            catalogue_title="资质证书",
            word_count=1000,
            has_digest=True,
        )
        self.assertIn("[[Mn]]", out)
        self.assertIn("严禁写任何 URL", out)


class TechUserPromptHtmlTest(TestCase):
    """write_full_content 技术标 user prompt：HTML 表格 + 占位符 + pre/code。"""

    def test_tech_user_prompt_table_is_html(self):
        out = _build_tech_user_prompt(
            chapter="1 总则\n1.1 工程概况",
            catalogue_title="施工组织设计",
            word_count_instruction="",
            write_ideas="要点",
        )
        self.assertIn("<table>", out)
        self.assertIn("<tr>", out)
        self.assertIn("<td>", out)
        # 不应再出现 markdown 表格示例
        self.assertNotIn("| 列1      | 列2 |", out)

    def test_tech_user_prompt_mermaid_pre_code(self):
        out = _build_tech_user_prompt(
            chapter="1 总则",
            catalogue_title="施工组织设计",
            word_count_instruction="",
            write_ideas="要点",
        )
        self.assertIn('<pre><code class="language-mermaid">', out)
        self.assertNotIn("```mermaid", out)

    def test_tech_user_prompt_placeholder_data_attr(self):
        out = _build_tech_user_prompt(
            chapter="1 总则",
            catalogue_title="施工组织设计",
            word_count_instruction="",
            write_ideas="要点",
        )
        self.assertIn('data-placeholder="[图：', out)
        # 不再允许输出 ![名称](链接) 形式的真实图片引用
        self.assertNotIn("![名称](链接)", out)


class RewritePromptHtmlTest(TestCase):
    """改写 prompt：保持 HTML 格式，不再 Markdown。"""

    def test_system_prompt_keeps_html_not_markdown(self):
        out = build_rewrite_system_prompt()
        self.assertIn("HTML 格式", out)
        self.assertNotIn("Markdown 格式", out)

    def test_user_prompt_still_contains_content(self):
        out = build_rewrite_user_prompt("polish", "", "原正文")
        self.assertIn("润色", out)
        self.assertIn("原正文", out)
