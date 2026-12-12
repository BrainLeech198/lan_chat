"""HTTP and WebSocket endpoints for the single-room LAN chat."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import mimetypes
import os
import re
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import storage
from .paths import resource_path
from .version import __version__


WEB_DIR = resource_path("web")
ADMIN_PAGE = resource_path("lan_chat/admin.html")
COOKIE_NAME = "lan_chat_device"
MAX_FILE_BYTES = 1024 * 1024 * 1024
MENTION_PATTERN = re.compile(r"@([\w\-\u4e00-\u9fff]+)")
STORED_FILE_ID = re.compile(r"^[a-f0-9]{32}(?:\.[a-z0-9]{1,16})?$")


def detect_image(header: bytes) -> tuple[str, str] | None:
    """Identify supported image signatures without decoding or changing bytes."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", ".gif"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp", ".webp"
    if header.startswith(b"BM"):
        return "image/bmp", ".bmp"
    return None


def safe_original_name(filename: str | None) -> str:
    normalized = (filename or "未命名文件").replace("\\", "/").rsplit("/", 1)[-1]
    normalized = "".join(char for char in normalized if char.isprintable() and char not in "\x00")
    return normalized[:240] or "未命名文件"


def is_local_admin(request: Request) -> bool:
    client = request.client
    try:
        return bool(client and ipaddress.ip_address(client.host).is_loopback)
    except ValueError:
        return False


def require_local_admin(request: Request, mutation: bool = False) -> None:
    if not is_local_admin(request):
        raise HTTPException(status_code=403, detail="历史管理仅允许在运行服务的本机打开")
    if mutation:
        origin = urlsplit(request.headers.get("origin", ""))
        if not origin.netloc or origin.netloc != request.headers.get("host"):
            raise HTTPException(status_code=403, detail="请求来源无效")


def remove_uploads(file_ids: list[str]) -> None:
    for file_id in file_ids:
        if STORED_FILE_ID.fullmatch(file_id):
            (storage.UPLOAD_DIR / file_id).unlink(missing_ok=True)


class Presence:
    def __init__(self) -> None:
        self.connections: dict[str, set[WebSocket]] = {}
        self.lock = asyncio.Lock()

    async def join(self, user_id: str, websocket: WebSocket) -> None:
        async with self.lock:
            self.connections.setdefault(user_id, set()).add(websocket)

    async def leave(self, user_id: str, websocket: WebSocket) -> bool:
        async with self.lock:
            sockets = self.connections.get(user_id)
            if not sockets:
                return False
            sockets.discard(websocket)
            if sockets:
                return False
            self.connections.pop(user_id, None)
            return True

    async def online(self) -> list[dict[str, str]]:
        async with self.lock:
            ids = list(self.connections)
        users = [storage.get_user(user_id) for user_id in ids]
        return sorted((user for user in users if user), key=lambda user: user["name"])

    async def broadcast(self, payload: dict[str, Any]) -> None:
        async with self.lock:
            sockets = [socket for group in self.connections.values() for socket in group]
        if sockets:
            await asyncio.gather(*(socket.send_json(payload) for socket in sockets), return_exceptions=True)

    async def disconnect(self, user_id: str) -> None:
        async with self.lock:
            sockets = list(self.connections.pop(user_id, ()))
        if sockets:
            await asyncio.gather(*(socket.close(code=1008, reason="身份已由本机管理员撤销") for socket in sockets), return_exceptions=True)


def needs_nickname(user: dict[str, str]) -> bool:
    return user["name"] == f"设备-{user['id'].replace('-', '')[:6].upper()}"


