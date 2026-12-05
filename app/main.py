"""Панель преподавателя: файл -> Nextcloud -> PostgreSQL -> уведомление в Telegram."""
import os
from urllib.parse import quote

import requests
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse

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


@app.get("/api/files")
def list_files():
    with cursor() as cur:
        cur.execute(
            """SELECT f.id, f.filename, f.cloud_path, f.upload_date, m.subject, m.description
               FROM files f LEFT JOIN file_metadata m ON m.file_id = f.id
               ORDER BY f.id DESC LIMIT 50"""
        )
        rows = cur.fetchall()
    return [
        {"id": r[0], "filename": r[1], "path": r[2], "date": str(r[3]),
         "subject": r[4], "description": r[5]}
        for r in rows
    ]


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
