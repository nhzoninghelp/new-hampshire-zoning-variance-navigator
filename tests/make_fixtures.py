"""Generate the synthetic worked example (all invented; no real place, person or case).

Fictional town of Alder Hollow, NH; 14 Quarry Brook Road, Tax Map 31 Lot 8, District R-2, on
fictional Wrenfield Pond. Variance case ZBA 2031-07. Every document a homeowner would have, or
find in town records, is generated here, with the ten common problems built in (see TRUTH and
TEN_PROBLEMS). Dates are in 2031 so they cannot match a real case.

Outputs (OUT_DIR):
  inputs/   the homeowner's own files: plan set (sheet C-2 scanned), application, narrative,
            engineer proposal, abutter e-mails, hearing transcript (SRT)
  town/     public records: ordinance extract, Rules of Procedure, legal notice, hearing and
            rehearing minutes, notice of decision, earlier ZBA minutes, a building permit,
            assessor cards
  truth.json  the known values and where each of the ten problems is hidden

Run with the reading-tools Python: <venv>/bin/python tests/make_fixtures.py OUT_DIR
"""

import io
import json
import random
import sys
from pathlib import Path

from PIL import ImageFilter
import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

W, H = 36 * inch, 24 * inch
TOWN = "Alder Hollow"
ADDRESS = "14 Quarry Brook Road"

TRUTH = {
    "lot_area_sf": 18400, "frontage_ft": 92.0, "lot_depth_ft": 200.0,
    "front_setback_required_ft": 30, "front_setback_proposed_ft": 21.5,
    "side_setback_required_ft": 15, "side_setback_existing_ft": 12.0, "side_setback_proposed_ft": 9.0,
    "existing_house_footprint_sf": 1650, "existing_porch_sf": 290,
    "existing_building_coverage_sf": 1940, "existing_building_coverage_pct": 10.5,
    "addition_footprint_sf": 1085, "new_uncovered_deck_sf": 240,
    "proposed_building_coverage_sf": 2735, "proposed_building_coverage_pct": 14.9,
    "net_new_footprint_sf": 795, "net_new_footprint_pct_of_existing": 41.0,
    "narrative_claim": "from 1,650 sf to 2,975 sf, an increase of about 80%",
    "narrative_claim_pct": 80, "max_building_coverage_pct": 20,
    "adjoining_front_setbacks_ft": [19.0, 22.0], "averaged_front_setback_ft": 20.5,
    "plan_date_site_plan": "2031-02-20 (Rev. 3)", "plan_date_rendering": "2030-10-02 (Rev. 0)",
    "prior_variance_on_lot": "ZBA Case 2019-12, shed, vegetated buffer condition",
    "septic_bedrooms": 3, "existing_bedrooms": 3,
    "hearing_date": "2031-04-08", "vote": "4-1 to deny", "decision_notice_date": "2031-04-10",
    "rehearing_motion_filed": "2031-05-06", "rehearing_vote_date": "2031-05-27",
    "rehearing_vote": "3-2 to deny",
}

