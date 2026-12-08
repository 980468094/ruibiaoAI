# 部署指南

本文覆盖 Docker 一键部署（推荐）、外部服务切换、bare 模式 systemd 部署、Nginx 反代与常见问题。
快速上手只需看 [README](../README.md) 的「快速开始」。

## 一、Docker 一键部署（推荐）

### 1. 环境要求

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Docker | >= 20.10 | |
| Docker Compose | >= 2.0 | `docker compose` 子命令 |
| 内存 | >= 16G 建议 | Milvus + embedding + LibreOffice 都吃内存 |

CentOS 7 用户建议直接用 Docker：Docker 自带较新的 glibc，可绕开 Node.js、Puppeteer 与
Redis `HELLO` 命令等兼容问题。

### 2. 首次部署

```bash
git clone <this-repo> ruibiao && cd ruibiao
./deploy.sh docker
```

首次运行会从模板生成配置文件并退出（第一次生成 `.env`，第二次生成 `backend/conf/config.ini`），
提示需要填写的内容：

| 文件 | 必填项 | 说明 |
| --- | --- | --- |
| `.env` | `MYSQL_ROOT_PASSWORD` | MySQL root 密码，同时作为后端数据库密码 |
| `.env` | `REDIS_PASSWORD` | 生成 `.env` 时已自动写入随机值，可自行修改 |
| `backend/conf/config.ini` | `[llm] model_name / model_server / api_key` | 任意 OpenAI 兼容接口 |
| `backend/conf/config.ini` | `[mineru] api_token` | PDF 解析走 MinerU 云 API |

填完重跑 `./deploy.sh docker`（可能需重复运行几次直到开始构建），脚本会依次「构建 → 打不可变标签 → 启动 → 健康检查 → 记录
release」，失败时不会自动回滚，可用 `./deploy.sh rollback <svc>` 人工回退。

### 3. 架构

```
docker compose
├── frontend  :8040   python:3.12-slim + serve.py（静态资源 + /api 反代）
├── backend   :8041   python:3.12-slim + uvicorn
├── celery           复用 backend 镜像，-P threads 池
├── mysql     :3306   8.0（数据落 volume）
├── redis     :6379   7.x（缓存 + Celery broker）
├── milvus            2.6 standalone：etcd + minio + milvus 三容器
└── embedding :7997   infinity CPU，bge-large-zh-v1.5（1024 维）
```

- 数据全部落在 docker volume（`mysql-data` / `redis-data` / `etcd-data` /
  `milvus-minio-data` / `milvus-data` / `embedding-models`），`docker compose down` 不丢数据。
- backend 容器启动时由 `backend/entrypoint.sh` 自动完成：等 MySQL → collectstatic →
  makemigrations → migrate → init（幂等种子数据）→ 模板迁移 → uvicorn。
- Milvus 集合在用户首次建知识库时创建（`knowledge_base/views/knowledge.py`），全新实例无需预建。

### 4. 切换外部服务

在 `.env` 中设置下列变量即可，无需改 `config.ini`（compose 环境变量优先级更高）：

```bash
# 外部 MySQL / RDS
DATABASE_HOST=rm-xxxx.mysql.rds.aliyuncs.com
DATABASE_PORT=3306
DATABASE_NAME=zd_bid_doc
DATABASE_USER=root
DATABASE_PASSWORD=<密码>

# 外部 Redis / Milvus
REDIS_HOST=10.0.0.10
MILVUS_HOST=10.0.0.11

# 外部 GPU vLLM 向量化（带 /v1；内置 infinity 不带）
EMBEDDING_MODEL_SERVER=http://10.0.0.12:23335/v1
EMBEDDING_MODEL_NAME=/mnt/workspace/BAAI/bge-large-zh-v1.5

# 宿主机端口（与已有部署并行时避让）
ZD_BACKEND_PORT=18041
ZD_FRONTEND_PORT=18040
```

### 5. 常用运维命令

```bash
./deploy.sh docker [backend|frontend|all]   # 发布
./deploy.sh images [backend|frontend]       # 列出 release
./deploy.sh status                          # 容器当前镜像 / 版本 / commit
./deploy.sh rollback backend|frontend [tag]  # 回滚
docker compose logs -f backend celery       # 日志
docker compose ps                           # 状态
```

镜像标签规则：每次发布打不可变标签 `<git短SHA>[-dirty]-<YYYYMMDD-HHMMSS>`，同时移动
`latest`；回滚不改 `latest`。release 记录写入 `.release-history.tsv`（已 gitignore）。

> 镜像名默认 `ruibiao-backend` / `ruibiao-frontend`，同机跑多套代码时用
> `BACKEND_IMAGE` / `FRONTEND_IMAGE` 隔离，否则任一边 build 都会挪走 tag。

## 二、bare 模式（systemd）

适用于已有 MySQL / Redis / Milvus，不打算用容器跑基础服务的场景。

### 1. 系统依赖

