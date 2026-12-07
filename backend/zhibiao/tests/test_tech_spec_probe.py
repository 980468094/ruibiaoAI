"""
tech_spec_probe 单元测试

测试技术规范实质内容的确定性探测：
- 缺料识别：技术章节仅有附件指针 → present=False 并给出可见提示
- **零误报回归**：真实招标文件（有规范书）一律 present=True
- 提示串必须单行、不以数字开头（否则会被目录解析当成章节）
"""
import os
import tempfile

from django.test import SimpleTestCase

from zhibiao.services.tech_spec_probe import (
    TechSpecProbe,
    annotated_catalogue,
    build_missing_tech_spec_notice,
    probe_tech_spec,
    probe_tech_spec_file,
)

# 真实案例：task 170 的招标文件结构（技术规范书是未上传的附件）
_MD_SPEC_MISSING = """# 第一章 招标公告
[第五章 货物需求及技术规范 26](#_Toc231458317)

# 第三章 评标办法
| 序号 | 评审项目 | 评分细则 | 得分 |
| 1 | 技术规范响应情况 | 全部满足规范书技术参数和性能指标(含使用环境条件)要求3分 | 3 |
| 2 | 组部件、配套件及材质 | 柜体及母线材质、性能及加工工艺水平 | 9 |

# 第五章 货物需求及技术规范
**一、货物清单**
| 项目名称 | 物资名称 | 规格型号 | 数量 | 单位 |
| 东南大学110kV变电站新建工程 | 110kV三相双绕组油浸自冷式有载调压变压器 | SZ□-25000/110 | 2 | 台 |
**二、技术规范及图纸**
**详见附件-技术规范书、图纸，附后。**
**三、交货方式**
**地面交付（含运输、装卸等全部费用）。**
**四、其他**
中标人中标后三个工作日内向招标人提供中标设备的基础图。

# 第六章 投标文件格式
**3、商务条款偏离表**
"""

# 真实招标文件（磁混凝提标改造）：技术规格书内容完整在正文里
_MD_SPEC_PRESENT_SPEC = """# 磁混凝沉淀池工艺包技术规格书
本节规定了磁混凝沉淀池系统内设备的参数、性能等方面的技术要求。供方应提供符合本规格书
要求的成套设备，包括磁粉投加装置、混凝反应池、沉淀池刮泥机、磁粉回收装置及其配套的
电气控制柜、仪表和管道阀门。磁粉的粒径、含水率与循环使用率应满足系统长期稳定运行的
要求，磁粉回收率不得低于百分之九十九。混凝反应池的搅拌机应采用变频调速，桨叶材质为
不锈钢，轴封采用机械密封并具备可靠的防泄漏措施。沉淀池表面负荷、水力停留时间、排泥
周期等关键设计参数须在设备选型计算书中逐项给出并说明取值依据。加药系统的计量泵应能
根据进水浊度、流量和药剂浓度自动调节投加量，控制方式为可编程控制器闭环控制，并预留
与全厂中央控制系统的通讯接口。系统运行时的噪声、振动、防腐涂层干膜厚度均应符合国家
现行标准。供方还应提供完整的图纸、操作维护手册、备品备件清单以及现场培训服务。
磁粉投加系统应设置两套独立计量装置并具备互备功能，投加量控制精度不低于正负百分之二。
系统配套的仪表包括浊度计、流量计、液位计及压力变送器，均须选用具备计量认证的产品，
并预留校验接口。所有与介质接触的部件材质应为不锈钢或同等耐腐蚀材料，焊缝须经无损检测。
沉淀池刮泥机应采用中心传动形式，刮臂与池底间隙可调，驱动装置具备过载保护与扭矩报警。
磁粉回收装置的高剪切机与磁分离机应成套供货，磁分离机的磁辊表面场强、转速与处理能力
须与系统设计流量匹配。系统在进水水质波动范围内应保持出水浊度稳定，短时冲击负荷下不得
出现磁粉大量流失。所有设备的防腐涂装应按重防腐体系执行，底漆、中间漆与面漆的干膜总
厚度不低于二百八十微米，涂装前须完成喷砂除锈并达到规定的清洁度等级。
电气控制柜防护等级不低于IP55，柜内元器件应采用同一品牌系列，主回路与控制回路分开布线
并设置清晰的端子标识。可编程控制器应预留不少于百分之二十的输入输出余量，程序具备断电
保持功能。系统应设置完善的故障诊断与报警功能，对浊度超标、加药泵故障、搅拌机过载等
异常工况发出声光报警并上传至中控室。供方须提供系统调试方案、试运行记录表格以及操作
维护人员的现场培训，培训内容应覆盖日常巡检、参数调整与常见故障处理。
"""

