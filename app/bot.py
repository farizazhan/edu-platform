"""EduCloud Telegram-бот: данные из PostgreSQL, уведомления шлёт API."""
import hashlib
import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from db import cursor

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

HOMEWORK = "ЛР01: развернуть Nextcloud + PostgreSQL. Срок выполнения — до 20.12.2026."
# weekday(): понедельник=0 ... воскресенье=6. Источник: univer.kaznu.kz
DAY_NAMES = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
LESSONS = {
    0: ["17:00 — Проблемы информатизации и обучения (лекция), Мадьярова Г. А., ауд. 517",
        "18:00 — то же (семинар)",
        "19:00 — то же (семинар)"],
    1: ["17:00 — Создание и применение системы виртуального обучения (лекция), Керимбаев Н. Н., ауд. 116 а",
        "18:00 — то же (семинар)",
        "19:00 — то же (семинар)"],
    2: ["16:00 — Педагогика высшей школы (лекция), Коныбаева С. С., ауд. 422"],
    3: ["16:00 — История и философия науки (семинар), Курманбек А. А., Сары зал",
        "17:00 — Педагогика высшей школы (семинар), Альчимбаева А. Б., ауд. 422",
        "18:00 — то же (семинар)"],
    4: ["16:00 — История и философия науки (лекция), Аскар Л. Ә., Сары зал",
        "17:00 — Современные проблемы обучения информатике (лекция), Мадьярова Г. А., ауд. 412",
        "18:00 — то же (семинар)",
        "19:00 — то же (семинар)"],
    5: ["12:00 — Основы облачных технологий (лекция), Рахимжанова Л. Б., ауд. 310",
        "13:00 — то же (семинар)",
        "14:00 — то же (семинар)"],
}
TZ = ZoneInfo("Asia/Almaty")


def day_text(d):
    lessons = LESSONS.get(d)
    if not lessons:
        return f"{DAY_NAMES[d]}: занятий нет."
    return f"{DAY_NAMES[d]}:\n" + "\n".join(lessons)


SCHEDULE = "\n\n".join(day_text(d) for d in sorted(LESSONS))


def log_request(chat_id, command):
    """Журнал в access_logs. Идентификатор пользователя в БД — внутренний id, не Telegram ID."""
    try:
        with cursor() as cur:
            cur.execute(
                "INSERT INTO access_logs (user_id, action) "
                "SELECT id, %s FROM users WHERE tg_chat_id = %s",
                (command, chat_id),
            )
    except Exception:
        uid = hashlib.sha256(str(chat_id).encode()).hexdigest()[:12]
        logger.exception("Не удалось записать журнал (%s, %s)", uid, command)


def fmt(rows):
    return "\n".join(f"• {r[0]} ({r[1] or '—'}) — {r[2]:%d.%m.%Y}" for r in rows)


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    with cursor() as cur:
        cur.execute(
            "INSERT INTO users (name, tg_chat_id, role_id) VALUES (%s,%s,3) "
            "ON CONFLICT (tg_chat_id) DO NOTHING",
            (u.full_name, update.effective_chat.id),
        )
    log_request(update.effective_chat.id, "/start")
    await update.effective_message.reply_text(
        "Привет! Я учебный бот EduCloud. Вы подписаны на уведомления о новых материалах.\n\n"
        "/files — последние материалы\n"
        "/find <слово> — поиск\n"
        "/homework — домашнее задание\n"
        "/schedule — расписание\n"
        "/today, /tomorrow — занятия на сегодня и завтра\n"
        "/calendar — расписание и сроки"
    )


async def files(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    with cursor() as cur:
        cur.execute(
            "SELECT f.filename, m.subject, f.upload_date FROM files f "
            "LEFT JOIN file_metadata m ON m.file_id = f.id ORDER BY f.id DESC LIMIT 5"
        )
        rows = cur.fetchall()
    log_request(update.effective_chat.id, "/files")
    await update.effective_message.reply_text(
        "Последние материалы:\n\n" + fmt(rows) if rows else "Материалов пока нет."
    )


async def find(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log_request(update.effective_chat.id, "/find")
    query = " ".join(ctx.args).strip()
    if not query:
        await update.effective_message.reply_text(
            "Напиши слово для поиска.\nНапример: /find облако"
        )
        return
    like = f"%{query}%"
    with cursor() as cur:
        cur.execute(
            "SELECT f.filename, m.subject, f.upload_date FROM files f "
            "LEFT JOIN file_metadata m ON m.file_id = f.id "
            "WHERE f.filename ILIKE %s OR m.subject ILIKE %s OR m.tags ILIKE %s "
            "OR m.description ILIKE %s ORDER BY f.id DESC LIMIT 5",
            (like, like, like, like),
        )
        rows = cur.fetchall()
    await update.effective_message.reply_text(
        "Найденные материалы:\n\n" + fmt(rows) if rows
        else "Ничего не найдено. Попробуй другое слово."
    )


async def homework(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log_request(update.effective_chat.id, "/homework")
    with cursor() as cur:
        cur.execute(
            "SELECT f.filename, m.subject, f.upload_date FROM files f "
            "LEFT JOIN file_metadata m ON m.file_id = f.id "
            "WHERE f.cloud_path LIKE %s ORDER BY f.id DESC LIMIT 1",
            ("%/Лабораторные работы/%",),
        )
        rows = cur.fetchall()
    text = HOMEWORK
    if rows:
        text += "\n\nПоследний файл задания:\n" + fmt(rows)
    await update.effective_message.reply_text(text)


async def schedule(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log_request(update.effective_chat.id, "/schedule")
    await update.effective_message.reply_text(SCHEDULE)


async def today(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log_request(update.effective_chat.id, "/today")
    d = datetime.now(TZ).weekday()
    await update.effective_message.reply_text(day_text(d))


async def tomorrow(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log_request(update.effective_chat.id, "/tomorrow")
    d = (datetime.now(TZ) + timedelta(days=1)).weekday()
    await update.effective_message.reply_text(day_text(d))


async def calendar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    log_request(update.effective_chat.id, "/calendar")
    await update.effective_message.reply_text(f"{SCHEDULE}\n\n{HOMEWORK}")


async def error_handler(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    logger.error("Ошибка при обработке сообщения", exc_info=ctx.error)


def main():
    app = Application.builder().token(os.environ["BOT_TOKEN"]).build()
    for name, fn in [("start", start), ("files", files), ("find", find),
                     ("homework", homework), ("schedule", schedule),
                     ("today", today), ("tomorrow", tomorrow), ("calendar", calendar)]:
        app.add_handler(CommandHandler(name, fn))
    app.add_error_handler(error_handler)
    logger.info("EduCloud бот запущен")
    app.run_polling()


if __name__ == "__main__":
    main()
