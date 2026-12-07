# zhibiao/tests/test_write_integration.py
import inspect
import json
import re
from unittest.mock import patch

from django.test import TestCase, TransactionTestCase
from credit_library.models import BusinessTemplate, CreditLibrary
from zhibiao.models import TaskBid, TaskCatalogueFull, TaskCatalogueSummary
from zhibiao.views.write_full_content import WriteContent


class WriteIntegrationTest(TestCase):
    def setUp(self):
        self.task = TaskBid.objects.create(bid_name='测试标书')

    def test_rewrite_reset_only_generated(self):
        TaskCatalogueFull.objects.create(task=self.task, catalogue_title='AI章节', level=1, sort_order=0,
                                         content='旧AI内容', status=1, source='generated')
        TaskCatalogueFull.objects.create(task=self.task, catalogue_title='模板章节', level=1, sort_order=1,
                                         content='模板定稿', status=1, source='template')
        WriteContent._reset_for_rewrite(self.task.id)
        ai_node = TaskCatalogueFull.objects.get(catalogue_title='AI章节')
        tpl_node = TaskCatalogueFull.objects.get(catalogue_title='模板章节')
        self.assertEqual(ai_node.status, 0)
        self.assertEqual(ai_node.content, '')
        self.assertEqual(tpl_node.status, 1)
        self.assertEqual(tpl_node.content, '模板定稿')

    def test_single_write_auto_creates_summary(self):
        node = TaskCatalogueFull.objects.create(task=self.task, catalogue_title='手动章节', level=1, sort_order=0,
                                                index=9, source='manual')
        self.assertFalse(TaskCatalogueSummary.objects.filter(task_id=self.task.id, index=9).exists())
        WriteContent._ensure_summary(self.task.id, node)
        summary = TaskCatalogueSummary.objects.get(task_id=self.task.id, index=9)
        self.assertIn('手动章节', summary.catalogue_title)

    # 说明：`_select_business_template` 原签名是 (cata, company_name, chapter_title, leaf_ideas)，
    # 含「节点自身拖入模板」「按标题匹配商务模板库」两条前置分支。这两条已在
    # 8d1fa3d《删除正文编写不用的链路》中被移除（库匹配迁到 `_match_business_template`），
    # 其用例随路径一并删除；保留下来的签名只剩「只看叶子写作思路」一层兜底。

    def test_select_business_template_falls_back_to_leaf_ideas(self):
        """目录思路里带 [撰写模板：...] → 按招标文件模板对待（match_source=bid_template）"""
        content, source = WriteContent()._select_business_template(
            '[撰写模板：招标方提供的模板文本]')
        self.assertEqual(content, '招标方提供的模板文本')
        self.assertEqual(source, 'bid_template')

    def test_select_business_template_plain_ideas_is_chapter_summary(self):
        """不带 [撰写模板：...] 的思路 → 普通写作要点（match_source=chapter_summary）"""
        content, source = WriteContent()._select_business_template('[写作要点：按格式填写]')
        self.assertEqual(content, '按格式填写')
        self.assertEqual(source, 'chapter_summary')

    def test_match_business_template_by_chapter_title(self):
        """按章节标题匹配商务模板管理里的真实模板。

        原 `_select_business_template` 的「库匹配」分支，现由 `_match_business_template`
        承载，断言与改造前保持一致。
        """
        lib = CreditLibrary.objects.create(name='测试库')
        BusinessTemplate.objects.create(library=lib, name='投标函', content='库内模板内容')
        content, source = WriteContent()._match_business_template('测试库', '投标函')
        self.assertEqual(content, '库内模板内容')
        self.assertEqual(source, 'semantic')

    def test_clean_template_content_unescapes_literal_newline(self):
        """解析阶段把模板压成单行、用**字面** \\n 两个字符当分隔符（实测 task 169：
        该章 results 里 CR=0、LF=0、字面 \\n × N）。不还原的话，写作模型收到的是一份
        "没有任何换行"的模板，而系统提示词又要求"保持模板原有段落结构"——模型无处可依，
        只能一行一条款地复写且不留空行，成文后整章塌成一个 <p>（node 4824）。"""
        raw = '[撰写模板：（招标人名称）：\\n我方参加你方的投标；\\n（1）为招标人的附属机构；\\n]'
        out = WriteContent._clean_template_content(raw)
        self.assertNotIn("\\n", out)
        self.assertEqual(out.count("\n"), 3)
        self.assertEqual(out.split("\n")[0], "（招标人名称）：")


