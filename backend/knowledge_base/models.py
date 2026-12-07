from django.db import models
from application.settings import MEDIA_ROOT
from dvadmin.utils.models import CoreModel


class KnowledgeBase(CoreModel):
    TYPE_CHOICES = (
        ('enterprise', '企业知识库'),
        ('personal', '个人知识库'),
    )

    STATUS_CHOICES = (
        ('pending', '待解析'),
        ('success', '解析成功'),
        ('fail', '解析失败'),
    )

    name = models.CharField(max_length=128)
    kb_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='personal')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    milvus_collection_name = models.CharField(max_length=128, null=True, blank=True, help_text='Milvus 集合名称')
    file_size = models.CharField(max_length=20, blank=True, default='0B')  # 汇总容量

    class Meta:
        verbose_name = '知识库名称'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


class KBDocument(CoreModel):
    kb = models.ForeignKey(KnowledgeBase, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField(upload_to='knowledge', max_length=255, blank=True, null=True)  # 原默认100字符，文件名长时会报 Data too long
    file_name = models.CharField(max_length=128, blank=True)
    file_size = models.CharField(max_length=20, blank=True)
    parse_status = models.CharField(max_length=20, default='待解析', help_text='解析状态')
    parse_progress = models.IntegerField(default=0, help_text='解析进度 0-100')
    created_at = models.DateTimeField(auto_now_add=True)

    # 新增字段
    file_type = models.CharField(max_length=32, default='unknown',
                                 help_text='文件类型: tender/product/history/unknown')
    chunk_method = models.CharField(max_length=32, default='title_group',
                                    help_text='切分方法: title_hierarchy/title_group/token/parent_child')
    chunk_config = models.JSONField(default=dict, blank=True,
                                    help_text='切分配置参数')

    class Meta:
        verbose_name = '知识库下的文档'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


class KBChunk(CoreModel):
    """
    Chunk 元数据表，记录父子关系和位置信息

    用于管理知识库文档的切分元数据，特别是父子 Chunk 关系
    """
    document = models.ForeignKey(KBDocument, on_delete=models.CASCADE, related_name='chunks')

    # Chunk 标识 - 对应 Milvus 中的 document_id
    chunk_id = models.CharField(max_length=64, help_text='Milvus document_id')

    # 层级关系
    parent_id = models.CharField(max_length=64, null=True, blank=True,
                                  help_text='父 Chunk ID')
    root_id = models.CharField(max_length=64, null=True, blank=True,
                                help_text='根节点 Chunk ID')

    # 位置和结构
    chunk_order = models.IntegerField(default=0, help_text='Chunk 顺序')
    level = models.IntegerField(default=0, help_text='层级深度')

    # 内容摘要
    heading = models.CharField(max_length=512, blank=True, help_text='Chunk 对应的标题')
    keywords = models.JSONField(default=list, blank=True, help_text='提取的关键词列表')
    important_keywords = models.JSONField(default=list, blank=True, help_text='重要关键词')
    tags = models.JSONField(default=list, blank=True, help_text='标签列表')

    # Token 数量（用于调试和监控）
    token_count = models.IntegerField(default=0, help_text='Chunk 的 token 数量')

    # 关联的 Milvus 向量 ID
    milvus_doc_id = models.CharField(max_length=64, null=True, blank=True,
                                      help_text='Milvus 中的 doc_id 字段')

    class Meta:
        verbose_name = '知识库 Chunk 元数据'
        verbose_name_plural = verbose_name
        ordering = ['chunk_order']
        indexes = [
            models.Index(fields=['document', 'chunk_order']),
            models.Index(fields=['parent_id']),
            models.Index(fields=['chunk_id']),
        ]
