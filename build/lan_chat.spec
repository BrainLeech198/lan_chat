# PyInstaller desktop build. Run from the repository root.
from pathlib import Path
import sys

from lan_chat.version import __version__

root = Path.cwd()

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "web"), "web"),
        (str(root / "lan_chat" / "admin.html"), "lan_chat"),
        (str(root / "assets" / "app-icon-512.png"), "assets"),
    ],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        "qrcode.image.pil",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
app_icon = None
if sys.platform == "win32":
    app_icon = str(root / "assets" / "app-icon.ico")
elif sys.platform == "darwin":
    app_icon = str(root / "dist" / "LANChat.icns")

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="LANChat",
    icon=app_icon,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="LANChat.app",
        icon=app_icon,
        bundle_identifier="org.brainleech.lanchat",
        info_plist={"CFBundleShortVersionString": __version__, "CFBundleVersion": __version__},
    )