# 真实招标文件（东兴智慧口岸）：采购需求章节内容完整
_MD_SPEC_PRESENT_PURCHASE = """第五章 采购需求
本次采购的设备用于东兴智慧口岸旅检项目，投标人须按下述要求提供完整的技术方案与设备清单。
设备应满足现场实际工况，包括环境温度、相对湿度、盐雾腐蚀等级以及电磁兼容方面的要求。
招标范围涵盖设备的供货、运输、装卸、就位、安装指导、单机调试、系统联调以及质保期内的
维护服务。所有设备均须为全新未使用的合格产品，并提供原产地证明与出厂检验报告。控制系统
应具备本地手动、本地自动与远程集中控制三种模式，并支持模式之间的无扰切换。系统的通讯
协议须为开放协议，能够在不停机的情况下接入既有管理平台。投标人须在技术方案中逐条响应
本采购需求中的每一项技术指标，对存在偏离的条款应当在技术条款偏离表中如实载明并说明
偏离原因与替代方案。质保期为验收合格之日起二十四个月，质保期内出现的设备故障由供方
免费维修或更换，响应时间不得超过四小时。
投标人应在投标文件中提供设备的技术规格响应表，逐项列出招标要求、投标响应及偏离情况。
主要设备的品牌、型号、产地及制造厂名称须明确填写，不得使用“或同等品”等模糊表述替代。
所供设备的平均无故障工作时间应满足行业标准，关键部件应提供不少于三年的备件供应承诺。
供方须在设备交付前完成出厂试验并将试验报告随设备一并提交，试验项目应包括但不限于
外观检查、绝缘电阻测量、耐压试验、功能试验以及连续运行考核。
设备的安装位置、基础尺寸与预埋件要求以设计院提供的图纸为准，投标人应在合同签订后
十五个工作日内提交设备基础荷载图与管线接口图供设计方确认。现场安装所需的吊装方案、
临时用电方案以及安全防护措施由供方编制并报招标人审批后方可实施。安装过程中涉及的
土建预留孔洞、二次灌浆与接地连接由供方配合完成，并提供灌浆料与接地材料的合格证明。
系统联调应在监理单位见证下进行，联调内容包括设备单体功能测试、系统联动逻辑验证、
故障模拟与恢复测试以及满负荷连续运行考核，考核时间不少于七十二小时且不得中断。
"""

# 真实招标文件（天津站标识系统）：存在正文为空的技术章节标题，但无附件指针
_MD_SPEC_PRESENT_EMPTY_CHAPTER = """第二条 质量标准与技术要求

第三条 交付与验收
乙方须按照甲方图纸样式及乙方现场实测尺寸并经甲方确认后进行制作与安装。反光膜等级、
字牌立柱材质、版面配色及安装净空高度均须满足本文件附件所列的技术参数要求。全部标识
产品在出厂前应完成外观、尺寸、色差与反光性能的自检并提供检测记录。现场安装完成后由
双方共同组织验收，验收不合格的项目由乙方在五个工作日内完成整改并重新报验。交付资料
应包括产品合格证、材质证明、检测报告以及不少于两年的质保承诺书。质保期内因产品自身
质量问题导致的褪色、开裂、脱膜或结构松动，均由乙方负责免费更换，并承担由此产生的人
工与运输费用。乙方还应提供完整的竣工图、维护手册以及现场操作培训。
"""

