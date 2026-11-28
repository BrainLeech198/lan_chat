"""Resolve bundled read-only resources and persistent user data paths."""

from __future__ import annotations

import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def resource_path(relative_path: str) -> Path:
    """Find a bundled resource both from source and PyInstaller builds."""
    bundle_root = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
    return bundle_root / relative_path


def data_path() -> Path:
    """Return a writable platform data directory, overridable for Android."""
    override = os.environ.get("LAN_CHAT_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if not getattr(sys, "frozen", False):
        return PROJECT_ROOT / "data"

    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
        return base / "LANChat"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/LANChat"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "lan-chat"

