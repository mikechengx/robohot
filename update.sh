#!/usr/bin/env bash
# 一键更新：抓最新新闻 → 分类、翻译、配图 → 生成网页 → 在浏览器打开。
# 用法：./update.sh          （约 3–5 分钟）
#      ./update.sh --no-open （只更新，不打开浏览器）
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  echo "首次运行：安装依赖…"
  if command -v uv >/dev/null; then
    uv venv -q .venv && uv pip install -q -p .venv -r requirements.txt
  else
    python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
  fi
fi

.venv/bin/python -W ignore run.py all

if [ "${1:-}" != "--no-open" ]; then
  xdg-open site/index.html >/dev/null 2>&1 || echo "请用浏览器打开：$(pwd)/site/index.html"
fi