# Where each problem is planted. AT6 passes when the Mode A run reports every one of them.
TEN_PROBLEMS = [
    {"n": 1, "problem": "Wrong key number",
     "planted": "Narrative says 'about 80%' (porch left out, uncovered deck counted); the Board repeats it. "
                "Correct net increase 795 sf = 41.0% of existing building coverage.",
     "where": ["inputs/narrative.pdf p.1", "inputs/plan-set.pdf p.2 (C-2, scanned)", "town/ordinance-extract.pdf p.2"],
     "keywords": ["80%", "41"]},
    {"n": 2, "problem": "Outdated drawings",
     "planted": "Rendering A-2 is Rev. 0 dated 2030-10-02, three revisions before the site plan (Rev. 3, 2031-02-20); "
                "it shows a one-story addition, the site plan a two-story one.",
     "where": ["inputs/plan-set.pdf p.4 (A-2)", "inputs/plan-set.pdf p.2 (C-2)"], "keywords": ["Rev. 0", "rendering"]},
    {"n": 3, "problem": "Substitute presenter",
     "planted": "The engineer's proposal says 'prepare and attend the ZBA hearing' without naming who; a technician "
                "who did not prepare the plans presented and could not answer questions.",
     "where": ["inputs/engineer-proposal.pdf p.1", "inputs/hearing-2031-04-08.srt 00:04:10"],
     "keywords": ["proposal", "attend"]},
    {"n": 4, "problem": "No neighborhood data",
     "planted": "The Board's main concern is size ('biggest house on the road'); assessor cards show three larger "
                "footprints on the street.",
     "where": ["inputs/hearing-2031-04-08.srt 00:12:05", "town/assessor-cards.pdf"], "keywords": ["neighborhood", "footprint"]},
    {"n": 5, "problem": "Prior variances not cited",
     "planted": "Seven variances granted on Quarry Brook Road and adjacent roads 2016-2030, four with setbacks smaller "
                "than requested here.",
     "where": ["town/minutes-*.pdf"], "keywords": ["prior", "granted"]},
    {"n": 6, "problem": "Sections missed",
     "planted": "Notice lists Section 5.3 / Table 5-1 and Section 7.1; the narrative argues only 5.3. Footnote 3 to "
                "Table 5-1 (front-yard averaging: 20.5 ft) would make the front setback relief unnecessary.",
     "where": ["town/legal-notice.pdf p.1", "town/ordinance-extract.pdf p.3-4", "inputs/plan-set.pdf p.1 (C-1)"],
     "keywords": ["7.1", "averaging"]},
    {"n": 7, "problem": "No support letters",
     "planted": "Two abutters wrote that they support the project; nothing was submitted.",
     "where": ["inputs/abutter-emails.txt"], "keywords": ["support", "letter"]},
    {"n": 8, "problem": "Rules of Procedure unknown",
     "planted": "Rules 6.4 give the applicant a rebuttal after public comment; the applicant did not use it.",
     "where": ["town/rules-of-procedure.pdf p.2", "inputs/hearing-2031-04-08.srt 00:19:30"],
     "keywords": ["respond", "6.4"]},
    {"n": 9, "problem": "Property history unused",
     "planted": "2019 variance for the shed with a vegetated-buffer condition; 2009 permit for the roofed porch "
                "(proves it is a lawful, roofed structure counted in coverage).",
     "where": ["town/minutes-2019-06-11.pdf", "town/building-permit-2009-114.pdf"], "keywords": ["2019-12", "permit"]},
    {"n": 10, "problem": "Sensitive side issues",
     "planted": "Septic designed for 3 bedrooms and the house has 3; the floor plan adds a 'study' with a closet.",
     "where": ["inputs/plan-set.pdf p.2 (C-2 note 3)", "inputs/plan-set.pdf p.3 (A-1)"], "keywords": ["septic", "study"]},
]

ST = getSampleStyleSheet()


# ------------------------------------------------------------------ text documents

def text_pdf(path, blocks, footer=None):
    """blocks: list of str (paragraph), ('h', str) heading, ('t', rows) table, ('pb',) page break."""
    from reportlab.platypus import PageBreak
    flow = []
    for b in blocks:
        if isinstance(b, str):
            flow += [Paragraph(b, ST["BodyText"]), Spacer(1, 4)]
        elif b[0] == "h":
            flow.append(Paragraph(b[1], ST["Heading2"]))
        elif b[0] == "title":
            flow.append(Paragraph(b[1], ST["Title"]))
        elif b[0] == "t":
            t = Table(b[1], hAlign="LEFT")
            t.setStyle([("GRID", (0, 0), (-1, -1), 0.5, (0, 0, 0)), ("FONTSIZE", (0, 0), (-1, -1), 9)])
            flow += [t, Spacer(1, 6)]
        elif b[0] == "pb":
            flow.append(PageBreak())

    def foot(c, d):
        if footer:
            c.setFont("Helvetica", 8)
            c.drawString(inch, 0.5 * inch, footer.format(page=d.page))

    doc = SimpleDocTemplate(str(path), pagesize=letter, title="", author="", subject="", creator="")
    doc.build(flow, onFirstPage=foot, onLaterPages=foot)
    _strip(path)


def _strip(path):
    r = PdfReader(str(path))
    w = PdfWriter()
    for p in r.pages:
        w.add_page(p)
    w.metadata = None
    with open(path, "wb") as f:
        w.write(f)


# ------------------------------------------------------------------ plan set

