# EduCloud Platform
Nextcloud (внешний контейнер, порт 8081) + PostgreSQL + Telegram-бот + FastAPI (Docker Compose),
CI/CD и документация на GitHub Pages.

## Запуск
1. `cp .env.example .env`, заполнить значения.
2. `docker compose up -d --build`
3. Панель преподавателя: http://localhost:8000
4. Студент пишет боту `/start` и получает уведомления о новых материалах.
