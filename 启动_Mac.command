#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ ! -x "pan/bin/pan-engine" ]; then
  echo "未检测到 pan/bin/pan-engine，正在编译网盘下载引擎..."
  ./scripts/build_pan_engine.sh
fi

exec .venv/bin/python main.py "$@"
