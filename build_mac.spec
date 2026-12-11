# PyInstaller macOS 打包配置： .venv/bin/python -m PyInstaller build_mac.spec --noconfirm
import json
import os
from importlib import metadata as _md

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
import yt_dlp.version as _ytv

from app import APP_NAME, APP_VERSION

hiddenimports = collect_submodules('yt_dlp_ejs') + ['curl_cffi', 'Cryptodome.Cipher.AES']
datas = [
    ('app/icon.png', 'app'),
    ('app/icon.ico', 'app'),
    ('app/fonts', 'app/fonts'),
] + collect_data_files('yt_dlp_ejs')

os.makedirs('build', exist_ok=True)
with open('build/ytdlp_version.txt', 'w', encoding='utf-8') as _f:
    _f.write(_ytv.__version__)
datas.append(('build/ytdlp_version.txt', '.'))

_deps = {}
for _name in ('curl-cffi', 'websockets', 'requests', 'urllib3', 'certifi', 'brotli', 'mutagen', 'pycryptodomex'):
    try:
        _deps[_name] = _md.version(_name)
    except _md.PackageNotFoundError:
        pass
with open('build/bundled_deps.json', 'w', encoding='utf-8') as _f:
    json.dump(_deps, _f)
datas.append(('build/bundled_deps.json', '.'))

excludes = [
    'tkinter', 'unittest', 'pydoc', 'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick',
    'PySide6.QtSql', 'PySide6.QtTest', 'PySide6.QtXml', 'PySide6.QtOpenGL', 'PySide6.QtPdf',
    'PySide6.QtDBus', 'PySide6.QtConcurrent', 'PySide6.QtPrintSupport',
]

binaries = [('pan/bin/pan-engine', '.')]
_ff_src = os.environ.get('BUNDLE_FFMPEG_DIR', '').strip() or os.path.join('vendor', 'ffmpeg-mac')
if _ff_src and os.path.isdir(_ff_src):
    for _bin in ('ffmpeg', 'ffprobe'):
        _p = os.path.join(_ff_src, _bin)
        if os.path.isfile(_p):
            binaries.append((_p, 'ffmpeg'))

a = Analysis(
    ['main.py'],
    pathex=['.'],
    hiddenimports=hiddenimports,
    datas=datas,
    binaries=binaries,
    excludes=excludes,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    icon='app/icon.icns',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)
app = BUNDLE(
    coll,
    name=f'{APP_NAME}.app',
    icon='app/icon.icns',
    bundle_identifier='com.moyerzhang.linkdownloader.mac',
    info_plist={
        'CFBundleDisplayName': APP_NAME,
        'CFBundleName': APP_NAME,
        'CFBundleShortVersionString': APP_VERSION,
        'CFBundleVersion': APP_VERSION,
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '13.0',
        'CFBundleDocumentTypes': [
            {
                'CFBundleTypeName': 'BitTorrent Torrent File',
                'CFBundleTypeRole': 'Viewer',
                'LSHandlerRank': 'Alternate',
                'LSItemContentTypes': ['org.bittorrent.torrent'],
                'CFBundleTypeExtensions': ['torrent'],
            },
        ],
        'CFBundleURLTypes': [
            {
                'CFBundleURLName': 'Magnet Link',
                'CFBundleURLSchemes': ['magnet'],
                'LSHandlerRank': 'Alternate',
            },
        ],
    },
)
