"""
writecataloguefull SSE 流回归测试

回归点：目录编写步骤（generate_catalogue_str）必须输出每章完整子目录供前端展示，
正文建树（convert_to_tree）把子目录落成子节点（目录模式页面需要展示子节点），
字数按结构只分配给叶子、父节点保持 word_count=0。
另验证 SSE 各事件 data 均能正常产出（事件缺失会被前端 stage_start 兼容逻辑吞掉）。
"""
import json

from django.test import TransactionTestCase

from zhibiao.models import TaskBid, TaskBidAnaly, TaskCatalogueFull, TaskCatalogueStr, TaskCatalogueSummary
from zhibiao.views.write_full_catalogue import WriteCatalogueFull, WriteCatalogueFullJson

_TECH_FORMAT = """1 资格审查资料
1.1 法定代表人身份证明
1.2 授权委托书
1.3 营业执照
2 商务文件
2.1 开标一览表
2.2 分项报价表
"""

_IDEAS = (
    "1 资格审查资料\n"
    "1.1 法定代表人身份证明 [写作要点：直接放法定代表人身份证明复印件]\n"
    "1.2 授权委托书 [撰写模板：授权委托书\\n致：xxx]\n"
    "1.3 营业执照 [写作要点：直接放营业执照扫描件图片，不展开论述]\n"
    "2 商务文件\n"
    "2.1 开标一览表 [写作要点：按招标格式表格填写报价]\n"
    "2.2 分项报价表 [写作要点：按招标格式表格分项填写]\n"
)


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


class CatalogueStrFlowTest(TransactionTestCase):
    # SSE 生成器内部 close_old_connections 会关闭被 TestCase 事务包裹的连接（MySQL 2006），
    # 故用 TransactionTestCase
    def setUp(self):
        # 技术标（bid_type != 1）才会走字数结构分配；纯商务标章节按设计不分配（恒 0），
        # 拿它当夹具的话「叶子拿到结构分配的字数」这条断言将永远为空集、测不出回归。
        self.task = TaskBid.objects.create(bid_type=0, write_words=10)
        TaskBidAnaly.objects.create(
            task=self.task, analy_name="技术投标文件格式", result=_TECH_FORMAT,
            creator_id=1, dept_belong_id="1",
        )
        for i, (idx, title) in enumerate([("1", "资格审查资料"), ("2", "商务文件")], 1):
            TaskCatalogueSummary.objects.create(
                task=self.task, index=i, catalogue_title=title, type="技术标",
                results=_IDEAS, ideas="", score="0分", creator_id=1, dept_belong_id="1",
            )

    def test_generate_catalogue_str_contains_subitems(self):
        events = _events(WriteCatalogueFull().generate_catalogue_str(self.task.id))
        self.assertIn("question_starting", events)
        content = events["question_starting"]["content"]
        self.assertEqual({c["index"] for c in content}, {1, 2})
        # 每章 catalog 必须带子项（来自招标格式切片）
        self.assertIn("1.1 法定代表人身份证明", content[0]["catalog"])
        self.assertIn("2.2 分项报价表", content[1]["catalog"])
        # 落库内容与推送一致
        stored = list(TaskCatalogueStr.objects.filter(task=self.task).order_by("chapter_num"))
        self.assertEqual(len(stored), 2)
        self.assertIn("1.2 授权委托书", stored[0].catalogue_content)

    # 已删除 `test_generate_catalogue_str_fallback_from_ideas`：
    # 它断言的「招标格式缺失时从撰写思路提取子项编号行」兜底**已不存在**。
    # 该兜底（旧 `WriteCatalogueFull._fallback_extract`，含 `if not catalog:` 分支）
    # 在 9b34e1b4107f0bd788210509a23b43bafa0bed16《1.优化正文编写，禁止创建子节点》
    # 中被整段删除，改为一律 `catalog = f"{cata.index} {cata.catalogue_title}"`；
    # 后续 ed1bae2783faf70fd233341ca273ef55e06b2f21 重新引入 `extract_chapter_catalog`
    # 按章切片时只保留了「退化成一行无子项章节标题」的 `or` 兜底，**没有**恢复思路兜底。
    # 换言之该断言要求的行为从未在当前实现中存在，故删除用例而不是为它造新行为。

    def test_generate_catalogue_str_falls_back_to_bare_chapter_line(self):
        """招标格式切片不到本章子树时，目录退化成一行无子项的章节标题（非整份格式文本）。"""
        TaskBidAnaly.objects.all().update(result="")
        events = _events(WriteCatalogueFull().generate_catalogue_str(self.task.id))
        content = events["question_starting"]["content"]
        self.assertEqual(content[0]["catalog"], "1 资格审查资料")
        # 既不应有子项行，也不应把思路标记混进目录
        self.assertNotIn("1.1", content[0]["catalog"])
        self.assertNotIn("[写作要点", content[0]["catalog"])

    def test_convert_to_tree_chapter_only(self):
        # 生成器需消费完才落库 TaskCatalogueStr（convert_to_tree 的输入）
        for _ in WriteCatalogueFull().generate_catalogue_str(self.task.id):
            pass
        events = _events(WriteCatalogueFullJson().convert_to_tree(self.task.id))
        # 每章建树成功
        completed = [c for c in events["complete"]["content"] if c["status"] == "COMPLETED"]
        self.assertEqual(len(completed), 2)
        # 每章一个顶层节点
        tops = list(TaskCatalogueFull.objects.filter(task=self.task, parent_id=None))
        self.assertEqual(len(tops), 2)
        # 目录字符串里的子项在建树后成为子节点（目录模式页面需要展示子节点）
        for top in tops:
            self.assertTrue(
                TaskCatalogueFull.objects.filter(parent_id=top.id).exists(),
                f"章节「{top.catalogue_title}」的子项应落成子节点")
            self.assertEqual(top.word_count, 0)   # 父节点 word_count 保持 0
        # 叶子拿到结构分配的字数。本目录只有两级，非顶层节点即叶子；
        # 不给死值（叶子字数会被 MIN_WORDS_PER_LEAF=800 兜底），只要求 > 0。
        # 例外：**纯证照类叶子**（本夹具里的「营业执照」）按设计恒为 0 ——
        # 写作 prompt 对它们只要求输出一行证书图片，给字数目标无意义（spec §8 同类理由）。
        leaves = list(TaskCatalogueFull.objects.filter(
            task=self.task, parent_id__isnull=False))
        self.assertTrue(leaves, "子项必须落成子节点")
        for leaf in leaves:
            if WriteCatalogueFullJson._is_cert_leaf(leaf.catalogue_title):
                self.assertEqual(leaf.word_count, 0,
                                 f"证照叶子「{leaf.catalogue_title}」不应拿字数目标")
                continue
            self.assertGreater(leaf.word_count, 0,
                               f"叶子「{leaf.catalogue_title}」应拿到结构分配的字数")