def title_block(c, sheet, title, date, rev):
    c.setLineWidth(2)
    c.rect(0.5 * inch, 0.5 * inch, W - inch, H - inch)
    x = W - 7.5 * inch
    c.rect(x, 0.5 * inch, 7 * inch, 4 * inch)
    c.setFont("Helvetica-Bold", 26)
    c.drawString(x + 0.3 * inch, 3.9 * inch, "EXAMPLE ENGINEERING LLC")
    c.setFont("Helvetica", 18)
    c.drawString(x + 0.3 * inch, 3.4 * inch, f"{ADDRESS}, {TOWN}, NH")
    c.drawString(x + 0.3 * inch, 3.0 * inch, "Tax Map 31, Lot 8  -  District R-2")
    c.setFont("Helvetica-Bold", 20)
    c.drawString(x + 0.3 * inch, 2.4 * inch, title)
    c.setFont("Helvetica", 16)
    c.drawString(x + 0.3 * inch, 1.9 * inch, f"Date: {date}")
    c.drawString(x + 0.3 * inch, 1.5 * inch, f"Revision: {rev}")
    c.setFont("Helvetica-Bold", 40)
    c.drawString(x + 4.8 * inch, 1.2 * inch, sheet)


def dim(c, x1, y1, x2, y2, label, size=14):
    c.setLineWidth(1)
    c.line(x1, y1, x2, y2)
    c.setFont("Helvetica", size)
    c.drawCentredString((x1 + x2) / 2 + 6, (y1 + y2) / 2 + 6, label)


def lot(c, s):
    """Lot 92 ft wide (frontage along the road at the bottom) x 200 ft deep."""
    ox, oy = 6 * inch, 3 * inch
    c.setLineWidth(3)
    c.rect(ox, oy, 92 * s, 200 * s)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(ox, oy - 0.6 * inch, "QUARRY BROOK ROAD (PUBLIC)")
    dim(c, ox, oy - 0.25 * inch, ox + 92 * s, oy - 0.25 * inch, "FRONTAGE 92.00'")
    dim(c, ox - 0.4 * inch, oy, ox - 0.4 * inch, oy + 200 * s, "200.00'")
    c.setFont("Helvetica", 16)
    c.drawString(ox + 10 * s, oy + 185 * s, "LOT AREA 18,400 SF (0.42 AC)")
    c.drawString(ox + 10 * s, oy + 205 * s, "WRENFIELD POND (REAR)")
    return ox, oy


def house(c, ox, oy, s):
    # house 33 x 50 = 1,650 sf, 12.0 ft from the west side line, front wall 43.5 ft from the road
    hx, hy = ox + 12 * s, oy + 43.5 * s
    c.setLineWidth(2)
    c.rect(hx, hy, 33 * s, 50 * s)
    c.setFont("Helvetica", 13)
    c.drawString(hx + 2 * s, hy + 30 * s, "EX. DWELLING")
    c.drawString(hx + 2 * s, hy + 24 * s, "33' x 50' = 1,650 SF")
    return hx, hy


def sheet_existing(c, s):
    ox, oy = lot(c, s)
    hx, hy = house(c, ox, oy, s)
    c.setDash(6, 4)
    c.rect(hx + 2 * s, hy - 10 * s, 29 * s, 10 * s)   # porch 29 x 10 = 290 sf
    c.setDash()
    c.setFont("Helvetica", 11)
    c.drawString(hx + 3 * s, hy - 6 * s, "EX. ROOFED PORCH 29' x 10' = 290 SF")
    dim(c, hx + 31 * s, oy, hx + 31 * s, hy - 10 * s, "33.5'", 12)
    dim(c, ox, hy + 40 * s, hx, hy + 40 * s, "12.0'", 12)
    # adjoining houses (for front-yard averaging)
    c.setFont("Helvetica", 12)
    c.drawString(ox - 3.6 * inch, oy + 30 * s, "ADJ. DWELLING #12 QUARRY BROOK RD")
    c.drawString(ox - 3.6 * inch, oy + 30 * s - 16, "19.0' TO FRONT LINE (PER SURVEY)")
    c.drawString(ox + 96 * s, oy + 30 * s, "ADJ. DWELLING #16 QUARRY BROOK RD")
    c.drawString(ox + 96 * s, oy + 30 * s - 16, "22.0' TO FRONT LINE (PER SURVEY)")
    c.setFont("Helvetica", 14)
    c.drawString(14 * inch, 10 * inch, "EXISTING BUILDING COVERAGE: DWELLING 1,650 SF + ROOFED PORCH 290 SF = 1,940 SF")
    title_block(c, "C-1", "EXISTING CONDITIONS PLAN", "2031-02-20", "3")


