import uuid

from django.db import models
from django.contrib.auth import get_user_model
from dvadmin.system.models import FileList
from dvadmin.utils.models import CoreModel

User = get_user_model()


class Gallery(CoreModel):
    """
    个人图库；owner 为创建者。
    管理员可查看/管理所有；普通用户仅限自己的。
    """
    name = models.CharField(max_length=128)
    # 冗余统计（由 list 接口聚合回写展示）
    image_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "mg_gallery"
        verbose_name = '图库清单'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)


class GalleryImage(CoreModel):
    """
    图库中的单张图片，带标题/描述与关键词。
    """
    gallery = models.ForeignKey(Gallery, on_delete=models.CASCADE, related_name="images")
    # 标题默认由 create 接口回写文件名；不设置共享的 uuid 默认值（原 default=uuid.uuid4() 仅在导入时执行一次）
    title = models.CharField(max_length=128, blank=True, null=True)
    # 文件删除时保留文件记录（FileList 被多个业务模块共用，不能级联删除）
    file_list = models.ForeignKey(FileList, blank=True, null=True, on_delete=models.SET_NULL, verbose_name="文件id")
    # Milvus 中图片向量主键
    ids = models.CharField(max_length=128, blank=True, null=True)
    # 识别状态：待解析 / 处理中 / 解析成功 / 解析失败 / 处理超时
    parse_status = models.CharField(max_length=20, default='待解析', blank=True, help_text='识别状态')

    class Meta:
        db_table = "mg_gallery_image"
        verbose_name = '图库图片'
        verbose_name_plural = verbose_name
        ordering = ('-update_datetime',)