# 真实文档（风电项目技术规范书）：纯技术规范，内容完整
_MD_SPEC_PRESENT_WIND = """1.1.8本招标文件技术规范未尽事宜，由合同签约双方在合同谈判时协商解决
1.2 技术规范
1.2.1 投标方应提供符合本规范书要求的主变压器及其附属设备，包括本体、套管、储油柜、
冷却器、有载调压开关、气体继电器、压力释放阀以及全套二次接线与端子箱。
1.2.2 变压器的额定容量、额定电压、短路阻抗、空载损耗与负载损耗保证值均须满足附表所列
数值要求，损耗实测值超过保证值时应按合同约定承担违约责任。温升限值应符合国家标准规定的
要求，绕组平均温升与顶层油温升均不得超出允许范围。
1.2.3 绝缘水平应按国家标准规定的雷电冲击耐受电压和工频耐受电压进行设计与验证，并
提供完整型式试验报告。所有的原材料、组部件与配套件均须具备可追溯的质量证明文件。
1.2.4 投标方应在合同签订后规定期限内提交需经招标方认可的图纸清单，包括总装图、基础图、
铭牌图、二次原理图以及运输外形尺寸图，图纸经确认后方可投入生产。
1.2.5 变压器在运输和储存期间应采取可靠的防潮、防震及防腐蚀措施，运输前须完成器身
紧固与充氮保护，到货后由双方共同开箱检验并签署检验记录。
1.2.6 投标方应提供变压器安装、运行、维护所需的全部技术资料，包括安装使用说明书、
试验报告、组部件合格证、备品备件清单及专用工具清单，并负责现场技术指导与人员培训。
1.2.7 有载调压开关应采用真空或油中熄弧结构，切换开关与选择开关的机械寿命与电气寿命
均应满足国家标准要求，并单独提供型式试验报告与出厂试验记录。
1.2.8 冷却装置的风机与油泵应具备冗余配置，任一台风机或油泵故障时变压器仍能带额定
负荷连续运行。冷却器的控制应能根据顶层油温自动投切，并具备就地与远方两种控制方式。
1.2.9 变压器本体应装设气体继电器、压力释放阀、油位计与温度计等非电量保护装置，各
装置的报警与跳闸接点应引至端子箱并预留足够的备用端子。所有非电量保护装置在出厂前
须完成动作值校验，随设备提供校验报告与整定值清单。
1.2.10 投标方应保证变压器在规定的使用环境条件下安全稳定运行，并对其噪音水平、局部
放电量以及绕组直流电阻的不平衡率做出承诺，相关保证值须在投标技术文件中明确列出。
"""


class TestProbeTechSpecMissing(SimpleTestCase):
    """缺料识别"""

    def test_absent_spec_with_attachment_pointer(self):
        """真实案例：技术规范书为未上传附件，正文只有指路文字"""
        probe = probe_tech_spec(_MD_SPEC_MISSING)
        self.assertFalse(probe.present)
        self.assertTrue(probe.stub_chapters)
        self.assertIn("附件", probe.reason)

    def test_stub_chapters_capture_tech_heading(self):
        probe = probe_tech_spec(_MD_SPEC_MISSING)
        joined = " ".join(probe.stub_chapters)
        self.assertIn("货物需求及技术规范", joined)

    def test_notice_mentions_stub_chapter(self):
        probe = probe_tech_spec(_MD_SPEC_MISSING)
        notice = build_missing_tech_spec_notice(probe)
        self.assertIn("技术规范缺失", notice)
        self.assertIn("货物需求及技术规范", notice)


class TestProbeTechSpecPresent(SimpleTestCase):
    """零误报回归：真实文档必须判为有内容"""

    def test_present_cimon_tech_spec(self):
        self.assertTrue(probe_tech_spec(_MD_SPEC_PRESENT_SPEC).present)

    def test_present_purchase_requirement(self):
        self.assertTrue(probe_tech_spec(_MD_SPEC_PRESENT_PURCHASE).present)

    def test_present_wind_tech_spec(self):
        self.assertTrue(probe_tech_spec(_MD_SPEC_PRESENT_WIND).present)

    def test_present_empty_tech_chapter_without_pointer(self):
        """存在正文为空的技术章节标题，但没有任何附件指针 → 不得误报"""
        self.assertTrue(probe_tech_spec(_MD_SPEC_PRESENT_EMPTY_CHAPTER).present)

    def test_present_when_appendix_merged_as_separate_file(self):
        """附件作为独立文件一并合并：正文那个技术章节仍只有指路文字，
        但技术规范书本体在另一段合并内容里 → 不得误报"""
        md = (
            "# ===== 文件: 招标文件.docx =====\n"
            "# 第五章 货物需求及技术规范\n"
            "**二、技术规范及图纸**\n"
            "**详见附件-技术规范书、图纸，附后。**\n"
            "# 第六章 投标文件格式\n"
            "\n"
            "# ===== 文件: 技术规范书.docx =====\n"
            + _MD_SPEC_PRESENT_WIND
        )
        self.assertTrue(probe_tech_spec(md).present)

    def test_present_when_pointer_but_window_substantial(self):
        """章节虽含指针短语，但窗口内另有实质内容 → 不得误报"""
        md = (
            "# 第五章 货物需求及技术规范\n"
            "详见附件-技术规范书。\n" + _MD_SPEC_PRESENT_SPEC
        )
        self.assertTrue(probe_tech_spec(md).present)

    def test_present_when_no_pointer_at_all(self):
        md = "# 第五章 货物需求\n1 变压器 2 台\n"
        self.assertTrue(probe_tech_spec(md).present)


