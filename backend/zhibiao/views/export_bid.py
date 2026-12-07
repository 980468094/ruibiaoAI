import datetime
import os
import time
from django.http import FileResponse
from rest_framework.views import APIView
from application.settings import MEDIA_ROOT
from dvadmin.utils.json_response import ErrorResponse
from zhibiao.models import TaskCatalogueFull, TaskBid
import logging

logger = logging.getLogger(__name__)



class ExportBid(APIView):
    """
    导出标书视图集
    """
    permission_classes = []

    def post(self, request):
        """
        导出标书
        :param request:
        :return:
        """
        ctx = None
        _t0 = time.perf_counter()
        try:
            task_id = request.data.get('task_id')
            config = request.data.get('config')
            if not task_id:
                return ErrorResponse(msg="缺少任务ID参数")

            from zhibiao.Util.material_resolver import MaterialContext
            ctx = MaterialContext()
            ctx.cleanup_stale()

            from zhibiao.views.write_full_content import TaskContentDetailSerializer
            full_content = TaskCatalogueFull.objects.filter(task=task_id).order_by('index')
            serializer = TaskContentDetailSerializer(full_content, many=True)

            task_bid = TaskBid.objects.filter(id=task_id).first()
            if not task_bid:
                return ErrorResponse(msg="未找到对应的标书任务")

            from zhibiao.Util.export_styles import build_hierarchy
            from zhibiao.Util.json_export import generate_html_from_json
            children_map, root_ids = build_hierarchy(serializer.data)

            # 并发预解析全部材料链接（图片下载/PDF 转图，线程池并行），
            # 之后 generate_html_from_json 渲染正文时命中 ctx.resolved 即查即用
            from zhibiao.Util.material_resolver import pre_resolve_materials
            _t1 = time.perf_counter()
            resolved_count = pre_resolve_materials(serializer.data, ctx)
            logger.info("导出材料预解析: %d 个链接, 成功 %d, 失败 %d, 耗时 %.1fs",
                        resolved_count + len(ctx.failed), resolved_count,
                        len(ctx.failed), time.perf_counter() - _t1)

            # 新链路：JSON → HTML（单次转换，不绕 markdown）
            # ctx 必须用关键字传入——第 3 个位置参数是 level（标题层级），
            # 之前误把 MaterialContext 绑到 level 上导致 level+1 抛 TypeError
            _t2 = time.perf_counter()
            html_content = generate_html_from_json(children_map, root_ids, ctx=ctx)
            logger.info("导出正文 HTML 生成耗时 %.1fs, %.1fMB",
                        time.perf_counter() - _t2, len(html_content) / 1e6)

            now_time = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
            file_name = f'{task_bid.bid_name}投标文件_{now_time}.docx'

            base_folder = os.path.join(MEDIA_ROOT, 'export_bid')
            os.makedirs(base_folder, exist_ok=True)

            output_file = os.path.join(base_folder, file_name)

            # HTML → DOCX（单次 pandoc）
            from zhibiao.Util.export_styles import html_to_docx_single_pass
            success = html_to_docx_single_pass(html_content, task_bid, output_file, config)
            logger.info("导出完成 task=%s 总耗时 %.1fs", task_id, time.perf_counter() - _t0)

            if os.path.exists(output_file) and success:
                report_path = ctx.write_report(base_folder, task_bid.bid_name)
                if ctx.missing:
                    logger.warning("导出存在缺失材料 %d 项: %s", len(ctx.missing), ctx.summary())
                else:
                    logger.info("导出材料清单: %s", ctx.summary())
                doc_file = open(output_file, 'rb')
                response = FileResponse(doc_file)
                response['Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                response['Content-Disposition'] = f'attachment; filename*="{os.path.basename(output_file)}"'
                response["Access-Control-Allow-Origin"] = "*"
                response["Access-Control-Expose-Headers"] = "Content-Disposition, Content-Type, Content-Length, X-Material-Report, X-Material-Report-File"
                response["X-Material-Report"] = ctx.summary()
                response["X-Material-Report-File"] = os.path.basename(report_path) if report_path else ""
                return response
            else:
                return ErrorResponse(msg="文档生成失败，请稍后重试")

        except Exception as e:
            logger.error(f"导出标书失败: {str(e)}", exc_info=True)
            return ErrorResponse(msg="文档生成失败，请稍后重试")
        finally:
            if ctx is not None:
                ctx.cleanup()
