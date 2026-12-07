"""图片描述文本向量化（与 knowledge_base 共用同一 embedding 服务与模型）。

历史说明：本文件曾被误删，导致 worker 重启后 `from media_gallery import embeddings`
报 ModuleNotFoundError；这里基于 application.lazy_clients.get_embeddings() 重建，
保证 embedding 配置（EMBEDDING_MODEL_NAME / SERVER / DIMENSION=1024）与其余模块一致。
"""
from application.lazy_clients import get_embeddings


def embed_query(text: str) -> list:
    """文本向量化，返回与 Milvus data_vector 字段对应的扁平 float 列表（bge-large-zh-v1.5 → 1024 维）"""
    return get_embeddings().embed_query(text)
