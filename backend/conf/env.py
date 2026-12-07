"""配置加载器：把 conf/config.ini 映射为 Django settings / 业务代码使用的变量名。

本文件只是加载器，**不含任何配置值**——所有配置统一写在 conf/config.ini。
优先级：环境变量（docker-compose 传入，settings.py 层覆盖） > config.ini > 下方内置兜底值。
"""
import configparser
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ============================================================
# HuggingFace 离线模式（默认）：内网访问不了 huggingface.co，在线 etag 检查会让
# bge 分词器加载等操作卡 40s+ 后报 ConnectTimeout；模型走本地缓存（HF 缓存目录已有
# bge-large-zh-v1.5 等）。如需在线下载新模型，启动前显式设环境变量 HF_HUB_OFFLINE=0。
# ============================================================
os.environ.setdefault("HF_HUB_OFFLINE", "1")

_INI_PATH = Path(__file__).resolve().parent / "config.ini"
_INI = configparser.ConfigParser()
try:
    _INI.read(_INI_PATH, encoding="utf-8")
except Exception:
    pass


def _ini(section, key, default=None):
    try:
        value = _INI.get(section, key)
        return value if value != "" else default
    except (configparser.NoSectionError, configparser.NoOptionError):
        return default


def _ini_int(section, key, default):
    value = _ini(section, key)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _ini_bool(section, key, default):
    value = _ini(section, key)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# Database（config.ini [database]）
DATABASE_ENGINE = _ini("database", "engine", "django.db.backends.mysql")
DATABASE_NAME = _ini("database", "name", "zd_bid_doc")
DATABASE_HOST = _ini("database", "host", "127.0.0.1")
DATABASE_PORT = _ini_int("database", "port", 3306)
DATABASE_USER = _ini("database", "user", "root")
DATABASE_PASSWORD = _ini("database", "password", "")

# Redis（config.ini [redis]）
REDIS_DB = _ini_int("redis", "db", 0)
# Celery broker 的 Redis 逻辑库：与 Redis 缓存（db）分开，避免本地开发与服务器部署
# 共用同一队列互相抢任务（服务器 worker 消费了本地任务但读不到本地文件路径，任务卡死）。
# 本地开发时在 config.ini [redis] 里把 celery_db 改成空闲库（如 5）即可隔离。
CELERY_BROKER_DB = _ini_int("redis", "celery_db", 0)
REDIS_HOST = _ini("redis", "host", "127.0.0.1")
REDIS_PORT = _ini_int("redis", "port", 6379)
REDIS_PASSWORD = _ini("redis", "password", "")
REDIS_URL = f"redis://:{REDIS_PASSWORD or ''}@{REDIS_HOST}:{REDIS_PORT}"

# Django（config.ini [app]；环境变量在 settings 中仍可覆盖）
DEBUG = _ini_bool("app", "debug", True)
ALLOWED_HOSTS = ["*"]
COLUMN_EXCLUDE_APPS = []
ENABLE_LOGIN_ANALYSIS_LOG = True
LOGIN_NO_CAPTCHA_AUTH = True
TABLE_PREFIX = "zd_"
ENVIRONMENT = _ini("app", "environment", "local")
ANALYSIS_DATABASES = os.path.join(BASE_DIR, "conf", "geolite2_city.mmdb")

# 文件代理签名密钥（config.ini [app] file_proxy_signing_key）
FILE_PROXY_SIGNING_KEY = _ini("app", "file_proxy_signing_key", "") or ""

# 主写作模型（config.ini [llm]）
MODEL_NAME = _ini("llm", "model_name", "")
MODEL_SERVER = _ini("llm", "model_server", "")
API_KEY = _ini("llm", "api_key", "")

# 视觉模型（config.ini [llm_vl]）
MODEL_NAME_VL = _ini("llm_vl", "model_name", "")
MODEL_SERVER_VL = _ini("llm_vl", "model_server", "")
API_KEY_VL = _ini("llm_vl", "api_key", "")

# MinerU（config.ini [mineru]）
MINERU_SERVER = _ini("mineru", "server", "")
MINERU_API_BASE = _ini("mineru", "api_base", "https://mineru.net/api/v4")
MINERU_API_TOKEN = _ini("mineru", "api_token", "")
MINERU_DEFAULT_LANGUAGE = _ini("mineru", "default_language", "ch")
MEDIA_URL_PREFIX = ""

