#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
stage="$project_root/build/android-app"
version="$(python -c 'from lan_chat.version import __version__; print(__version__)')"

mkdir -p "$project_root/build"
if [[ "$stage" != "$project_root/build/android-app" ]]; then
  echo "Refusing to build outside the expected staging directory" >&2
  exit 2
fi
rm -rf "$stage"
mkdir -p "$stage/service"
cp "$project_root/android/app/main.py" "$stage/main.py"
cp "$project_root/android/service/main.py" "$stage/service/main.py"
cp -R "$project_root/lan_chat" "$stage/lan_chat"
cp -R "$project_root/web" "$stage/web"
cp -R "$project_root/assets" "$stage/assets"
sed "s/@VERSION@/$version/" "$project_root/android/buildozer.spec" > "$stage/buildozer.spec"

cd "$stage"
buildozer android debug
mkdir -p "$project_root/dist"
cp bin/*.apk "$project_root/dist/LANChat-${version}-android-arm64.apk"
echo "Built dist/LANChat-${version}-android-arm64.apk"
