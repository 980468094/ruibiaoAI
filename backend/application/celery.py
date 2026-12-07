import functools
import os

from celery.signals import worker_ready

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'application.settings')

from django.conf import settings
from celery import platforms

# 租户模式
if "django_tenants" in settings.INSTALLED_APPS:
    from tenant_schemas_celery.app import CeleryApp as TenantAwareCeleryApp

    app = TenantAwareCeleryApp()
else:
    from celery import Celery

    app = Celery(f"application")
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
platforms.C_FORCE_ROOT = True


def retry_base_task_error():
    """
    celery 失败重试装饰器
    :return:
    """

    def wraps(func):
        @app.task(bind=True, retry_delay=180, max_retries=3)
        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                raise self.retry(exc=exc)

        return wrapper

    return wraps


@worker_ready.connect
def reset_stale_parsing_docs(sender=None, **kwargs):
    """worker 启动时把上次被 SIGKILL/重启留下的"正在处理中..."孤儿状态标记为失败。

    硬 time_limit 到点 worker 直接被 kill，except 来不及写 DB，这些文档会永远卡在
    "正在处理中..."，前端一直刷进度。parse_status max_length=20，直接复用"解析失败"。
    """
    import logging
    logger = logging.getLogger(__name__)
    try:
        from knowledge_base.models import KBDocument
        updated = KBDocument.objects.filter(parse_status='正在处理中...').update(
            parse_status='解析失败'
        )
        if updated:
            logger.warning(
                f"worker 启动：已把 {updated} 份卡在'正在处理中...'的文档标记为'解析失败'（上次 worker 异常退出）"
            )
    except Exception as e:
        logger.error(f"worker 启动清理孤儿解析状态失败: {e}", exc_info=True)
