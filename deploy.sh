#!/bin/bash
# 睿标AI 发布 / 部署脚本
#
# 发布（构建 + 打不可变标签 + 启动 + 健康检查 + 记录 release）:
#   ./deploy.sh docker             # 前后端都发（默认 all）
#   ./deploy.sh docker backend     # 只发后端（celery 用同一镜像随之重启）
#   ./deploy.sh docker frontend    # 只发前端
#
# 镜像管理:
#   ./deploy.sh images|list [backend|frontend]   # 列出本产品线的 release（默认全部）
#   ./deploy.sh status                      # 当前容器正在跑的 release
#
# 回滚（只动本地镜像，无可用的镜像仓库）:
#   ./deploy.sh rollback backend            # 回到上一个 release
#   ./deploy.sh rollback frontend <tag>     # 回到指定 release（tag 见 ./deploy.sh images）
#
# 手动模式（旧）:
#   ./deploy.sh bare
#
# 首次部署会自动生成 .env 与 backend/conf/config.ini（从模板），填完必填项后重跑即可。
#
# ---- 镜像命名 ----
#   默认: ruibiao-backend / ruibiao-frontend（可用环境变量 BACKEND_IMAGE /
#   FRONTEND_IMAGE 覆盖）。同一台机器上跑多套代码时必须用不同镜像名隔离：
#   共用同一个名字时，任一边 build 都会把 tag 挪走，另一边下次 up -d 会用错镜像重建。
#
# ---- 标签规则 ----
#   每次发布 = 一个不可变标签: <git短SHA>[-dirty]-<YYYYMMDD-HHMMSS>
#   同时更新（移动的）: latest，以及 git-<短SHA>（工作区干净时；脏工作区为 git-<短SHA>-dirty）
#   latest 只增不减，回滚不改动 latest —— 回滚是「让容器跑旧 tag」，不是「把 latest 挪回去」。
#
# 本地 release 记录: .release-history.tsv（已 gitignore），rollback 无参数时据此选上一个版本。

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

MODE="${1:-docker}"
SERVICE="${2:-all}"   # all | backend | frontend

# 镜像名（如需临时覆盖：BACKEND_IMAGE=xxx ./deploy.sh ...）
BACKEND_IMAGE="${BACKEND_IMAGE:-ruibiao-backend}"
FRONTEND_IMAGE="${FRONTEND_IMAGE:-ruibiao-frontend}"

# 容器名（与 docker-compose.yml 的 container_name 一致；zd-v2- 前缀用于同机并行部署）
BACKEND_CONTAINER="${BACKEND_CONTAINER:-zd-v2-backend}"
CELERY_CONTAINER="${CELERY_CONTAINER:-zd-v2-celery}"
FRONTEND_CONTAINER="${FRONTEND_CONTAINER:-zd-v2-frontend}"

HISTORY_FILE="$PROJECT_DIR/.release-history.tsv"

log()  { printf '%s\n' "$*"; }
die()  { printf '❌ %s\n' "$*" >&2; exit 1; }

dc() {
    if docker compose version >/dev/null 2>&1; then
        docker compose "$@"
    else
        docker-compose "$@"
    fi
}

check_docker() {
    command -v docker >/dev/null 2>&1 || die "Docker 未安装（CentOS: yum/dnf install -y docker && systemctl start docker）"
    docker info >/dev/null 2>&1 || die "无法连接 Docker daemon（需要 root 或 docker 组权限）"
    dc version >/dev/null 2>&1 || die "docker compose 未安装（docker compose version 失败）"
}

# ---- git 元信息 ----
git_short_sha() { git -C "$PROJECT_DIR" rev-parse --short HEAD 2>/dev/null || echo nogit; }
git_branch()    { git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown; }
git_state() {
    if [ -n "$(git -C "$PROJECT_DIR" status --porcelain 2>/dev/null)" ]; then
        echo dirty
    else
        echo clean
    fi
}

# ---- release 元信息（一次发布内前后端共用同一个版本号）----
init_release_meta() {
    SHA="$(git_short_sha)"
    BRANCH="$(git_branch)"
    STATE="$(git_state)"
    local suffix=""
    [ "$STATE" = "dirty" ] && suffix="-dirty"
    VERSION="${SHA}${suffix}-$(date +%Y%m%d-%H%M%S)"
    # 发布永远以 latest 为落点（再补不可变标签）；显式清掉外部残留的 IMAGE_TAG，
    # 否则 compose build 会把镜像打成 :<旧tag>，build_and_tag 找不到 :latest。
    export IMAGE_TAG=latest
    # 注入 compose 的 build.args（仅用于 Dockerfile 末尾 LABEL）
    export APP_VERSION="$VERSION"
    export GIT_SHA="$SHA"
}

