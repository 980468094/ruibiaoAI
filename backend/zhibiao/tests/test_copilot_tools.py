"""
copilot_tools 单元测试

测试数据库查询工具的业务逻辑。每个工具为同步实现 _do_query + query_*_text 直查包装。
测试直接调用 _do_query / query_*_text。
"""
import re
from datetime import date
from decimal import Decimal

from django.test import TestCase, TransactionTestCase

_LINK_RE = re.compile(r"!\[\]\([^)]*\)")


def _assert_links_whole(test: TestCase, out: str) -> None:
    """断言返回文本里没有**被切断**的 markdown 图片链接。

    旧实现对 join 后的整串做 body[:8000] 切片，会把最后一条从中间切断——实际数据
    上就是切断 ![]( <预签名URL> )，留下一个没有闭合 ')' 的 '![]('。它看起来仍是
    一个格式完好的图片链接，模型会原样抄进生成标书，产出一张加载不出来的图。
    """
    test.assertEqual(
        out.count("![]("), len(_LINK_RE.findall(out)),
        "返回文本里存在未闭合的 markdown 图片链接（URL 被从中间截断）",
    )


class TestResolveCompanyId(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")

    def test_by_int(self):
        from zhibiao.copilot_tools.base import resolve_company_id
        self.assertEqual(resolve_company_id(self.lib.id), self.lib.id)

    def test_by_name(self):
        from zhibiao.copilot_tools.base import resolve_company_id
        self.assertEqual(resolve_company_id("测试资信库"), self.lib.id)

    def test_by_str_id(self):
        from zhibiao.copilot_tools.base import resolve_company_id
        self.assertEqual(resolve_company_id(str(self.lib.id)), self.lib.id)

    def test_invalid_returns_none(self):
        from zhibiao.copilot_tools.base import resolve_company_id
        self.assertIsNone(resolve_company_id("不存在的资信库"))

    def test_empty_returns_none(self):
        from zhibiao.copilot_tools.base import resolve_company_id
        self.assertIsNone(resolve_company_id(None))
        self.assertIsNone(resolve_company_id(""))


class TestMaskIdNumber(TestCase):
    """mask_id_number 契约：身份证号进 prompt 前必须脱敏，且输出等长。"""

    def test_standard_18_char_id(self):
        from zhibiao.copilot_tools.base import mask_id_number
        self.assertEqual(mask_id_number("110101199003071234"), "110101********1234")

    def test_short_value_keeps_first_and_last_two(self):
        from zhibiao.copilot_tools.base import mask_id_number
        # 8 <= len < 18 → 前 2 后 2，中间等长打码
        self.assertEqual(mask_id_number("12345678"), "12****78")
        self.assertEqual(mask_id_number("1234567890"), "12******90")

    def test_very_short_value_fully_masked(self):
        from zhibiao.copilot_tools.base import mask_id_number
        self.assertEqual(mask_id_number("123"), "***")
        self.assertEqual(mask_id_number("1234567"), "*******")

    def test_empty_returns_empty(self):
        from zhibiao.copilot_tools.base import mask_id_number
        self.assertEqual(mask_id_number(""), "")
        self.assertEqual(mask_id_number(None), "")

    def test_non_numeric_passthrough_rule(self):
        """脏数据（自由文本）不得抛错，走同一长度规则。"""
        from zhibiao.copilot_tools.base import mask_id_number
        self.assertEqual(mask_id_number("未知/待补充"), "*" * 6)     # len 6 → 整体打码
        self.assertEqual(mask_id_number("abcdefg"), "*" * 7)         # len 7 → 整体打码
        self.assertEqual(mask_id_number("abcdefgh"), "ab****gh")     # len 8 → 前 2 后 2
        self.assertEqual(mask_id_number("身份证号待补充内容"), "身份*****内容")  # len 9

    def test_length_preserved(self):
        from zhibiao.copilot_tools.base import mask_id_number
        for raw in ("110101199003071234", "12345678", "1234567", "abc", "身份证号待补充"):
            self.assertEqual(len(mask_id_number(raw)), len(raw), raw)


class TestCompanyTools(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.company_tools import _do_query
        self.do_query = _do_query

    def test_success(self):
        from credit_library.models import CompanyInfo
        CompanyInfo.objects.create(
            library=self.lib, company_name="测试公司",
            legal_person="张三",
            unified_social_credit_code="91310000MA1FL12345",
            registered_capital_10k=Decimal("1000.00"),
            company_address="北京市朝阳区",
            business_scope="建设工程施工",
            enterprise_type="1",
            established_at=date(2010, 1, 1),
        )
        result = self.do_query(self.lib.id)
        self.assertEqual(result.result_type, "success")
        self.assertIn("测试公司", result.text_result_for_llm)
        self.assertIn("91310000MA1FL12345", result.text_result_for_llm)

    def test_library_not_found(self):
        result = self.do_query(99999)
        self.assertEqual(result.result_type, "failure")
        self.assertIn("未找到ID", result.text_result_for_llm)

    def test_no_company_info(self):
        result = self.do_query(self.lib.id)
        self.assertEqual(result.result_type, "failure")
        self.assertIn("未找到公司", result.text_result_for_llm)


class TestQualificationTools(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.qualification_tools import _do_query
        self.do_query = _do_query

    def test_empty(self):
        result = self.do_query(self.lib.id)
        self.assertIn("未找到资质", result.text_result_for_llm)

    def test_with_data(self):
        from credit_library.models import Qualification
        Qualification.objects.create(
            library=self.lib, name="建筑工程施工总承包一级",
            number="D123456789", q_type="施工资质",
            valid_from=date(2024, 1, 1), valid_to=date(2027, 1, 1),
            is_enabled=True,
        )
        result = self.do_query(self.lib.id)
        self.assertIn("建筑工程施工总承包一级", result.text_result_for_llm)
        self.assertIn("D123456789", result.text_result_for_llm)

    def test_filter_by_type(self):
        from credit_library.models import Qualification
        Qualification.objects.create(
            library=self.lib, name="设计资质", number="X001",
            q_type="设计资质", valid_from=date(2024, 1, 1),
            valid_to=date(2027, 1, 1), is_enabled=True,
        )
        Qualification.objects.create(
            library=self.lib, name="施工资质", number="S001",
            q_type="施工资质", valid_from=date(2024, 1, 1),
            valid_to=date(2027, 1, 1), is_enabled=True,
        )
        result = self.do_query(self.lib.id, q_type="设计")
        self.assertIn("设计资质", result.text_result_for_llm)
        self.assertNotIn("施工资质", result.text_result_for_llm)


class TestPerformanceTools(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.performance_tools import _do_query
        self.do_query = _do_query

    def test_empty(self):
        result = self.do_query(self.lib.id)
        self.assertIn("未找到业绩", result.text_result_for_llm)

    def test_with_data(self):
        from credit_library.models import Performance
        Performance.objects.create(
            library=self.lib, contract_name="某大楼施工总承包",
            party_a_name="某单位", contract_amount_10k=Decimal("5000.00"),
            project_status="1",
        )
        result = self.do_query(self.lib.id)
        self.assertIn("某大楼施工总承包", result.text_result_for_llm)

    def test_include_files_false_strips_urls(self):
        """include_files=False 只留硬事实，不渲染业绩证明图片 URL。

        背景：同章已注入 [[Mn]] 占位清单时，system prompt 明令禁止输出任何
        http/https 图片链接；业绩文本段若仍带真实预签名 URL（7 天后失效），
        与该指令直接冲突，模型照抄即产出死链。
        """
        from credit_library.models import Performance
        from dvadmin.system.models import FileList
        file = FileList.objects.create(
            name="中标通知书.pdf",
            file_url="https://files.example.com/notice.pdf",
            md5sum="test-md5", size="1",
        )
        Performance.objects.create(
            library=self.lib, contract_name="某大楼施工总承包",
            party_a_name="某单位", contract_amount_10k=Decimal("5000.00"),
            project_status="1", file_list=file,
        )
        with_files = self.do_query(self.lib.id).text_result_for_llm
        self.assertIn("业绩证明", with_files)
        self.assertIn("https://files.example.com/notice.pdf", with_files)
        without_files = self.do_query(
            self.lib.id, include_files=False).text_result_for_llm
        # 硬事实保留
        self.assertIn("某大楼施工总承包", without_files)
        self.assertIn("甲方", without_files)
        self.assertIn("签订日期", without_files)
        # URL 与图片行剔除
        self.assertNotIn("业绩证明", without_files)
        self.assertNotIn("https://", without_files)


class TestFinanceTools(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.finance_tools import _do_query
        self.do_query = _do_query

    def test_empty(self):
        result = self.do_query(self.lib.id)
        self.assertIn("未找到财务", result.text_result_for_llm)

    def test_with_data(self):
        from credit_library.models import FinanceFile
        FinanceFile.objects.create(
            library=self.lib, file_name="2024年审计报告",
            file_type="1", certificate_no="SJ2024001",
        )
        result = self.do_query(self.lib.id)
        self.assertIn("2024年审计报告", result.text_result_for_llm)


class TestStaffTools(TransactionTestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.staff_tools import _do_query
        self.do_query = _do_query

    def test_empty(self):
        result = self.do_query(self.lib.id)
        self.assertIn("未找到人员", result.text_result_for_llm)

    def test_with_data_id_card_masked(self):
        """身份证号必须脱敏后才渲染进 tool 输出（该输出直接回传给外部 LLM）。

        旧断言 `assertIn("110101199001011234", ...)` +
        `assertNotIn("********", ...)` 编码的是"原样输出完整号码"的旧行为，
        已随之改为断言脱敏结果。
        """
        from credit_library.models import Staff
        Staff.objects.create(
            library=self.lib, name="李四",
            id_number="110101199001011234",
            gender="1", position="项目经理",
        )
        result = self.do_query(self.lib.id)
        out = result.text_result_for_llm
        self.assertIn("李四", out)
        self.assertNotIn("110101199001011234", out, "身份证号原文不得进 LLM 出参")
        self.assertIn("110101********1234", out)

    def test_text_output_masks_id_number(self):
        """query_staff_text（阶段1 材料组装直调）与工具层共用同一脱敏策略。"""
        from credit_library.models import Staff
        from zhibiao.copilot_tools.staff_tools import query_staff_text
        Staff.objects.create(
            library=self.lib, name="李四",
            id_number="110101199003071234",
            gender="1", position="项目经理",
        )
        out = query_staff_text(self.lib.id)
        self.assertIn("李四", out)
        self.assertNotIn("110101199003071234", out, "身份证号原文不得进 LLM 出参")
        self.assertIn("110101********1234", out)

    def test_filter_by_position(self):
        from credit_library.models import Staff
        Staff.objects.create(
            library=self.lib, name="项目经理甲",
            id_number="110101199001011235",
            gender="1", position="项目经理",
        )
        Staff.objects.create(
            library=self.lib, name="技术员乙",
            id_number="110101199001011236",
            gender="0", position="技术员",
        )
        result = self.do_query(self.lib.id, positions="项目经理")
        self.assertIn("项目经理甲", result.text_result_for_llm)
        self.assertNotIn("技术员乙", result.text_result_for_llm)


class TestHonorTools(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.honor_tools import _do_query
        self.do_query = _do_query

    def test_empty(self):
        result = self.do_query(self.lib.id)
        self.assertIn("未找到荣誉", result.text_result_for_llm)

    def test_with_data(self):
        from credit_library.models import HonorCertificate
        HonorCertificate.objects.create(
            library=self.lib, name="鲁班奖", number="LB2024001",
            h_type="工程奖项", valid_from=date(2024, 1, 1),
            valid_to=date(2027, 1, 1), is_enabled=True,
        )
        result = self.do_query(self.lib.id)
        self.assertIn("鲁班奖", result.text_result_for_llm)


class TestPatentTools(TestCase):
    def setUp(self):
        from credit_library.models import CreditLibrary
        self.lib = CreditLibrary.objects.create(name="测试资信库")
        from zhibiao.copilot_tools.patent_tools import _do_query
        self.do_query = _do_query

    def test_empty(self):
        result = self.do_query(self.lib.id)
        self.assertIn("未找到专利", result.text_result_for_llm)

    def test_with_data(self):
        from credit_library.models import Patent
        Patent.objects.create(
            library=self.lib, name="一种施工方法",
            patent_no="ZL20241000001", certificate_type="发明专利",
            valid_from=date(2024, 1, 1), valid_to=date(2044, 1, 1),
            is_enabled=True,
        )
        result = self.do_query(self.lib.id)
        self.assertIn("一种施工方法", result.text_result_for_llm)
        self.assertIn("ZL20241000001", result.text_result_for_llm)


class TestTextDirectQueries(TestCase):
    """query_*_text 确定性直查(两阶段写作阶段1 材料组装用)。"""

    def _make_lib(self, *factories):
        from credit_library.models import CreditLibrary
        lib = CreditLibrary.objects.create(name="text-测试库")
        for make in factories:
            make(lib)
        return lib.id

    def test_company_text(self):
        from zhibiao.copilot_tools.company_tools import query_company_basic_text
        from credit_library.models import CompanyInfo

        def mk(lib):
            CompanyInfo.objects.create(
                library=lib, company_name="某某建设集团", legal_person="张三",
                unified_social_credit_code="91310000MA1FL12345",
                registered_capital_10k=Decimal("1000.00"),
                enterprise_type="2", established_at=date(2010, 1, 1))

        self.assertIn("某某建设集团", query_company_basic_text(self._make_lib(mk)))
        self.assertIn("未找到", query_company_basic_text(999999))

    def test_company_basic_section(self):
        """query_company_basic_section：两标共用的企业基本信息 prompt 段。

        全章节无条件注入的统一口径：有数据 → 带标题的 prompt 段；无 company_id /
        无数据 → 空串（fail-open，不阻断写作）。
        """
        from zhibiao.copilot_tools.company_tools import query_company_basic_section
        from credit_library.models import CompanyInfo

        def mk(lib):
            CompanyInfo.objects.create(
                library=lib, company_name="某某建设集团", legal_person="张三",
                unified_social_credit_code="91310000MA1FL12345",
                registered_capital_10k=Decimal("1000.00"),
                enterprise_type="2", established_at=date(2010, 1, 1))

        section = query_company_basic_section(self._make_lib(mk))
        self.assertIn("企业基本信息", section)
        self.assertIn("某某建设集团", section)
        self.assertNotIn("未找到", section)
        # 无 company_id / 无数据 → 空串
        self.assertEqual(query_company_basic_section(None), "")
        self.assertEqual(query_company_basic_section(self._make_lib()), "")

    def test_qualifications_text(self):
        from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
        from credit_library.models import Qualification

        def mk(lib):
            Qualification.objects.create(
                library=lib, name="建筑工程施工总承包壹级", q_type="施工资质",
                number="D123456789", valid_from=date(2024, 1, 1),
                valid_to=date(2027, 1, 1), is_enabled=True)

        self.assertIn("建筑工程施工总承包壹级", query_qualifications_text(self._make_lib(mk)))

    def test_performance_text(self):
        from zhibiao.copilot_tools.performance_tools import query_performance_text
        from credit_library.models import Performance

        def mk(lib):
            Performance.objects.create(
                library=lib, contract_name="某污水厂扩建工程",
                party_a_name="某单位", contract_amount_10k=Decimal("8000.00"),
                project_status="2")

        self.assertIn("某污水厂扩建工程", query_performance_text(self._make_lib(mk)))

    def test_patents_text(self):
        from zhibiao.copilot_tools.patent_tools import query_patents_text
        from credit_library.models import Patent

        def mk(lib):
            Patent.objects.create(
                library=lib, name="一种污水处理装置", patent_no="ZL202010000000.0",
                certificate_type="实用新型", valid_from=date(2020, 6, 1),
                valid_to=date(2030, 6, 1), is_enabled=True)

        self.assertIn("一种污水处理装置", query_patents_text(self._make_lib(mk)))

    def test_honors_text(self):
        from zhibiao.copilot_tools.honor_tools import query_honors_text
        from credit_library.models import HonorCertificate

        def mk(lib):
            HonorCertificate.objects.create(
                library=lib, name="某省科技进步奖", number="2020-001",
                h_type="科技进步奖", valid_from=date(2020, 1, 1),
                valid_to=date(2023, 1, 1), is_enabled=True)

        self.assertIn("某省科技进步奖", query_honors_text(self._make_lib(mk)))

    def test_finance_text(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        from credit_library.models import FinanceFile

        def mk(lib):
            FinanceFile.objects.create(
                library=lib, file_name="2023年度审计报告", file_type="1",
                certificate_no="SJ2023001", is_enabled=True)

        self.assertIn("2023年度审计报告", query_finance_text(self._make_lib(mk)))


class TestFinanceFileTypeFilter(TestCase):
    """回归点：file_type 存 choices key '1'，按中文 label 过滤原先恒返回 0 条。"""

    def setUp(self):
        from credit_library.models import CreditLibrary, FinanceFile
        self.lib = CreditLibrary.objects.create(name="财务过滤测试库")
        FinanceFile.objects.create(library=self.lib, file_name="审计报告A", file_type="1")
        FinanceFile.objects.create(library=self.lib, file_name="纳税证明B", file_type="5")

    def test_filter_by_chinese_label_matches(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        out = query_finance_text(self.lib.id, "审计报告")
        self.assertIn("审计报告A", out)
        self.assertNotIn("纳税证明B", out)

    def test_filter_by_key_still_works(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        self.assertIn("审计报告A", query_finance_text(self.lib.id, "1"))

    def test_no_filter_returns_all(self):
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        out = query_finance_text(self.lib.id)
        self.assertIn("审计报告A", out)
        self.assertIn("纳税证明B", out)

    def test_unmatched_type_does_not_return_all(self):
        """review FIX 3：typo / 其他材料库的取值（如 '银行资信证明'）原先匹配不到任何 key
        时会静默跳过过滤、返回全部财务行，调用方拿到「自信但范围错误」的数据且无信号。
        现在应与零行路径同样返回 未找到…（类型: …）。"""
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        out = query_finance_text(self.lib.id, "银行资信证明")
        self.assertIn("未找到", out)
        self.assertIn("银行资信证明", out)
        self.assertNotIn("审计报告A", out)
        self.assertNotIn("纳税证明B", out)

    def test_blank_needle_does_not_fan_out(self):
        """review FIX 4：纯空白 needle 会先 strip 成 ''，而 '' in label 对每个 label 恒真，
        退化成「全部 key 的 OR」——不但不是过滤，还会漏掉 file_type 为空的行。"""
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        out = query_finance_text(self.lib.id, "   ")
        self.assertIn("未找到", out)
        self.assertNotIn("审计报告A", out)
        self.assertNotIn("纳税证明B", out)

    def test_single_char_needle_does_not_fan_out(self):
        """review FIX 4：单字符 needle '表' 原先命中 资产负债表/利润表/现金流量表 三个 key，
        把精确过滤放大成近乎全量。含 2 字符以上才允许双向包含匹配。"""
        from credit_library.models import FinanceFile
        from zhibiao.copilot_tools.finance_tools import query_finance_text
        FinanceFile.objects.create(
            library=self.lib, file_name="资产负债表C", file_type="2",
        )
        out = query_finance_text(self.lib.id, "表")
        self.assertIn("未找到", out)
        self.assertNotIn("资产负债表C", out)
        self.assertNotIn("审计报告A", out)
        self.assertNotIn("纳税证明B", out)


class TestOtherMaterialTools(TestCase):
    def setUp(self):
        from datetime import date
        from credit_library.models import CreditLibrary, OtherMaterial
        self.lib = CreditLibrary.objects.create(name="其他材料测试库")
        OtherMaterial.objects.create(
            library=self.lib, title="一般纳税人证明.png", number="001", o_type="其他",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        OtherMaterial.objects.create(
            library=self.lib, title="型式试验合格证书", number="", o_type="质量检测报告类",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            content="报告编号：00901-22TAS01P28D32-30097",
        )

    def test_returns_all_materials(self):
        from zhibiao.copilot_tools.other_material_tools import query_other_materials_text
        out = query_other_materials_text(self.lib.id)
        self.assertIn("一般纳税人证明", out)
        self.assertIn("型式试验合格证书", out)

    def test_filter_by_o_type(self):
        from zhibiao.copilot_tools.other_material_tools import query_other_materials_text
        out = query_other_materials_text(self.lib.id, "质量检测报告类")
        self.assertIn("型式试验合格证书", out)
        self.assertNotIn("一般纳税人证明", out)

    def test_missing_library_message(self):
        from zhibiao.copilot_tools.other_material_tools import query_other_materials_text
        self.assertIn("未找到", query_other_materials_text(999999))


class TestResultTruncation(TransactionTestCase):
    """回归点：无过滤全量返回实测 65334 字符（约 21.8k tokens）。

    用 TransactionTestCase 而非 TestCase：query_staff_text 内部的
    close_old_connections() 会关掉 TestCase 的未提交事务连接（既有的
    TestStaffTools 同样为此使用 TransactionTestCase）。
    """

    def setUp(self):
        from datetime import date
        from credit_library.models import CreditLibrary, Qualification
        self.lib = CreditLibrary.objects.create(name="截断测试库")
        for i in range(60):
            Qualification.objects.create(
                library=self.lib, name=f"证书{i}", number=f"N{i}",
                q_type="体系认证", valid_from=date(2020, 1, 1),
                valid_to=date(2099, 1, 1),
            )

    def test_qualifications_capped(self):
        from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
        out = query_qualifications_text(self.lib.id)
        self.assertLessEqual(len(out), 9000)
        self.assertIn("共 60 条", out)

    def test_staff_capped(self):
        from datetime import date
        from credit_library.models import Staff
        for i in range(60):
            Staff.objects.create(
                library=self.lib, name=f"员工{i}", id_number="110101199003071234",
                position="项目经理",
            )
        from zhibiao.copilot_tools.staff_tools import query_staff_text
        out = query_staff_text(self.lib.id)
        self.assertLessEqual(len(out), 9000)
        self.assertIn("共 60 条", out)


class TestCharBoundTruncation(TestCase):
    """review FIX 1：上面的 TestResultTruncation 是**空跑**的字符上限测试。

    它的合成数据每条只有 ~68 字符，50 条切片合计仅 ~4047 字符，远低于 _MAX_CHARS=8000，
    因此把 `body[:_MAX_CHARS]` 整行删掉也照样绿——真正被断言的只有 `共 60 条`（条数上限）。
    这里改用「单条就足够长」的数据（每条 ~270 字符），让 50 条合计 ~13.5k 字符，
    从而 8000 字符上限必然先于 50 条上限咬住。

    review FIX 5 后语义变化：上限现在由 join_within_budget 整条取舍实现，
    装不下的一条整条丢弃，故表头里的「已列出前 N 条」是**实际返回条数**
    （可能低于条数上限 50），而不再是查询到的页大小。
    """

    def _assert_capped_whole(self, out, *, total, max_chars, max_items):
        """公共断言：表头自洽、正文不超预算、确实被字符上限（而非条数上限）咬住。"""
        listed = out.count("【")
        self.assertIn(f"共 {total} 条，已列出前 {listed} 条。\n\n", out)
        self.assertGreaterEqual(listed, 1)              # 非空跑
        self.assertLess(listed, max_items)              # 字符上限先咬住
        header = f"共 {total} 条，已列出前 {listed} 条。\n\n"
        self.assertTrue(out.startswith(header))
        self.assertLessEqual(len(out) - len(header), max_chars)
        _assert_links_whole(self, out)

    def test_other_materials_char_capped(self):
        """单条 200 字符 content（工具内 content[:200] 之后仍是 200），50 条约 13.8k 字符。"""
        from credit_library.models import CreditLibrary, OtherMaterial
        from zhibiao.copilot_tools.other_material_tools import (
            _MAX_CHARS, _MAX_ITEMS, query_other_materials_text,
        )
        lib = CreditLibrary.objects.create(name="字符上限-其他材料")
        for i in range(60):
            OtherMaterial.objects.create(
                library=lib, title=f"材料{i}", number=f"NO{i}",
                o_type="质量检测报告类", content="报告编号：" + "A" * 250,
                valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            )
        out = query_other_materials_text(lib.id)
        self._assert_capped_whole(
            out, total=60, max_chars=_MAX_CHARS, max_items=_MAX_ITEMS)

    def test_qualifications_char_capped(self):
        """单条 name 200 字符，50 条约 13.6k 字符。"""
        from credit_library.models import CreditLibrary, Qualification
        from zhibiao.copilot_tools.qualification_tools import (
            _MAX_CHARS, _MAX_ITEMS, query_qualifications_text,
        )
        lib = CreditLibrary.objects.create(name="字符上限-资质")
        for i in range(60):
            Qualification.objects.create(
                library=lib, name="超长资质名称" * 33 + f"-{i}", number=f"N{i}",
                q_type="体系认证", valid_from=date(2020, 1, 1),
                valid_to=date(2099, 1, 1),
            )
        out = query_qualifications_text(lib.id)
        self._assert_capped_whole(
            out, total=60, max_chars=_MAX_CHARS, max_items=_MAX_ITEMS)

    def test_finance_char_capped(self):
        """review FIX 2：finance 原先只有条数上限。单条 file_name 200 字符 + 数百字符的
        MinIO 预签名 URL（真实场景），50 条约 13k 字符。"""
        from credit_library.models import CreditLibrary, FinanceFile
        from dvadmin.system.models import FileList
        from zhibiao.copilot_tools.finance_tools import (
            _MAX_CHARS, _MAX_ITEMS, query_finance_text,
        )
        lib = CreditLibrary.objects.create(name="字符上限-财务")
        for i in range(60):
            # 真实场景：每条内嵌一个数百字符的预签名 URL
            f = FileList.objects.create(
                name=f"财务{i}.pdf",
                file_url="https://minio.example.com/zd-media/files/finance/"
                         f"report-{i}.pdf?X-Amz-Algorithm=AWS4-HMAC-SHA256"
                         "&X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20260911"
                         "%2Fcn-north-1%2Fs3%2Faws4_request&X-Amz-Signature="
                         + "a" * 64,
                md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
            )
            FinanceFile.objects.create(
                library=lib, file_name="财务文件" * 50, file_type="2",
                certificate_no=f"NO{i}", is_enabled=True, file_list=f,
            )
        out = query_finance_text(lib.id)
        self.assertGreaterEqual(out.count("![]("), 1)   # 断言非空跑：确有附件链接
        self._assert_capped_whole(
            out, total=60, max_chars=_MAX_CHARS, max_items=_MAX_ITEMS)


class TestJoinWithinBudget(TestCase):
    """join_within_budget 契约：整条取舍，绝不切断单条。"""

    def test_all_parts_when_budget_ample(self):
        from zhibiao.copilot_tools.base import join_within_budget
        parts = ["【A】x", "【B】y"]
        # total == len(parts) → 无表头
        self.assertEqual(join_within_budget(parts, 2, 1000), "【A】x\n\n【B】y")

    def test_header_when_total_exceeds_parts(self):
        from zhibiao.copilot_tools.base import join_within_budget
        out = join_within_budget(["【A】x"], 7, 1000)
        self.assertEqual(out, "共 7 条，已列出前 1 条。\n\n【A】x")

    def test_straddling_item_dropped_whole(self):
        from zhibiao.copilot_tools.base import join_within_budget
        parts = ["AAAA", "BBBB", "CCCC"]
        # 4 + 2 + 4 = 10 正好装下前两条；第三条装不下 → 整条丢弃。
        # FIX 2 后表头判据是 total > 实际列出条数：total=3 > 2，确实省略了条目，
        # 就必须报表头（旧判据 total > len(parts) 在这一格漏报）。
        out = join_within_budget(parts, 3, 10)
        self.assertEqual(out, "共 3 条，已列出前 2 条。\n\nAAAA\n\nBBBB")
        self.assertNotIn("CCCC", out)

    def test_header_reports_actually_listed_count(self):
        from zhibiao.copilot_tools.base import join_within_budget
        parts = ["A" * 10, "B" * 10, "C" * 10]
        out = join_within_budget(parts, 9, 22)   # 10 + 2 + 10 = 22 恰好两条
        self.assertTrue(out.startswith("共 9 条，已列出前 2 条。\n\n"))
        self.assertNotIn("C" * 10, out)

    def test_empty_parts(self):
        from zhibiao.copilot_tools.base import join_within_budget
        self.assertEqual(join_within_budget([], 0, 100), "")
        self.assertEqual(join_within_budget([], 3, 100), "共 3 条，已列出前 0 条。\n\n")

    def test_link_never_split_by_budget(self):
        """预算切点落在链接中间时，整条丢弃而非切断 URL。"""
        from zhibiao.copilot_tools.base import join_within_budget
        url = "https://minio/x?" + "a" * 60
        parts = [f"【材料{i}】\n  - 文件: ![]( {url} )" for i in range(3)]
        # 单条 97 字符：预算 100 恰好只装下第一条，后两条整条丢弃。
        # FIX 2 后 total=3 > 实际列出 1 条 → 必须带表头。
        out = join_within_budget(parts, 3, 100)
        self.assertEqual(out, "共 3 条，已列出前 1 条。\n\n" + parts[0])
        self.assertNotIn("材料1", out)
        _assert_links_whole(self, out)


class TestCharBoundTruncationKeepsLinksWhole(TestCase):
    """review FIX 5：字符上限原先切 join 后的整串（body[:8000]），会把最后一条从
    中间切断——生产上就是切断 ![]( <预签名URL> )。截断的 URL 比省略更糟：它看起来
    是格式完好的图片链接，模型会照抄进标书。现在由 join_within_budget 整条取舍。
    """

    def test_realistic_library_no_url_cut(self):
        """生产库 1 有 308 条资质、每条内嵌预签名 URL；~15-25 条即触顶 8000 字符。"""
        from credit_library.models import CreditLibrary, Qualification
        from dvadmin.system.models import FileList
        from zhibiao.copilot_tools.qualification_tools import (
            _MAX_CHARS, _MAX_ITEMS, query_qualifications_text,
        )
        lib = CreditLibrary.objects.create(name="截断-URL完整性")
        for i in range(60):
            f = FileList.objects.create(
                name=f"证书{i}.pdf",
                file_url="https://minio.example.com/zd-media/media/files/"
                         f"qualification/cert-{i}.pdf?X-Amz-Algorithm=AWS4-HMAC-SHA256"
                         "&X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20260911"
                         "%2Fcn-north-1%2Fs3%2Faws4_request&X-Amz-Signature="
                         + "a" * 64,
                md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
            )
            Qualification.objects.create(
                library=lib, name=f"建筑业企业资质证书（第{i}批）", number=f"N{i}",
                q_type="体系认证", valid_from=date(2020, 1, 1),
                valid_to=date(2099, 1, 1), file_list=f, is_enabled=True,
            )
        out = query_qualifications_text(lib.id)
        self.assertIn("共 60 条", out)
        self.assertGreaterEqual(out.count("![]("), 1)    # 断言非空跑：确有链接
        listed = out.count("【")
        self.assertLess(listed, _MAX_ITEMS)             # 字符上限先咬住
        header = f"共 60 条，已列出前 {listed} 条。\n\n"
        self.assertTrue(out.startswith(header))
        self.assertLessEqual(len(out) - len(header), _MAX_CHARS)
        _assert_links_whole(self, out)

    def test_single_oversized_item_dropped_not_cut(self):
        """单条就超过整个预算时整条丢弃；旧实现必然把它从中间切断。"""
        from credit_library.models import CreditLibrary, Qualification
        from dvadmin.system.models import FileList
        from zhibiao.copilot_tools.qualification_tools import query_qualifications_text
        lib = CreditLibrary.objects.create(name="截断-单条超预算")
        f = FileList.objects.create(
            name="超长.pdf", file_url="https://minio/x?" + "b" * 9000,
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        Qualification.objects.create(
            library=lib, name="超长链接资质证书", number="N1", q_type="体系认证",
            valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            file_list=f, is_enabled=True,
        )
        out = query_qualifications_text(lib.id)
        # 9000 字符的单条装不进 8000 预算 → 整条丢弃，而不是返回半个 URL
        self.assertNotIn("![](", out)
        _assert_links_whole(self, out)


class TestIncludeFilesUnifiedStripping(TestCase):
    """include_files=False 统一回归：所有资信文本段只留硬事实，不渲染附件 URL。

    背景：技术标/商务标在 has_digest 章节的 system prompt 明令「严禁输出任何
    http/https 图片链接」，阶段1 注入的各资信文本段若仍带真实预签名 URL
    （7 天后失效），与该指令直接冲突，模型照抄即产出死链。各工具默认
    include_files=True 保持工具层行为不变；写作者侧经
    _collect_credit_sections(with_files=...)（技术标）与 copilot_writer._stage1
    （商务标，企业基本信息）统一关闭。
    """

    URL = "https://files.example.com/cred.pdf"

    # (类目, 模块路径, 查询函数名, URL 关闭后仍应保留的硬事实锚点)
    _CASES = [
        ("company", "zhibiao.copilot_tools.company_tools",
         "query_company_basic_text", "某某建设集团"),
        ("qualification", "zhibiao.copilot_tools.qualification_tools",
         "query_qualifications_text", "建筑工程施工总承包壹级"),
        ("performance", "zhibiao.copilot_tools.performance_tools",
         "query_performance_text", "某大楼施工总承包"),
        ("personnel", "zhibiao.copilot_tools.staff_tools",
         "query_staff_text", "李四"),
        ("patents", "zhibiao.copilot_tools.patent_tools",
         "query_patents_text", "一种污水处理装置"),
        ("honors", "zhibiao.copilot_tools.honor_tools",
         "query_honors_text", "某省科技进步奖"),
        ("finance", "zhibiao.copilot_tools.finance_tools",
         "query_finance_text", "2024年审计报告"),
    ]

    def setUp(self):
        from credit_library.models import (
            CompanyInfo, CreditLibrary, FinanceFile, HonorCertificate,
            Patent, Performance, Qualification, Staff,
        )
        from dvadmin.system.models import FileList

        self.lib = CreditLibrary.objects.create(name="URL统一回归库")
        f = FileList.objects.create(
            name="cred.pdf", file_url=self.URL,
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        CompanyInfo.objects.create(
            library=self.lib, company_name="某某建设集团", legal_person="张三",
            established_at=date(2015, 1, 1),
            unified_social_credit_code="91320000TESTUSCC0X",
            enterprise_type="1", file_list=f)
        Qualification.objects.create(
            library=self.lib, name="建筑工程施工总承包壹级", q_type="施工资质",
            number="D123", valid_from=date(2024, 1, 1), valid_to=date(2027, 1, 1),
            file_list=f, is_enabled=True)
        Performance.objects.create(
            library=self.lib, contract_name="某大楼施工总承包",
            party_a_name="某单位", contract_amount_10k=Decimal("5000.00"),
            project_status="1", file_list=f)
        Staff.objects.create(
            library=self.lib, name="李四", id_number="110101199003071234",
            position="项目经理", id_card_front=f, is_enabled=True)
        Patent.objects.create(
            library=self.lib, name="一种污水处理装置",
            patent_no="ZL202010000000.0", certificate_type="实用新型",
            valid_from=date(2020, 6, 1), valid_to=date(2030, 6, 1),
            file_list=f, is_enabled=True)
        HonorCertificate.objects.create(
            library=self.lib, name="某省科技进步奖", number="H001",
            h_type="科技奖项", valid_from=date(2023, 1, 1), valid_to=date(2028, 1, 1),
            file_list=f, is_enabled=True)
        FinanceFile.objects.create(
            library=self.lib, file_name="2024年审计报告", file_type="1",
            certificate_no="SJ2024001", file_list=f)

    def test_default_keeps_url(self):
        """默认 include_files=True：URL 照常渲染，工具层既有行为不变。"""
        from importlib import import_module

        for category, mod, fn, anchor in self._CASES:
            with self.subTest(category=category):
                query = getattr(import_module(mod), fn)
                out = query(self.lib.id)
                self.assertIn(anchor, out, category)
                self.assertIn(self.URL, out, category)

    def test_include_files_false_strips_url(self):
        """include_files=False：硬事实保留，附件 URL 与图片语法整体剔除。"""
        from importlib import import_module

        for category, mod, fn, anchor in self._CASES:
            with self.subTest(category=category):
                query = getattr(import_module(mod), fn)
                out = query(self.lib.id, include_files=False)
                self.assertIn(anchor, out, category)
                self.assertNotIn(self.URL, out, category)
                self.assertNotIn("![](", out, category)
                _assert_links_whole(self, out)
