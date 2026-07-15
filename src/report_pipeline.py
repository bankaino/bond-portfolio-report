"""Shared analysis pipeline and local storage.

Used by both the web app (webapp.py) and the scheduled sender
(send_report.py), so a scheduled run works without the server running.
"""

import datetime as dt
import json

import requests

from ai_summary import generate_verified_summary
from analytics import build_portfolio_analytics
from config import DATA_DIR, OUTPUT_DIR, load_settings
from moex import load_moex_portfolio
from report_docx import build_docx_report
from report_pptx import build_pptx_report
from report_xlsx import build_xlsx_report

PORTFOLIO_FILE = DATA_DIR / "portfolio.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
REPORTS_DIR = OUTPUT_DIR / "reports"

DEFAULT_SETTINGS = {
    "telegram": {"token": "", "chat_id": "", "autosend": False},
    "schedule": {"enabled": False, "weekday": 5, "hour": 18, "minute": 0},
}


class AnalysisError(RuntimeError):
    """Expected pipeline failure with a user-facing message."""


def read_portfolio() -> list[dict]:
    if PORTFOLIO_FILE.exists():
        return json.loads(PORTFOLIO_FILE.read_text())
    return []


def write_portfolio(items: list[dict]) -> None:
    PORTFOLIO_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2))


def read_settings() -> dict:
    stored = (json.loads(SETTINGS_FILE.read_text())
              if SETTINGS_FILE.exists() else {})
    merged = json.loads(json.dumps(DEFAULT_SETTINGS))
    for section, values in stored.items():
        if section in merged and isinstance(values, dict):
            merged[section].update(values)
    return merged


def write_settings(settings: dict) -> None:
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2))


def _bonds_records(analytics) -> list[dict]:
    cols = ["ticker", "issuer", "rating", "price", "price_change_pct",
            "ytm", "ytm_change_pp", "is_significant"]
    return json.loads(analytics.bonds[cols].to_json(orient="records",
                                                    force_ascii=False))


def run_analysis(portfolio: list[dict], date_from: dt.date,
                 date_till: dt.date) -> dict:
    """Full pipeline: MOEX data -> analytics -> AI summary -> PPTX/DOCX in the
    archive. Returns the result dict that is also stored as result.json."""
    if not portfolio:
        raise AnalysisError("Портфель пуст — добавьте хотя бы одну бумагу")

    settings = load_settings()
    try:
        current, previous, skipped = load_moex_portfolio(
            [b["secid"] for b in portfolio], date_from, date_till)
    except requests.RequestException as e:
        raise AnalysisError(f"Мосбиржа не отвечает, попробуйте ещё раз: {e}")
    if len(current) == 0:
        raise AnalysisError(
            "Мосбиржа не вернула данных ни по одной бумаге за этот период")

    analytics = build_portfolio_analytics(current, previous)
    summary, verification = generate_verified_summary(
        analytics.to_prompt_dict(), settings)

    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    report_dir = REPORTS_DIR / stamp
    report_dir.mkdir(parents=True, exist_ok=True)
    build_pptx_report(analytics, summary, report_dir / "report.pptx")
    build_docx_report(analytics, summary, report_dir / "report.docx")
    build_xlsx_report(analytics, summary, report_dir / "report.xlsx")

    result = {
        "id": stamp,
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "date_till": str(current["trade_date"].max()),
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
        "verification": verification,
        "skipped": skipped,
        "files": [f"/api/reports/{stamp}/report.pptx",
                  f"/api/reports/{stamp}/report.docx",
                  f"/api/reports/{stamp}/report.xlsx"],
    }
    (report_dir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2))
    return result
