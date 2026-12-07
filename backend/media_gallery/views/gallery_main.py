import logging

from django.db.models import Count

from dvadmin.utils.json_response import SuccessResponse, DetailResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from ..models import Gallery, GalleryImage
from media_gallery.utils import delete_milvus_vectors

logger = logging.getLogger(__name__)


class GallerySerializer(CustomModelSerializer):
    """
    图库序列化器
    """
    class Meta:
        model = Gallery
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime', 'image_count']

class GalleryCreateUpdateSerializer(CustomModelSerializer):
    """
    图库创建/更新序列化器
    """
    class Meta:
        model = Gallery
        fields = '__all__'
        read_only_fields = ('creator', 'image_count')


class GalleryViewSet(CustomModelViewSet):
    queryset = Gallery.objects.all()
    serializer_class = GallerySerializer
    create_serializer_class = GalleryCreateUpdateSerializer
    update_serializer_class = GalleryCreateUpdateSerializer
    # 个人图库强制"仅本人可见"，不叠加部门数据范围过滤（避免无部门用户被整体拦截）
    extra_filter_class = []

    def get_queryset(self):
        if self.request.user.is_superuser:
            return Gallery.objects.all()
        return Gallery.objects.filter(creator=self.request.user)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True, request=request)
            data = serializer.data
        else:
            serializer = self.get_serializer(queryset, many=True, request=request)
            data = serializer.data
        # 一次聚合查询所有图库的图片数量，避免逐库遍历的 N+1 查询
        gallery_ids = [item["id"] for item in data]
        count_map = {}
        if gallery_ids:
            count_map = dict(
                GalleryImage.objects.filter(gallery_id__in=gallery_ids)
                .values("gallery_id")
                .annotate(total=Count("id"))
                .values_list("gallery_id", "total")
            )
        for per_data in data:
            per_data["image_count"] = count_map.get(per_data["id"], 0)
        if page is not None:
            return self.get_paginated_response(data)
        return SuccessResponse(data=data, msg="获取成功")

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        # 先清理该图库下所有图片的向量，再删除数据库记录（清理失败不影响删除）
        image_ids = list(instance.images.values_list("id", flat=True))
        if image_ids:
            delete_milvus_vectors(image_ids)
        instance.delete()
        return DetailResponse(data=[], msg="删除成功")