class TestCollectCreditSections(TransactionTestCase):
    """stream 阶段1：按节点类型确定性注入资信硬事实（仅验证映射与容错，不打 LLM）。

    用 TransactionTestCase：personnel 走 staff_tools._do_query，其内部 close_old_connections()
    在 TestCase 的 atomic 块内会关掉连接导致 TransactionManagementError（同 test_analysis_tools 说明）。
    """

    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="技术标测试库")

    def test_personnel_calls_staff(self):
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        text = _collect_credit_sections(self.lib.id, "personnel", "拟派项目人员")
        # 无人员数据 → 返回空或含"未找到",不抛错
        self.assertIsInstance(text, str)

    def test_none_company_returns_empty(self):
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        self.assertEqual(_collect_credit_sections(None, "qualification", "资质"), "")

    def test_technical_node_no_force(self):
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        self.assertEqual(_collect_credit_sections(self.lib.id, "technical", "施工方案"), "")

    def test_company_basic_info_injected_for_any_node(self):
        """企业基本信息全章节无条件注入，不再被节点类型卡死。

        此前仅 qualification/management 分支注入公司基本信息，technical/business/
        other 等章节模型拿不到公司名/法人/注册资本这类常识级硬事实，只能 [待补充]。
        """
        from datetime import date
        from decimal import Decimal
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        from credit_library.models import CompanyInfo
        CompanyInfo.objects.create(
            library=self.lib, company_name="某某建设集团", legal_person="张三",
            unified_social_credit_code="91310000MA1FL12345",
            registered_capital_10k=Decimal("1000.00"),
            enterprise_type="2", established_at=date(2010, 1, 1),
        )
        for node_type, title in (
            ("technical", "施工方案"), ("business", "服务承诺"), ("other", "项目理解"),
        ):
            text = _collect_credit_sections(self.lib.id, node_type, title)
            self.assertIn("企业基本信息", text, f"node_type={node_type}")
            self.assertIn("某某建设集团", text, f"node_type={node_type}")

    def test_qualification_with_data_injects_section(self):
        """qualification 节点存在资质数据 → 注入企业资信材料段，未命中"未找到"过滤"""
        from datetime import date
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        from credit_library.models import Qualification
        Qualification.objects.create(
            library=self.lib, name="建筑工程施工总承包壹级", q_type="施工资质",
            number="D123456789", valid_from=date(2024, 1, 1),
            valid_to=date(2027, 1, 1), is_enabled=True,
        )
        text = _collect_credit_sections(self.lib.id, "qualification", "资质")
        self.assertIn("企业资信材料", text)
        self.assertIn("建筑工程施工总承包壹级", text)
        self.assertNotIn("未找到", text)

    def test_qualification_with_company_info_injects_overview(self):
        """qualification 节点存在公司基本信息 → 注入企业基本信息（公司概览）段"""
        from datetime import date
        from decimal import Decimal
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        from credit_library.models import CompanyInfo
        CompanyInfo.objects.create(
            library=self.lib, company_name="某某建设集团", legal_person="张三",
            unified_social_credit_code="91310000MA1FL12345",
            registered_capital_10k=Decimal("1000.00"),
            enterprise_type="2", established_at=date(2010, 1, 1),
        )
        text = _collect_credit_sections(self.lib.id, "qualification", "企业资质")
        self.assertIn("某某建设集团", text)
        self.assertIn("企业基本信息", text)
        self.assertNotIn("未找到", text)

    def test_patents_title_routes_and_injects(self):
        """标题含 专利 → patents 分支可达并在有数据时注入"""
        from datetime import date
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        from credit_library.models import Patent
        Patent.objects.create(
            library=self.lib, name="一种施工方法", patent_no="ZL20241000001",
            certificate_type="发明专利", valid_from=date(2024, 1, 1),
            valid_to=date(2044, 1, 1), is_enabled=True,
        )
        text = _collect_credit_sections(self.lib.id, "other", "专利证书")
        self.assertIn("企业资信材料", text)
        self.assertIn("一种施工方法", text)
        self.assertNotIn("未找到", text)

    def test_honors_title_routes_and_injects(self):
        """标题含 荣誉 → honors 分支可达并在有数据时注入"""
        from datetime import date
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        from credit_library.models import HonorCertificate
        HonorCertificate.objects.create(
            library=self.lib, name="鲁班奖", number="LB2024001",
            h_type="工程奖项", valid_from=date(2024, 1, 1),
            valid_to=date(2027, 1, 1), is_enabled=True,
        )
        text = _collect_credit_sections(self.lib.id, "other", "某省荣誉")
        self.assertIn("企业资信材料", text)
        self.assertIn("鲁班奖", text)
        self.assertNotIn("未找到", text)

    def test_finance_title_routes_and_injects(self):
        """标题含 财务/审计报告 → finance 分支可达并在有数据时注入"""
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        from credit_library.models import FinanceFile
        FinanceFile.objects.create(
            library=self.lib, file_name="2024年审计报告",
            file_type="1", certificate_no="SJ2024001",
        )
        text = _collect_credit_sections(self.lib.id, "other", "财务审计报告")
        self.assertIn("企业资信材料", text)
        self.assertIn("2024年审计报告", text)
        self.assertNotIn("未找到", text)

    def test_cert_titles_empty_when_no_data(self):
        """标题路由到 专利/荣誉/财务 但无对应数据 → 返回空串"""
        from zhibiao.copilot_tech_writer import _collect_credit_sections
        for title in ("专利证书", "某省荣誉", "财务审计报告"):
            self.assertEqual(_collect_credit_sections(self.lib.id, "other", title), "", title)


