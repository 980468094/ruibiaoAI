import json
import logging
import os

from credit_library.services.docx_to_html import (
    convert_docx_to_html,
    convert_docx_to_text,
    looks_like_html,
    markdown_to_html,
)
from credit_library.services.template_fill import generalize_template_with_llm
from credit_library.services.template_typography import recover_paragraph_typography
from django.db import transaction
from django.db.models import Max
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage

from conf.env import MODEL_NAME, API_KEY, MODEL_SERVER
from credit_library.models import BusinessTemplate, CreditLibrary
from credit_library.services.section_splitter import split_sections, split_sections_html
from credit_library.services.template_extraction import (
    classify_sections,
    dedup_templates,
    extract_template,
    section_cache,
)
from dvadmin.system.models import FileList
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import SuccessResponse, DetailResponse, ErrorResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from zhibiao.Util.download_file import download_file
from zhibiao.Util.html_template_parser import parse_html_to_tree
from zhibiao.Util.template_parser import parse_template_to_tree
from zhibiao.models import TaskBid, TaskCatalogueFull

logger = logging.getLogger(__name__)


# ---------- 序列化器 ----------

class BusinessTemplateListSerializer(CustomModelSerializer):
    """商务模板列表序列化器 —— 不含 content/content_html，避免列表拉取大文本拖慢响应"""
    # 只输出 library_id，避免默认 PrimaryKeyRelatedField 访问关联对象；
    # 数据库可能存在 library_id 指向已删除资信库的孤儿记录，
    # 触发 FK 查询会抛 "CreditLibrary matching query does not exist." 导致整个列表接口报错
    library = serializers.IntegerField(source='library_id', read_only=True)
    file_name = serializers.SerializerMethodField()
    file_url = serializers.SerializerMethodField()
    library_name = serializers.SerializerMethodField()

    class Meta:
        model = BusinessTemplate
        exclude = ('content',)
        read_only_fields = ('id', 'create_datetime', 'update_datetime')

    def get_file_name(self, obj):
        if obj.file:
            return obj.file.name
        return None

    def get_file_url(self, obj):
        if obj.file and obj.file.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            # storage_engine 由视图层一次性计算后注入 context，避免逐行重复读配置
            if self.context.get('storage_engine') == "minio":
                return minio_get_object_url(obj.file.file_url)
            return obj.file.file_url
        return None

    def get_library_name(self, obj):
        # 孤儿记录（library_id 指向已删除资信库）访问 obj.library 会抛 DoesNotExist，
        # 捕获后返回空，保证列表接口不因脏数据整体失败
        if obj.library_id:
            try:
                return obj.library.name
            except CreditLibrary.DoesNotExist:
                logger.warning(f"商务模板 {obj.id} 的资信库 {obj.library_id} 不存在（孤儿记录）")
        return None


