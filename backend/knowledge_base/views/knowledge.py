import datetime
import logging
import re
from django.db import models
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import ErrorResponse, DetailResponse, SuccessResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from knowledge_base import client
from knowledge_base.models import KnowledgeBase, KBDocument
from rest_framework import serializers
from rest_framework.decorators import action

from knowledge_base.retrieval.search_service import kb_semantic_search
from knowledge_base.utils import create_collect

logger = logging.getLogger(__name__)


def _build_collection_name(kb_type: str, user) -> str:
    """生成 Milvus 合法的集合名（Milvus 仅允许数字/字母/下划线，不允许中文）。

    中文/特殊字符用户名会被清洗为下划线；清洗后为空或以数字开头时回退到 u{user.id}，
    保证集合名唯一且合法，避免中文用户名用户建库时 create_collect 失败。
    """
    username = getattr(user, 'username', '') or ''
    safe = re.sub(r'[^0-9a-zA-Z_]', '_', username).strip('_')
    if not safe or safe[0].isdigit():
        safe = f"u{user.id}"
    prefix = 'personal_kb_' if kb_type == 'personal' else 'enterprise_kb_'
    return f"{prefix}{safe}_{datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')}"


class KnowledgeBaseSerializer(CustomModelSerializer):
    """
    知识库序列化器
    """
    # 获取知识库下文档大小
    file_size = serializers.SerializerMethodField()

    def get_file_size(self, obj: KnowledgeBase):
        # 聚合查询总大小（file_size 为 CharField，需转数值后求和，避免逐条遍历的 N+1 查询）
        from django.db.models import IntegerField, Sum
        from django.db.models.functions import Cast
        total = KBDocument.objects.filter(kb_id=obj.id).aggregate(
            total=Sum(Cast('file_size', IntegerField()))
        )['total'] or 0
        file_size = float(total)

        # 2. 定义单位列表
        units = ["B", "KB", "MB", "GB", "TB"]

        # 3. 循环判断并除以 1024，直到数值小于 1024 或者单位用尽
        size = float(file_size)
        unit_index = 0

        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1

        # 4. 格式化输出 (保留两位小数)
        return f"{size:.2f} {units[unit_index]}"

    class Meta:
        model = KnowledgeBase
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')


# 这里是创建/更新时的列化器
class KnowledgeBaseCreateUpdateSerializer(CustomModelSerializer):
    """
    知识库创建/更新序列化器
    """

    class Meta:
        model = KnowledgeBase
        fields = '__all__'
        read_only_fields = ('creator', 'file_size')


