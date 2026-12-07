# AGENTS.md

本文件面向参与本项目的开发者与 AI 编码助手，说明仓库结构、关键约定与容易踩坑的地方。
更完整的上手步骤见 [README.md](README.md)、[docs/development.md](docs/development.md)、[docs/deployment.md](docs/deployment.md)。

## 项目概览

睿标AI（Ruibiao AI）—— AI 驱动的投标文件写作平台，基于 django-vue3-admin 构建。
主要模块：资信库（credit_library）、知识库（knowledge_base）、个人图库（media_gallery）、
标书智能编写（zhibiao）、付费与额度（billing）。

## 目录结构

```
.
├── backend/               # Django 后端（Python >= 3.12）
│   ├── manage.py          # Django 入口
│   ├── main.py            # 生产入口（uvicorn）
│   ├── start.sh           # bare 模式启动脚本
│   ├── entrypoint.sh      # 容器启动入口（等库 → collectstatic → migrate → init → uvicorn）
│   ├── pyproject.toml     # Python 依赖（uv 权威锁文件为 uv.lock）
│   ├── conf/
│   │   ├── env.py               # 配置加载器（ini → 变量名，不含配置值）
│   │   ├── config.ini           # 本地配置（不提交；从 config.example.ini 生成）
│   │   └── config.example.ini   # 配置模板（随仓库提交，密钥占位）
│   ├── application/       # settings / urls / celery
│   ├── dvadmin/           # 框架核心（用户、角色、权限）
│   ├── credit_library/    # 企业资信与资质
│   ├── knowledge_base/    # 文档知识库 + Milvus 向量检索
│   ├── media_gallery/     # 个人图库 + 图片理解
│   ├── billing/           # 付费、额度、支付回调
│   └── zhibiao/           # 标书生成（写作链路、模板、导出）
├── web/                   # Vue 3 前端（pnpm）
│   ├── src/views/         # 页面
│   ├── src/api/           # 接口层
│   ├── src/stores/        # Pinia
│   └── src/router/        # 路由与鉴权守卫
├── deploy/                # nginx / systemd 示例
├── docs/                  # 部署、开发、设计文档
└── docker-compose.yml     # all-in-one 自包含部署
```

## 关键配置

- `backend/conf/config.ini` 是**运行时唯一配置文件**（数据库 / Redis / 应用环境 / LLM /
  Milvus / MinerU / Embedding / 记忆代理 / 短信 / 支付）。**不提交**，模板为
  `conf/config.example.ini`，首次部署由 `deploy.sh` 生成。
- 优先级：**环境变量 > config.ini > `conf/env.py` 内置兜底值**。Docker 部署下
  `[database]`/`[redis]`/`[milvus]`/`[embedding]` 四段由 compose 注入，config.ini 留空即可。
- `TABLE_PREFIX = "zd_"`，所有业务表以 `zd_` 为前缀。
- `AUTH_USER_MODEL = "system.Users"` 为自定义用户模型。
- API 前缀：`/api/`（业务 app）、`/api/system/`（dvadmin 核心）。
- 接口文档：`/`（Swagger）、`/redoc/`。

## Celery

```bash
celery -A application.celery worker -P threads --loglevel=info
celery -A application.celery beat --loglevel=info
```

**必须使用 threads 池**（settings 中 `CELERY_WORKER_POOL` 已默认）。gevent/eventlet 会
monkey-patch gRPC，导致 pymilvus 在 `MilvusClient` 构造或 insert 时无限挂起
（文档解析卡在 80%）。

## 标书写作与资信/知识检索链路

**写正文为 stream 两阶段链路**（旧 copilot agent 链路已删除）：

- **商务标** `backend/zhibiao/copilot_writer.py`：阶段 1 注入企业基本信息 + 查资信 digest，
  阶段 2 纯流式写作。
- **技术标** `backend/zhibiao/copilot_tech_writer.py`：
  - stream 阶段 1 确定性注入：`_collect_credit_sections` 先无条件注入企业基本信息
    （公司名/法人/信用代码/注册资本/住所/经营范围等常识级硬事实不按节点类型路由，
    任何章节都注入），再按 `classify_node_type`
    （`services/tender_node_classifier.py`）+ `_resolve_credit_type` 标题路由，直调各
    `query_*_text`（`copilot_tools/*_tools.py` 确定性取数，不经 LLM），拼为
    `## 企业资信材料` 段注入 prompt。
  - **硬事实纪律**：注册资本/资质/业绩/人员证书等有唯一正确答案的字段只走资信库确定性
    查询，禁止走 RAG 或由 LLM 编造；查不到标 `[待补充]`。记忆代理（`MEMORY_PROXY_*`）
    仅作跨章会话上下文，不作事实来源。

