import json
import logging
from asgiref.sync import sync_to_async
from django.db import transaction
from django.views import View
from django.http import JsonResponse, StreamingHttpResponse

from dvadmin.utils.json_response import ErrorResponse
from zhibiao.Util.agents.extract_catalog import catalog_extract
from zhibiao.Util.async_sse import async_bridge_from_sync
from zhibiao.models import TaskBidAnaly, TaskCatalogueSummary, TaskBid

logger = logging.getLogger(__name__)


class WriteCatalogueSummary(View):
    async def get(self, request):
        task_id = request.GET.get('task_id')
        if not task_id:
            return ErrorResponse(msg="缺少task_id参数")

        task_info = await sync_to_async(TaskBid.objects.filter(id=task_id).first)()
        if not task_info:
            return ErrorResponse(msg="任务不存在")

        is_regenerate = request.GET.get('is_regenerate', 'true').lower() in ('true', '1', 'yes')
        if not is_regenerate:
            # 守卫模式：已有生成结果时原样返回、绝不清库（重新生成必须显式传
            # is_regenerate=true，且前端会先弹确认框提示覆盖）。
            has_saved = await sync_to_async(
                TaskCatalogueSummary.objects.filter(task=task_id).exists)()
            if has_saved:
                rows = await sync_to_async(list)(
                    TaskCatalogueSummary.objects.filter(task=task_id).order_by('index'))
                outline = [
                    {
                        "index": row.index,
                        "title": row.catalogue_title,
                        "ideas": row.ideas or "",
                        "type": row.type,
                        "score": row.score,
                    }
                    for row in rows
                ]
                return JsonResponse(
                    {"code": 2000, "data": {"outline": outline, "regenerated": False},
                     "msg": "已存在生成结果，未重新生成"},
                    json_dumps_params={"ensure_ascii": False})
        else:
            await sync_to_async(TaskCatalogueSummary.objects.filter(task=task_id).delete)()

        task_analy_instances = await sync_to_async(list)(TaskBidAnaly.objects.filter(task=task_id))
        content = []
        if task_analy_instances:
            from zhibiao.views.analy_bid import TaskBidAnalySerializer
            content = await sync_to_async(lambda: TaskBidAnalySerializer(instance=task_analy_instances, many=True).data)()

        response = StreamingHttpResponse(
            async_bridge_from_sync(self.event_stream(content, task_info)),
            content_type='text/event-stream',
        )
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response

    def event_stream(self, content, task_info):
        """SSE事件流生成器，处理问题调用大模型"""
        from django.db import close_old_connections
        close_old_connections()  # 在线程中执行 ORM 前清理陈旧连接
        yield f"event: start\ndata: {json.dumps({'message': '开始生成章目录'})}\n\n"
        try:
            result = process_catalogue(task_info, content)
        except Exception as e:
            logger.exception("章节目录生成失败")
            error_msg = f"目录生成失败，请稍后重试。错误信息：{str(e)}"
            yield f"event: error\ndata: {json.dumps({'message': error_msg}, ensure_ascii=False)}\n\n"
            return

        if isinstance(result, str):
            yield f"event: error\ndata: {json.dumps({'message': result}, ensure_ascii=False)}\n\n"
            return
        yield f'event: question_start\ndata:当前进度：0%\n\n'

        end_event = []
        try:
            created = _replace_catalogue_rows(task_info, result['outline'])
            for task_catalogue, cata in zip(created, result['outline']):
                end_event.append(
                    {"index": task_catalogue.id, "name": "catalogue_info2", "title": "章节目录编写",
                     "result": cata})
        except Exception as e:
            logger.exception("章节目录保存失败")
            error_result = f"处理失败: {str(e)}"
            end_event.append(
                {"index": 0, "name": "catalogue_info2", "title": "章节目录编写", "result": error_result})

        yield f'event: question_complete\ndata:{json.dumps(end_event)}\n\n'
        yield f"event: complete\ndata: {json.dumps(end_event)}\n\n"
        yield f"event: full_complete\ndata:所有内容处理完成\n\n"


