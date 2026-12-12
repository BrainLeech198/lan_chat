# 局域网聊天室

Python 桌面管理窗口启动一个局域网网页聊天室。加入设备只需用浏览器打开管理窗口显示的链接。

[项目官网](https://brainleech198.github.io/lan_chat/)（由 GitHub Pages 发布）

## 启动

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

需要 Python 3.10 或更新版本。

在管理窗口点击“启动聊天室”，然后把显示的地址发给同一局域网内的设备。首次启动如果 Windows 防火墙询问是否允许 Python 接受局域网连接，需要按你的使用场景选择允许。

## 安装包与版本

- Windows 本机可运行 `powershell -ExecutionPolicy Bypass -File build/build_windows.ps1`，生成 `dist/LANChat-<版本>-Setup-x64.exe`。构建需要 Python 和 Inno Setup 6。
- Linux 和 macOS 安装包由 GitHub Actions 在推送 `v<版本号>` 标签后构建，并附加到 GitHub Release。Linux 提供 `.deb` 和 `.tar.gz`，macOS 提供 `.dmg`。
- 唯一版本号在 `lan_chat/version.py`。发布标签必须与该版本一致，例如 `__version__ = "0.2.2"` 对应标签 `v0.2.2`。
- 版本递增、平台包命名和发布检查流程见[发布版本规范](docs/release-versioning.md)。
- 桌面管理窗口启动时会检查 GitHub 最新 Release；有新版时点击提示可打开下载页。离线或仓库尚无 Release 时，聊天室照常使用。
- 安装版把聊天记录和附件保存在操作系统的用户数据目录；源码运行时仍使用项目根目录的 `data/`。
- 桌面管理窗口会显示数据文件夹路径，并可直接打开；聊天记录在 `chat.sqlite3`，附件在 `uploads/`。

Android 使用独立的 Kivy 手机管理页和前台服务器服务，通过 Wi-Fi 地址/二维码启动同一聊天后端。Android 构建流程分别生成 ARM64 手机 APK 和 x86_64 模拟器 APK；当前版本为便于侧载的调试签名包，更新为正式长期分发前需配置固定的 Android 发布签名密钥。
Android 管理页会显示数据目录；该目录位于应用私有存储中，普通文件管理器无法直接访问。

## 品牌图标

应用图标沿用官网的青色信号柱标记。主图为 `site/assets/lan-chat-icon.svg`；调整主图后运行 `python build/generate_icons.py` 更新 PNG 和 Windows ICO，再将生成文件一并提交。Windows EXE、macOS 应用、Android APK、Linux 桌面启动器和管理窗口都从这组资源取图。

## 当前能力

- 固定单聊天室，支持文字、在线成员和 `@成员`。
- 浏览器首次加入时需自取昵称，昵称显示在消息和在线成员列表中。旧设备可保留原身份并补填昵称。
- 昵称只要求与当前在线成员不同；历史记录中的旧昵称不占用名额。
- 身份凭证保存在浏览器 Cookie 中。清除该站点 Cookie、使用另一浏览器或另一台设备时需要重新取昵称。
- 可发送图片和普通文件；一次最多 10 个文件、每个不超过 1 GiB。不支持断点续传。将文件拖进聊天区时，确认后才发送。
- 图片按原始文件字节保存，不做压缩或格式转换；PNG、JPEG、GIF、WebP、BMP 会在聊天中预览，其他类型作为下载附件。
- 桌面悬停提供回复/复制快捷键，右键或手机长按可打开完整操作菜单；支持引用回复和删除自己发送的消息。
- Python 管理窗口的本机管理页可查看运行状态，搜索、改名或撤销历史成员身份，搜索附件并删除附件及其关联消息，搜索、导出或删除聊天记录，也可清理未引用的附件。完整 ZIP 备份包含成员身份、消息和附件；管理页仅限本机回环地址访问。
- 管理员可改动的服务设置目前只有固定值：单聊天室、默认 TCP 8765、单文件 1 GiB；页面会显示这些限制，在线恢复备份暂不支持。
- 消息、身份和附件保存在项目目录下的 `data/`。

## 当前边界

- 服务只能由运行它的电脑提供；管理窗口关闭会停止聊天室。
- 当前采用浏览器身份方案，不读取硬件标识，也不能证明浏览器背后是哪一台实体设备。
- 所有能访问该局域网链接的设备都可以加入；当前没有入群密码、管理员审核或端到端加密。
- 默认端口为 TCP 8765；同一 Wi-Fi 不一定代表设备互通，访客网络隔离和防火墙也可能阻止访问。

