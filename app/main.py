"""Панель преподавателя: файл -> Nextcloud -> PostgreSQL -> уведомление в Telegram."""
import os
from urllib.parse import quote

import requests
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from db import cursor

NC_URL = os.getenv("NEXTCLOUD_URL", "http://nextcloud")
NC_PUBLIC = os.getenv("NEXTCLOUD_PUBLIC_URL", "http://localhost:8080")
NC_USER = os.environ["NEXTCLOUD_USER"]
NC_PASS = os.environ["NEXTCLOUD_PASS"]
BASE = os.getenv("NEXTCLOUD_BASE", "EduCloud")
BOT_TOKEN = os.environ["BOT_TOKEN"]
TEACHER_KEY = os.environ["TEACHER_KEY"]
FOLDERS = {"Лекции", "Лабораторные работы", "Проекты", "Отчёты", "Архив"}

app = FastAPI(title="EduCloud Platform")


@app.get("/")
def index():
    return FileResponse("static/index.html")


DAV = f"{NC_URL}/remote.php/dav/files/{quote(NC_USER)}"


@app.get("/api/files")
def list_files(q: str = ""):
    like = f"%{q}%"
    with cursor() as cur:
        cur.execute(
            """SELECT f.id, f.filename, f.cloud_path, f.upload_date, m.subject, m.description, m.tags
               FROM files f LEFT JOIN file_metadata m ON m.file_id = f.id
               WHERE %s = '' OR f.filename ILIKE %s OR m.subject ILIKE %s
                  OR m.tags ILIKE %s OR m.description ILIKE %s
               ORDER BY f.id DESC LIMIT 100""",
            (q, like, like, like, like),
        )
        rows = cur.fetchall()
    return [
        {"id": r[0], "filename": r[1], "folder": r[2].split("/")[1] if "/" in r[2] else "",
         "date": r[3].strftime("%d.%m.%Y %H:%M"), "subject": r[4], "description": r[5], "tags": r[6]}
        for r in rows
    ]


@app.get("/api/stats")
def stats():
    with cursor() as cur:
        cur.execute("SELECT count(*) FROM files")
        files = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM users WHERE role_id = 3 AND tg_chat_id IS NOT NULL")
        students = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM access_logs WHERE action = 'download'")
        downloads = cur.fetchone()[0]
    return {"files": files, "students": students, "downloads": downloads}


@app.get("/api/logs")
def logs(x_teacher_key: str = Header("")):
    if x_teacher_key != TEACHER_KEY:
        raise HTTPException(401, "Неверный ключ преподавателя")
    with cursor() as cur:
        cur.execute(
            """SELECT l.ts, l.action, u.name, f.filename FROM access_logs l
               LEFT JOIN users u ON u.id = l.user_id
               LEFT JOIN files f ON f.id = l.file_id
               ORDER BY l.log_id DESC LIMIT 40"""
        )
        rows = cur.fetchall()
    return [{"ts": r[0].strftime("%d.%m %H:%M:%S"), "action": r[1], "user": r[2], "file": r[3]} for r in rows]


@app.get("/api/download/{fid}")
def download(fid: int):
    with cursor() as cur:
        cur.execute("SELECT filename, cloud_path FROM files WHERE id = %s", (fid,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Файл не найден")
        cur.execute("INSERT INTO access_logs (file_id, action) VALUES (%s, 'download')", (fid,))
    r = requests.get(f"{DAV}/{quote(row[1])}", auth=(NC_USER, NC_PASS), timeout=120)
    if r.status_code != 200:
        raise HTTPException(502, f"Nextcloud вернул {r.status_code}")
    return Response(
        r.content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(row[0])},
    )


def notify(chat_ids, text):
    sent = 0
    for chat_id in chat_ids:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=15,
        )
        sent += r.ok
    return sent


@app.post("/api/upload")
async def upload(
    file: UploadFile = File(...),
    folder: str = Form("Лекции"),
    subject: str = Form(""),
    tags: str = Form(""),
    description: str = Form(""),
    x_teacher_key: str = Header(""),
):
    if x_teacher_key != TEACHER_KEY:
        raise HTTPException(401, "Неверный ключ преподавателя")
    if folder not in FOLDERS:
        raise HTTPException(400, "Недопустимая папка")

    data = await file.read()
    dav = f"{NC_URL}/remote.php/dav/files/{quote(NC_USER)}"
    auth = (NC_USER, NC_PASS)

    # создаём папки, если их ещё нет (405 = уже существует, это нормально)
    for p in (BASE, f"{BASE}/{folder}"):
        requests.request("MKCOL", f"{dav}/{quote(p)}", auth=auth, timeout=30)

    path = f"{BASE}/{folder}/{file.filename}"
    r = requests.put(f"{dav}/{quote(path)}", data=data, auth=auth, timeout=120)
    if r.status_code not in (200, 201, 204):
        raise HTTPException(502, f"Nextcloud вернул {r.status_code}")

    with cursor() as cur:
        cur.execute("SELECT id FROM users WHERE role_id = 2 ORDER BY id LIMIT 1")
        owner = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO files (filename, cloud_path, owner_id) VALUES (%s,%s,%s) RETURNING id",
            (file.filename, path, owner),
        )
        fid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO file_metadata (file_id, subject, tags, description) VALUES (%s,%s,%s,%s)",
            (fid, subject, tags, description),
        )
        cur.execute(
            "INSERT INTO access_logs (user_id, file_id, action) VALUES (%s,%s,'upload')",
            (owner, fid),
        )
        cur.execute("SELECT tg_chat_id FROM users WHERE tg_chat_id IS NOT NULL AND role_id = 3")
        chats = [row[0] for row in cur.fetchall()]

    link = f"{NC_PUBLIC}/apps/files/?dir=/{quote(BASE)}/{quote(folder)}"
    text = f"📚 Новый материал: {file.filename}\nПапка: {folder}\nПредмет: {subject or '—'}\n{description}\n{link}"
    sent = notify(chats, text)
    return {"ok": True, "file_id": fid, "notified": sent}