class TestResolveCreditType(TestCase):
    """_resolve_credit_type：标题把 classify 未覆盖的证书类别路由到对应分支（纯逻辑，不打 DB）"""

    def test_patents_honors_finance_qualification_routed_by_title(self):
        from zhibiao.copilot_tech_writer import _resolve_credit_type
        cases = [
            ("other", "专利证书", "patents"),
            ("other", "某省荣誉", "honors"),
            ("other", "获奖情况", "honors"),
            ("other", "财务审计报告", "finance"),
            ("other", "纳税证明", "finance"),
            ("other", "完税凭证", "finance"),
            ("other", "企业资质证书", "qualification"),
        ]
        for node_type, title, expected in cases:
            self.assertEqual(_resolve_credit_type(node_type, title), expected, f"{node_type} / {title}")

    def test_unmatched_titles_pass_through(self):
        from zhibiao.copilot_tech_writer import _resolve_credit_type
        self.assertEqual(_resolve_credit_type("other", "施工方案"), "other")
        self.assertEqual(_resolve_credit_type("personnel", "拟派项目人员"), "personnel")
        self.assertEqual(_resolve_credit_type("qualification", "企业资质"), "qualification")


class TestEventStreamPause(TransactionTestCase):
    """验证 event_stream_concurrent 主循环响应暂停标记。

    TransactionTestCase：generator 内多轮 ORM 查询，TestCase 的 atomic 块在
    首次异常后会断连导致 TransactionManagementError（同 TestCollectCreditSections）。
    """
    def test_pause_event_is_checked_in_main_loop(self):
        from zhibiao.views.write_full_content import WriteContent
        from zhibiao.views.write_pause import _mark_pause, _clear_pause

        task = TaskBid.objects.create(bid_name='暂停测试标书')
        cata_info = [{"catalogue_title": "test", "chapter_cata": "", "chapter_summary": "", "type": "技术标", "node_data": []}]

        _mark_pause(task.id)
        try:
            view = WriteContent()
            gen = view.event_stream_concurrent(cata_info, task.id, "常规")
            events = []
            try:
                while True:
                    events.append(next(gen))
            except StopIteration:
                pass
            paused_events = [e for e in events if 'batch_paused' in e]
            self.assertTrue(len(paused_events) >= 1, f"未产出 batch_paused 事件,实际事件: {events}")
        finally:
            _clear_pause(task.id)