**RAG 检索管线**（`knowledge_base/retrieval/`）：文档切块入 Milvus
（`KBDocument.file_type` = tender/product/history/unknown）→ 投标术语同义词扩展 →
`HybridSearcher` 向量 + 关键词融合 → **BM25 重排**（`reranker.py`）产出 `final_score` →
消费端按 `final_score` 排序 → `drop_tender_doc_results` 剔除 `file_type=='tender'`
（招标书全文，仅技术标写作链路剔除；通用检索 `kb_semantic_search` 默认不过滤，
`drop_tender=True` 才剔）。

- 关键词权重环境变量（在 `hybrid_search.py` 构造时读取，非 settings/config.ini）：
  `HYBRID_TERM_WEIGHT`（默认 0.3）/ `HYBRID_VECTOR_WEIGHT`（默认 0.7）。
- 检索入口：`search_service.kb_semantic_search`（HTTP + 通用）与
  `tech_tools._handle_search_knowledge`（技术标工具，`kb_prefetch` 按章预取复用）。
- 改动检索或注入逻辑后，跑 `knowledge_base.tests` 与
  `zhibiao.tests.test_tech_tools / test_write_integration / test_copilot_tools` 防回归。

## 菜单与路由（前端静态化）

- 所有业务菜单是**前端固定静态路由**（`web/src/router/businessRoutes.ts`），登录/刷新时由
  `web/src/router/frontEnd.ts` 的 `initFrontEndControlRoutes` 初始化，按角色 key
  （`meta.roles`：`admin`/`user`）与 `meta.superOnly` 过滤。
  **新增页面 = 在 businessRoutes.ts 加一条路由**，不再配后端菜单管理。
- 后端菜单表（`zd_system_menu`）仍保留：它挂载 MenuButton（API 按钮权限定义，
  `CustomPermission` 鉴权的数据来源），`manage.py init` 每次启动幂等导入
  `init_menu.json`，**不可省略**。菜单管理页仅用于按钮权限配置，不控制侧边栏。
- 隐藏/下线页面 = 改 `businessRoutes.ts` 的 `meta.isHide`；`init_menu.json` 的 `visible`
  字段不再影响侧边栏。
- 用户管理能力已合并到部门管理页右侧用户表格（同一套 `/api/system/user/` CRUD）。
  若把部门管理下放给非 superuser 角色，等于授予完整用户管理能力（建号、分配任意角色含
  admin 即提权、导入、删除、重置密码）；届时必须同步收敛可分配角色范围或做数据隔离。

## 认证与密码口径

`POST /api/login/` — 用户名（或邮箱/手机号）+ 密码 + 可选验证码，返回 SimpleJWT
`{access, refresh, userId, ...}`。

**密码口径**：前端所有入口提交**明文**；`Users.set_password`（models.py 覆写）是唯一收口点
——传入原值后内部 md5 再落库（存 `pbkdf2(md5(明文))`）。不走 `set_password` 的写路径
（create / change_password / reset_password / reset_to_default）各自
`make_password(md5(明文))`。登录时 `CustomBackend` 先按提交值校验、失败再 md5 校验，
兼容明文与旧前端的 md5 提交。回归测试：`dvadmin.system.test_password_hash_consistency`。

## 数据库迁移策略

仓库**不提交** `**/migrations/*.py`（见 `backend/.gitignore`）：

- Docker 模式：`entrypoint.sh` 每次启动 `makemigrations → migrate`，同一代码生成结果确定，幂等；
- bare 模式：`start.sh` **不做迁移**，拉到含模型变更的代码后必须手动
  `python manage.py makemigrations && python manage.py migrate`。

漏跑迁移不是「降级」而是硬故障（列不存在 → 该模型的每次查询都报错）。

## 默认账号

- 用户名 `superadmin` / 密码 `admin123456`。**部署后请立即修改。**