_CERT_TECH_FORMAT = """1 资格审查资料
1.1 企业营业执照
1.2 安全生产许可证
1.3 资质证书
1.4 认证证书
2 施工方案
2.1 施工部署
2.2 施工工艺
2.3 质量控制
2.4 安全措施
3 项目管理机构
3.1 组织机构设置
3.2 人员配备
3.3 岗位职责
3.4 管理制度
"""


class CertificateLeavesExcludedTest(TransactionTestCase):
    """纯证照类叶子不参与字数分配。

    写作 prompt 对这类叶子只要求输出一行证书图片（约 5 字），篇幅由**材料本身**
    决定、不是「写」出来的（spec §8 对商务标用的是同一条理由）。给它们字数目标
    既无意义也做不到，还会让它们在收尾对账里被当成「严重欠写」而拉去扩写 ——
    等于往投标文件里编造证书说明文字。

    夹具刻意让证照章与其他章的叶子数**相同**（各 4 片），于是：
    - 修复前 ΣL = 12 → 每片 7200/12 = 600 → 撞 MIN_WORDS_PER_LEAF=800 兜底
      → Σ 叶子字数 = 12 × 800 = 9600 ≠ 目标 7200（兜底 clamp 把总量撑大）
    - 修复后 ΣL = 8（证照章整章退出）→ 每片 900 → Σ = 7200 = 目标
    故 (a)(b)(c) 三条断言在修复前必有一条以上为红。
    """

    def setUp(self):
        # 10 × 720 = 7200（bid_layout/bid_table/bid_flow 均默认 0）
        self.task = TaskBid.objects.create(bid_type=0, write_words=10)
        TaskBidAnaly.objects.create(
            task=self.task, analy_name="技术投标文件格式", result=_CERT_TECH_FORMAT,
            creator_id=1, dept_belong_id="1",
        )
        for i, title in enumerate(["资格审查资料", "施工方案", "项目管理机构"], 1):
            TaskCatalogueSummary.objects.create(
                task=self.task, index=i, catalogue_title=title, type="技术标",
                results="", ideas="", score="0分", creator_id=1, dept_belong_id="1",
            )

    def _convert(self):
        for _ in WriteCatalogueFull().generate_catalogue_str(self.task.id):
            pass
        events = _events(WriteCatalogueFullJson().convert_to_tree(self.task.id))
        self.assertTrue(events["complete"]["isDone"])
        return events

    def test_certificate_leaves_get_no_word_budget(self):
        events = self._convert()
        total_words = events["complete"]["word_count"]
        self.assertEqual(total_words, 7200)   # 前提：目标字数确实是 7200

        leaves = list(TaskCatalogueFull.objects.filter(
            task=self.task, parent_id__isnull=False))
        by_title = {n.catalogue_title: n for n in leaves}

        # (a) 证照类叶子：word_count = 0，但**仍然被建树**（本改动只改分配，不改生成）
        for title in ["企业营业执照", "安全生产许可证", "资质证书", "认证证书"]:
            self.assertIn(title, by_title, f"证照叶子「{title}」必须照旧落库")
            self.assertEqual(by_title[title].word_count, 0,
                             f"证照叶子「{title}」不应拿字数目标")

        # (b) 普通叶子不受影响：技术标两章各 4 片、共 8 片平分 7200 → 每片 900
        for title in ["施工部署", "施工工艺", "质量控制", "安全措施",
                      "组织机构设置", "人员配备", "岗位职责", "管理制度"]:
            self.assertIn(title, by_title)
            self.assertEqual(by_title[title].word_count, 900,
                             f"普通叶子「{title}」的字数被证照章带偏了")

        # (c) 全书叶子字数之和 == 目标字数：证照叶子既不吃预算、也不虚增总量
        self.assertEqual(sum(n.word_count for n in leaves), total_words)