class TestOnlyRemainingFilter(TransactionTestCase):
    """验证 only_remaining=True 时只保留未完成(status != 1)节点。

    TransactionTestCase：generator 内多轮 ORM 查询，TestCase 的 atomic 块在
    首次异常后会断连导致 TransactionManagementError（同 TestEventStreamPause）。
    """
    def setUp(self):
        self.task = TaskBid.objects.create(
            bid_name="测试标书", company_name="", task_status=0)
        self.done_ids = []
        self.pending_ids = []
        for i in range(3):
            n = TaskCatalogueFull.objects.create(
                task=self.task, catalogue_title=f"已完成{i}", level=1, sort_order=i, status=1, content="已写")
            self.done_ids.append(n.id)
        for i in range(2):
            n = TaskCatalogueFull.objects.create(
                task=self.task, catalogue_title=f"未完成{i}", level=1, sort_order=i + 3, status=0, content="")
            self.pending_ids.append(n.id)

    def test_only_remaining_filters_done_nodes(self):
        # Mock 写手函数避免真实 LLM 调用；只验证 questions 过滤逻辑
        with patch('zhibiao.views.write_full_content.run_copilot_tech_writer_sync', return_value=None), \
             patch('zhibiao.views.write_full_content.run_copilot_business_writer_sync', return_value=None):
            view = WriteContent()
            all_ids = self.done_ids + self.pending_ids
            node_data = [{"content_id": nid, "catalogue_title": f"n{nid}", "level": 1,
                          "sort_order": i, "parent_id": None, "word_count": 1000}
                         for i, nid in enumerate(all_ids)]
            cata_info = [{"catalogue_title": "test", "chapter_cata": "", "chapter_summary": "",
                          "type": "技术标", "node_data": node_data}]

            gen = view.event_stream_concurrent(cata_info, self.task.id, only_remaining=True)
            question_start_payload = None
            try:
                while True:
                    evt = next(gen)
                    if 'event: question_start' in evt:
                        question_start_payload = evt.split('data:')[1].strip()
            except StopIteration:
                pass

        self.assertIsNotNone(question_start_payload, "未产出 question_start 事件")
        started_ids = [q['id'] for q in json.loads(question_start_payload)]
        self.assertEqual(set(started_ids), set(self.pending_ids),
                         f"only_remaining=True 应仅含未完成节点 {self.pending_ids}, 实际 {started_ids}")


