"""Export a case package: verify citations, then write version-numbered PDF and Word files.

Usage: build_package.py CASE_DIR [--data PLUGIN_DATA_DIR] [--note "what changed"] [--force-version]

Stops without writing anything if the citation check fails. Runs with the reading-tools Python
(pypdfium2, pypdf, reportlab, python-docx). Output PDF and Word files carry no author, creator or
producer metadata.
"""

import hashlib
import io
import json
import os
import re
import sys
from datetime import date
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_citations as vc  # noqa: E402

from pypdf import PdfReader, PdfWriter, Transformation  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER  # noqa: E402
from reportlab.lib.pagesizes import letter, landscape  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.pdfgen import canvas as rl_canvas  # noqa: E402
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,  # noqa: E402
                                SimpleDocTemplate, Spacer, Table, TableStyle)

TABLOID = (11 * inch, 17 * inch)
MARGIN = 0.5 * inch

# Which package sections go into which export, in order.
SECTIONS = [
    ("Main", ["checklist.md", "main/*.md"], True),
    ("Sources", ["sources/*.md"], False),
    ("Records", ["records/*.md"], False),
    ("Neighborhood", ["data/neighborhood*.md"], False),
    ("PriorCases", ["data/prior-cases*.md"], False),
    ("Abutters", ["data/abutters*.md"], False),
    ("Analysis", ["analysis/*.md"], False),
    ("Engineer", ["engineer/*.md"], False),
    ("Hearing", ["hearing/*.md"], True),
    ("Letters", ["letters/*.md"], True),
]


# ------------------------------------------------------------------ text substitution

def render_tags(text, facts, sources, exhibits_by_letter):
    def fact(m):
        f = facts.get(m.group(1))
        if not f:
            return m.group(0)
        v = f.get("value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if "decimals" in f:
                v = f"{v:,.{int(f['decimals'])}f}"
            else:
                v = f"{v:,}" if float(v).is_integer() else f"{v:,.1f}"
        u = f.get("unit") or ""
        return f"{v}{u}" if u == "%" else f"{v}{(' ' + u) if u else ''}"

    def tag(m):
        kind, body = m.group(1), m.group(2).strip()
        qm = vc.QUOTE.search(body)
        head = body[: qm.start()].strip() if qm else body
        pm = vc.PAGE.search(head)
        page = f", p. {pm.group(1)}" if pm else ""
        target = vc.PAGE.sub("", head).strip()
        if kind == "ex":
            return f"(Exhibit {target.upper()}{page})"
        if kind == "vid":
            return f"(hearing video at {target})"
        if kind == "src":
            s = sources.get(target, {})
            return f"({s.get('short') or s.get('title') or target}{page})"
        ex = next((e for e in exhibits_by_letter.values() if e.get("file") == target), None)
        if ex:
            return f"(Exhibit {ex['letter']}{page})"
        title = next((s.get("short") or s.get("title") for s in sources.values()
                      if target in (s.get("url"), s.get("file"))), None)
        if not title:
            low = target.lower()
            if not low.startswith("https://"):
                title = Path(target).stem  # a file in the case folder: its name says what it is
            else:
                title = "minutes" if "/minutes/" in low else "agenda" if "/agenda/" in low else "town record"
        return f"({title}{page})"

    text = vc.FACT.sub(fact, text)
    return vc.TAG.sub(tag, text)


# ------------------------------------------------------------------ Markdown blocks

def blocks(md):
    """Split simple Markdown into blocks: (kind, payload)."""
    lines = md.splitlines()
    i, out = 0, []
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        if ln.startswith("#"):
            lvl = len(ln) - len(ln.lstrip("#"))
            out.append(("h", (min(lvl, 4), ln[lvl:].strip())))
            i += 1
        elif ln.lstrip().startswith(">"):
            buf = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                buf.append(lines[i].lstrip()[1:].strip())
                i += 1
            first = buf[0] if buf else ""
            label = "SIDE NOTE"
            m = re.match(r"\[!(\w+)\]\s*(.*)", first)
            if m:
                buf[0] = m.group(2)
                label = "SIDE NOTE" if m.group(1).upper() == "NOTE" else m.group(1).upper()
            out.append(("note", (label, [b for b in buf if b])))
        elif ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            out.append(("table", rows))
        elif re.match(r"\s*([-*]|\d+\.)\s+", ln):
            items, ordered = [], bool(re.match(r"\s*\d+\.", ln))
            while i < len(lines) and re.match(r"\s*([-*]|\d+\.)\s+", lines[i]):
                item = re.sub(r"^\s*([-*]|\d+\.)\s+", "", lines[i])
                i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and \
                        not re.match(r"\s*([-*]|\d+\.)\s+", lines[i]):
                    item += " " + lines[i].strip()
                    i += 1
                items.append(item)
            out.append(("list", (ordered, items)))
        elif ln.strip() in ("---", "***"):
            out.append(("rule", None))
            i += 1
        else:
            buf = [ln]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"\s*(#|>|\||[-*]\s|\d+\.\s)", lines[i]):
                buf.append(lines[i])
                i += 1
            out.append(("p", " ".join(x.strip() for x in buf)))
    return out


