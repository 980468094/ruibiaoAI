import logging
import os
import shutil
import uuid

from application import dispatch
from dvadmin.system.models import FileList
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import DetailResponse, ErrorResponse, SuccessResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.url_util import build_public_url
from dvadmin.utils.viewset import CustomModelViewSet
from rest_framework import serializers
from rest_framework.decorators import action
from ..models import CompanyInfo
from credit_library.ocr_utils import ocr_business_license

logger = logging.getLogger(__name__)


class FileListSerializer(CustomModelSerializer):
    """
    文件列表序列化器
    按产品全局引擎配置返回链接：配 MinIO 走预签名 URL，配本地走 media 路径。
    """
    file_url = serializers.SerializerMethodField(read_only=True)
    access_url = serializers.SerializerMethodField(read_only=True)
    url = serializers.SerializerMethodField(read_only=True)
    object_key = serializers.CharField(source='file_url', read_only=True)

    @staticmethod
    def _is_minio_engine():
        """产品全局配置的文件存储引擎是否为 MinIO"""
        return (dispatch.get_system_config_values("file_storage.file_engine") or 'local') == 'minio'

    def get_file_url(self, instance):
        if self._is_minio_engine() and instance.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            return minio_get_object_url(instance.file_url)
        return instance.file_url

    def get_access_url(self, instance):
        request = self.context.get("request")
        if self._is_minio_engine() and instance.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            return minio_get_object_url(instance.file_url)
        if instance.file_url:
            return build_public_url(instance.file_url, request)
        if instance.url:
            return build_public_url(f"media/{instance.url}", request)
        return ""

    def get_url(self, instance):
        return self.get_access_url(instance)

    class Meta:
        model = FileList
        fields = ['id', 'name', 'file_url', 'access_url', 'url', 'object_key', 'engine', 'mime_type', 'size', 'file_type']


class CompanyInfoSerializer(CustomModelSerializer):
    """
    公司信息序列化器
    """
    file_list = FileListSerializer()

    class Meta:
        model = CompanyInfo
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime']


class CompanyInfoCreateUpdateSerializer(CustomModelSerializer):
    """
    公司信息创建/更新序列化器
    """
    # 对于ForeignKey字段，我们不需要嵌套序列化器，直接使用默认处理方式接受ID
    # 这样可以正确保存file_list关联
    class Meta:
        model = CompanyInfo
        fields = '__all__'
        read_only_fields = ('creator',)


class CompanyInfoViewSet(CustomModelViewSet):
    queryset = CompanyInfo.objects.all()
    serializer_class = CompanyInfoSerializer
    create_serializer_class = CompanyInfoCreateUpdateSerializer
    update_serializer_class = CompanyInfoCreateUpdateSerializer
    extra_filter_class = [CoreModelFilterBankend]  # 当前模块设置所有用户都可访问数据

    def get_file_list(self, request):
        """
        获取文件列表
        """
        file_list_id = self.request.data.get("file_list")
        file_info = FileList.objects.filter(id=file_list_id).first()
        if file_info:
            return FileListSerializer(file_info).data
        return None

    @action(detail=False, methods=['post'], url_path='ocr')
    def ocr(self, request):
        """
        营业执照OCR识别：接收file_id，下载图片，调用OCR+LLM提取结构化数据。
        """
        from application.settings import MEDIA_ROOT
        from credit_library.tasks import download_file

        file_id = request.data.get('file_id')
        if not file_id:
            return ErrorResponse(msg="缺少file_id参数")

        # 获取FileList记录
        file_obj = FileList.objects.filter(id=file_id).first()
        if not file_obj:
            return ErrorResponse(msg="文件不存在")

        # 获取文件的MinIO对象key
        object_key = file_obj.file_url
        if not object_key:
            return ErrorResponse(msg="文件地址为空")

        # 下载到临时目录
        tmp_dir = os.path.join(MEDIA_ROOT, "tmp_ocr", str(uuid.uuid4()))
        os.makedirs(tmp_dir, exist_ok=True)

        try:
            save_path = download_file(object_key, save_path=tmp_dir)
            if not save_path:
                return ErrorResponse(msg="文件下载失败")

            # 调用OCR识别
            result = ocr_business_license(save_path)
            return DetailResponse(data=result, msg="识别成功")
        except Exception as e:
            return ErrorResponse(msg=f"识别失败: {str(e)}")
        finally:
            # 清理临时文件
            try:
                if os.path.exists(tmp_dir):
                    shutil.rmtree(tmp_dir)
            except Exception:
                logger.debug("OCR 临时目录清理失败: %s", tmp_dir, exc_info=True)

    def create(self, request, *args, **kwargs):
        """
        创建记录，同时触发营业执照识别任务。
        """
        serializer = self.get_serializer(data=request.data, request=request)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        # 使用CompanyInfoSerializer重新序列化以获取完整的file_list对象
        file_info = self.get_file_list(self. request)
        data = serializer.data
        data["file_list"] = file_info
        return DetailResponse(data=data, msg="新增成功")

    def list(self, request, *args, **kwargs):
        # 使用select_related加载file_list关联数据，提高性能并确保序列化完整
        queryset = self.filter_queryset(self.get_queryset()).select_related('file_list')
        serializer = self.get_serializer(queryset, many=True, request=request)
        return SuccessResponse(data=serializer.data, msg="获取成功")

    def update(self, request, *args, **kwargs):
        # 添加调试日志
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, request=request, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        
        # 刷新实例以获取最新的关联数据
        instance.refresh_from_db()
        
        if getattr(instance, '_prefetched_objects_cache', None):
            # If 'prefetch_related' has been applied to a queryset, we need to
            # forcibly invalidate the prefetch cache on the instance.
            instance._prefetched_objects_cache = {}
        # 使用CompanyInfoSerializer重新序列化以获取完整的file_list对象
        response_serializer = CompanyInfoSerializer(instance, request=request)
        data = response_serializer.data
        # 使用CompanyInfoSerializer重新序列化以获取完整的file_list对象
        file_info = self.get_file_list(self. request)
        return DetailResponse(data=data, msg="更新成功")
