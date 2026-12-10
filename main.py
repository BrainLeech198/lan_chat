"""Desktop controller for the LAN chat server."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import threading
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

import qrcode
import uvicorn
from PIL import Image, ImageTk

from lan_chat import storage
from lan_chat.server import create_app
from lan_chat.version import GITHUB_REPOSITORY, __version__


PORT = 8765
PRIVATE_NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def asset_path(relative_path: str) -> Path:
    """Resolve a bundled asset both from source and a PyInstaller build."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / relative_path


def is_private_lan_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return any(ip in network for network in PRIVATE_NETWORKS)


def get_lan_ip() -> str | None:
    """Prefer an IPv4 address on a physical Windows adapter with a gateway."""
    if os.name == "nt":
        command = (
            "$physical = Get-NetAdapter -Physical | Select-Object -ExpandProperty Name; "
            "Get-NetIPConfiguration | "
            "Where-Object { $physical -contains $_.InterfaceAlias -and $_.IPv4DefaultGateway } | "
            "ForEach-Object { $_.IPv4Address | ForEach-Object { $_.IPAddress } }"
        )
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            for address in result.stdout.splitlines():
                address = address.strip()
                if address and is_private_lan_ip(address):
                    return address
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    # Fallback for systems without the Windows network cmdlets.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))
        address = probe.getsockname()[0]
        if is_private_lan_ip(address):
            return address
    except OSError:
        pass
    finally:
        probe.close()
    for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
        address = info[4][0]
        if is_private_lan_ip(address):
            return address
    return None


