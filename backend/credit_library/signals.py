from __future__ import annotations
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.db import models


def _iter_file_fields(instance):
    # 只遍历“真正的字段”，不遍历反向关系
    for field in instance._meta.concrete_fields:
        if isinstance(field, models.FileField):
            yield field.name


@receiver(post_delete)
def _cleanup_files_after_delete(sender, instance, **kwargs):
    """
    级联删除时，Django 会发送 post_delete；这里统一删除本 app 下模型的所有文件字段。
    注意：不会删除“仍被其他对象引用”的文件（我们只能看到当前实例），
    若你有“同一物理文件被多个对象共享”的场景，请告知，我再加引用计数逻辑。
    """
    try:
        # 仅作用于本 app，避免全局扫描
        if instance._meta.app_label != "credit_library":
            return
    except Exception:
        return

    for fname in _iter_file_fields(instance):
        f = getattr(instance, fname, None)
        # f 是 FieldFile；调用 delete(save=False) 会通过 storage 删除物理文件/对象
        try:
            if f and getattr(f, "name", None):
                f.delete(save=False)
        except Exception:
            # 不让文件删除异常反向影响数据库事务，可按需改为记录日志
            pass
