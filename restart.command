#!/bin/zsh
# 重启 Pi Swimlane Lite 服务（杀掉旧进程后重新启动）
set -eu
cd "${0:A:h}"

pkill -f "uvicorn app.server:app" 2>/dev/null || true
sleep 1
echo "已停止旧服务，正在启动…"
exec ./start.command
