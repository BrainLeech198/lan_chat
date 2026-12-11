"""Android manager UI for starting the shared LAN chat backend."""

from __future__ import annotations

import io
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
import urllib.request
from pathlib import Path

import qrcode
from android import AndroidService
from jnius import autoclass
from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.image import Image as CoreImage
from kivy.core.text import LabelBase
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput

from lan_chat.version import GITHUB_REPOSITORY, __version__


PORT = 8765
APP_FONT = "NotoSansSC"
LabelBase.register(
    name=APP_FONT,
    fn_regular=str(Path(__file__).resolve().parent / "assets" / "fonts" / "NotoSansSC-Regular.otf"),
)


def wifi_ipv4() -> str | None:
    try:
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        manager = activity.getApplicationContext().getSystemService("wifi")
        address = manager.getConnectionInfo().getIpAddress()
        if address:
            return ".".join(str((address >> shift) & 0xFF) for shift in (0, 8, 16, 24))
    except Exception:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("192.0.2.1", 80))
        address = probe.getsockname()[0]
        probe.close()
        if not address.startswith("127."):
            return address
    except OSError:
        pass
    return None


class LANChatAndroidApp(App):
    def build(self):
        self.title = "局域网聊天室"
        self.address = wifi_ipv4()
        self.chat_url = f"http://{self.address or '127.0.0.1'}:{PORT}"
        self.service = AndroidService("局域网聊天室", "聊天室正在运行")
        self.start_requested_at = None

        layout = BoxLayout(orientation="vertical", padding=dp(22), spacing=dp(10))
        layout.add_widget(Label(text="局域网聊天室", font_name=APP_FONT, font_size="24sp", size_hint_y=None, height=dp(42)))
        self.update_label = Label(text=f"版本 v{__version__} · 正在检查更新…", font_name=APP_FONT, size_hint_y=None, height=dp(24))
        layout.add_widget(self.update_label)
        self.status = Label(text="服务尚未启动", font_name=APP_FONT, size_hint_y=None, height=dp(32))
        layout.add_widget(self.status)

        self.url_input = TextInput(text=self.chat_url, font_name=APP_FONT, readonly=True, multiline=False, size_hint_y=None, height=dp(44))
        layout.add_widget(self.url_input)
        self.qr_image = Image(size_hint=(1, 1))
        layout.add_widget(self.qr_image)
        self.refresh_qr()

        help_text = "手机和其他设备连接同一 Wi-Fi 后，扫码或复制链接加入。"
        if not self.address:
            help_text = "未检测到 Wi-Fi 地址。请连接 Wi-Fi 后重新打开本应用。"
        layout.add_widget(Label(text=help_text, font_name=APP_FONT, size_hint_y=None, height=dp(44), halign="center"))

        data_label = Label(
            text=f"数据文件夹（应用私有，普通文件管理器不可直接访问）：\n{self.user_data_dir}",
            font_name=APP_FONT,
            size_hint_y=None,
            height=dp(54),
            font_size="11sp",
            halign="left",
            valign="middle",
        )
        data_label.bind(width=lambda label, width: setattr(label, "text_size", (width, None)))
        layout.add_widget(data_label)

        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self.start_button = Button(text="启动聊天室", font_name=APP_FONT, on_release=self.start_server)
        self.stop_button = Button(text="停止服务", font_name=APP_FONT, on_release=self.stop_server, disabled=True)
        buttons.add_widget(self.start_button)
        buttons.add_widget(self.stop_button)
        layout.add_widget(buttons)

        copy_button = Button(text="复制加入链接", font_name=APP_FONT, size_hint_y=None, height=dp(44), on_release=self.copy_url)
        layout.add_widget(copy_button)
        self.poll_event = Clock.schedule_interval(self.refresh_server_status, 2)
        threading.Thread(target=self.check_latest_version, name="android-version-check", daemon=True).start()
        return layout

    def check_latest_version(self):
        request = urllib.request.Request(
            f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "LANChat-VersionCheck"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                release = json.load(response)
            tag = release.get("tag_name", "").removeprefix("v")
            if not re.fullmatch(r"\d+\.\d+\.\d+", tag):
                raise ValueError("invalid release tag")
            latest = tuple(map(int, tag.split(".")))
            current = tuple(map(int, __version__.split(".")))
            if latest > current:
                Clock.schedule_once(lambda _dt: setattr(self.update_label, "text", f"发现新版 v{tag}，点此打开下载页"))
                Clock.schedule_once(lambda _dt: self.update_label.bind(on_touch_down=self.open_latest_release))
            else:
                Clock.schedule_once(lambda _dt: setattr(self.update_label, "text", f"当前版本 v{__version__} 已是最新版"))
        except (OSError, urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, ValueError):
            Clock.schedule_once(lambda _dt: setattr(self.update_label, "text", f"版本 v{__version__}"))

    def open_latest_release(self, _widget, touch):
        if self.update_label.collide_point(*touch.pos):
            intent_class = autoclass("android.content.Intent")
            uri_class = autoclass("android.net.Uri")
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            url = f"https://github.com/{GITHUB_REPOSITORY}/releases/latest"
            activity.startActivity(intent_class(intent_class.ACTION_VIEW, uri_class.parse(url)))
            return True
        return False

    def refresh_qr(self):
        buffer = io.BytesIO()
        qrcode.make(self.chat_url).save(buffer, format="PNG")
        buffer.seek(0)
        self.qr_image.texture = CoreImage(buffer, ext="png").texture

    def start_server(self, *_args):
        if not self.address:
            self.address = wifi_ipv4()
            if self.address:
                self.chat_url = f"http://{self.address}:{PORT}"
                self.url_input.text = self.chat_url
                self.refresh_qr()
            else:
                self.status.text = "请先连接 Wi-Fi，再启动聊天室。"
                return
        self.service.start(self.user_data_dir)
        self.start_requested_at = time.monotonic()
        self.status.text = "正在启动聊天室…"
        self.start_button.disabled = True
        self.stop_button.disabled = False

    def stop_server(self, *_args):
        self.service.stop()
        self.start_requested_at = None
        self.status.text = "正在停止服务…"
        self.start_button.disabled = False
        self.stop_button.disabled = True

    def copy_url(self, *_args):
        Clipboard.copy(self.chat_url)
        self.status.text = "加入链接已复制"

    def refresh_server_status(self, _interval):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=0.5) as response:
                running = response.status == 200
        except OSError:
            running = False
        if running:
            self.status.text = f"服务运行中：{self.chat_url}"
            self.start_button.disabled = True
            self.stop_button.disabled = False
            self.start_requested_at = None
        elif self.start_requested_at and time.monotonic() - self.start_requested_at > 25:
            self.service.stop()
            self.start_requested_at = None
            self.status.text = "服务未能启动，请检查端口占用后重试。"
            self.start_button.disabled = False
            self.stop_button.disabled = True
        elif not self.start_requested_at:
            self.status.text = "服务尚未启动"


if __name__ == "__main__":
    LANChatAndroidApp().run()
