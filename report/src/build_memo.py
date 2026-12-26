"""
Zippto Night Owl - one-page CFO memo (M6)
==========================================
Decision + 3 pieces of evidence + risks. Single page, no cover (memo).
"""
import json
import os
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import (HRFlowable, Image, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs"
BUILD = Path(__file__).resolve().parent / "build"

FONT_DIR = os.environ.get("ZIPPTO_FONT_DIR", "/usr/share/fonts")
pdfmetrics.registerFont(TTFont("FreeSerif", f"{FONT_DIR}/truetype/freefont/FreeSerif.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif-Bold", f"{FONT_DIR}/truetype/freefont/FreeSerifBold.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif-Italic", f"{FONT_DIR}/truetype/freefont/FreeSerifItalic.ttf"))
pdfmetrics.registerFont(TTFont("FreeSerif-BoldItalic", f"{FONT_DIR}/truetype/freefont/FreeSerifBoldItalic.ttf"))
pdfmetrics.registerFont(TTFont("NotoSerifSC", f"{FONT_DIR}/truetype/noto-serif-sc/NotoSerifSC-Regular.ttf"))
pdfmetrics.registerFont(TTFont("NotoSerifSC-Bold", f"{FONT_DIR}/truetype/noto-serif-sc/NotoSerifSC-Bold.ttf"))
registerFontFamily("FreeSerif", normal="FreeSerif", bold="FreeSerif-Bold",
                   italic="FreeSerif-Italic", boldItalic="FreeSerif-BoldItalic")
registerFontFamily("NotoSerifSC", normal="NotoSerifSC", bold="NotoSerifSC-Bold")

try:  # font fallback helper from the pdf toolchain (optional, English-only content)
    import sys
    sys.path.insert(0, "/home/z/my-project/skills/pdf/scripts")
    from pdf import install_font_fallback  # noqa: E402
    install_font_fallback()
except Exception:
    pass

# cascade palette (seed 1)
HEADER_FILL = colors.HexColor("#445c50")
CARD_BG = colors.HexColor("#ecefee")
TABLE_STRIPE = colors.HexColor("#f1f3f2")
BORDER = colors.HexColor("#c2d9ce")
ACCENT = colors.HexColor("#248e59")
TEXT_PRIMARY = colors.HexColor("#171a18")
TEXT_MUTED = colors.HexColor("#7a847f")
SEM_ERROR = colors.HexColor("#944a43")

MARGIN = 0.85 * inch
PAGE_W, PAGE_H = A4
AVAIL_W = PAGE_W - 2 * MARGIN

S = {
    "title": ParagraphStyle("title", fontName="FreeSerif", fontSize=17, leading=21,
                            textColor=TEXT_PRIMARY, spaceAfter=2),
    "meta": ParagraphStyle("meta", fontName="FreeSerif", fontSize=9, leading=12,
                           textColor=TEXT_MUTED, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="FreeSerif", fontSize=12, leading=15,
                         textColor=HEADER_FILL, spaceBefore=10, spaceAfter=4),
    "body": ParagraphStyle("body", fontName="FreeSerif", fontSize=9.6, leading=13.6,
                           alignment=TA_JUSTIFY, textColor=TEXT_PRIMARY, spaceAfter=5),
    "bullet": ParagraphStyle("bullet", parent=None, fontName="FreeSerif", fontSize=9.6,
                             leading=13.2, alignment=TA_LEFT, textColor=TEXT_PRIMARY,
                             leftIndent=12, bulletIndent=3, spaceAfter=4, bulletFontName="FreeSerif"),
    "stat": ParagraphStyle("stat", fontName="FreeSerif", fontSize=15, leading=18,
                           textColor=ACCENT, alignment=1),
    "statNeg": ParagraphStyle("statNeg", fontName="FreeSerif", fontSize=15, leading=18,
                              textColor=SEM_ERROR, alignment=1),
    "statLabel": ParagraphStyle("statLabel", fontName="FreeSerif", fontSize=7.6, leading=9.5,
                                textColor=TEXT_MUTED, alignment=1),
    "tblHead": ParagraphStyle("tblHead", fontName="FreeSerif", fontSize=8.6, leading=11,
                              textColor=colors.white, alignment=TA_JUSTIFY),
    "tblCell": ParagraphStyle("tblCell", fontName="FreeSerif", fontSize=8.4, leading=11,
                              textColor=TEXT_PRIMARY, alignment=TA_LEFT),
    "tblCellR": ParagraphStyle("tblCellR", fontName="FreeSerif", fontSize=8.4, leading=11,
                               textColor=TEXT_PRIMARY, alignment=1, fontName2="FreeSerif"),
}

story = []
story.append(Paragraph("<b>MEMO - Zippto Night Owl: the night business</b>", S["title"]))
story.append(Paragraph("To: CFO  ·  From: Analytics  ·  "
                       "28 September launch + 8 weeks of data (16 weeks total, 316,981 clean orders) "
                       " ·  December 2026", S["meta"]))
story.append(HRFlowable(width="100%", color=ACCENT, thickness=1.6, spaceBefore=0, spaceAfter=8))

story.append(Paragraph(
    "<b>Decision: keep night delivery, but stop burning money on it.</b> End the free-delivery "
    "waiver, charge the Rs 25 night fee the control group already pays, and consolidate Gurugram "
    "and Hyderabad from 4 night stores to 2 each. Expected effect on the same 8-week frame: "
    "night contribution margin moves from <b>Rs -6.3 lakh to about +1.5 lakh</b>, with the day "
    "business (Rs +14.0 million, +Rs 97 per order) untouched. Shutting night down entirely would "
    "also stop the loss, but it throws away a business that is one utilisation fix away from "
    "profitable and 85.7% repeat customers.", S["body"]))

# three evidence callouts
def stat_inner(v, label, neg=False):
    return Table([[Paragraph(f"<b>{v}</b>", S["statNeg"] if neg else S["stat"])],
                  [Paragraph(label, S["statLabel"])]], colWidths=[cw])


gap = 8
cw = (AVAIL_W - 2 * gap) / 3
row = []
for i, (v, l, n) in enumerate([
    ("Rs -21.52 / order", "night contribution margin today (day: +Rs 97.17)", True),
    ("Rs 70.23 / order", "fixed night-store cost per order at 524 orders/night (breakeven: 755)", True),
    ("+14.9% -> 0%", "free-delivery lift: decays to zero by week 16 (novelty)", False),
]):
    row.append(stat_inner(v, l, n))
t = Table([[row[0], "", row[1], "", row[2]]], colWidths=[cw, gap, cw, gap, cw], hAlign="CENTER")
t.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (0, 0), CARD_BG),
    ("BACKGROUND", (2, 0), (2, 0), CARD_BG),
    ("BACKGROUND", (4, 0), (4, 0), CARD_BG),
    ("BOX", (0, 0), (0, 0), 0.8, BORDER),
    ("BOX", (2, 0), (2, 0), 0.8, BORDER),
    ("BOX", (4, 0), (4, 0), 0.8, BORDER),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("TOPPADDING", (0, 0), (-1, -1), 7),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
]))
story.append(Spacer(1, 2))
story.append(t)

