#!/bin/bash
# Двойной клик по этому файлу запускает анализатор портфеля облигаций
# и открывает страницу в браузере. Чтобы остановить сервер — закрой
# это окно Терминала (или Ctrl+C).

PROJECT="/Users/artem/Documents/ai генератор отчетов по облигациям/bond-portfolio-report"
PORT=8321
URL="http://127.0.0.1:$PORT"

cd "$PROJECT" || { echo "Не найдена папка проекта: $PROJECT"; exit 1; }

if curl -s --max-time 1 "$URL/api/portfolio" > /dev/null 2>&1; then
    echo "Сервер уже запущен — просто открываю страницу."
    open "$URL"
    exit 0
fi

( sleep 1.5; open "$URL" ) &
echo "Запускаю сервер на $URL (закрой окно, чтобы остановить)..."
exec .venv/bin/python -m uvicorn webapp:app --app-dir src --port "$PORT"