class BusinessTemplateSerializer(CustomModelSerializer):
    """商务模板序列化器（读，含 content/content_html，供 retrieve 单条使用）"""
    # 只输出 library_id，避免默认 PrimaryKeyRelatedField 访问关联对象；
    # 数据库可能存在 library_id 指向已删除资信库的孤儿记录，
    # 触发 FK 查询会抛 "CreditLibrary matching query does not exist." 导致整个列表接口报错
    library = serializers.IntegerField(source='library_id', read_only=True)
    file_name = serializers.SerializerMethodField()
    file_url = serializers.SerializerMethodField()
    library_name = serializers.SerializerMethodField()
    content_html = serializers.SerializerMethodField()

    class Meta:
        model = BusinessTemplate
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')

    def get_file_name(self, obj):
        if obj.file:
            return obj.file.name
        return None

    def get_file_url(self, obj):
        if obj.file and obj.file.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            # 按产品全局引擎配置返回链接，不按文件自身 engine 字段区分
            from credit_library.tasks import get_storage_engine
            if get_storage_engine() == "minio":
                return minio_get_object_url(obj.file.file_url)
            return obj.file.file_url
        return None

    def get_library_name(self, obj):
        # 孤儿记录（library_id 指向已删除资信库）访问 obj.library 会抛 DoesNotExist，
        # 捕获后返回空，保证列表接口不因脏数据整体失败
        if obj.library_id:
            try:
                return obj.library.name
            except CreditLibrary.DoesNotExist:
                logger.warning(f"商务模板 {obj.id} 的资信库 {obj.library_id} 不存在（孤儿记录）")
        return None

    def get_content_html(self, obj):
        # content 已是 HTML，直出；不再 md_lib.markdown 二次转义(会把 < 编码成 &lt;)
        # 存量 markdown 行(幂等迁移命令 migrate_business_template_content_to_html 执行前)读侧兜底转
        # HTML,避免前端预览 v-html 直接显示 md 源码、编辑时被 HTML 编辑器二次处理;纯 HTML 原样返回
        content = obj.content
        if not content:
            return content
        if not looks_like_html(content):
            try:
                return markdown_to_html(content)
            except Exception:
                return content
        return content


class BusinessTemplateCreateUpdateSerializer(CustomModelSerializer):
    """商务模板创建/更新序列化器。content 现为 HTML，前端 tiptap 直接提交 HTML。"""

    class Meta:
        model = BusinessTemplate
        fields = '__all__'
        read_only_fields = ('creator',)

    def validate(self, attrs):
        # content 已是 HTML，无需 HTML→markdown 回退；保留钩子以备未来校验
        return attrs


# ---------- 视图 ----------

