import json
import logging
import queue

from asgiref.sync import sync_to_async

from django.db import transaction
from django.db.models import Max
from django.http import StreamingHttpResponse
from rest_framework import serializers
from rest_framework.decorators import action
from django.views import View
from dvadmin.utils.json_response import DetailResponse, ErrorResponse, SuccessResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from zhibiao.Util.directory_tree import parse_outline_to_tree
from zhibiao.Util.catalogue_normalize import extract_chapter_catalog
from zhibiao.Util.async_sse import async_bridge_from_sync
# 纯证照类判据与写作链路的「只放图」硬规则同源：该常量是仓库里唯一的
# 证照类代码级路由，写作链路就是用它决定「本章只输出一行证书图片」。
from zhibiao.copilot_writer import _CERT_IMAGE_KEYWORDS
from zhibiao.models import TaskCatalogueSummary, TaskBid, TaskCatalogueFull, TaskCatalogueStr, TaskBidAnaly
from zhibiao.services.word_budget import (
    GRANULARITY_RATIO_HIGH,
    GRANULARITY_RATIO_LOW,
    TARGET_LEAF_WORDS,
    allocate_by_structure,
    pages_to_words,
    plan_leaf_grouping,
    target_leaves,
)

logger = logging.getLogger(__name__)


class WriteCatalogueFull(View):
    async def get(self, request):
        # 跟进文件id读取文件并解析
        task_id = request.GET.get('task_id', None)
        response = StreamingHttpResponse(
            async_bridge_from_sync(self.full_process_stream(task_id)),
            content_type='text/event-stream'
        )
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response

    def full_process_stream(self, task_id):
        """整合三个步骤的完整流程（SSE）"""
        # try:
        yield f"event: stage_start\ndata: {json.dumps({'stage': 1, 'message': '开始生成目录字符串'})}\n\n"
        for event in self.generate_catalogue_str(task_id):
            yield event

    def generate_catalogue_str(self, task_id):
        """生成目录字符串（每章含完整子节点目录，供后续 parse_outline_to_tree 建树）"""
        from django.db import close_old_connections
        close_old_connections()  # 在线程中执行 ORM 前清理陈旧连接
        catalogue_detail = list(TaskCatalogueSummary.objects.filter(task_id=task_id).order_by('index'))
        if not catalogue_detail:
            yield f"event: error\ndata: {json.dumps({'message': '服务错误，请重新尝试'})}\n\n"
            return
        if TaskCatalogueStr.objects.filter(task_id=task_id).exists():
            TaskCatalogueStr.objects.filter(task_id=task_id).delete()
        task_bid = TaskBid.objects.filter(id=task_id).first()
        # 纯商务标不按字数约束（write_words 只对技术部分有意义）
        is_pure_business = task_bid and task_bid.bid_type == 1
        total_words = 0 if is_pure_business else (task_bid.write_words if task_bid else 0)
        if is_pure_business or not task_bid:
            word_desc = '不设字数'
        else:
            estimated = pages_to_words(
                task_bid.write_words, task_bid.bid_layout, task_bid.bid_table, task_bid.bid_flow)
            word_desc = f'总字数要求{estimated}字'

        # 预加载商务/技术投标文件格式全文，用于按章切片出含子节点的目录
        all_jishu_bid = ''
        all_sw_bid = ''
        for ana in TaskBidAnaly.objects.filter(task_id=task_id):
            if ana.analy_name == "技术投标文件格式":
                all_jishu_bid += (ana.result or '')
            elif ana.analy_name == "商务投标文件格式":
                all_sw_bid += (ana.result or '')

        yield f"event: start\ndata: {json.dumps({'message': f'开始生成{len(catalogue_detail)}个章节目录，{word_desc}'})}\n\n"

        all_content = {"isDone": False, "content": []}
        for cata in catalogue_detail:
            # 按章切片出含子节点的完整目录：优先匹配当前章的子树；
            # 匹配不到时**不是**「回退整份格式文本」，而是退化成一行无子项的
            # 章节标题（`extract_chapter_catalog` 返回空 → `or` 兜底那行）。
            # 从撰写思路提取子项编号行的旧兜底已在 9b34e1b 删除。
            if "商务" in cata.type:
                chapter_catalog = extract_chapter_catalog(all_sw_bid, cata.catalogue_title) or f"{cata.index} {cata.catalogue_title}"
            else:
                chapter_catalog = extract_chapter_catalog(all_jishu_bid, cata.catalogue_title) or f"{cata.index} {cata.catalogue_title}"
            catalog = chapter_catalog

            TaskCatalogueStr.objects.create(
                task=task_bid,
                catalogue_title=cata.catalogue_title,
                catalogue_content=catalog,
                chapter_num=cata.index,
                sort_order=cata.index,
            )
            all_content["content"].append({
                "title": cata.catalogue_title,
                "index": cata.index,
                "catalog": catalog,
                "status": "DONE",
            })

        all_content["isDone"] = True
        yield f"event: question_starting\ndata:{json.dumps(all_content)}\n\n"
        yield f"event: complete\ndata:{json.dumps(all_content)}\n\n"


