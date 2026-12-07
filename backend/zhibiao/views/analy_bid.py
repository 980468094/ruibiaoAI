import asyncio
import logging
import os.path
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import json

logger = logging.getLogger(__name__)

import requests


from asgiref.sync import sync_to_async
from rest_framework import serializers
from django.views import View
from django.http import StreamingHttpResponse
from django.db import transaction

from dvadmin.system.models import FileList
from dvadmin.utils.json_response import SuccessResponse, ErrorResponse
from dvadmin.utils.permission import CustomPermission
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from zhibiao.Util.download_file import download_file
from zhibiao.Util.mineru import parse_doc
from zhibiao.models import TaskBidAnaly, TaskBid
from zhibiao.copilot_analyzer import run_copilot_analyzer_sync
from zhibiao.services.word_budget import (
    TARGET_LEAF_WORDS,
    pages_to_words,
    plan_chapter_targets,
    plan_leaf_grouping,
    words_per_page,
)


def build_tech_catalogue_prompt(task_bid) -> str:
    """技术标目录清单 prompt（字数与粒度指令由目标页数与排版设置现算）。

    粒度用**预计算对照表**而非自然语言描述：模型做除法不可靠，但查表可靠。
    每章叶子数达到三级门槛（单章预算 >8000 字）时，表里直接给出
    「G 个二级分组 × 每组 S 个三级子项」的结构指令，不让模型自己判断何时下探三级。

    章数引导（2026-10-08）：用户要求「章节数少点、深度做深点」——prompt 硬性
    引导归并成 3~6 章（最多 8），并把查表从「参考」升级为「逐章数量与层级
    完全对齐 + 自检核对」，否则模型会自行挑 8 个平行板块再无视查表行。
    """
    total_words = pages_to_words(
        task_bid.write_words,
        task_bid.bid_layout,
        task_bid.bid_table,
        task_bid.bid_flow,
    )
    per_page = words_per_page(task_bid.bid_layout, task_bid.bid_table, task_bid.bid_flow)
    table = plan_chapter_targets(total_words)
    rows = []
    for n1, k in sorted(table.items()):
        grouping = plan_leaf_grouping(k)
        if grouping:
            g, s = grouping
            rows.append(
                f"  - 一级 {n1} 章 → 每章 {k} 个叶子节，拆为 {g} 个二级分组、"
                f"每组约 {s} 个三级子项（x.y.z）")
        else:
            rows.append(f"  - 一级 {n1} 章 → 每章 {k} 个二级子项（两级即可）")
    rows = "\n".join(rows)
    return f"""
现在需要根据招标文件要求编写技术标部分。你必须调用 search_document 工具（一次传多个关键词）来获取招标文件内容，不要凭记忆作答。

第一步：调用 search_document，keywords 传入：["技术规格", "供货范围", "技术参数", "工艺要求", "施工要求", "工期", "质量标准", "验收标准", "安全文明施工", "货物清单", "技术规范"]。
第二步：基于搜索结果，按以下要求生成技术标编写目录清单。

**目录来源硬性约束（违反即为无效输出）**：
    1. 技术标章节的唯一来源是招标文件中真实存在的技术内容：技术规范书/技术规格书、技术标准、供货范围、货物需求、工程量清单、设备材料清单、图纸说明、施工或工艺要求、验收标准。
    2. 严禁把下列内容当作技术标章节的来源或替代：
       - “评标办法”“评分标准”“评分细则”中的评审项、评分因素、分值表、加分项；
       - “投标文件格式”“投标文件组成”“投标文件目录”中的表格式章节名（如“投标函”“法定代表人身份证明”“开标一览表”“投标书附录”）；
       - 与投标文件封装、装订、份数、密封、递交有关的形式性要求。
       这些属于商务或形式内容，写成技术标章节即为错误输出。
    3. 无技术内容时的兜底（必须执行）：若按第一步检索后确认招标文件正文中没有实质技术内容（该章节正文只有“详见附件”“详见图纸”“附后”“另册”等指向性文字，或检索结果为空），则按项目类型与行业通用做法输出一份粗略的技术标框架目录，并保证第2条中的禁止项一条都不出现。目录中不要写任何缺失说明，系统会另行标注。

**标题风格硬性约束（避免AI生成特征）**：
    1. **禁止使用冒号”：”或括号”（）”进行解释说明**（例如不能写”PAC投加系统：撬装化集成设计”，应写”PAC投加系统设计”）。
    2. **禁止在标题中直接写出具体参数或数值**（如≥5000Gs、1400rpm、SS304等），参数应放到正文或表格中。
    3. **禁止使用”实现路径””保障措施””机制分析””验证方法”等冗长虚词**，改用”设计””方案””配置”等简洁名词。
    4. **标题应为名词短语或动宾短语，不含完整句式**（例如”设备吊装与对中调整”而非”如何进行设备吊装与对中调整”）。
    5. **禁止列举式标题**（如”防泄漏、防腐蚀、防堵塞”应改为”安全防护”）。
    6. **二级标题禁止使用”分组一””分组二””分组三”等无意义编号命名**，必须是反映该组子项内容的描述性名称（如”制造工艺””质量体系””证书检测”）。

1. 生成技术标目录
   **一级章节必须归并成少数大板块**：通常 3~6 章，最多不超过 8 章。
   宁少勿多、宁深勿扁——把并列小节合并进所属板块，靠章内分层体现深度；
   严禁把招标文件的每个小标题都抬成一个一级章，也不为凑数拆章。
   确定一级章节数后，**每章的子项数量与层级结构必须与下表该行完全一致**
   （这是按单节约 {TARGET_LEAF_WORDS} 字推算好的，直接查表：子项数量不得自行增减，
   表中该行写几项就输出几项）：

{rows}

   表中标注「拆为 N 个二级分组」的章**必须**用三级结构：
   - 二级标题是该组子项内容的**描述性名称**（如"制造工艺""质量体系""功能配置"），不直接承载正文；
   - 三级子项（x.y.z）才是写作叶子，且该章三级子项总数必须达到表中叶子节数；
   - **二级标题禁止用"分组一""分组二"等编号命名**，必须是反映该组实质内容的简洁名词。
   标注「两级即可」的章保持两级，不要画蛇添足加三级。不设四级标题。

2. **总字数目标**：技术标正文约 {total_words} 字（按每页约 {per_page} 字的排版折算）。
   **字数越大子项越细分**；字数较少时保持两级即可。
3. 章节标题生成要严格依托招标文件相关要求生成，生成的题目要遵循清晰简洁的特征，每个标题字数控制在12字以内（极特殊情况不超过15字）。
4. **输出编号格式硬性约束（违反即为无效输出）**：
   - 每行「编号 + 空格 + 标题」：一级章节用 1、2、3…，二级子项必须带父级编号（1.1、1.2…），三级同理（1.1.1）。
   - 严禁用「一、」「（一）」「第一章」等中文序号编号；严禁每章内部从 1 重新编号——第 2 章的子项是 2.1、2.2，不是 1、2。
   - 示例（第 2 章为三级结构）：
     1 设计说明
     1.1 项目概况与设计范围
     1.2 设计依据与主要技术经济指标
     2 规划设计方案
     2.1 总平面布置
     2.1.1 功能分区
     2.1.2 交通组织
5. 只需输出技术标目录清单即可，商务部分无需编写。
6. **直接输出目录清单内容，不要有额外赘述**
**输出前自检（内部执行，不输出）**：
- 检查即将输出的目录是否符合招标文件技术评分准则以及技术偏离表要求，内容符合“**技术深度 + 证据支撑 + 逻辑严谨 + 语言专业**”的特点，并确认没有把评标办法评审项或投标文件格式章节名当作技术标章节。
- **逐章核对查表**：一级章数是否在 3~8 章内；每一章的子项数量与层级是否与表中该章行一致——标注三级的章必须出现 x.y.z 行且三级子项总数达标，标注「两级即可」的章不得出现三级；任何一章与表不符即为无效输出，须重写后再输出。
"""


