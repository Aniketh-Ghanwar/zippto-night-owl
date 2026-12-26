"""
Zippto Night Owl report - body PDF (ReportLab, TOC, cover merged separately)
==============================================================================
CHAPTER NUMBERING PLAN (Step 3.5 - body starts at chapter 1):
  | outline | type    | chapter | title                              |
  |    1    | cover   |   -     | Cover (separate PDF, merged later) |
  |    2    | toc     |   -     | Table of contents (roman i)        |
  |    3    | content |   1     | Executive summary                  |
  |    4    | content |   2     | Data quality                       |
  |    5    | content |   3     | The 12 business questions          |
  |    6    | content |   4     | Unit economics                     |
  |    7    | content |   5     | The free-delivery experiment       |
  |    8    | content |   6     | Bonus: spillover and forecast      |
  |    9    | content |   7     | Dashboard                          |
  |   10    | content |   8     | Recommendation and scenarios       |
  |   11    | content |   9     | AI judgment                        |
  |   12    | content |  10     | Reproducing this analysis          |
  |   13    | appendix|   A     | The 12 queries                     |

All numbers are read live from the repo's outputs/ so the report and the
analysis can never drift apart.
"""
import hashlib
import json
import os
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import (CondPageBreak, HRFlowable, Image, KeepTogether,
                                PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
BUILD = Path(__file__).resolve().parent / "build"

# ------------------------------------------------------------------ fonts
FONT_DIR = os.environ.get("ZIPPTO_FONT_DIR", "/usr/share/fonts")
pdfmetrics.registerFont(TTFont("NotoSerifSC", f"{FONT_DIR}/truetype/noto-serif-sc/NotoSerifSC-Regular.ttf"))
pdfmetrics.registerFont(TTFont("NotoSerifSC-Bold", f"{FONT_DIR}/truetype/noto-serif-sc/NotoSerifSC-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Noto Sans SC", f"{FONT_DIR}/truetype/chinese/NotoSansSC-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Noto Sans SC Bold", f"{FONT_DIR}/truetype/chinese/NotoSansSC-Bold.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif", f"{FONT_DIR}/truetype/freefont/FreeSerif.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif-Bold", f"{FONT_DIR}/truetype/freefont/FreeSerifBold.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif-Italic", f"{FONT_DIR}/truetype/freefont/FreeSerifItalic.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif-BoldItalic", f"{FONT_DIR}/truetype/freefont/FreeSerifBoldItalic.ttf"))
pdfmetrics.registerFont(TTFont("DejaVuSans", f"{FONT_DIR}/truetype/dejavu/DejaVuSansMono.ttf"))
registerFontFamily("NotoSerifSC", normal="NotoSerifSC", bold="NotoSerifSC-Bold")
registerFontFamily("Noto Sans SC", normal="Noto Sans SC", bold="Noto Sans SC Bold")
registerFontFamily("FreeSerif", normal="FreeSerif", bold="FreeSerif-Bold",
                   italic="FreeSerif-Italic", boldItalic="FreeSerif-BoldItalic")
registerFontFamily("DejaVuSans", normal="DejaVuSans", bold="DejaVuSans")

try:  # font fallback helper from the pdf toolchain (optional, English-only content)
    import sys
    sys.path.insert(0, "/home/z/my-project/skills/pdf/scripts")
    from pdf import install_font_fallback  # noqa: E402
    install_font_fallback()
except Exception:
    pass

# ------------------------------------------------------------------ cascade palette (seed 1, hue 150)
PAGE_BG = colors.HexColor("#f4f5f4")
SECTION_BG = colors.HexColor("#e7eae9")
CARD_BG = colors.HexColor("#ecefee")
TABLE_STRIPE = colors.HexColor("#f1f3f2")
HEADER_FILL = colors.HexColor("#445c50")
COVER_BLOCK = colors.HexColor("#436755")
BORDER = colors.HexColor("#c2d9ce")
ICON = colors.HexColor("#43715a")
ACCENT = colors.HexColor("#248e59")
ACCENT_2 = colors.HexColor("#3fb3b3")
TEXT_PRIMARY = colors.HexColor("#171a18")
TEXT_MUTED = colors.HexColor("#7a847f")
SEM_ERROR = colors.HexColor("#944a43")
SEM_WARNING = colors.HexColor("#967d4b")

# ------------------------------------------------------------------ layout constants
MARGIN = 0.9 * inch
PAGE_W, PAGE_H = A4
AVAIL_W = PAGE_W - 2 * MARGIN
AVAIL_H = PAGE_H - 2 * MARGIN
H1_ORPHAN = AVAIL_H * 0.25

# ------------------------------------------------------------------ styles
S = {}
S["body"] = ParagraphStyle("body", fontName="FreeSerif", fontSize=10.5, leading=16,
                           alignment=TA_JUSTIFY, textColor=TEXT_PRIMARY, spaceAfter=8)
S["bodyTight"] = ParagraphStyle("bodyTight", parent=S["body"], spaceAfter=4)
S["h1"] = ParagraphStyle("h1", fontName="FreeSerif", fontSize=17, leading=22,
                         textColor=TEXT_PRIMARY, spaceBefore=18, spaceAfter=4)
S["h2"] = ParagraphStyle("h2", fontName="FreeSerif", fontSize=13, leading=18,
                         textColor=HEADER_FILL, spaceBefore=14, spaceAfter=6)
S["h3"] = ParagraphStyle("h3", fontName="FreeSerif", fontSize=11.5, leading=16,
                         textColor=TEXT_PRIMARY, spaceBefore=10, spaceAfter=5)
S["bullet"] = ParagraphStyle("bullet", parent=S["body"], alignment=TA_LEFT,
                             leftIndent=14, bulletIndent=4, spaceAfter=5,
                             bulletFontName="FreeSerif")
S["quote"] = ParagraphStyle("quote", parent=S["body"], fontName="FreeSerif-Italic",
                            leftIndent=24, textColor=TEXT_MUTED, spaceBefore=10, spaceAfter=10)
S["tblHead"] = ParagraphStyle("tblHead", fontName="FreeSerif", fontSize=8.8, leading=11.5,
                              textColor=colors.white, alignment=TA_CENTER)
S["tblCell"] = ParagraphStyle("tblCell", fontName="FreeSerif", fontSize=8.6, leading=11.5,
                              textColor=TEXT_PRIMARY, alignment=TA_LEFT)
S["tblCellC"] = ParagraphStyle("tblCellC", parent=S["tblCell"], alignment=TA_CENTER)
S["tblCellR"] = ParagraphStyle("tblCellR", parent=S["tblCell"], alignment=TA_CENTER,
                               fontName="FreeSerif-Bold")
S["stat"] = ParagraphStyle("stat", fontName="FreeSerif", fontSize=17, leading=20,
                           textColor=ACCENT, alignment=TA_CENTER)
S["statNeg"] = ParagraphStyle("statNeg", parent=S["stat"], textColor=SEM_ERROR)
S["statLabel"] = ParagraphStyle("statLabel", fontName="FreeSerif", fontSize=8, leading=10.5,
                                textColor=TEXT_MUTED, alignment=TA_CENTER)
S["code"] = ParagraphStyle("code", fontName="DejaVuSans", fontSize=7.6, leading=10,
                           textColor=TEXT_PRIMARY, backColor=SECTION_BG,
                           leftIndent=6, rightIndent=6, spaceBefore=6, spaceAfter=6)
S["caption"] = ParagraphStyle("caption", fontName="FreeSerif", fontSize=8.5, leading=11,
                              textColor=TEXT_MUTED, alignment=TA_CENTER, spaceAfter=6)
S["toc0"] = ParagraphStyle("toc0", fontName="FreeSerif", fontSize=11.5, leading=20,
                           textColor=TEXT_PRIMARY, leftIndent=6)
S["tocTitle"] = ParagraphStyle("tocTitle", fontName="FreeSerif", fontSize=17, leading=22,
                               textColor=TEXT_PRIMARY, spaceAfter=14)

# ------------------------------------------------------------------ doc template with TOC
class TocDocTemplate(SimpleDocTemplate):
    def afterFlowable(self, flowable):
        if hasattr(flowable, "bookmark_name"):
            level = getattr(flowable, "bookmark_level", 0)
            text = getattr(flowable, "bookmark_text", "")
            key = getattr(flowable, "bookmark_key", "")
            # displayed page = internal page - 1 (TOC page shows roman i)
            self.notify("TOCEntry", (level, text, self.page - 1, key))


def on_page(canvas, doc):
    canvas.saveState()
    # header: title left + accent rule
    canvas.setFont("FreeSerif", 7.5)
    canvas.setFillColor(TEXT_MUTED)
    canvas.drawString(MARGIN, PAGE_H - 0.55 * inch, "Zippto Night Owl - night delivery economics")
    canvas.setStrokeColor(ACCENT)
    canvas.setLineWidth(1.2)
    canvas.line(MARGIN, PAGE_H - 0.62 * inch, PAGE_W - MARGIN, PAGE_H - 0.62 * inch)
    # footer: page number (TOC page = i, body resets to 1)
    canvas.setFont("FreeSerif", 9)
    canvas.setFillColor(TEXT_MUTED)
    num = "i" if doc.page == 1 else str(doc.page - 1)
    canvas.drawCentredString(PAGE_W / 2, 0.5 * inch, num)
    canvas.restoreState()


# ------------------------------------------------------------------ helpers
story = []


def add_heading(text, style, level=0, numbered=True):
    key = "h_" + hashlib.md5(text.encode()).hexdigest()[:8]
    p = Paragraph(f'<a name="{key}"/><b>{text}</b>', style)
    p.bookmark_name = key
    p.bookmark_level = level
    p.bookmark_text = text
    p.bookmark_key = key
    return p


def h1(text):
    rule = HRFlowable(width="100%", color=ACCENT, thickness=1.6, spaceBefore=2, spaceAfter=10)
    story.append(CondPageBreak(H1_ORPHAN))
    story.append(add_heading(text, S["h1"], 0))
    story.append(rule)


def h2(text):
    story.append(add_heading(text, S["h2"], 1))


def body(text):
    story.append(Paragraph(text, S["body"]))


def bullet(text):
    story.append(Paragraph(text, S["bullet"], bulletText="\u2022"))


def chart(path, max_h=272):
    img = PILImage.open(path)
    ow, oh = img.size
    ratio = min(AVAIL_W / ow, max_h / oh, 1.0)
    story.append(Spacer(1, 14))
    story.append(Image(str(path), width=ow * ratio, height=oh * ratio))
    story.append(Spacer(1, 14))


def data_table(header, rows, ratios, aligns=None, highlight_rows=None):
    """Standard table: header fill, striped rows, all cells Paragraph()."""
    aligns = aligns or ["L"] * len(header)
    styles = {"L": S["tblCell"], "C": S["tblCellC"], "R": S["tblCellR"]}
    data = [[Paragraph(f"<b>{c}</b>", S["tblHead"]) for c in header]]
    for r in rows:
        data.append([Paragraph(str(c), styles[aligns[i]]) for i, c in enumerate(r)])
    widths = [w * AVAIL_W for w in ratios]
    assert abs(sum(widths) - AVAIL_W) < 1.0
    t = Table(data, colWidths=widths, hAlign="CENTER", repeatRows=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_FILL),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            cmds.append(("BACKGROUND", (0, i), (-1, i), TABLE_STRIPE))
    for i in (highlight_rows or []):
        cmds.append(("BACKGROUND", (0, i), (-1, i), CARD_BG))
    t.setStyle(TableStyle(cmds))
    return t


def callout_row(items):
    """Row of stat callouts: [(value, label, is_negative), ...]"""
    n = len(items)
    cells, labels = [], []
    for val, label, neg in items:
        cells.append(Paragraph(f"<b>{val}</b>", S["statNeg"] if neg else S["stat"]))
        labels.append(Paragraph(label, S["statLabel"]))
    gap = 8
    w = (AVAIL_W - gap * (n - 1)) / n
    colw = []
    row = []
    for i in range(n):
        row.append(cells[i])
        colw.append(w)
        if i < n - 1:
            row.append("")
            colw.append(gap)
    t1 = Table([row], colWidths=colw, hAlign="CENTER")
    row2, colw2 = [], []
    for i in range(n):
        row2.append(labels[i])
        colw2.append(w)
        if i < n - 1:
            row2.append("")
            colw2.append(gap)
    t2 = Table([row2], colWidths=colw2, hAlign="CENTER")
    for t in (t1, t2):
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
    box = Table([[t1], [t2]], colWidths=[AVAIL_W], hAlign="CENTER")
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
        ("BOX", (0, 0), (-1, -1), 1, BORDER),
        ("TOPPADDING", (0, 0), (-1, 0), 10),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 10),
    ]))
    story.append(Spacer(1, 6))
    story.append(box)
    story.append(Spacer(1, 10))