class BusinessTemplateViewSet(CustomModelViewSet):
    """
    商务模板视图集，按资信库过滤
    """
    queryset = BusinessTemplate.objects.all()
    serializer_class = BusinessTemplateSerializer
    list_serializer_class = BusinessTemplateListSerializer
    create_serializer_class = BusinessTemplateCreateUpdateSerializer
    update_serializer_class = BusinessTemplateCreateUpdateSerializer
    search_fields = ('name', 'description')
    filterset_fields = ('name', 'description', 'node_type')
    filter_fields = ('name', 'description', 'node_type')
    permission_classes = []  # 读操作匿名可读；写/付费操作在 get_permissions 中要求登录
    extra_filter_class = [CoreModelFilterBankend]  # 当前模块设置所有用户都可访问数据

    # 匿名可读白名单：仅查询类动作。其余动作（CRUD 写、LLM 解析/扫描/提取/保存、目录插入）
    # 一律要求登录，否则匿名者可任意增删改数据、免费消耗 LLM 额度并读取上传标书全文。
    SAFE_READ_ACTIONS = ('list', 'retrieve', 'get_by_ids')

    def get_permissions(self):
        """按动作区分权限：读保持模块"所有用户可读"姿态，写/付费动作 fail-closed 要求登录。"""
        if self.action in self.SAFE_READ_ACTIONS:
            return []
        return [IsAuthenticated()]

    def perform_create(self, serializer):
        serializer.save(creator=self.request.user)

    def get_serializer_context(self):
        """一次性计算 storage_engine 注入 context，避免序列化器逐行重复读配置。"""
        context = super().get_serializer_context()
        if self.action == 'list':
            from credit_library.tasks import get_storage_engine
            context['storage_engine'] = get_storage_engine()
        return context

    def get_queryset(self):
        """按资信库ID过滤；list 动作带 select_related 消除外键 N+1。"""
        qs = super().get_queryset()
        library_id = self.request.query_params.get('library')
        if library_id:
            qs = qs.filter(library_id=library_id)
        if self.action == 'list':
            qs = qs.select_related('file', 'library')
        return qs

    @action(detail=False, methods=['post'], url_path='parse_template')
    def parse_template(self, request):
        """
        解析上传的模板文件：docx→HTML(mammoth 保真) + LLM 泛化占位符 + 提取名称/描述。
        请求参数：file_id - 已上传到 FileList 的文件ID
        """
        file_id = request.data.get('file_id')
        if not file_id:
            return ErrorResponse(msg='file_id 参数不能为空')

        file_obj = FileList.objects.filter(id=file_id).first()
        if not file_obj:
            return ErrorResponse(msg='未找到对应文件')

        try:
            file_path = download_file(file_obj.file_url)
            if not file_path:
                return ErrorResponse(msg='文件下载失败')
        except Exception as e:
            logger.error(f"文件下载失败: {e}")
            return ErrorResponse(msg='文件下载失败')

        # 同一 try 块内取 HTML 与纯文本：finally 删除临时文件后两份内容已在内存中
        try:
            content_html = convert_docx_to_html(file_path)
            if not content_html:
                return ErrorResponse(msg='文件内容为空或无法读取')
            # 排版回填：mammoth 是语义 HTML(丢字体/字号/对齐)，从源 docx 按段读回内联 style。
            # 须在 finally 删除临时文件前执行；.doc 已由 convert 转出 .docx 兄弟文件，python-docx 读它。
            try:
                ext = os.path.splitext(file_path)[1].lower()
                src_docx = file_path if ext == '.docx' else (
                    os.path.splitext(file_path)[0] + '.docx' if ext == '.doc' else None)
                if src_docx and os.path.exists(src_docx):
                    content_html = recover_paragraph_typography(content_html, src_docx)
            except Exception as e:
                logger.warning(f"排版回填失败，使用 mammoth 原始 HTML: {e}")
            try:
                text = convert_docx_to_text(file_path)
            except Exception as e:
                logger.warning(f"docx→text 失败，退化用 HTML 纯文本: {e}")
                text = ''
        except Exception as e:
            logger.error(f"docx→HTML 转换失败: {e}")
            return ErrorResponse(msg='文件读取失败')
        finally:
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception:
                logger.debug("临时文件清理失败: %s", file_path, exc_info=True)
            # 输入为 .doc 时,doc_to_docx_libreoffice 会在同目录生成 <name>.docx 兄弟文件,
            # 仅删下载的 .doc 会泄漏转换产物——一并清理(不存在则忽略)
            if os.path.splitext(file_path)[1].lower() == '.doc':
                try:
                    docx_sibling = os.path.splitext(file_path)[0] + '.docx'
                    if os.path.exists(docx_sibling):
                        os.remove(docx_sibling)
                except Exception:
                    logger.debug("doc 转换产物 .docx 兄弟文件清理失败: %s", file_path, exc_info=True)

        # 泛化：把项目专属词替换成 【占位符】(填空不动格式)。异常时原样返回不阻断
        try:
            content_html, warnings = generalize_template_with_llm(content_html)
            if warnings:
                logger.info("模板泛化告警: %s", warnings)
        except Exception as e:
            logger.warning(f"泛化失败，使用原始 HTML: {e}")

        # convert_docx_to_text 取空时，退化用 HTML 纯文本给 LLM 取名/描述
        if not text:
            from lxml import html as lxml_html
            try:
                text = lxml_html.fromstring(content_html).text_content()
            except Exception:
                text = content_html

        try:
            result = self._extract_template_info(text)
            result['content'] = content_html
            return SuccessResponse(data=result, msg='解析成功')
        except Exception as e:
            logger.error(f"LLM 提取失败: {e}")
            return ErrorResponse(msg='模板解析失败，请手动填写')

    def _load_sections(self, file_obj):
        """下载并切分文件，返回 (sections, error_msg)。

        docx/doc 走保真路径:mammoth HTML + 排版回填 + HTML 分节,
        每节带 html(表格/图片/格式完整)与 text(纯文本,分类/命名用),
        与新增模板链路同源——修复提取件格式丢失/图片丢失。
        pdf/txt 无结构化 HTML,退化走 markitdown 文本分节。
        """
        try:
            file_path = download_file(file_obj.file_url)
            if not file_path:
                return None, '文件下载失败'
        except Exception as e:
            logger.error(f"文件下载失败: {e}")
            return None, '文件下载失败'

        try:
            return self._split_file_sections(file_path)
        finally:
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception:
                logger.debug("临时文件清理失败: %s", file_path, exc_info=True)

    def _split_file_sections(self, file_path: str):
        """按文件类型分节:docx 走 HTML 保真路径,其余走文本路径。"""
        ext = os.path.splitext(file_path)[1].lower()
        if ext in ('.docx', '.doc'):
            try:
                html = convert_docx_to_html(file_path)
                # 排版回填:与新增模板链路一致(.doc 的兄弟 .docx 已由转换生成)
                try:
                    src_docx = file_path if ext == '.docx' else os.path.splitext(file_path)[0] + '.docx'
                    if src_docx and os.path.exists(src_docx):
                        html = recover_paragraph_typography(html, src_docx)
                except Exception as e:
                    logger.warning(f"提取链路排版回填失败，使用 mammoth 原始 HTML: {e}")
                if html and html.strip():
                    sections = split_sections_html(html)
                    if sections:
                        return sections, None
            except Exception as e:
                logger.warning(f"HTML 保真分节失败，退化文本分节: {e}")

        try:
            text = self._read_file_content(file_path)
            if not text or not text.strip():
                return None, '文件内容为空或无法读取'
        except Exception as e:
            logger.error(f"文件读取失败: {e}")
            return None, '文件读取失败'
        return split_sections(text), None

    @action(detail=False, methods=['post'], url_path='scan_templates')
    def scan_templates(self, request):
        """扫描标书章节，LLM 分类出可复用模板候选。入参 file_id。"""
        file_id = request.data.get('file_id')
        if not file_id:
            return ErrorResponse(msg='file_id 参数不能为空')
        file_obj = FileList.objects.filter(id=file_id).first()
        if not file_obj:
            return ErrorResponse(msg='未找到对应文件')
        sections, err = self._load_sections(file_obj)
        if err:
            return ErrorResponse(msg=err)
        section_cache.set(str(file_id), sections)
        candidates = classify_sections(sections)
        return SuccessResponse(data=candidates, msg='扫描完成')

    @action(detail=False, methods=['post'], url_path='extract_templates')
    def extract_templates(self, request):
        """对选中的章节去歧义提取 + 当前库查重。入参 file_id + indexes。"""
        file_id = request.data.get('file_id')
        indexes = request.data.get('indexes') or []
        library_id = request.data.get('library') or request.query_params.get('library')
        if not file_id:
            return ErrorResponse(msg='file_id 参数不能为空')
        if not indexes:
            return ErrorResponse(msg='indexes 不能为空')

        sections = section_cache.get(str(file_id))
        if sections is None:
            file_obj = FileList.objects.filter(id=file_id).first()
            if not file_obj:
                return ErrorResponse(msg='未找到对应文件')
            sections, err = self._load_sections(file_obj)
            if err:
                return ErrorResponse(msg=err)
            section_cache.set(str(file_id), sections)

        by_index = {s['index']: s for s in sections}
        results, errors = [], []
        for raw in indexes:
            try:
                idx = int(raw)
            except (TypeError, ValueError):
                errors.append({'index': raw, 'error': 'index 参数非法'})
                continue
            section = by_index.get(idx)
            if not section:
                errors.append({'index': idx, 'error': '章节不存在'})
                continue
            try:
                results.append(extract_template(section))
            except Exception as e:
                logger.error(f"章节 {idx} 提取失败: {e}", exc_info=True)
                errors.append({'index': int(idx), 'error': '提取失败'})
        if library_id:
            try:
                results = dedup_templates(results, int(library_id))
            except Exception as e:
                logger.error(f"查重失败: {e}", exc_info=True)
        return SuccessResponse(data={'results': results, 'errors': errors}, msg='提取完成')

    @action(detail=False, methods=['post'], url_path='save_extracted')
    def save_extracted(self, request):
        """批量保存提取结果。入参 file_id + library + items。"""
        # get_permissions 已要求登录；此处守卫为纵深防御
        if not request.user or not request.user.is_authenticated:
            return ErrorResponse(msg='请先登录后再操作')
        items = request.data.get('items') or []
        library_id = request.data.get('library')
        file_id = request.data.get('file_id')
        if not library_id:
            return ErrorResponse(msg='library 不能为空')
        if not items:
            return ErrorResponse(msg='items 不能为空')
        try:
            library_id = int(library_id)
        except (TypeError, ValueError):
            return ErrorResponse(msg='library 参数非法')

        creator = getattr(request.user, 'is_authenticated', False) and request.user or None
        created = 0
        for item in items:
            action = item.get('action', 'skip')
            if action in ('skip', 'keep_old'):
                continue
            name = (item.get('name') or '').strip()
            if not name:
                continue
            existing_id = item.get('existing_template_id')
            # use_new 先删旧再建新：包在事务中，create 失败时回滚删除，避免旧模板丢失
            with transaction.atomic():
                if action == 'use_new' and existing_id:
                    try:
                        BusinessTemplate.objects.filter(id=existing_id, library_id=library_id).delete()
                    except Exception:
                        logger.exception("删除旧模板失败(use_new): existing_template_id=%s, library_id=%s", existing_id, library_id)
                # extract 路径 LLM 直出 HTML(P3 保真重做)；存量 md 行读侧兜底兼容
                raw_content = (item.get('content') or '').strip()
                content = raw_content
                if raw_content and not looks_like_html(raw_content):
                    try:
                        content = markdown_to_html(raw_content)
                    except Exception as e:
                        logger.warning(f"save_extracted md→HTML 兜底失败，原样存: {e}")
                BusinessTemplate.objects.create(
                    library_id=library_id,
                    name=name,
                    description=(item.get('description') or '').strip(),
                    content=content,
                    file_id=file_id,
                    creator=creator,
                    node_type=(item.get('node_type') or None),
                )
            created += 1
        return SuccessResponse(data={'created': created}, msg=f'成功保存 {created} 个模板')

    def _read_file_content(self, file_path: str) -> str:
        """读取文件内容为文本"""
        ext = os.path.splitext(file_path)[1].lower()

        if ext in ['.docx', '.doc']:
            try:
                from markitdown import MarkItDown
                md = MarkItDown()
                result = md.convert(file_path)
                return result.text_content
            except Exception as e:
                logger.error(f"markitdown 转换失败: {e}")
                try:
                    import docx
                    doc = docx.Document(file_path)
                    return '\n'.join([para.text for para in doc.paragraphs])
                except Exception:
                    return ''
        elif ext == '.pdf':
            try:
                from markitdown import MarkItDown
                md = MarkItDown()
                result = md.convert(file_path)
                text = result.text_content or ''
                if text.strip():
                    return text
            except Exception as e:
                # 不能静默吞异常：markitdown 缺 [pdf] 可选依赖时会抛 MissingDependencyException，
                # 不记日志就只能看到“文件内容为空”，无法定位根因
                logger.error(f"markitdown 解析 PDF 失败: {e}")
            # 兜底：PDFium 直接提取文本（pypdfium2，宽松许可）
            try:
                import pypdfium2 as pdfium
                with pdfium.PdfDocument(file_path) as pdf_doc:
                    texts = []
                    for i in range(len(pdf_doc)):
                        page = pdf_doc[i]
                        try:
                            textpage = page.get_textpage()
                            try:
                                texts.append(textpage.get_text_range())
                            finally:
                                textpage.close()
                        finally:
                            page.close()
                    return '\n'.join(texts)
            except Exception as e:
                logger.error(f"PDFium 解析 PDF 失败: {e}")
                return ''
        elif ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        else:
            return ''

    def _extract_template_info(self, content: str) -> dict:
        """调用 LLM 提取模板名称和描述"""
        text = content[:3000]

        llm = ChatOpenAI(
            model=MODEL_NAME,
            temperature=0,
            api_key=API_KEY,
            base_url=MODEL_SERVER,
        )

        prompt = f"""请根据以下模板文件内容，提取：
1. 模板名称：简洁准确的文档名称（如"法定代表人身份证明"、"投标函"、"授权委托书"等）
2. 模板描述：说明该模板的用途和适用场景，50字以内

要求：
- 模板名称应简洁明了，去掉"模板"、"文件"等冗余后缀
- 模板描述要准确概括文档用途
- 如果内容无法判断，根据文件内容推断最合理的名称和描述

文件内容：
{text}

请以JSON格式返回，格式为：{{"name": "模板名称", "description": "模板描述"}}"""

        messages = [HumanMessage(content=prompt)]
        response = llm.invoke(messages)

        try:
            result_text = response.content
            start = result_text.find('{')
            end = result_text.rfind('}') + 1
            if start != -1 and end > start:
                result = json.loads(result_text[start:end])
                return {
                    'name': result.get('name', ''),
                    'description': result.get('description', '')
                }
        except Exception as e:
            logger.error(f"JSON 解析失败: {e}")

        return {'name': '', 'description': ''}

    @action(detail=True, methods=['post'], url_path='insert_to_catalog')
    def insert_to_catalog(self, request, pk=None):
        """将模板解析后插入到目录指定位置（before/after/child）。"""
        # get_permissions 已要求登录；此处守卫为纵深防御
        if not request.user or not request.user.is_authenticated:
            return ErrorResponse(msg='请先登录后再操作')
        template = self.get_object()
        task_id = request.data.get('task_id')
        target_id = request.data.get('target_id')
        position = request.data.get('position', 'child')
        if position not in ('before', 'after', 'child'):
            return ErrorResponse(msg='position 取值仅支持 before/after/child')
        task_bid = TaskBid.objects.filter(id=task_id).first()
        target = TaskCatalogueFull.objects.filter(id=target_id, task_id=task_id).first()
        if not task_bid or not target:
            return ErrorResponse(msg='任务或目标节点不存在')

        # 接缝拆除:HTML 直通 parse_html_to_tree,存量 md 仍走 parse_template_to_tree
        content = template.content or ""
        if looks_like_html(content):
            tree = parse_html_to_tree(content, template.name)
        else:
            tree = parse_template_to_tree(content, template.name)
        # 快照绑定:给树节点标注 node_type(继承模板) 与 source_ref(溯源)
        _annotate_tree(tree, template)
        max_index = TaskCatalogueFull.objects.filter(task_id=task_id).aggregate(m=Max('index'))['m'] or 0
        new_index = max_index + 1

        with transaction.atomic():
            if position == 'child':
                # 模板解析结果自带一层“模板名”根节点（parse_template_to_tree 的 level 1）；
                # 作为子节点插入时跳过这层包装，直接把模板的各章节挂到目标节点下，
                # 否则会多出一层以模板名命名的冗余目录
                root_level = min(target.level + 1, 5)
                base_sort = (TaskCatalogueFull.objects.filter(task_id=task_id, parent_id=target.id)
                             .aggregate(m=Max('sort_order'))['m'] or -1) + 1
                created = []
                if tree.get('children'):
                    for i, child in enumerate(tree.get('children', [])):
                        # 跳过了模板根（level 1），子节点在解析树中为 level 2，
                        # base_level 传 root_level - 1 才能使创建层级 = root_level（直接挂在目标下）
                        created.append(self._create_template_nodes(
                            task_bid, child, target.id, base_sort + i, new_index, root_level - 1))
                    # 模板根节点自身的散段正文（无标题的前置说明）并入目标节点，避免内容丢失
                    if tree.get('content'):
                        TaskCatalogueFull.objects.filter(id=target.id).update(
                            content=((target.content + '\n') if target.content else '') + tree['content'])
                else:
                    # 模板无子章节（扁平模板）：直接以模板名创建一个叶子节点挂到目标下，
                    # 否则只会往目标节点追加正文，目录里看不到新节点。
                    # 树根自身为 level 1，base_level 直接传 root_level 使创建层级 = root_level
                    created.append(self._create_template_nodes(
                        task_bid, tree, target.id, base_sort, new_index, root_level))
                new_root_with_id = created
            else:
                root_parent_id = target.parent_id
                root_level = target.level
                # 同级统一重排：目标插入位置之前/之后。
                # 用目标在同级排序列表中的序号（index）定位插入槽位，而非其绝对 sort_order，
                # 避免同级 sort_order 存在缺口（如 [0, 3]）时新节点落位错乱。
                ordered = list(TaskCatalogueFull.objects.filter(task_id=task_id, parent_id=root_parent_id)
                               .order_by('sort_order', 'id'))
                target_idx = next(i for i, s in enumerate(ordered) if s.id == target.id)
                insert_at = target_idx if position == 'before' else target_idx + 1
                # 现有同级重排为连续 0..n，并在 insert_at 处给新节点留出缺口
                for i, n in enumerate(ordered):
                    TaskCatalogueFull.objects.filter(id=n.id).update(
                        sort_order=i if i < insert_at else i + 1)
                new_root_with_id = self._create_template_nodes(
                    task_bid, tree, root_parent_id, insert_at, new_index, root_level)

        return DetailResponse(data=new_root_with_id, msg='插入成功')

    def _create_template_nodes(self, task_bid, node, parent_id, sort_order, index, base_level, status=0, template_id=None):
        """递归创建模板节点，返回带 id 的字典树。

        状态默认 status=0（待编写）：拖入的模板只提供编写参考骨架，
        实际内容需在编写环节按模板生成，不能直接标记为已编写。
        """
        from credit_library.services.slot_mapper import node_type_to_slot_type
        level = min(base_level + node['level'] - 1, 5)
        node_type = node.get("node_type")
        slot_type = node_type_to_slot_type(node_type)
        source_ref = node.get('source_ref')
        if not source_ref and template_id is not None:
            source_ref = f"template:{template_id}"
        inst = TaskCatalogueFull.objects.create(
            task=task_bid, catalogue_title=node['title'], level=level,
            parent_id=parent_id, sort_order=sort_order, content=node['content'],
            word_count=0, status=status, index=index, source='template',
            creator_id=task_bid.creator_id, dept_belong_id=task_bid.dept_belong_id,
            node_type=node_type, slot_type=slot_type,
            template_snapshot=node.get('content') or None,
            source_ref=source_ref or None)
        node_with_id = {
            'id': inst.id, 'title': node['title'], 'level': level,
            'parent_id': parent_id, 'sort_order': sort_order, 'content': node['content'],
            'word_count': 0, 'status': status, 'index': index, 'source': 'template',
            'node_type': node_type, 'slot_type': slot_type,
            'template_snapshot': inst.template_snapshot,
            'source_ref': inst.source_ref, 'children': []}
        for i, child in enumerate(node.get('children', [])):
            child_with_id = self._create_template_nodes(task_bid, child, inst.id, i, index, base_level, status)
            node_with_id['children'].append(child_with_id)
        return node_with_id


def _annotate_tree(node: dict, template) -> None:
    """递归给解析树节点标注 node_type(继承模板) 与 source_ref(溯源到模板ID)。"""
    node.setdefault("node_type", template.node_type or None)
    node.setdefault("source_ref", f"template:{template.id}" if template.id else None)
    for child in node.get("children", []):
        _annotate_tree(child, template)
