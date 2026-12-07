import logging

from django.conf import settings

from pymilvus import MilvusClient, DataType

logger = logging.getLogger(__name__)


def create_collect(client, collection_name):
    res = client.list_collections()
    # 向量维度从配置读取，与 embedding 模型输出维度保持一致（bge-large-zh-v1.5 → 1024）
    dim = int(getattr(settings, 'EMBEDDING_DIMENSION', 4096))
    if collection_name in res:
        # 校验已存在集合的向量维度：若与当前配置不一致（如早期默认 4096 的旧集合），
        # 旧数据已无法用当前 embedding 模型检索。空集合直接删除重建；
        # 非空集合则报明确错误，避免静默丢失数据。
        desc = client.describe_collection(collection_name)
        schema_dim = None
        for f in desc.get('fields', []):
            if f.get('name') == 'data_vector':
                schema_dim = (f.get('params') or {}).get('dim')
        if schema_dim is not None and schema_dim != dim:
            row_count = client.get_collection_stats(collection_name).get('row_count', 0)
            if row_count == 0:
                logger.warning(
                    f"集合 {collection_name} 向量维度({schema_dim})与配置({dim})不一致且无数据，删除后重建"
                )
                client.drop_collection(collection_name)
            else:
                raise RuntimeError(
                    f"集合 {collection_name} 向量维度({schema_dim})与配置({dim})不一致且含 {row_count} 条数据，"
                    f"需手动迁移（删除重建后重新入库）"
                )
        else:
            return
    if collection_name not in client.list_collections():  # 如果不存在则创建
        # 3.1. Create schema
        schema = MilvusClient.create_schema(
            auto_id=True,  # 设置主键自增长
            enable_dynamic_field=True,
        )
        # 3.2. Add fields to schema
        schema.add_field(field_name="document_id", datatype=DataType.INT64, is_primary=True)
        schema.add_field(field_name="data_vector", datatype=DataType.FLOAT_VECTOR, dim=dim)
        schema.add_field(field_name="data_text", datatype=DataType.VARCHAR, max_length=65535)
        schema.add_field(field_name="doc_id", datatype=DataType.VARCHAR, max_length=50)
        schema.add_field(field_name="metadata", datatype=DataType.VARCHAR, max_length=65535)
        # 新增字段：支持父子 Chunk 关系和增强检索
        schema.add_field(field_name="mom_id", datatype=DataType.VARCHAR, max_length=64,
                         description='parent chunk id for parent-child relationship')
        schema.add_field(field_name="heading", datatype=DataType.VARCHAR, max_length=512,
                         description='chunk heading/title')
        schema.add_field(field_name="keywords", datatype=DataType.VARCHAR, max_length=1024,
                         description='extracted keywords')
        schema.add_field(field_name="important_kwd", datatype=DataType.VARCHAR, max_length=512,
                         description='important keywords for retrieval weighting')
        schema.add_field(field_name="chunk_order", datatype=DataType.INT32, default=0,
                         description='chunk order within document')
        schema.add_field(field_name="level_int", datatype=DataType.INT32, default=0,
                         description='heading level (1-4)')
        schema.add_field(field_name="tag_kwd", datatype=DataType.VARCHAR, max_length=512,
                         description='tags for categorization')
        schema.add_field(field_name="root_id", datatype=DataType.VARCHAR, max_length=64,
                         description='root chunk id for tree structure')
        index_params = client.prepare_index_params()
        index_params.add_index(
            field_name="data_vector",
            index_type="AUTOINDEX",
            metric_type="COSINE"
        )
        client.create_collection(
            collection_name=collection_name,
            schema=schema,
            index_params=index_params
        )