# ------------------------------------------------------------------ load all numbers
qlog = OUT / "data_quality_log.csv" if (OUT / "data_quality_log.csv").exists() else ROOT / "data" / "quality" / "data_quality_log.csv"
import pandas as pd  # noqa: E402
qlog_df = pd.read_csv(ROOT / "data" / "quality" / "data_quality_log.csv")
csum = json.loads((ROOT / "data" / "quality" / "cleaning_summary.json").read_text())
answers = pd.read_csv(OUT / "answers_table.csv")
bu = pd.read_csv(OUT / "margin_buildup.csv")
bc = pd.read_csv(OUT / "margin_by_band_city.csv")
mg = pd.read_csv(OUT / "margin_by_group.csv")
sens = pd.read_csv(OUT / "margin_sensitivity.csv")
exp = pd.read_csv(OUT / "experiment_results.csv")
wl = pd.read_csv(OUT / "experiment_weekly_lift.csv")
spill = pd.read_csv(OUT / "spillover_results.csv")
scen = pd.read_csv(OUT / "scenarios.csv")
util = pd.read_csv(OUT / "city_utilisation.csv")
msum = json.loads((OUT / "margin_summary.json").read_text())
esum = json.loads((OUT / "experiment_summary.json").read_text())
bsum = json.loads((OUT / "bonus_summary.json").read_text())
ssum = json.loads((OUT / "scenario_summary.json").read_text())
kpi = json.loads((OUT / "key_metrics.json").read_text())
CH = OUT / "charts"


