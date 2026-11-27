#!/bin/sh
# 在服务器上启动/重启平台：sh scripts/run_server.sh
cd "$(dirname "$0")/.." || exit 1
# 读 .env（有的话）：key、MATH_SECRET、时区都从这里来。
# 不 source 的话，MATH_SECRET 会退回默认值 "dev"，会话密钥等于公开。
if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi
PORT="${MATH_PORT:-5055}"
if [ -f app.pid ]; then
  kill "$(cat app.pid)" 2>/dev/null
  sleep 1
fi
MATH_HOST="${MATH_HOST:-0.0.0.0}" MATH_PORT="$PORT" nohup python3 platform/app.py > app.log 2>&1 < /dev/null &
echo $! > app.pid
sleep 3
if ss -tln 2>/dev/null | grep -q ":$PORT "; then
  echo "listening on 0.0.0.0:$PORT (pid $(cat app.pid))"
else
  echo "NOT listening — 看 app.log"; tail -5 app.log
fi
