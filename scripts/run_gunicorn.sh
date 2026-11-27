#!/bin/sh
# 启动/重启本项目 gunicorn。只处理 app.pid 中且命令行匹配的进程，不做全局 pkill。
# 用法：sh scripts/run_gunicorn.sh
set -u
cd "$(dirname "$0")/.." || exit 1
if [ -f .env ]; then
    set -a
    . ./.env
    set +a
fi
PORT="${MATH_PORT:-5055}"
PIDFILE="app.pid"
mkdir -p logs

# 单文件日志超过 50MB 时在重启前截断，避免无限增长
for f in logs/access.log logs/error.log logs/gunicorn.out; do
    if [ -f "$f" ] && [ "$(wc -c < "$f" 2>/dev/null || echo 0)" -gt 52428800 ]; then
        : > "$f"
    fi
done

if [ -f "$PIDFILE" ]; then
    PID="$(cat "$PIDFILE" 2>/dev/null || true)"
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
        CMD="$(tr '\0' ' ' < "/proc/$PID/cmdline" 2>/dev/null || true)"
        case "$CMD" in
            *gunicorn*wsgi:app*)
                kill "$PID" 2>/dev/null || true
                i=0
                while kill -0 "$PID" 2>/dev/null && [ "$i" -lt 15 ]; do
                    sleep 1
                    i=$((i + 1))
                done
                ;;
            *)
                echo "refuse: app.pid $PID is not our gunicorn" >&2
                exit 1
                ;;
        esac
    fi
fi

MATH_HOST="${MATH_HOST:-0.0.0.0}" MATH_PORT="$PORT" nohup .venv/bin/gunicorn \
    -w 2 -k gthread --threads 16 --preload \
    -b "0.0.0.0:$PORT" --timeout 120 \
    --pid "$PIDFILE" \
    --access-logfile logs/access.log \
    --error-logfile logs/error.log \
    wsgi:app >> logs/gunicorn.out 2>&1 < /dev/null &
echo $! > "$PIDFILE"

sleep 3
if curl -fsS -m 5 "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    echo "listening on 0.0.0.0:$PORT (pid $(cat "$PIDFILE"))"
else
    echo "NOT healthy — see logs/error.log / logs/gunicorn.out" >&2
    tail -20 logs/error.log 2>/dev/null
    exit 1
fi