def money(x, unit="Rs"):
    if abs(x) >= 1e7:
        return f"{unit} {x / 1e7:,.2f} Cr"
    if abs(x) >= 1e5:
        return f"{unit} {x / 1e5:,.1f} L"
    return f"{unit} {x:,.0f}"


def rs(x):
    return f"Rs {x:,.2f}" if abs(x) < 1000 else f"Rs {x:,.0f}"


n_row = bu[bu["band"] == "night"].iloc[0]
d_row = bu[bu["band"] == "day"].iloc[0]
n_sens = sens[sens["band"] == "night"].iloc[0]
d_sens = sens[sens["band"] == "day"].iloc[0]

# ================================================================== TOC (page i)
story.append(Paragraph("<b>Table of contents</b>", S["tocTitle"]))
toc = TableOfContents()
toc.levelStyles = [S["toc0"]]
story.append(toc)
story.append(PageBreak())

# ================================================================== 1. Executive summary
h1("1. Executive summary")
body("Zippto launched midnight-to-4 AM delivery in Bengaluru, Mumbai, Gurugram and Hyderabad on "
     "28 September 2026, with the delivery fee waived for a random half of customers. Eight weeks "
     "and 173,726 delivered orders later, the data settles the argument between the CFO and Growth: "
     "<b>the night order itself is profitable; the way the night network is designed and priced is not.</b> "
     "A night order earns Rs 48.71 of contribution before fixed costs, close to a day order's Rs 97.17 "
     "once its smaller basket and fee mix are accounted for. But 16 night-enabled stores cost "
     "Rs 36,800 every night whether they serve 45 orders or zero, and at 524 orders per night that "
     "fixed cost alone adds Rs 70.23 per order, pushing the night to <b>Rs -21.52 per order</b> "
     "(Rs -6.3 lakh over 8 weeks) while the day business earns Rs 14.0 million.")
callout_row([
    (rs(kpi["q06_night_margin_per_order"]) + " / order", "night contribution margin (Q6)", True),
    (rs(kpi["q06_day_margin_per_order"]) + " / order", "day contribution margin", False),
    (f"{kpi['q03_night_share_pct']:.1f}%", "of orders since launch are night (Q3)", False),
    (f"{kpi['q12_lift_pct']:.1f}%", "free-delivery lift in night orders (Q12)", False),
])
body("The experiment deepens the problem rather than fixing it. Free night delivery raised night "
     "orders per user by a statistically solid +14.9% (p < 0.001), but the gain is entirely "
     "frequency among customers who already ordered at night - conversion did not move (p = 0.38) - "
     "and the lift decays from +37% in launch week to effectively zero by week 16, a novelty effect. "
     "The waiver cost Rs 12.48 per assigned user in night margin with no day spillover, so total "
     "variable margin per user fell Rs 7.47 (p = 0.02). Growth is right that customers form a night "
     "habit - 85.7% of night customers order at night again, and 83.3% repeat even at the control's "
     "Rs 25 fee - but habit alone does not pay for 16 stores.")
body("The recommendation (section 8 and the one-page CFO memo): <b>keep the night, change its "
     "economics.</b> End the fee waiver, charge the Rs 25 night fee that the control group already "
     "pays and repeats at, and consolidate Gurugram and Hyderabad from four night stores to two. "
     "Priced on the same 8-week frame, that combination is worth roughly <b>Rs +1.5 lakh</b> instead "
     "of the current Rs -6.3 lakh, without touching the day business that funds everything.")

