from functools import lru_cache

from application import settings
from langchain_openai import OpenAIEmbeddings
from pymilvus import MilvusClient
from langchain.chat_models import init_chat_model


class LazyProxy:
    def __init__(self, factory):
        self._factory = factory

    def __getattr__(self, item):
        return getattr(self._factory(), item)

    def __repr__(self):
        return f"<LazyProxy factory={self._factory.__name__}>"


def _require_setting(name, value):
    if value:
        return value
    raise RuntimeError(f"{name} is not configured")


@lru_cache(maxsize=1)
def get_embeddings():
    return OpenAIEmbeddings(
        model=_require_setting("EMBEDDING_MODEL_NAME", settings.EMBEDDING_MODEL_NAME),
        openai_api_key=settings.EMBEDDING_API_KEY,
        openai_api_base=_require_setting("EMBEDDING_MODEL_SERVER", settings.EMBEDDING_MODEL_SERVER),
        # 关闭 tiktoken，改用 bge 同款 tokenizer 发文本（见 knowledge_base/tasks.py get_embedding 注释）
        tiktoken_enabled=False,
        tiktoken_model_name="BAAI/bge-large-zh-v1.5",
        # 显式超时：vLLM 挂起时 HTTP 层自己抛异常，落进任务 except 写"解析失败"，
        # 避免卡在同步调用里、soft time limit 信号进不去最后被 SIGKILL
        timeout=120,
    )


@lru_cache(maxsize=1)
def get_milvus_client():
    return MilvusClient(
        uri=_require_setting("MILVUS_URL", settings.Milvus_url),
        user=settings.Milvus_user,
        password=settings.Milvus_pwd,
        db_name=settings.Milvus_db,
        # 显式 RPC 超时：connect/insert/search 超过 60s 抛 MilvusException，
        # 不再依赖 Celery soft time limit（卡在 gRPC C 扩展里信号进不去）
        timeout=60,
    )

@lru_cache(maxsize=1)
def get_chat_model():
    return init_chat_model(
        model=_require_setting("MODEL_NAME", settings.MODEL_NAME),
        model_provider="openai",
        temperature=0,
        api_key=settings.API_KEY,
        base_url=_require_setting("MODEL_SERVER", settings.MODEL_SERVER),
        timeout=300,
        max_tokens=10000   # TODO: 临时设置，后续需要根据实际需求调整
    )

def create_embeddings_proxy():
    return LazyProxy(get_embeddings)


def create_milvus_proxy():
    return LazyProxy(get_milvus_client)

def create_chat_model_proxy():
    return LazyProxy(get_chat_model)