# Milvus（config.ini [milvus]）
Milvus_url = _ini("milvus", "url", "")
Milvus_user = _ini("milvus", "user", "root")
Milvus_pwd = _ini("milvus", "password", "")
Milvus_db = _ini("milvus", "db", "default")

# Embedding（config.ini [embedding]）
EMBEDDING_MODEL_NAME = _ini("embedding", "model_name", "")
EMBEDDING_MODEL_SERVER = _ini("embedding", "model_server", "")
EMBEDDING_API_KEY = _ini("embedding", "api_key", "")
EMBEDDING_DIMENSION = _ini_int("embedding", "dimension", 1024)

# TencentDB 记忆代理（config.ini [memory_proxy]）：记忆 + 知识检索，OpenAI 兼容。
# 仅作跨章会话上下文，不作事实来源。
MEMORY_PROXY_ENABLED = _ini_bool("memory_proxy", "enabled", False)
MEMORY_PROXY_BASE_URL = _ini("memory_proxy", "base_url", "")
MEMORY_PROXY_API_KEY = _ini("memory_proxy", "api_key", "")
MEMORY_PROXY_HEADERS = {
    "x-team-id": _ini("memory_proxy", "x_team_id", ""),
    "x-agent-id": _ini("memory_proxy", "x_agent_id", ""),
    "x-task-id": _ini("memory_proxy", "x_task_id", ""),
    "x-conversation-id": _ini("memory_proxy", "x_conversation_id", ""),
}

# 短信登录（config.ini [sms]）
# 生产必须 enabled=true + provider=aliyun 并配置 AccessKey；本地联调可用 provider=mock
SMS_LOGIN_ENABLED = _ini_bool("sms", "enabled", False)
SMS_PROVIDER = _ini("sms", "provider", "aliyun")
SMS_ACCESS_KEY_ID = _ini("sms", "access_key_id", "")
SMS_ACCESS_KEY_SECRET = _ini("sms", "access_key_secret", "")
SMS_SIGN_NAME = _ini("sms", "sign_name", "")
SMS_TEMPLATE_CODE = _ini("sms", "template_code", "")
SMS_REGION = _ini("sms", "region", "cn-hangzhou")
SMS_HOURLY_LIMIT = _ini_int("sms", "hourly_limit", 5)
SMS_DAILY_LIMIT = _ini_int("sms", "daily_limit", 10)
SMS_IP_HOURLY_LIMIT = _ini_int("sms", "ip_hourly_limit", 20)

# 计费与额度（config.ini [billing]）
BILLING_ENABLED = _ini_bool("billing", "enabled", False)
BILLING_NEW_USER_QUOTA = _ini_int("billing", "new_user_quota", 1)
BILLING_NEW_USER_VALID_DAYS = _ini_int("billing", "new_user_valid_days", 30)
BILLING_EXISTING_QUOTA = _ini_int("billing", "existing_quota", 1)
BILLING_EXISTING_VALID_DAYS = _ini_int("billing", "existing_valid_days", 30)
BILLING_ORDER_EXPIRE_MINUTES = _ini_int("billing", "order_expire_minutes", 30)
BILLING_ADDON_MAX_QUANTITY = _ini_int("billing", "addon_max_quantity", 10)

# 支付宝（config.ini [alipay]）
# 密钥支持 PEM 文本 / 裸 base64 / 文件路径；生产用 HTTPS 公网地址作为 notify_url
ALIPAY_APP_ID = _ini("alipay", "app_id", "")
ALIPAY_APP_PRIVATE_KEY = _ini("alipay", "app_private_key", "")
ALIPAY_PUBLIC_KEY = _ini("alipay", "public_key", "")
ALIPAY_GATEWAY = _ini("alipay", "gateway", "")
ALIPAY_NOTIFY_URL = _ini("alipay", "notify_url", "")
ALIPAY_SANDBOX = _ini_bool("alipay", "sandbox", False)
ALIPAY_TIMEOUT = _ini_int("alipay", "timeout", 15)

# 企查查 MCP（config.ini [qcc]）：企业工商信息查询
QCC_MCP_TOKEN = _ini("qcc", "token", "")
QCC_MCP_BASE_URL = _ini("qcc", "base_url", "https://agent.qcc.com/mcp")
QCC_MCP_TIMEOUT = _ini_int("qcc", "timeout", 30)
