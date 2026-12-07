import logging

from django.conf import settings

from pymilvus import MilvusClient, DataType

logger = logging.getLogger(__name__)

# 图片向量集合名（全局唯一集合；数据通过 image_id/gallery_id/creator 维度区分）
PICTURE_COLLECTION = "picture_manage"


def get_milvus_client():
    """创建 Milvus 客户端（延迟导入，避免启动期循环依赖）"""
    from application.settings import Milvus_url, Milvus_user, Milvus_pwd, Milvus_db
    return MilvusClient(
        uri=Milvus_url,
        user=Milvus_user,
        password=Milvus_pwd,
        db_name=Milvus_db
    )


def delete_milvus_vectors(image_ids):
    """按图片 id 删除向量（图片/图库删除时清理，避免孤儿向量累积）"""
    if not image_ids:
        return
    try:
        client = get_milvus_client()
        expr = f"image_id in {list(image_ids)}"
        res = client.delete(collection_name=PICTURE_COLLECTION, filter=expr)
        logger.info(f"已清理 Milvus 向量: image_ids={list(image_ids)}, delete={res}")
    except Exception as e:
        # 向量清理失败不影响数据库删除（幂等清理）
        logger.error(f"清理 Milvus 向量失败: image_ids={list(image_ids)}, error={e}")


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
        schema.add_field(field_name="pic_id", datatype=DataType.INT64, is_primary=True)
        schema.add_field(field_name="data_vector", datatype=DataType.FLOAT_VECTOR, dim=dim)
        schema.add_field(field_name="pic_path", datatype=DataType.VARCHAR, max_length=512)
        # 归属维度：图片 id / 图库 id / 创建人，用于按人按库检索过滤与删除
        schema.add_field(field_name="image_id", datatype=DataType.INT64)
        schema.add_field(field_name="gallery_id", datatype=DataType.INT64)
        schema.add_field(field_name="creator", datatype=DataType.VARCHAR, max_length=128)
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