class WriteCatalogueFullJson(View):
    """
    将目录字符串转为完整的树状JSON格式
    """

    async def get(self, request):
        task_id = request.GET.get('task_id')
        response = StreamingHttpResponse(
            async_bridge_from_sync(self.full_process_stream(task_id)),
            content_type='text/event-stream'
        )
        response['Cache-Control'] = 'no-cache'
        response['X-Accel-Buffering'] = 'no'
        return response

    def full_process_stream(self, task_id):
        """整合三个步骤的完整流程（SSE）"""
        yield f"event: stage_start\ndata: {json.dumps({'stage': 2, 'message': '开始转换目录结构'})}\n\n"
        for event in self.convert_to_tree(task_id):
            yield event

    def convert_to_tree(self, task_id):
        from django.db import close_old_connections
        close_old_connections()  # 在线程中执行 ORM 前清理陈旧连接
        catalogue_str = TaskCatalogueStr.objects.filter(task=task_id)
        if not catalogue_str.exists():
            yield f"event: error\ndata: {json.dumps({'message': '数据未找到，请重新尝试'})}\n\n"
            return
        task_bid = TaskBid.objects.filter(id=task_id).first()
        # 纯商务标不按字数分配（word_count=0）；技术标按目标页数 × 排版折算字数
        is_pure_business = bool(task_bid and task_bid.bid_type == 1)
        if is_pure_business or not task_bid:
            total_words = 0
        else:
            total_words = pages_to_words(
                task_bid.write_words, task_bid.bid_layout, task_bid.bid_table, task_bid.bid_flow)
        word_desc = '不设字数' if is_pure_business else f'总字数要求{total_words}字'
        yield f"event: start\ndata: {json.dumps({'message': f'开始生成{len(catalogue_str)}个章节目录，{word_desc}'})}\n\n"

        all_content = {"isDone": False, "content": []}
        # 按持久化顺序重排 TaskCatalogueSummary.index（按 title 匹配），
        # 确保撰写思路与重排后的章节顺序正确关联（正文写作按 index 匹配撰写思路）
        for s in catalogue_str.order_by('chapter_num'):
            TaskCatalogueSummary.objects.filter(
                task_id=task_id, catalogue_title=s.catalogue_title
            ).update(index=s.chapter_num)
        # 章节类型（技术标/商务标），用于商务章节跳过字数分配
        chapter_types = {
            s.index: (s.type or '') for s in TaskCatalogueSummary.objects.filter(task_id=task_id)
        }

        # ── 第一遍：解析全部章节树（纯 Python，不调 LLM）──
        # 分配需要 ΣL（全书叶子总数），必须先把所有章的叶子数收齐才能算每章该分多少字。
        # 解析本身很快，不影响 SSE 的逐步输出。
        # ⚠️ 本遍刻意**不**预置 all_content["content"] 的槽位，原因见第二遍的注释。
        parsed_chapters = []
        for cata_detail in catalogue_str.order_by('chapter_num'):
            is_business = '商务' in chapter_types.get(cata_detail.chapter_num, '')
            try:
                # 建树使用章节的完整目录字符串（含子项），目录模式页面需要展示子节点。
                parsed_json = parse_outline_to_tree(cata_detail.catalogue_content)[0]
                if not self.validate_catalogue_structure(parsed_json):
                    raise ValueError("生成的目录结构不符合树状要求")
                parsed_chapters.append({
                    'cata_detail': cata_detail,
                    'parsed_json': parsed_json,
                    'leaf_titles': self._collect_leaves(parsed_json),
                    'is_business': is_business,
                    'error': None,
                })
            except Exception as e:
                parsed_chapters.append({
                    'cata_detail': cata_detail,
                    'parsed_json': None,
                    'leaf_titles': [],
                    'is_business': is_business,
                    'error': str(e),
                })

        # ── 粒度校验（AC3）：实际叶子数不在 target × [0.5, 2.0] 内则单章重生成一次 ──
        # 必须跑在 tech_leaf_counts / allocate_by_structure **之前**：
        # 重生成会改写 item['leaf_titles']，新叶子数要反馈进分配。
        if total_words > 0 and task_bid:
            tech_items = [x for x in parsed_chapters if not x['error'] and not x['is_business']]
            n1 = len(tech_items)
            for item in tech_items:
                target = target_leaves(total_words, n1)
                actual = len(item['leaf_titles'])
                ok, ratio = self._check_granularity(actual, target)
                if ok:
                    continue
                chapter_words = int(total_words / n1) if n1 else total_words
                logger.warning(
                    "[catalogue_granularity] 章节 %r 叶子数 %s 偏离目标 %s (ratio=%.2f)，触发单章重生成",
                    item['cata_detail'].catalogue_title, actual, target, ratio)
                if not self._try_regenerate(item, task_bid, chapter_words, target):
                    continue
                # 重生成后仍不通过 → 接受并记日志（强行拆合会造出假标题，伤害大于字数不准）
                ok2, ratio2 = self._check_granularity(len(item['leaf_titles']), target)
                if not ok2:
                    logger.warning(
                        "[catalogue_granularity] 章节 %r 重生成后仍偏离 (ratio=%.2f)，接受并继续",
                        item['cata_detail'].catalogue_title, ratio2)

        # ── 纯证照类叶子识别（spec §8 的同类理由）──
        # 这类叶子的正文按写作 prompt **只输出一行证书图片**（约 5 字），篇幅由
        # 材料本身决定、不是「写」出来的 —— 给它字数目标既无意义也做不到，
        # 且会让它在收尾对账里被当成「严重欠写」而遭到扩写。故 word_count 记 0
        # 并**不计入 ΣL**（否则会稀释其他章的叶片预算）。
        # 判据复用写作链路的证照路由 `_CERT_IMAGE_KEYWORDS`，不另立词表。
        for item in parsed_chapters:
            if item['error']:
                item['cert_leaf_titles'] = set()
                continue
            item['cert_leaf_titles'] = {
                t for t in item['leaf_titles'] if self._is_cert_leaf(t)
            }

        # ── 分配：纯结构，只看叶子数（不看撰写思路文本长度）──
        # 证照类叶子不参与分配：章的叶子数只数「可写正文的叶子」，
        # 全为证照的章（如「资格审查资料」）根本不给预算 —— 它既不在 ΣL 里，
        # 也不在 alloc 里，落库时每个叶子经 leaf_alloc.get(title, 0) 自然归 0。
        tech_leaf_counts = {}
        cert_only_chapters = []
        for item in parsed_chapters:
            if item['error'] or item['is_business']:
                continue
            writable = sum(
                1 for t in item['leaf_titles'] if t not in item['cert_leaf_titles'])
            if writable > 0:
                tech_leaf_counts[item['cata_detail'].chapter_num] = writable
            else:
                cert_only_chapters.append(item['cata_detail'].catalogue_title)
        if cert_only_chapters:
            logger.info(
                "[convert_to_tree] 任务 %s 的纯证照章节不参与字数分配: %s",
                task_id, cert_only_chapters)
        alloc = allocate_by_structure(total_words, tech_leaf_counts)
        if not alloc and tech_leaf_counts:
            # allocate_by_structure 对 total_words<=0 / 空输入返回 {}；
            # 有技术标章节却拿不到分配 → 视为「无分配」，各叶子 word_count 记 0（不猜、不硬塞）
            logger.warning(
                "[convert_to_tree] 结构分配为空（task=%s, 技术标章数=%s, total_words=%s），"
                "本次不分配字数", task_id, len(tech_leaf_counts), total_words)

        # ── 第二遍：落库 + SSE ──
        # 槽位在本遍「处理到哪一章就追加哪一章」（与旧链路一致），而不是第一遍
        # 一次性预置：前端 stpeFour 对 content 里**每个**项都无条件
        # `JSON.parse(item.catalog)`，尚未处理的章节若提前以 catalog='' 出现会抛
        # SyntaxError，并中断 sseService 同批事件的后续消息（其余章的目录直接丢失、
        # 甚至收不到 complete 而一直 loading）。故保持逐步增长的事件语义。
        for item in parsed_chapters:
            cata_detail = item['cata_detail']
            slot = {
                "title": cata_detail.catalogue_title,
                "index": cata_detail.chapter_num,
                "status": "GENERATING",
                "catalog": ''
            }
            all_content["content"].append(slot)
            if item['error']:
                slot['status'] = "FAILED"
                slot['error'] = item['error']
                yield f"event: question_complete\ndata:{json.dumps(all_content)}\n\n"
                continue
            try:
                # 商务标章节不按字数分配（word_count=0），避免按页数字数硬性约束
                if item['is_business']:
                    leaf_alloc = {}
                else:
                    leaf_words = alloc.get(cata_detail.chapter_num, {}).get('leaf_words', 0)
                    # 证照类叶子**不进** leaf_alloc —— save_catalog_with_word_count
                    # 用 `leaf_alloc.get(title, 0)` 取数，缺席即落 0（非 None、非报错）。
                    # 只影响分配，不影响生成：这些叶子照旧会被写。
                    leaf_alloc = {
                        t: leaf_words for t in item['leaf_titles']
                        if t not in item['cert_leaf_titles']
                    }
                tree_data_with_db_ids = self.save_catalog_with_word_count(
                    cata_detail, item['parsed_json'], task_bid,
                    leaf_alloc, is_business=item['is_business'])

                # 给每个节点添加编号
                def assign_numbers(node, prefix=""):
                    for i, child in enumerate(node["children"], 1):
                        number = f"{prefix}{i}" if not prefix else f"{prefix}.{i}"
                        child["title"] = f"{number}. {child['title']}"
                        assign_numbers(child, number)

                for i, root in enumerate([tree_data_with_db_ids], cata_detail.chapter_num):
                    root["title"] = f"{i}. {root['title']}"
                    assign_numbers(root, str(i))

                slot['catalog'] = json.dumps(tree_data_with_db_ids)
                slot['status'] = "COMPLETED"
            except Exception as e:
                slot['status'] = "FAILED"
                slot['error'] = str(e)

            yield f"event: question_complete\ndata:{json.dumps(all_content)}\n\n"

        all_content['isDone'] = True
        all_content['word_count'] = total_words
        TaskBid.objects.filter(id=task_id).update(task_status=2)
        yield f"event: complete\ndata:{json.dumps(all_content)}\n\n"

    @staticmethod
    def _is_cert_leaf(title: str) -> bool:
        """叶子是否为「纯证照类」（营业执照/资质证书/试验报告…）。

        复用写作链路的证照路由 `_CERT_IMAGE_KEYWORDS`（`copilot_writer.py`）：
        同一份词表既决定「本章只输出一行证书图片」，也决定「本叶子不给字数目标」，
        二者必须同源 —— 否则又会出现「按 1600 字要求一个只该贴图的节」。
        """
        return any(k in (title or "") for k in _CERT_IMAGE_KEYWORDS)

    # -----------------------------
    # 目录粒度校验 / 单章重生成（spec §4.3.3）
    # -----------------------------
    def _check_granularity(self, actual_leaves: int, target: int) -> tuple[bool, float]:
        """目录粒度校验：实际叶子数落在 target × [0.5, 2.0] 内即通过。

        target <= 0（无法判定）时放行，不卡流程。返回 (是否通过, 实际比值)。
        """
        if not target or target <= 0:
            return (True, 0.0)
        ratio = actual_leaves / target
        return (GRANULARITY_RATIO_LOW <= ratio <= GRANULARITY_RATIO_HIGH, ratio)

    def _build_regenerate_prompt(self, chapter_title: str, chapter_words: int, target: int) -> str:
        """单章目录重生成的硬指令 prompt。

        target 达到 ``plan_leaf_grouping`` 门槛（单章预算 >8000 字）时要求三级结构，
        否则输出纯二级清单 —— 与 ``build_tech_catalogue_prompt`` 的查表口径同源，
        避免粒度校验把解析阶段生成的三级目录压平回两级。
        """
        grouping = plan_leaf_grouping(target)
        if grouping:
            g, s = grouping
            return f"""
请只为技术标章节「{chapter_title}」重新生成子项目录。

本章预算 {chapter_words} 字，请拆成约 {target} 个叶子节，每个约 {TARGET_LEAF_WORDS} 字：
用 {g} 个二级子项（x.y），每个二级子项下挂约 {s} 个三级子项（x.y.z）。二级子项标题是反映该组内容的描述性名称（如"制造工艺""质量体系"），不直接承载正文，写作叶子是三级子项。
**二级标题禁止用"分组一""分组二"等编号命名。**
直接输出子项清单（形如 `1.1 xxx`、`1.1.1 xxx`），不要重复输出本章标题本身，不要输出其它章节。
每个标题控制在 12 字以内，不要带参数数值，不要用冒号或括号做解释。
"""
        return f"""
请只为技术标章节「{chapter_title}」重新生成二级子项清单。

本章预算 {chapter_words} 字，请拆成约 {target} 个二级子项，每个约 {TARGET_LEAF_WORDS} 字。
直接输出二级子项清单（形如 `1.1 xxx`、`1.2 xxx`），不要重复输出本章标题本身，不要输出其它章节。
每个子项标题控制在 12 字以内，不要带参数数值，不要用冒号或括号做解释。
"""

    def _regenerate_chapter_catalogue(
        self, task_bid: TaskBid | None, cata_detail, chapter_words: int, target: int,
    ) -> str | None:
        """单章目录重生成：返回规范化的目录字符串，失败返回 None。

        走与解析阶段同一条 analyzer 链路（同一个 CopilotLoop 单例），
        保证 normalize_catalogue 规范化行为一致。
        """
        md_path = getattr(task_bid, 'md_file_path', '') or ''
        if not md_path:
            logger.warning(
                "[catalogue_granularity] 任务 %s 无 md_file_path，跳过单章重生成",
                getattr(task_bid, 'id', None))
            return None

        from zhibiao.copilot_analyzer import run_copilot_analyzer_sync

        question = {
            'name': 'bid_info',
            'title': '技术投标文件格式',
            'is_catalogue': True,
            'catalogue_kind': 'tech',
            'prompt': self._build_regenerate_prompt(
                cata_detail.catalogue_title, chapter_words, target),
        }
        central_queue: queue.Queue = queue.Queue()
        try:
            run_copilot_analyzer_sync(
                question=question,
                md_file_path=md_path,
                central_queue=central_queue,
                qid='regen',
            )
        except Exception as e:
            logger.warning(
                "[catalogue_granularity] 章节 %r 重生成调用异常(%s)，接受原目录",
                cata_detail.catalogue_title, e)
            return None
        result = ''
        while True:
            try:
                evt = central_queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(evt, dict) and evt.get('type') == 'done':
                result = evt.get('chunk') or ''
            elif isinstance(evt, dict) and evt.get('type') == 'error':
                logger.warning(
                    "[catalogue_granularity] 重生成失败 %s: %s",
                    cata_detail.catalogue_title, evt.get('error'))
        return result or None

    def _try_regenerate(self, item: dict, task_bid, chapter_words: int, target: int) -> bool:
        """对单个章节尝试重生成目录。

        成功 → 就地更新 ``item['cata_detail'].catalogue_content`` /
        ``item['parsed_json']`` / ``item['leaf_titles']``，返回 True。
        任何失败（无 md 路径 / LLM 无输出 / 目录解析不过）→ **item 保持原样**，返回 False，
        由调用方接受原目录继续（强行拆合会造出假标题，伤害大于字数不准）。
        """
        cata_detail = item['cata_detail']
        regenerated = self._regenerate_chapter_catalogue(
            task_bid, cata_detail, chapter_words, target)
        if not regenerated:
            logger.warning(
                "[catalogue_granularity] 章节 %r 重生成无输出，接受原目录",
                cata_detail.catalogue_title)
            return False

        # 先在局部解析并校验，通过了才写回 item —— 失败时 item 一个字段都不动
        try:
            # 模型被要求省略本章标题（见 _build_regenerate_prompt），此时各子项没有
            # 一级父节点，会全部成为并列的根节点，直接取 [0] 会把子项截断成一个。
            # 补一个本章锚点再解析。
            anchored = f"1 {cata_detail.catalogue_title}\n{regenerated}"
            root_nodes = parse_outline_to_tree(anchored)
            # 模型若无视指令、仍旧输出了自己的标题，会与锚点并列成两个根节点
            # （锚点无子项、模型标题带着子项）→ 取叶子最多的那个。
            # 只认「带子项」的根：正文一行都解析不出时 root_nodes 只剩无子项的锚点，
            # 拿它当目录写回等于把整章删成一个空节点 → 视为解析失败，不写回。
            candidates = [n for n in root_nodes if n['children']]
            if not candidates:
                raise ValueError("重生成目录为空")
            parsed = max(candidates, key=lambda n: len(self._collect_leaves(n)))
            if not self.validate_catalogue_structure(parsed):
                raise ValueError("重生成目录结构不符合树状要求")
            leaf_titles = self._collect_leaves(parsed)
        except Exception as e:
            logger.warning(
                "[catalogue_granularity] 章节 %r 重生成目录解析失败(%s)，接受原目录",
                cata_detail.catalogue_title, e)
            return False

        cata_detail.catalogue_content = regenerated
        item['parsed_json'] = parsed
        item['leaf_titles'] = leaf_titles
        return True

    # -----------------------------
    # 兼容 / 工具函数
    # -----------------------------
    def validate_catalogue_structure(self, data):
        """验证目录结构是否符合树状要求"""
        if not isinstance(data, dict):
            return False
        if 'title' not in data or 'level' not in data:
            return False
        if 'children' not in data:
            return False
        if not isinstance(data['children'], list):
            return False
        for child in data['children']:
            if not self.validate_catalogue_structure(child):
                return False
        return True

    def save_catalog_with_word_count(self, cata_detail, full_result, task_bid, leaf_alloc, parent_id=None,
                                     bid_doc_id=None,
                                     sort_order=0, is_business=False):
        """递归保存目录结构，叶子节点按 leaf_alloc 分配字数（结构分配）

        is_business: 节点是否属于商务标章节（由 TaskCatalogueSummary.type 推导），
        子节点继承父节点标记，前端据此区分商务标/技术标节点。
        """
        title = full_result['title']
        is_leaf = 'children' not in full_result or not full_result['children']
        catalog_instance = TaskCatalogueFull.objects.create(
            task=task_bid,
            catalogue_title=title,
            level=full_result['level'],
            parent_id=parent_id,
            sort_order=sort_order,
            content=full_result.get('content', ''),
            word_count=leaf_alloc.get(title, 0) if is_leaf else 0,
            status=0,
            index=cata_detail.chapter_num,
            creator_id=task_bid.creator_id,   # 如不填写则会影响当前用户正常请求接口
            dept_belong_id=task_bid.dept_belong_id
        )

        node_with_db_id = {
            'id': catalog_instance.id,
            'title': title,
            'level': full_result['level'],
            'parent_id': parent_id,
            'sort_order': sort_order,
            'content': full_result.get('content', ''),
            'word_count': catalog_instance.word_count,
            'status': catalog_instance.status,
            'index': cata_detail.chapter_num,
            'is_business': is_business,
            'children': []
        }

        children = full_result.get('children', [])
        for idx, child in enumerate(children):
            child_node_with_id = self.save_catalog_with_word_count(
                cata_detail,
                child,
                task_bid,
                leaf_alloc,
                parent_id=catalog_instance.id,
                bid_doc_id=bid_doc_id,
                sort_order=idx,
                is_business=is_business
            )
            if child_node_with_id:
                node_with_db_id['children'].append(child_node_with_id)

        return node_with_db_id

    def _collect_leaves(self, node):
        """收集章节树的所有叶子标题"""
        if 'children' not in node or not node['children']:
            return [node['title']]
        leaves = []
        for child in node['children']:
            leaves.extend(self._collect_leaves(child))
        return leaves