class KnowledgeBaseViewSet(CustomModelViewSet):
    """
    知识库视图集
    """
    queryset = KnowledgeBase.objects.all()
    serializer_class = KnowledgeBaseSerializer
    create_serializer_class = KnowledgeBaseCreateUpdateSerializer
    update_serializer_class = KnowledgeBaseCreateUpdateSerializer
    extra_filter_class = [CoreModelFilterBankend]  # 时间等基础过滤，数据权限见 get_queryset

    def get_queryset(self):
        """
        数据权限隔离：个人知识库仅创建者可见，企业知识库全员可见
        """
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_anonymous:
            return queryset.none()
        if not user.is_superuser:
            # 个人只能看到企业知识库和自己的个人知识库
            queryset = queryset.filter(models.Q(kb_type='enterprise') | models.Q(creator=user))
        return queryset

    def create(self, request, *args, **kwargs):
        # 生成唯一的集合名称（个人库命名与注册信号约定保持一致：personal_kb_ 前缀）
        kb_type = request.data.get('kb_type', 'personal')
        milvus_collection_name = _build_collection_name(kb_type, request.user)
        # 合并数据
        data_with_collection = {**request.data, 'milvus_collection_name': milvus_collection_name}

        serializer = self.get_serializer(data=data_with_collection, request=request)
        serializer.is_valid(raise_exception=True)
        # 校验通过后再创建 Milvus 集合，避免序列化失败时留下孤儿集合
        create_collect(client, collection_name=milvus_collection_name)
        self.perform_create(serializer)
        data = serializer.data
        return DetailResponse(data=data, msg="新增成功")


    def list(self, request, *args, **kwargs):
        # 数据权限过滤已在 get_queryset 中完成，这里按前端请求的类型参数过滤
        queryset = self.get_queryset()
        kb_type = request.query_params.get("kb_type")
        if kb_type:
            queryset = queryset.filter(kb_type=kb_type)

        # 应用其他过滤器
        queryset = self.filter_queryset(queryset)

        # 分页处理
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True, request=request)
            return self.get_paginated_response(serializer.data)

        # 不分页的情况
        serializer = self.get_serializer(queryset, many=True, request=request)
        return SuccessResponse(data=serializer.data, msg="获取成功")

    @action(detail=False, methods=["get", "post"], url_path="search")
    def semantic_search(self, request, *args, **kwargs):
        """知识库语义检索(RAG)。

        在"当前用户可见"且解析成功的知识库中做向量混合检索 + 父子上下文合并。
        GET 走 query params, POST 走 JSON body, 参数一致:
          query   必填: 检索关键词/问题(支持投标术语同义词扩展)
          kb_type 可选: enterprise / personal, 收窄检索范围
          kb_ids  可选: 逗号分隔或数组, 只检索指定库
          top_k   可选: 1~20, 默认 5
        返回 data: {query, total, results:[{score, heading, content(截断800字符),
                   chunk_order, doc_id, doc_name, kb_id, kb_name, kb_type, collection}]}
        """
        params = request.data if request.method == "POST" else request.query_params
        query = (params.get("query") or "").strip()
        if not query:
            return ErrorResponse(msg="缺少检索关键词 query")

        top_k = 5
        try:
            top_k = min(max(int(params.get("top_k", 5)), 1), 20)
        except (TypeError, ValueError):
            top_k = 5

        # 可见性隔离(get_queryset 同源) + 仅解析成功的库
        qs = (self.get_queryset()
              .filter(status="success")
              .exclude(milvus_collection_name__isnull=True)
              .exclude(milvus_collection_name=""))
        kb_type = params.get("kb_type")
        if kb_type:
            qs = qs.filter(kb_type=kb_type)
        kb_ids = params.get("kb_ids")
        if kb_ids:
            if isinstance(kb_ids, str):
                kb_ids = [i.strip() for i in kb_ids.split(",") if i.strip().isdigit()]
            qs = qs.filter(id__in=kb_ids)

        kbs = list(qs)
        if not kbs:
            return SuccessResponse(
                data={"query": query, "total": 0, "results": []},
                msg="无可检索的知识库(请确认库已解析成功且您有访问权限)")

        try:
            results = kb_semantic_search(
                collection_names=[kb.milvus_collection_name for kb in kbs],
                query=query,
                top_k=top_k,
            )
        except Exception as e:
            logger.error(f"[semantic_search] 知识库检索失败: {e}", exc_info=True)
            return ErrorResponse(msg=f"知识库检索失败: {e}")

        # 结果溯源: collection -> 知识库; doc_id -> 文档名
        coll2kb = {kb.milvus_collection_name: kb for kb in kbs}
        doc_pks = []
        for r in results:
            try:
                doc_pks.append(int(r["doc_id"]))
            except (TypeError, ValueError):
                continue
        docs = {d.id: d.file_name for d in KBDocument.objects.filter(pk__in=doc_pks)}

        payload = []
        for r in results:
            kb = coll2kb.get(r.get("collection"))
            content = r.get("data_text") or ""
            payload.append({
                "score": round(r.get("score", 0), 4),
                "heading": (r.get("heading") or "")[:200],
                "content": content[:800] + ("…" if len(content) > 800 else ""),
                "chunk_order": r.get("chunk_order", 0),
                "doc_id": r.get("doc_id"),
                "doc_name": docs.get(int(r["doc_id"]), "") if str(r.get("doc_id", "")).isdigit() else "",
                "kb_id": kb.id if kb else None,
                "kb_name": kb.name if kb else "",
                "kb_type": kb.kb_type if kb else "",
                "collection": r.get("collection"),
            })
        return SuccessResponse(data={"query": query, "total": len(payload), "results": payload},
                               msg="检索成功")

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        # 非超管用户只能删除自己创建的知识库
        if not request.user.is_superuser and instance.creator_id != request.user.id:
            return ErrorResponse(msg="无权删除该知识库")

        # 检查知识库下是否存在文档
        if instance.documents.exists():
            return ErrorResponse(msg="请先删除知识库下的所有文档，再删除知识库")

        # 删除 Milvus 中的集合
        if instance.milvus_collection_name:
            try:
                from application.lazy_clients import get_milvus_client
                milvus_client = get_milvus_client()
                milvus_client.drop_collection(instance.milvus_collection_name)
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"删除 Milvus 集合失败: {e}")

        # 删除知识库记录
        instance.delete()
        return DetailResponse(data=[], msg="删除成功")
