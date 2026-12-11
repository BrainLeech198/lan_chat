[app]
title = 局域网聊天室
package.name = lanchat
package.domain = org.brainleech
version = @VERSION@
source.dir = .
source.include_exts = py,kv,html,css,js,json,txt,png,jpg,otf
source.exclude_dirs = .git, .buildozer, bin, __pycache__
icon.filename = %(source.dir)s/assets/app-icon-512.png
requirements = python3,kivy,fastapi,uvicorn,pydantic-core,python-multipart,qrcode,pillow,websockets,pyjnius,openssl,certifi
services = lanserver:service/main.py:foreground:sticky:foregroundServiceType=connectedDevice
orientation = portrait
fullscreen = 0

android.api = 35
android.minapi = 26
android.ndk = 28c
android.archs = @ARCH@
android.no-byte-compile-python = 1
android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,CHANGE_NETWORK_STATE,CHANGE_WIFI_STATE,FOREGROUND_SERVICE,FOREGROUND_SERVICE_CONNECTED_DEVICE,POST_NOTIFICATIONS
android.accept_sdk_license = True
android.enable_androidx = True
android.wakelock = True
p4a.branch = v2026.05.09