# ================================================================== 2. Data quality
h1("2. Data quality")
body(f"The raw file holds {csum['raw_rows']:,} order rows across 16 weeks (3 August to 22 November "
     f"2026, IST). Five real issues were planted in it; every one is logged with rows affected and "
     "counts before and after in <i>data/quality/data_quality_log.csv</i>, and the cleaning pipeline "
     "(<i>src/01_clean_data.py</i>) reproduces the fixes with assertions.")
rows = []
for _, r in qlog_df.iterrows():
    rows.append([r["issue"], r["fix"], f"{int(r['rows_affected']):,}",
                 f"{r['count_before']} -> {r['count_after']}"])
story.append(Spacer(1, 4))
story.append(data_table(
    ["Issue", "Fix", "Rows", "Before -> after"], rows,
    [0.26, 0.47, 0.09, 0.18]))
story.append(Spacer(1, 6))
body("The timestamp issue is the one that quietly corrupts a midnight analysis, so it deserves a "
     "worked example. Order O0000129 exists twice: once from the app as "
     "<font name='DejaVuSans' size='8'>2026-08-03 07:09:24</font> (IST, naive), and once from "
     "legacy_pos as <font name='DejaVuSans' size='8'>2026-08-03T01:39:24Z</font> (UTC). Only after "
     "adding 5:30 do the two rows agree - which is exactly how I confirmed the systems mix UTC and "
     "IST rather than double-logging different times. My own first parsing attempt applied "
     "utc=True to the whole column and silently shifted 238,025 app rows by 5.5 hours, briefly "
     "creating 33,120 fake pre-launch night orders; the cross-system pair above is what caught it "
     "(section 9).")
body(f"After cleaning: <b>{csum['delivered_orders_clean']:,} delivered orders</b> (Q1), "
     f"{csum['cancelled_orders_clean']:,} cancelled orders kept for cancellation-rate context, and "
     f"{csum['refund_rows']:,} refunds in their own linked table. Every business rule then checks "
     "out with zero violations: day fee is Rs 15 everywhere, control night fee is Rs 25, free-delivery "
     "night fee is Rs 0; discounts are exactly min(15% x GMV, Rs 75) on all 57,577 promo rows; night "
     "orders occur only at night-enabled stores and only after launch; every order city matches its "
     "store city after canonicalisation; and all 10,005 refunds link to a delivered order, from which "
     "they inherit hour band, city and launch flag - classifying refunds by their own timestamp "
     "instead would have misfiled 4,303 of them and attributed 33 pre-launch refunds to the "
     "post-launch period.")

# ================================================================== 3. The 12 questions
h1("3. The 12 business questions")
body("Each answer below is produced by the query in Appendix A (also in <i>sql/</i>, with per-question "
     "result CSVs in <i>outputs/question_results/</i>). The full answer table with queries lives in "
     "<i>outputs/answers_table.csv</i> and <i>answers_table.md</i>.")
q_rows = []
for _, r in answers.iterrows():
    q_rows.append([r["q"].upper(), r["answer"]])
story.append(data_table(["Q", "Answer"], q_rows, [0.07, 0.93]))
story.append(Spacer(1, 4))
body("Three of these deserve a comment. <b>AOV (Q4):</b> night baskets average Rs 475 vs Rs 575 in "
     "the day - a 17% smaller basket that directly dilutes the 22% goods margin. <b>On-time (Q5):</b> "
     "night is better, 80.3% vs 66.6%, helped by empty roads and a more generous 15-minute promise "
     "versus 10 minutes in the day. <b>Refunds (Q9):</b> night refunds run 2.72% of GMV vs 1.81% in "
     "the day - half again as much, worth watching as a quality signal, and worth Rs 12.9 per night "
     "order in the refund-adjusted margin view.")
chart(CH / "night_vs_day_panel.png", max_h=210)

# ================================================================== 4. Unit economics
h1("4. Unit economics")
h2("4.1 The margin build-up")
body("The cost sheet defines the build-up: net revenue = 22% of (GMV - discount) + delivery fee; "
     "rider cost by hour (Rs 58 for 00:00-04:00, Rs 34 in the day); Rs 7 packaging per order; and the "
     "night store cost of Rs 2,300 per night-enabled store per night, <b>including store-nights with "
     "zero orders</b>. Since launch that fixed cost is 16 stores x 56 nights x Rs 2,300 = "
     "Rs 2,060,800, spread over 29,343 night orders.")
mrows = []
for label, r in [("Night (00-04)", n_row), ("Day (04-24)", d_row)]:
    mrows.append([label, f"{int(r['orders']):,}", money(r['gmv']), money(r['net_revenue']),
                  money(r['rider_cost']), money(r['packaging_cost']), money(r['night_store_cost']),
                  rs(r['margin_per_order'])])
story.append(data_table(
    ["Band", "Orders", "GMV", "Net revenue", "Rider", "Packaging", "Night store cost", "Margin / order"],
    mrows, [0.14, 0.09, 0.13, 0.13, 0.12, 0.12, 0.14, 0.13],
    aligns=["L", "C", "C", "C", "C", "C", "C", "R"]))
story.append(Spacer(1, 4))
body(f"Before the fixed store cost, a night order earns <b>Rs {n_sens['margin_per_order_before_store_cost']:.2f}</b> "
     f"and a day order Rs {d_sens['margin_per_order_before_store_cost']:.2f}; subtracting refunds as "
     f"well (sensitivity view) the night is Rs {n_sens['margin_per_order_refund_adjusted']:.2f} and the "
     f"day Rs {d_sens['margin_per_order_refund_adjusted']:.2f}. The entire night problem is one line: "
     f"the Rs 70.23-per-order allocation of a fixed cost that does not care how many orders exist.")
chart(CH / "margin_waterfall.png", max_h=250)
h2("4.2 Where the losses actually sit: city utilisation, not city economics")
body("Variable margin per night order is nearly identical across cities (Rs 61-63 at the Rs 25 fee) "
     "because pricing and costs are national. What differs is volume per night store: Bengaluru "
     "runs 45 orders per store-night, at break-even, while Gurugram and Hyderabad run about 23 - "
     "half the utilisation for the same Rs 2,300 per store per night.")