image_of() {
    case "$1" in
        backend)  echo "$BACKEND_IMAGE" ;;
        frontend) echo "$FRONTEND_IMAGE" ;;
        *) die "未知服务: $1（可选 backend / frontend / all）" ;;
    esac
}

container_of() {
    case "$1" in
        backend)  echo "$BACKEND_CONTAINER" ;;
        frontend) echo "$FRONTEND_CONTAINER" ;;
        *) die "未知服务: $1（可选 backend / frontend）" ;;
    esac
}

# 构建 + 打标签 + 记录。构建不加 --no-cache：依赖层（apt/pip/pnpm）命中缓存时
# 代码变更重建只需 1~2 分钟；--no-cache 会全量重装依赖（实测 20 分钟以上）。
build_and_tag() {
    local svc="$1" image tag_sha image_id
    image="$(image_of "$svc")"

    echo "[build] $svc → $image:$VERSION"
    dc build "$svc"

    # compose build 已把镜像打成 $image:latest；在此基础上补不可变标签
    docker image inspect "$image:latest" >/dev/null 2>&1 \
        || die "构建后未找到 $image:latest（检查 docker-compose.yml 的 image 配置）"

    docker tag "$image:latest" "$image:$VERSION"
    if [ "$STATE" = "dirty" ]; then
        tag_sha="git-${SHA}-dirty"
    else
        tag_sha="git-${SHA}"
    fi
    docker tag "$image:latest" "$image:$tag_sha"
    image_id="$(docker inspect -f '{{.Id}}' "$image:$VERSION")"

    {
        printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
            "$(date -Iseconds)" "$svc" "$VERSION" "$image_id" "$SHA" "$BRANCH" "$STATE"
    } >> "$HISTORY_FILE"

    echo "[tag]   $image:$VERSION  (${image_id:0:19})"
}

up_services() {
    case "$1" in
        backend)  dc up -d backend celery ;;
        frontend) dc up -d frontend ;;
        all)      dc up -d ;;
    esac
}

# 等待容器就绪。mode=healthy：要求 healthcheck 变 healthy；mode=running：只要在运行。
# 有 healthcheck 的容器健康前 State.Status 仍是 running，所以 running 模式额外接受 healthy。
wait_container() {
    local name="$1" mode="$2" i state
    for i in $(seq 1 60); do
        state="$(docker inspect -f \
            '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
            "$name" 2>/dev/null || echo missing)"
        if [ "$mode" = "healthy" ]; then
            [ "$state" = "healthy" ] && return 0
            { [ "$state" = "unhealthy" ] || [ "$state" = "exited" ] || [ "$state" = "dead" ]; } && return 1
        else
            { [ "$state" = "running" ] || [ "$state" = "healthy" ]; } && return 0
            { [ "$state" = "exited" ] || [ "$state" = "dead" ]; } && return 1
        fi
        sleep 3
    done
    log "   ⏱ $name 在 180s 内未就绪（最后状态: $state）"
    return 1
}

verify_services() {
    local svc="$1" failed=0
    if [ "$svc" != "frontend" ]; then
        wait_container "$BACKEND_CONTAINER" healthy || failed=1
        wait_container "$CELERY_CONTAINER" running || failed=1
    fi
    if [ "$svc" != "backend" ]; then
        wait_container "$FRONTEND_CONTAINER" running || failed=1
    fi
    return "$failed"
}

