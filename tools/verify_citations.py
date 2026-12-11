"""Check every citation in a case package against its source before export.

Usage: verify_citations.py CASE_DIR [--data PLUGIN_DATA_DIR] [--report FILE]

Checks, in checklist.md and every Markdown file under main/, analysis/, records/, data/, engineer/,
letters/ and hearing/:
  {{fact:id}}                      the fact exists in case.json
  [[ex:C p.3]]                     exhibit C exists, is included, and has page 3
  [[rec:URL-or-file p.4 "words"]]  the words appear on page 4 of that record
  [[src:ID p.12 "words"]]          the source exists in sources/sources.json; words on that page
  [[vid:01:12:33 "words"]]         the words appear in the transcript within 15 seconds of that time
  "words" [[...]]                  words quoted in the text just before a citation are part of the
                                   words the citation checks (or, for [[ex:C p.3]], are on that page)
Quotes are compared after normalising spaces, line-break hyphens, quote marks and dashes, and with
margin line numbers removed on pages numbered line by line; nothing else is loosened. Exit code 1 when anything fails. Runs with the reading-tools Python (pypdfium2).
"""

import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

TAG = re.compile(r"\[\[(ex|rec|src|vid):(.*?)\]\]", re.S)
FACT = re.compile(r"\{\{fact:([A-Za-z0-9_.-]+)\}\}")
QUOTE = re.compile(r'"(.*)"\s*$', re.S)
PAGE = re.compile(r"(?:^|\s)p\.?\s*(\d+)\s*$")  # the last word: "p.3"
# A quotation in the text immediately followed by a citation tag.
PROSE_QUOTE = re.compile(r'[“"]([^"“”\[\]\n]{6,}?)[”"][.,;:]?\s*(?=\[\[(?:ex|rec|src|vid):)')
# Any quotation of four words or more in running text (not inside a tag).
ANY_QUOTE = re.compile(r'(?<![\w:=])[“"]((?:[^"“”\[\]\n]+?\s){3,}[^"“”\[\]\n]*?)[”"]')
FILING_DIRS = ("main", "letters")
REPO = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO / "plugin"
sys.path.insert(0, str(REPO / "server"))
from nhzba.quotes import norm, on_page, strip_margin_numbers  # noqa: E402,F401
from nhzba import statutes  # noqa: E402
SCAN_DIRS = ("main", "analysis", "records", "data", "engineer", "letters", "hearing")
SCAN_ROOT_FILES = ("checklist.md",)


class Sources:
    def __init__(self, case, data):
        self.case = Path(case)
        self.data = Path(data) if data else None
        self._db = None
        self._pdf_cache = {}

    def db(self):
        if self._db is None and self.data and (self.data / "cache.sqlite").exists():
            self._db = sqlite3.connect(str(self.data / "cache.sqlite"))
        return self._db

    def pdf_pages(self, path):
        if path not in self._pdf_cache:
            try:
                import pypdfium2 as pdfium
            except ImportError:
                sys.exit("Reading PDFs needs the plugin's reading tools. Run this with the reading-tools "
                         "Python (venv/bin/python in the plugin data folder), or set them up with "
                         "setup_reading_tools.py.")
            pdf = pdfium.PdfDocument(str(path))
            pages = []
            for i in range(len(pdf)):
                tp = pdf[i].get_textpage()
                pages.append(tp.get_text_bounded().replace("\x02", "-"))
            self._pdf_cache[path] = pages
        return self._pdf_cache[path]

    def docx_pages(self, path):
        """Pages of a Word file, split where it marks page breaks (the server's own reader)."""
        if path not in self._pdf_cache:
            from nhzba.pdf import docx_pages
            self._pdf_cache[path] = docx_pages(str(path))
        return self._pdf_cache[path]

    def page_text(self, target, page):
        """Text of one page of a record given as a URL (from the local cache) or a file path."""
        sec = statutes.by_url(target) or statutes.by_reference_path(target)
        if sec:
            return sec["text"]
        if target.startswith("https://"):
            c = self.db()
            if c:
                row = c.execute("SELECT p.text FROM pages p JOIN documents d ON d.id=p.document_id "
                                "WHERE d.url=? AND p.page=?", (target, page)).fetchone()
                if row:
                    return row[0]
                n = c.execute("SELECT count(*) FROM pages p JOIN documents d ON d.id=p.document_id WHERE d.url=?",
                              (target,)).fetchone()[0]
                if n:
                    raise LookupError(f"page {page} does not exist (document has {n} pages)")
            raise LookupError("document not in the local cache; open it with get_document_text first")
        target = target.replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN_ROOT))
        if target.startswith("file://"):
            target = url2pathname(urlsplit(target).path)
        p = (self.case / target) if not os.path.isabs(target) else Path(target)
        if not p.exists():
            raise LookupError(f"file not found: {target}")
        rp, case = p.resolve(), self.case.resolve()
        inside = case in rp.parents
        top = rp.relative_to(case).parts[0] if inside else None
        if inside and (p.suffix.lower() == ".md" or (top in SCAN_DIRS or top in SCAN_ROOT_FILES or top == "case.json")
                       and p.suffix.lower() not in (".pdf", ".docx")):
            # The package's own drafts and notes are not records: a claim must rest on a document
            # from outside the package (the town's records, the user's files).
            raise LookupError(f"{target} is one of the package's own drafts or notes, not a record")
        if p.suffix.lower() in (".pdf", ".docx"):
            pages = self.pdf_pages(p) if p.suffix.lower() == ".pdf" else self.docx_pages(p)
            if not 1 <= page <= len(pages):
                raise LookupError(f"page {page} does not exist (document has {len(pages)} pages)")
            return pages[page - 1]
        return p.read_text("utf-8", "replace")


