import asyncio
import json
import logging
import re
import time
from asgiref.sync import sync_to_async
from django.views import View
from django.http import StreamingHttpResponse

from application.util.call_llms import local_llm_stream, async_local_llm_stream
from dvadmin.utils.serializers import CustomModelSerializer
from zhibiao.Util.catalogue_normalize import extract_chapter_catalog
from zhibiao.Util.resource_registry import ResourceRegistry, extract_resource_claims
from zhibiao.Util.async_sse import async_bridge_from_sync
from zhibiao.models import TaskBid, TaskBidAnaly, TaskCatalogueSummary

logger = logging.getLogger(__name__)


class TaskCatalogueSummarySerializer(CustomModelSerializer):
    """目录摘要序列化器（供 writecatalougedetail 流式输出章节思路）。"""

    class Meta:
        model = TaskCatalogueSummary
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')
        ordering = ('index',)


# 每章 prompt 携带的招标文件上下文上限（字符）：整本招标文本逐章重复嵌入会极大拖慢生成，
# 仅保留前 N 字符作为招标要求背景；固定模板/格式由按章切片的目录结构单独提供，不依赖这里的全文。
_MAX_TENDER_CHARS = 25000


class LeadingBlankFilter:
    """章节思路流式清洗：丢弃首个可见字符之前的全部空白。

    模型对部分招标文本会习惯性以空行开头（task 209 全部章节均以 "\n\n" 起始），
    不拦截的话前端 textarea 与落库的 results 都会带上开头空行。
    """

    def __init__(self) -> None:
        self._started = False

    def feed(self, chunk: str) -> str:
        """返回清洗后的可推送增量；首个可见字符出现之前返回空串。"""
        if self._started:
            return chunk
        chunk = chunk.lstrip()
        if not chunk:
            return ""
        self._started = True
        return chunk


def _normalize_idea_text(text: str) -> str:
    """章节思路落库清洗：统一换行、折叠空行、去首尾空白。

    思路是逐行「编号 标题 [写作要点：…]」结构，prompt 要求每子项独占一行、
    禁止空行；模型偶发在子项之间输出空行，对前端展示和逐行解析
    （extract_resource_claims）都是噪声，落库前统一折叠为单换行。
    """
    if not text:
        return text
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    return re.sub(r'\n{2,}', '\n', text.strip())


