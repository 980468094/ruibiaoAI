# 睿标AI 后端

Django 后端服务。完整部署与开发说明在仓库根目录文档中：

- [README.md](../README.md) — 项目简介与 Docker 一键部署
- [docs/deployment.md](../docs/deployment.md) — 部署、外部服务切换、bare 模式、Nginx
- [docs/development.md](../docs/development.md) — 本地开发、测试、代码约定
- [AGENTS.md](../AGENTS.md) — 架构与领域约定（写作链路、检索管线、密码口径）

## 目录

```
application/     settings / urls / celery
dvadmin/         框架核心：用户、部门、角色、按钮权限、字典、附件、操作日志
credit_library/  资信库：企业基本信息、资质、业绩、财务、人员证书
knowledge_base/  知识库：文档解析切块 + Milvus 向量检索 + BM25 重排
media_gallery/   个人图库：上传、打标、语义检索
billing/         付费与额度：短信登录、支付宝当面付、扣次
zhibiao/         标书：目录解析、逐章写作、模板、导出
conf/            配置加载器与配置模板（config.ini 不入库）
```

## 最短启动

```bash
cp conf/config.example.ini conf/config.ini   # 填 [llm] 与 [mineru]
python manage.py makemigrations && python manage.py migrate
python manage.py init
python manage.py runserver 0.0.0.0:8041
```

迁移文件不入库：`start.sh` 不会自动迁移，bare 模式必须手动执行 `migrate`。
