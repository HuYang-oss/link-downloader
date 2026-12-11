# 链接解析下载器（macOS 移植版）

> **声明与致谢**：本仓库基于原作者 **MoyerZhang-Claude** 的开源项目 [MoyerZhang-Claude/link-downloader](https://github.com/MoyerZhang-Claude/link-downloader)（`v2.7.0`，GPL-3.0）Fork 并移植适配为 **macOS（Apple Silicon `arm64`）** 原生可用版本。原项目的架构设计、界面交互、视频/图文/网盘/Telegram/BT 下载引擎几乎全部归功于原作者及 Claude，本项目仅在此基础上完成了 macOS 平台层适配与打包构建。

## 保留功能

- 视频解析与多清晰度/音频下载（抖音、快手、B站、YouTube、X、TikTok、小红书等，支持 B站 UP 主页/收藏夹、弹幕烧录、字幕与封面）
- 图文帖批量原图与实况视频下载
- 网盘分享（百度网盘、夸克网盘、123云盘、Mega）、Telegram 频道与 BT 磁力/种子下载（Go `pan-engine` 原生编译为 `darwin/arm64`）
- 网页资源嗅探与网站独立登录（基于本地 Chrome / Edge / Brave / Chromium / Vivaldi 浏览器 CDP 协议）
- Google Drive 备份与废纸篓清理

## macOS 核心适配点

- **系统凭据加密**：以 macOS 系统钥匙串（服务名 `com.linkdownloader.mac.masterkey`）+ AES-256-GCM 替换 Windows DPAPI，本地凭据以 `0600` 权限落盘，并向 `pan-engine` 注入 `PAN_ENGINE_KEY`。
- **系统受信任根证书**：启动时合并基础 CA 与本机钥匙串受信任根证书（`macos-ca-bundle.pem`），同时透传给 OpenSSL、`requests`、`yt-dlp` 与 `curl_cffi`。
- **界面与原生交互**：保留 macOS 原生系统标题栏与交通灯按钮、默认使用 `PingFang SC` 字体、接入 `open`/`open -R`（Finder 定位）、`/usr/bin/trash` 移至废纸篓、`afplay` 提示音以及点击 Dock 图标从托盘恢复窗口。
- **进程与单实例管理**：使用 `fcntl.flock` + `/tmp` 短路径 Unix 域套接字实现单实例锁与唤醒；使用 `Popen` 跟踪与 `atexit` 回收受管子进程（`ffmpeg` / `pan-engine` / 无头浏览器）。
- **Finder PATH 补全与 Deno 支持**：从 Finder 启动 `.app` 时自动补充 `/opt/homebrew/bin`、`/usr/local/bin` 到 `PATH`，并支持按需下载校验 `deno-aarch64-apple-darwin.zip`。

## 从零搭建与运行

### 环境准备

```bash
# 1. 安装 Homebrew 依赖（Go 1.27+ 与 FFmpeg）
brew install go ffmpeg

# 2. 克隆本仓库（macos-port 分支）
git clone https://github.com/HuYang-oss/link-downloader.git
cd link-downloader

# 3. 使用 uv 创建 Python 3.13 虚拟环境并安装依赖（推荐加 --seed 安装 pip；不加时软件更新内核也会自动回退 uv pip）
uv venv --python 3.13 --seed .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

### 构建并运行

#### 方式一：构建独立 `.app` 应用包（推荐）

```bash
./scripts/build_mac_app.sh
```

脚本会编译 `pan/bin/pan-engine`（`darwin/arm64`）、通过 PyInstaller 构建 `dist/链接解析下载器.app` 并执行本地 ad-hoc 签名。构建完成后可直接双击运行，或将其拖入 `/Applications`（应用程序目录）。

#### 方式二：源码一键启动

双击根目录下的 `启动_Mac.command`，或在终端运行：

```bash
./启动_Mac.command
```

## 目录与系统说明

- **数据目录**：`~/Library/Application Support/LinkDownloader`（可通过环境变量 `LINK_DOWNLOADER_DATA_DIR` 覆盖）
- **默认下载目录**：`~/Downloads/链接解析下载器`
- **Telegram 内置 API 凭据**：遵循上游开源安全约定，仓库默认不含 `pan/internal/provider/telegram/builtin/api.txt`。源码编译版使用 Telegram 功能时，可在 Telegram 登录窗口直接填写自己的 `api_id` / `api_hash`（前往 `my.telegram.org` 申请），或将凭据写入 `pan/internal/provider/telegram/builtin/api.txt` 后重新运行 `./scripts/build_mac_app.sh`。
- **系统级全局快捷键**：macOS 版已通过原生 Carbon `RegisterEventHotKey` 支持系统级全局热键（免去辅助功能权限配置，默认 `Ctrl+Alt+D`，可在 设置 → 常规 中自定义为 `Cmd+Shift+D` 等）；窗口内支持 `⌘K` 打开搜索、`⌘[` / `⌘]` 前进后退、`⌘L` 新建解析。

## 自动化测试

```bash
.venv/bin/python -m compileall -q app main.py tools
.venv/bin/python tools/test_core_offline.py
.venv/bin/python tools/test_app_update.py
.venv/bin/python tools/test_macos_port.py
(cd pan && go vet -tags nowebtorrent,purego_utp ./... && go test -tags nowebtorrent,purego_utp -count=1 ./...)
```

## 许可证与致谢

- 上游原项目：[MoyerZhang-Claude/link-downloader](https://github.com/MoyerZhang-Claude/link-downloader)
- 本项目遵循上游 **GNU General Public License v3.0 (GPL-3.0)** 开源协议，保留原作者署名（Copyright (C) 2026 MoyerZhang-Claude），详见根目录 [LICENSE](LICENSE)。