class TestBusinessDeterministicDigest(TestCase):
    """商务标阶段1 改为确定性 digest：不再调用 LLM researcher。"""

    def setUp(self):
        from datetime import date
        from credit_library.models import CreditLibrary, Qualification
        from zhibiao.copilot_tools.credit_index import clear_index_cache
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="写作接入测试库")
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )

    def _run(self, fake_stream):
        import queue
        from unittest.mock import patch
        from zhibiao.copilot_writer import run_copilot_business_writer_sync

        q = queue.Queue()
        with patch("zhibiao.stream_writer.stream_write_chapter", fake_stream):
            run_copilot_business_writer_sync(
                company_id=self.lib.id, task_id=None, catalogue_title="体系认证",
                central_queue=q, qid="t1",
            )
        events = []
        while not q.empty():
            events.append(q.get())
        return events

    # test_llm_researcher_not_called 已删除：它 patch 的
    # `zhibiao.copilot_writer.run_copilot_business_writer`（LLM researcher）随
    # 8d1fa3d《删除正文编写不用的链路》一并删除，已无可断言的调用点；
    # 「阶段1 不调 LLM」现由本类的 test_digest_injected_into_user_prompt
    # （断言清单内容确定性直达 user prompt）覆盖。

    def test_digest_injected_into_user_prompt(self):
        captured = {}

        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            captured["system_prompt"] = system_prompt
            captured["user_prompt"] = user_prompt
            return "![证书]([[M1]])"

        self._run(_fake_stream)
        self.assertIn("质量管理体系认证证书", captured["user_prompt"])
        self.assertIn("[[M1]]", captured["user_prompt"])
        # FIX 1：清单段落标题也必须是占位符口径（此处由 _write 追加，不在 _build_user_prompt 里）
        self.assertIn("编号占位符", captured["user_prompt"])
        self.assertNotIn("图片URL", captured["user_prompt"])
        # FIX 2：有 digest → 阶段2 system prompt 走占位符口径，两个 prompt 不得互相矛盾
        self.assertNotIn("图片URL", captured["system_prompt"])
        # R4：system prompt 的示例一律用 [[Mn]] 这一非真实编号，**不得出现具体编号**。
        # 写死 [[M1]] 时它就成了模型找不到对应材料时的默认兜底编号——任务 169 的
        # 营业执照混入「110kV变压器型式试验报告」章节正是这么发生的。
        self.assertIn("[[Mn]]", captured["system_prompt"])
        self.assertNotIn("[[M1]]", captured["system_prompt"])
        self.assertIn("严禁输出任何 http/https 链接", captured["system_prompt"])
        # 全书目录不再注入商务标 prompt：招标解析里的【商务投标文件格式】已含
        # 整棵文档树，两处编号冲突（同一节点 1.5 vs 1.2）会误导模型的章节归属判断。
        self.assertNotIn("## 全书目录", captured["user_prompt"])

    def test_placeholder_rendered_in_done_event(self):
        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            return "![证书]([[M1]])"

        events = self._run(_fake_stream)
        done = [e for e in events if e["type"] == "done"]
        self.assertEqual(len(done), 1)
        # 测试数据无 file_list，占位符有 key 无 URL → 回填为空串；不得残留 [[M1]]
        self.assertNotIn("[[M1]]", done[0]["chunk"])

    def test_done_event_carries_cert_keys(self):
        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            return "![证书]([[M1]])"

        events = self._run(_fake_stream)
        done = [e for e in events if e["type"] == "done"][0]
        self.assertIn("cert_keys", done)
        self.assertTrue(done["cert_keys"])
        self.assertTrue(all(k.startswith("qualification:") for k in done["cert_keys"]))

    # test_llm_research_flag_falls_back 已删除：它依赖的 `ZHIBIAO_BUSINESS_LLM_RESEARCH`
    # 开关（模块级 `_LLM_RESEARCH_ENABLED`）与它要跑通的旧 researcher 回退链路，
    # 均已随 8d1fa3d《删除正文编写不用的链路》移除。该 legacy 路径已不存在，
    # 无法再断言其行为（旧断言全围绕「URL 取向 prompt」与「【材料汇总】」）。

    def test_render_failure_keeps_unrendered_content(self):
        """FIX 2：占位符回填抛异常时不得把整章变成 error，退回降级清洗后的正文。

        回填是后处理，宁可输出未回填正文也不要丢整章；但 `[[M1]]` 字面量会随 done
        事件落库并导出到 Word——恰是本功能要消灭的产物，故降级为 [待补充]
        （与 render_placeholders 对未知占位符的处理一致）。
        """
        def _fake_stream(system_prompt, user_prompt, on_chunk=None):
            return "![证书]([[M1]])"

        with patch("zhibiao.copilot_writer._render_and_collect_cert_keys",
                   side_effect=RuntimeError("boom")):
            events = self._run(_fake_stream)

        self.assertEqual([e for e in events if e["type"] == "error"], [],
                         f"回填失败不应产出 error 事件: {events}")
        done = [e for e in events if e["type"] == "done"]
        self.assertEqual(len(done), 1, f"应产出唯一 done 事件: {events}")
        self.assertEqual(done[0]["chunk"], "![证书]([待补充])",
                         "回填失败必须保留正文，但不得残留 [[Mn]] 字面量")
        self.assertNotIn("[[M", done[0]["chunk"], "不得有占位符 token 落库")
        self.assertIn("[待补充]", done[0]["chunk"])
        self.assertEqual(done[0]["cert_keys"], [])


