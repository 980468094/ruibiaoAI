# 已安装 mysqlclient 2.2.8，不再需要 pymysql 兼容层
# import pymysql
# pymysql.install_as_MySQLdb()

# Windows 控制台/管道默认 GBK(cp936)，print 任何 emoji（🔄 📄 ✅ …）都会抛
# UnicodeEncodeError 并中断整个请求——导出标书就是被 word_template.py 里的
# print("🔄 开始生成Pandoc参考文档...") 整条链路搞挂的。
# 这里只放宽 errors 不改 encoding：中文照常显示，编码不了的字符降级为 '?'。
import sys


def make_std_streams_lenient(streams=None):
    """让文本流对无法编码的字符降级为 '?'，而不是抛 UnicodeEncodeError。

    Args:
        streams: 待处理的可写文本流；默认 (sys.stdout, sys.stderr)。
    """
    for stream in (sys.stdout, sys.stderr) if streams is None else streams:
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:  # 例如测试中被替换成 StringIO
            continue
        try:
            reconfigure(errors="replace")
        except (ValueError, OSError):
            pass


make_std_streams_lenient()

# 修复 redis-py 5.x 在老 Redis (< 6.0) 上报 "unknown command 'HELLO'" 的问题
# 必须在任何 Redis 连接创建之前执行 — 同时禁用同步和异步连接的 RESP3 健康检查
import redis.connection
redis.connection.Connection.health_check_interval = 0
try:
    import redis.asyncio.connection
    redis.asyncio.connection.Connection.health_check_interval = 0
except (ImportError, AttributeError):
    pass

# 确保连接池也禁用
try:
    import redis.connection as conn_mod
    if hasattr(conn_mod.ConnectionPool, 'health_check_interval'):
        conn_mod.ConnectionPool.health_check_interval = 0
except (ImportError, AttributeError):
    pass

# 本项目不使用迁移文件（库表已预建，见 del_migrations.py），而
# AUTH_USER_MODEL = "system.Users" 使内置 admin 迁移依赖 system 应用，
# runserver 启动时的 check_migrations() 会因 system 无迁移文件报错：
#   ValueError: Dependency on app with no migrations: system
# 这里对 runserver 命令跳过迁移检查（staticfiles 的 runserver 继承自
# core 的 Command，一并生效），其余命令（migrate/makemigrations 等）
# 行为不受影响。
from django.core.management.commands.runserver import Command as _RunserverCommand


def _skip_migration_check(self):
    """项目库表已预建且无迁移文件，跳过 runserver 启动时的迁移检查。"""
    pass


_RunserverCommand.check_migrations = _skip_migration_check

# This will make sure the app is always imported when
# Django starts so that shared_task will use this app.
from .celery import app as celery_app

__all__ = ('celery_app', 'make_std_streams_lenient')