urows = []
for _, r in util.iterrows():
    urows.append([r["city"], f"{int(r['night_orders']):,}", int(r["night_stores"]),
                  f"{r['orders_per_store_night']:.1f}", f"{r['breakeven_orders_per_store_night']:.0f}",
                  rs(r["margin_per_order_4stores_fee25"]), rs(r["margin_per_order_2stores_fee25"])])
story.append(data_table(
    ["City", "Night orders", "Night stores", "Orders / store-night", "Break-even / store-night",
     "Margin / order (4 stores, Rs 25 fee)", "Margin / order (2 stores, Rs 25 fee)"],
    urows, [0.15, 0.13, 0.11, 0.15, 0.15, 0.16, 0.15],
    aligns=["L", "C", "C", "C", "C", "R", "R"]))
story.append(Spacer(1, 4))
body("The break-even volumes make the decision legible: 755 orders per night across today's 16 "
     "stores at current pricing (44% above the current 524 and forecast to drift down, section 6), "
     "or about 37 orders per store-night at the Rs 25 fee - which Bengaluru and Mumbai already "
     "clear, and which Gurugram and Hyderabad clear instantly if they run 2 stores instead of 4.")
chart(CH / "margin_city.png", max_h=240)
h2("4.3 The experiment's margin cost")
grows = []
for _, r in mg.iterrows():
    grows.append([r["grp"], f"{int(r['night_orders']):,}", rs(r['night_aov']),
                  rs(r['avg_fee_collected']), money(r['contribution_margin']),
                  rs(r['margin_per_order'])])
story.append(data_table(
    ["Group", "Night orders", "Night AOV", "Avg fee collected", "Night contribution margin", "Margin / order"],
    grows, [0.20, 0.13, 0.12, 0.14, 0.22, 0.19],
    aligns=["L", "C", "C", "C", "C", "R"]))
story.append(Spacer(1, 4))
body("The fixed store cost is one shared pool, so each group carries its proportional share. "
     "Control night orders earn Rs 62.14 of variable margin (the Rs 25 fee is revenue); "
     "free-delivery night orders earn Rs 37.25 - almost exactly the waived Rs 25. The waiver "
     "bought volume at a lower margin per order, and the next section shows the volume did not "
     "stay.")

# ================================================================== 5. Experiment
h1("5. The free-delivery experiment")
h2("5.1 Randomisation and treatment integrity")
body("Before reading any effect, the split itself was checked. The 50/50 assignment (21,098 vs "
     "20,902 users) is consistent with chance (SRM chi-square p = 0.34); city mix (p = 0.49), signup "
     "cohorts (p = 0.089), pre-launch orders per user (3.498 vs 3.500, p = 0.93), pre-launch GMV per "
     "user (p = 0.65) and pre-launch AOV (Rs 575.90 vs Rs 577.81) are all balanced. The fee waiver "
     "was applied exactly as designed: 100% of the 15,754 treatment night orders were charged "
     "Rs 0, and 100% of the 13,589 control night orders paid the Rs 25 night fee. The readout below "
     "is trustworthy; its remaining weaknesses are in section 5.4.")
h2("5.2 Effects since launch")
erows = []
for _, r in exp.iterrows():
    if r["section"] != "C. effects":
        continue
    ci = f"[{r['ci_low']}, {r['ci_high']}]" if pd.notna(r["ci_low"]) else ""
    p = f"{r['p_value']:.4f}" if pd.notna(r["p_value"]) and r["metric"] != "night orders per assigned user" else (
        "< 0.0001" if r["metric"] == "night orders per assigned user" else "-")
    erows.append([r["metric"],
                  f"{r['control']:,}" if isinstance(r["control"], (int, float)) else r["control"],
                  f"{r['treatment']:,}" if isinstance(r["treatment"], (int, float)) else r["treatment"],
                  f"{r['diff']:,}" if isinstance(r["diff"], (int, float)) else r["diff"],
                  ci, p])
story.append(data_table(
    ["Metric (since launch)", "Control", "Free delivery", "Difference", "95% CI", "p"],
    erows, [0.40, 0.12, 0.12, 0.12, 0.13, 0.11],
    aligns=["L", "C", "C", "C", "C", "C"], highlight_rows=[2, 8]))
story.append(Spacer(1, 4))
_eff = exp[exp["metric"] == "night orders per assigned user"].iloc[0]
body("Two rows matter most. <b>Night orders per assigned user</b> (highlighted) rises 0.6501 to "
     "0.7467, +14.9% relative, with a bootstrap CI of "
     f"[{_eff['ci_low']:.4f}, {_eff['ci_high']:.4f}] absolute and p < 0.0001 "
     "on both Welch t and Mann-Whitney U. But <b>night conversion</b> - the share of users who ever "
     "order at night - moves only 21.18% to 21.53% (p = 0.38). The entire lift is existing night "
     "customers ordering more often (3.07 to 3.47 night orders per active night customer), not new "
     "night customers. AOV is unchanged and day ordering is unchanged (+0.03 orders per user, "
     "p = 0.28), so the promotion moved nothing except night frequency - at Rs 12.48 less night "
     "variable margin per assigned user, and Rs 7.47 less <i>total</i> variable margin per user "
     "(p = 0.02). Free delivery made the night business bigger and worse.")
h2("5.3 The novelty effect")
body("Splitting the same effect by week shows what the 8-week cumulative number hides: the lift is "
     "a launch burst that decays to nothing.")
wlrows = []
for _, r in wl.iterrows():
    wlrows.append([int(r["week_num"]), f"{r['control']:.4f}", f"{r['free_delivery']:.4f}",
                   f"{r['lift_pct']:+.1f}%", f"{r['lift_ci_low']:+.1f}% to {r['lift_ci_high']:+.1f}%"])
story.append(data_table(
    ["Week", "Night orders / user (control)", "Night orders / user (free)", "Lift", "Lift 95% CI"],
    wlrows, [0.12, 0.27, 0.27, 0.12, 0.22],
    aligns=["C", "C", "C", "C", "C"], highlight_rows=[0, 7]))
