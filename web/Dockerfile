# ============================================================
# 睿标AI 前端 Dockerfile（多阶段构建）
# ============================================================

# ===== 阶段1: 编译（Node 20 + pnpm） =====
FROM node:20-alpine AS builder

# 当前项目组件较多，Vite/Rollup 生产构建需要高于 Node 默认约 2GB 的堆上限。
ENV NODE_OPTIONS=--max-old-space-size=4096

# ---- apk 阿里云镜像（加速） ----
RUN sed -i 's/dl-cdn.alpinelinux.org/mirrors.aliyun.com/g' /etc/apk/repositories

# ---- npm 淘宝镜像（加速） ----
RUN npm config set registry https://registry.npmmirror.com

# pnpm
RUN npm install -g pnpm@9

WORKDIR /app

ARG VITE_BUILD_MODE=production

# 依赖
COPY package.json pnpm-lock.yaml .npmrc ./
RUN pnpm install --frozen-lockfile

# 源码 + 编译
COPY . .
RUN pnpm build --mode ${VITE_BUILD_MODE}

# ===== 阶段2: 运行（Python serve.py） =====
FROM python:3.12-slim

WORKDIR /app

# 复制构建产物 + 服务脚本
COPY --from=builder /app/dist ./dist
COPY serve.py .

EXPOSE 8040

# ---- 版本标签（deploy.sh 注入）----
# 只影响末尾元数据层，不会让上面的依赖层/代码层缓存失效。
ARG APP_VERSION=dev
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.title="ruibiao-ai-frontend" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}"

# BACKEND_URL 通过环境变量传入
CMD ["sh", "-c", "python serve.py 8040 dist ${BACKEND_URL:-http://127.0.0.1:8041}"]
