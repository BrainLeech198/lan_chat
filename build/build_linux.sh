#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

version="$(python -c 'from lan_chat.version import __version__; print(__version__)')"
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean build/lan_chat.spec

dist/LANChat --self-test
mkdir -p dist/deb/DEBIAN dist/deb/usr/bin dist/deb/usr/share/applications dist/deb/usr/share/icons/hicolor/512x512/apps
install -m 755 dist/LANChat dist/deb/usr/bin/lanchat
install -m 644 assets/app-icon-512.png dist/deb/usr/share/icons/hicolor/512x512/apps/lanchat.png
cat > dist/deb/usr/share/applications/lanchat.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=局域网聊天室
Exec=lanchat
Terminal=false
Categories=Network;Chat;
Icon=lanchat
EOF
cat > dist/deb/DEBIAN/control <<EOF
Package: lan-chat
Version: ${version}
Section: net
Priority: optional
Architecture: amd64
Depends: libc6
Maintainer: LAN Chat
Description: 局域网聊天室桌面服务器
 在局域网中启动一个可通过浏览器访问的聊天室。
EOF
dpkg-deb --root-owner-group --build dist/deb "dist/LANChat-${version}-linux-amd64.deb"
tar -czf "dist/LANChat-${version}-linux-amd64.tar.gz" -C dist LANChat
