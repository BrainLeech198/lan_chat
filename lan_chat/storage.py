"""Small SQLite persistence layer for identities and chat messages."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import data_path

STORED_FILE_ID = re.compile(r"^[a-f0-9]{32}(?:\.[a-z0-9]{1,16})?$")

DATA_DIR = data_path()
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "chat.sqlite3"


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def initialize() -> None:
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                text TEXT NOT NULL DEFAULT '',
                image_url TEXT,
                image_name TEXT,
                file_id TEXT,
                file_name TEXT,
                file_size INTEGER,
                file_type TEXT,
                reply_to_id INTEGER,
                reply_to_name TEXT,
                reply_to_text TEXT,
                mentions TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            """
        )
        if any(row["unique"] and row["origin"] == "u" for row in db.execute("PRAGMA index_list(users)")):
            db.execute("ALTER TABLE users RENAME TO users_unique_names")
            db.execute("CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL)")
            db.execute("INSERT INTO users (id, name, created_at) SELECT id, name, created_at FROM users_unique_names")
            db.execute("DROP TABLE users_unique_names")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(messages)")}
        for name, definition in (
            ("file_id", "TEXT"),
            ("file_name", "TEXT"),
            ("file_size", "INTEGER"),
            ("file_type", "TEXT"),
            ("reply_to_id", "INTEGER"),
            ("reply_to_name", "TEXT"),
            ("reply_to_text", "TEXT"),
        ):
            if name not in columns:
                db.execute(f"ALTER TABLE messages ADD COLUMN {name} {definition}")


