#!/bin/sh
# 每 5 分钟看一眼服务还在不在，不在就拉起来（替代 systemd，不需要 sudo）
cd "$(dirname "$0")/.." || exit 0
PORT="${MATH_PORT:-5055}"
if ! ss -tln 2>/dev/null | grep -q ":$PORT "; then
  sh scripts/run_server.sh >/dev/null 2>&1
fi
