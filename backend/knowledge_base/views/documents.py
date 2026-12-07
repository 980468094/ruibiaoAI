import os
from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import action
from application.settings import MEDIA_ROOT
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import SuccessResponse, ErrorResponse, DetailResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from knowledge_base.models import KBDocument, KBChunk, KnowledgeBase
from knowledge_base.tasks import async_process_document, reparse_document


def format_file_size(size_bytes):
    """
    将文件大小从字节转换为更易读的格式（B、KB、MB、GB）
    """
    if size_bytes == 0:
        return "0 B"
    
    size_names = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    size = float(size_bytes)
    
    while size >= 1024.0 and i < len(size_names) - 1:
        size /= 1024.0
        i += 1
    
    return f"{size:.2f} {size_names[i]}"


class DocumentSerializer(CustomModelSerializer):
    """
    知识库序列化器
    """
    # 重写file_size字段以格式化输出
    file_size = serializers.SerializerMethodField()
    
    class Meta:
        model = KBDocument
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')
    
    def get_file_size(self, obj):
        """
        格式化文件大小显示
        """
        if obj.file_size:
            return format_file_size(obj.file_size)
        return "0 B"


# 这里是创建/更新时的列化器
class DocumentCreateUpdateSerializer(CustomModelSerializer):
    """
    知识库创建/更新序列化器
    """


    class Meta:
        model = KBDocument
        fields = '__all__'
        read_only_fields = ('creator',)


