#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/pan"

mkdir -p bin
echo "正在编译 pan-engine (darwin/$(uname -m))..."
CGO_ENABLED=0 go build -tags nowebtorrent,purego_utp -trimpath -ldflags="-s -w" -o bin/pan-engine ./cmd/pan-engine
chmod +x bin/pan-engine
echo "编译完成：$ROOT/pan/bin/pan-engine"
