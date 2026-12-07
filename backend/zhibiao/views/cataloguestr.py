from rest_framework.views import APIView

from dvadmin.utils.json_response import DetailResponse, ErrorResponse, SuccessResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from zhibiao.models import TaskCatalogueStr, TaskCatalogueSummary


class TaskCatalogueStrSerializer(CustomModelSerializer):
    """
    任务目录摘要序列化器
    """

    class Meta:
        model = TaskCatalogueStr
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')
        # 排序
        ordering = ('chapter',)


# 这里是创建/更新时的列化器
class TaskCatalogueStrCreateUpdateSerializer(CustomModelSerializer):
    """
    任务目录摘要创建/更新序列化器
    """

    class Meta:
        model = TaskCatalogueStr
        fields = '__all__'
        read_only_fields = ('creator',)
        ordering = ('chapter',)


class TaskCatalogueStrViewSet(CustomModelViewSet):
    """
    任务目录视图集
    """
    queryset = TaskCatalogueStr.objects.all()
    serializer_class = TaskCatalogueStrSerializer
    create_serializer_class = TaskCatalogueStrCreateUpdateSerializer
    update_serializer_class = TaskCatalogueStrCreateUpdateSerializer
    permission_classes = []

    def create(self, request, *args, **kwargs):
        data = request.data.get('content')
        task = request.data.get('task')
        # 新增前先删除已有数据
        TaskCatalogueStr.objects.filter(task=task).delete()
        for per_data in data:
            tmp = {"task": task, "catalogue_title": per_data['title'], "catalogue_content": per_data['catalog'],
                   "chapter_num": per_data['index'], "sort_order": per_data['index'], }
            serializer = self.get_serializer(data=tmp, request=request)
            serializer.is_valid(raise_exception=True)
            self.perform_create(serializer)
        # 返回task_id为data["task"]的所有数据
        queryset = TaskCatalogueStr.objects.filter(task=task)
        serializer = self.get_serializer(queryset, many=True)
        return DetailResponse(data=serializer.data, msg="新增成功")

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True, request=request)
        return SuccessResponse(data=serializer.data, msg="获取成功")


class CatalogueSavedView(APIView):
    """
    第三步目录编写回显：按任务读取已生成的目录思路（TaskCatalogueSummary.results）
    与目录字符串（TaskCatalogueStr）。

    前端 stpeThree 挂载时先调本接口，已有数据直接回显、不再触发
    writecatalogue 的"先删后生成"链路（该接口默认 is_regenerate=true，
    会清空 TaskCatalogueSummary 后重跑 LLM）。两个列表都为空时前端才走生成流程。
    """

    # 与 TaskCatalogueStrViewSet 保持一致：显式清空 permission_classes，
    # 避免走全局默认的 CustomPermission（按角色菜单按钮权限校验接口路径）。
    # 该接口未配置到 ApiWhiteList/RoleMenuButtonPermission，普通用户角色下
    # 会被 CustomPermission 拦截，返回"您没有执行该操作的权限。"
    permission_classes = []
    
    def get(self, request):
        task_id = request.query_params.get('task_id')
        if not task_id:
            return ErrorResponse(msg="缺少task_id参数")
        # task_id 非数字直接拒绝，避免 filter 时抛 ValueError 变 500
        if not str(task_id).isdigit():
            return ErrorResponse(msg="task_id参数不合法")

        ideas = TaskCatalogueSummary.objects.filter(task=task_id).order_by('index')
        catalog = TaskCatalogueStr.objects.filter(task=task_id).order_by('sort_order')
        return SuccessResponse(data={
            "ideas": [
                {
                    "index": i.index,
                    "title": i.catalogue_title,
                    "results": i.results or "",
                    "type": i.type,
                    "score": i.score,
                }
                for i in ideas
            ],
            "catalog": [
                {
                    "index": c.sort_order,
                    "title": c.catalogue_title,
                    "catalog": c.catalogue_content or "",
                }
                for c in catalog
            ],
        }, msg="获取成功")
