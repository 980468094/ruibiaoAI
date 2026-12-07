from dvadmin.utils.filters import CoreModelFilterBankend

from dvadmin.utils.json_response import SuccessResponse, DetailResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from dvadmin.system.models import FileList
from .company import FileListSerializer
from ..models import FinanceFile


class FinanceFileSerializer(CustomModelSerializer):
    """
    财务信息序列化器
    """
    file_list = FileListSerializer(read_only=True)

    class Meta:
        model = FinanceFile
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime']


class FinanceFileCreateUpdateSerializer(CustomModelSerializer):
    """
    财务信息创建/更新序列化器
    """
    class Meta:
        model = FinanceFile
        fields = '__all__'
        read_only_fields = ('creator',)


class FinanceFileViewSet(CustomModelViewSet):
    queryset = FinanceFile.objects.all()
    serializer_class = FinanceFileSerializer
    create_serializer_class = FinanceFileCreateUpdateSerializer
    update_serializer_class = FinanceFileCreateUpdateSerializer
    search_fields = ('file_name', 'certificate_no')
    extra_filter_class = [CoreModelFilterBankend]  # 当前模块设置所有用户都可访问数据

    def get_file_list(self, request=None):
        """
        获取文件列表
        """
        file_list_id = (request or self.request).data.get("file_list")
        file_info = FileList.objects.filter(id=file_list_id).first()
        if file_info:
            return FileListSerializer(file_info).data
        return None

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        file_info = self.get_file_list(request)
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
        response_serializer = FinanceFileSerializer(instance, request=request)
        return DetailResponse(data=response_serializer.data, msg="更新成功")
