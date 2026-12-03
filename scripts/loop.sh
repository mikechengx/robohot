#!/bin/sh
# 方案 B：自有服务器常驻运行，每 INTERVAL 秒跑一轮
INTERVAL="${INTERVAL:-3600}"
mkdir -p data site/public
while true; do
  echo "[$(date -u +%FT%TZ)] robohot run"
  if python run.py all; then
    cp site/index.html site/public/index.html
    cp site/knowledge.html site/public/knowledge.html
    cp data/items.json site/public/items.json 2>/dev/null || true
  fi
  sleep "$INTERVAL"
done
