#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

version="$(python -c 'from lan_chat.version import __version__; print(__version__)')"
python -m pip install -r requirements-build.txt

iconset="dist/LANChat.iconset"
rm -rf "$iconset"
mkdir -p "$iconset"
sips -z 16 16 assets/app-icon.png --out "$iconset/icon_16x16.png" >/dev/null
sips -z 32 32 assets/app-icon.png --out "$iconset/icon_16x16@2x.png" >/dev/null
sips -z 32 32 assets/app-icon.png --out "$iconset/icon_32x32.png" >/dev/null
sips -z 64 64 assets/app-icon.png --out "$iconset/icon_32x32@2x.png" >/dev/null
sips -z 128 128 assets/app-icon.png --out "$iconset/icon_128x128.png" >/dev/null
sips -z 256 256 assets/app-icon.png --out "$iconset/icon_128x128@2x.png" >/dev/null
sips -z 256 256 assets/app-icon.png --out "$iconset/icon_256x256.png" >/dev/null
sips -z 512 512 assets/app-icon.png --out "$iconset/icon_256x256@2x.png" >/dev/null
sips -z 512 512 assets/app-icon.png --out "$iconset/icon_512x512.png" >/dev/null
cp assets/app-icon.png "$iconset/icon_512x512@2x.png"
iconutil -c icns "$iconset" -o dist/LANChat.icns

python -m PyInstaller --noconfirm --clean build/lan_chat.spec
dist/LANChat.app/Contents/MacOS/LANChat --self-test
hdiutil create \
  -volname "局域网聊天室" \
  -srcfolder dist/LANChat.app \
  -ov -format UDZO \
  "dist/LANChat-${version}-macos-arm64.dmg"