def _replace_catalogue_rows(task_info, outline):
    """清空该任务已有目录并写入新目录。

    幂等性：同一任务被并发触发（例如刷新页面导致两次 writecatalogue 重叠）时，
    若各自"先 delete 再 bulk_create"，两个请求的 delete 都会早于对方的 create，
    结果是章节翻倍（task 149 曾出现 51 章落成 102 行）。
    这里用 TaskBid 行锁把"清空 + 重建"串行化，保证最终只保留最后一次生成的目录。

    outline 为空时抛错拒绝执行：删光旧目录再建 0 行等于静默丢失数据，
    调用方（process_catalogue）已保证不会传入空 outline，这里是最后一道闸。
    """
    if not outline:
        raise ValueError("生成的章节目录为空，已保留原有目录未做改动")

    instances = [
        TaskCatalogueSummary(
            task=task_info,
            index=i + 1,
            catalogue_title=cata['title'],
            ideas=cata['ideas'],
            type=cata['type'],
            score=cata['score']
        )
        for i, cata in enumerate(outline)
    ]
    with transaction.atomic():
        TaskBid.objects.select_for_update().filter(id=task_info.id).first()  # 取行锁，串行化并发生成
        TaskCatalogueSummary.objects.filter(task=task_info.id).delete()
        return TaskCatalogueSummary.objects.bulk_create(instances)


# 目录生成依赖的解析项：bid_type -> {analy_name: 标书类型}
# 命名与 analy_bid 的 question title 契约一致（见 analy_bid.py 对两个消费端的说明），
# 缺项或结果为空必须在生成前 fail-fast，否则空输入会一路打到 LLM 才报错。
_CATALOGUE_SOURCES = {
    0: {"技术投标文件格式": "技术标"},
    1: {"商务投标文件格式": "商务标"},
    2: {"商务投标文件格式": "商务标", "技术投标文件格式": "技术标"},
}


def process_catalogue(task_info, content):
    wanted = _CATALOGUE_SOURCES.get(task_info.bid_type)
    if wanted is None:
        return f"标书类型{task_info.bid_type}不存在"

    # 每个解析项取所有非空结果（历史上可能残留重复行）；缺项或结果为空直接报错，
    # 绝不能带着空输入继续——那会让 _replace_catalogue_rows 清空旧目录或让
    # catalog_extract 拿空串去调 LLM。
    sources = {}
    for name in wanted:
        texts = [(c.get('result') or '') for c in (content or [])
                 if c.get('analy_name') == name]
        texts = [t for t in texts if t.strip()]
        if texts:
            sources[name] = texts
    missing = [name for name in wanted if name not in sources]
    if missing:
        return (f"招标文件解析缺少「{'」「'.join(missing)}」的有效结果，"
                f"请返回第二步重新解析招标文件后再生成目录")

    result = {'outline': []}
    for name, bid_kind in wanted.items():
        for text in sources[name]:
            extracted = catalog_extract(text)
            for per_outline in extracted['outline']:
                per_outline['type'] = bid_kind
                per_outline['ideas'] = ""
                per_outline['score'] = "0分"
                result['outline'].append(per_outline)

    # 提取结果为空同样不清库：删光旧目录再建 0 行等于静默丢失数据
    if not result['outline']:
        return "未能从招标文件解析结果中提取到章节目录，请重新解析招标文件后再试"

    # 统一重编号为位置序号：TaskCatalogueSummary.index 落库用的是 i+1（见 event_stream），
    # 目录编写思路接口（writecatalougedetail）又以该序号作为 SSE 事件的 name，
    # 前端 stpeThree 用 `item.name == left[].index` 匹配回填章节内容。
    # catalog_extract 可能返回 "1.1" 这类子项编号，若不覆盖会导致前端永远匹配不上，
    # 表现为"后端在写、前端无内容输出"。
    for num, per_outline in enumerate(result['outline'], 1):
        per_outline['index'] = num
    return result