class WriteCatalogueSummaryDetail(View):
    MAX_WORKERS = 3  # 限制最大工作线程数（与正文编写一致，降低对 stepfun 端点并发压力，减少偶发空返回）
    CHUNK_TIMEOUT = 0.1  # 块处理超时时间(秒)


    async def get(self, request):
        task_id = request.GET.get('task_id')
        if not task_id:
            return StreamingHttpResponse(self.error_stream("缺少task_id参数"),
                                         content_type='text/event-stream')

        try:
            task_analy_instances = await sync_to_async(list)(TaskBidAnaly.objects.filter(task=task_id).order_by('-id'))
            # 按章节序号排序，避免模型默认排序(-update_datetime)导致目录思路倒序
            task_catalogue_instances = await sync_to_async(list)(TaskCatalogueSummary.objects.filter(task=task_id).order_by('index'))

            if not task_analy_instances or not task_catalogue_instances:
                return StreamingHttpResponse(self.error_stream("找不到相关任务数据"),
                                             content_type='text/event-stream')

            catalogue_serializer = await sync_to_async(lambda: TaskCatalogueSummarySerializer(task_catalogue_instances, many=True).data)()
            response = StreamingHttpResponse(
                async_bridge_from_sync(self.event_stream(task_id, catalogue_serializer, task_analy_instances)),
                content_type='text/event-stream'
            )
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'
            return response
        except Exception as e:
            return StreamingHttpResponse(self.error_stream(f"系统错误: {str(e)}"),
                                         content_type='text/event-stream')

    def error_stream(self, message):
        yield f"event: error\ndata: {json.dumps({'message': message})}\n\n"
        yield "event: complete\ndata: {}\n\n"

    def event_stream(self, task_id, catalogue_data, task_analy_instances):
        """SSE事件流生成器"""
        from django.db import close_old_connections
        close_old_connections()  # 在线程中执行 ORM 前清理陈旧连接
        try:
            # 配置加载
            task_instance = TaskBid.objects.filter(id=task_id).first()

            if not task_instance:
                yield from self.error_stream("任务实例不存在")
                return

            # 构建提示词
            prompt = self.build_prompt(task_instance.md_file_path)
            questions = self.prepare_questions(catalogue_data, prompt, task_analy_instances)

            # 发送开始事件
            yield f"event: start\ndata: {json.dumps({'message': f'开始处理{len(questions)}个问题'})}\n\n"
            start_events = [{"index": i, "name": q["name"], "title": q["title"]}
                            for i, q in enumerate(questions)]
            yield f'event: question_start\ndata:{json.dumps(start_events)}\n\n'

            # 串行处理：逐章生成，后续章节附带已占用资源上下文，避免内容重复
            stats = {"total_generated": 0}
            yield from self.process_questions_sequential(questions, task_instance, stats)

            # 发送完成事件
            yield "event: complete\ndata: {}\n\n"
            yield "event: full_complete\ndata:所有内容处理完成\n\n"
        except Exception as e:
            yield from self.error_stream(f"处理过程中出错: {str(e)}")

    def build_prompt(self, md_file_path):
        """根据投标类型构建提示词"""

        with open(md_file_path, 'r', encoding='utf-8') as f:
            prompt = f.read()
            return prompt

    def prepare_questions(self, catalogue_data, prompt, task_analy_instances):
        """准备问题列表：生成每章节的大纲及叶子节点撰写提示"""

        questions = []
        # 招标文件上下文只取前 _MAX_TENDER_CHARS 字符，避免每章重复携带整本招标文本导致输入过大/超时
        prompt = prompt[:_MAX_TENDER_CHARS]
        all_jishu_bid = ''
        all_sw_bid = ''
        for num, cata in enumerate(task_analy_instances):
            if cata.analy_name == "技术投标文件格式":
                all_jishu_bid += cata.result
            elif cata.analy_name == "商务投标文件格式":
                all_sw_bid += cata.result

        for cata in catalogue_data:
            # 章节目录结构：优先按章切片（只保留当前章子树），减小每章 prompt 输入；
            # 切不到（如格式用 "1." 编号或标题带注释）则回退整份格式文本，保证不丢结构
            if "商务" in cata["type"]:
                chapter_catalog = extract_chapter_catalog(all_sw_bid, cata['catalogue_title']) or all_sw_bid
            else:
                chapter_catalog = extract_chapter_catalog(all_jishu_bid, cata['catalogue_title']) or all_jishu_bid
            # TODO: 商务偏离表和技术偏离表暂未实现
            # 判断是否为非技术标类型
            if "商务" in cata["type"]:
                # 对于商务标和资信标，生成精确的撰写模板，仅包含当前章节内容
                questions.append({
                    "name": cata['index'],
                    "title": cata['catalogue_title'],
                    "prompt": f"""作为投标文件编制专家，请根据章索引为本章节下**每个子项**生成**写作要点**，并**优先提取招标文件为该子项提供的固定模板**（告诉正文怎么写：包含哪些内容、按什么结构、需要哪些材料）。

                                    **角色定位：**
                                    你不是在“转述”招标要求，你是在为后续正文编写提供可执行的写作要点；**若招标文件为某子项提供了固定模板/格式（范本、样式、栏目结构），必须提取该模板原文供严格套用**。

                                    **基础信息：**
                                    - 章索引：{cata['index']}
                                    - 章名称：{cata['catalogue_title']}
                                    - 招标文件内容：{prompt}
                                    - 目录类型：{cata['type']}

                                    **整体投标文件目录结构（用于动态解析子项）：**
                                    以下是当前章节的目录结构（含全部子项），请从中解析出属于【{cata['index']} {cata['catalogue_title']}】章节的所有子项。
                                    注意：子项通常以“章索引.数字”开头（如2.1、8.1）。

                                    当前章节目录结构：
                                    {chapter_catalog}

                                    **写作要点生成要求：**
                                    1. **动态解析子项列表**：根据上述完整目录结构，找到所有以“{cata['index']}.”开头的行（如8.1, 8.2, …），即为当前章节的子项。如果没有这样的行，说明本章节**没有子项**。
                                    2. **为每个子项生成内容，按以下顺序处理**：
                                       - **优先提取招标模板**：在招标文件“投标文件格式”等章节中查找该子项对应的**固定模板/格式**（如授权委托书、投标函、承诺书、开标一览表、偏离表等范本）。若找到，输出 `[撰写模板：模板原文]`，模板原文必须100%来自招标文件原文、不得改写，原文中的换行用字面 `\\n` 表示；此类子项正文应“严格按模板格式填写，仅替换企业名称等具体信息”。
                                       - **若没有固定模板**：生成写作要点——该子项需要呈现的核心内容（表格？文件清单？文字说明？）；若招标文件对该子项有明确要求（格式、内容、附材料等），先简要概括该要求作为响应背景，再说明正文如何组织。
                                       - **证照/证书类子项**（营业执照、资质证书、法定代表人身份证明、授权委托书、荣誉证书、业绩证明等），无论有无模板，要点是“直接放对应证书图片，不展开论述”。
                                       - 需要包含的材料清单（如复印件、盖章件、证明材料等）。
                                    3. **缺失处理**：如果招标文件对该子项完全没有提及，则写出该类子项的通用写作要点（通常怎么写、需要什么材料）。

                                    **输出格式要求（严格遵守）：**

                                    **情况A：当前章节有子项**
                                    - **第一行**：输出章索引和标题，标题中严禁出现说明性内容，要简洁明了，格式为：`{cata['index']} {cata['catalogue_title']}`
                                    - **之后每一行**：按子项顺序输出，格式为：
                                      `子项编号 子项标题 [撰写模板：模板原文]`（有固定模板时）或 `子项编号 子项标题 [写作要点：要点内容]`（无固定模板时）
                                    - 示例（假设有子项）：
                                    8 资格及业绩证明文件
                                    8.1 营业执照 [写作要点：直接放营业执照扫描件图片，不展开论述；若招标要求加盖公章则注明已盖章]
                                    8.2 法定代表人授权书 [撰写模板：授权委托书\n致：xxxx（招标人名称）\n我方 xxxx 作为投标人，现委托 xxxx 为我方代理人……\n法定代表人：____\n代理人：____]
                                    8.3 质量管理体系认证证书 [写作要点：直接放认证证书图片，附证书名称与编号；简要说明认证范围覆盖本次投标产品]

                                    **情况B：当前章节没有子项（重要！）**
                                    - **只输出一行**，格式为：`{cata['index']} {cata['catalogue_title']} [撰写模板：模板原文]` 或 `{cata['index']} {cata['catalogue_title']} [写作要点：要点内容]`
                                    - **严格禁止**输出类似“2.1 法定代表人授权书”这样的子项编号，因为目录中不存在子项。

                                    **通用严格要求：**
                                    - 每个子项（或整章）必须占一行。
                                    - 一个子项只用一种标记：有固定模板用 `[撰写模板：]`，无固定模板用 `[写作要点：]`。
                                    - `[撰写模板：]` / `[写作要点：]` 紧跟在标题之后，中间用一个空格分隔。
                                    - **禁止**将多个子项的内容合并到一个标记中。
                                    - `[...]` 内部**不能包含任何真实换行符**，必须是一整段；模板原文中的换行用字面 `\\n` 表示。
                                    - **禁止**输出任何其他解释性文字、注释或说明。
                                    - **禁止**自行添加目录中不存在的子项编号（如2.1、8.7等）。

                                    **强制自检（输出前必须验证）：**
                                    - [ ] 输出的第一行是否严格为“{cata['index']} {cata['catalogue_title']}”？
                                    - [ ] 是否从目录结构中正确解析出了所有属于当前章的子项（或正确识别出无子项）？
                                    - [ ] 如果没有子项，是否只输出了一行且没有添加“章索引.1”之类的编号？
                                    - [ ] 有固定模板的子项是否用 `[撰写模板：]` 输出了未改写的模板原文？
                                    - [ ] 无固定模板的子项是否用 `[写作要点：]` 输出了“怎么写”的指引（而非照抄要求）？
                                    - [ ] 证照/证书类子项是否都写了“直接放图”的要点？
                                    - [ ] 是否没有包含其他章节的标题或内容？

                                    请开始生成【{cata['index']} {cata['catalogue_title']}】章节的写作要点与模板。
                                    """
                })
            else:
                questions.append({
                    "name": cata['index'],
                    "title": cata['catalogue_title'],
                    "prompt": f"""作为投标文件编制专家，请根据章索引为本章节下**每个子项**生成**写作要点**（告诉正文怎么写：包含哪些内容模块、按什么结构、呼应招标哪些要求、可调用企业哪些材料）。
                            **角色定位：**
                                你不是在“写”投标文件，你是在为后续正文编写提供可执行的写作要点：每个子项要写什么内容、按什么结构组织、呼应招标的哪些要求、可调用企业哪些材料支撑。
                            **基础信息：**
                                - 章索引：{cata['index']}
                                - 章名称：{cata['catalogue_title']}
                                - 招标文件内容：{prompt}
                                - 目录类型：{cata['type']}
                            **完整目录结构（用于动态解析子项）：**
                            以下是当前章节的目录结构（含全部子项）。请从中解析出属于【{cata['index']} {cata['catalogue_title']}】章节的所有子项。
                            解析规则：
                            - 子项行特征：以“章索引.”开头，后跟数字和一个空格，例如“3.1 xxxx”、“3.2 xxxx”。
                            - 子子项行特征：以“章索引.子项.孙项”开头，如“3.1.1 xxxx”，属于上一级子项 3.1 的下一级（支持到四级“x.y.z.w”）。
                            - 子项列表的结束：遇到下一个以“数字.”开头且数字不等于当前章索引的行（如“4. 电气与自控系统...”），或遇到“#”标题，或到达目录结尾。
                            - 如果找不到任何“章索引.”开头的行，说明本章节没有子项（走情况B）。
                        当前章节目录结构：
                            {chapter_catalog}
                        **写作要点生成要求：**
                            1. **动态解析子项列表**：按照上述规则从完整目录结构中提取出所有属于【{cata['index']}】章的子项编号和标题。
                            2. **为每个子项生成写作要点**：要点应明确指出该子项正文怎么写——
                               - 先简要概括招标文件对该子项的明确要求（参数、设计要点、功能要求、评分标准等）作为响应背景，不整段复制原文；
                               - 再给出写作要点：该子项应包含哪些内容模块、按什么结构组织、突出哪些重点、需要哪些证明材料/表格/图；
                               - 若是证照/证书类子项，要点是“直接放对应证书图片，不展开论述”；
                               - 提示正文编写可调用企业技术资料（知识库）、人员、图库图片来支撑本子项。
                            3. **缺失处理**：如果招标文件对该子项完全没有提及，则写出该类子项的通用写作要点（通常怎么写、包含什么）。
                        **输出格式（分两种情况）：**
                            **情况A：存在子项**（解析出的子项数量>=1）
                                - 第一行：`{cata['index']} {cata['catalogue_title']}`
                                - 之后每一行：按照子项在目录中出现的顺序，每行输出一个子项，格式为：
                                  `子项编号 子项标题 [写作要点：要点内容]`（子项编号可为二级“3.1”或三级“3.1.1”等）
                                - 严格要求：
                                  - 每个子项（含三级/四级子项）必须独占一行。
                                  - `[写作要点：...]` 内部**不能包含任何换行符**，必须是一整段。
                                  - 不同子项的要点内容**绝对不能合并**到同一个`[写作要点：]`中。
                                  - 不要输出任何其他说明文字、注释、空行或分隔线。

                                **正确示例（假设章索引=3，含三级子项）：**
                                    3. xxxx
                                    3.1 xxxx [写作要点：xxxx]
                                    3.2 xxxx [写作要点：xxxx]
                                    3.2.1 xxxx [写作要点：xxxx]
                                    3.2.2 xxxx [写作要点：xxxx]

                                    **错误示例（合并输出，绝对禁止）：**
                                    3. xxxx
                                    3.1 xxxx [写作要点：xxxx]   ← 错误：把两个子项合并了

                        **情况B：没有子项**（解析出的子项数量=0）
                            - 只输出一行，格式为：
                              `{cata['index']} {cata['catalogue_title']} [写作要点：要点内容]`
                            - 示例（假设章索引=9 且目录中无子项）：
                              9. xxxx [写作要点：xxxx]

                        **强制自检（输出前必须验证）：**
                        - [ ] 是否根据目录正确判断了存在子项 or 无子项？
                        - [ ] 如果存在子项，是否每个子项都独立成行？
                        - [ ] 是否保留了三级/四级子项及其归属（如 3.2.1 属于 3.2）？
                        - [ ] 是否存在任何一行中包含两个子项的要点内容？如有，立即拆开。
                        - [ ] 每个写作要点是否是“怎么写”的指引（含内容模块/结构/材料），而非照抄招标原文？
                        - [ ] 证照/证书类子项是否都写了“直接放图”的要点？
                        - [ ] 输出中是否没有任何额外解释、注释、空行？

                        请严格按以上要求生成【{cata['index']} {cata['catalogue_title']}】章节的写作要点。

                        """
                })
        return questions

    def process_questions_sequential(self, questions, task_instance, stats=None):
        """
        串行处理章节编写思路：逐章生成，后续章节附带"已占用资源"上下文，避免跨章节内容重复。

        核心机制：
          1. 维护 ResourceRegistry，每完成一章就提取其资源声明
          2. 后续章节的 prompt 末尾追加"已占用资源"约束
          3. LLM 写作时需避开已占用资源，或改用更具体描述
        """
        # 全局资源注册表：累积各章节已声明的资源
        registry = ResourceRegistry()

        sys_prompt = """您是一名专业的投标文件写作要点编写专员，擅长为投标文件每个章节/子项生成可执行的写作要点（怎么写、写什么、需要什么材料）。您的核心任务包括：
                    1. 深度解析招标文件，提取本章节所有相关技术要求、评分标准和关键条款
                    2. 实现从招标要求到投标响应的精准转换，确保关键得分点得到充分响应
                    3. 为每个子项给出写作要点：正文应包含哪些内容模块、按什么结构组织、突出哪些重点、需要哪些证明材料/表格/图片；证照/证书类子项直接放图
                    4. 根据章节总字数合理分配各节点的深度、广度和资源配比，确保内容深度和广度的平衡
                    5. 严格保留章节索引结构，确保标题序号准确无误，输出格式严格遵循要求的文本结构，确保可直接用于投标文件编制"""

        for q_index, question in enumerate(questions):
            chapter_index = question['name']
            chapter_title = question['title']
            logger.info(f"[SequentialWrite] ========== 开始处理章节 {chapter_index} {chapter_title} "
                        f"({q_index + 1}/{len(questions)}) ==========")

            # ── 注入已占用资源上下文 ──
            occupied_context = registry.build_prompt_context()
            if occupied_context:
                # 在 prompt 末尾追加已占用资源约束
                question['prompt'] = question['prompt'] + "\n\n" + occupied_context
                logger.info(f"[SequentialWrite] 章节 {chapter_index} 附带 {len(registry.claims)} 条已占用资源约束")

            # ── 生成当前章节的写作要点（含重试逻辑）──
            full_response = ""
            idea_filter = LeadingBlankFilter()
            prompt = question['prompt']
            try:
                for attempt in range(2):
                    try:
                        for chunk in self.process_question_stream(sys_prompt, prompt):
                            chunk = idea_filter.feed(chunk)
                            if not chunk:
                                continue
                            # 流式推送
                            yield f'event: question_starting\ndata:{json.dumps([{"index": q_index, "name": question["name"], "title": question["title"], "result": chunk}])}\n\n'
                            full_response += chunk
                        # 流正常结束但内容为空 → 追加提示重试一次
                        if not full_response.strip() and attempt == 0:
                            prompt = prompt + "\n注意：请直接输出写作要点正文，不要输出任何思考过程。"
                            time.sleep(2)
                            continue
                        break
                    except BlockingIOError:
                        if attempt == 1 or full_response:
                            raise
                        time.sleep(2)
                        full_response = ""
                        idea_filter = LeadingBlankFilter()

            except Exception as e:
                logger.error(f"[SequentialWrite] 章节 {chapter_index} 生成失败: {e}", exc_info=True)
                error_item = {
                    "index": q_index,
                    "task": task_instance.id,
                    "name": question['name'],
                    "title": question['title'],
                    "result": f"处理失败: {str(e)}",
                }
                yield f'event: question_complete\ndata:{json.dumps([error_item])}\n\n'
                continue  # 继续处理下一个章节

            # ── 保存到数据库 ──
            if task_instance and full_response:
                TaskCatalogueSummary.objects.filter(
                    task=task_instance,
                    index=chapter_index
                ).update(results=_normalize_idea_text(full_response))

            # ── 提取资源声明，更新注册表 ──
            new_claims = extract_resource_claims(chapter_index, full_response)
            for claim in new_claims:
                registry.add_claim(claim)
            logger.info(f"[SequentialWrite] 章节 {chapter_index} 完成，累计已占用资源: "
                        f"{len(registry.claims)} 条 → {list(registry.get_occupied_resources())}")

            # ── 发送完成事件 ──
            complete_item = {
                "index": q_index,
                "task": task_instance.id,
                "name": question['name'],
                "title": question['title'],
                "result": "",  # 内容已通过流式推送，置空避免重复拼接
                "generated_length": len(full_response) if full_response else 0,
            }
            if not (full_response or '').strip():
                complete_item['result'] = "本章节编写思路生成失败（内容为空），请点击「重新生成」重试"

            yield f'event: question_complete\ndata:{json.dumps([complete_item])}\n\n'

            if stats is not None:
                stats['total_generated'] = stats.get('total_generated', 0) + len(full_response or '')

        logger.info(f"[SequentialWrite] 全部 {len(questions)} 个章节处理完成")

    def process_question_stream(self, sys_prompt, question_prompt):
        """处理单个问题并流式输出（同步版本，供串行处理使用）"""
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": question_prompt[:40000]},  # 截断过长提示词：100k 字符会耗尽模型输出预算导致空内容
        ]
        # 使用local_llm进行实际的LLM调用
        try:
            # 实际调用LLM获取流式响应
            for chunk in local_llm_stream(messages):
                # 只获取生成的文本部分
                yield chunk

        except Exception as e:
            # 捕获LLM调用过程中的错误
            yield f"ERROR: LLM调用失败：{str(e)}"
            import traceback
            traceback.print_exc()  # 打印详细错误信息用于调试

    async def process_question_stream_async(self, sys_prompt, question_prompt):
        """处理单个问题并流式输出（异步版本，LLM 调用在线程池中执行不阻塞 event loop）"""
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": question_prompt[:40000]},
        ]
        try:
            async for chunk in async_local_llm_stream(messages):
                yield chunk
        except Exception as e:
            yield f"ERROR: LLM调用失败：{str(e)}"
            import traceback
            traceback.print_exc()
