## 改了什么

<!-- 一句话说明本 PR 的目的；关联 Issue 用 #123 -->

## 为什么

<!-- 解决什么问题；如有取舍，说明为什么选这个方案 -->

## 怎么验证

<!-- 复现步骤 / 测试命令 / 截图 -->

- [ ] `cd backend && python manage.py check`
- [ ] `cd backend && python manage.py test zhibiao knowledge_base`（如相关）
- [ ] `cd web && pnpm build`（如改前端）

## 影响面

- [ ] 数据库模型变更（已本地 `makemigrations` + `migrate` 验证，迁移文件未提交）
- [ ] 写作链路 / 检索管线
- [ ] 前端路由或菜单（`web/src/router/businessRoutes.ts`）
- [ ] 配置项变更（已同步 `backend/conf/config.example.ini`，不含真实值）
- [ ] 部署脚本 / docker-compose

## 自查

- [ ] 未提交 `backend/conf/config.ini`、`.env`、`*.pem`、`*.key` 或任何密钥
- [ ] 改动保持与周边代码风格一致，未顺手重排无关代码
- [ ] 新增/修改的行为有对应测试或已在说明中写清手工验证方式
