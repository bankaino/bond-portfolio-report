"""Excel report: metrics and per-bond table with conditional formatting,
AI summary on a second sheet."""

from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ai_summary import AISummary
from analytics import PortfolioAnalytics

NAVY = "1F3B63"
GRAY = "5A6472"
GREEN = "1E7A46"
RED = "B02E2E"
LIGHT_FILL = PatternFill("solid", fgColor="EEF2F7")
SIG_FILL = PatternFill("solid", fgColor="FFF7ED")
HEADER_FILL = PatternFill("solid", fgColor=NAVY)

TABLE_HEADERS = ["Тикер", "Эмитент", "Рейтинг/Листинг", "Цена",
                 "Δ цены, %", "YTM, %", "Δ YTM, п.п.", "Существенное"]
COLUMN_WIDTHS = [14, 38, 16, 10, 12, 10, 13, 15]


def _portfolio_sheet(ws, analytics: PortfolioAnalytics):
    ws.title = "Портфель"
    ws["A1"] = "Еженедельный отчёт по портфелю облигаций"
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = f"данные на {date.today():%d.%m.%Y}"
    ws["A2"].font = Font(size=10, color=GRAY)

    chg = analytics.avg_ytm_change_pp
    metrics = [
        ("Средняя доходность (YTM), %", analytics.avg_ytm),
        ("Изменение YTM за период, п.п.", chg),
        ("Средняя дюрация, лет", analytics.avg_duration),
        ("Бумаг в портфеле", len(analytics.bonds)),
        ("Существенные движения (>1.5%)", analytics.significant_count),
    ]
    for i, (name, value) in enumerate(metrics, start=4):
        ws.cell(row=i, column=1, value=name).fill = LIGHT_FILL
        cell = ws.cell(row=i, column=2, value=value)
        cell.font = Font(bold=True, color=NAVY)
        cell.fill = LIGHT_FILL
        if isinstance(value, float):
            cell.number_format = "0.00"

    header_row = len(metrics) + 5
    for col, header in enumerate(TABLE_HEADERS, start=1):
        cell = ws.cell(row=header_row, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL

    bonds = analytics.bonds.sort_values("price_change_pct", ascending=False)
    for i, (_, b) in enumerate(bonds.iterrows(), start=header_row + 1):
        significant = bool(b["is_significant"])
        change = b["price_change_pct"]
        values = [b["ticker"], b["issuer"], b["rating"], b["price"], change,
                  b["ytm"], b["ytm_change_pp"], "да" if significant else ""]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=i, column=col, value=value)
            if isinstance(value, float):
                cell.number_format = "+0.00;-0.00;0.00" if col in (5, 7) \
                    else "0.00"
            if significant:
                cell.fill = SIG_FILL
        ws.cell(row=i, column=5).font = Font(
            bold=True, color=GREEN if change > 0 else RED if change < 0
            else GRAY)

    for col, width in enumerate(COLUMN_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)


def _summary_sheet(ws, summary: AISummary):
    ws.title = "AI-резюме"
    ws.column_dimensions["A"].width = 110
    wrap = Alignment(wrap_text=True, vertical="top")

    def add(text, *, bold=False, color=NAVY):
        cell = ws.cell(row=ws.max_row + 1, column=1, value=text)
        cell.font = Font(bold=bold, color=color)
        cell.alignment = wrap

    ws["A1"] = "AI-резюме недели"
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    add(summary.week_summary)
    add("")
    add("Ключевые движения", bold=True)
    for mover in summary.key_movers:
        add(f"{mover['ticker']}: {mover['comment']}")
    add("")
    add("Риски", bold=True)
    for risk in summary.risks:
        add(f"— {risk}")
    add("")
    add("Рекомендация", bold=True)
    add(summary.recommendation, color=GRAY)


def build_xlsx_report(analytics: PortfolioAnalytics, summary: AISummary,
                      out_path) -> None:
    wb = Workbook()
    _portfolio_sheet(wb.active, analytics)
    _summary_sheet(wb.create_sheet(), summary)
    wb.save(out_path)