class TestProbeEdgeCases(SimpleTestCase):
    def test_empty_text_not_flagged(self):
        self.assertTrue(probe_tech_spec("").present)
        self.assertTrue(probe_tech_spec(None).present)
        self.assertTrue(probe_tech_spec("   \n  ").present)

    def test_plain_text_without_headings_not_flagged(self):
        self.assertTrue(probe_tech_spec("这是一段普通描述文字，没有任何章节标题。").present)


class TestProbeTechSpecFile(SimpleTestCase):
    def test_missing_file_returns_none(self):
        self.assertIsNone(probe_tech_spec_file("media/downloads/__not_exists__.md"))

    def test_empty_path_returns_none(self):
        self.assertIsNone(probe_tech_spec_file(None))
        self.assertIsNone(probe_tech_spec_file(""))

    def test_directory_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(probe_tech_spec_file(d))

    def test_reads_file_and_detects(self):
        fd, path = tempfile.mkstemp(suffix=".md")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(_MD_SPEC_MISSING)
            probe = probe_tech_spec_file(path)
            self.assertIsNotNone(probe)
            self.assertFalse(probe.present)
        finally:
            os.unlink(path)

    def test_reads_file_present(self):
        fd, path = tempfile.mkstemp(suffix=".md")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(_MD_SPEC_PRESENT_SPEC)
            probe = probe_tech_spec_file(path)
            self.assertIsNotNone(probe)
            self.assertTrue(probe.present)
        finally:
            os.unlink(path)


class TestNotice(SimpleTestCase):
    def test_notice_is_single_line_and_unnumbered(self):
        probe = TechSpecProbe(present=False, stub_chapters=("第五章 货物需求及技术规范",))
        notice = build_missing_tech_spec_notice(probe)
        self.assertNotIn("\n", notice)
        self.assertFalse(notice[0].isdigit())
        self.assertTrue(notice.startswith("【"))
        self.assertIn("缺失", notice)

    def test_notice_without_stub_chapter(self):
        notice = build_missing_tech_spec_notice(TechSpecProbe(present=False))
        self.assertNotIn("\n", notice)
        self.assertIn("缺失", notice)

    def test_notice_empty_when_present(self):
        self.assertEqual(build_missing_tech_spec_notice(TechSpecProbe(present=True)), "")


class TestAnnotatedCatalogue(SimpleTestCase):
    CATALOGUE = "1 技术规范响应\n2 产品设计与配置\n3 主要元器件与材料"

    def _write(self, text):
        fd, path = tempfile.mkstemp(suffix=".md")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_prepends_notice_when_missing(self):
        path = self._write(_MD_SPEC_MISSING)
        try:
            out = annotated_catalogue(self.CATALOGUE, path)
            lines = out.splitlines()
            self.assertIn("技术规范缺失", lines[0])
            self.assertIn("1 技术规范响应", out)
            # 原目录逐行完整保留且顺序不变
            numbered = [ln for ln in lines if ln.strip()]
            self.assertEqual(numbered[-3:], self.CATALOGUE.splitlines())
        finally:
            os.unlink(path)

    def test_unchanged_when_spec_present(self):
        path = self._write(_MD_SPEC_PRESENT_SPEC)
        try:
            self.assertEqual(annotated_catalogue(self.CATALOGUE, path), self.CATALOGUE)
        finally:
            os.unlink(path)

    def test_unchanged_when_file_missing(self):
        self.assertEqual(
            annotated_catalogue(self.CATALOGUE, "media/downloads/__not_exists__.md"),
            self.CATALOGUE,
        )

    def test_unchanged_when_content_empty(self):
        path = self._write(_MD_SPEC_MISSING)
        try:
            self.assertEqual(annotated_catalogue("", path), "")
            self.assertEqual(annotated_catalogue(None, path), None)
        finally:
            os.unlink(path)