story.append(Paragraph("Three pieces of evidence", S["h2"]))
story.append(Paragraph(
    "<b>1. The night order is not the problem - the fixed cost is.</b> Before the store-night "
    "cost, a night order contributes Rs +48.71 (day: Rs +97.17). But 16 night stores x 56 nights "
    "x Rs 2,300 = Rs 20.6 lakh of fixed cost lands on only 29,343 night orders: Rs 70.23 each. "
    "Bengaluru already runs 45 orders per store-night and is nearly break-even (-Rs 1.77/order); "
    "Gurugram and Hyderabad run about 23 and lose Rs 50-52 per order. It is utilisation, not "
    "city economics - variable margin per order is Rs 61-63 everywhere at the Rs 25 fee.", S["body"]))
story.append(Paragraph(
    "<b>2. Free delivery bought a burst, not a habit.</b> The experiment is clean (balanced "
    "groups, 100% fee integrity). Night orders per user rose 0.650 to 0.747 (+14.9%, p < "
    "0.001) - but conversion did not move (p = 0.38), the lift decayed from +37% in launch week "
    "to ~0% by week 16, day ordering did not increase (p = 0.28), and total variable margin per "
    "user fell Rs 7.47 (p = 0.02). The habit is real without the subsidy: 83.3% of control "
    "customers repeat at the Rs 25 fee.", S["body"]))
