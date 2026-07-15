"""Telegram Bot API: send the analysis summary and report files."""

import requests

TIMEOUT = 60


class TelegramError(RuntimeError):
    """Bot API answered with ok=false or was unreachable."""


def _call(token: str, method: str, *, files=None, **params) -> dict:
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/{method}",
            data=params, files=files, timeout=TIMEOUT)
        data = response.json()
    except requests.RequestException as e:
        raise TelegramError(f"Telegram недоступен: {e}") from e
    if not data.get("ok"):
        raise TelegramError(data.get("description", "неизвестная ошибка"))
    return data["result"]


def detect_chat_id(token: str) -> dict:
    """Chat id of whoever wrote to the bot last (send the bot any message first)."""
    updates = _call(token, "getUpdates")
    chats = [u["message"]["chat"] for u in updates if "message" in u]
    if not chats:
        raise TelegramError(
            "Бот пока не получал сообщений — напиши ему что-нибудь и повтори")
    chat = chats[-1]
    name = chat.get("first_name") or chat.get("title") or ""
    return {"chat_id": str(chat["id"]), "name": name}


def send_test(token: str, chat_id: str) -> None:
    _call(token, "sendMessage", chat_id=chat_id,
          text="Связь настроена: сюда будут приходить отчёты по портфелю "
               "облигаций.")


def format_summary(result: dict) -> str:
    s = result["summary"]
    chg = result["avg_ytm_change_pp"]
    lines = [
        f"Отчёт по портфелю облигаций · {result['compare_from']} → "
        f"{result['date_till']}",
        "",
        f"Средняя YTM: {result['avg_ytm']}% ({chg:+} п.п.)",
        f"Средняя дюрация: {result['avg_duration']} лет",
        f"Сильные движения: {result['significant_count']} из "
        f"{result['bonds_total']}",
        "",
        s["week_summary"],
        "",
        "Риски:",
        *[f"— {r}" for r in s["risks"]],
        "",
        f"Рекомендация: {s['recommendation']}",
    ]
    if result.get("skipped"):
        lines.append("")
        lines.append("Без данных за период: " + ", ".join(result["skipped"]))
    return "\n".join(lines)


def send_report(token: str, chat_id: str, result: dict, report_dir) -> None:
    _call(token, "sendMessage", chat_id=chat_id, text=format_summary(result))
    for filename in ("report.pptx", "report.docx", "report.xlsx"):
        path = report_dir / filename
        if not path.exists():
            continue
        with open(path, "rb") as f:
            _call(token, "sendDocument", chat_id=chat_id,
                  files={"document":
                         (f"bond_report_{result['id']}{path.suffix}", f)})
