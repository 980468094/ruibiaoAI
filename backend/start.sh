#!/bin/sh
set -e

python manage.py collectstatic --noinput
python manage.py init

# 存量 markdown 模板 → HTML 迁移(幂等:已是 HTML 的行跳过),init 建表后执行
python manage.py migrate_business_template_content_to_html

exec uvicorn application.asgi:application --host 0.0.0.0 --port "${BACKEND_PORT:-8041}"