def parse_time(t):
    parts = [float(x.replace(",", ".")) for x in t.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def load_transcript(case):
    for name in ("transcript.srt", "transcript.vtt", "transcript.txt"):
        p = Path(case) / "inputs" / name
        if p.exists():
            text = p.read_text("utf-8", "replace")
            cues = []
            for m in re.finditer(r"((?:\d{1,2}:)?\d{2}:\d{2}[.,]?\d*)\s*-->\s*((?:\d{1,2}:)?\d{2}:\d{2}[.,]?\d*)[^\n]*\n(.*?)(?:\n\s*\n|\Z)",
                                 text, re.S):
                cues.append((parse_time(m.group(1)), parse_time(m.group(2)), m.group(3)))
            if not cues:  # plain text lines "[01:02:03] words"
                for m in re.finditer(r"\[?(\d{1,2}:\d{2}:\d{2})\]?\s+(.+)", text):
                    t = parse_time(m.group(1))
                    cues.append((t, t + 10, m.group(2)))
            return cues
    return None


def check(case, data=None):
    case = Path(case)
    errors, ok, warnings = [], 0, []
    cj = json.loads((case / "case.json").read_text("utf-8")) if (case / "case.json").exists() else {}
    facts = cj.get("facts", {})
    exhibits = json.loads((case / "exhibits/exhibits.json").read_text("utf-8")) \
        if (case / "exhibits/exhibits.json").exists() else []
    ex_by_letter = {e["letter"]: e for e in exhibits if e.get("include", True)}
    excluded = {e["letter"] for e in exhibits if not e.get("include", True)}
    sources = json.loads((case / "sources/sources.json").read_text("utf-8")) \
        if (case / "sources/sources.json").exists() else []
    src_by_id = {s["id"]: s for s in sources}
    S = Sources(case, data)
    cues = None
    files = [case / n for n in SCAN_ROOT_FILES if (case / n).exists()]
    for d in SCAN_DIRS:
        files += sorted((case / d).rglob("*.md")) if (case / d).exists() else []
    for f in files:
        text = f.read_text("utf-8")
        rel = f.relative_to(case)
        for m in FACT.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            fid = m.group(1)
            if fid not in facts:
                errors.append(f"{rel}:{line}: fact '{fid}' is not in case.json")
            else:
                ok += 1
                if not facts[fid].get("verified"):
                    warnings.append(f"{rel}:{line}: fact '{fid}' is not verified yet [CONFIRM]")
        for m in TAG.finditer(text):
            kind, body = m.group(1), m.group(2).strip()
            line = text.count("\n", 0, m.start()) + 1
            where = f"{rel}:{line}: [[{kind}:{body[:60]}{'...' if len(body) > 60 else ''}]]"
            qm = QUOTE.search(body)
            quote = qm.group(1) if qm and qm.group(1).strip() else None
            head = body[: qm.start()].strip() if qm else body
            pm = PAGE.search(head)
            page = int(pm.group(1)) if pm else None
            target = PAGE.sub("", head).strip()
            try:
                if kind == "ex":
                    letter = target.strip().upper()
                    if letter in excluded:
                        raise LookupError(f"exhibit {letter} was removed from the packet")
                    e = ex_by_letter.get(letter)
                    if not e:
                        raise LookupError(f"no exhibit {letter}")
                    if quote and not page:
                        raise LookupError("quoted words need a page number (p.N)")
                    if page:
                        S.page_text(e["file"], page)
                    if quote and page and not on_page(quote, S.page_text(e["file"], page)):
                        raise LookupError("quote not found on that exhibit page")
                elif kind in ("rec", "src"):
                    if kind == "src":
                        s = src_by_id.get(target)
                        if not s:
                            raise LookupError(f"source '{target}' is not in sources/sources.json")
                        target = s.get("file") or s.get("url")
                        if not quote:
                            ok += 1
                            continue
                    if not page and kind == "src":
                        page = 1  # web pages (statutes, rules pages) are one page
                    if not page:
                        raise LookupError("no page number given (write p.N)")
                    if not quote:
                        raise LookupError("no quoted words given")
                    if not on_page(quote, S.page_text(target, page)):
                        raise LookupError("quote not found on that page")
                elif kind == "vid":
                    if cues is None:
                        cues = load_transcript(case) or []
                    if not cues:
                        raise LookupError("no transcript in inputs/ (transcript.srt, .vtt or .txt)")
                    t = parse_time(target)
                    window = " ".join(c[2] for c in cues if c[1] >= t - 15 and c[0] <= t + 15)
                    if not quote or norm(quote) not in norm(window):
                        raise LookupError("quote not found in the transcript within 15 seconds of that time")
                ok += 1
                if quote and len(norm(quote).split()) < 3 and not re.search(r"\d", quote):  # "Vote 5-0" is specific
                    warnings.append(f"{where}: a quote of one or two words; make sure the page supports the "
                                    f"whole sentence, or quote more")
            except LookupError as ex:
                errors.append(f"{where}: {ex}")
        # Words quoted in a filing with no citation after them were never checked.
        if rel.parts[0] in FILING_DIRS:
            tags = [(t.start(), t.end()) for t in TAG.finditer(text)]
            for m in ANY_QUOTE.finditer(text):
                if any(a <= m.start() < b for a, b in tags) or re.match(r"[.,;:)]?\s*\[\[(?:ex|rec|src|vid):", text[m.end():]):
                    continue
                if re.match(r"[.,;:)]?\s*\{\{fact:", text[m.end():]):
                    continue
                line = text.count("\n", 0, m.start()) + 1
                warnings.append(f"{rel}:{line}: quoted words with no citation after them; not checked: "
                                f"\"{m.group(1)[:60]}{'...' if len(m.group(1)) > 60 else ''}\"")
        # Words quoted in the text right before a citation must be the words that were checked.
        for m in PROSE_QUOTE.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            t = TAG.match(text, m.end())
            kind, body = t.group(1), t.group(2).strip()
            qm = QUOTE.search(body)
            said = norm(m.group(1))
            if qm:
                if said not in norm(qm.group(1)):
                    errors.append(f"{rel}:{line}: the quoted words in the text differ from the quote "
                                  f"checked in the citation that follows")
                else:
                    ok += 1
            elif kind == "ex":
                pm = PAGE.search(body)
                e = ex_by_letter.get(PAGE.sub("", body).strip().upper())
                try:
                    if not (e and pm and on_page(m.group(1), S.page_text(e["file"], int(pm.group(1))))):
                        raise LookupError
                    ok += 1
                except LookupError:
                    errors.append(f"{rel}:{line}: the quoted words are not on the exhibit page cited")
            else:
                warnings.append(f"{rel}:{line}: quoted words with a citation that has no quote; not checked")
    return {"checked_ok": ok, "errors": errors, "warnings": warnings}


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        sys.exit(__doc__) if not args else (print(__doc__), sys.exit(0))
    case = args[0]
    if not Path(case).is_dir():
        sys.exit(f"Case folder not found: {case}")
    data = args[args.index("--data") + 1] if "--data" in args else os.environ.get("NHZBA_DATA_DIR")
    res = check(case, data)
    lines = [f"# Citation check", "", f"Citations and facts checked: {res['checked_ok'] + len(res['errors'])}; "
             f"passed: {res['checked_ok']}; failed: {len(res['errors'])}.", ""]
    if res["errors"]:
        lines += ["## Failed (fix before export)", ""] + [f"- {e}" for e in res["errors"]] + [""]
    if res["warnings"]:
        lines += ["## Not yet verified", ""] + [f"- {w}" for w in res["warnings"]] + [""]
    report = "\n".join(lines)
    if "--report" in args:
        Path(args[args.index("--report") + 1]).write_text(report, "utf-8")
    print(report)
    sys.exit(1 if res["errors"] else 0)


if __name__ == "__main__":
    main()