class DocumentViewSet(CustomModelViewSet):
    """
    知识库视图集
    """
    queryset = KBDocument.objects.all()
    serializer_class = DocumentSerializer
    create_serializer_class = DocumentCreateUpdateSerializer
    update_serializer_class = DocumentCreateUpdateSerializer
    extra_filter_class = [CoreModelFilterBankend]  # 时间等基础过滤，数据权限见 get_queryset

    def get_queryset(self):
        """
        数据权限隔离：个人知识库的文档仅库创建者可见，企业知识库文档全员可见
        """
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_anonymous:
            return queryset.none()
        if not user.is_superuser:
            # 个人知识库的文档只有库创建者能访问，企业知识库的文档全员可见
            queryset = queryset.filter(Q(kb__kb_type='enterprise') | Q(kb__creator=user))
        return queryset

    def create(self, request, *args, **kwargs):
        data = self.request.data
        # 校验目标知识库归属，防止向他人个人知识库上传文档
        kb_id = data.get('kb')
        kb = KnowledgeBase.objects.filter(id=kb_id).first() if kb_id else None
        if not kb:
            return ErrorResponse(msg="知识库不存在")
        if not request.user.is_superuser and kb.kb_type == 'personal' and kb.creator_id != request.user.id:
            return ErrorResponse(msg="无权向该知识库上传文档")

        # 上传文件校验：缺文件 / 类型 / 大小
        file = self.request.FILES.get('file')
        if not file:
            return ErrorResponse(msg="请上传文件")
        file_name = file.name or ''
        file_ext = os.path.splitext(file_name)[1].lower()
        # 允许类型与后端 load_all_documents 支持的格式保持一致（.xls 需要额外库，暂不支持）
        allowed_exts = {'.pdf', '.docx', '.doc', '.txt', '.md', '.csv', '.xlsx'}
        if file_ext not in allowed_exts:
            return ErrorResponse(
                msg=f"不支持的文件类型：{file_ext or '未知'}，仅支持 {'、'.join(sorted(allowed_exts))}")
        if file.size > 100 * 1024 * 1024:
            return ErrorResponse(msg="文件大小超过 100MB 上限")
        file_size = file.size

        # 将文件大小转换为更易读的格式
        data['file_size'] = file_size
        data['file'] = file
        data['file_name'] = file_name
        serializer = self.get_serializer(data=data, request=request)
        serializer.is_valid(raise_exception=True)
        # 修复：直接从上传的文件对象获取文件名，而不是通过.file.name
        self.perform_create(serializer)
        instance = serializer.instance
        full_url = instance.file.url
        if '%' in str(full_url):
            from urllib.parse import unquote
            full_url = unquote(full_url)
            print(f"解码后路径: {full_url}")
        file_path = os.path.join(MEDIA_ROOT, 'knowledge', full_url.split("media/knowledge/")[1])
        # 判断文件扩展名是否是doc
        if file_path.endswith('.doc'):
            # 统一解析服务入口（内部走 LibreOffice，带并发限流）
            from application.util.document_parsing import ensure_docx
            try:
                converted_file_path = ensure_docx(file_path)
            except (RuntimeError, ValueError):
                converted_file_path = None
            if converted_file_path:
                # 更新数据库中的文件信息
                # 读取转换后的文件
                with open(converted_file_path, 'rb') as f:
                    converted_content = f.read()

                # 生成新的文件名
                new_file_name = os.path.basename(converted_file_path)

                # 删除旧的 .doc 文件
                if os.path.exists(file_path):
                    os.remove(file_path)

                # 更新数据库记录
                instance.file.name = f"knowledge/{new_file_name}"
                instance.file_name = new_file_name
                instance.file_size = str(os.path.getsize(converted_file_path))
                instance.save(update_fields=['file', 'file_name', 'file_size'])

                # 使用更新后的文件路径
                file_path = converted_file_path
            else:
                # 转换失败，返回错误
                return ErrorResponse(msg="doc转docx失败")
        # 异步执行文档处理
        async_process_document.delay(instance.id, file_path, instance.kb_id)
        return DetailResponse(data=serializer.data, msg="新增成功")

    # 重新解析
    @action(detail=False, methods=['get'], url_path='reparse')
    def reparse(self, request):
        # 从查询参数中获取文档ID
        doc_id = request.query_params.get('id')
        try:
            # 通过 get_queryset 获取文档，保证只能操作自己有权限的文档
            instance = self.get_queryset().filter(id=doc_id).first()
            if not instance:
                return ErrorResponse(msg="文档不存在或无权访问")
            # 防并发重复触发：正在处理中的文档拒绝再次触发
            if instance.parse_status == '正在处理中...':
                return ErrorResponse(msg="文档正在处理中，请勿重复触发")
            knowledge_id = instance.kb.id

            # 置为处理中，并触发重新解析
            instance.parse_status = '正在处理中...'
            instance.save(update_fields=['parse_status'])
            reparse_document.delay(doc_id, knowledge_id)
        except Exception as e:
            return ErrorResponse(msg=f"重新解析触发失败：{e}")

        # 返回序列化后的数据
        serializer = self.get_serializer(instance)
        return SuccessResponse(msg="已触发重新解析", data=serializer.data)

    def destroy(self, request, *args, **kwargs):
        """
        删除文档，同时删除 Milvus 中的向量数据和数据库中的相关记录
        """
        import logging
        logger = logging.getLogger(__name__)

        instance = self.get_object()
        doc_id = instance.id

        # 个人知识库的文档只能由库创建者删除（企业知识库文档由接口权限控制）
        if not request.user.is_superuser and instance.kb.kb_type == 'personal' and instance.kb.creator_id != request.user.id:
            return ErrorResponse(msg="无权删除该文档")

        try:
            # 1. 删除 Milvus 中的向量数据
            kb = instance.kb
            if kb and kb.milvus_collection_name:
                try:
                    from application.lazy_clients import get_milvus_client
                    client = get_milvus_client()

                    # 删除该文档的所有向量数据（通过 doc_id 过滤）
                    delete_result = client.delete(
                        collection_name=kb.milvus_collection_name,
                        filter=f"doc_id == '{doc_id}'"
                    )
                    logger.info(
                        f"已从 Milvus 删除文档 {doc_id} 的向量数据，删除数量: {delete_result.get('delete_count', 0)}")
                except Exception as e:
                    logger.error(f"删除 Milvus 数据失败: {e}")
                    # 即使 Milvus 删除失败，也继续删除数据库记录

            # 2. 删除数据库中的 KBChunk 元数据记录
            chunk_count = KBChunk.objects.filter(document=instance).count()
            KBChunk.objects.filter(document=instance).delete()
            logger.info(f"已删除 {chunk_count} 个 Chunk 元数据记录")

            # 3. 删除物理文件（如果存在）
            if instance.file:
                try:
                    file_path = instance.file.path
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        logger.info(f"已删除物理文件: {file_path}")
                except Exception as e:
                    logger.error(f"删除物理文件失败: {e}")

            # 4. 删除数据库中的 KBDocument 记录
            instance.delete()
            logger.info(f"已删除文档记录: {doc_id}")

            return DetailResponse(data=[], msg="删除成功")

        except Exception as e:
            logger.error(f"删除文档失败: {e}", exc_info=True)
            return ErrorResponse(msg=f"删除失败: {str(e)}")