# 获取标书解析页面信息

class TaskCatalogueFullSerializer(CustomModelSerializer):
    """
    任务目录摘要序列化器
    """

    class Meta:
        model = TaskCatalogueFull
        read_only_fields = ('id', 'create_datetime', 'update_datetime')
        # content字段不展示
        exclude = ('content',)


# 这里是创建/更新时的列化器
class TaskCatalogueFullCreateUpdateSerializer(CustomModelSerializer):
    """
    任务目录摘要创建/更新序列化器
    """
    task = serializers.CharField(source='task_id', read_only=True)

    class Meta:
        model = TaskCatalogueFull
        fields = '__all__'
        read_only_fields = ('creator',)


class TaskCatalogueFullViewSet(CustomModelViewSet):
    """
    任务目录详情视图集
    """
    queryset = TaskCatalogueFull.objects.all()
    serializer_class = TaskCatalogueFullSerializer
    create_serializer_class = TaskCatalogueFullCreateUpdateSerializer
    update_serializer_class = TaskCatalogueFullCreateUpdateSerializer
    """
    - 用户 kaka (id=2) 的角色是"普通用户"
    - 该角色对接口 /api/writecataloguefull1/{id}/ 的 data_range=0 （仅本人数据权限）
    - 但是 task_cataloguefull 表中的所有数据的 creator_id 和 dept_belong_id 都是 None
    """

    def list(self, request, *args, **kwargs):
        # 注意：此方法已移除分页功能，直接返回所有数据
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True, request=request)
        return SuccessResponse(data=serializer.data, msg="获取成功")

    @action(methods=['post'], detail=False)
    def reorder(self, request):
        """批量更新节点父级与同级顺序；顶层章节 index 与 summary.index 同步重排。"""
        nodes = request.data.get('nodes')
        if not isinstance(nodes, list) or not nodes:
            return ErrorResponse(msg='nodes 不能为空')
        task_ids = set()
        with transaction.atomic():
            node_map = {}
            for item in nodes:
                nid = item.get('id')
                node = TaskCatalogueFull.objects.filter(id=nid).first()
                if node:
                    node_map[nid] = node
            # 一次性取出所有父节点，用于重算 level（顶层=1，子级=父级level+1，封顶5）
            parent_ids = {item.get('parent_id') for item in nodes if item.get('parent_id')}
            parent_levels = dict(TaskCatalogueFull.objects.filter(id__in=parent_ids).values_list('id', 'level'))
            for item in nodes:
                node = node_map.get(item.get('id'))
                if not node:
                    continue
                parent_id = item.get('parent_id') or None
                node.parent_id = parent_id
                node.sort_order = item.get('sort_order', node.sort_order)
                node.level = min(parent_levels.get(parent_id, 0) + 1, 5) if parent_id else 1
                node.save(update_fields=['parent_id', 'sort_order', 'level'])
                task_ids.add(node.task_id)
            for task_id in task_ids:
                # 顶层章节按 parent_id is None 选取，避免被移入其他章节的节点仍按 level=1 误选为顶层
                top = list(TaskCatalogueFull.objects.filter(task_id=task_id, parent_id=None)
                           .order_by('sort_order', 'id'))
                for i, node in enumerate(top, 1):
                    node.index = i
                    node.save(update_fields=['index'])
                    TaskCatalogueSummary.objects.filter(
                        task_id=task_id, catalogue_title=node.catalogue_title).update(index=i)
        return SuccessResponse(data=[], msg='排序成功')

    @action(methods=['post'], detail=False)
    def add_node(self, request):
        """新增空章节（level=1）或子节点（level=父级+1），source='manual'。"""
        task_id = request.data.get('task_id')
        title = (request.data.get('title') or '').strip()
        parent_id = request.data.get('parent_id')
        if not task_id or not title:
            return ErrorResponse(msg='task_id 和 title 不能为空')
        task_bid = TaskBid.objects.filter(id=task_id).first()
        if not task_bid:
            return ErrorResponse(msg='任务不存在')
        level = 1
        if parent_id:
            parent = TaskCatalogueFull.objects.filter(id=parent_id, task_id=task_id).first()
            if not parent:
                return ErrorResponse(msg='父节点不存在')
            level = min(parent.level + 1, 5)
        max_sort = (TaskCatalogueFull.objects.filter(task_id=task_id, parent_id=parent_id)
                    .aggregate(m=Max('sort_order'))['m'])
        sort_order = (max_sort if max_sort is not None else -1) + 1
        max_index = TaskCatalogueFull.objects.filter(task_id=task_id).aggregate(m=Max('index'))['m'] or 0
        node = TaskCatalogueFull.objects.create(
            task=task_bid, catalogue_title=title, level=level, parent_id=parent_id,
            sort_order=sort_order, content='', word_count=0, status=0,
            index=max_index + 1, source='manual',
            creator_id=task_bid.creator_id, dept_belong_id=task_bid.dept_belong_id)
        return DetailResponse(data={
            'id': node.id, 'title': node.catalogue_title, 'level': node.level,
            'parent_id': node.parent_id, 'sort_order': node.sort_order,
            'content': node.content, 'word_count': node.word_count, 'status': node.status,
            'index': node.index, 'source': node.source, 'children': []}, msg='新增成功')

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        def collect_descendants(node_id):
            ids = [node_id]
            for c in TaskCatalogueFull.objects.filter(parent_id=node_id):
                ids.extend(collect_descendants(c.id))
            return ids

        TaskCatalogueFull.objects.filter(id__in=collect_descendants(instance.id)).delete()
        return DetailResponse(data=[], msg='删除成功')