def get_user(user_id: str) -> dict[str, str] | None:
    with connect() as db:
        row = db.execute("SELECT id, name FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def search_users(query: str = "", limit: int = 500) -> list[dict[str, Any]]:
    pattern = f"%{query}%"
    with connect() as db:
        rows = db.execute(
            """SELECT u.id, u.name, u.created_at,
                      COUNT(DISTINCT m.id) AS message_count,
                      MAX(m.created_at) AS last_message_at
               FROM users u LEFT JOIN messages m ON m.sender_id = u.id
               WHERE u.name LIKE ? OR u.id LIKE ?
               GROUP BY u.id ORDER BY COALESCE(MAX(m.created_at), u.created_at) DESC LIMIT ?""",
            (pattern, pattern, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def rename_user(user_id: str, name: str) -> bool:
    with connect() as db:
        cursor = db.execute("UPDATE users SET name = ? WHERE id = ?", (name, user_id))
        return cursor.rowcount > 0


def delete_user(user_id: str) -> bool:
    with connect() as db:
        cursor = db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return cursor.rowcount > 0


def search_files(query: str = "", limit: int = 500) -> list[dict[str, Any]]:
    pattern = f"%{query}%"
    with connect() as db:
        rows = db.execute(
            """SELECT m.file_id, MAX(m.file_name) AS file_name, MAX(m.file_type) AS file_type,
                      MAX(m.file_size) AS file_size, MAX(m.sender_name) AS sender_name,
                      COUNT(*) AS message_count, MAX(m.created_at) AS created_at
               FROM messages m WHERE m.file_id IS NOT NULL
                 AND (m.file_name LIKE ? OR m.sender_name LIKE ? OR m.file_id LIKE ?)
               GROUP BY m.file_id ORDER BY MAX(m.created_at) DESC LIMIT ?""",
            (pattern, pattern, pattern, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_file_messages(file_id: str) -> tuple[list[int], list[str]]:
    with connect() as db:
        ids = [row["id"] for row in db.execute("SELECT id FROM messages WHERE file_id = ?", (file_id,))]
    return delete_messages(ids)


def admin_stats() -> dict[str, int]:
    with connect() as db:
        messages = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        files = db.execute("SELECT COUNT(DISTINCT file_id) FROM messages WHERE file_id IS NOT NULL").fetchone()[0]
        bytes_used = db.execute("SELECT COALESCE(SUM(file_size), 0) FROM (SELECT file_id, MAX(file_size) file_size FROM messages WHERE file_id IS NOT NULL GROUP BY file_id)").fetchone()[0]
    return {"messages": messages, "users": users, "files": files, "attachment_bytes": bytes_used}


def orphan_file_ids() -> list[str]:
    with connect() as db:
        referenced = {row[0] for row in db.execute("SELECT DISTINCT file_id FROM messages WHERE file_id IS NOT NULL")}
    return [path.name for path in UPLOAD_DIR.iterdir() if path.is_file() and STORED_FILE_ID.fullmatch(path.name) and path.name not in referenced]


def save_nickname(user_id: str, name: str) -> dict[str, str]:
    with connect() as db:
        db.execute(
            """INSERT INTO users (id, name, created_at) VALUES (?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET name = excluded.name""",
            (user_id, name, datetime.now(timezone.utc).isoformat()),
        )
    return {"id": user_id, "name": name}


def add_message(
    sender: dict[str, str],
    text: str,
    mentions: list[str],
    image_url: str | None = None,
    image_name: str | None = None,
    file_id: str | None = None,
    file_name: str | None = None,
    file_size: int | None = None,
    file_type: str | None = None,
    reply_to: dict[str, Any] | None = None,
) -> dict[str, Any]:
    created_at = datetime.now(timezone.utc).isoformat()
    reply_id = reply_to["id"] if reply_to else None
    reply_name = reply_to["sender_name"] if reply_to else None
    reply_text = (reply_to["text"] or reply_to["file_name"] or reply_to["image_name"] or "附件")[:240] if reply_to else None
    with connect() as db:
        cursor = db.execute(
            """INSERT INTO messages
               (sender_id, sender_name, text, image_url, image_name, file_id, file_name,
                file_size, file_type, reply_to_id, reply_to_name, reply_to_text, mentions, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sender["id"], sender["name"], text, image_url, image_name,
                file_id, file_name, file_size, file_type, reply_id, reply_name, reply_text,
                json.dumps(mentions), created_at,
            ),
        )
        message_id = cursor.lastrowid
    return {
        "id": message_id,
        "sender_id": sender["id"],
        "sender_name": sender["name"],
        "text": text,
        "image_url": image_url,
        "image_name": image_name,
        "file_id": file_id,
        "file_name": file_name,
        "file_size": file_size,
        "file_type": file_type,
        "reply_to_id": reply_id,
        "reply_to_name": reply_name,
        "reply_to_text": reply_text,
        "mentions": mentions,
        "created_at": created_at,
    }


def recent_messages(limit: int = 100) -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            """SELECT id, sender_id, sender_name, text, image_url, image_name, file_id,
                      file_name, file_size, file_type, reply_to_id, reply_to_name,
                      reply_to_text, mentions, created_at
               FROM messages ORDER BY id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    result = []
    for row in reversed(rows):
        item = dict(row)
        item["mentions"] = json.loads(item["mentions"])
        result.append(item)
    return result


def get_message(message_id: int) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        return None
    message = dict(row)
    message["mentions"] = json.loads(message["mentions"])
    return message


def search_messages(query: str = "", limit: int = 200, before_id: int | None = None) -> list[dict[str, Any]]:
    conditions = []
    values: list[Any] = []
    if query:
        pattern = f"%{query}%"
        conditions.append("(sender_name LIKE ? OR text LIKE ? OR file_name LIKE ? OR image_name LIKE ?)")
        values.extend([pattern] * 4)
    if before_id is not None:
        conditions.append("id < ?")
        values.append(before_id)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    values.append(limit)
    with connect() as db:
        rows = db.execute(
            f"""SELECT * FROM messages {where} ORDER BY id DESC LIMIT ?""",
            values,
        ).fetchall()
    result = []
    for row in reversed(rows):
        item = dict(row)
        item["mentions"] = json.loads(item["mentions"])
        result.append(item)
    return result


def delete_messages(message_ids: list[int] | None = None, sender_id: str | None = None) -> tuple[list[int], list[str]]:
    with connect() as db:
        if message_ids is None:
            rows = db.execute("SELECT id, file_id, image_url FROM messages").fetchall()
        elif not message_ids:
            return [], []
        else:
            placeholders = ",".join("?" for _ in message_ids)
            query = f"SELECT id, file_id, image_url FROM messages WHERE id IN ({placeholders})"
            values: list[Any] = list(message_ids)
            if sender_id is not None:
                query += " AND sender_id = ?"
                values.append(sender_id)
            rows = db.execute(query, values).fetchall()
        deleted_ids = [row["id"] for row in rows]
        file_ids = {
            row["file_id"] or Path(row["image_url"]).name
            for row in rows
            if row["file_id"] or row["image_url"]
        }
        if message_ids is None:
            db.execute("DELETE FROM messages")
        elif deleted_ids:
            placeholders = ",".join("?" for _ in deleted_ids)
            query = f"DELETE FROM messages WHERE id IN ({placeholders})"
            values = list(deleted_ids)
            if sender_id is not None:
                query += " AND sender_id = ?"
                values.append(sender_id)
            db.execute(query, values)
    return deleted_ids, sorted(file_ids)


def all_messages() -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute("SELECT * FROM messages ORDER BY id").fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["mentions"] = json.loads(item["mentions"])
        result.append(item)
    return result


def get_file_record(file_id: str) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute(
            "SELECT file_name, file_type FROM messages WHERE file_id = ? ORDER BY id DESC LIMIT 1",
            (file_id,),
        ).fetchone()
    return dict(row) if row else None


def get_image_record(file_id: str) -> dict[str, Any] | None:
    image_url = f"/uploads/{file_id}"
    with connect() as db:
        row = db.execute(
            """SELECT file_name, file_type FROM messages
               WHERE file_id = ? AND file_type LIKE 'image/%'
               UNION ALL
               SELECT image_name AS file_name, NULL AS file_type FROM messages
               WHERE image_url = ? LIMIT 1""",
            (file_id, image_url),
        ).fetchone()
    return dict(row) if row else None