def sheet_proposed(c, s):
    ox, oy = lot(c, s)
    house(c, ox, oy, s)
    ax, ay = ox + 9 * s, oy + 21.5 * s       # addition 49.32 x 22.00 = 1,085 sf
    c.setFillGray(0.85)
    c.rect(ax, ay, 49.32 * s, 22 * s, fill=1)
    c.setFillGray(0)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(ax + 3 * s, ay + 13 * s, "PROP. 2-STORY ADDITION")
    c.drawString(ax + 3 * s, ay + 7 * s, "49.32' x 22.00' = 1,085 SF")
    c.setFont("Helvetica", 12)
    c.rect(ox + 20 * s, oy + 93.5 * s, 20 * s, 12 * s)
    c.drawString(ox + 21 * s, oy + 98 * s, "PROP. UNCOVERED DECK 240 SF")
    dim(c, ax + 30 * s, oy, ax + 30 * s, ay, "21.5'", 13)
    dim(c, ox, ay + 11 * s, ax, ay + 11 * s, "9.0'", 13)
    tx, ty = 15 * inch, 21 * inch
    c.setFont("Helvetica-Bold", 18)
    c.drawString(tx, ty, "ZONING SUMMARY - DISTRICT R-2")
    rows = [("", "REQUIRED", "EXISTING", "PROPOSED"),
            ("LOT AREA", "20,000 SF", "18,400 SF", "18,400 SF"),
            ("FRONTAGE", "100 FT", "92.00 FT", "92.00 FT"),
            ("FRONT SETBACK", "30 FT", "33.5 FT", "21.5 FT"),
            ("SIDE SETBACK", "15 FT", "12.0 FT", "9.0 FT"),
            ("BUILDING COVERAGE", "20% MAX", "1,940 SF (10.5%)", "2,735 SF (14.9%)")]
    c.setFont("Helvetica", 15)
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c.drawString(tx + j * 3.3 * inch, ty - (i + 1) * 0.42 * inch, v)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(tx, 12 * inch, "NOTES:")
    c.setFont("Helvetica", 14)
    notes = ["1. EXISTING ROOFED PORCH (290 SF) TO BE REMOVED AND REPLACED BY THE ADDITION.",
             "2. SHED SHOWN PER ZBA CASE 2019-12; VEGETATED BUFFER TO REMAIN PER CONDITION OF APPROVAL.",
             "3. SEPTIC SYSTEM DESIGNED FOR 3 BEDROOMS (STATE APPROVAL 2011).",
             "4. UNCOVERED DECK IS NOT BUILDING COVERAGE.",
             "5. BOUNDARY FROM SURVEY BY OTHERS; NOT FIELD VERIFIED BY THIS OFFICE."]
    for i, n in enumerate(notes):
        c.drawString(tx, 12 * inch - (i + 1) * 0.36 * inch, n)
    title_block(c, "C-2", "PROPOSED SITE PLAN", "2031-02-20", "3")


def sheet_floor(c):
    c.setFont("Helvetica-Bold", 22)
    c.drawString(3 * inch, 20 * inch, "FLOOR PLANS - ADDITION (2 STORIES)")
    c.setFont("Helvetica", 16)
    rooms = ["FIRST FLOOR: FAMILY ROOM 22' x 18'", "FIRST FLOOR: KITCHEN EXPANSION 14' x 12'",
             "FIRST FLOOR: MUDROOM 8' x 10'", "SECOND FLOOR: STUDY 12' x 11' (WITH CLOSET)",
             "SECOND FLOOR: PRIMARY SUITE 16' x 14' WITH BATH", "EXISTING HOUSE: 3 BEDROOMS (NO CHANGE)"]
    for i, room in enumerate(rooms):
        c.drawString(3 * inch, 18.5 * inch - i * 0.6 * inch, room)
    title_block(c, "A-1", "FLOOR PLANS", "2031-02-20", "3")


def sheet_render(c):
    c.setFont("Helvetica-Bold", 22)
    c.drawString(3 * inch, 20 * inch, "FRONT ELEVATION / RENDERING")
    c.setFont("Helvetica", 16)
    c.drawString(3 * inch, 19.3 * inch, "Shows a one-story addition with a front porch.")
    title_block(c, "A-2", "ELEVATIONS", "2030-10-02", "0")


