#!/bin/sh
# 修正目录属主，然后以 PUID/PGID 身份启动服务（只能单 worker：调度和任务队列都在进程内）
set -eu

DATA_DIR="${DATA_DIR:-/data}"
DOWNLOAD_DIR="${DOWNLOAD_DIR:-/downloads}"
PORT="${PORT:-5555}"
PUID="${PUID:-1000}"
PGID="${PGID:-1000}"

for v in "$PUID" "$PGID" "$PORT"; do
    case "$v" in
        ''|*[!0-9]*) echo "错误：PUID、PGID、PORT 必须是数字（当前 PUID=$PUID PGID=$PGID PORT=$PORT）" >&2; exit 1 ;;
    esac
done

RUN=""
if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DATA_DIR" "$DOWNLOAD_DIR/.tmp" 2>/dev/null || true  # 不可写时由下面的检查给出提示
    # /data 很小，递归修正；下载目录可能很大，只改顶层和临时目录
    chown -R "$PUID:$PGID" "$DATA_DIR" 2>/dev/null || echo "提示：无法修改 $DATA_DIR 的属主" >&2
    chown "$PUID:$PGID" "$DOWNLOAD_DIR" 2>/dev/null || echo "提示：无法修改 $DOWNLOAD_DIR 的属主" >&2
    chown -R "$PUID:$PGID" "$DOWNLOAD_DIR/.tmp" 2>/dev/null || true
    [ "$PUID" = "0" ] && echo "提示：PUID=0，服务将以 root 身份运行，建议改为 NAS 普通用户的 UID" >&2
    RUN="setpriv --reuid=$PUID --regid=$PGID --clear-groups"
    export HOME=/tmp
fi

for d in "$DATA_DIR" "$DOWNLOAD_DIR"; do
    if ! $RUN sh -c 'f="$1/.write-test-$$"; : > "$f" && rm -f "$f"' _ "$d" 2>/dev/null; then
        echo "错误：用户 $PUID:$PGID 无法写入 $d。请检查 NAS 上对应文件夹的权限，或把 PUID/PGID 改成该文件夹所有者的 ID。" >&2
        exit 1
    fi
done

if [ "$#" -gt 0 ]; then
    exec $RUN "$@"
fi
# shellcheck disable=SC2086
exec $RUN python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port "$PORT" \
    --workers 1 --no-server-header --timeout-graceful-shutdown 5
