#!/bin/sh
# CD tự động cho bản demo: cứ HOMEMATCH_UPDATE_INTERVAL_SECONDS giây (mặc định 300) kéo image
# api/web mới nhất từ GHCR; container nào đang chạy image cũ thì tạo lại. Chạy trong service
# `updater` (profile autoupdate của infra/compose.yaml), nói chuyện với Docker qua socket.
# Chỉ cập nhật image: đổi compose.yaml hay compose.env thì vẫn phải `git pull` + `up -d` tay.
# HOMEMATCH_UPDATE_ONCE=1: kiểm tra một lần rồi thoát (CI dùng để thử service này).
set -u
cd /repo
C="docker compose -f infra/compose.yaml --env-file infra/compose.env"
INTERVAL="${HOMEMATCH_UPDATE_INTERVAL_SECONDS:-300}"
ONCE="${HOMEMATCH_UPDATE_ONCE:-0}"
log() { echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') auto-update: $*"; }

# 0 nếu có container api/web chạy image khác bản đang có trên máy (vừa kéo về).
stale() {
    for svc in api web; do
        cid=$($C ps -q "$svc" 2>/dev/null)
        if [ -z "$cid" ]; then
            log "không thấy container $svc đang chạy"
            [ "$ONCE" = 1 ] && exit 1
            return 0
        fi
        ref=$(docker inspect -f '{{.Config.Image}}' "$cid")
        running=$(docker inspect -f '{{.Image}}' "$cid")
        latest=$(docker image inspect -f '{{.Id}}' "$ref" 2>/dev/null)
        [ "$running" = "$latest" ] || return 0
    done
    return 1
}

log "bắt đầu, kiểm tra mỗi ${INTERVAL}s"
while :; do
    # Chờ trước lượt đầu: lúc `up -d` vừa chạy, api còn đang khởi động.
    [ "$ONCE" = 1 ] || sleep "$INTERVAL"
    $C pull --quiet --ignore-pull-failures api web >/dev/null 2>&1 || log "kéo image lỗi, thử lại lần sau"
    if stale; then
        log "có image mới, tạo lại api và web"
        if $C up -d --no-build --no-deps --wait api web; then
            log "đã chạy bản mới"
            docker image prune -f >/dev/null 2>&1
        else
            log "khởi động bản mới lỗi, xem: docker compose logs api"
        fi
    elif [ "$ONCE" = 1 ]; then
        log "api và web đang chạy image mới nhất"
    fi
    [ "$ONCE" = 1 ] && exit 0
done
