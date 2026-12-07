# 睿标AI 前端

睿标AI（Ruibiao AI）投标文件写作平台的前端工程，基于 Vue 3 + TypeScript + Vite + Element Plus + Pinia。

## 本地开发

```bash
pnpm install --registry=https://registry.npmmirror.com
pnpm dev          # http://localhost:8080
```

## 构建

```bash
pnpm build        # 生产构建
pnpm build:local  # 预发布构建
```

## 目录

- `src/views/` — 页面（system / credit / knowledge / media / zhibiao 等）
- `src/api/` — 接口封装
- `src/stores/` — Pinia 状态
- `src/router/` — 路由与登录守卫（业务菜单在 `router/businessRoutes.ts` 静态维护）
- `src/components/` — 通用组件

## 第三方组件

本项目使用了若干开源组件，其版权与许可证声明见仓库根目录 `THIRD_PARTY_LICENSES.md` 与 `NOTICE`。