class TestBusinessUserPromptImageInstructions(TestCase):
    """user prompt 的图片输出指令必须与 system prompt 同口径（占位符口径）。

    stage 1 改为确定性清单后，模型只写 `[[Mn]]`、URL 由 render_placeholders 回填；
    user prompt 若写 `![证书名称](图片URL)`，模型可能照抄占位符文字或复制/编造真实 URL，
    而 render_placeholders 只替换 `[[Mn]]`，抄来的 URL 会静默落库并在 7 天后失效。

    8d1fa3d《删除正文编写不用的链路》取消了 `for_stream` / `placeholder_mode` 双模：
    URL 取向措辞（`图片URL`）、`query_*` 工具指引、`随附材料中的图片链接` 三段字符串
    在实现里已全部不存在，故断言「legacy 模式保留 URL 措辞」与「for_stream 回退到
    URL 措辞」的 6 个用例一并删除 —— 它们断言的字符串已无处可寻，留着也无法失败。
    """

    def _prompt(self, catalogue_title, **kw):
        from zhibiao.copilot_writer import _build_user_prompt
        return _build_user_prompt(
            catalogue_title=catalogue_title,
            template_content=kw.pop("template_content", None),
            chapter_summary="要点",
            **kw,
        )

    def test_cert_only_branch_uses_placeholder_wording(self):
        """无真模板 + 纯证照类分支：只放图，且用 `[[Mn]]` 占位符而非 URL。"""
        from zhibiao.copilot_writer import _CERT_IMAGE_KEYWORDS
        title = "营业执照"
        self.assertTrue(any(k in title for k in _CERT_IMAGE_KEYWORDS), "标题必须命中 _CERT_IMAGE_KEYWORDS")

        out = self._prompt(title, template_content=None, match_source="")
        self.assertIn("章节类型", out, "必须命中纯证照类分支")
        self.assertIn("[[Mn]]", out)
        self.assertIn("不要写任何 URL", out)
        self.assertNotIn("图片URL", out)

    def test_bid_template_branch_uses_placeholder_wording(self):
        out = self._prompt(
            "法定代表人身份证明", template_content="模板正文",
            match_source="bid_template",
        )
        self.assertIn("## 模板", out)
        self.assertIn("![附件名称]([[Mn]])", out)
        self.assertNotIn("图片URL", out)

    def test_semantic_branch_uses_placeholder_wording(self):
        out = self._prompt(
            "投标函", template_content="模板正文", match_source="semantic",
        )
        self.assertIn("## 模板", out)
        self.assertIn("![证书名称]([[Mn]])", out)
        self.assertNotIn("图片URL", out)

    def test_prompt_omits_tool_sections(self):
        """占位符改造不得把 query_* 工具/资信库ID 指引带回阶段2（阶段2 无工具环境）。"""
        out = self._prompt("营业执照", template_content=None, match_source="")
        self.assertNotIn("资信库ID", out)
        self.assertNotIn("query_*", out)