def inline_rl(s):
    s = escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"`(.+?)`", r"<font face='Courier'>\1</font>", s)
    s = re.sub(r"\[CONFIRM\]", r"<font color='#b00020'><b>[CONFIRM]</b></font>", s)
    return s


# ------------------------------------------------------------------ PDF

def styles():
    ss = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=ss["Normal"], fontName="Times-Roman", fontSize=11.5, leading=15)
    return {
        "p": base,
        "h1": ParagraphStyle("h1", parent=base, fontName="Times-Bold", fontSize=16, leading=20, spaceBefore=6,
                             spaceAfter=8, alignment=TA_CENTER),
        "h2": ParagraphStyle("h2", parent=base, fontName="Times-Bold", fontSize=13, leading=17, spaceBefore=10,
                             spaceAfter=4),
        "h3": ParagraphStyle("h3", parent=base, fontName="Times-Bold", fontSize=12, leading=15, spaceBefore=8),
        "h4": ParagraphStyle("h4", parent=base, fontName="Times-BoldItalic", fontSize=11.5, leading=15),
        "note": ParagraphStyle("n", parent=base, fontName="Helvetica", fontSize=9, leading=11.5),
        "cell": ParagraphStyle("c", parent=base, fontName="Helvetica", fontSize=8.5, leading=10.5),
    }


def pdf_flowables(md, st, width):
    fl = []
    for kind, val in blocks(md):
        if kind == "h":
            fl.append(Paragraph(inline_rl(val[1]), st[f"h{val[0]}"]))
        elif kind == "p":
            fl.append(Paragraph(inline_rl(val), st["p"]))
            fl.append(Spacer(1, 5))
        elif kind == "list":
            ordered, items = val
            fl.append(ListFlowable([ListItem(Paragraph(inline_rl(t), st["p"])) for t in items],
                                   bulletType="1" if ordered else "bullet", leftIndent=16))
            fl.append(Spacer(1, 4))
        elif kind == "note":
            label, lines = val
            paras = [Paragraph(f"<b>{escape(label)} - not part of the filing</b>", st["note"])]
            paras += [Paragraph(inline_rl(l), st["note"]) for l in lines]
            t = Table([[p] for p in paras], colWidths=[width - 0.6 * inch])
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef3f8")),
                                   ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#5b7fa6")),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 1)]))
            t.hAlign = "RIGHT"
            fl.append(KeepTogether([t, Spacer(1, 6)]))
        elif kind == "table":
            rows = val
            n = max(len(r) for r in rows)
            data = [[Paragraph(inline_rl(c), st["cell"]) for c in r + [""] * (n - len(r))] for r in rows]
            t = Table(data, colWidths=[width / n] * n, repeatRows=1)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            fl.append(t)
            fl.append(Spacer(1, 8))
        elif kind == "rule":
            fl.append(Spacer(1, 10))
    return fl


def write_pdf(path, title, docs, version):
    st = styles()
    width = letter[0] - 2 * inch
    fl = []
    for j, (name, md) in enumerate(docs):
        if j:
            fl.append(PageBreak())
        fl += pdf_flowables(md, st, width)

    def footer(c, d):
        c.saveState()
        c.setFont("Helvetica", 8)
        c.drawString(inch, 0.55 * inch, f"{title} - v{version} - {date.today().isoformat()}")
        c.drawRightString(letter[0] - inch, 0.55 * inch, f"Page {d.page}")
        c.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=inch,
                            bottomMargin=inch, title="", author="", subject="", creator="", producer="")
    doc.build(fl, onFirstPage=footer, onLaterPages=footer)
    write_clean_pdf(PdfReader(io.BytesIO(buf.getvalue())).pages, path)


