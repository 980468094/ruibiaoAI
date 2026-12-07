# 贡献指南

感谢愿意一起改进睿标AI。本文说明开发流程与合并要求，架构与领域约定见
[AGENTS.md](AGENTS.md)。

## 开始之前

- 提交 Issue 前先搜索是否已有同类问题。
- 较大的改动（新模块、数据模型、写作/检索链路调整）请先开 Issue 说明方案，避免做完才发现方向不一致。
- 安全漏洞不要开公开 Issue，见 [SECURITY.md](SECURITY.md)。

## 开发流程

1. Fork 仓库，从 `main` 切出分支：`feat/xxx`、`fix/xxx`、`docs/xxx`。
2. 本地开发环境按 [docs/development.md](docs/development.md) 搭好。
3. 改动尽量小且聚焦，一个 PR 只做一件事。
4. 提交前跑：

   ```bash
   cd backend && python manage.py check && python manage.py test zhibiao knowledge_base
   cd web && pnpm build
   ```

5. 提 PR 时填写模板：改了什么、为什么、怎么验证、影响面。

## 代码要求

- **风格与周边一致**：中文注释、现有分层（`views/` → `services/` → `copilot_tools/`）、
  现有命名习惯。不要顺手重排无关代码。
- **不提交密钥**：`backend/conf/config.ini`、`.env`、`*.pem`、`*.key` 一律不入库。
  新增配置项写进 `conf/config.example.ini`，值留空。
- **迁移文件不入库**：仓库策略是容器启动时 `makemigrations && migrate`。改模型时本地生成并
  验证，然后只提交模型代码。
- **幂等初始化**：`manage.py init` 与 `entrypoint.sh` 会在每次部署时执行，相关命令必须可重复执行。
- **硬事实不允许 LLM 编造**：资信类字段（注册资本、资质、业绩、人员证书）只能走
  `copilot_tools/*_tools.py` 的确定性查询，查不到返回 `[待补充]`。
- **前端菜单**：新增页面在 `web/src/router/businessRoutes.ts` 加路由，不再配后端菜单。

## 提交信息

推荐 Conventional Commits 风格，便于生成变更日志：

```
feat(知识库): 支持按 file_type 过滤招标书全文
fix(写作): 修复暂停后流式连接未释放
docs(部署): 补充外部 Milvus 的配置示例
```

作用域可用模块名（`写作`/`资信`/`知识库`/`图库`/`付费`/`前端`/`部署`）。

## 许可

本项目以 [Apache License 2.0](LICENSE) 发布。你提交的贡献将按同一许可证授权（inbound = outbound），
提交 PR 即表示你确认有权这么做，并同意遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

商标使用限制见 [NOTICE](NOTICE)：可以自由使用代码，但不得以「睿标AI」名义宣传或暗示官方背书。