```bash
# Ubuntu / Debian
apt install -y build-essential pkg-config libmysqlclient-dev

# CentOS 8 / Rocky
dnf install -y gcc gcc-c++ pkg-config mysql-devel

# CentOS 7
yum install -y gcc gcc-c++ pkg-config mysql-devel
```

CentOS 7（glibc 2.17）注意：`torch`、`onnxruntime`、`pymupdf`、`mysqlclient` 的新版本只提供
`manylinux_2_28` 包，需改用 conda 安装（conda 自带运行库，不依赖系统 glibc）：

```bash
conda create -n ruibiao python=3.12 -y && conda activate ruibiao
conda install -c pytorch -c conda-forge pytorch torchvision onnxruntime pymupdf mysqlclient -y
pip install uv
uv pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
pip install markitdown --no-deps -i https://mirrors.aliyun.com/pypi/simple/
```

### 2. Python 依赖

非 CentOS 7 环境直接：

```bash
cd backend
pip install uv
uv sync                    # 或 uv pip install -r requirements.txt
```

> 用 `uv` 而非 `pip`：依赖图较深，pip 容易 `resolution-too-deep`。Docker 构建用
> `uv sync --frozen`（`uv.lock` 是权威锁文件）。

### 3. 配置与初始化

```bash
cd backend
cp conf/config.example.ini conf/config.ini   # 填 [database]/[redis]/[milvus]/[llm]/[mineru]
vim conf/config.ini

python manage.py makemigrations
python manage.py migrate
python manage.py init          # 种子数据：角色、菜单、管理员
```

> bare 模式**不会**自动迁移：拉到含模型变更的代码后必须先 `makemigrations && migrate`。

### 4. 启动

```bash
# 后端（8041）
bash start.sh                  # collectstatic → init → uvicorn
# 或手动
uvicorn application.asgi:application --host 0.0.0.0 --port 8041 --workers 1

# Celery（必须 threads 池，见 AGENTS.md）
celery -A application.celery worker -P threads --loglevel=info
celery -A application.celery beat --loglevel=info

# 前端（8040，内置 /api 反向代理）
cd web && pnpm install && pnpm build
python serve.py 8040
```

`deploy/zd-backend.service`、`deploy/zd-frontend.service` 是 systemd 模板，注意修改
`WorkingDirectory`、conda 环境名与日志路径：

```bash
cp deploy/zd-backend.service deploy/zd-frontend.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now zd-backend zd-frontend
```

## 三、Nginx 反向代理

`deploy/nginx.conf` 是路径前缀版示例（前端挂 `/zd/`、API 挂 `/zd-api/`），适合与其它站点
共用一台机器；独占域名时可把前缀改成 `/` 与 `/api/` 并同步修改 `web/.env` 的
`VITE_PUBLIC_PATH` / `VITE_API_URL` 后重新构建前端。

关键点：

- API 段必须 `proxy_buffering off`，否则 SSE 流式输出会被缓冲，前端 30s 收不到数据会误判超时重连；
- 上传投标文档体积较大，需要放宽 `client_max_body_size`；
- WebSocket 预留 `/ws/` 升级头。

## 四、常见问题

**`resolution-too-deep`** — pip 解析不了依赖图，改用 `uv pip install`。

**`ModuleNotFoundError: No module named 'MySQLdb'`** — `application/__init__.py` 开头需要
`pymysql.install_as_MySQLdb()`（仓库已内置 pymysql）。

**`manylinux_2_28` 平台不兼容** — 见上文 CentOS 7 的 conda 方案。

**pymupdf 安装卡在下载 mupdf.com** — 国内网络无法访问，改用 conda 安装。

**Redis 报 `unknown command 'HELLO'`** — Redis < 6.0 不支持 redis-py 5.x 的 RESP3。
升级 Redis，或降级 `pip install "redis==4.6.0"`（`pyproject.toml` 已钉 `<6.0`）。

**知识库文档一直「正在处理中」** — 检查 celery 容器是否在跑；`.delay()` 只投递到 Redis，
没有 worker 消费时接口仍会返回成功。

**写作解析全部为空** — 优先检查 `config.ini` 的 `[llm] model_server` 是否为空；缺
`model_server` 时 Copilot 会报 `Custom provider base URL is required but not set`，
每个节点重试 3 次后返回空结果。

**报 `No GitHub OAuth token or Copilot HMAC key provided`** — 说明会话没拿到自定义
provider，回落到 GitHub 默认通道。本项目**不需要 GitHub 账号或 Copilot 订阅**：确认
`config.ini` 的 `[llm]` 三段 `model_server` / `model_name` / `api_key` 都已填写，SDK 就会
用你的 OpenAI 兼容端点。

**首次启动很慢** — embedding 服务首次要下载 bge-large-zh-v1.5（约 1.3GB），CPU 加载需要数分钟，
健康检查 `start_period` 已设为 300s；模型缓存在 volume 中，重启不再下载。
