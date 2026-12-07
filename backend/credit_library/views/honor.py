from dvadmin.system.models import FileList
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import SuccessResponse, DetailResponse, ErrorResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from .company import FileListSerializer
from ..models import HonorCertificate


class HonorCertificateSerializer(CustomModelSerializer):
    """
    荣誉信息序列化器
    """
    file_list = FileListSerializer(read_only=True)

    class Meta:
        model = HonorCertificate
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime']


class HonorCertificateCreateUpdateSerializer(CustomModelSerializer):
    """
    荣誉信息创建/更新序列化器
    """

    class Meta:
        model = HonorCertificate
        fields = '__all__'
        read_only_fields = ('creator',)


class HonorCertificateViewSet(CustomModelViewSet):
    queryset = HonorCertificate.objects.all()
    serializer_class = HonorCertificateSerializer
    create_serializer_class = HonorCertificateCreateUpdateSerializer
    update_serializer_class = HonorCertificateCreateUpdateSerializer
    search_fields = ('name', 'number')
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

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        file_info = self.get_file_list(self.request)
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
        response_serializer = HonorCertificateSerializer(instance, request=request)
        data = response_serializer.data
        # 使用CompanyInfoSerializer重新序列化以获取完整的file_list对象
        file_info = self.get_file_list(self.request)
        return DetailResponse(data=response_serializer.data, msg="更新成功")