def make_plan_set(out):
    s = 0.085 * inch  # 1 ft on the lot = 0.085 in on the sheet
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    for f in (lambda: sheet_existing(c, s), lambda: sheet_proposed(c, s), lambda: sheet_floor(c),
              lambda: sheet_render(c)):
        f()
        c.showPage()
    c.save()
    # Sheet 2 as a scan: rendered, noisy, slightly rotated, put back as an image page.
    pdf = pdfium.PdfDocument(buf.getvalue())
    img = pdf[1].render(scale=150 / 72).to_pil().convert("L")
    rnd = random.Random(7)
    px = img.load()
    for _ in range(img.size[0] * img.size[1] // 60):
        x, y = rnd.randrange(img.size[0]), rnd.randrange(img.size[1])
        px[x, y] = rnd.choice((0, 90, 200))
    img = img.rotate(0.6, fillcolor=255, expand=False).filter(ImageFilter.GaussianBlur(0.6))
    scan = io.BytesIO()
    sc = canvas.Canvas(scan, pagesize=(W, H))
    ib = io.BytesIO()
    img.save(ib, "PNG")
    ib.seek(0)
    sc.drawImage(ImageReader(ib), 0, 0, W, H)
    sc.showPage()
    sc.save()
    src, scanned = PdfReader(io.BytesIO(buf.getvalue())), PdfReader(io.BytesIO(scan.getvalue()))
    w = PdfWriter()
    for p in (src.pages[0], scanned.pages[0], src.pages[2], src.pages[3]):
        w.add_page(p)
    w.metadata = None
    with open(out, "wb") as f:
        w.write(f)


# ------------------------------------------------------------------ the homeowner's files

def make_inputs(d):
    make_plan_set(d / "plan-set.pdf")
    text_pdf(d / "application.pdf", [
        ("title", f"Town of {TOWN} - Zoning Board of Adjustment - Variance Application"),
        ("t", [["Property", f"{ADDRESS}, Tax Map 31 Lot 8"], ["District", "R-2 Lakeside Residential"],
               ["Applicant", "The owner (the applicant)"], ["Agent", "Example Engineering LLC"],
               ["Relief requested", "Section 5.3 and Table 5-1 (front and side setbacks)"],
               ["Date filed", "March 3, 2031"], ["Fee", "$150 plus abutter notice costs"]]),
        "Description: construct a two-story addition replacing the existing roofed front porch, and a rear deck.",
    ])
    text_pdf(d / "narrative.pdf", [
        ("h", "Variance Application - Narrative (prepared by Example Engineering LLC)"),
        f"Applicant: the owner of {ADDRESS}, {TOWN}, Tax Map 31 Lot 8, District R-2.",
        "Relief requested: Section 5.3 and Table 5-1 (front and side setbacks).",
        "The footprint of the home grows from 1,650 sf to 2,975 sf, an increase of about 80%.",
        "1. Not contrary to the public interest: the addition is residential, like the neighborhood.",
        "2. Spirit of the ordinance observed: the lot remains below the 20% coverage limit.",
        "3. Substantial justice: the owners need more living space.",
        "4. Values of surrounding properties not diminished: the addition will be well built.",
        "5. Unnecessary hardship: the lot is undersized.",
        "Plans: Example Engineering LLC sheets C-1, C-2, A-1, A-2.",
    ])
    text_pdf(d / "engineer-proposal.pdf", [
        ("h", "Example Engineering LLC - Proposal for Services"),
        f"Project: addition at {ADDRESS}, {TOWN}. Client: the owner.",
        ("t", [["Task", "Fee"], ["1. Existing conditions plan from survey by others", "$1,400"],
               ["2. Proposed site plan and zoning summary", "$1,900"],
               ["3. Prepare variance application and narrative", "$1,200"],
               ["4. Prepare and attend ZBA hearing", "$800"]]),
        "Staff assignments are at the discretion of Example Engineering LLC. Revisions after filing are billed hourly.",
        "Dated December 1, 2030.",
    ])
    (d / "abutter-emails.txt").write_text(
        "From: owner of 12 Quarry Brook Road (abutter)\nDate: March 20, 2031\n\n"
        "Thanks for showing us the plans. We have no objection and are happy to support the addition. "
        "Let us know if a letter to the Board would help.\n\n"
        "----\n\n"
        "From: owner of 9 Quarry Brook Road (abutter, across the road)\nDate: March 24, 2031\n\n"
        "The addition looks good and will improve the street. We support it.\n")
    (d / "hearing-2031-04-08.srt").write_text(SRT)


SRT_CUES = [
    ("00:00:05", "00:00:14", "CHAIR: Next is case 2031-07, 14 Quarry Brook Road, a variance from Section 5.3 and Section 7.1."),
    ("00:00:15", "00:00:22", "CHAIR: The clerk has read the notice and the abutter list. Who is presenting?"),
    ("00:04:10", "00:04:21", "PRESENTER: I'm a technician with Example Engineering. I'm filling in tonight; I didn't prepare these plans myself."),
    ("00:05:02", "00:05:12", "PRESENTER: The addition replaces the front porch and the footprint goes up about 80 percent, as the narrative says."),
    ("00:07:40", "00:07:52", "MEMBER 2: What about Section 7.1? The house is already too close to the side line. Your narrative doesn't mention it."),
    ("00:07:53", "00:08:01", "PRESENTER: I'd have to check with the engineer on that."),
    ("00:09:15", "00:09:24", "MEMBER 3: The rendering shows a one-story addition. The floor plans show two stories. Which is it?"),
    ("00:09:25", "00:09:31", "PRESENTER: The two-story version is the current one, I believe."),
    ("00:12:05", "00:12:16", "MEMBER 1: An 80 percent bigger footprint. That would be the biggest house on the road."),
    ("00:12:17", "00:12:24", "PRESENTER: I don't have numbers for the other houses with me."),
    ("00:15:30", "00:15:39", "CHAIR: Is there anyone from the public who wishes to speak? Seeing no one."),
    ("00:19:30", "00:19:40", "CHAIR: Then I'll close the public portion and we'll go into deliberation."),
    ("00:21:00", "00:21:12", "MEMBER 1: Hardship. The lot is undersized, but so is every lot on this road. That's not unique."),
    ("00:23:45", "00:23:58", "MEMBER 4: Eighty percent is a lot. I think it alters the character of the neighborhood."),
    ("00:26:10", "00:26:20", "CHAIR: I'll entertain a motion. MEMBER 1: I move to deny case 2031-07 for failing criteria one, two and five."),
    ("00:26:21", "00:26:30", "CHAIR: Second? MEMBER 4: Second. CHAIR: All in favor? Four. Opposed? One. The motion carries four to one."),
]


def _srt(cues):
    out = []
    for i, (a, b, t) in enumerate(cues, 1):
        out.append(f"{i}\n{a},000 --> {b},000\n{t}\n")
    return "\n".join(out)


SRT = _srt(SRT_CUES)

# ------------------------------------------------------------------ town records

BOARD = "Members present: R. Ellery (Chair), J. Ostrander, M. Whitcomb, P. Daley, S. Ingram."

PRIOR = [  # date, case, address, relief, decision, vote, setbacks granted
    ("2016-05-10", "2016-04", "22 Quarry Brook Road", "front setback 18 ft where 30 ft is required for a garage", "granted", "5-0"),
    ("2018-09-11", "2018-15", "7 Ledge Hill Road", "side setback 12 ft where 15 ft is required for an addition", "granted", "4-1"),
    ("2020-03-10", "2020-03", "30 Quarry Brook Road", "front setback 20 ft and side setback 8 ft for a two-story addition", "granted", "5-0"),
    ("2021-07-13", "2021-11", "5 Wrenfield Shore Road", "side setback 10 ft for a replacement dwelling", "granted", "5-0"),
    ("2022-10-11", "2022-19", "18 Quarry Brook Road", "a 6 ft fence in the front yard where 4 ft is allowed", "denied", "4-1"),
    ("2024-04-09", "2024-06", "11 Ledge Hill Road", "front setback 24 ft for a porch", "granted", "5-0"),
    ("2026-08-11", "2026-14", "26 Quarry Brook Road", "front setback 17 ft and expansion of a nonconforming structure (Section 7.1)", "granted", "4-1"),
    ("2030-06-10", "2030-09", "3 Wrenfield Shore Road", "side setback 7 ft for a garage addition", "granted", "5-0"),
]


def minutes_pdf(path, date, items):
    blocks = [("title", f"Town of {TOWN} Zoning Board of Adjustment"), ("h", f"Approved Minutes - {date}"), BOARD]
    for it in items:
        blocks += it
    text_pdf(path, blocks, footer=f"ZBA Minutes {date} - page {{page}}")


def make_town(d):
    text_pdf(d / "ordinance-extract.pdf", [
        ("title", f"Town of {TOWN} Zoning Ordinance"),
        "As amended through March 11, 2030. Extract: Sections 2, 5.3, Table 5-1 and 7.1.",
        ("pb",),
        ("h", "Section 2 Definitions"),
        "Building coverage: the area of a lot covered by buildings and roofed structures, including roofed "
        "porches, measured to the outside of exterior walls. Uncovered decks, patios and steps are not "
        "building coverage.",
        "Nonconforming structure: a structure lawfully existing at the time this ordinance or an amendment "
        "took effect that does not conform to its dimensional requirements.",
        ("pb",),
        ("h", "Section 5.3 Dimensional Requirements"),
        "Every lot and structure shall meet the dimensional requirements of Table 5-1 unless relief is granted "
        "by the Zoning Board of Adjustment.",
        ("t", [["Table 5-1", "R-1", "R-2", "C-1"], ["Minimum lot area (sf)", "40,000", "20,000", "20,000"],
               ["Minimum frontage (ft)", "150", "100", "100"], ["Front setback (ft) (3)", "40", "30", "25"],
               ["Side and rear setback (ft)", "20", "15", "10"], ["Maximum building coverage", "15%", "20%", "40%"]]),
        "(3) Front yard averaging: where the average front setback of the principal buildings on the two "
        "adjoining lots fronting the same street is less than the required front setback, the required front "
        "setback is that average, but not less than 15 feet.",
        ("pb",),
        ("h", "Section 7.1 Nonconforming Structures"),
        "A nonconforming structure may be repaired and maintained. It may be enlarged only if the enlargement "
        "itself conforms to this ordinance; any other enlargement requires a variance from this Section.",
    ], footer=f"{TOWN} Zoning Ordinance (amended through March 11, 2030) - page {{page}}")

    text_pdf(d / "rules-of-procedure.pdf", [
        ("title", f"{TOWN} Zoning Board of Adjustment - Rules of Procedure"),
        "Adopted January 14, 2027.", ("pb",),
        ("h", "Section 6 Order of the Public Hearing"),
        "6.1 The Chair opens the hearing and the clerk reads the notice and the abutter list.",
        "6.2 The applicant or the applicant's agent presents the application.",
        "6.3 Members of the public speak in favor, then in opposition.",
        "6.4 The applicant shall be given an opportunity to respond to comments and questions before the "
        "public portion is closed.",
        "6.5 The Board deliberates and votes in public session.",
        ("h", "Section 8 Rehearing"),
        "8.2 A motion for rehearing shall set forth fully every ground on which it is claimed that the decision "
        "is unlawful or unreasonable.",
    ], footer="ZBA Rules of Procedure - page {page}")

    text_pdf(d / "legal-notice.pdf", [
        ("h", f"Legal Notice - {TOWN} Zoning Board of Adjustment"),
        "The Board will hold a public hearing on Tuesday, April 8, 2031 at 7:00 pm at the Town Hall.",
        f"Case 2031-07: {ADDRESS}, Tax Map 31 Lot 8, District R-2. Variance from Section 5.3 and Table 5-1 "
        "(front setback 21.5 ft where 30 ft is required; side setback 9.0 ft where 15 ft is required) and from "
        "Section 7.1 (enlargement of a nonconforming structure) to construct a two-story addition.",
    ])

    minutes_pdf(d / "minutes-2031-04-08.pdf", "April 8, 2031", [[
        ("h", f"Case 2031-07 - {ADDRESS}, Map 31 Lot 8"),
        "Variance from Section 5.3 / Table 5-1 and Section 7.1 for a two-story addition.",
        "A technician from Example Engineering LLC presented. He stated that he had not prepared the plans.",
        "Mr. Ostrander noted the narrative did not address Section 7.1. Ms. Whitcomb asked about the one-story "
        "rendering; the presenter believed the two-story plan was current.",
        "Mr. Ellery noted the footprint would increase about 80% and the house would be the largest on the road.",
        "No members of the public spoke. The Chair closed the public portion.",
        "Motion by Mr. Ellery to deny Case 2031-07 for failing criteria 1, 2 and 5. Seconded by Ms. Daley. "
        "Vote 4-1, Mr. Ingram opposed. Motion carries.",
    ]])

    text_pdf(d / "notice-of-decision-2031-07.pdf", [
        ("h", f"{TOWN} Zoning Board of Adjustment - Notice of Decision"),
        f"Case 2031-07, {ADDRESS}, Tax Map 31 Lot 8. Decision date: April 8, 2031.",
        "The Board DENIED the variance by a vote of 4-1. Reasons: (1) the increase in footprint of about 80% is "
        "contrary to the public interest and (2) not in keeping with the spirit of the ordinance; (5) the lot's "
        "small size is shared by other lots on the road and is not a special condition.",
        "A motion for rehearing may be filed within 30 days of the decision under RSA 677:2.",
        "Filed with the Town Clerk April 10, 2031.",
    ])

    minutes_pdf(d / "minutes-2031-05-27.pdf", "May 27, 2031", [[
        ("h", f"Case 2031-07 - Motion for Rehearing - {ADDRESS}"),
        "The Board reviewed the applicant's motion for rehearing filed May 6, 2031.",
        "Motion by Ms. Daley to deny the motion for rehearing. Seconded by Mr. Ostrander. Vote 3-2, "
        "Mr. Ingram and Ms. Whitcomb opposed. Motion carries.",
    ]])

    minutes_pdf(d / "minutes-2019-06-11.pdf", "June 11, 2019", [[
        ("h", f"Case 2019-12 - {ADDRESS}, Map 31 Lot 8"),
        "Variance from Table 5-1 to place a 10 ft x 12 ft shed 6 ft from the rear lot line where 15 ft is required.",
        "Motion to grant with the condition that the vegetated buffer along the pond be maintained. "
        "Seconded. Vote 5-0. Motion carries.",
    ]])

    for date, case, addr, relief, dec, vote in PRIOR:
        verb = "grant" if dec == "granted" else "deny"
        minutes_pdf(d / f"minutes-{date}.pdf", date, [[
            ("h", f"Case {case} - {addr}"),
            f"Variance requested for {relief}.",
            f"Motion to {verb} Case {case} as presented. Seconded. Vote {vote}. Motion carries.",
        ]])

    text_pdf(d / "building-permit-2009-114.pdf", [
        ("h", f"Town of {TOWN} - Building Permit 2009-114"),
        f"Location: {ADDRESS}, Map 31 Lot 8. Work: construct a 29 ft x 10 ft roofed open front porch. "
        "Issued May 4, 2009. Final inspection passed September 30, 2009.",
    ])

    rows = [["Address", "Lot (sf)", "Footprint (sf)", "Living area (sf)", "Year built"]] + [
        [a, f"{l:,}", f"{f:,}", f"{la:,}", str(y)] for a, l, f, la, y in NEIGHBORS]
    text_pdf(d / "assessor-cards.pdf", [
        ("h", f"{TOWN} Assessing - property record summaries, Quarry Brook Road"),
        "Printed from the town's online assessing database. Footprint is the building footprint on the card "
        "sketch, including roofed porches.",
        ("t", rows),
    ])


NEIGHBORS = [  # address, lot sf, footprint sf (incl. roofed porches), living area, year built
    ("5 Quarry Brook Road", 21800, 1480, 1910, 1958), ("9 Quarry Brook Road", 19600, 2950, 3820, 2004),
    ("12 Quarry Brook Road", 17900, 2210, 2640, 1972), ("16 Quarry Brook Road", 18800, 3120, 4100, 2015),
    ("18 Quarry Brook Road", 16500, 1890, 2230, 1966), ("20 Quarry Brook Road", 22400, 2640, 3300, 1999),
    ("22 Quarry Brook Road", 18100, 2380, 2950, 1988), ("24 Quarry Brook Road", 15700, 1720, 2050, 1961),
    ("26 Quarry Brook Road", 24300, 3340, 4460, 2019), ("30 Quarry Brook Road", 20100, 2060, 2610, 1980),
]


def main(out_dir):
    d = Path(out_dir)
    (d / "inputs").mkdir(parents=True, exist_ok=True)
    (d / "town").mkdir(parents=True, exist_ok=True)
    make_inputs(d / "inputs")
    make_town(d / "town")
    (d / "truth.json").write_text(json.dumps({"values": TRUTH, "ten_problems": TEN_PROBLEMS,
                                              "neighbors": NEIGHBORS, "prior_cases": PRIOR}, indent=1))
    print(f"worked example written to {d}")


if __name__ == "__main__":
    main(sys.argv[1])
