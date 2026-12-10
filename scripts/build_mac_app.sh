#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

./scripts/build_pan_engine.sh

if [ ! -f "app/icon.icns" ] || [ ! -f "app/icon.png" ]; then
  echo "缺少 app/icon.icns 或 app/icon.png"
  exit 1
fi

echo "正在通过 PyInstaller 构建 macOS .app..."
.venv/bin/python -m PyInstaller build_mac.spec --noconfirm

APP_BUNDLE="dist/链接解析下载器.app"
if [ ! -d "$APP_BUNDLE" ]; then
  echo "构建失败：未找到 $APP_BUNDLE"
  exit 1
fi

echo "正在执行本地 ad-hoc 签名..."
codesign --force --deep --sign - "$APP_BUNDLE"
codesign --verify --deep --strict "$APP_BUNDLE"
echo "构建并签名完成：$ROOT/$APP_BUNDLE"