story.append(Paragraph(
    "<b>3. Demand is not going to grow into break-even.</b> A trend + day-of-week forecast on 56 "
    "nights (holdout MAPE 4.6%) sees ~480 orders per night for the next four weeks, versus 755 "
    "needed at current pricing and 16 stores. Waiting is the one option the data rules out.", S["body"]))

story.append(Paragraph("The options, priced (8 weeks)", S["h2"]))
scen = [
    ["Status quo: free delivery for half, 16 stores", "Rs -6.32 L", "-21.52"],
    ["Charge Rs 25 for all, 16 stores", "Rs -3.64 L", "-13.34"],
    ["Rs 25 + consolidate GGN/HYD to 2 night stores (12)", "Rs +1.51 L", "+5.54"],
    ["Exit GGN/HYD, keep BLR/BOM at Rs 25 (8 stores)", "Rs +0.69 L", "+3.89"],
    ["Shut night delivery everywhere", "Rs 0", "0.00"],
]
data = [[Paragraph("<b>Scenario</b>", S["tblHead"]), Paragraph("<b>Night CM (8 wk)</b>", S["tblHead"]),
         Paragraph("<b>Rs / order</b>", S["tblHead"])]]
for name, cm, mo in scen:
    data.append([Paragraph(name, S["tblCell"]), Paragraph(cm, S["tblCellR"]), Paragraph(mo, S["tblCellR"])])
tw = [0.62 * AVAIL_W, 0.20 * AVAIL_W, 0.18 * AVAIL_W]
tbl = Table(data, colWidths=tw, hAlign="CENTER", repeatRows=1)
cmds = [
    ("BACKGROUND", (0, 0), (-1, 0), HEADER_FILL),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
    ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
]
for i in range(1, len(data)):
    if i % 2 == 0:
        cmds.append(("BACKGROUND", (0, i), (-1, i), TABLE_STRIPE))
cmds.append(("BACKGROUND", (0, 3), (-1, 3), CARD_BG))
tbl.setStyle(TableStyle(cmds))
story.append(tbl)

story.append(Paragraph("Risks", S["h2"]))
story.append(Paragraph(
    "<b>1. Elasticity beyond Rs 25 is untested</b> - the data only prices Rs 0 vs Rs 25; if "
    "consolidation pushes delivery times past the 15-minute promise in Gurugram/Hyderabad, "
    "repeat behaviour could soften (monitor weekly). "
    "<b>2. The forecast is short-horizon</b> - 4 weeks at MAPE 4.6%; a festive-week surge or a "
    "competitor move can move night demand outside the band. "
    "<b>3. The experiment may not have fully decayed</b> - the lift is at zero by week 16, but an "
    "8-week window cannot rule out a small durable effect; the Rs 7.47-per-user cost estimate "
    "would then be slightly conservative. "
    "<b>4. Store consolidation assumes demand follows the city</b>, not the store; if half the "
    "Gurugram night demand is genuinely store-hyperlocal, the 2-store option under-delivers - "
    "re-check after 4 weeks before making the network permanent.", S["body"]))

story.append(Paragraph(
    "Full analysis: report/zippto_night_owl_report.pdf · live dashboard in the repo "
    "(dashboard/app.py) · every number above is reproducible from sql/ and src/.", S["meta"]))

doc = SimpleDocTemplate(str(BUILD / "memo.pdf"), pagesize=A4,
                         leftMargin=MARGIN, rightMargin=MARGIN,
                         topMargin=0.8 * inch, bottomMargin=0.8 * inch,
                         title="Zippto Night Owl - CFO memo", author="Zippto Night Owl analysis",
                         creator="ReportLab", subject="Night delivery decision memo")
doc.build(story)
print("memo.pdf built")

# check it is exactly one page
from pypdf import PdfReader  # noqa: E402
n = len(PdfReader(BUILD / "memo.pdf").pages)
print("memo pages:", n)
import shutil  # noqa: E402
shutil.copy(BUILD / "memo.pdf", ROOT / "report" / "cfo_memo.pdf")
print("copied to report/cfo_memo.pdf")
