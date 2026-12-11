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

# 清理 PyInstaller COLLECT 留下的同名散装目录，避免占用双倍磁盘空间
rm -rf "dist/链接解析下载器"
echo "构建并签名完成：$ROOT/$APP_BUNDLE"

if [ "${1:-}" = "--dmg" ] || [ "${MAKE_DMG:-0}" = "1" ]; then
  VER="$(.venv/bin/python -c 'from app import APP_VERSION; print(APP_VERSION)')"
  ARCH="$(uname -m)"
  DMG_PATH="$ROOT/dist/LinkDownloader-${VER}-macos-${ARCH}.dmg"
  ZIP_PATH="$ROOT/dist/LinkDownloader-${VER}-macos-${ARCH}.zip"
  STAGE="$(mktemp -d)"
  trap 'rm -rf "$STAGE"' EXIT
  cp -R "$APP_BUNDLE" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  rm -f "$DMG_PATH" "$ZIP_PATH"
  hdiutil create -volname "链接解析下载器 ${VER}" -srcfolder "$STAGE" -ov -format UDZO "$DMG_PATH"
  ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$ZIP_PATH"
  echo "已生成安装包："
  echo "  $DMG_PATH"
  echo "  $ZIP_PATH"
fi
