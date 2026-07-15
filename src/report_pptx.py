"""PowerPoint report: title, key metrics, top movers table + chart, AI summary."""

import io
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

from ai_summary import AISummary
from analytics import PortfolioAnalytics

NAVY = RGBColor(0x1F, 0x3B, 0x63)
GRAY = RGBColor(0x5A, 0x64, 0x72)
GREEN = RGBColor(0x1E, 0x7A, 0x46)
RED = RGBColor(0xB0, 0x2E, 0x2E)
LIGHT = RGBColor(0xEE, 0xF2, 0xF7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def _textbox(slide, x, y, w, h, text, size, color=NAVY, bold=False,
             align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def _add_slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])  # blank layout


def _slide_header(slide, title):
    bar = slide.shapes.add_shape(1, 0, 0, SLIDE_W, Inches(0.18))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()
    _textbox(slide, Inches(0.6), Inches(0.35), Inches(12), Inches(0.7),
             title, 28, bold=True)


def _title_slide(prs, analytics: PortfolioAnalytics):
    slide = _add_slide(prs)
    bg = slide.shapes.add_shape(1, 0, 0, SLIDE_W, SLIDE_H)
    bg.fill.solid()
    bg.fill.fore_color.rgb = NAVY
    bg.line.fill.background()
    _textbox(slide, Inches(1), Inches(2.6), Inches(11.3), Inches(1.2),
             "Еженедельный отчёт по портфелю облигаций", 40,
             color=WHITE, bold=True)
    _textbox(slide, Inches(1), Inches(3.9), Inches(11.3), Inches(0.6),
             f"{len(analytics.bonds)} бумаг в портфеле · данные на "
             f"{date.today():%d.%m.%Y}", 18, color=LIGHT)
    _textbox(slide, Inches(1), Inches(6.6), Inches(11.3), Inches(0.5),
             "Демо-проект: данные вымышлены, отчёт сгенерирован автоматически",
             12, color=GRAY)


def _metric_card(slide, x, title, value, note, note_color=GRAY):
    card = slide.shapes.add_shape(1, x, Inches(1.6), Inches(2.85), Inches(2.2))
    card.fill.solid()
    card.fill.fore_color.rgb = LIGHT
    card.line.fill.background()
    _textbox(slide, x + Inches(0.2), Inches(1.75), Inches(2.45), Inches(0.6),
             title, 13, color=GRAY)
    _textbox(slide, x + Inches(0.2), Inches(2.35), Inches(2.45), Inches(0.8),
             value, 30, bold=True)
    _textbox(slide, x + Inches(0.2), Inches(3.15), Inches(2.45), Inches(0.5),
             note, 12, color=note_color)


def _metrics_slide(prs, analytics: PortfolioAnalytics):
    slide = _add_slide(prs)
    _slide_header(slide, "Ключевые метрики портфеля")

    chg = analytics.avg_ytm_change_pp
    chg_note = f"{chg:+.2f} п.п. за неделю"
    chg_color = RED if chg > 0 else GREEN  # rising yield = falling prices

    cards = [
        ("Средняя доходность (YTM)", f"{analytics.avg_ytm:.2f}%",
         chg_note, chg_color),
        ("Средняя дюрация", f"{analytics.avg_duration:.2f}",
         "лет", GRAY),
        ("Бумаг в портфеле", f"{len(analytics.bonds)}",
         "эмитенты вымышлены", GRAY),
        ("Существенные движения", f"{analytics.significant_count}",
         "изменение цены > 1.5%", GRAY),
    ]
    x = Inches(0.6)
    for title, value, note, color in cards:
        _metric_card(slide, x, title, value, note, color)
        x += Inches(3.1)