class ChatController:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"局域网聊天室 {__version__}")
        icon = Image.open(asset_path("assets/app-icon-512.png")).convert("RGBA")
        self._window_icon = ImageTk.PhotoImage(icon.resize((64, 64), Image.Resampling.LANCZOS))
        root.iconphoto(True, self._window_icon)
        self.root.geometry("520x480")
        self.root.resizable(False, False)
        self.server: uvicorn.Server | None = None
        self.server_thread: threading.Thread | None = None
        self.lan_ip: str | None = None
        self.url = ""

        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="局域网聊天室", font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
        self.update_label = ttk.Label(frame, text=f"版本 v{__version__} · 正在检查更新…")
        self.update_label.pack(anchor="w", pady=(2, 0))
        ttk.Label(frame, text="在同一局域网内，用浏览器打开此链接加入：").pack(anchor="w", pady=(16, 5))

        url_row = ttk.Frame(frame)
        url_row.pack(fill="x")
        self.url_var = tk.StringVar(value="正在检测局域网地址…")
        self.url_entry = ttk.Entry(url_row, textvariable=self.url_var, state="readonly", font=("Consolas", 11))
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.copy_button = ttk.Button(url_row, text="复制链接", command=self.copy_url, state="disabled")
        self.copy_button.pack(side="left", padx=(8, 0))

        qr_row = ttk.Frame(frame)
        qr_row.pack(fill="x", pady=(12, 0))
        self.qr_label = ttk.Label(qr_row)
        self.qr_label.pack(side="left", padx=(0, 14))
        ttk.Label(qr_row, text="手机可扫描二维码加入。\n请确保手机和本机连接同一局域网。", justify="left").pack(side="left")
        self.status_var = tk.StringVar(value="服务尚未启动")
        ttk.Label(frame, textvariable=self.status_var).pack(anchor="w", pady=(16, 10))

        buttons = ttk.Frame(frame)
        buttons.pack(anchor="w")
        self.start_button = ttk.Button(buttons, text="启动聊天室", command=self.start_server)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(buttons, text="停止服务", command=self.stop_server, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.open_button = ttk.Button(buttons, text="在本机打开", command=self.open_local, state="disabled")
        self.open_button.pack(side="left")
        self.history_button = ttk.Button(buttons, text="管理聊天历史", command=self.open_history, state="disabled")
        self.history_button.pack(side="left", padx=(8, 0))

        data_row = ttk.Frame(frame)
        data_row.pack(fill="x", pady=(12, 0))
        ttk.Label(data_row, text="数据文件夹：").pack(side="left")
        self.data_dir_var = tk.StringVar(value=str(storage.DATA_DIR))
        ttk.Entry(data_row, textvariable=self.data_dir_var, state="readonly").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(data_row, text="打开文件夹", command=self.open_data_folder).pack(side="left", padx=(8, 0))
        ttk.Label(frame, text="聊天记录：chat.sqlite3　附件：uploads", foreground="#555555").pack(
            anchor="w", pady=(3, 0)
        )

        ttk.Label(
            frame,
            text="设备身份保存在浏览器 Cookie 中；清除 Cookie 后会创建新身份。",
            foreground="#555555",
        ).pack(anchor="w", pady=(19, 0))
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.status_var.set("正在检测局域网网卡…")
        self.start_button.configure(state="disabled")
        threading.Thread(target=self.detect_lan_ip, name="lan-ip-detection", daemon=True).start()
        threading.Thread(target=self.check_latest_version, name="version-check", daemon=True).start()

    def check_latest_version(self) -> None:
        url = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
        request = urllib.request.Request(
            url,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "LANChat-VersionCheck"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                release = json.load(response)
            tag = release.get("tag_name", "").removeprefix("v")
            if not re.fullmatch(r"\d+\.\d+\.\d+", tag):
                return
            current_parts = tuple(map(int, __version__.split(".")))
            latest_parts = tuple(map(int, tag.split(".")))
            self.root.after(0, lambda: self.show_version_status(tag, latest_parts > current_parts))
        except (OSError, urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError):
            try:
                self.root.after(0, lambda: self.update_label.configure(text=f"版本 v{__version__}"))
            except tk.TclError:
                pass

    def show_version_status(self, latest: str, has_update: bool) -> None:
        if has_update:
            self.update_label.configure(text=f"发现新版 v{latest} · 点击下载", foreground="#1769aa", cursor="hand2")
            self.update_label.bind(
                "<Button-1>",
                lambda _event: webbrowser.open(f"https://github.com/{GITHUB_REPOSITORY}/releases/latest"),
            )
        else:
            self.update_label.configure(text=f"当前版本 v{__version__} 已是最新版")

    def detect_lan_ip(self) -> None:
        address = get_lan_ip()
        try:
            self.root.after(0, lambda: self.set_lan_ip(address))
        except tk.TclError:
            pass

    def set_lan_ip(self, address: str | None) -> None:
        self.lan_ip = address
        self.url = f"http://{address or '127.0.0.1'}:{PORT}"
        self.url_var.set(self.url)
        self.update_qr()
        self.copy_button.configure(state="normal")
        self.open_button.configure(state="normal")
        self.start_button.configure(state="normal")
        if address:
            self.status_var.set("服务尚未启动")
        else:
            self.status_var.set("未找到局域网 IPv4 地址；本机仍可通过 127.0.0.1 访问")

    def copy_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url)
        self.status_var.set("链接已复制到剪贴板")

    def open_local(self) -> None:
        if self.server and self.server.started:
            webbrowser.open(f"http://127.0.0.1:{PORT}/")

    def open_history(self) -> None:
        if self.server and self.server.started:
            webbrowser.open(f"http://127.0.0.1:{PORT}/admin")

    def open_data_folder(self) -> None:
        data_dir = storage.DATA_DIR
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(data_dir))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(data_dir)])
            else:
                subprocess.Popen(["xdg-open", str(data_dir)])
        except OSError as error:
            messagebox.showerror("无法打开数据文件夹", f"{data_dir}\n\n{error}")

    def update_qr(self) -> None:
        qr_image = qrcode.make(self.url).get_image().resize((142, 142))
        self.qr_photo = ImageTk.PhotoImage(qr_image)
        self.qr_label.configure(image=self.qr_photo)

    def start_server(self) -> None:
        if self.server_thread and self.server_thread.is_alive():
            return
        try:
            config = uvicorn.Config(
                create_app(),
                host="0.0.0.0",
                port=PORT,
                log_level="warning",
                access_log=False,
                proxy_headers=False,
                log_config=None,
            )
            self.server = uvicorn.Server(config)
            self.server_thread = threading.Thread(target=self.server.run, name="lan-chat-server", daemon=True)
            self.server_thread.start()
            self.start_button.configure(state="disabled")
            self.status_var.set("正在启动服务…")
            self.root.after(350, self.refresh_status)
        except Exception as error:
            self.server = None
            self.server_thread = None
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.history_button.configure(state="disabled")
            self.status_var.set(f"启动失败：{error}")

    def refresh_status(self) -> None:
        if not self.server_thread or not self.server_thread.is_alive():
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.history_button.configure(state="disabled")
            self.status_var.set("服务未运行。端口可能已被占用，请关闭占用程序后重试。")
            return
        if self.server and self.server.started:
            if self.lan_ip:
                self.status_var.set(f"服务运行中：{self.url}（同一局域网设备可访问）")
            else:
                self.status_var.set("服务运行中；未发现局域网网卡，仅本机可通过 127.0.0.1 访问")
            self.stop_button.configure(state="normal")
            self.history_button.configure(state="normal")
            return
        self.root.after(350, self.refresh_status)

    def stop_server(self) -> None:
        if self.server:
            self.server.should_exit = True
        self.status_var.set("正在停止服务…")
        self.root.after(100, self.finish_stop)

    def finish_stop(self) -> None:
        if self.server_thread and self.server_thread.is_alive():
            self.root.after(100, self.finish_stop)
            return
        self.server = None
        self.server_thread = None
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.history_button.configure(state="disabled")
        self.status_var.set("服务已停止")

    def close(self) -> None:
        if self.server:
            self.server.should_exit = True
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    ChatController(window)
    window.mainloop()
