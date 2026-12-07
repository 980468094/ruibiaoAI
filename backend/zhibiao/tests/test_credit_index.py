"""credit_index 单元测试：材料归一化、名称去噪、索引缓存。"""
from datetime import date
from unittest.mock import patch

from django.test import TestCase

from credit_library.models import (
    CreditLibrary, CompanyInfo, Qualification, OtherMaterial, FinanceFile,
    Staff, StaffCertificate, Performance, HonorCertificate, Patent,
)
from dvadmin.system.models import FileList
from zhibiao.copilot_tools.credit_index import (
    build_index, clear_index_cache, _denoise_title, _CACHE,
)


class TestDenoiseTitle(TestCase):
    def test_strips_image_extension(self):
        self.assertEqual(_denoise_title("一般纳税人证明.png"), "一般纳税人证明")

    def test_strips_pdf_extension(self):
        self.assertEqual(_denoise_title("2023年财务审计报告.pdf"), "2023年财务审计报告")

    def test_strips_batch_suffix(self):
        self.assertEqual(_denoise_title("试验合格证书]6"), "试验合格证书")

    def test_strips_both(self):
        self.assertEqual(_denoise_title("型式试验报告]12.png"), "型式试验报告")

    def test_leaves_clean_title_untouched(self):
        self.assertEqual(_denoise_title("质量管理体系认证证书"), "质量管理体系认证证书")

    def test_empty(self):
        self.assertEqual(_denoise_title(""), "")