def _movers_table_slide(prs, analytics: PortfolioAnalytics):
    slide = _add_slide(prs)
    _slide_header(slide, "Топ движения недели")

    movers = analytics.top_gainers + analytics.top_losers
    rows, cols = len(movers) + 1, 5
    table_shape = slide.shapes.add_table(
        rows, cols, Inches(0.6), Inches(1.5), Inches(12.1), Inches(0.5) * rows
    )
    table = table_shape.table
    for i, w in enumerate([1.6, 4.3, 2.2, 2.2, 1.8]):
        table.columns[i].width = Inches(w)

    headers = ["Тикер", "Эмитент", "Δ цены, %", "Δ YTM, п.п.", "Рейтинг"]
    for i, h in enumerate(headers):
        cell = table.cell(0, i)
        cell.text = h
        p = cell.text_frame.paragraphs[0]
        p.font.size = Pt(14)
        p.font.bold = True
        p.font.color.rgb = WHITE
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY

    for r, m in enumerate(movers, start=1):
        change = m["price_change_pct"]
        values = [m["ticker"], m["issuer"], f"{change:+.2f}",
                  f"{m['ytm_change_pp']:+.2f}", m["rating"]]
        for c, v in enumerate(values):
            cell = table.cell(r, c)
            cell.text = str(v)
            p = cell.text_frame.paragraphs[0]
            p.font.size = Pt(13)
            if c == 2:
                p.font.bold = True
                p.font.color.rgb = GREEN if change > 0 else RED

    _textbox(slide, Inches(0.6), Inches(6.7), Inches(12), Inches(0.5),
             f"Топ-{len(analytics.top_gainers)} роста и "
             f"топ-{len(analytics.top_losers)} снижения по изменению цены "
             "за неделю", 12, color=GRAY)


def _movers_chart_png(analytics: PortfolioAnalytics) -> io.BytesIO:
    """Horizontal bar chart of weekly price changes, sorted, movers highlighted."""
    bonds = analytics.bonds.sort_values("price_change_pct")
    changes = bonds["price_change_pct"]
    colors = ["#B02E2E" if v < 0 else "#1E7A46" for v in changes]

    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=150)
    ax.barh(bonds["ticker"], changes, color=colors, height=0.65)
    for sign in (1, -1):
        ax.axvline(sign * 1.5, color="#5A6472", linestyle="--", linewidth=0.8)
    ax.axvline(0, color="#1F3B63", linewidth=1)
    ax.set_xlabel("Изменение цены за неделю, %", fontsize=10, color="#1F3B63")
    ax.tick_params(labelsize=9, colors="#1F3B63")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def _chart_slide(prs, analytics: PortfolioAnalytics):
    slide = _add_slide(prs)
    _slide_header(slide, "Изменение цен по портфелю")
    slide.shapes.add_picture(_movers_chart_png(analytics),
                             Inches(0.9), Inches(1.4), width=Inches(11.5))
    _textbox(slide, Inches(0.9), Inches(6.9), Inches(11.5), Inches(0.4),
             "Пунктир — порог существенного движения ±1.5%", 11, color=GRAY)


def _bullet(tf, text, size=14, color=NAVY, bold=False, first=False):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold
    p.space_after = Pt(8)


def _summary_slide(prs, summary: AISummary):
    slide = _add_slide(prs)
    _slide_header(slide, "Итоги недели — AI-резюме")

    box = slide.shapes.add_textbox(Inches(0.6), Inches(1.4), Inches(12.1),
                                   Inches(5.6))
    tf = box.text_frame
    tf.word_wrap = True

    _bullet(tf, summary.week_summary, size=16, first=True)

    _bullet(tf, "Ключевые движения:", bold=True)
    for mover in summary.key_movers:
        _bullet(tf, f"• {mover['ticker']}: {mover['comment']}")

    _bullet(tf, "Риски:", bold=True)
    for risk in summary.risks:
        _bullet(tf, f"• {risk}")

    _bullet(tf, "Рекомендация:", bold=True)
    _bullet(tf, summary.recommendation, color=GRAY)


def build_pptx_report(analytics: PortfolioAnalytics, summary: AISummary,
                      out_path) -> None:
    prs = Presentation()
    prs.slide_width = Emu(SLIDE_W)
    prs.slide_height = Emu(SLIDE_H)

    _title_slide(prs, analytics)
    _metrics_slide(prs, analytics)
    _movers_table_slide(prs, analytics)
    _chart_slide(prs, analytics)
    _summary_slide(prs, summary)

    prs.save(out_path)