class TestCrossChapterMaterialDedup(TestCase):
    """FIX B4：跨章去重的端到端传播 —— B1/B2 的回归守卫。

    覆盖三点，任一点回归即失败：
    1. 章节1 正文用 `[[M1]]` → done 事件必须带回 cert_keys（view 据此累积）；
    2. 章节2 把这些 key 当 exclude_keys 传入 → 必须原样抵达
       `collect_credit_digest`，且被排除的材料**不再进入章节2 的清单**；
    3. 占位符路径的 prompt 里不得出现「已使用证书」块，更不得出现任何 URL
       （B1：该块曾由 tech 章节正文里的真实预签名 URL 填充）。
    """

    def setUp(self):
        from datetime import date

        from credit_library.models import Qualification
        from zhibiao.copilot_tools.credit_index import clear_index_cache

        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="跨章去重测试库")
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="体系认证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        Qualification.objects.create(
            library=self.lib, name="安全生产许可证", number="AQ2024001",
            q_type="许可证", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )

    def _run_chapter(self, title, fake_stream, **kw):
        import queue

        from zhibiao.copilot_writer import run_copilot_business_writer_sync

        q = queue.Queue()
        with patch("zhibiao.stream_writer.stream_write_chapter", fake_stream):
            run_copilot_business_writer_sync(
                company_id=self.lib.id, task_id=None, catalogue_title=title,
                central_queue=q, qid=title, **kw,
            )
        events = []
        while not q.empty():
            events.append(q.get())
        return events

    @staticmethod
    def _done(events):
        done = [e for e in events if e["type"] == "done"]
        assert len(done) == 1, f"应产出唯一 done 事件，实际: {events}"
        return done[0]

    def test_chapter1_done_event_carries_cert_keys(self):
        events = self._run_chapter(
            "体系认证", lambda **kw: "![质量管理体系认证证书]([[M1]])")
        done = self._done(events)
        self.assertTrue(done["cert_keys"], "done 事件必须回传本章用到的材料稳定 key")
        self.assertTrue(all(k.startswith("qualification:") for k in done["cert_keys"]))
        self.assertNotIn("[[M", done["chunk"], "占位符不得残留到落库正文")

    def test_chapter2_digest_excludes_chapter1_keys(self):
        import zhibiao.copilot_tools.credit_digest as cd

        # ── 章节1：真实走完 digest → 占位符 → done，拿到本章用掉的稳定 key ──
        keys1 = set(self._done(self._run_chapter(
            "体系认证", lambda **kw: "![证书]([[M1]])"))["cert_keys"])
        self.assertTrue(keys1, "章节1 必须用掉至少一条材料")

        # ── 章节2：把章节1 的 key 作为 exclude_keys 传入，spy 住阶段1 ──
        seen = {}
        real_collect = cd.collect_credit_digest

        def _spy_collect(**kwargs):
            digest = real_collect(**kwargs)
            seen["exclude_keys"] = kwargs.get("exclude_keys")
            seen["digest"] = digest
            return digest

        captured = {}

        def fake_stream(system_prompt, user_prompt, on_chunk=None):
            captured["user_prompt"] = user_prompt
            captured["system_prompt"] = system_prompt
            return "![证书]([[M1]])"

        with patch.object(cd, "collect_credit_digest", _spy_collect):
            events2 = self._run_chapter("体系认证", fake_stream, exclude_keys=keys1)

        self.assertEqual(set(seen["exclude_keys"]), keys1,
                         "exclude_keys 必须原样抵达 collect_credit_digest")
        digest2 = seen["digest"]
        self.assertTrue(digest2.keys,
                        "排除发生在打分前，其余材料应仍可选（不该把清单清空）")
        self.assertFalse(keys1 & set(digest2.keys.values()),
                         "章节1 已用材料不得再次进入章节2 的清单")

        done2 = self._done(events2)
        self.assertFalse(keys1 & set(done2["cert_keys"]),
                         "章节2 实际用掉并回传的材料不得与章节1 重叠")

        # B2：占位符路径不得再渲染「已使用证书」块（服务端已确定性排除）
        self.assertNotIn("已使用证书", captured["user_prompt"])
        self.assertNotIn("已使用证书", captured["system_prompt"])

    def test_no_url_reaches_placeholder_prompt(self):
        """B1 回归守卫：占位符路径的两个 prompt 绝不允许出现任何 URL。

        原用例的对抗日志是「调用方把一条 ~400 字符的真实预签名 URL 当 used_certs 传进来」，
        但 `used_certs` 参数已随 8d1fa3d《删除正文编写不用的链路》移除，**该入口不复存在**，
        对抗性构造因此一并删除；断言本身保留 —— 它守的是阶段1 清单
        （collect_credit_digest）只产出 `[[Mn]]` 占位符、绝不携带预签名 URL 这一不变量。
        系统提示明令「严禁输出任何 http/https 链接，写出的链接一律当错误处理」。
        """
        captured = {}

        def fake_stream(system_prompt, user_prompt, on_chunk=None):
            captured["user_prompt"] = user_prompt
            captured["system_prompt"] = system_prompt
            return "![证书]([[M1]])"

        self._run_chapter("体系认证", fake_stream)

        # 用 `https?://` 判定，而非裸 "http"：system prompt 本身含
        # 「严禁输出任何 http/https 链接」这句说明文字，裸 "http" 会误报。
        for name in ("system_prompt", "user_prompt"):
            self.assertIsNone(re.search(r"https?://", captured[name]),
                              f"{name} 不得含任何 URL")
            self.assertNotIn("X-Amz-Signature", captured[name], f"{name} 不得含预签名参数")
            self.assertNotIn("已使用证书", captured[name], f"{name} 不得渲染该块")


