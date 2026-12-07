# 开发指南

## 环境要求

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | >= 3.12 | 推荐 conda 或 uv 管理 |
| Node.js | >= 18 | 推荐 nvm |
| pnpm | >= 8 | 前端包管理器 |
| MySQL | >= 8.0 | 字符集 utf8mb4 |
| Redis | >= 6.0 | 缓存 + Celery broker |
| Milvus | >= 2.6 | 知识库向量检索（开发期可连 Docker 起的那套） |

最省事的做法：先用 `./deploy.sh docker` 把 MySQL / Redis / Milvus / embedding 跑起来，再在
本机只跑后端与前端源码，`.env` 里的地址指向 `127.0.0.1` 暴露的端口即可。

## 后端

```bash
cd backend

# 1. 依赖
pip install uv
uv sync                      # 严格按 uv.lock 安装（推荐）
# 或：pip install -r requirements.txt

# 2. 配置
cp conf/config.example.ini conf/config.ini
vim conf/config.ini          # [database] [redis] [milvus] [embedding] [llm] [mineru]

# 3. 建表 + 种子数据
python manage.py makemigrations
python manage.py migrate
python manage.py init        # 角色 / 菜单 / 管理员，幂等

# 4. 启动
python manage.py runserver 0.0.0.0:8041     # 开发
# 或：python main.py                        # uvicorn
```

Celery（另开两个终端）：

```bash
celery -A application.celery worker -P threads --loglevel=info
celery -A application.celery beat --loglevel=info
```

> **必须用 threads 池**。gevent / eventlet 会 monkey-patch gRPC，pymilvus 在构造
> `MilvusClient` 或 insert 时无限挂起，表现为文档解析卡在 80%。
>
> 本地 `celery_db` 一定要和服务器上的逻辑库分开（`conf/config.ini` 的 `[redis] celery_db`），
> 否则本地投递的任务会被服务器 worker 抢走——文件在本机磁盘，服务器读不到，解析永久卡死。

## 前端

```bash
cd web
pnpm install
pnpm dev          # http://localhost:8080，代理到 8041
pnpm build        # 生产构建，产物 dist/
pnpm lint-fix     # ESLint 自动修复
```

`web/.env` 控制开发端口与 API 前缀（`VITE_API_URL=/zd-api/`），`web/.env.production` 控制
生产构建的 `VITE_PUBLIC_PATH`。切换到「独占域名」部署形态时两者要一起改，否则静态资源 404。

## 配置约定

- 优先级：**环境变量 > `backend/conf/config.ini` > `conf/env.py` 内置兜底值**。
- `config.ini` **永不入库**（`backend/.gitignore` 的 `conf/*` 已排除，模板是
  `conf/config.example.ini`）。新增配置项时，模板里留空并写注释，不要填真实值。
- 根目录 `.env` 只给 docker compose 用（MySQL 密码、外部服务地址、宿主机端口）。

## 代码约定

- 后端目录分层：`views/`（HTTP）、`services/`（业务编排）、`copilot_tools/`（确定性取数工具）、
  `Util/`（通用工具）。视图层不要写长业务逻辑。
- 新增业务菜单：在 `web/src/router/businessRoutes.ts` 加路由（菜单不再存数据库）；
  需要按钮级权限时同步 `backend/zhibiao/management/commands/init_menu.json`。
- 密码：所有入口提交**明文**，统一由 `Users.set_password` 收口（内部 md5 后
  `make_password`）。不要在多处重复散列，历史上 Excel 导入双重 md5 曾导致用户无法登录。
- 迁移文件不入库，新增模型/字段时本地 `makemigrations` 后立即 `migrate`，提交时只提交模型代码。
- 注释与文档用中文，和现有代码保持一致。

## 测试

```bash
cd backend
python manage.py check
python manage.py test dvadmin.system            # 框架层
python manage.py test knowledge_base            # 检索管线
python manage.py test zhibiao                   # 写作链路
```

- 写作链路改动至少要跑 `zhibiao.tests.test_tech_tools`、`test_write_integration`、
  `test_copilot_tools`。
- 检索改动要跑 `knowledge_base.tests`。
- 大部分测试不依赖外网；涉及真实模型/MinerU 的用例需要自己配好 key。

## 提交 PR 前

```bash
cd backend && python manage.py check
cd web && pnpm build
git grep -nE "sk-[A-Za-z0-9]{20,}|LTAI5t|MIIEvw|password\s*=\s*['\"][^'\"]+" -- .
```

最后一条用于自查是否误提交了密钥——`config.ini`、`.env`、任何 `*.pem` / `*.key` 都不该出现在
提交里。
