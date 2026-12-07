#!/bin/sh
# ============================================================
# 睿标AI 后端容器启动入口（all-in-one 自包含部署）
#
# 流程：等待 MySQL → collectstatic → makemigrations → migrate
#       → init（幂等种子数据）→ 模板迁移 → uvicorn
#
# 迁移文件按仓库政策不提交（backend/.gitignore **/migrations/*.py），
# 每次启动在容器内自动生成后立即 migrate；同一代码生成结果确定，幂等安全。
# ============================================================
set -e

echo "[entrypoint] 等待 MySQL 就绪..."
python - <<'PYEOF'
import os
import time

import MySQLdb

host = os.environ.get("DATABASE_HOST", "mysql")
port = int(os.environ.get("DATABASE_PORT", "3306"))
user = os.environ.get("DATABASE_USER", "root")
password = os.environ.get("DATABASE_PASSWORD", "")

for i in range(60):
    try:
        MySQLdb.connect(host=host, port=port, user=user, passwd=password, connect_timeout=3)
        print(f"[entrypoint] MySQL {host}:{port} 连接成功")
        break
    except Exception as e:
        print(f"[entrypoint] 等待 MySQL ({i + 1}/60): {e}")
        time.sleep(2)
else:
    raise SystemExit("[entrypoint] MySQL 连接超时（10 分钟）")
PYEOF

echo "[entrypoint] collectstatic..."
python manage.py collectstatic --noinput

echo "[entrypoint] makemigrations（多 app，迁移文件不入库）..."
# "No changes detected" 时 Django 5.1+ 退出码为 0，|| true 兜底老版本非零退出的情况
python manage.py makemigrations system credit_library knowledge_base media_gallery zhibiao billing || true

echo "[entrypoint] migrate..."
python manage.py migrate --noinput

echo "[entrypoint] init（幂等种子数据：角色/菜单/超管/系统配置）..."
python manage.py init

echo "[entrypoint] 同步计费商品（幂等）..."
python manage.py seed_billing_products

echo "[entrypoint] 模板 markdown → HTML 迁移（幂等）..."
python manage.py migrate_business_template_content_to_html

echo "[entrypoint] 启动 uvicorn"
exec uvicorn application.asgi:application --host 0.0.0.0 --port 8041 --workers "${UVICORN_WORKERS:-1}"
