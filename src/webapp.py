"""Local web app: pick MOEX bonds into a portfolio, run the analysis pipeline,
browse the archive of generated reports.

Run: .venv/bin/python -m uvicorn webapp:app --app-dir src --port 8321
"""

import datetime as dt
import json
import re
import subprocess
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ai_summary import generate_summary
from analytics import build_portfolio_analytics
from config import DATA_DIR, OUTPUT_DIR, load_settings
from moex import bond_details, load_moex_portfolio, search_bonds
from report_docx import build_docx_report
from report_pptx import build_pptx_report

PORTFOLIO_FILE = DATA_DIR / "portfolio.json"
REPORTS_DIR = OUTPUT_DIR / "reports"
REPORT_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
REPORT_FILES = {"report.pptx", "report.docx"}
MAX_PERIOD_DAYS = 366

app = FastAPI(title="Bond portfolio report")


def read_portfolio() -> list[dict]:
    if PORTFOLIO_FILE.exists():
        return json.loads(PORTFOLIO_FILE.read_text())
    return []


def write_portfolio(items: list[dict]) -> None:
    PORTFOLIO_FILE.write_text(
        json.dumps(items, ensure_ascii=False, indent=2))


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


def _bonds_records(analytics) -> list[dict]:
    cols = ["ticker", "issuer", "rating", "price", "price_change_pct",
            "ytm", "ytm_change_pp", "is_significant"]
    return json.loads(analytics.bonds[cols].to_json(orient="records",
                                                    force_ascii=False))


@app.post("/api/analyze")
def api_analyze(req: AnalyzeRequest):
    portfolio = read_portfolio()
    if not portfolio:
        raise HTTPException(400, "Портфель пуст — добавьте хотя бы одну бумагу")
    date_from, date_till = _resolve_period(req)

    settings = load_settings()
    current, previous, skipped = load_moex_portfolio(
        [b["secid"] for b in portfolio], date_from, date_till)
    if len(current) == 0:
        raise HTTPException(
            502, "Мосбиржа не вернула данных ни по одной бумаге за этот период")

    analytics = build_portfolio_analytics(current, previous)
    try:
        summary = generate_summary(analytics.to_prompt_dict(), settings)
    except RuntimeError as e:
        raise HTTPException(502, str(e))

    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    report_dir = REPORTS_DIR / stamp
    report_dir.mkdir(parents=True, exist_ok=True)
    build_pptx_report(analytics, summary, report_dir / "report.pptx")
    build_docx_report(analytics, summary, report_dir / "report.docx")

    result = {
        "id": stamp,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "date_from": current["trade_date"].min()
        if "trade_date" in current else str(date_from),
        "date_till": current["trade_date"].max()
        if "trade_date" in current else str(date_till),
        "compare_from": str(previous["trade_date"].max()),
        "avg_ytm": analytics.avg_ytm,
        "avg_ytm_change_pp": analytics.avg_ytm_change_pp,
        "avg_duration": analytics.avg_duration,
        "bonds_total": len(analytics.bonds),
        "significant_count": analytics.significant_count,
        "bonds": _bonds_records(analytics),
        "summary": {
            "week_summary": summary.week_summary,
            "key_movers": summary.key_movers,
            "risks": summary.risks,
            "recommendation": summary.recommendation,
        },
        "skipped": skipped,
        "files": [f"/api/reports/{stamp}/report.pptx",
                  f"/api/reports/{stamp}/report.docx"],
    }
    (report_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2))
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


@app.post("/api/open-folder")
def api_open_folder():
    target = REPORTS_DIR if REPORTS_DIR.exists() else OUTPUT_DIR
    subprocess.run(["open", str(target)], check=False)
    return {"ok": True}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static",
                           html=True), name="static")