class TestBuildIndex(TestCase):
    def setUp(self):
        clear_index_cache()
        self.lib = CreditLibrary.objects.create(name="测试资信库")

    def _company(self, **kw):
        defaults = dict(
            library=self.lib, company_name="测试公司", legal_person="张三",
            established_at=date(2020, 1, 1), unified_social_credit_code="91110000MA0000000X",
            enterprise_type="2",
        )
        defaults.update(kw)
        return CompanyInfo.objects.create(**defaults)

    def test_empty_for_missing_library(self):
        self.assertEqual(build_index(999999), [])

    def test_empty_for_falsy_company_id(self):
        self.assertEqual(build_index(0), [])

    def test_company_item_key_and_category(self):
        self._company()
        items = build_index(self.lib.id)
        company = [i for i in items if i.category == "company"]
        self.assertEqual(len(company), 1)
        self.assertTrue(company[0].key.startswith("company:"))
        self.assertEqual(company[0].title, "测试公司")

    def test_qualification_denoised_and_keyed(self):
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="ISO9001质量管理体系", valid_from=date(2023, 1, 1),
            valid_to=date(2027, 1, 1),
        )
        items = build_index(self.lib.id)
        quals = [i for i in items if i.category == "qualification"]
        self.assertEqual(len(quals), 1)
        self.assertTrue(quals[0].key.startswith("qualification:"))
        self.assertEqual(quals[0].title, "质量管理体系认证证书")
        self.assertIn("质量管理体系认证证书", quals[0].search_text)

    def test_other_material_included_with_denoised_title(self):
        OtherMaterial.objects.create(
            library=self.lib, title="一般纳税人证明.png", number="001",
            o_type="其他", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            content="国家税务总局证明",
        )
        items = build_index(self.lib.id)
        others = [i for i in items if i.category == "other_material"]
        self.assertEqual(len(others), 1)
        self.assertEqual(others[0].title, "一般纳税人证明")
        self.assertTrue(others[0].key.startswith("other_material:"))

    def test_finance_type_label_reverse_lookup(self):
        """file_type 存 key '1'，type_label 必须是中文 '审计报告'。"""
        FinanceFile.objects.create(
            library=self.lib, file_name="2023年财务审计报告.pdf", file_type="1",
        )
        items = build_index(self.lib.id)
        fins = [i for i in items if i.category == "finance"]
        self.assertEqual(len(fins), 1)
        self.assertEqual(fins[0].type_label, "审计报告")
        self.assertEqual(fins[0].title, "2023年财务审计报告")
        self.assertIn("审计报告", fins[0].search_text)

    def test_content_excerpt_capped_at_200(self):
        OtherMaterial.objects.create(
            library=self.lib, title="检测报告", number="",
            o_type="质量检测报告类", valid_from=date(2020, 1, 1),
            valid_to=date(2099, 1, 1), content="报告编号：00901 " * 100,
        )
        items = build_index(self.lib.id)
        other = [i for i in items if i.category == "other_material"][0]
        self.assertLessEqual(len(other.content_excerpt), 200)
        self.assertIn("报告编号", other.search_text)

    def test_personnel_item_from_staff(self):
        """人员必须有独立条目（原先只有 staff_certificate 间接暴露）。"""
        Staff.objects.create(
            library=self.lib, name="李四", id_number="110101199001011234",
            position="项目经理", bidder_identity="2",
        )
        items = build_index(self.lib.id)
        persons = [i for i in items if i.category == "personnel"]
        self.assertEqual(len(persons), 1)
        self.assertTrue(persons[0].key.startswith("personnel:"))
        self.assertEqual(persons[0].title, "李四")
        self.assertIn("项目经理", persons[0].search_text)

    def test_personnel_bidder_identity_label(self):
        """bidder_identity 存 key '2'，purpose 必须是中文 '授权代表'。"""
        Staff.objects.create(
            library=self.lib, name="王五", id_number="110101199001011235",
            position="技术负责人", bidder_identity="3",
        )
        items = build_index(self.lib.id)
        person = [i for i in items if i.category == "personnel"][0]
        self.assertEqual(person.purpose, "法人")
        self.assertIn("法人", person.search_text)

    def test_personnel_id_number_masked(self):
        """人员条目的 number 会随资信材料清单注入章节 prompt，必须是脱敏号码。

        旧行为是把 s.id_number 原样塞进 number；该字段随后进入发往外部 LLM 的
        prompt。标书正文引用的是随附的身份证扫描件，模型不需要号码原文。
        """
        Staff.objects.create(
            library=self.lib, name="李四", id_number="110101199003071234",
            position="项目经理", bidder_identity="2",
        )
        items = build_index(self.lib.id)
        person = [i for i in items if i.category == "personnel"][0]
        self.assertEqual(person.number, "110101********1234")
        # 原文不得出现在条目任何进 prompt 的字段里
        self.assertNotIn("110101199003071234", person.number)
        self.assertNotIn("110101199003071234", person.search_text)

    def test_personnel_file_urls_not_masked(self):
        """只脱敏号码本身；身份证/社保是扫描件链接，必须原样可用。"""
        fl = FileList.objects.create(
            name="idcard.jpg",
            file_url="https://minio.example.com/zd-media/media/files/idcard.jpg",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        Staff.objects.create(
            library=self.lib, name="李四", id_number="110101199003071234",
            position="项目经理", bidder_identity="2", id_card_front=fl,
        )
        items = build_index(self.lib.id)
        person = [i for i in items if i.category == "personnel"][0]
        self.assertIn("media/files/idcard.jpg", person.file_url)
        self.assertNotIn("*", person.file_url)

    def test_all_nine_categories_emitted(self):
        """九类齐全的回归护栏：漏掉任何一个 builder 都会在此失败。"""
        self._company()
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="ISO9001质量管理体系", valid_from=date(2023, 1, 1),
            valid_to=date(2027, 1, 1),
        )
        staff = Staff.objects.create(
            library=self.lib, name="李四", id_number="110101199001011234",
            position="项目经理", bidder_identity="2",
        )
        StaffCertificate.objects.create(
            staff=staff, name="注册电气工程师", certificate_type="职业证书",
        )
        Performance.objects.create(
            library=self.lib, contract_name="某某变电站工程", contract_amount_10k=100,
        )
        FinanceFile.objects.create(
            library=self.lib, file_name="2023年财务审计报告.pdf", file_type="1",
        )
        HonorCertificate.objects.create(
            library=self.lib, name="高新技术企业证书", number="GR123",
            h_type="荣誉证书", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
        )
        Patent.objects.create(
            library=self.lib, name="一种变压器散热结构", patent_no="ZL2020",
            certificate_type="发明专利", valid_from=date(2020, 1, 1),
            valid_to=date(2099, 1, 1),
        )
        OtherMaterial.objects.create(
            library=self.lib, title="一般纳税人证明.png", number="001",
            o_type="其他", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            content="国家税务总局证明",
        )
        items = build_index(self.lib.id)
        self.assertGreaterEqual(
            {i.category for i in items},
            {
                "company", "qualification", "personnel", "staff_certificate",
                "performance", "finance", "honor", "patent", "other_material",
            },
        )

    def test_cache_avoids_second_query(self):
        self._company()
        build_index(self.lib.id)
        with self.assertNumQueries(0):
            build_index(self.lib.id)

    def test_cache_get_returns_copy(self):
        """首次返回与缓存命中的返回都必须是副本，下游原地排序不得写穿缓存。"""
        self._company()
        for i, (name, num) in enumerate((("甲证书", "A1"), ("乙证书", "A2"))):
            Qualification.objects.create(
                library=self.lib, name=name, number=num, q_type=f"T{i}",
                valid_from=date(2023, 1, 1), valid_to=date(2027, 1, 1),
            )

        def cached_keys():
            return [i.key for i in _CACHE[self.lib.id][1]]

        first = build_index(self.lib.id)
        baseline = cached_keys()
        self.assertEqual([i.key for i in first], baseline)

        second = build_index(self.lib.id)
        self.assertIsNot(first, second)                  # 首次返回也非缓存本体
        self.assertIsNot(second, _CACHE[self.lib.id][1])  # 命中返回新副本

        # 模拟 Task 2/4 的原地 rerank：倒序排序真的会改变顺序
        first.sort(key=lambda i: i.key, reverse=True)
        second.sort(key=lambda i: i.key, reverse=True)
        self.assertNotEqual([i.key for i in second], baseline)

        self.assertEqual(cached_keys(), baseline, "缓存本体顺序被调用方写穿")
        third = build_index(self.lib.id)
        self.assertIsNot(third, second)
        self.assertEqual([i.key for i in third], baseline)

    def test_clear_cache_forces_refetch(self):
        self._company()
        build_index(self.lib.id)
        clear_index_cache()
        # 清缓存后必须重新查库：1 次 CreditLibrary + 9 个 builder 各 1 次 = 10
        # （select_related 只加 JOIN 不加查询，故未因 FIX 2 变动；
        #   由 9 升到 10 是因为 FIX 1 新增了第 9 个 builder _personnel_items。）
        with self.assertNumQueries(10):
            build_index(self.lib.id)

    def test_attached_files_do_not_add_queries(self):
        """N+1 回归护栏：每条记录都挂上真实附件后，查询数不得随附件条数增长。

        9 个 builder 各自带了 select_related（8 个 file_list + 人员那类的
        social_security_file / id_card_front / id_card_back 三个 FK），把附件
        JOIN 进主查询。若任何一个 select_related 被删掉，读取 file_url 时
        Django 会为每一行单独发一次 SELECT，查询数从 10 涨到 10+N，本条断言
        立刻失败——这正是上个修复波次手工量到的 379 次 FileList 查询。

        10 = 1 次 CreditLibrary.objects.get + 9 个 builder 各 1 次 filter()。
        附件只让 JOIN 变宽，不增加查询次数，所以这个数字必须不随附件增长。

        注意 get_file_url 被替换成只读 file_url 属性的桩函数：真实实现在
        取到非空 URL 后会调 dispatch.get_system_config_values("file_storage
        .file_engine")，而测试环境下 dispatch_db_type 是 memory、settings
        .SYSTEM_CONFIG 为空，于是每次调用都重新查一遍 zd_system_config——
        实测每个挂附件的条目多 1 次查询（正是此处 20 而非 10 的来源）。那段
        开销与 FK 惰性加载无关，留着会让期望值随夹具条数变化，反而盖住本
        测试要守的"次数恒定"性质。桩函数仍然真实解引用 FK，N+1 依旧被守住。
        """
        fl_a = FileList.objects.create(
            name="cert.pdf", file_url="media/files/a/b/cert.pdf",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        fl_b = FileList.objects.create(
            name="cert2.pdf", file_url="media/files/a/b/cert2.pdf",
            md5sum="d41d8cd98f00b204e9800998ecf8427e", size="100",
        )
        # 覆盖每一个带 file_list 的 builder；同一 builder 挂两条，
        # 去掉 select_related 时会多出 2 次查询，而不是 1 次，更难蒙混通过。
        self._company(file_list=fl_a)
        Qualification.objects.create(
            library=self.lib, name="质量管理体系认证证书", number="00123Q",
            q_type="ISO9001质量管理体系", valid_from=date(2023, 1, 1),
            valid_to=date(2027, 1, 1), file_list=fl_a,
        )
        Qualification.objects.create(
            library=self.lib, name="环境管理体系认证证书", number="00124Q",
            q_type="ISO14001环境管理体系", valid_from=date(2023, 1, 1),
            valid_to=date(2027, 1, 1), file_list=fl_b,
        )
        staff = Staff.objects.create(
            library=self.lib, name="李四", id_number="110101199001011234",
            position="项目经理", bidder_identity="2", social_security_file=fl_a,
        )
        StaffCertificate.objects.create(
            staff=staff, name="注册电气工程师", certificate_type="职业证书",
            file_list=fl_b,
        )
        Performance.objects.create(
            library=self.lib, contract_name="某某变电站工程",
            contract_amount_10k=100, file_list=fl_a,
        )
        FinanceFile.objects.create(
            library=self.lib, file_name="2023年财务审计报告.pdf", file_type="1",
            file_list=fl_b,
        )
        HonorCertificate.objects.create(
            library=self.lib, name="高新技术企业证书", number="GR123",
            h_type="荣誉证书", valid_from=date(2020, 1, 1),
            valid_to=date(2099, 1, 1), file_list=fl_a,
        )
        Patent.objects.create(
            library=self.lib, name="一种变压器散热结构", patent_no="ZL2020",
            certificate_type="发明专利", valid_from=date(2020, 1, 1),
            valid_to=date(2099, 1, 1), file_list=fl_b,
        )
        OtherMaterial.objects.create(
            library=self.lib, title="一般纳税人证明.png", number="001",
            o_type="其他", valid_from=date(2020, 1, 1), valid_to=date(2099, 1, 1),
            content="国家税务总局证明", file_list=fl_a,
        )

        # 桩函数仍解引用 FK（o.file_url 会触发惰性加载），故 N+1 依旧被守住
        def _file_url(obj):
            return getattr(obj, "file_url", "") if obj else ""

        with patch(
            "zhibiao.copilot_tools.credit_index.get_file_url", _file_url
        ):
            items = build_index(self.lib.id)   # 预热缓存，不计入断言
            self.assertTrue(
                any(i.file_url for i in items), "夹具没挂上附件，护栏形同虚设"
            )
            clear_index_cache()
            with self.assertNumQueries(10):
                build_index(self.lib.id)

    def test_disabled_staff_excluded(self):
        """Staff.is_enabled=False 的人员不得进入索引（_personnel_items 的过滤）。"""
        Staff.objects.create(
            library=self.lib, name="在职员工", id_number="110101199001011236",
            position="项目经理", bidder_identity="2", is_enabled=True,
        )
        Staff.objects.create(
            library=self.lib, name="离职员工", id_number="110101199001011237",
            position="项目经理", bidder_identity="2", is_enabled=False,
        )
        items = build_index(self.lib.id)
        persons = [i for i in items if i.category == "personnel"]
        self.assertEqual(len(persons), 1)
        self.assertEqual(persons[0].title, "在职员工")