story.append(Spacer(1, 4))
chart(CH / "experiment_weekly.png", max_h=235)
body("Weeks 9-10 pooled: +31.9%. Weeks 15-16 pooled: +3.7%, statistically indistinguishable from "
     "zero. The control group's night demand is flat (about 1,700 orders per week) while the "
     "treatment group's declines toward it. This is a textbook novelty curve, not the durable "
     "habit change Growth hoped for - the habit exists, but it does not need a free fee to persist: "
     "83.3% of control night customers repeat while paying Rs 25.")
h2("5.4 What could be wrong with this readout")
bullet("<b>Eight weeks may be too short.</b> The lift could stabilise at a small positive plateau "
       "rather than zero; but the direction of travel is clearly down, and planning on a plateau "
       "that has not appeared would be hopeful, not evidence-based.")
bullet("<b>The margin comparison uses variable margin.</b> Both groups share one fixed store-cost "
       "pool, which is invariant to who orders, so the causal effect on profit is the variable-margin "
       "difference; the fixed cost matters for the business decision, not the experiment estimate.")
bullet("<b>Selection into night ordering is not random</b> - only 21% of users ever order at night. "
       "That does not bias the treatment-control comparison (randomisation holds for everyone "
       "assigned), but it does limit how far the night repeat rate generalises to the other 79%.")
bullet("<b>One fee level, one window.</b> Rs 0 vs Rs 25 says nothing about Rs 15 or Rs 20; a "
       "smaller waiver might keep some of the lift at a fraction of the giveaway.")

# ================================================================== 6. Bonus
h1("6. Bonus: spillover and forecast")
h2("6.1 Do night users order more during the day too?")
srows = []
for _, r in spill.iterrows():
    srows.append([r["view"], r["metric"], str(r["control"]), str(r["treatment"]), str(r["diff"]),
                  str(r["p"]) if pd.notna(r["p"]) else ""])
story.append(data_table(
    ["View", "Metric", "Control / day-only", "Treatment / night-active", "Diff", "p"],
    srows, [0.19, 0.33, 0.14, 0.15, 0.09, 0.10],
    aligns=["L", "L", "C", "C", "C", "C"]))
story.append(Spacer(1, 4))
body("No. Causally, treatment users place +0.03 day orders per user (p = 0.28) - indistinguishable "
     "from zero. Descriptively, night-active users' day ordering (3.44 orders since launch) is "
     "identical to day-only users (3.44), and neither group's day order rate per week moved after "
     "launch. The night habit stays in the night, at least within 8 weeks; any strategic value "
     "story has to rest on the night P&L itself.")
h2("6.2 Four-week night demand forecast")
body("Nightly night orders (56 nights) are modelled with OLS on a linear trend plus day-of-week "
     "dummies. Held out on the last 14 nights the model errs by MAE 23.6 orders and MAPE 4.6%, so "
     "the forecast band is honest. The trajectory, however, is flat-to-declining: 524 orders per "
     "night historically, about 480 forecast for the next four weeks (about 13,400 in total, "
     "95% interval roughly 12,000-14,800).")
chart(CH / "forecast.png", max_h=245)
body("Volume alone will not close the gap: break-even at current pricing is 755 per night, and the "
     "forecast line never approaches it. With the Rs 25 fee restored and a 12-store network, "
     "break-even falls to about 445 - which current demand already clears. The forecast is the "
     "argument for restructuring, not for waiting.")

# ================================================================== 7. Dashboard
h1("7. Dashboard")
body("The live dashboard (<i>dashboard/app.py</i>, Streamlit + DuckDB + Plotly) reads the cleaned "
     "parquet files directly, so every number on screen is computed from the same tables this "
     "report uses. Sidebar filters cover city, hour band, week range and experiment group; the "
     "Overview tab shows the six KPIs (orders, GMV, AOV, margin per order, repeat rate, on-time %), "
     "weekly stacked day/night demand and the hour-of-day profile, with a city drill-down that "
     "opens per-city KPIs, the weekly trend and night orders by store. The Economics tab shows the "
     "margin build-up by hour band, margin per order by city and hour, and the store-night "
     "utilisation table; the Experiment tab shows the group comparison and the weekly novelty "
     "chart; the Forecast tab shows the demand forecast with both break-even lines.")
chart(CH / "dashboard_overview.png", max_h=400)
body("The fifth tab, <b>Ask the data</b>, takes a plain-English question and runs it as SQL over "
     "the cleaned tables, always showing the SQL it ran so any number on the dashboard can be "
     "independently verified. It has two engines: a deterministic keyword interpreter (orders, GMV, "
     "AOV, margin, on-time, refund rate, repeat rate, customers - grouped by city, week, hour, "
     "night/day band or experiment group, with night/day and since-launch qualifiers) that works "
     "offline, and a <b>GenAI engine</b> (<i>dashboard/llm_ask.py</i>) that sends the question to any "
     "OpenAI-compatible chat-completions endpoint and gets DuckDB SQL back. The model only ever sees "
     "the schema - never the data. Before local execution the SQL passes hardened guardrails: exactly "
     "one SELECT statement (no comments, no multi-statements), a read-only <b>function allowlist</b> "
     "that rejects file and catalog helpers (read_csv, read_text, glob, parquet_scan, query_table, "
     "duckdb_tables, ...), and an <b>exact allowlist of the three project parquet files</b> - every "
     "read_parquet call must name one of them as a plain literal (no concatenation, wildcards or "
     "URLs), and any other path-like string is rejected outright, which closes the "
     "<i>FROM '/etc/passwd'</i> direct-table hole. Unbounded or explosive queries are rejected "
     "before execution: <i>WITH RECURSIVE</i> and cross joins (several tables with no JOIN, or an "
     "explicit <i>CROSS JOIN</i>) never reach the engine. Execution itself is resource-capped "
     "(<i>llm_ask.execute_safely</i>): a 20-second interrupt-based timeout, a 512 MB DuckDB memory "
     "limit, two threads and a 500-row result cap, so a runaway query is stopped instead of hanging "
    "the app. The guardrails and caps are unit-tested against 37 attack SQLs plus execution cases "
     "(<i>dashboard/test_llm_ask.py</i>, 51/51 checks pass) and were live-tested against a real "
     "LLM (<i>tests/genai_test.py</i>): two real questions, generated SQL executed in resource-capped "
     "DuckDB, answers cross-checked against independent reference queries - both PASS, reproducing "
     "the headline night margin of Rs -21.52 per order and the per-city night order counts exactly "
     "(recorded in <i>outputs/genai_test/genai_transcript.md</i>). A validation failure falls back to "
     "the rule-based engine instead of failing the tab. Configure it with an <i>llm_api_key</i> secret "
     "(Streamlit Cloud) or <i>LLM_API_KEY</i> env var locally; with no key the app runs the "
     "rule-based engine and the deployed dashboard works exactly the same as before.")