def identity_response(user: dict[str, str]) -> JSONResponse:
    result = JSONResponse(user)
    result.set_cookie(COOKIE_NAME, user["id"], max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
    return result


def extract_mentions(text: str) -> list[str]:
    return list(dict.fromkeys(match.group(1) for match in MENTION_PATTERN.finditer(text)))


def create_app() -> FastAPI:
    app = FastAPI(title="局域网聊天室")
    presence = Presence()
    app.state.presence = presence
    app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")
    storage.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    @app.on_event("startup")
    async def startup() -> None:
        storage.initialize()

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/capabilities")
    async def capabilities(request: Request) -> JSONResponse:
        return JSONResponse({"can_manage_history": is_local_admin(request)}, headers={"Cache-Control": "no-store"})

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/admin")
    async def admin_page(request: Request) -> FileResponse:
        require_local_admin(request)
        return FileResponse(ADMIN_PAGE)

    @app.get("/api/admin/messages")
    async def admin_messages(
        request: Request,
        q: str = "",
        limit: int = 200,
        before_id: int | None = None,
    ) -> list[dict[str, Any]]:
        require_local_admin(request)
        return storage.search_messages(q.strip()[:200], max(1, min(limit, 500)), before_id)

    @app.get("/api/admin/overview")
    async def admin_overview(request: Request) -> dict[str, Any]:
        require_local_admin(request)
        stats = storage.admin_stats()
        stats["online"] = len(await presence.online())
        stats["database_bytes"] = storage.DB_PATH.stat().st_size if storage.DB_PATH.exists() else 0
        files = [path for path in storage.UPLOAD_DIR.iterdir() if path.is_file()]
        stats["upload_directory_bytes"] = sum(path.stat().st_size for path in files)
        stats["orphan_files"] = len(storage.orphan_file_ids())
        return stats

    @app.get("/api/admin/users")
    async def admin_users(request: Request, q: str = "", limit: int = 500) -> list[dict[str, Any]]:
        require_local_admin(request)
        users = storage.search_users(q.strip()[:200], max(1, min(limit, 1000)))
        online_ids = {user["id"] for user in await presence.online()}
        return [{**user, "online": user["id"] in online_ids} for user in users]

    @app.patch("/api/admin/users/{user_id}")
    async def admin_rename_user(user_id: str, request: Request) -> dict[str, str]:
        require_local_admin(request, mutation=True)
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", user_id):
            raise HTTPException(status_code=400, detail="成员身份编号无效")
        payload = await request.json()
        nickname = payload.get("nickname") if isinstance(payload, dict) else None
        name = nickname.strip() if isinstance(nickname, str) else ""
        if not re.fullmatch(r"[\w-]{1,20}", name) or re.fullmatch(r"设备-[0-9A-Fa-f]{6}", name):
            raise HTTPException(status_code=400, detail="请输入 1–20 个文字、数字、下划线或连字符，不使用系统设备名格式")
        online_names = {member["name"] for member in await presence.online() if member["id"] != user_id}
        if name in online_names:
            raise HTTPException(status_code=409, detail="这个昵称正在被在线成员使用，请换一个")
        if not storage.rename_user(user_id, name):
            raise HTTPException(status_code=404, detail="成员身份不存在")
        await presence.broadcast({"type": "presence", "users": await presence.online()})
        return {"id": user_id, "name": name}

    @app.delete("/api/admin/users/{user_id}")
    async def admin_delete_user(user_id: str, request: Request) -> dict[str, str]:
        require_local_admin(request, mutation=True)
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", user_id):
            raise HTTPException(status_code=400, detail="成员身份编号无效")
        if not storage.delete_user(user_id):
            raise HTTPException(status_code=404, detail="成员身份不存在")
        await presence.disconnect(user_id)
        await presence.broadcast({"type": "presence", "users": await presence.online()})
        return {"deleted_id": user_id}

    @app.get("/api/admin/files")
    async def admin_files(request: Request, q: str = "", limit: int = 500) -> list[dict[str, Any]]:
        require_local_admin(request)
        return storage.search_files(q.strip()[:200], max(1, min(limit, 1000)))

    @app.delete("/api/admin/files/{file_id}")
    async def admin_delete_file(file_id: str, request: Request) -> dict[str, Any]:
        require_local_admin(request, mutation=True)
        if not STORED_FILE_ID.fullmatch(file_id):
            raise HTTPException(status_code=400, detail="文件编号无效")
        deleted_ids, file_ids = storage.delete_file_messages(file_id)
        remove_uploads(file_ids)
        await presence.broadcast({"type": "messages_deleted", "ids": deleted_ids})
        return {"deleted_ids": deleted_ids}

    @app.delete("/api/admin/orphan-files")
    async def admin_cleanup_orphan_files(request: Request) -> dict[str, int]:
        require_local_admin(request, mutation=True)
        file_ids = storage.orphan_file_ids()
        remove_uploads(file_ids)
        return {"deleted_files": len(file_ids)}

    @app.get("/api/admin/export")
    async def export_history(request: Request) -> FileResponse:
        require_local_admin(request)
        messages = storage.all_messages()
        storage.DATA_DIR.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(prefix="chat-history-", suffix=".zip", dir=storage.DATA_DIR, delete=False)
        export_path = Path(handle.name)
        handle.close()
        try:
            with zipfile.ZipFile(export_path, "w", compression=zipfile.ZIP_STORED) as archive:
                archive.writestr("messages.json", json.dumps(messages, ensure_ascii=False, indent=2))
                archive.writestr("members.json", json.dumps(storage.search_users("", 100000), ensure_ascii=False, indent=2))
                archive.writestr("manifest.json", json.dumps({"format_version": 1, "application_version": __version__, "stats": storage.admin_stats()}, ensure_ascii=False, indent=2))
                included: set[str] = set()
                for message in messages:
                    file_id = message.get("file_id")
                    if not file_id and message.get("image_url"):
                        file_id = Path(message["image_url"]).name
                    if file_id and file_id not in included and STORED_FILE_ID.fullmatch(file_id):
                        file_path = storage.UPLOAD_DIR / file_id
                        if file_path.is_file():
                            archive.write(file_path, f"attachments/{file_id}")
                            included.add(file_id)
        except Exception:
            export_path.unlink(missing_ok=True)
            raise
        return FileResponse(
            export_path,
            filename="lan-chat-history.zip",
            media_type="application/zip",
            background=BackgroundTask(lambda: export_path.unlink(missing_ok=True)),
        )

    @app.delete("/api/admin/messages")
    async def admin_delete_messages(request: Request) -> dict[str, Any]:
        require_local_admin(request, mutation=True)
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="请求格式无效")
        delete_all = bool(payload.get("all"))
        ids = payload.get("ids", [])
        if not delete_all and (
            not isinstance(ids, list)
            or len(ids) > 500
            or any(not isinstance(item, int) or isinstance(item, bool) or item <= 0 for item in ids)
        ):
            raise HTTPException(status_code=400, detail="消息编号无效")
        deleted_ids, file_ids = storage.delete_messages(None if delete_all else ids)
        remove_uploads(file_ids)
        if deleted_ids:
            await presence.broadcast({"type": "messages_deleted", "ids": deleted_ids})
        return {"deleted_ids": deleted_ids}

    @app.get("/api/me")
    async def identify(request: Request) -> JSONResponse:
        user = storage.get_user(request.cookies.get(COOKIE_NAME, ""))
        if not user or needs_nickname(user):
            return JSONResponse(None)
        return identity_response(user)

    @app.post("/api/me")
    async def register_nickname(request: Request, payload: dict[str, Any]) -> JSONResponse:
        user = storage.get_user(request.cookies.get(COOKIE_NAME, ""))
        if user and not needs_nickname(user):
            return identity_response(user)
        nickname = payload.get("nickname")
        name = nickname.strip() if isinstance(nickname, str) else ""
        if not re.fullmatch(r"[\w-]{1,20}", name) or re.fullmatch(r"设备-[0-9A-Fa-f]{6}", name):
            raise HTTPException(status_code=400, detail="请输入 1–20 个文字、数字、下划线或连字符，不使用系统设备名格式")
        online_names = {member["name"] for member in await presence.online()}
        if name in online_names:
            raise HTTPException(status_code=409, detail="这个昵称正在被在线成员使用，请换一个")
        return identity_response(storage.save_nickname(user["id"] if user else str(uuid.uuid4()), name))

    @app.get("/api/history")
    async def history(_: Request) -> list[dict[str, Any]]:
        return storage.recent_messages()

    @app.get("/api/online")
    async def online() -> list[dict[str, str]]:
        return await presence.online()

    @app.post("/api/files")
    async def upload_files(request: Request) -> list[dict[str, Any]]:
        sender = storage.get_user(request.cookies.get(COOKIE_NAME, ""))
        if not sender or needs_nickname(sender):
            raise HTTPException(status_code=401, detail="请刷新页面重新加入聊天室")
        encoded_name = request.headers.get("x-file-name")
        if request.headers.get("content-type") != "application/octet-stream" or not encoded_name:
            raise HTTPException(status_code=400, detail="文件请求格式无效，请刷新页面后重试")
        original_name = safe_original_name(unquote(encoded_name))
        limit_error = f"{original_name} 超过单文件 1 GiB 限制"
        declared_length = request.headers.get("content-length")
        if declared_length is not None:
            try:
                declared_size = int(declared_length)
                if declared_size < 0:
                    raise ValueError
            except ValueError:
                raise HTTPException(status_code=400, detail="文件长度无效") from None
            if declared_size > MAX_FILE_BYTES:
                raise HTTPException(status_code=413, detail=limit_error)

        identifier = uuid.uuid4().hex
        temporary = storage.UPLOAD_DIR / f".{identifier}.part"
        target = None
        committed = False
        size = 0
        header = b""
        try:
            output = await run_in_threadpool(temporary.open, "xb")
            try:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise HTTPException(status_code=413, detail=limit_error)
                    if len(header) < 16:
                        header += chunk[:16 - len(header)]
                    if chunk:
                        await run_in_threadpool(output.write, chunk)
            finally:
                await run_in_threadpool(output.close)
            if declared_length is not None and size != declared_size:
                raise HTTPException(status_code=400, detail="文件未完整接收")

            image_info = detect_image(header)
            if image_info:
                file_type, suffix = image_info
            else:
                suffix = Path(original_name).suffix.lower()
                if not re.fullmatch(r"\.[a-z0-9]{1,16}", suffix):
                    suffix = ""
                file_type = mimetypes.guess_type(original_name)[0] or "application/octet-stream"
            file_id = f"{identifier}{suffix}"
            target = storage.UPLOAD_DIR / file_id
            await run_in_threadpool(temporary.replace, target)
            message = await run_in_threadpool(
                storage.add_message,
                sender,
                "",
                [],
                image_url=f"/uploads/{file_id}" if image_info else None,
                image_name=original_name if image_info else None,
                file_id=file_id,
                file_name=original_name,
                file_size=size,
                file_type=file_type,
            )
            committed = True
        except ClientDisconnect:
            raise HTTPException(status_code=400, detail="上传连接已断开") from None
        except OSError:
            raise HTTPException(status_code=500, detail="无法保存文件，请检查服务端磁盘空间和权限") from None
        finally:
            await run_in_threadpool(temporary.unlink, missing_ok=True)
            if target is not None and not committed:
                await run_in_threadpool(target.unlink, missing_ok=True)

        await presence.broadcast({"type": "message", "message": message})
        return [message]

    @app.delete("/api/messages/{message_id}")
    async def delete_own_message(message_id: int, request: Request) -> dict[str, int]:
        sender = storage.get_user(request.cookies.get(COOKIE_NAME, ""))
        if not sender:
            raise HTTPException(status_code=401, detail="请刷新页面重新加入聊天室")
        message = storage.get_message(message_id)
        if not message:
            raise HTTPException(status_code=404, detail="消息不存在")
        if message["sender_id"] != sender["id"]:
            raise HTTPException(status_code=403, detail="只能删除自己发送的消息")
        deleted_ids, file_ids = storage.delete_messages([message_id], sender["id"])
        remove_uploads(file_ids)
        await presence.broadcast({"type": "messages_deleted", "ids": deleted_ids})
        return {"deleted_id": message_id}

    @app.get("/api/files/{file_id}")
    async def download_file(file_id: str) -> FileResponse:
        if not STORED_FILE_ID.fullmatch(file_id):
            raise HTTPException(status_code=404, detail="文件不存在")
        record = storage.get_file_record(file_id)
        path = storage.UPLOAD_DIR / file_id
        if not record or not path.is_file():
            raise HTTPException(status_code=404, detail="文件不存在")
        return FileResponse(
            path,
            filename=record["file_name"],
            media_type="application/octet-stream",
            content_disposition_type="attachment",
        )

    @app.get("/uploads/{file_id}")
    async def preview_image(file_id: str) -> FileResponse:
        if not STORED_FILE_ID.fullmatch(file_id):
            raise HTTPException(status_code=404, detail="图片不存在")
        record = storage.get_image_record(file_id)
        path = storage.UPLOAD_DIR / file_id
        if not record or not path.is_file():
            raise HTTPException(status_code=404, detail="图片不存在")
        media_type = record["file_type"] or mimetypes.guess_type(record["file_name"] or file_id)[0]
        if not media_type or not media_type.startswith("image/"):
            media_type = "application/octet-stream"
        return FileResponse(path, media_type=media_type, content_disposition_type="inline")

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        user = storage.get_user(websocket.cookies.get(COOKIE_NAME, ""))
        if not user or needs_nickname(user):
            await websocket.close(code=1008, reason="请先设置昵称再加入聊天室")
            return
        await websocket.accept()
        await presence.join(user["id"], websocket)
        await presence.broadcast({"type": "presence", "users": await presence.online()})
        try:
            while True:
                payload = await websocket.receive_json()
                if payload.get("type") != "message":
                    continue
                text = str(payload.get("text", "")).strip()
                if not text:
                    continue
                if len(text) > 4000:
                    await websocket.send_json({"type": "error", "message": "消息不能超过 4000 个字符"})
                    continue
                reply_to = None
                if payload.get("reply_to_id") is not None:
                    try:
                        reply_to = storage.get_message(int(payload["reply_to_id"]))
                    except (TypeError, ValueError):
                        reply_to = None
                    if not reply_to:
                        await websocket.send_json({"type": "error", "message": "引用的消息已不存在"})
                        continue
                message = storage.add_message(user, text, extract_mentions(text), reply_to=reply_to)
                await presence.broadcast({"type": "message", "message": message})
        except WebSocketDisconnect:
            pass
        finally:
            left = await presence.leave(user["id"], websocket)
            if left:
                await presence.broadcast({"type": "presence", "users": await presence.online()})

    return app
