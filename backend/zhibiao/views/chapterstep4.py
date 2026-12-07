from rest_framework.views import APIView

from dvadmin.utils.json_response import SuccessResponse
from zhibiao.models import TaskBid, TaskCatalogueFull


class GetCataInfo(APIView):
    # 与 zhibiao 模块内其他 APIView（如 ExportBid、CatalogueSavedView）保持一致：
    # 显式清空 permission_classes，避免走全局默认的 CustomPermission
    # （按角色菜单按钮权限校验接口路径），否则未配置该接口的普通用户角色
    # 会被拦截，返回"您没有执行该操作的权限。"
    permission_classes = []

    def get(self, request):
        """
        获取当前任务的所有章节和已编写字数
        """
        task_id = request.query_params.get('task_id')
        task_instance = TaskBid.objects.get(id=task_id)
        all_have_words = task_instance.have_words
        task_cataluges = TaskCatalogueFull.objects.filter(task=task_id, level=1)
        # 获取当前任务所有章节数量
        total_chapters = len(task_cataluges)
        return SuccessResponse(data={"have_words": all_have_words, "total_chapters": total_chapters}, msg="返回成功")
