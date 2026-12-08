<div align="center">

# 睿标 AI · Ruibiao AI

**把一份招标文件，变成一份能交的标书。**

上传招标文件 → 拆解目录与技术要点 → 结合企业资信库与知识库逐章生成 → 在线编辑 → 导出 Word / PDF

[![CI](https://github.com/980468094/ruibiaoAI/actions/workflows/ci.yml/badge.svg)](https://github.com/980468094/ruibiaoAI/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-2f6feb.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-3776ab.svg)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-6.0-092e20.svg)](https://www.djangoproject.com/)
[![Vue](https://img.shields.io/badge/Vue-3-42b883.svg)](https://vuejs.org/)
[![Docker](https://img.shields.io/badge/deploy-docker%20compose-2496ed.svg)](docs/deployment.md)

[快速开始](#快速开始) · [架构](#架构) · [核心能力](#核心能力) · [部署文档](docs/deployment.md) · [开发文档](docs/development.md) · [领域约定](AGENTS.md)

</div>

---

标书写作的痛点不在"写字"，而在三件事：**读懂招标文件**、**凑齐可核查的材料**、
**在有限篇幅内把话说到点上**。睿标 AI 把这三件事拆成可验证的流水线：目录解析与要点抽取走
文档解析 + 大模型结构化，材料引用走资信库**确定性直查**（查不到就标 `[待补充]`，不让模型编），
正文生成走逐章流式写作并受字数预算约束。

整套系统自包含在一条 `docker compose` 里：MySQL、Redis、Milvus、embedding 全部容器化，
外部只需要一个大模型接口和一个 MinerU token 就能跑起来。

## 架构

```mermaid
flowchart LR
    U["浏览器"] --> FE["frontend :8040<br/>Vue 3 静态资源 + serve.py 反代"]
    FE -->|"/zd-api 反向代理"| BE["backend :8041<br/>Django 6 + uvicorn"]

    BE --> DB[("MySQL 8<br/>业务数据")]
    BE --> RD[("Redis 7<br/>缓存 + Celery broker")]
    BE --> MV[("Milvus 2.6<br/>standalone")]
    BE --> EMB["embedding :7997<br/>bge-large-zh-v1.5 / 1024 维"]
    BE --> CEL["celery<br/>threads 池"]

    CEL --> DB
    CEL --> MV

    BE --> LLM["大模型接口<br/>OpenAI 兼容"]
    BE --> MU["MinerU 云 API<br/>PDF 解析"]
    BE --> CP["Copilot CLI<br/>构建期从 npm 安装"]

    classDef ext fill:#f6f8fa,stroke:#d0d7de,stroke-dasharray:4 3
    class LLM,MU,CP ext
```

写作链路：

```mermaid
flowchart LR
    A["上传招标文件"] --> B["解析目录<br/>节点分类：技术 / 商务 / 资格"]
    B --> C["资信库 + 知识库检索<br/>确定性注入，缺失标 [待补充]"]
    C --> D["逐章流式写作<br/>字数预算 · 暂停续写 · 配图"]
    D --> E["在线编辑<br/>富文本 · Mermaid"]
    E --> F["导出<br/>DOCX（Pandoc）/ PDF（LibreOffice）"]
```

> 九个容器全部由 compose 编排，数据落在具名 volume，`docker compose down` 不会丢数据。
> 容器启动时 `entrypoint.sh` 自动完成「等 MySQL → collectstatic → makemigrations → migrate
> → 幂等种子数据 → uvicorn」。

## 核心能力

| 模块 | 说明 |
| --- | --- |
| **标书智能编写** | 解析招标文件目录，按节点分类（技术 / 商务 / 资格）逐章流式写作；支持暂停与续写、字数预算、Mermaid 图表、证照配图 |
| **资信库** | 企业基本信息、资质、业绩、财务、人员证书结构化台账；写作时确定性注入，查不到标 `[待补充]`，不编造 |
| **知识库** | 文档切块入 Milvus，向量 + 关键词混合检索 + BM25 重排，支持按 `file_type` 过滤招标书全文 |
| **个人图库** | 图片上传、OCR / 视觉模型打标、按语义检索，写作时按章节自动配图 |
| **模板与导出** | 商务标 / 技术标模板管理，正文 HTML 化，导出 DOCX（Pandoc）与 PDF（LibreOffice） |
| **付费与额度** | 手机号验证码登录、额度扣减与批次过期、支付宝当面付下单与回调对账 |
| **系统管理** | 用户 / 部门 / 角色 / 按钮权限、字典、附件、操作日志（基于 [django-vue3-admin](https://gitee.com/huge-dream/django-vue3-admin)） |

## 快速开始

环境要求：Docker >= 20.10、Docker Compose >= 2.0，建议 8 核 16G 以上（首次启动要下载
embedding 模型约 1.3 GB）。

```bash
git clone https://github.com/980468094/ruibiaoAI.git ruibiao
cd ruibiao
./deploy.sh docker
```

首次运行只生成配置并退出，按提示填写后重跑：

| 顺序 | 动作 | 需要填写 |
| --- | --- | --- |
| 第 1 次运行 | 生成 `.env` 后退出 | `MYSQL_ROOT_PASSWORD`（必填） |
| 第 2 次运行 | 生成 `backend/conf/config.ini` 后退出 | `[llm]` 的 `model_name` / `model_server` / `api_key`；`[mineru]` 的 `api_token` |
| 第 3 次运行 | 构建镜像 → 打不可变标签 → 启动 → 健康检查 | —— |

```bash
./deploy.sh docker        # 重复运行直到开始构建
```

启动完成后：

| 入口 | 地址 | 说明 |
| --- | --- | --- |
| 前端 | `http://<host>:8040` | 默认账号 `superadmin` / `admin123456`，**首次登录后请立即修改** |
| 后端接口 | `http://<host>:8041` | DRF 接口文档（drf-yasg） |

常用运维命令：

```bash
./deploy.sh status                   # 容器当前镜像 / 版本 / commit
./deploy.sh images                   # 列出本地 release
./deploy.sh rollback backend [tag]   # 回滚
docker compose logs -f backend       # 实时日志
docker compose down                  # 停止（数据在 volume 中，不会丢）
```

> 需要外部 RDS / 外部 GPU 向量化服务、或改用 bare 模式 + systemd 部署，见
> [docs/deployment.md](docs/deployment.md)。本地开发环境见 [docs/development.md](docs/development.md)。

## 项目结构

```text
backend/            Django 后端
├── dvadmin/        框架层：用户 / 权限 / 字典 / 日志（基于 django-vue3-admin）
├── credit_library/ 资信库：企业资质、业绩、财务、人员证书
├── knowledge_base/ 知识库：切块、入库、混合检索、BM25 重排
├── media_gallery/  个人图库：上传、打标、语义检索
├── billing/        付费与额度：订单、扣费、额度批次
└── zhibiao/        标书写作与导出：目录解析、逐章写作、模板、Word/PDF
web/               Vue 3 前端（Element Plus + FastCrud + Pinia）
deploy/            Nginx 与 systemd 示例
docs/              部署、开发与设计文档
```

模块职责、写作链路与检索管线的开发约定见 [AGENTS.md](AGENTS.md)。

## 技术栈

| 层 | 选型 |
| --- | --- |
| 后端 | Django 6 · DRF · SimpleJWT · Celery（**threads 池**）· Channels · Python 3.12 |
| 前端 | Vue 3 · TypeScript · Vite · Element Plus · FastCrud · Pinia · pnpm |
| 数据 | MySQL 8 · Redis 7 · Milvus 2.6（standalone）· Infinity embedding（bge-large-zh-v1.5，1024 维） |
| 外部服务 | 任意 OpenAI 兼容大模型 · MinerU 云解析（PDF）· 可选视觉模型 / 阿里云短信 / 支付宝当面付 |
| 部署 | Docker Compose all-in-one · `deploy.sh`（不可变标签、健康检查、回滚） |

## 已知限制

- **写作运行时依赖 GitHub Copilot CLI**：带工具的章节解析与改写由该 CLI 承载会话，镜像构建时从
  官方 npm 包自动安装，仓库不存放二进制。它是 GitHub 的专有软件，使用需遵守
  [其许可证](LICENSES/GitHub-Copilot-CLI-LICENSE.md)（不可修改，再分发有条件）。
  模型侧不受限制：`config.ini` 的 `[llm]` 填好 `model_server` / `model_name` / `api_key` 后，
  会话即以自定义 OpenAI 兼容 provider 运行，**无需 GitHub 账号或 Copilot 订阅**；
  仅在未配置 provider 时才会回落到需要 GitHub 认证的默认通道。
- **数据库迁移文件不入库**：容器启动时自动 `makemigrations && migrate`；bare 模式需手动执行，
  否则新增字段会导致硬故障。取舍与背景见 [AGENTS.md](AGENTS.md)。
- **PDF 解析依赖 MinerU 云 API**（[mineru.net](https://mineru.net)），需自备 token 并遵守其条款。
- **新环境知识库为空**：Milvus 集合在首次创建知识库时建立，历史文档需重新上传解析。
- **仓库不附带投标模板**：商务标 / 技术标的章节模板需在「模板管理」中自行上传。示例模板里的真实企业资质属于客户材料，不适合随仓库分发。
- **多 worker 会让"写作暂停"失效**：暂停注册表在进程内，因此默认 `UVICORN_WORKERS=1`。

## 参与贡献

欢迎提 Issue 与 PR。动手前请先读 [CONTRIBUTING.md](CONTRIBUTING.md)（分支模型、提交规范、
测试命令）与 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

发现安全漏洞请按 [SECURITY.md](SECURITY.md) 的方式**私下**报告，不要开公开 Issue。

> 仓库不会提交 `backend/conf/config.ini`、`.env`、`*.pem`、`*.key`。本地配置请从
> `backend/conf/config.example.ini` 与 `.env.example` 复制后填写。

## 许可证与商标

本项目以 [Apache License 2.0](LICENSE) 发布，第三方组件归属见 [NOTICE](NOTICE) 与
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。

「睿标AI」「Ruibiao AI」名称与 Logo 为维护者的商标或商业标识，Apache-2.0 **不授予商标许可**。
