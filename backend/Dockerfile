# ============================================================
# 睿标AI 后端 Dockerfile
# 基于 Python 3.12，uvicorn ASGI 服务
# ============================================================

FROM python:3.12-slim

# ---- apt 阿里云镜像（加速） ----
RUN sed -i 's/deb.debian.org/mirrors.aliyun.com/g' /etc/apt/sources.list.d/debian.sources

# 系统依赖
# - mysqlclient 编译: gcc default-libmysqlclient-dev pkg-config
# - opencv (cv2): libgl1 libglib2.0 libxcb1 libx11-6 libxrender1
# - pdf/mineru: libxext6 libsm6 libice6
# 注意: Debian Trixie 中 libgl1-mesa-glx → libgl1
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    default-libmysqlclient-dev \
    pkg-config \
    libgl1 \
    libglib2.0-0 \
    libxcb1 \
    libx11-6 \
    libxrender1 \
    libxext6 \
    libsm6 \
    libice6 \
    pandoc \
    libreoffice-writer \
    fonts-noto-cjk \
    fonts-liberation \
    nodejs \
    npm \
    chromium \
    && rm -rf /var/lib/apt/lists/*

# ---- Mermaid 图表渲染（mermaid-cli，用系统 Chromium 离线渲染）----
# 跳过 puppeteer 自带 Chromium 下载，改用上面 apt 安装的 chromium
# ⚠️ 版本必须固定：npm 的 latest 会漂移，该层哈希一变，其后的 torch 大层会被连锁失效重装。
ENV PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=true \
    PUPPETEER_SKIP_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium
RUN npm install -g @mermaid-js/mermaid-cli@11.17.0 --registry=https://registry.npmmirror.com

WORKDIR /app

# ---- pip 阿里云镜像（加速） ----
RUN pip config set global.index-url https://mirrors.aliyun.com/pypi/simple/

# ---- PyTorch CPU 版本（mineru 依赖） ----
# 用国内 pytorch-wheels 镜像：服务器直连 download.pytorch.org 会长时间挂死
# （实测 pip 进程 50+ 分钟无进展，仅消耗几秒 CPU）。实测过：SJTU 可用，
# 阿里云/清华的 pytorch-wheels 索引 pip 解析不到（No matching distribution）。
RUN pip install --no-cache-dir torch torchvision --index-url https://mirror.sjtu.edu.cn/pytorch-wheels/cpu

# ---- Python 依赖（uv sync 按 uv.lock 锁定版本安装）----
# ⚠️ 必须用 uv.lock 而非 requirements.txt：后者是松弛的 >= 约束（requirements.txt 是给
# conda/pip 用户的导出快照），pip 会装到最新版，实测漂移出 4 个依赖冲突
# （mcp 2.3.0 vs langchain-mcp-adapters 要求 mcp<2 导致 external_mcp 启动失败等）。
# uv.lock 是权威锁文件，保证任何时间构建的依赖集一致。
COPY pyproject.toml uv.lock ./
# --frozen：严格按 lock 安装，不校验/不更新 lock（lock 与 pyproject 由开发环境维护）；
# --no-dev：不装开发依赖。UV_DEFAULT_INDEX 覆盖 pyproject 里的 pypi.org 指向阿里云镜像；
# torch 已在上方单独装好，--no-install-project 跳过项目本身（代码在下方 COPY）。
# UV_PROJECT_ENVIRONMENT=/usr/local：装进系统 Python（而非默认 .venv），
# 后续所有层与运行期直接用 python/uvicorn，无需 PATH 处理。
RUN pip install --no-cache-dir uv \
    && UV_PROJECT_ENVIRONMENT=/usr/local UV_DEFAULT_INDEX="https://mirrors.aliyun.com/pypi/simple/" uv sync --frozen --no-dev --no-install-project \
    && pip uninstall -y uv

# ---- GitHub Copilot CLI（构建期从官方 npm 包安装，仓库不内置二进制）----
# 该 CLI 是 GitHub 的专有软件，使用需自备 GitHub Copilot 订阅，许可证见
# LICENSES/GitHub-Copilot-CLI-LICENSE.md。仓库不再存放预编译二进制（170MB，超过
# GitHub 单文件 100MB 上限），改为构建期按钉死版本安装。
# 版本必须钉死：latest 会漂移，该层哈希一变，其后 torch 大层缓存全部失效。
ARG COPILOT_CLI_VERSION=1.0.79
ENV COPILOT_CLI_PATH=/usr/local/bin/copilot
ENV COPILOT_NPM_REGISTRY_URL=https://registry.npmmirror.com
# ---- FFI 运行时库（inprocess 模式必需）----
# github-copilot-sdk 的 CopilotClient 在 inprocess 模式下需要 libcopilot_runtime.so，
# wheel 不带该库；缺失时 SDK 会去 GitHub Releases 下载，服务器连不上 GitHub 时
# CopilotLoop 启动超时。官方 npm 包内的 prebuilds/linux-x64/runtime.node 即该库，
# 优先本地复制；复制不到再回退 ensure_runtime_library()。两者都失败只影响 Copilot
# 相关写作功能，不影响服务启动。
# inprocess 模式替代 stdio 子进程模式，避免 Linux 管道全缓冲导致 SSE chunk 延迟。
RUN bash -c 'set -e; \
  npm install -g "@github/copilot@${COPILOT_CLI_VERSION}" --registry=https://registry.npmmirror.com; \
  command -v copilot >/dev/null || { echo "[copilot] npm 包未提供 copilot 可执行文件"; exit 1; }; \
  [ "$(command -v copilot)" = "/usr/local/bin/copilot" ] || ln -sf "$(command -v copilot)" /usr/local/bin/copilot; \
  PKG="$(npm root -g)/@github/copilot"; \
  RUNTIME="$(find "$PKG" -path "*linux-x64*" -name "runtime.node" -print -quit 2>/dev/null || true)"; \
  if [ -n "$RUNTIME" ]; then cp "$RUNTIME" /usr/local/bin/libcopilot_runtime.so; fi; \
  CLI_VERSION=$(timeout 30 /usr/local/bin/copilot --version 2>/dev/null | grep -oE "[0-9]+\.[0-9]+\.[0-9]+" | head -1) || true; \
  if [ ! -f /usr/local/bin/libcopilot_runtime.so ] && [ -n "$CLI_VERSION" ]; then \
    timeout 180 env CLI_VERSION="$CLI_VERSION" python -c "import os,sys,copilot._cli_download; v=os.environ[\"CLI_VERSION\"]; sys.exit(0 if copilot._cli_download.ensure_runtime_library(\"/usr/local/bin/copilot\", v) else 1)" || echo "[copilot] FFI 运行时获取失败，跳过（不影响主服务）"; \
  fi'
ENV COPILOT_SDK_DEFAULT_CONNECTION=inprocess

# ---- 预下载 bge-large-zh-v1.5 tokenizer（知识库文档解析切分用）----
# 运行期 conf/env.py 默认 HF_HUB_OFFLINE=1 不能联网，tokenizer 必须预置进镜像。
# 构建期用 hf-mirror 加速；只下 tokenizer 相关小文件（~2MB），不下模型权重（embedding 走外部服务）。
# HF_HOME 必须在下载 RUN 之前设置，否则文件落到 /root/.cache 而运行期找不到；
# 指向 /opt/hf_cache（/app 外），避免被下方 COPY . . 覆盖。
# 放在 torch/requirements 大层之后、代码 COPY 之前：tokenizer 文件变化不连锁重装依赖。
# ⚠️ huggingface_hub 不能卸载：mineru（models_download_utils）运行期依赖它。
ENV HF_HOME=/opt/hf_cache
RUN HF_ENDPOINT=https://hf-mirror.com python -c "from huggingface_hub import hf_hub_download; files=['config.json','tokenizer.json','tokenizer_config.json','vocab.txt','special_tokens_map.json']; [hf_hub_download('BAAI/bge-large-zh-v1.5', f) for f in files]"

# ---- 应用代码 ----
# Copilot CLI 与 FFI 运行时已在上一节装到 /usr/local/bin（COPILOT_CLI_PATH 指向），
# 运行时代码用 PyPI 的 copilot SDK（from copilot import ...），不引用仓库内文件。
COPY . .

RUN chmod +x /app/entrypoint.sh

# 静态文件收集（构建期无 DB 也能跑；entrypoint 启动时还会再跑一次，覆盖新代码变更）
RUN python manage.py collectstatic --noinput || true

EXPOSE 8041

# ---- 版本标签（deploy.sh 注入）----
# 只影响末尾元数据层，不会让上面的依赖层/代码层缓存失效。
ARG APP_VERSION=dev
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.title="ruibiao-ai-backend" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}"

# 启动：entrypoint.sh 自动完成 等待MySQL → collectstatic → makemigrations → migrate
# → init → 模板迁移，最后 exec uvicorn（见 entrypoint.sh）。
# 用 ASGI 而非 runserver：写作 SSE 视图是 async def + async generator
# （zhibiao/views/write_full_content.py 等），ASGI 下单个进程即可并发承载多条长连接。
#
# UVICORN_WORKERS 默认 1：写正文的暂停注册表 zhibiao/views/write_pause.py 是进程内
# _PAUSE_EVENTS，多 worker 时「暂停」请求可能落到与 SSE 流不同的进程上而静默失效。
# 需要更高并发再调大（可通过 docker-compose environment 覆盖）。
ENV UVICORN_WORKERS=1
CMD ["/app/entrypoint.sh"]