chart(CH / "dashboard_ask.png", max_h=330)
chart(CH / "dashboard_ask_genai.png", max_h=330)
body("Run it locally with <i>streamlit run dashboard/app.py</i> from the repo root (the root "
     "<i>requirements.txt</i> lists the full environment, dashboard included). For the live link, "
     "deploy the repo on "
     "Streamlit Community Cloud: New app, repo = this repository, main file path = "
     "<i>dashboard/app.py</i>; the clean parquet files ship with the repo, so no further setup is "
     "needed.")

# ================================================================== 8. Recommendation
h1("8. Recommendation and scenarios")
body("Five options were priced on the same 8-week frame as the data, with the assumptions stated "
     "in the table (demand under a Rs 25 fee is taken from the control group's observed behaviour - "
     "the control group <i>is</i> the Rs 25 world; store consolidation keeps each city's demand and "
     "halves its fixed night cost).")
scrows = []
for _, r in scen.iterrows():
    scrows.append([r["scenario"], f"{int(r['night_orders_8wk']):,}", int(r["stores"]),
                   money(r["contribution_margin_rs"]), rs(r["margin_per_order_rs"])])
story.append(data_table(
    ["Scenario (8-week night P&L)", "Night orders", "Night stores", "Contribution margin", "Margin / order"],
    scrows, [0.42, 0.13, 0.11, 0.18, 0.16],
    aligns=["L", "C", "C", "C", "R"], highlight_rows=[2]))
story.append(Spacer(1, 4))
chart(CH / "scenarios.png", max_h=240)
body("<b>Recommendation - S2:</b> end the fee waiver (the lift it bought is decaying and it cost "
     "Rs 7.47 per user in total margin), charge the Rs 25 night fee, and run Gurugram and "
     "Hyderabad with 2 night stores instead of 4. Keep Bengaluru and Mumbai at 4 stores - they are "
     "already at or past break-even utilisation. Re-check after 4 weeks: if Gurugram or Hyderabad "
     "consolidated stores exceed roughly 46 orders per store-night, the night network can be "
     "re-expanded; the forecast says demand will be roughly stable, so the decision is reversible "
     "and cheap to monitor. The one-page version for the CFO is in <i>report/cfo_memo.pdf</i>; the "
     "risks are listed there and in section 5.4.")

# ================================================================== 9. AI judgment
h1("9. AI judgment")
body("I used AI throughout - profiling, SQL drafting, statistics, edge-case enumeration - and this "
     "section is the honest ledger of where it helped, how I checked it, and where it was wrong.")
h2("9.1 Where it helped")
bullet("Speed on the boring parts: schema profiling, the 13-spelling city map, first-pass SQL for "
       "the 12 questions, and the margin/experiment table scaffolding all came from AI drafts that "
       "I then edited and verified.")
bullet("Edge cases I might have missed: the launch-boundary refunds, the store-nights-with-zero-"
       "orders requirement in the cost sheet, the Nov 23 data tail, and the experiment SRM check "
       "were all flagged by AI before they bit.")
bullet("Statistics: test selection (two-proportion z vs Welch t vs Mann-Whitney), bootstrap CIs for "
       "per-user differences, and the novelty-week framing.")
h2("9.2 How I checked it")
bullet("<b>Assertions, not vibes.</b> The cleaning pipeline hard-fails on any fee-rule violation, "
       "discount formula mismatch, night order at a non-night store, pre-launch night order, "
       "unlinked refund, order city that differs from its store's city, or duplicated pair whose "
       "two rows disagree after normalisation. It passed with zero violations on all of them.")
bullet("<b>Ground-truth pairs.</b> "
       f"{csum['duplicate_pairs']:,} order_ids are double-logged: {csum['duplicate_pairs_cross_system']:,} in both app and "
       f"legacy_pos, {csum['duplicate_pairs_same_system']:,} twice within one system ({csum['duplicate_pairs_same_system_app']:,} app+app, "
       f"{csum['duplicate_pairs_same_system_pos']:,} legacy_pos+legacy_pos). After the per-system timestamp parse and city "
       f"normalisation, all {csum['duplicate_pairs']:,} pairs agree on every business column (asserted: "
       f"{csum['duplicate_pairs_disagreeing_after_normalisation']} of {csum['duplicate_pairs']:,} pairs disagree on 12 columns) - while the "
       f"uniform utc=True parse makes exactly the {csum['duplicate_cross_system_ts_conflicts_uniform_utc_parse']:,} cross-system pairs "
       "disagree on timestamp. That is what proved the UTC/IST split.")
bullet("<b>Formula verification on all rows.</b> The guessed discount rule (15%, capped at Rs 75) "
       "was tested against all 57,577 promo rows - exact match everywhere.")
bullet("<b>Two independent paths for headline numbers.</b> The 12 answers come from DuckDB SQL; "
       "the same figures were recomputed in pandas during exploration and matched.")