# ---- 子命令：发布 ----
do_release() {
    local svc="$1"
    init_release_meta

    echo "========================================="
    echo "  睿标AI 发布"
    echo "  服务: $svc   版本: $VERSION"
    echo "  分支: $BRANCH   工作区: $STATE"
    echo "========================================="

    # 只构建、不启动，先确认镜像都打好了再动容器
    if [ "$svc" = "all" ] || [ "$svc" = "backend" ]; then
        build_and_tag backend
    fi
    if [ "$svc" = "all" ] || [ "$svc" = "frontend" ]; then
        build_and_tag frontend
    fi

    echo "[up]    启动 $svc ..."
    up_services "$svc"

    if ! verify_services "$svc"; then
        log ""
        log "❌ 发布后健康检查未通过，容器保持现状（未自动回滚）。"
        log "   查看日志: docker compose logs --tail=200 backend celery"
        log "   回滚上一个 release: ./deploy.sh rollback $svc"
        exit 1
    fi

    log ""
    echo "========================================="
    echo "  ✅ 发布完成：$VERSION"
    echo "  前端: http://$(hostname -I 2>/dev/null | awk '{print $1}'):${ZD_FRONTEND_PORT:-8040}"
    echo "  后端: http://$(hostname -I 2>/dev/null | awk '{print $1}'):${ZD_BACKEND_PORT:-8041}"
    echo "  默认账号: superadmin / admin123456（首次启动自动建库+种子数据）"
    echo ""
    echo "  回滚: ./deploy.sh rollback $svc"
    echo "  列表: ./deploy.sh images"
    echo "  状态: ./deploy.sh status"
    echo "========================================="
}

# ---- 子命令：列镜像 ----
do_images() {
    local filter="${1:-all}" svc image
    for svc in backend frontend; do
        [ "$filter" = "all" ] || [ "$filter" = "$svc" ] || continue
        image="$(image_of "$svc")"
        echo ""
        echo "== $image =="
        if [ -z "$(docker images -q "$image" 2>/dev/null)" ]; then
            echo "  （尚无镜像；运行 ./deploy.sh docker $svc 构建）"
            continue
        fi
        docker images "$image" \
            --format 'table {{.Tag}}\t{{.ID}}\t{{.CreatedAt}}\t{{.Size}}'
    done
    echo ""
    echo "说明：latest 永远指向本机最近一次构建；回滚请指定下面的不可变 tag。"
    if [ -f "$HISTORY_FILE" ]; then
        echo "最近 5 次发布记录（$HISTORY_FILE）："
        tail -n 5 "$HISTORY_FILE" | awk -F'\t' \
            '{printf "  %s  %-8s %-32s %s %s\n", $1, $2, $3, $5, ($7=="dirty"?"(工作区脏)":"")}'
    fi
}

# ---- 子命令：当前状态 ----
do_status() {
    local svc container image_repo running_image
    for svc in backend frontend; do
        container="$(container_of "$svc")"
        image_repo="$(image_of "$svc")"
        echo ""
        echo "== $svc ($container) =="
        if ! docker inspect "$container" >/dev/null 2>&1; then
            echo "  未运行"
            continue
        fi
        running_image="$(docker inspect -f '{{.Config.Image}}' "$container")"
        docker inspect -f \
            '  容器: {{.Name}}  状态: {{.State.Status}}  健康: {{if .State.Health}}{{.State.Health.Status}}{{else}}—{{end}}
  镜像: {{.Config.Image}}
  版本标签: {{index .Config.Labels "org.opencontainers.image.version"}}
  提交: {{index .Config.Labels "org.opencontainers.image.revision"}}
  启动于: {{.State.StartedAt}}' "$container" 2>/dev/null \
            || log "  读取容器信息失败"
        # 改名迁移期提示：容器实际镜像不属于本产品线前缀时，需要重建
        case "$running_image" in
            "$image_repo":*) ;;
            *) log "  ⚠️ 容器实际镜像 $running_image 不属于 $image_repo（需要 ./deploy.sh docker $svc 重建）" ;;
        esac
    done
}

