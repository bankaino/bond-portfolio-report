"""Excel report builds and contains the expected data (no AI calls)."""

import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from ai_summary import AISummary
from analytics import build_portfolio_analytics
from report_xlsx import build_xlsx_report


def make_frame(rows):
    columns = ["ticker", "issuer", "coupon_rate", "maturity_date",
               "ytm", "duration", "price", "rating"]
    return pd.DataFrame(rows, columns=columns)


def test_xlsx_report_structure(tmp_path):
    current = make_frame([
        ["AAA-01", "Alpha", 10.0, "2027-01-01", 11.0, 2.0, 102.0, "A"],
        ["CCC-03", "Gamma", 14.0, "2026-06-01", 15.0, 1.0, 88.2, "BB"],
    ])
    previous = make_frame([
        ["AAA-01", "Alpha", 10.0, "2027-01-01", 11.5, 2.0, 100.0, "A"],
        ["CCC-03", "Gamma", 14.0, "2026-06-01", 14.2, 1.0, 90.0, "BB"],
    ])
    analytics = build_portfolio_analytics(current, previous)
    summary = AISummary(week_summary="Тихая неделя.",
                        key_movers=[{"ticker": "AAA-01", "comment": "рост"}],
                        risks=["нет"], recommendation="держать")

    out = tmp_path / "report.xlsx"
    build_xlsx_report(analytics, summary, out)

    wb = load_workbook(out)
    assert wb.sheetnames == ["Портфель", "AI-резюме"]
    ws = wb["Портфель"]
    assert ws["B4"].value == analytics.avg_ytm
    header_row = 10
    assert ws.cell(row=header_row, column=1).value == "Тикер"
    # sorted by price change desc: AAA-01 (+2%) first
    assert ws.cell(row=header_row + 1, column=1).value == "AAA-01"
    assert ws.cell(row=header_row + 1, column=8).value == "да"
    assert "Тихая неделя" in wb["AI-резюме"]["A2"].value
