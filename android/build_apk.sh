#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob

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
mkdir -p "$project_root/dist"

build_android_apk() {
  local build_log build_status sdk_root sdkmanager
  build_log="$(mktemp)"

  set +e
  (cd "$stage" && buildozer android debug) 2>&1 | tee "$build_log"
  build_status=${PIPESTATUS[0]}
  set -e

  if [[ $build_status -eq 0 ]]; then
    rm -f "$build_log"
    return 0
  fi

  if ! grep -Eq 'Failed to find package build-tools;[0-9.]*rc[0-9]+' "$build_log" \
    || ! grep -Fq 'Aidl not found, please install it.' "$build_log"; then
    rm -f "$build_log"
    return "$build_status"
  fi
  rm -f "$build_log"

  # Work around Buildozer normalizing 38.0.0-rc1 to the invalid SDK id
  # 38.0.0rc1. Upstream issue: https://github.com/kivy/buildozer/issues/2067
  sdk_root="$HOME/.buildozer/android/platform/android-sdk"
  sdkmanager="$sdk_root/tools/bin/sdkmanager"
  if [[ ! -x "$sdkmanager" ]]; then
    echo "Buildozer hit the preview Build Tools issue, but sdkmanager is unavailable at $sdkmanager." >&2
    return "$build_status"
  fi

  echo "Installing stable Android Build Tools 37.0.0, then retrying the APK build."
  "$sdkmanager" --sdk_root="$sdk_root" "build-tools;37.0.0"
  (cd "$stage" && buildozer android debug)
}

for arch in arm64-v8a x86_64; do
  sed -e "s/@VERSION@/$version/" -e "s/@ARCH@/$arch/" \
    "$project_root/android/buildozer.spec" > "$stage/buildozer.spec"

  build_android_apk

  apks=("$stage"/bin/*-"$arch"-debug.apk)
  if [[ ${#apks[@]} -ne 1 ]]; then
    echo "Expected one $arch APK in $stage/bin, found ${#apks[@]}" >&2
    find "$stage/bin" -maxdepth 1 -type f -name '*.apk' -print >&2
    exit 1
  fi

  case "$arch" in
    arm64-v8a) asset_arch=arm64 ;;
    x86_64) asset_arch=x86_64 ;;
  esac
  output="$project_root/dist/LANChat-${version}-android-${asset_arch}.apk"
  cp "${apks[0]}" "$output"
  echo "Built dist/LANChat-${version}-android-${asset_arch}.apk"
done