# ---- 子命令：回滚 ----
do_rollback() {
    local svc="$1" tag="${2:-}" image container services current current_id
    case "$svc" in
        backend)  image="$BACKEND_IMAGE";  container="$BACKEND_CONTAINER";  services="backend celery" ;;
        frontend) image="$FRONTEND_IMAGE"; container="$FRONTEND_CONTAINER"; services="frontend" ;;
        *) die "rollback 只支持 backend | frontend" ;;
    esac

    current="$(docker inspect -f '{{.Config.Image}}' "$container" 2>/dev/null || true)"
    current="${current##*:}"
    # 按镜像 ID 判断「当前在跑的是哪个 release」：正常发布后容器记录的是 :latest，
    # 而 latest 恰好等于最新 release，只比 tag 会把「同一个镜像」当成上一个版本。
    current_id="$(docker inspect -f '{{.Image}}' "$container" 2>/dev/null || true)"
    current_id="${current_id#sha256:}"
    current_id="${current_id:0:12}"

    if [ -z "$tag" ]; then
        # 无参数：按镜像创建时间取上一个 release（排除 latest / git-* / 当前镜像）
        tag="$(docker images --filter "reference=${image}" \
                --format '{{.CreatedAt}}\t{{.Tag}}\t{{.ID}}' \
            | sort -t "$(printf '\t')" -r \
            | awk -F'\t' -v cid="$current_id" \
                '$2 != "latest" && $2 !~ /^git-/ && $3 != cid {print $2; exit}')"
    fi

    [ -n "$tag" ] || die "找不到可回滚的 release（$image）；用 ./deploy.sh images 查看现有 tag"
    docker image inspect "$image:$tag" >/dev/null 2>&1 \
        || die "镜像不存在: $image:$tag（用 ./deploy.sh images 查看现有 tag）"

    echo "========================================="
    echo "  回滚 $svc"
    echo "  当前: ${current:-未知}  →  目标: $tag"
    echo "  ⚠️ latest 不会改动；之后的 ./deploy.sh docker 仍会发最新构建"
    echo "========================================="

    IMAGE_TAG="$tag" dc up -d $services

    if wait_container "$container" running; then
        echo "✅ 已回滚到 $image:$tag"
    else
        die "回滚后容器未运行，查看: docker compose logs --tail=200 $container"
    fi
}

# ============================================================================

case "$MODE" in
docker)
    check_docker

    # ===== 首次部署初始化：生成 .env / config.ini =====
    if [ ! -f .env ]; then
        echo "[init] 未发现 .env，从模板生成..."
        cp .env.example .env
        # 顺手写入一个随机 Redis 密码，避免所有部署共用同一个默认值
        if command -v openssl >/dev/null 2>&1; then
            REDIS_PASS="$(openssl rand -hex 16)"
            sed -i "s|^# REDIS_PASSWORD=.*|REDIS_PASSWORD=${REDIS_PASS}|" .env
            echo "[init] 已生成随机 REDIS_PASSWORD（可在 .env 中查看修改）"
        fi
        echo ""
        echo "========================================================="
        echo "  首次部署：已生成 .env，请完成以下配置后重新运行 ./deploy.sh"
        echo ""
        echo "  1. 编辑 .env：填写 MYSQL_ROOT_PASSWORD（MySQL root 密码，必填）"
        echo "     REDIS_PASSWORD 已自动生成随机值，一般无需修改"
        echo "  2. 编辑 backend/conf/config.ini（若不存在会自动从模板生成）："
        echo "     [llm]    model_name / model_server / api_key   ← 主写作模型"
        echo "     [mineru] api_token                             ← MinerU 云 API token"
        echo "     其余段落（database/redis/milvus/embedding）留空即可，"
        echo "     Docker 部署由 compose 环境变量自动注入。"
        echo "========================================================="
        exit 1
    fi

    if [ ! -f backend/conf/config.ini ]; then
        echo "[init] 未发现 backend/conf/config.ini，从模板生成..."
        cp backend/conf/config.example.ini backend/conf/config.ini
        echo "[init] 已生成 backend/conf/config.ini，请检查其中的 [llm] api_key 与 [mineru] api_token 后重跑 ./deploy.sh"
        exit 1
    fi

    case "$SERVICE" in
        all|backend|frontend) do_release "$SERVICE" ;;
        *) die "未知服务: $SERVICE（可选 backend / frontend / all）" ;;
    esac
    ;;

images|list)
    check_docker
    do_images "$SERVICE"
    ;;

status)
    check_docker
    do_status
    ;;

rollback)
    check_docker
    [ "$SERVICE" = "all" ] && die "rollback 只支持 backend | frontend，不支持 all"
    do_rollback "$SERVICE" "${3:-}"
    ;;

bare)
    # ===== 手动部署（systemd） =====
    echo "[1/2] 安装 systemd 服务..."
    cp "$PROJECT_DIR/deploy/zd-backend.service" /etc/systemd/system/
    cp "$PROJECT_DIR/deploy/zd-frontend.service" /etc/systemd/system/
    systemctl daemon-reload

    echo "[2/2] 启动服务..."
    systemctl restart zd-backend
    systemctl enable zd-backend
    systemctl restart zd-frontend
    systemctl enable zd-frontend

    echo ""
    echo "========================================="
    echo "  手动部署完成！"
    echo "  管理: systemctl status zd-backend zd-frontend"
    echo "========================================="
    ;;

*)
    sed -n '2,32p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