def write_clean_pdf(pages, path):
    """Write pages with no document information (author, creator, producer, title) at all."""
    w = PdfWriter()
    for p in pages:
        w.add_page(p)
    w.metadata = None
    with open(path, "wb") as f:
        w.write(f)


def _strip_info(path):
    write_clean_pdf(PdfReader(str(path)).pages, path)


# ------------------------------------------------------------------ DOCX

def write_docx(path, docs):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    d = Document()
    cp = d.core_properties
    cp.author = ""
    cp.last_modified_by = ""
    cp.title = ""
    cp.comments = ""
    st = d.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(11.5)

    def add_inline(par, s):
        for part in re.split(r"(\*\*.+?\*\*|\[CONFIRM\])", s):
            if not part:
                continue
            run = par.add_run(part.strip("*") if part.startswith("**") else part)
            if part.startswith("**") or part == "[CONFIRM]":
                run.bold = True

    for j, (name, md) in enumerate(docs):
        if j:
            d.add_page_break()
        for kind, val in blocks(md):
            if kind == "h":
                d.add_heading(val[1], level=min(val[0], 3))
            elif kind == "p":
                add_inline(d.add_paragraph(), val)
            elif kind == "list":
                for t in val[1]:
                    add_inline(d.add_paragraph(style="List Number" if val[0] else "List Bullet"), t)
            elif kind == "note":
                label, lines = val
                t = d.add_table(rows=1, cols=1)
                cell = t.rows[0].cells[0]
                shd = OxmlElement("w:shd")
                shd.set(qn("w:fill"), "EEF3F8")
                cell._tc.get_or_add_tcPr().append(shd)
                p = cell.paragraphs[0]
                r = p.add_run(f"{label} - not part of the filing")
                r.bold = True
                r.font.size = Pt(9)
                for l in lines:
                    q = cell.add_paragraph()
                    add_inline(q, l)
                    for run in q.runs:
                        run.font.size = Pt(9)
                d.add_paragraph()
            elif kind == "table":
                rows = val
                n = max(len(r) for r in rows)
                t = d.add_table(rows=len(rows), cols=n)
                t.style = "Table Grid"
                for i, r in enumerate(rows):
                    for k, c in enumerate(r):
                        t.rows[i].cells[k].text = c.replace("**", "")
    d.save(path)


# ------------------------------------------------------------------ exhibits

def _md_files(case):
    """Every Markdown file the check and the export read (the same list as verify_citations)."""
    files = [case / n for n in vc.SCAN_ROOT_FILES if (case / n).exists()]
    for d in vc.SCAN_DIRS:
        files += sorted((case / d).rglob("*.md")) if (case / d).exists() else []
    return files


def reletter(case, exhibits):
    """Give included exhibits consecutive letters; rewrite [[ex:]] references; return moves."""
    inc = [e for e in exhibits if e.get("include", True)]
    pat = re.compile(r"\[\[ex:\s*([A-Za-z]{1,2})\b")
    removed = {e["letter"] for e in exhibits if not e.get("include", True) and not e["letter"].startswith("removed")}
    if removed:  # references to a removed exhibit must be fixed by hand first
        refs = []
        for f in _md_files(case):
            t = f.read_text("utf-8")
            refs += [f"{f.relative_to(case)}:{t.count(chr(10), 0, m.start()) + 1}: [[ex:{m.group(1)}...]]"
                     for m in pat.finditer(t) if m.group(1).upper() in removed]
        if refs:
            print("Export stopped: these references point to an exhibit you removed. Rewrite or delete them:")
            print("\n".join(" - " + r for r in refs))
            sys.exit(1)
        for e in exhibits:
            if not e.get("include", True) and not e["letter"].startswith("removed"):
                e["letter"] = "removed-" + e["letter"]
    moves = {}
    for i, e in enumerate(inc):
        new = chr(ord("A") + i) if i < 26 else "A" + chr(ord("A") + i - 26)
        if e["letter"] != new:
            moves[e["letter"]] = new
    if not moves:
        return {}
    changed = {}
    for f in _md_files(case):
        t = f.read_text("utf-8")
        nt = pat.sub(lambda m: "[[ex:" + moves.get(m.group(1).upper(), m.group(1).upper()), t)
        if nt != t:
            changed[str(f)] = nt
    for e in inc:
        e["letter"] = moves.get(e["letter"], e["letter"])
    # Write everything through a journal, so an interrupted run is finished (not repeated) next time.
    journal = case / "exports" / ".reletter-journal.json"
    journal.write_text(json.dumps({"files": changed, "exhibits": exhibits}), "utf-8")
    _apply_journal(case)
    return moves


