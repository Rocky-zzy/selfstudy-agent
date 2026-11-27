#!/bin/sh
# 每分钟看护：健康检查失败才重启；不做全局 pkill。由用户 crontab 调用。
set -u
cd "$(dirname "$0")/.." || exit 0
if [ -f .env ]; then
    set -a
    . ./.env
    set +a
fi
PORT="${MATH_PORT:-5055}"
mkdir -p logs

# 控制日志增长（日志只保留最近的量级；超过 1MB 直接截断）
for f in logs/access.log logs/error.log logs/gunicorn.out logs/watchdog.log; do
    if [ -f "$f" ] && [ "$(wc -c < "$f" 2>/dev/null || echo 0)" -gt 1048576 ]; then
        : > "$f"
    fi
done

date '+%F %T watchdog' >> logs/watchdog.log
if ! curl -fsS -m 5 "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    echo "$(date '+%F %T') health failed; restarting" >> logs/watchdog.log
    sh scripts/run_gunicorn.sh >> logs/watchdog.log 2>&1
fi
