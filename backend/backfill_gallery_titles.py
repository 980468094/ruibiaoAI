"""一次性数据修复：把 GalleryImage.title 里带 uuid 前缀的存储名还原为原始文件名。

背景：dvadmin 上传把 FileList.name 存成 "uuid + 原始文件名"，
图库 create 接口旧逻辑把它原样抄进 title，导致按图片名搜索失效。
新代码（_clean_upload_filename）已修复，本脚本仅回填存量数据。

用法：cd backend && python manage.py shell < backfill_gallery_titles.py
"""
from media_gallery.models import GalleryImage
from media_gallery.views.gallery_per_images import _clean_upload_filename

updated = 0
skipped = 0
for img in GalleryImage.objects.exclude(file_list__isnull=True).select_related('file_list'):
    clean = _clean_upload_filename(img.file_list)
    if clean and clean != img.title:
        GalleryImage.objects.filter(id=img.id).update(title=clean)
        updated += 1
    else:
        skipped += 1
print(f'updated: {updated}, skipped: {skipped}')

# 复核：不应再有带 uuid 前缀的标题
import re  # noqa: E402

leftover = GalleryImage.objects.filter(title__regex=r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}').count()
print('remaining uuid-prefixed titles:', leftover)