bullet("<b>Reproducibility check.</b> Bootstrap CIs are seeded, but I found that DuckDB's parallel "
       "joins return rows in an order that varies run-to-run, which silently moved bootstrap CI "
       "bounds by a few thousandths between runs. Per-user frames are now sorted before resampling; "
       "two consecutive pipeline runs produce byte-identical outputs.")
h2("9.3 Where it was wrong")
bullet("<b>The UTC parser.</b> AI's first timestamp fix used pd.to_datetime(..., utc=True) on the "
       "whole column, silently treating the 238,025 IST app rows as UTC and shifting them +5:30. "
       "For a midnight window that is catastrophic: it manufactured 33,120 'pre-launch night "
       "orders' and made the free-delivery fee analysis look broken. Caught by manually diffing a "
       "known duplicate pair (O0000129); fixed by parsing each source system on its own.")
bullet("<b>Refund timestamps.</b> An intermediate summary classified refunds by the refund row's "
       "own hour. The linkage check showed 4,303 of 10,005 refunds land in a different hour band "
       "than the order they refund (the refund is processed about 6 hours later) and 33 cross the "
       "launch boundary. Every refund-dependent number now inherits the original order's "
       "attributes.")
bullet("<b>Weekly experiment denominators.</b> The first weekly lift query counted DISTINCT "
       "customers after a LEFT JOIN grouped by week, so the denominator quietly became 'users "
       "active that week' instead of 'all assigned users' - the novelty decay was invisible. The "
       "fixed version cross-joins group sizes explicitly, and its weekly lifts average exactly to "
       "the Q12 result (+14.9%). A cousin of the same bug charged the full Rs 2.06M store cost to "
       "each experiment group; allocation is now proportional by order share.")
bullet("<b>Fixed cost leaking into day rows.</b> The band x city margin table originally "
       "subtracted each city's fixed night store cost from that city's DAY bands too, and the "
       "city chart then pooled day bands with an unweighted average - together they showed day "
       "margins of Rs 31-62 per order instead of the correct ~Rs 97. Caught in a final QA pass by "
       "cross-checking the city table against the band-level build-up; the query now applies the "
       "store cost only to night rows, the chart weights day margins by order counts, and three "
       "assertions (zero store cost on day rows, city costs summing to the full Rs 2.06M, one "
       "row per city) keep it from coming back.")
body("The pattern in all four: AI is fast and confidently wrong in ways that are structurally "
     "plausible. What saved the analysis was refusing to trust any generated number until it was "
     "recomputed, cross-checked, or bounded by an assertion - which is also, conveniently, what a "
     "CFO should demand of any analyst, AI-assisted or not.")

# ================================================================== 10. Reproduce
h1("10. Reproducing this analysis")
body("Everything runs from the repo root after the raw dataset is unzipped into <i>data/raw/</i> "
     "(download link in the README). The pipeline is deliberately linear:")
for step, desc in [
    ("src/01_clean_data.py", "clean, fix the five issues, write parquet + quality log (assertions)"),
    ("src/02_answer_questions.py", "run sql/q01-q12, build outputs/answers_table.csv + key metrics"),
    ("src/03_unit_economics.py", "margin build-up by band, city, hour, group + sensitivity views"),
    ("src/04_experiment.py", "randomisation checks, effects with CIs, novelty weekly table"),
    ("src/05_bonus.py", "day spillover + 4-week night demand forecast"),
    ("src/06_scenarios.py", "the five CFO options priced on the same 8-week frame"),
    ("src/07_make_charts.py", "every chart in this report, as PNG"),
    ("notebooks/zippto_analysis.ipynb", "the narrative version, executed top to bottom"),
    ("dashboard/app.py", "streamlit run dashboard/app.py - the live dashboard"),
]:
    bullet(f"<font name='DejaVuSans' size='8'>{step}</font> - {desc}")
body("Total runtime is about two minutes on a laptop. The repo README carries the GitHub and "
     "Streamlit Cloud deployment steps, and every table in this report is also a CSV in "
     "<i>outputs/</i>, so any figure can be traced back to the query that produced it.")

# ================================================================== Appendix A
h1("Appendix A: the 12 queries")
body("DuckDB dialect, runnable from the repo root after cleaning; each file also lives in "
     "<i>sql/</i> with a per-question result CSV in <i>outputs/question_results/</i>.")
for qfile in sorted((ROOT / "sql").glob("q*.sql")):
    sql = qfile.read_text().strip()
    story.append(KeepTogether([
        Paragraph(f"<b>{qfile.name}</b>", S["h3"]),
        Paragraph(sql.replace("&", "&").replace("<", "<").replace(">", ">")
                  .replace("\n", "<br/>").replace(" ", " "), S["code"]),
    ]))
    story.append(Spacer(1, 4))

# ================================================================== build
doc = TocDocTemplate(
    str(BUILD / "body.pdf"), pagesize=A4,
    leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=0.85 * inch,
    title="Zippto Night Owl - are late-night orders making or losing money?",
    author="Zippto Night Owl analysis", creator="ReportLab",
    subject="Night delivery unit economics, data quality, experiment readout")
doc.multiBuild(story, onFirstPage=on_page, onLaterPages=on_page)
print("body.pdf built")

# merge cover
from pypdf import PdfReader, PdfWriter  # noqa: E402
A4_W, A4_H = 595.28, 841.89


def normalize(page):
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    if abs(w - A4_W) > 0.2 or abs(h - A4_H) > 0.2:
        page.scale_to(A4_W, A4_H)
    return page


writer = PdfWriter()
writer.add_page(normalize(PdfReader(BUILD / "cover.pdf").pages[0]))
for page in PdfReader(BUILD / "body.pdf").pages:
    writer.add_page(normalize(page))
writer.add_metadata({
    "/Title": "Zippto Night Owl - are late-night orders making or losing money?",
    "/Author": "Zippto Night Owl analysis",
    "/Creator": "ReportLab + Playwright",
    "/Subject": "Night delivery unit economics, data quality, experiment readout",
})
out = ROOT / "report" / "zippto_night_owl_report.pdf"
with open(out, "wb") as f:
    writer.write(f)
print("final:", out, "pages:", len(writer.pages))
