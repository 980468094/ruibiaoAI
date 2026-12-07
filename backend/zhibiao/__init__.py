from application.lazy_clients import create_embeddings_proxy, create_milvus_proxy, create_chat_model_proxy

embeddings = create_embeddings_proxy()
client = create_milvus_proxy()
chat_model = create_chat_model_proxy()
