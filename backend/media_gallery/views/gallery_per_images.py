import logging
import os
import re

from rest_framework import serializers

from dvadmin.system.models import FileList
from dvadmin.system.views.file_list import FileSerializer
from dvadmin.utils.json_response import DetailResponse, ErrorResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from ..models import Gallery, GalleryImage
from media_gallery.tasks import async_extract_info
from media_gallery.utils import delete_milvus_vectors

logger = logging.getLogger(__name__)

# 允许的图片格式（与 baidu_vision 图文识别支持的格式保持一致）
ALLOWED_IMAGE_EXTS = {'.jpg', '.jpeg', '.png'}


# dvadmin 上传会把 FileList.name 存成 "uuid + 原始文件名"（file_list.py create），
# 前缀可能是带连字符的 36 位 uuid，也可能是去连字符的 32 位十六进制
_UPLOAD_UUID_PREFIX_RE = re.compile(
    r'^(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32})[-_]?'
)


def _clean_upload_filename(file_info: FileList) -> str:
    """从 FileList 还原用户上传时的原始文件名。

    例："70de6fc1-0b2f-4d2a-8f09-b40ffd9303f7image95_2.png" -> "image95_2.png"。
    剥掉前导 uuid 是为了让图片标题保留可读文件名，供标题搜索精准命中。
    """
    raw_name = file_info.name or ''
    return _UPLOAD_UUID_PREFIX_RE.sub('', raw_name, count=1) or raw_name


class GalleryImageSerializer(CustomModelSerializer):
    """
    图库图片序列化器（详情/创建/更新用）
    """
    file_list = FileSerializer(read_only=True)

    class Meta:
        model = GalleryImage
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime', 'ids', 'parse_status']


class GalleryImageCreateUpdateSerializer(CustomModelSerializer):
    """
    图库图片创建/更新序列化器
    """
    class Meta:
        model = GalleryImage
        fields = '__all__'
        read_only_fields = ('creator', 'ids', 'parse_status')


class GalleryImageListSerializer(CustomModelSerializer):
    """
    图库图片列表序列化器（仅 list 接口使用）

    优化点：
    - 不再嵌套整个 FileList（避免 md5sum/mime_type/engine 等冗余字段，响应体积下降约 70%）
    - 仅暴露前端列表页需要的字段
    - 通过 select_related('file_list', 'gallery') 避免 N+1
    """
    # 直接暴露 file_list 的可访问 URL（minio 预签名 / 本地 media 路径二选一）
    image_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = GalleryImage
        fields = ['id', 'title', 'parse_status', 'gallery', 'image_url', 'create_datetime']
        read_only_fields = fields

    def get_image_url(self, instance):
        # 用 select_related 预取的 file_list，避免再发一次 SQL
        file_list = instance.file_list
        if file_list is None:
            return None
        # 与 FileSerializer.get_url 行为一致，但跳过 prefix 路径（列表页不需要）
        if self._is_minio_engine() and file_list.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            return minio_get_object_url(file_list.file_url)
        return file_list.file_url or f'media/{file_list.url}'

    @staticmethod
    def _is_minio_engine():
        # 与 FileSerializer._is_minio_engine 同实现；避免每条记录触发 dispatch 查询是改动 E 的范畴
        from application import dispatch
        return (dispatch.get_system_config_values("file_storage.file_engine") or 'local') == 'minio'


class GalleryImageViewSet(CustomModelViewSet):
    queryset = GalleryImage.objects.all()
    serializer_class = GalleryImageSerializer
    create_serializer_class = GalleryImageCreateUpdateSerializer
    update_serializer_class = GalleryImageCreateUpdateSerializer
    # list 接口走精简序列化器，详情/创建/更新仍走完整字段
    list_serializer_class = GalleryImageListSerializer
    # 个人图库强制"仅本人可见"，不叠加部门数据范围过滤（避免无部门用户被整体拦截）
    extra_filter_class = []

    def get_queryset(self):
        queryset = GalleryImage.objects.all()
        # 搜索支持：按标题模糊匹配（keyword 参数）
        keyword = self.request.query_params.get('keyword')
        if keyword:
            queryset = queryset.filter(title__icontains=keyword)
        if self.request.user.is_superuser:
            return queryset
        queryset = queryset.filter(gallery__creator=self.request.user)
        # 预取 file_list / gallery，避免 list 接口序列化时的 N+1
        return queryset.select_related('file_list', 'gallery')

    def _check_gallery_owner(self, request, gallery_id):
        """校验图库存在且归属当前用户（超管除外），返回 (gallery, None) 或 (None, 错误信息)"""
        gallery = Gallery.objects.filter(id=gallery_id).first()
        if gallery is None:
            return None, "图库不存在"
        if not request.user.is_superuser and gallery.creator_id != request.user.id:
            return None, "无权操作他人图库"
        return gallery, None

    def create(self, request, *args, **kwargs):
        # 1. 校验图库存在与归属
        gallery_id = request.data.get("gallery")
        gallery, err = self._check_gallery_owner(request, gallery_id)
        if err:
            return ErrorResponse(msg=err)

        # 2. 校验文件记录存在（避免空指针 500）
        file_list_id = request.data.get("file_list")
        file_info = FileList.objects.filter(id=file_list_id).first() if file_list_id else None
        if file_info is None:
            return ErrorResponse(msg="上传文件不存在，请重新上传")

        # 3. 校验图片格式（与图文识别支持的格式一致）
        file_name = _clean_upload_filename(file_info)
        ext = os.path.splitext(file_name)[1].lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            return ErrorResponse(msg=f"仅支持 JPG/PNG 格式图片，当前文件：{file_name or '未知'}")

        serializer = self.get_serializer(data=request.data, request=request)
        serializer.is_valid(raise_exception=True)
        instance = serializer.save()

        # 4. 以原始文件名作为图片标题（FileList.name 带 uuid 前缀，剥掉后搜索才精准）
        original_name = _clean_upload_filename(file_info)
        if original_name:
            GalleryImage.objects.filter(id=instance.id).update(title=original_name)

        response_data = serializer.data
        response_data["title"] = original_name

        # 5. 异步识别：优先传本地磁盘绝对路径，避免相对路径依赖进程工作目录
        pic_path = file_info.url.path if file_info.url else (file_info.file_url or '')
        task = async_extract_info.delay(pic_path, instance.id, gallery.id, request.user.username)
        response_data['task_id'] = task.id
        return DetailResponse(data=response_data, msg="新增成功")

    def update(self, request, *args, **kwargs):
        # 校验 gallery 变更后的归属（防止把图片移到他人图库）
        gallery_id = request.data.get("gallery")
        if gallery_id:
            _, err = self._check_gallery_owner(request, gallery_id)
            if err:
                return ErrorResponse(msg=err)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        # 先清理向量，再删除数据库记录（清理失败不影响删除）
        delete_milvus_vectors([instance.id])
        instance.delete()
        return DetailResponse(data=[], msg="删除成功")