class AnalyBidModels(View):
    async def get(self, request):
        # 支持多文件上传：file_ids 逗号分隔；兼容旧 file_id 单文件参数
        file_ids_str = request.GET.get('file_ids', None)
        file_id = request.GET.get('file_id', None)
        task_id = request.GET.get('task_id', None)

        if file_ids_str:
            try:
                file_ids = [int(x.strip()) for x in file_ids_str.split(',') if x.strip()]
            except ValueError:
                return ErrorResponse(msg="file_ids 参数格式错误")
        elif file_id:
            file_ids = [int(file_id)]
        else:
            return ErrorResponse(msg="缺少文件id参数")

        if not file_ids:
            return ErrorResponse(msg="文件id不能为空")

        # 批量查询文件，按用户传入顺序排列（ORM 用 sync_to_async 包装）
        files_qs = await sync_to_async(list)(FileList.objects.filter(id__in=file_ids))
        files_map = {f.id: f for f in files_qs}
        files = []
        missing_ids = [fid for fid in file_ids if fid not in files_map]
        if missing_ids:
            return ErrorResponse(msg=f"未找到文件: id={','.join(map(str, missing_ids))}")
        for fid in file_ids:
            files.append(files_map[fid])

        # 更新任务表：file_ids 存所有 id 列表，file_list 指向第一个文件以兼容旧代码
        try:
            await sync_to_async(TaskBid.objects.filter(id=task_id).update)(
                file_ids=file_ids,
                file_list=files[0],
            )
        except Exception as e:
            return ErrorResponse(msg="招标文件信息更新失败")

        # 直接删除已有数据，不需要先查询
        await sync_to_async(TaskBidAnaly.objects.filter(task_id=task_id).delete)()

        # 文件下载放到生成器内部：让响应立即开始，下载进度可流式推送
        files_info = []
        for file in files:
            file_type = file.file_url.split('.')[-1].lower()
            if file_type not in ['pdf', 'docx', 'doc', 'txt']:
                return ErrorResponse(msg=f"暂不支持当前文件类型: {file.name}")
            files_info.append({
                'file_path': None,  # 将在生成器内下载
                'file_url': file.file_url,
                'file_name': file.name or '',
                'file_type': file_type,
                'file_id': file.id,
            })

        async def safe_event_stream():
            """SSE 异步生成器：将同步 event_stream 通过 asyncio.Queue 桥接为异步流"""
            async for event in self._async_from_sync_event_stream(files_info, task_id, file_ids):
                yield event

        response = StreamingHttpResponse(safe_event_stream(),
                                         content_type='text/event-stream')
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'  # 禁用 uvicorn/代理缓冲，保证 SSE 实时推送
        return response

    async def _async_from_sync_event_stream(self, files_info, task_id, file_ids):
        """将同步 event_stream 生成器桥接为异步生成器（后台线程运行，通过 asyncio.Queue 产出）"""
        loop = asyncio.get_running_loop()
        q = asyncio.Queue()
        sentinel = object()

        def _run():
            try:
                for item in self.event_stream(files_info, task_id, file_ids):
                    asyncio.run_coroutine_threadsafe(q.put(item), loop).result()
            except Exception as e:
                logger.exception(f"[analy_bid] 解析流异常: {e}")
                asyncio.run_coroutine_threadsafe(
                    q.put(f"event: error\ndata: {json.dumps({'message': f'解析失败: {str(e)}', 'type': 'parse_error'})}\n\n"),
                    loop,
                ).result()
            finally:
                asyncio.run_coroutine_threadsafe(q.put(sentinel), loop).result()

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()

        while True:
            # 15 秒内队列无数据则发一条 SSE 注释心跳，防止代理/浏览器因空闲超时断连
            try:
                item = await asyncio.wait_for(q.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            if item is sentinel:
                break
            yield item


    def event_stream(self, files_info, task_id, file_ids, user=None):
        """SSE事件流生成器，支持多文件合并解析

        Args:
            files_info: list[dict]，每个元素含 file_path/file_name/file_type/file_id
            file_ids: list[int]，所有文件 id（用于回传给前端进度事件）
        """
        # 立即推送首个事件：强制刷新响应头、建立 SSE 流，避免 uvicorn/代理缓冲导致前端干等
        yield f"event: start\ndata: {json.dumps({'message': '开始解析招标文件', 'file_count': len(files_info)})}\n\n"

        # 循环处理每个文件：转 markdown 后拼接为合并 md
        md_chunks = []
        temp_files_to_cleanup = []
        first_file_id = files_info[0]['file_id']  # 用第一个文件 id 兼容下游进度事件

        for info in files_info:
            file_path = info.get('file_path')
            file_url = info.get('file_url')
            file_type = info['file_type']
            file_name = info['file_name']

            # 文件下载移到生成器内部：让响应立即开始，下载进度可流式推送
            if not file_path and file_url:
                yield f"event: preprocess\ndata: {json.dumps({'message': f'正在下载文件: {file_name}'})}\n\n"
                loop = asyncio.new_event_loop()

                def _download():
                    try:
                        return download_file(file_url)
                    finally:
                        loop.close()

                with ThreadPoolExecutor(max_workers=1) as ex:
                    file_path = ex.submit(_download).result()
                if not file_path:
                    yield f"event: error\ndata: {json.dumps({'message': f'文件访问失败: {file_name}', 'type': 'download_error'})}\n\n"
                    return
                info['file_path'] = file_path  # 写回，供后续合并 md 使用

            # 处理 file_path 可能是 URL 的情况
            local_file_path = self._ensure_local_file(file_path)
            if local_file_path != file_path:
                temp_files_to_cleanup.append(local_file_path)

            try:
                if file_type in ('docx', 'doc'):
                    # 统一解析服务：docx 走 mammoth→HTML→md（保留标题/表格结构），
                    # .doc 自动先转 .docx（临时目录内转换并自动清理）；平台导出的
                    # 反斜杠 zip 条目 docx 由服务内 repair_docx 规范化
                    from application.util.document_parsing import docx_to_markdown
                    md_content = docx_to_markdown(local_file_path)
                elif file_type == 'pdf':
                    # 调用 MinerU 云 API 解析 PDF，直接返回 markdown 文本。
                    # 先查本地解析缓存（按内容 sha256）：同一文件重试/二次分析
                    # 直接复用，省掉整轮上传+轮询。缓存未命中才走云端。
                    # PDF 解析耗时较长，用线程执行 + 进度回调，实时推送 SSE 进度给前端
                    import queue
                    from application.util.parse_cache import file_sha256, get_cached_markdown, store_markdown

                    content_sha = file_sha256(local_file_path)
                    cached_md = get_cached_markdown(content_sha)
                    if cached_md is not None:
                        logger.info(f"[analy_bid] 文件 {file_name} 命中解析缓存，跳过 MinerU 云端解析")
                        yield f"event: pdf_convert\ndata: {json.dumps({'event_type': 'pdf_convert_start', 'total_pages': None, 'total_batches': 1, 'message': '命中本地解析缓存，直接复用上次结果'}, ensure_ascii=False)}\n\n"
                        yield f"event: pdf_convert\ndata: {json.dumps({'event_type': 'pdf_convert_done', 'total_pages': None, 'total_batches': 1, 'message': 'PDF 解析完成（命中缓存）'}, ensure_ascii=False)}\n\n"
                        md_content = cached_md
                    else:
                        progress_queue: queue.Queue = queue.Queue()

                        def _on_progress(event_type: str, data: dict):
                            progress_queue.put(("progress", event_type, data))

                        result_holder: dict = {"md": None, "error": None}

                        def _do_parse():
                            try:
                                result_holder["md"] = parse_doc(
                                    pdf_file=local_file_path,
                                    output_dir=None,
                                    backend="api",
                                    on_progress=_on_progress,
                                )
                            except Exception as e:
                                result_holder["error"] = e
                                logger.exception(f"[analy_bid] 文件 {file_name} 解析异常")

                        parse_thread = threading.Thread(target=_do_parse)
                        parse_thread.start()

                        # 主循环：实时推送进度事件，直到解析线程结束。
                        # 线程结束后还要取空队列：末尾事件（如 pdf_convert_done）可能在
                        # is_alive() 判定前一刻才入队，只看存活标志会把它丢在队列里。
                        while parse_thread.is_alive() or not progress_queue.empty():
                            try:
                                ev_kind, ev_type, ev_data = progress_queue.get(timeout=0.5)
                                if ev_kind == "progress":
                                    yield f"event: pdf_convert\ndata: {json.dumps({'event_type': ev_type, **ev_data}, ensure_ascii=False)}\n\n"
                            except queue.Empty:
                                continue

                        parse_thread.join()

                        if result_holder["error"]:
                            raise result_holder["error"]
                        md_content = result_holder["md"]
                        if md_content:
                            store_markdown(content_sha, md_content, file_name)
                elif file_type == 'txt':
                    with open(local_file_path, 'r', encoding='utf-8') as f:
                        md_content = f.read()
                else:
                    yield f"event: error\ndata: {json.dumps({'message': f'文件 {file_name} 不支持的类型: {file_type}', 'type': 'conversion_error'})}\n\n"
                    return
            except Exception as e:
                logger.exception(f"[analy_bid] 文件 {file_name} 转换失败")
                yield f"event: error\ndata: {json.dumps({'message': f'文件 {file_name} 解析失败: {str(e)}', 'type': 'conversion_error'})}\n\n"
                return

            # 拼接到合并 md，每个文件前加文件名分隔标记
            md_chunks.append(f"\n\n# ===== 文件: {file_name} =====\n\n{md_content}")

        # 清理临时下载文件
        for tmp in temp_files_to_cleanup:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except Exception as e:
                    print(f"清理临时文件失败: {str(e)}")

        # 合并 md 写入临时文件（与第一个文件同目录，便于后续清理）
        merged_md_dir = os.path.dirname(files_info[0]['file_path'])
        merged_md_path = os.path.join(merged_md_dir, f"merged_{task_id}.md")
        with open(merged_md_path, 'w', encoding='utf-8') as f:
            f.write("".join(md_chunks))

        # 保存合并 md 路径到数据库
        TaskBid.objects.filter(id=task_id).update(md_file_path=merged_md_path)
        task_bid = TaskBid.objects.filter(id=task_id).first()

        # 业务类型自动识别（规则优先、LLM 兜底）：写回 bid_kind 并实时推送前端。
        # 任何异常都不能阻塞解析主流程，失败时保持原值。
        bid_kind_event = self._classify_and_save_bid_kind(task_bid, merged_md_path, task_id)
        if bid_kind_event:
            yield f"event: bid_kind\ndata: {json.dumps(bid_kind_event, ensure_ascii=False)}\n\n"

        # 生成带行号的索引文件
        file_name_base = os.path.splitext(os.path.basename(merged_md_path))[0]
        md_index_file_path = os.path.join(os.path.dirname(merged_md_path), f"{file_name_base}_index.md")
        with open(merged_md_path, 'r', encoding='utf-8') as infile, \
                open(md_index_file_path, 'w', encoding='utf-8') as outfile:
            for line_num, line in enumerate(infile, start=1):
                # 每行前加上 [行号], 原文
                outfile.write(f"[{line_num}], {line}")

        # 按段读取文档内容
        yield f"event: start\ndata: {json.dumps({'message': '开始按段读取合并文档内容'})}\n\n"
        # 从7个维度解析招标文件（工程类）
        # 为每个分析维度标注 node_type，驱动三源优先级(招标格式源)
        from zhibiao.services.tender_node_classifier import QUESTION_NODE_TYPE
        questions = [
            {
                "name": "all_info",
                "title": "项目执行摘要",
                "prompt": """
                    生成一份简洁的项目执行摘要（电梯演讲风格），让读者能在30秒内理解项目全貌。
                    你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。
                    第一步：调用 search_document，keywords 传入：["项目类型", "采购方式", "公开招标", "邀请招标", "工程建设", "货物采购", "服务咨询"]。
                    第二步：再调 search_document，keywords 传入：["招标范围", "采购标的", "合同估算价", "预算", "标段", "交货期", "招标人", "采购方"]。
                    第三步：综合两次搜索结果，输出需覆盖以下维度，每个维度1-2句话：

                    - **项目定位**：项目类型（工程建设/货物采购/服务咨询）、采购方式（公开招标/邀请招标/竞争性谈判）
                    - **行业领域**：所属行业（如智慧城市、交通、能源、医疗等）、应用场景
                    - **项目规模**：预算金额（含币种）、标段数量、项目周期
                    - **核心目标**：采购标的物、主要建设内容、预期效果
                    - **采购人**：招标单位名称（全称）
                    - **潜在投标人画像**：主要面向什么样的供应商（需具备什么资质类型、规模要求）
                    - **时间节点**：提交投标文件截止时间、开标时间、评标时间（如有明确安排）

                    要求：纯文本叙述，不使用列表、表格、emoji，仅使用Markdown标题标记层级。
                """
            },
            {
                "name": "base_info",
                "title": "基本信息解析",
                "prompt": """
                     从招标文件中提取基本信息。你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。

                        【步骤1】调用 search_document，keywords 传入：["项目名称", "招标人", "采购方", "项目编号", "合同估算价", "包件划分", "招标范围"]。
                        【步骤2】基于步骤1结果，再调 search_document，keywords 传入：["投标截止时间", "开标时间", "开标地点", "资格要求", "资质要求", "最高限价", "投标保证金"]。
                        【步骤3】若前两步仍有字段未找到，继续用 search_document 搜索未命中字段对应的关键词（如"签字盖章要求"、"保密要求"、"承诺项"、"质量标准"、"工期"、"评标时间"）。
                        【步骤4】对于明显占位符（如"__年__月__日"）、空白或模板化文本，标注为"未填写具体值"。

                        严格按以下顺序和规范输出：
                            1. 项目名称：[项目名称]
                            2. 招标单位：[采购方全称]
                            3. 项目编号：检查文件头、页脚及招标公告部分，注意编号格式一致性（如包含年份、序列号）
                            4. 项目份额分配：多包件时列明各包预算金额或权重；单包件标注"不适用"
                            5. 项目预算/最高限价：
                               - 明确金额数值、币种、是否含税。若为税率说明（如"一般计税方法"），需关联推断含税性
                            6. 提交投标文件截止时间：精确到分钟，若引用外部表格（如招标日程安排表）需注明引用源
                            7. 开标时间：同上，区分电子/线下开标的具体时间点
                            8. 开标地点：线下地址需包含具体会议室；电子平台需注明登录方式
                            9. 评标时间（如有明确安排）：[时间]，注明评审时长
                            10. 供应商资格要求：
                               - 分项列出资质类型（如设计资质、信用等级）、等级要求（甲级/乙级）、人员资格（注册执业证书）
                               - 拒绝联合体投标需单独注明
                            11. 签字/盖章要求：明确电子签章位置（如声明函扉页）、签名类型（电子签名/手写）、失效后果
                            12. 其他供应商需承诺项：工期（日历天）、质量标准（如合格）、服务响应（现场派驻）、法律承诺（无串标）
                            13. 保密要求：范围（标底、评审细节）、期限（合同约定）、违约责任（赔偿损失）
                """
            },
            {
                "name": "evaluation_contract",
                "title": "评标办法合同条款",
                "prompt": """
                    从招标文件中提取评标办法和合同条款。你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。
                    第一步：调用 search_document，keywords 传入：["评标办法", "评标方法", "综合评估法", "最低投标价法", "评标基准价", "投标报价得分", "评分标准", "评审因素", "权重"]。
                    第二步：再调 search_document，keywords 传入：["合同条款", "付款条件", "预付款", "进度款", "质保金", "验收标准", "违约责任", "索赔条款"]。
                    第三步：综合两次搜索结果，按以下结构输出：

                    【评标办法部分】
                    1. 评审方式：综合评估法/经评审的最低投标价法/性价比法等
                    2. 评审因素权重分配（如有明确分值分布）：
                       - 价格因素：权重/分值
                       - 技术因素：权重/分值（如施工组织设计、技术方案、设备配置）
                       - 商务因素：权重/分值（如资质业绩、信誉）
                    3. 各项评审因素具体评分标准原文

                    【合同条款部分】
                    1. 付款条件：预付款比例、进度款支付方式、结算方式、质保金比例
                    2. 验收标准：验收方式、验收节点、验收文档要求
                    3. 违约责任：延误工期违约、質量不达标违约、索赔条款

                    要求：优先提取原文条款，分类清晰呈现。
                """
            },
            {
                "name": "qualification_info",
                "title": "资格要求",
                "prompt": """
                    重点提取供应商资格要求。你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。
                    第一步：调用 search_document，keywords 传入：["资格要求", "投标人资格", "资质要求", "施工总承包", "设计资质", "资质等级", "甲级", "乙级"]。
                    第二步：再调 search_document，keywords 传入：["业绩要求", "类似项目", "项目经理", "技术负责人", "注册建造师", "财务要求", "注册资本", "信誉要求", "信用记录"]。
                    第三步：综合两次搜索结果，按以下结构输出：

                    1. 资质要求：
                       - 企业资质：资质类型（如施工总承包、专业承包、设计资质）、等级要求（甲级/乙级/一级/二级）
                       - 有效期限：资质证书有效期要求
                    2. 业绩要求：
                       - 类似项目业绩：数量要求、规模要求、年代要求
                       - 业绩证明材料：合同/验收报告/业主证明
                    3. 人员要求：
                       - 项目经理：资格要求（注册建造师、安全B证等）
                       - 技术负责人：职称要求、专业要求
                       - 其他人员：八大员/特殊工种等配置要求
                    4. 财务要求：注册资本、营业收入、资产负债率要求
                    5. 信誉要求：信用记录、无行贿受贿记录等

                    要求：分项列出，具体数值明确标注。
                """
            },
            {
                "name": "invalid_info",
                "title": "废标条款",
                "prompt": """
                    列明所有导致投标无效的条款。你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。
                    第一步：调用 search_document，keywords 传入：["废标", "无效投标", "否决投标", "实质性偏离", "重大偏差", "不响应", "资格条件不达标"]。
                    第二步：再调 search_document，keywords 传入：["形式错误", "密封", "逾期送达", "签署不全", "盖章不规范", "份数不足", "围标串标", "低于成本价", "未缴纳保证金", "投标有效期"]。
                    第三步：综合两次搜索结果，按以下结构输出：

                    1. 实质性偏离：
                       - 未响应核心技术参数、工期要求、质量标准
                       - 资格条件不达标
                    2. 形式错误：
                       - 文件未密封、逾期送达
                       - 签署不全、盖章不规范
                       - 投标文件份数不足
                    3. 法律违规：
                       - 围标串标证据
                       - 报价低于成本价
                       - 虚假材料、业绩造假
                    4. 其他情形：
                       - 未缴纳保证金
                       - 投标有效期不足
                       - 违反保密约定
                       - 联合体投标违规

                    要求：条款分类清晰，引用原文依据。
                """
            },
            {
                "name": "price_requirements",
                "title": "报价要求",
                "prompt": """
                    提取报价相关要求。你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。
                    第一步：调用 search_document，keywords 传入：["最高限价", "最高投标限价", "控制价", "下浮率", "投标报价", "清单报价", "费率报价", "总价包干"]。
                    第二步：再调 search_document，keywords 传入：["工程量清单", "综合单价", "价格调整", "设计变更", "材料价格波动", "报价有效期", "投标保证金"]。
                    第三步：综合两次搜索结果，按以下结构输出：

                    1. 最高限价：
                       - 最高投标限价金额（如有）
                       - 价格下浮率要求（如有）
                    2. 报价方式：
                       - 清单报价/费率报价/总价包干
                       - 报价币种、汇率要求
                       - 报价有效期
                    3. 工程量清单：
                       - 清单编制依据（规范、定额）
                       - 清单项目特征描述要求
                       - 综合单价调整规则
                    4. 价格调整条款：
                       - 设计变更调价
                       - 材料价格波动调价
                    5. 投标保证金：
                       - 金额/比例
                       - 缴纳方式
                       - 退还条件

                    要求：具体数值和要求明确列出。
                """
            }
        ]
        # 为每个分析维度注入 node_type(基于 question name 映射)
        for _q in questions:
            _q["node_type"] = QUESTION_NODE_TYPE.get(_q.get("name", ""), "other")
        shangwu_prompt = [
                            {
                            "name": "gc_info",
                            "title": "商务投标文件格式",
                            "is_catalogue": True,
                            "catalogue_kind": "business",
                            "prompt": """
                                              我需要根据招标文件生成一份完整的商务标目录清单。你必须调用 search_document 工具获取招标文件内容，不要凭记忆作答。

                                               【步骤一：获取招标文件的完整结构】
                                               调用 search_document，keywords 传入：["投标文件格式", "评标办法", "投标人资格要求", "评分项"]。
                                               这一步的目的是获取招标文件中关于"需要提交什么材料"以及"评分要求提供什么证明"的全部信息。

                                               【步骤二：整合生成商务标目录】
                                               根据搜索结果，按以下逻辑整合成一份商务标目录：

                                               1. 先从"投标文件格式"章节提取所有明确的格式模板（如封面、法定代表人身份证明、授权委托书、承诺书、偏离表、投标函、报价表等）
                                               2. 再从"评标办法/评分项"和"资格要求"章节提取需要提供的证明材料（如业绩证明、试验报告、信用报告、资质证书、财务证明等），这些材料可能没有单独模板但招标文件要求必须提供
                                               3. 将上述材料按商务标实际编制习惯分组排列，使用专业、简洁的目录命名（不要直接使用招标文件的章节标题当目录名，要转换成投标人实际写标书时使用的名称）

                                               【目录分组参考】
                                               按商务标编制习惯，目录通常包括以下分组（根据招标文件实际内容取舍）：
                                               - 投标函及开标相关（投标函、开标一览表、法定代表人身份证明、授权委托书）
                                               - 企业资质资格（营业执照、资质证书、体系认证、试验检测报告等）
                                               - 财务状况（财务报告、纳税证明、资信证明等）
                                               - 业绩证明（业绩汇总表、合同、发票等）
                                               - 信用与承诺（信用查询报告、诚信承诺书、响应承诺函等）
                                               - 商务条款偏离表
                                               - 技术条款偏离表
                                               - 报价相关（分项报价表、设备配置说明等）
                                               - 其他材料

                                               【输出要求】
                                               1. 输出格式统一用正文格式，主章节用"1.""2."，子项用"1.1""1.2"。
                                               2. 所有标题仅输出章节名称文字，严禁在标题后添加括号、破折号或任何形式的补充说明、备注、解释性文字或编制提示。
                                               3. 不要出现如"（强制性提供）"、"（含...）"、"（根据...要求）"等后缀，保持标题干净、专业。
                                               4. 目录分组名称要专业、简洁，符合实际标书编制习惯（如不要出现"资格证明材料审查包"这种招标文件原文分组名）。
                                               5. 每个分组下的子项必须是招标文件中实际要求提供的材料，不要编造。
                                               6. 示例：
                                                  1 投标函及开标相关
                                                  1.1 投标函
                                                  1.2 开标一览表
                                                  1.3 法定代表人身份证明
                                                  1.4 法定代表人授权委托书
                                                  2 企业资质资格
                                                  2.1 企业营业执照
                                                  2.2 型式试验报告
                                                  ……
                                             """
                        }
        ]
        jishu_prompt = [
            {
                    "name": "bid_info",
                    "title": "技术投标文件格式",
                    "is_catalogue": True,
                    "catalogue_kind": "tech",
                    "prompt": build_tech_catalogue_prompt(task_bid),
                },
            {
                "name": "tech_requirements",
                "title": "技术要求",
                "prompt": """
                提取完整的技术规格、参数、工艺要求。你必须调用 search_document 工具（一次传多个关键词）来获取内容，不要凭记忆作答。
                第一步：调用 search_document，keywords 传入：["技术规格", "技术参数", "规格型号", "标准规范", "国标", "行标", "工艺要求", "施工工艺", "质量控制点"]。
                第二步：再调 search_document，keywords 传入：["工程概况", "项目概况", "建设规模", "工期要求", "质量标准", "验收规范", "安全文明施工", "环境保护", "材料设备", "品牌要求"]。
                第三步：综合两次搜索结果，按以下结构输出：

                1. 工程概况/项目概况：建设规模、主要工程量、工程特点
                2. 施工技术要求：
                   - 规格型号：具体技术规格、标准规范（如国标、行标、地标）
                   - 工艺要求：施工工艺、方法流程、质量控制点
                   - 材料设备要求：品牌要求（指定/同等优先）、规格参数
                3. 工期要求：总工期日历天数、节点工期要求
                4. 质量要求：质量标准（合格/优良等）、验收规范
                5. 安全文明施工要求：安全生产、文明施工、环境保护要求

                要求：提取原文完整段落，不要精简、不存在内容。
            """
            }
        ]
        if task_bid.bid_type == 0:
            questions.extend(
                jishu_prompt
            )
        elif task_bid.bid_type == 1:
            # shangwu_prompt 是列表，需展开后追加（否则 questions 会出现嵌套列表）
            questions.extend(shangwu_prompt)
        else:
            # 商务+技术（bid_type=2）：必须产出与目录消费端一致的**两个独立分析项**
            # （技术投标文件格式 / 商务投标文件格式）。三个消费端——
            # write_catalogue.process_catalogue、write_full_catalogue.generate_catalogue_str、
            # write_catalogue_detail.prepare_questions —— 全部按这两个 analy_name 匹配；
            # 旧版合并项「标书目录（商务+技术）」与消费端命名协议脱节（该 prompt 已删除），
            # 会导致 TaskCatalogueSummary 为空、writecataloguefull 报"服务错误，请重新尝试"。
            questions.extend(shangwu_prompt + jishu_prompt)
        # 统一为所有分析维度注入 node_type(shangwu/concat 的 question 也标注)
        for _q in questions:
            _q["node_type"] = QUESTION_NODE_TYPE.get(_q.get("name", ""), _q.get("node_type", "other"))

        # 发送问题开始事件
        start_events_str = []
        for i, question in enumerate(questions):
            start_events_str.append({"index": i, "name": question["name"], "title": question["title"]})
        yield f'event: question_start\ndata:{json.dumps(start_events_str)}\n\n'
        # 发送开始处理的进度事件
        yield f'event: question_starting\ndata:共计{len(questions)}个问题，请稍等...\n\n'

        # 并行处理所有问题，实时发送进度（使用合并 md 路径与第一个文件 id）
        yield from self.process_questions_parallel(questions, merged_md_path, task_id, first_file_id)
        # 发送完成事件
        yield f"event: complete\ndata: {json.dumps({'results': []})}\n\n"

    def _classify_and_save_bid_kind(self, task_bid, merged_md_path: str, task_id) -> dict | None:
        """识别业务类型并写回 TaskBid.bid_kind，返回给前端的 SSE 事件数据。

        识别失败（规则与 LLM 都无法判断/调用异常）返回 None，bid_kind 保持原值。
        """
        try:
            from zhibiao.services.bid_kind_classifier import classify_bid_kind, BID_KIND_LABELS

            with open(merged_md_path, 'r', encoding='utf-8') as f:
                md_text = f.read()
            result = classify_bid_kind(md_text)
            if result is None:
                logger.info(f"[analy_bid] 任务 {task_id} 业务类型无法判定，保持原值")
                return None
            kind, source = result
            if task_bid is not None:
                TaskBid.objects.filter(id=task_bid.id).update(bid_kind=kind)
                logger.info(f"[analy_bid] 任务 {task_bid.id} 业务类型识别为 {kind}({BID_KIND_LABELS[kind]})，来源: {source}")
            return {"bid_kind": kind, "label": BID_KIND_LABELS[kind], "source": source}
        except Exception as e:
            logger.warning(f"[analy_bid] 业务类型识别异常，保持原值: {e}")
            return None

    def process_questions_parallel(self, questions, file_path, task_id, file_id):
        """
        并行处理所有问题，每个问题完成时实时发送进度更新
        每个问题由 copilot-sdk 智能体完成（复用共享 CopilotClient，CLI 子进程只启动一次）
        """
        import queue

        end_events = []
        total_questions = len(questions)
        completed_count = 0

        # 中央队列：worker 将所有事件放到这里，主线程从此队列读取并转发 SSE
        central_queue = queue.Queue()

        print("问题处理开始", total_questions)

        def worker(question_item, index):
            """工作线程函数：以 copilot-sdk 智能体解析单个问题"""
            run_copilot_analyzer_sync(
                question=question_item,
                md_file_path=file_path,
                central_queue=central_queue,
                qid=str(index),
            )

        # 启动线程池执行（共享 client 支持并发 session）
        # 并发上限 4：LLM 调用存在限流风险，过高并发易触发 model.call_failure
        max_workers = min(total_questions, 4) if total_questions > 0 else 1
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            for i, question in enumerate(questions):
                try:
                    futures.append(executor.submit(worker, question, i))
                except RuntimeError:
                    # 解释器关闭或 executor 已 shutdown 时，停止提交并优雅退出
                    logger.warning(f"[analy_bid] executor 已关闭，停止提交剩余任务（已提交 {len(futures)}/{total_questions}）")
                    break

            # 主循环：从中央队列获取事件并转 SSE
            start_time = time.time()
            while completed_count < total_questions:
                try:
                    event = central_queue.get(timeout=1)
                except queue.Empty:
                    # 队列为空：若所有 worker 已结束则退出，否则继续等待
                    if all(f.done() for f in futures) and central_queue.empty():
                        break
                    if time.time() - start_time > 900:
                        print("处理超时，停止等待")
                        break
                    continue

                etype = event.get("type")
                if etype == "progress":
                    # 进度消息暂不单独推送（前端 stpeTwo 无对应事件处理），仅记录日志
                    print(f"  [{event.get('id')}] {event.get('message')}")
                    continue

                completed_count += 1
                index = int(event["id"]) if str(event.get("id", "")).isdigit() else 0
                question_item = questions[index] if index < len(questions) else {}
                name = question_item.get("name", "")
                title = question_item.get("title", "")

                if etype == "done":
                    result = event.get("chunk", "") or ""
                    # 目录类解析项空结果视为失败：空行入库会让目录生成步骤在很久
                    # 之后才以 LLM 解析错误的形式爆炸，且用户无从知道根因在解析。
                    if question_item.get("is_catalogue") and not result.strip():
                        logger.warning(
                            "[analy_bid] 目录解析项 %s 结果为空，报错并不入库（重试已在 analyzer 内完成）",
                            title)
                        yield f'event: question_error\ndata:{json.dumps({
                            "completed": completed_count,
                            "total": total_questions,
                            "percentage": round(completed_count / total_questions * 100),
                            "error": {
                                "name": name,
                                "title": title,
                                "message": f"「{title}」解析结果为空，请重新解析招标文件",
                            },
                        }, ensure_ascii=False)}\n\n'
                        continue
                    created_id = self.save_to_database(question_item, result, task_id)
                    # 发送单个问题完成的进度事件，包含解析结果
                    progress_data = {
                        "completed": completed_count,
                        "total": total_questions,
                        "percentage": round(completed_count / total_questions * 100),
                        "current": {"name": name, "title": title, "node_type": question_item.get("node_type", "other")},
                        # 包含当前完成的结果，用于实时更新 fxDetail
                        "result": {
                            "index": created_id,
                            "name": name,
                            "title": title,
                            "result": result,
                            "file_id": file_id,
                        },
                    }
                    yield f'event: question_progress\ndata:{json.dumps(progress_data)}\n\n'
                    end_events.append(progress_data["result"])
                elif etype == "error":
                    # 发送错误事件
                    error_data = {
                        "completed": completed_count,
                        "total": total_questions,
                        "percentage": round(completed_count / total_questions * 100),
                        "error": {
                            "name": name,
                            "title": title,
                            "message": event.get("error", "未知错误"),
                        },
                    }
                    yield f'event: question_error\ndata:{json.dumps(error_data)}\n\n'

        print(f"处理完成，共计{total_questions}个问题，已完成{completed_count}")
        return end_events

    def _ensure_local_file(self, file_path):
        """
        确保文件路径是本地文件路径，如果不是则下载到本地临时文件
        :param file_path: 文件路径，可能是URL或本地路径
        :return: 本地文件路径
        """
        # 检查是否为URL
        if file_path.startswith('http://') or file_path.startswith('https://'):
            try:
                # 下载文件到临时文件
                response = requests.get(file_path)
                response.raise_for_status()

                # 创建临时文件
                suffix = os.path.splitext(file_path)[1]
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                temp_file.write(response.content)
                temp_file.close()

                return temp_file.name
            except Exception as e:
                raise Exception(f"下载文件失败: {str(e)}")
        else:
            # 已经是本地文件路径
            return file_path

    def save_to_database(self, question, result, task_id):
        """
        保存结果到数据库
        """
        if not task_id:
            return 0

        try:
            with transaction.atomic():
                task_instance = TaskBid.objects.filter(id=task_id).first()
                if task_instance:
                    TaskBid.objects.filter(id=task_id).update(task_status=1)
                    task_bid_analy = TaskBidAnaly.objects.create(
                        task=task_instance,
                        analy_name=question['title'],
                        result=result
                    )
                    return task_bid_analy.id
        except Exception as e:
            logger.exception("标书解析结果保存到数据库失败: task_id=%s, analy_name=%s", task_id, question.get('title'))
        return 0


# 其他序列化器和视图集保持不变
class TaskBidAnalySerializer(CustomModelSerializer):
    title = serializers.CharField(source='analy_name', required=False)

    class Meta:
        model = TaskBidAnaly
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')


# 这里是创建/更新时的列化器
class TaskBidAnalyCreateUpdateSerializer(CustomModelSerializer):
    """
    任务标书解析创建/更新序列化器
    """
    # 添加title字段映射，与TaskBidAnalySerializer保持一致
    title = serializers.CharField(source='analy_name', required=False)

    class Meta:
        model = TaskBidAnaly
        fields = '__all__'
        read_only_fields = ('creator',)


class TaskBidAnalyViewSet(CustomModelViewSet):
    """
    任务标书解析视图集
    """
    queryset = TaskBidAnaly.objects.all()
    serializer_class = TaskBidAnalySerializer
    create_serializer_class = TaskBidAnalyCreateUpdateSerializer
    update_serializer_class = TaskBidAnalyCreateUpdateSerializer
    # 不允许匿名访问

    permission_classes = [CustomPermission]

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True, request=request)
        return SuccessResponse(data=serializer.data, msg="获取成功")
