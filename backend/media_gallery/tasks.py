import logging

from celery.exceptions import SoftTimeLimitExceeded
from pymilvus import MilvusClient

from application.settings import Milvus_url, Milvus_user, Milvus_pwd, Milvus_db
from application.celery import app
from media_gallery import embeddings
from media_gallery.picture_vision import classify_image
from media_gallery.models import GalleryImage
from media_gallery.utils import create_collect, PICTURE_COLLECTION

logger = logging.getLogger(__name__)


@app.task(bind=True, max_retries=3, autoretry_for=(Exception,), retry_backoff=True,
          time_limit=600, soft_time_limit=500)
def async_extract_info(self, file_path, image_id, gallery_id, creator):
    """
    抽取图片信息：图文识别 -> 向量化 -> 写入 Milvus，并回写数据库状态。

    :param file_path: 图片本地磁盘绝对路径（或远程 URL）
    :param image_id: GalleryImage 主键
    :param gallery_id: 所属图库 id
    :param creator: 创建人用户名
    """
    try:
        GalleryImage.objects.filter(id=image_id).update(parse_status='处理中')
    except Exception:
        logger.exception("图片状态置为处理中失败: image_id=%s", image_id)

    try:
        description = classify_image(file_path=file_path)
        # 将图片描述向量化存储到向量数据库中
        client = MilvusClient(
            uri=Milvus_url,
            user=Milvus_user,
            password=Milvus_pwd,
            db_name=Milvus_db
        )
        # 创建collection（已存在则复用）
        create_collect(client, collection_name=PICTURE_COLLECTION)
        # 将文本转化为向量
        embe_result = embeddings.embed_query(description)
        if not embe_result:
            raise RuntimeError("图片向量化失败（embedding 返回为空）")

        # 写入向量，携带图片/图库/创建人维度，便于按人按库检索过滤与删除
        data = [{
            "data_vector": embe_result,
            "pic_path": file_path,
            "image_id": image_id,
            "gallery_id": gallery_id,
            "creator": creator,
        }]
        res = client.insert(PICTURE_COLLECTION, data=data)
        ids = (res or {}).get('ids') or []
        if not ids:
            raise RuntimeError("Milvus 插入未返回主键，图片向量写入失败")

        # 回写 Milvus 主键与识别描述
        GalleryImage.objects.filter(id=image_id).update(
            ids=ids[0], description=description, parse_status='解析成功'
        )
        logger.info(f"图片识别完成: image_id={image_id}, gallery_id={gallery_id}, milvus_id={ids[0]}")
    except SoftTimeLimitExceeded:
        error_msg = f"图片识别超时（超过500秒），任务被中断: image_id={image_id}"
        logger.error(error_msg)
        GalleryImage.objects.filter(id=image_id).update(parse_status='处理超时')
    except Exception as e:
        error_msg = f"图片识别失败: image_id={image_id}, error={e}"
        logger.error(error_msg, exc_info=True)
        GalleryImage.objects.filter(id=image_id).update(parse_status='解析失败')
        # 标记失败并重新抛出，以触发 autoretry_for 重试机制（不要手动 update_state，
        # 自定义 meta 会破坏 celery 标准异常格式，导致 mark_as_retry 解析失败）
        raise
