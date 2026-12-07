import os
from django.db import models
from dvadmin.system.models import FileList
from dvadmin.utils.models import CoreModel


def media_file_name(instance, filename):
    h = instance.md5sum
    basename, ext = os.path.splitext(filename)
    return os.path.join("files", h[:1], h[1:2], h + ext.lower())


# 创建标书表
class TaskBid(CoreModel):
    """
    任务标书
    """
    bid_name = models.CharField(max_length=255, verbose_name="标书标题")
    have_words = models.IntegerField(default=0, verbose_name="已经完成字数")
    write_words = models.IntegerField(default=50, verbose_name="设定标书编写字数")
    task_status = models.IntegerField(choices=[(1, "第二步"), (2, "第四步"), (3, "已完成")], default=1, verbose_name="任务状态")
    reconcile_status = models.IntegerField(
        choices=[(0, "未开始"), (1, "进行中"), (2, "已完成")],
        default=0, verbose_name="字数对账状态")
    bid_type = models.IntegerField(choices=[(0, "技术标"), (1, "商务标"), (2, "技术标和商务标"), ], default=0, verbose_name="标书类型")
    bid_kind = models.IntegerField(choices=[(0, "工程类"), (1, "投资类"), (2, "设备采购类")], default=0, verbose_name="标书产品类型")
    knowledges_name_company = models.JSONField(blank=True, null=True,  verbose_name="企业知识库")
    knowledges_name_person = models.JSONField(blank=True, null=True,  verbose_name="个人知识库")
    company_name = models.CharField(max_length=255, blank=True, null=True, verbose_name="公司资信库名称")
    company_id = models.IntegerField(blank=True, null=True, verbose_name="公司资信库ID")
    picture_id = models.JSONField(blank=True, null=True, verbose_name="图库id")
    bid_layout = models.IntegerField(choices=[(0, "常规"), (1, "图文并茂"), ], default=0, verbose_name="标书排版")
    bid_table = models.IntegerField(choices=[(0, "无表格"), (1, "适量表格"), (2, "大量表格"), ], default=0, verbose_name="标书表格")
    bid_flow = models.IntegerField(choices=[(0, "无流程图"), (1, "有流程图"), ], default=0, verbose_name="标书流程图")
    bid_cover = models.IntegerField(choices=[(1, "封面1"), (2, "封面2"), (3, "封面3")], default=1, verbose_name="标书封面")
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.CASCADE, verbose_name="文件id")
    file_ids = models.JSONField(blank=True, null=True, verbose_name="多文件id列表")
    md_file_path = models.CharField(max_length=255, blank=True, null=True, verbose_name="md文件路径")

    class Meta:
        db_table = "task_bid"
        verbose_name = '任务标书'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


# 招标文件解析数据
class TaskBidAnaly(CoreModel):
    """
    招标文件解析数据
    """
    # 关联任务id
    task = models.ForeignKey(TaskBid, on_delete=models.CASCADE, verbose_name="任务id")
    # 解析项名称
    analy_name= models.CharField(max_length=255, blank=True, null=True, verbose_name="解析项名称")
    result = models.TextField(blank=True, null=True, verbose_name="解析结果")
    class Meta:
        db_table = "task_bidanaly"
        verbose_name = '招标文件解析数据'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


class TaskCatalogueSummary(CoreModel):
    """
    目录摘要
    """
    # 关联任务id
    task = models.ForeignKey(TaskBid, on_delete=models.CASCADE, verbose_name="任务id")
    index = models.IntegerField(verbose_name="目录序号")
    catalogue_title = models.CharField(max_length=255, verbose_name="章节名称")
    type = models.CharField(max_length=255, verbose_name="目录类型")
    results = models.TextField(blank=True, null=True, verbose_name="章节要点")
    ideas = models.TextField(blank=True, null=True, verbose_name="章节建议")
    score = models.CharField(default=0, max_length=255, blank=True, null=True, verbose_name="分数")

    class Meta:
        db_table = "task_cataloguesummary"
        verbose_name = '目录摘要'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


class TaskCatalogueStr(CoreModel):
    """
    字符串格式完整目录
    """
    task = models.ForeignKey(TaskBid, on_delete=models.CASCADE, verbose_name="任务id")
    catalogue_title = models.CharField(max_length=255, verbose_name="目录")
    catalogue_content = models.TextField(verbose_name="目录内容")
    chapter_num = models.IntegerField(verbose_name="章节序号")
    sort_order = models.IntegerField(verbose_name="排序")

    class Meta:
        db_table = "task_cataloguestr"
        verbose_name = '字符串格式完整目录'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)

class TaskCatalogueFull(CoreModel):
    """
    目录详情
    """
    # 关联任务id
    task = models.ForeignKey(TaskBid, on_delete=models.CASCADE, verbose_name="任务id")
    catalogue_title = models.CharField(max_length=255, verbose_name="目录")
    level = models.IntegerField(choices=[(1, "一级节点"), (2, "二级节点"), (3, "三级节点"), (4, "四级节点"), (5, "五级节点"), ],
                                verbose_name="层级（1-5）")
    parent_id = models.IntegerField(verbose_name="父节点id", blank=True, null=True)
    sort_order = models.IntegerField(verbose_name="同级排序")
    content = models.TextField(blank=True, null=True, verbose_name="章节内容")
    content_json = models.JSONField(
        blank=True, null=True,
        verbose_name='章节内容(ProseMirror JSON)')
    content_format = models.CharField(
        max_length=10, default='html',
        choices=[('html', 'HTML'), ('json', 'ProseMirror JSON')],
        verbose_name='内容格式')
    word_count = models.IntegerField(default=0, verbose_name="章节字数要求")
    status = models.IntegerField(
        choices=[(0, "未处理"), (1, "已处理"), (2, "已人工编辑")],
        default=0, verbose_name="状态")
    index = models.IntegerField(blank=True, null=True, verbose_name="章节序号")
    source = models.CharField(
        max_length=32, default='generated',
        choices=[('generated', 'AI生成'), ('template', '模板插入'), ('manual', '手动新增')],
        verbose_name='节点来源')
    node_type = models.CharField(
        max_length=64, blank=True, null=True,
        choices=[
            ('qualification', '资质'), ('performance', '业绩'), ('personnel', '人员'),
            ('technical', '技术方案'), ('business', '商务'), ('management', '项目管理'),
            ('other', '其他'),
        ],
        verbose_name='节点类型')
    source_ref = models.CharField(
        max_length=255, blank=True, null=True,
        verbose_name='来源引用(模板ID或招标条款)')
    template_snapshot = models.TextField(
        blank=True, null=True,
        verbose_name='模板快照(冻结的模板原文)')
    slot_type = models.CharField(
        max_length=16, blank=True, null=True,
        choices=[('simple', '简单槽位'), ('material', '材料槽位'), ('text', '文本槽位')],
        verbose_name='槽位类型')
    slot_data = models.JSONField(
        blank=True, null=True,
        verbose_name='槽位数据(推荐/确认/状态)')

    class Meta:
        db_table = "task_cataloguefull"
        verbose_name = '目录详情'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)