class TestUsedCertsBlockGating(TestCase):
    """B2：「已使用证书」块已从 _build_user_prompt 中彻底移除。

    跨章去重改由服务端 `collect_credit_digest(exclude_keys=...)` 确定性完成：
    被排除的材料根本不进本章清单，模型拿到的是 opaque key，那个块既无法执行又误导。
    legacy 路径（「无 digest / 无 exclude_keys 时保留该块作为唯一去重提示」）随
    8d1fa3d 一并删除，故不再有「哪个分支保留该块」可言 —— **任何分支都不得渲染它**。
    """

    def _prompt(self, template_content=None, **kw):
        from zhibiao.copilot_writer import _build_user_prompt

        return _build_user_prompt(
            catalogue_title="投标函", template_content=template_content,
            chapter_summary="要点", **kw,
        )

    def test_prompt_never_renders_used_certs_block(self):
        out = self._prompt(template_content="模板", match_source="semantic")
        self.assertNotIn("已使用证书", out)
        self.assertNotIn("qualification:1", out)
        # 图片一律走材料清单占位符口径（实现里的示例一律是 `[[Mn]]`，不是具体编号）
        self.assertIn("[[Mn]]", out)


class TestViewWiresDeterministicDedup(TransactionTestCase):
    """B1/B2 视图侧：event_stream_concurrent 必须把累积的稳定 key 作为
    exclude_keys 传给商务标 writer，且不再存在按 URL 的去重集合。

    TransactionTestCase：generator 内多轮 ORM 查询，TestCase 的 atomic 块在
    首次异常后会断连导致 TransactionManagementError（同 TestEventStreamPause）。
    """

    def test_view_forwards_exclude_keys_to_business_writer(self):
        captured = []

        def _fake_writer(**kw):
            captured.append(kw)

        task = TaskBid.objects.create(
            bid_name="去重传播测试", company_name="", task_status=0)
        node = TaskCatalogueFull.objects.create(
            task=task, catalogue_title="体系认证", level=3, sort_order=0,
            status=0, content="", index=0)
        node_data = [{
            "content_id": node.id, "catalogue_title": "体系认证", "level": 3,
            "sort_order": 0, "parent_id": None, "word_count": 1000, "index": 0,
        }]
        cata_info = [{
            "catalogue_title": "商务标", "chapter_cata": "", "chapter_summary": "",
            "type": "商务标", "node_data": node_data,
        }]

        with patch("zhibiao.views.write_full_content.run_copilot_business_writer_sync",
                   _fake_writer):
            gen = WriteContent().event_stream_concurrent(cata_info, task.id, "常规")
            try:
                while True:
                    next(gen)
            except StopIteration:
                pass

        self.assertTrue(captured, "商务标 writer 必须被调用")
        kw = captured[0]
        self.assertIn("exclude_keys", kw,
                      "view 必须把累积的稳定 key 作为 exclude_keys 传入 writer")
        self.assertEqual(set(kw["exclude_keys"] or []), set())
        # B1：递给 writer 的 used_certs 只能是稳定 key，绝不含 URL
        for entry in (kw.get("used_certs") or []):
            self.assertNotIn("http", str(entry))

    def test_view_no_longer_tracks_presigned_urls(self):
        """B1 根因守卫：view 不得再维护按 URL 的去重集合。

        该集合由**每个** done 事件填充（含技术标正文里的真实预签名 URL），
        却只被商务标 prompt 的「已使用证书」块消费——即真实 URL 进 prompt 的通道。
        视图层是 6 并发 + worker 起始快照，行为级用例无法稳定复现该竞态，
        故对生成器源码做定点断言（这也是唯一能确定性挡住 B1 回归的方式）。
        """
        src = inspect.getsource(WriteContent.event_stream_concurrent)
        self.assertNotIn("used_cert_urls", src,
                         "不得再按 URL 去重（预签名每次都变，且会把真实 URL 送进 prompt）")
        self.assertIn("exclude_keys=used_keys_snapshot", src)
