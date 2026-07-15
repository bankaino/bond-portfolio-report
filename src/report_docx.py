"""Word report: same content as the PPTX version, document layout."""

from datetime import date

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

from ai_summary import AISummary
from analytics import PortfolioAnalytics

NAVY = RGBColor(0x1F, 0x3B, 0x63)
GRAY = RGBColor(0x5A, 0x64, 0x72)
GREEN = RGBColor(0x1E, 0x7A, 0x46)
RED = RGBColor(0xB0, 0x2E, 0x2E)


def _style_base(doc):
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    for level in (1, 2):
        h = doc.styles[f"Heading {level}"]
        h.font.color.rgb = NAVY


def _metrics_section(doc, analytics: PortfolioAnalytics):
    doc.add_heading("Ключевые метрики портфеля", level=1)
    chg = analytics.avg_ytm_change_pp
    rows = [
        ("Средняя доходность (YTM)",
         f"{analytics.avg_ytm:.2f}% ({chg:+.2f} п.п. за неделю)"),
        ("Средняя дюрация", f"{analytics.avg_duration:.2f} лет"),
        ("Бумаг в портфеле", str(len(analytics.bonds))),
        ("Существенные движения (>1.5% по цене)",
         str(analytics.significant_count)),
    ]
    table = doc.add_table(rows=len(rows), cols=2)
    table.style = "Light Grid Accent 1"
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, (name, value) in enumerate(rows):
        table.rows[i].cells[0].text = name
        cell = table.rows[i].cells[1]
        cell.text = value
        cell.paragraphs[0].runs[0].font.bold = True


def _movers_section(doc, analytics: PortfolioAnalytics):
    doc.add_heading("Топ движения недели", level=1)
    movers = analytics.top_gainers + analytics.top_losers
    table = doc.add_table(rows=len(movers) + 1, cols=5)
    table.style = "Light Grid Accent 1"

    headers = ["Тикер", "Эмитент", "Δ цены, %", "Δ YTM, п.п.", "Рейтинг"]
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        cell.paragraphs[0].runs[0].font.bold = True

    for r, m in enumerate(movers, start=1):
        change = m["price_change_pct"]
        values = [m["ticker"], m["issuer"], f"{change:+.2f}",
                  f"{m['ytm_change_pp']:+.2f}", m["rating"]]
        for c, v in enumerate(values):
            cell = table.rows[r].cells[c]
            cell.text = str(v)
            if c == 2:
                run = cell.paragraphs[0].runs[0]
                run.font.bold = True
                run.font.color.rgb = GREEN if change > 0 else RED


def _summary_section(doc, summary: AISummary):
    doc.add_heading("Итоги недели — AI-резюме", level=1)
    doc.add_paragraph(summary.week_summary)

    doc.add_heading("Ключевые движения", level=2)
    for mover in summary.key_movers:
        p = doc.add_paragraph(style="List Bullet")
        p.add_run(f"{mover['ticker']}: ").bold = True
        p.add_run(mover["comment"])

    doc.add_heading("Риски", level=2)
    for risk in summary.risks:
        doc.add_paragraph(risk, style="List Bullet")

    doc.add_heading("Рекомендация", level=2)
    doc.add_paragraph(summary.recommendation)


def build_docx_report(analytics: PortfolioAnalytics, summary: AISummary,
                      out_path) -> None:
    doc = Document()
    _style_base(doc)

    title = doc.add_heading("Еженедельный отчёт по портфелю облигаций", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    meta = doc.add_paragraph(
        f"{len(analytics.bonds)} бумаг в портфеле · данные на "
        f"{date.today():%d.%m.%Y} · демо-проект, данные вымышлены"
    )
    meta.runs[0].font.color.rgb = GRAY
    meta.runs[0].font.size = Pt(10)

    _metrics_section(doc, analytics)
    _movers_section(doc, analytics)
    _summary_section(doc, summary)

    doc.save(out_path)
