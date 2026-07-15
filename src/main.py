"""Pipeline entry point: data -> analytics -> AI summary -> PPTX + DOCX.

Usage: python src/main.py
Requires .env with OPENROUTER_API_KEY (see .env.example).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_summary import generate_summary
from analytics import build_portfolio_analytics, load_portfolio
from config import DATA_DIR, OUTPUT_DIR, load_settings
from report_docx import build_docx_report
from report_pptx import build_pptx_report
from report_xlsx import build_xlsx_report


def main() -> None:
    settings = load_settings()

    print("1/5 Загрузка данных и расчёт аналитики...")
    current = load_portfolio(DATA_DIR / "bonds_portfolio.csv")
    previous = load_portfolio(DATA_DIR / "bonds_portfolio_prev_week.csv")
    analytics = build_portfolio_analytics(current, previous)
    payload = analytics.to_prompt_dict()
    print(f"    {payload['bonds_total']} бумаг, "
          f"{payload['bonds_with_significant_move']} существенных движений, "
          f"средняя YTM {payload['portfolio_avg_ytm_pct']}% "
          f"({payload['portfolio_avg_ytm_change_pp']:+} п.п.)")

    print(f"2/5 Запрос AI-резюме ({settings.model})...")
    summary = generate_summary(payload, settings)
    print("    " + json.dumps(summary.week_summary, ensure_ascii=False))

    OUTPUT_DIR.mkdir(exist_ok=True)

    pptx_path = OUTPUT_DIR / "weekly_report.pptx"
    print("3/5 Сборка PowerPoint...")
    build_pptx_report(analytics, summary, pptx_path)

    docx_path = OUTPUT_DIR / "weekly_report.docx"
    print("4/5 Сборка Word...")
    build_docx_report(analytics, summary, docx_path)

    xlsx_path = OUTPUT_DIR / "weekly_report.xlsx"
    print("5/5 Сборка Excel...")
    build_xlsx_report(analytics, summary, xlsx_path)

    print(f"Готово: {pptx_path}\n        {docx_path}\n        {xlsx_path}")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(f"Ошибка: {e}")
