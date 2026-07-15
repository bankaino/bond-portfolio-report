"""Headless weekly run for the scheduler (launchd) or manual use.

Analyzes the saved portfolio for the last 7 days, stores the report in the
archive and, if Telegram is configured, sends the summary with both files.

Usage: .venv/bin/python src/send_report.py
"""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_pipeline import (
    REPORTS_DIR,
    AnalysisError,
    read_portfolio,
    read_settings,
    run_analysis,
)
from telegram_bot import TelegramError, send_report


def main() -> None:
    date_till = dt.date.today()
    date_from = date_till - dt.timedelta(days=7)
    print(f"Анализ портфеля за {date_from} → {date_till}...")
    result = run_analysis(read_portfolio(), date_from, date_till)
    print(f"Отчёт сохранён в архиве: {result['id']}")

    telegram = read_settings()["telegram"]
    if telegram["token"] and telegram["chat_id"]:
        send_report(telegram["token"], telegram["chat_id"], result,
                    REPORTS_DIR / result["id"])
        print("Отчёт отправлен в Telegram")
    else:
        print("Telegram не настроен — отправка пропущена")


if __name__ == "__main__":
    try:
        main()
    except (AnalysisError, TelegramError) as e:
        sys.exit(f"Ошибка: {e}")
