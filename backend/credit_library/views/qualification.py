import logging
import os
import shutil
import time
import uuid

logger = logging.getLogger(__name__)

from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import SuccessResponse, DetailResponse, ErrorResponse
from credit_library.ocr_utils import ocr_qualification
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from rest_framework.decorators import action
from dvadmin.system.models import FileList
from .company import FileListSerializer
from ..models import Qualification


class QualificationSerializer(CustomModelSerializer):
    """
    信息序列化器
    """
    file_list = FileListSerializer(read_only=True)

    class Meta:
        model = Qualification
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime']


class QualificationCreateUpdateSerializer(CustomModelSerializer):
    """
    创建/更新序列化器
    """

    class Meta:
        model = Qualification
        fields = '__all__'
        read_only_fields = ('creator',)


class QualificationViewSet(CustomModelViewSet):
    queryset = Qualification.objects.all()
    serializer_class = QualificationSerializer
    create_serializer_class = QualificationCreateUpdateSerializer
    update_serializer_class = QualificationCreateUpdateSerializer
    search_fields = ('name', 'number')
    filterset_fields = ('name', 'number', 'library')
    filter_fields = ('name', 'number', 'library')
    extra_filter_class = [CoreModelFilterBankend]  # 当前模块设置所有用户都可访问数据

    @action(detail=False, methods=['post'], url_path='ocr')
    def ocr(self, request):
        """
        资质证书OCR识别：接收file_id，下载图片，调用OCR+LLM提取结构化数据。
        """
        from application.settings import MEDIA_ROOT
        from credit_library.tasks import download_file

        file_id = request.data.get('file_id')
        if not file_id:
            return ErrorResponse(msg="缺少file_id参数")

        file_obj = FileList.objects.filter(id=file_id).first()
        if not file_obj:
            return ErrorResponse(msg="文件不存在")

        object_key = file_obj.file_url
        if not object_key:
            return ErrorResponse(msg="文件地址为空")

        tmp_dir = os.path.join(MEDIA_ROOT, "tmp_ocr", str(uuid.uuid4()))
        os.makedirs(tmp_dir, exist_ok=True)

        t0 = time.time()
        try:
            save_path = download_file(object_key, save_path=tmp_dir)
            logger.info("[资质OCR] 下载耗时 %.2fs, file_id=%s, object_key=%s", time.time() - t0, file_id, object_key)
            if not save_path:
                return ErrorResponse(msg="文件下载失败")

            t1 = time.time()
            result = ocr_qualification(save_path)
            logger.info("[资质OCR] 识别耗时 %.2fs, 总耗时 %.2fs", time.time() - t1, time.time() - t0)
            return DetailResponse(data=result, msg="识别成功")
        except Exception as e:
            logger.error("[资质OCR] 识别失败 (%.2fs): %s", time.time() - t0, str(e), exc_info=True)
            return ErrorResponse(msg=f"识别失败: {str(e)}")
        finally:
            try:
                if os.path.exists(tmp_dir):
                    shutil.rmtree(tmp_dir)
            except Exception:
                logger.debug("OCR 临时目录清理失败: %s", tmp_dir, exc_info=True)

    def get_file_list(self, request):
        """
        获取文件列表
        """
        file_list_id  = self.request.data.get("file_list")
        file_info = FileList.objects.filter(id=file_list_id).first()
        if file_info:
            return FileListSerializer(file_info).data
        return None

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        file_info = self.get_file_list(self. request)
        data = serializer.data
        data["file_list"] = file_info
        return DetailResponse(data=data, msg="新增成功")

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
        response_serializer = QualificationSerializer(instance, request=request)
        data = response_serializer.data
        # 使用CompanyInfoSerializer重新序列化以获取完整的file_list对象
        file_info = self.get_file_list(self.request)
        return DetailResponse(data=response_serializer.data, msg="更新成功")
