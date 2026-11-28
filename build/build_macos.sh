#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

version="$(python -c 'from lan_chat.version import __version__; print(__version__)')"
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean build/lan_chat.spec
hdiutil create \
  -volname "局域网聊天室" \
  -srcfolder dist/LANChat.app \
  -ov -format UDZO \
  "dist/LANChat-${version}-macos-arm64.dmg"
