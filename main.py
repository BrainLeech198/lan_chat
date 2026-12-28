"""Desktop controller for the LAN chat server."""

from __future__ import annotations

import errno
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


DEFAULT_PORT = 8765


def bind_port(port: int, auto: bool) -> socket.socket:
    """Keep the port reserved until Uvicorn takes over."""
    sock = socket.socket()
    try:
        try:
            sock.bind(("0.0.0.0", port))
        except OSError as error:
            if not auto or error.errno not in (errno.EADDRINUSE, errno.EACCES):
                raise
            sock.bind(("0.0.0.0", 0))
        return sock
    except OSError:
        sock.close()
        raise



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
        self.root.minsize(520, 0)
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
        ports = ttk.Frame(frame)
        ports.pack(fill="x", pady=(12, 0))
        ttk.Label(ports, text="端口").pack(side="left")
        self.port_var = tk.StringVar(value=str(DEFAULT_PORT))
        self.port_entry = ttk.Entry(ports, width=7, textvariable=self.port_var)
        self.port_entry.pack(side="left", padx=8)
        self.auto_port = tk.BooleanVar(value=True)
        self.auto_check = ttk.Checkbutton(ports, text="占用时自动换端口", variable=self.auto_port)
        self.auto_check.pack(side="left")
        self.find_button = ttk.Button(ports, text="查找空闲端口", command=self.find_port)
        self.find_button.pack(side="left", padx=8)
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
        self.blank_qr = tk.PhotoImage(width=142, height=142)
        self.qr_label = ttk.Label(qr_row, image=self.blank_qr)
        self.qr_label.pack(side="left", padx=(0, 14))
        ttk.Label(qr_row, text="手机可扫描二维码加入。\n请确保手机和本机连接同一局域网。", justify="left").pack(side="left")
        self.status_var = tk.StringVar(value="服务尚未启动")
        ttk.Label(frame, textvariable=self.status_var, wraplength=460).pack(anchor="w", pady=(16, 10))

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
        self.url_var.set("启动后显示加入链接和二维码")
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
            webbrowser.open(f"http://127.0.0.1:{self.port}/")

    def open_history(self) -> None:
        if self.server and self.server.started:
            webbrowser.open(f"http://127.0.0.1:{self.port}/admin")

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

    def find_port(self) -> None:
        try:
            with bind_port(0, False) as sock:
                self.port_var.set(str(sock.getsockname()[1]))
        except OSError as error:
            self.status_var.set(f"查找端口失败：{error}")

    def lock_ports(self, locked: bool) -> None:
        for widget in (self.port_entry, self.auto_check, self.find_button):
            widget.configure(state="disabled" if locked else "normal")

    def start_server(self) -> None:
        if self.server_thread and self.server_thread.is_alive():
            return
        value = self.port_var.get().strip()
        if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
            self.status_var.set("请输入 1 到 65535 之间的整数端口。")
            return
        self.requested_port = int(value)
        try:
            sock = bind_port(self.requested_port, self.auto_port.get())
        except OSError as error:
            self.status_var.set(f"端口 {value} 不可用，请更换端口。{error}")
            return
        try:
            self.port = sock.getsockname()[1]
            config = uvicorn.Config(
                create_app(),
                host="0.0.0.0",
                port=self.port,
                log_level="warning",
                access_log=False,
                proxy_headers=False,
                log_config=None,
            )
            self.server = uvicorn.Server(config)
            server = self.server

            def run() -> None:
                with sock:
                    server.run(sockets=[sock])

            self.server_thread = threading.Thread(target=run, name="lan-chat-server", daemon=True)
            self.server_thread.start()
        except Exception as error:
            sock.close()
            self.server = None
            self.server_thread = None
            self.status_var.set(f"启动失败：{error}")
            return
        self.lock_ports(True)
        self.start_button.configure(state="disabled")
        self.status_var.set("正在启动服务…")
        self.root.after(350, self.refresh_status)

    def refresh_status(self) -> None:
        if not self.server_thread or not self.server_thread.is_alive():
            self.finish_stop()
            self.status_var.set("服务启动失败，请检查数据目录权限或更换端口后重试。")
            return
        if self.server and self.server.started:
            self.port_var.set(str(self.port))
            self.url = f"http://{self.lan_ip or '127.0.0.1'}:{self.port}"
            self.url_var.set(self.url)
            self.update_qr()
            self.copy_button.configure(state="normal")
            self.open_button.configure(state="normal")
            status = f"服务运行中，端口 {self.port}"
            if self.port != self.requested_port:
                status = f"端口 {self.requested_port} 不可用，已自动切换到 {self.port}，服务运行中"
            if not self.lan_ip:
                status += "（未检测到局域网地址）"
            self.status_var.set(status)
            self.stop_button.configure(state="normal")
            self.history_button.configure(state="normal")
            return
        self.root.after(350, self.refresh_status)

    def stop_server(self) -> None:
        if self.server:
            self.server.should_exit = True
        for button in (self.stop_button, self.copy_button, self.open_button, self.history_button):
            button.configure(state="disabled")
        self.url_var.set("启动后显示加入链接和二维码")
        self.qr_label.configure(image=self.blank_qr)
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
        self.lock_ports(False)
        self.status_var.set("服务已停止，可修改端口后重新启动")

    def close(self) -> None:
        if self.server:
            self.server.should_exit = True
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    ChatController(window)
    window.mainloop()