def _apply_journal(case):
    journal = case / "exports" / ".reletter-journal.json"
    if not journal.exists():
        return False
    j = json.loads(journal.read_text("utf-8"))
    for path, text in j["files"].items():
        Path(path).write_text(text, "utf-8")
    (case / "exhibits/exhibits.json").write_text(json.dumps(j["exhibits"], indent=1), "utf-8")
    journal.unlink()
    return True


def exhibits_pdf(case, exhibits, out, version):
    inc = [e for e in exhibits if e.get("include", True)]
    # Index page
    st = styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=inch,
                            bottomMargin=inch)
    fl = [Paragraph("EXHIBITS", st["h1"])]
    rows = [["Exhibit", "Title", "Pages", "Description"]]
    counts = {}
    for e in inc:
        n = len(PdfReader(str(case / e["file"])).pages) if e["file"].lower().endswith(".pdf") else 1
        counts[e["letter"]] = n
        rows.append([e["letter"], e.get("title", ""), str(n), e.get("description", "")])
    t = Table([[Paragraph(inline_rl(c), st["cell"]) for c in r] for r in rows],
              colWidths=[0.7 * inch, 1.8 * inch, 0.6 * inch, 3.4 * inch], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    fl.append(t)
    doc.build(fl)
    w = PdfWriter()
    for p in PdfReader(io.BytesIO(buf.getvalue())).pages:
        w.add_page(p)
    report = []
    for e in inc:
        src = case / e["file"]
        if src.suffix.lower() != ".pdf":
            src = image_to_pdf(src)
        pages = PdfReader(str(src)).pages
        for k, pg in enumerate(pages, start=1):
            if pg.get("/Rotate"):
                pg.transfer_rotation_to_content()  # scans saved sideways with a /Rotate flag
            x0, y0 = float(pg.mediabox.left), float(pg.mediabox.bottom)
            pw, ph = float(pg.mediabox.width), float(pg.mediabox.height)
            target = letter if max(pw, ph) <= 14 * 72 else TABLOID
            if pw > ph:
                target = landscape(target)
            tw, th = target
            # Fit the page inside the target, leaving room for the label strip inside the margin.
            s = min((tw - 2 * MARGIN) / pw, (th - 2 * MARGIN - 0.35 * inch) / ph, 1.0)
            newp = w.add_blank_page(tw, th)
            dx = (tw - pw * s) / 2
            dy = MARGIN + 0.35 * inch + ((th - 2 * MARGIN - 0.35 * inch) - ph * s) / 2
            newp.merge_transformed_page(pg, Transformation().translate(-x0, -y0).scale(s).translate(dx, dy))
            label = f"Exhibit {e['letter']} - page {k} of {len(pages)}"
            stamp = io.BytesIO()
            c = rl_canvas.Canvas(stamp, pagesize=(tw, th))
            c.setFont("Helvetica-Bold", 10)
            c.setFillColor(colors.white)
            c.rect(tw - MARGIN - 2.6 * inch, MARGIN, 2.6 * inch, 0.28 * inch, stroke=0, fill=1)
            c.setFillColor(colors.black)
            c.drawRightString(tw - MARGIN - 0.05 * inch, MARGIN + 0.08 * inch, label)
            c.save()
            newp.merge_page(PdfReader(io.BytesIO(stamp.getvalue())).pages[0])
            report.append({"exhibit": e["letter"], "page": k, "label": label, "size_in": (tw / 72, th / 72),
                           "scale": round(s, 3)})
    w.metadata = None
    with open(out, "wb") as f:
        w.write(f)
    return report


def image_to_pdf(path):
    from PIL import Image
    out = Path(str(path) + ".tmp.pdf")
    Image.open(path).convert("RGB").save(out, "PDF", resolution=150)
    return out


# ------------------------------------------------------------------ versions

def load_versions(exports):
    p = exports / "versions.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else {}


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        sys.exit(__doc__) if not args else (print(__doc__), sys.exit(0))
    case = Path(args[0]).resolve()
    if not case.is_dir():
        sys.exit(f"Case folder not found: {args[0]}")
    data = args[args.index("--data") + 1] if "--data" in args else os.environ.get("NHZBA_DATA_DIR")
    note = args[args.index("--note") + 1] if "--note" in args else "update"
    exports = case / "exports"
    exports.mkdir(exist_ok=True)

    ex_file = case / "exhibits/exhibits.json"
    if _apply_journal(case):
        print("Finished the exhibit re-lettering that an earlier run left incomplete.")
    exhibits = json.loads(ex_file.read_text("utf-8")) if ex_file.exists() else []
    moves = reletter(case, exhibits)

    res = vc.check(case, data)
    if res["errors"]:
        print("Export stopped: the citation check found problems.\n")
        for e in res["errors"]:
            print(" - " + e)
        sys.exit(1)

    cj = json.loads((case / "case.json").read_text("utf-8")) if (case / "case.json").exists() else {}
    facts = cj.get("facts", {})
    srcs = json.loads((case / "sources/sources.json").read_text("utf-8")) \
        if (case / "sources/sources.json").exists() else []
    sources = {s["id"]: s for s in srcs}
    ex_by = {e["letter"]: e for e in exhibits if e.get("include", True)}

    versions = load_versions(exports)
    written, today = [], date.today().isoformat()
    for name, patterns, docx in SECTIONS:
        files = []
        for pat in patterns:
            files += sorted(case.glob(pat))
        files = [f for f in files if f.is_file()]
        if not files:
            continue
        docs = [(f.name, render_tags(f.read_text("utf-8"), facts, sources, ex_by)) for f in files]
        h = hashlib.sha256("\n".join(d[1] for d in docs).encode()).hexdigest()
        v = versions.get(name, {"version": 0, "hash": ""})
        if v["hash"] == h and "--force-version" not in args:
            continue
        v = {"version": v["version"] + 1, "hash": h}
        versions[name] = v
        pdf_path = exports / f"{name}_v{v['version']}.pdf"
        write_pdf(pdf_path, name, docs, v["version"])
        written.append(pdf_path.name)
        if docx:
            write_docx(exports / f"{name}_v{v['version']}.docx", docs)
            written.append(f"{name}_v{v['version']}.docx")
    if exhibits:
        h = hashlib.sha256(json.dumps([(e["letter"], e["file"], e.get("title"), e.get("description"),
                                        hashlib.sha256((case / e["file"]).read_bytes()).hexdigest())
                                       for e in exhibits if e.get("include", True)]).encode()).hexdigest()
        v = versions.get("Exhibits", {"version": 0, "hash": ""})
        if v["hash"] != h or "--force-version" in args:
            v = {"version": v["version"] + 1, "hash": h}
            versions["Exhibits"] = v
            exhibits_pdf(case, exhibits, exports / f"Exhibits_v{v['version']}.pdf", v["version"])
            written.append(f"Exhibits_v{v['version']}.pdf")
    rep_v = max([x["version"] for x in versions.values()] or [1])
    report = ["# Citation check", "", f"Date: {today}", f"Passed: {res['checked_ok']}; failed: 0", ""]
    if res["warnings"]:
        report += ["## Not yet verified [CONFIRM]", ""] + [f"- {w}" for w in res["warnings"]]
    if moves:
        report += ["", "## Exhibits re-lettered", ""] + [f"- {a} -> {b}" for a, b in moves.items()]
    (exports / f"verification_v{rep_v}.md").write_text("\n".join(report) + "\n", "utf-8")
    (exports / "versions.json").write_text(json.dumps(versions, indent=1), "utf-8")
    with open(exports / "CHANGES.md", "a", encoding="utf-8") as f:
        f.write(f"- {today}: {note}. Written: {', '.join(written) or 'nothing changed'}.\n")
    print(json.dumps({"written": written, "relettered": moves, "warnings": len(res["warnings"])}, indent=1))


if __name__ == "__main__":
    main()
