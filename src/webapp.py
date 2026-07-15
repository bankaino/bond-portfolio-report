"""Local web app: pick MOEX bonds into a portfolio, run the analysis pipeline,
browse the archive, configure Telegram delivery and a weekly schedule.

Run: .venv/bin/python -m uvicorn webapp:app --app-dir src --port 8321
"""

import datetime as dt
import json
import os
import plistlib
import re
import subprocess
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import OUTPUT_DIR, PROJECT_ROOT
from moex import bond_details, search_bonds
from report_pipeline import (
    REPORTS_DIR,
    AnalysisError,
    read_portfolio,
    read_settings,
    run_analysis,
    write_portfolio,
    write_settings,
)
from telegram_bot import TelegramError, detect_chat_id, send_report, send_test

REPORT_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
REPORT_FILES = {"report.pptx", "report.docx", "report.xlsx"}
MAX_PERIOD_DAYS = 366

PLIST_LABEL = "com.bond-report.weekly"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{PLIST_LABEL}.plist"

app = FastAPI(title="Bond portfolio report")


@app.get("/api/search")
def api_search(q: str):
    if len(q.strip()) < 3:
        return []
    return search_bonds(q.strip())


@app.get("/api/portfolio")
def api_portfolio():
    return read_portfolio()


class AddBond(BaseModel):
    secid: str


@app.post("/api/portfolio")
def api_portfolio_add(body: AddBond):
    items = read_portfolio()
    if any(b["secid"] == body.secid for b in items):
        return items
    details = bond_details(body.secid)
    items.append({"secid": details["secid"],
                  "shortname": details["shortname"],
                  "name": details["name"]})
    write_portfolio(items)
    return items


@app.delete("/api/portfolio/{secid}")
def api_portfolio_remove(secid: str):
    items = [b for b in read_portfolio() if b["secid"] != secid]
    write_portfolio(items)
    return items


class AnalyzeRequest(BaseModel):
    days: int | None = None
    date_from: dt.date | None = None
    date_till: dt.date | None = None


def _resolve_period(req: AnalyzeRequest) -> tuple[dt.date, dt.date]:
    till = req.date_till or dt.date.today()
    date_from = req.date_from or till - dt.timedelta(days=req.days or 7)
    if date_from >= till:
        raise HTTPException(400, "Дата начала должна быть раньше даты конца")
    if (till - date_from).days > MAX_PERIOD_DAYS:
        raise HTTPException(400, "Период не больше года")
    return date_from, till


@app.post("/api/analyze")
def api_analyze(req: AnalyzeRequest):
    date_from, date_till = _resolve_period(req)
    try:
        result = run_analysis(read_portfolio(), date_from, date_till)
    except AnalysisError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))

    telegram = read_settings()["telegram"]
    if telegram["autosend"] and telegram["token"] and telegram["chat_id"]:
        try:
            send_report(telegram["token"], telegram["chat_id"], result,
                        REPORTS_DIR / result["id"])
            result["telegram_sent"] = True
        except TelegramError as e:
            result["telegram_sent"] = False
            result["telegram_error"] = str(e)
    return result


@app.get("/api/reports")
def api_reports():
    if not REPORTS_DIR.exists():
        return []
    items = []
    for result_file in sorted(REPORTS_DIR.glob("*/result.json"), reverse=True):
        data = json.loads(result_file.read_text())
        items.append({
            "id": data["id"],
            "created": data["created"],
            "compare_from": data.get("compare_from"),
            "date_till": data.get("date_till"),
            "bonds_total": data.get("bonds_total"),
            "week_summary": data["summary"]["week_summary"],
            "files": data["files"],
        })
    return items


@app.get("/api/reports/{report_id}/{filename}")
def api_report_file(report_id: str, filename: str):
    if not REPORT_ID_RE.match(report_id) or filename not in REPORT_FILES:
        raise HTTPException(404, "Нет такого файла")
    path = REPORTS_DIR / report_id / filename
    if not path.exists():
        raise HTTPException(404, "Нет такого файла")
    return FileResponse(path, filename=f"bond_report_{report_id}{path.suffix}")


@app.post("/api/reports/{report_id}/send")
def api_report_send(report_id: str):
    if not REPORT_ID_RE.match(report_id):
        raise HTTPException(404, "Нет такого отчёта")
    result_file = REPORTS_DIR / report_id / "result.json"
    if not result_file.exists():
        raise HTTPException(404, "Нет такого отчёта")
    telegram = read_settings()["telegram"]
    if not (telegram["token"] and telegram["chat_id"]):
        raise HTTPException(400, "Сначала настрой Telegram в разделе настроек")
    try:
        send_report(telegram["token"], telegram["chat_id"],
                    json.loads(result_file.read_text()),
                    REPORTS_DIR / report_id)
    except TelegramError as e:
        raise HTTPException(502, f"Telegram: {e}")
    return {"ok": True}


class TelegramSettings(BaseModel):
    token: str = ""
    chat_id: str = ""
    autosend: bool = False


class ScheduleSettings(BaseModel):
    enabled: bool = False
    weekday: int = 5
    hour: int = 18
    minute: int = 0


class Settings(BaseModel):
    telegram: TelegramSettings
    schedule: ScheduleSettings


def _apply_schedule(schedule: ScheduleSettings) -> str:
    """Sync the macOS launchd agent with the schedule settings. The agent runs
    send_report.py directly, so it works even when this server is stopped."""
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{PLIST_LABEL}"],
                   capture_output=True)
    if not schedule.enabled:
        PLIST_PATH.unlink(missing_ok=True)
        return "расписание выключено"

    plist = {
        "Label": PLIST_LABEL,
        "ProgramArguments": [
            str(PROJECT_ROOT / ".venv" / "bin" / "python"),
            str(PROJECT_ROOT / "src" / "send_report.py"),
        ],
        "WorkingDirectory": str(PROJECT_ROOT),
        "StartCalendarInterval": {
            "Weekday": schedule.weekday % 7,  # launchd: 0/7 = Sunday
            "Hour": schedule.hour,
            "Minute": schedule.minute,
        },
        "StandardOutPath": str(OUTPUT_DIR / "schedule.log"),
        "StandardErrorPath": str(OUTPUT_DIR / "schedule.log"),
    }
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(PLIST_PATH, "wb") as f:
        plistlib.dump(plist, f)
    loaded = subprocess.run(
        ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(PLIST_PATH)],
        capture_output=True, text=True)
    if loaded.returncode != 0:
        raise HTTPException(
            500, f"Не удалось включить расписание: {loaded.stderr.strip()}")
    return "расписание включено"


@app.get("/api/settings")
def api_settings():
    return read_settings()


@app.post("/api/settings")
def api_settings_save(settings: Settings):
    status = _apply_schedule(settings.schedule)
    write_settings(settings.model_dump())
    return {"ok": True, "schedule_status": status}


class TokenBody(BaseModel):
    token: str


@app.post("/api/telegram/detect")
def api_telegram_detect(body: TokenBody):
    try:
        return detect_chat_id(body.token.strip())
    except TelegramError as e:
        raise HTTPException(400, str(e))


class TestBody(BaseModel):
    token: str
    chat_id: str


@app.post("/api/telegram/test")
def api_telegram_test(body: TestBody):
    try:
        send_test(body.token.strip(), body.chat_id.strip())
    except TelegramError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/open-folder")
def api_open_folder():
    target = REPORTS_DIR if REPORTS_DIR.exists() else OUTPUT_DIR
    subprocess.run(["open", str(target)], check=False)
    return {"ok": True}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static",
                           html=True), name="static")
