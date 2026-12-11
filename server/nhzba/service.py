"""The library's public functions. Plain arguments in, plain dicts out; no MCP knowledge, so the
same functions can serve a local plugin, a hosted connector or any other front end."""

import json
import math
import time
import re
import subprocess
from urllib.parse import urlsplit
from urllib.request import url2pathname
from datetime import date

from . import cache, cases, config, deadlines, fetch, pdf, registry
from . import quotes as quotes_mod, statutes
from .adapters import civicplus_agendacenter as cp
from .adapters import file_listing, link_only, vision

ADAPTERS = {"civicplus_agendacenter": cp, "file_listing": file_listing}


def _years(frm, to):
    y0 = int(str(frm)[:4]) if frm else 2014
    y1 = int(str(to)[:4]) if to else date.today().year
    if y0 > y1:
        raise ValueError(f"The date range is empty (from {frm} to {to or 'today'}).")
    return list(range(y0, y1 + 1))


def _meeting_adapter(entry):
    m = entry.get("meetings") or {}
    a = ADAPTERS.get(m.get("adapter"))
    if not a:
        raise LookupError(f"{entry['name']}: meetings are published on '{m.get('adapter') or 'an unknown platform'}', "
                          f"which this version can't list automatically. Open {m.get('url') or entry.get('zba_page')} "
                          f"in a browser and give the document links to read.")
    return a


# ---------------------------------------------------------------- towns

def find_town_sources(town):
    e = registry.find(town)
    if not e:
        res = _unknown_town(town)
        if config.HOSTED:  # no folder on the user's computer to write to, and no server paths shown
            res.pop("local_entry", None)
        return res
    return _known_town(e)


def _unknown_town(town):
    if True:
        return {"in_registry": False, "town": town,
                "search_hints": ["Look only on the town's own website (usually a .gov, .us or .org domain "
                                 "naming the town) and on official hosts it links to.",
                                 "Pages to find: Zoning Board of Adjustment page, agendas and minutes, "
                                 "current zoning ordinance with its adoption or amendment date, ZBA Rules "
                                 "of Procedure, variance and rehearing forms, fee schedule, assessor "
                                 "property cards, GIS map.",
                                 "Show the addresses found to the user to confirm before relying on them."],
                "registry_towns": sorted(t.get("name", k) for k, t in registry.all_towns().items()),
                "local_entry": {
                    "folder": str(config.data_dir() / "registry"),
                    "when": "The town's ZBA agendas and minutes are in a CivicPlus Agenda Center (an address "
                            "like https://www.example-nh.gov/AgendaCenter/Zoning-Board-of-Adjustment-14).",
                    "how": "After the user confirms the pages, write <folder>/<id>.json from this template: the "
                           "number at the end of the Agenda Center address is category_id; years is the first "
                           "year listed and null for 'to now'. Leave out any part you could not confirm. The "
                           "file stays on this computer. Then call find_town_sources again; search_zba_cases "
                           "and list_zba_meetings work for the town from then on. Other platforms: read the "
                           "documents one by one with get_document_text.",
                    "template": {"id": "<lowercase town name>", "name": "<Town>", "county": "<County>",
                                 "last_verified": "<today, YYYY-MM-DD>",
                                 "zba_page": "<the ZBA page>",
                                 "meetings": {"adapter": "civicplus_agendacenter", "base": "https://<host>",
                                              "category_id": 0, "url": "<Agenda Center address>",
                                              "years": [2015, None]},
                                 "ordinance": {"url": "<ordinance PDF or page>", "edition": "<as stated>"},
                                 "property_cards": {"adapter": "manual", "url": "<assessor card site>"}}}}


def _known_town(e):
    out = {"in_registry": True, **registry.public_view(e)}
    # Say up front which sources are links only, and how to get their text.
    access = {}
    for key in ("ordinance", "rules_of_procedure"):
        if (e.get(key) or {}).get("adapter") in link_only.GUIDES:
            access[key] = link_only.describe(e[key])
    for a in (e.get("meetings") or {}).get("archives", []):
        access.setdefault("meeting_archives", []).append(link_only.describe(a))
    if access:
        out["link_only"] = access
    return out


# ---------------------------------------------------------------- meetings

HOSTED_PARTIAL = ("Searched what the service has already read. The years or agendas listed as not yet read "
                  "are read during the nightly update; ask again tomorrow for those.")


def _listing_requests_needed(entry, years):
    """Years whose meeting list must still be read (years outside the platform's span never are)."""
    have = {r["year"] for r in cache.query("SELECT year FROM listings WHERE town=?", (entry["id"],))}
    span = (entry.get("meetings") or {}).get("years") or [None, None]
    lo, hi = span[0] or 0, span[1] or 9999
    return [y for y in years if y not in have and lo <= y <= hi]


def _host_delay(entry):
    from urllib.parse import urlsplit
    m = entry.get("meetings") or {}
    host = urlsplit(m.get("base") or m.get("url")).hostname
    fetch.set_min_delay(host, (entry.get("meetings") or {}).get("min_delay_s", 0))
    return fetch.crawl_delay(host)


def _estimate(requests, delay):
    secs = requests * (delay + 1.5)
    return {"requests": requests, "seconds_between_requests": delay,
            "estimated_minutes": max(1, math.ceil(secs / 60))}


def list_zba_meetings(town, frm=None, to=None, confirm=False):
    e = registry.require(town)
    a = _meeting_adapter(e)
    years = _years(frm, to)
    missing = _listing_requests_needed(e, years)
    not_read = []
    if config.HOSTED and len(missing) > config.CONFIRM_THRESHOLD_REQUESTS:
        # The hosted service answers from the years it has read; the nightly update reads the rest.
        not_read, years = missing, [y for y in years if y not in missing]
    if len(missing) > config.CONFIRM_THRESHOLD_REQUESTS and not confirm and not config.HOSTED:
        return {"needs_confirm": True, "estimate": _estimate(len(missing), _host_delay(e)),
                "message": "Listing these years needs many requests to the town's site. Ask the user, "
                           "then call again with confirm=true."}
    span = (e.get("meetings") or {}).get("years") or [None, None]
    lo, hi = span[0] or 0, span[1] or 9999
    out = []
    for y in years:
        if lo <= y <= hi:  # years outside the platform's span are not requested
            try:
                out += a.list_year(e, y, refresh=True)  # the adapter re-reads only years still open
            except fetch.FetchError as ex:
                if not (config.HOSTED and ex.code == "busy"):
                    raise
                # The hosted request budget is spent: use the saved listing if there is one,
                # and leave the rest to the nightly update.
                try:
                    out += a.list_year(e, y, refresh=False)
                except fetch.FetchError:
                    not_read.append(y)
    frm_s = str(frm) if frm else "0000"
    to_s = str(to) if to else "9999"
    out = [r for r in out if frm_s[:10] <= r["meeting_date"] <= to_s[:10] + "~"]
    cached = {r["url"] for r in cache.query("SELECT url FROM documents WHERE town=? AND file_path IS NOT NULL",
                                            (e["id"],))}
    for r in out:
        r["cached"] = r["url"] in cached
    res = {"town": e["name"], "meetings": out, "count": len(out),
           "coverage_note": (e.get("meetings") or {}).get("coverage_note")}
    if not_read:
        res["years_not_yet_read"] = not_read
        res["note"] = HOSTED_PARTIAL
    if (e.get("meetings") or {}).get("older_minutes_url"):
        res["older_minutes_url"] = e["meetings"]["older_minutes_url"]
    others = []
    for arc in (e.get("meetings") or {}).get("archives", []):
        a0, a1 = (arc.get("years") or [None, None]) + [None] * (2 - len(arc.get("years") or []))
        ys = [y for y in years if (a0 or 0) <= y <= (a1 or 9999)]
        if ys:
            others.append(link_only.describe(arc, ys))
    if others:
        res["other_archives"] = others
    return res


def _local_doc(path):
    """Register a file on this computer (the user's own document) without copying it."""
    import hashlib
    from pathlib import Path
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise LookupError(f"File not found: {path}")
    with p.open("rb") as f:
        head = f.read(8)
    # Only the user's PDF or Word documents: never other files on the computer (keys, settings),
    # whatever a document read earlier may ask for.
    if not (head.startswith(b"%PDF-") or (head.startswith(b"PK\x03\x04") and p.suffix.lower() in (".docx", ".dotx"))):
        raise LookupError(f"Not a PDF or Word (.docx) file: {path}. Only PDF and Word files on this computer "
                          "can be read with this tool; read other files you were given directly.")
    data = p.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    url = p.as_uri()
    row = cache.one("SELECT * FROM documents WHERE url=?", (url,))
    if row and row["sha256"] == sha:
        return row
    if row:  # the file changed: forget its old pages
        cache.execute("DELETE FROM pages WHERE document_id=?", (row["id"],))
    if not (data[:5] == b"%PDF-" or fetch.is_docx(data)):
        raise LookupError(f"Not a PDF or Word (.docx) file: {path}.")
    ctype = "application/pdf" if data[:5] == b"%PDF-" else fetch.DOCX
    cache.execute("INSERT INTO documents(url, kind, fetched_at, sha256, file_path, content_type) VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(url) DO UPDATE SET sha256=excluded.sha256, fetched_at=excluded.fetched_at",
                  (url, "user", cache.now_iso(), sha, str(p), ctype))
    return cache.one("SELECT * FROM documents WHERE url=?", (url,))


def _file_path(url):
    """A local path from a path or a file:// URL (which may be percent-encoded)."""
    return url2pathname(urlsplit(url).path) if url.startswith("file://") else url


def _registry_hosts():
    hosts = set()

    def walk(v):
        if isinstance(v, str):
            hosts.update(h.lower() for h in re.findall(r"https://([^/\s?#]+)", v))
        elif isinstance(v, dict):
            if v.get("adapter") == "manual" or v.get("automation") == "link_only":
                return
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    for t in registry.all_towns().values():  # a dict of town id -> entry
        # Videos are only linked, never read; and a site marked manual refuses automated access.
        walk({k: v for k, v in t.items() if k != "video"})
    return hosts


def _check_hosted_url(url):
    """In the hosted service, read only the towns' official sources (and documents their archives
    list), never a file path or another site."""
    if not config.HOSTED:
        return
    host = (urlsplit(url).hostname or "").lower() if url.startswith("https://") else ""
    if not re.fullmatch(r"[a-z0-9.-]+", host):  # no pattern characters reach the LIKE below
        host = ""
    if host and (host in _registry_hosts() or cache.one(
            "SELECT 1 FROM meetings WHERE url LIKE ? LIMIT 1", (f"https://{host}/%",))):
        return
    raise ValueError("The hosted service reads documents only from the towns' official sources. Files on "
                     "your computer can be read in Claude directly; for another site, save the document "
                     "and share it with Claude.")


def _doc_with_text(url, town=None, kind=None, meeting_date=None, expect=None):
    _check_hosted_url(url)
    if re.match(r"(?i)[a-z][a-z0-9+.-]*://", url) and not re.match(r"(?i)(?:https|file)://", url):
        raise ValueError(f"Only https addresses (or a PDF or Word file on this computer) can be read: {url}")
    if not url.startswith("https://"):
        doc = _local_doc(_file_path(url))
        pages = pdf.ensure_text(doc)
        return cache.one("SELECT * FROM documents WHERE id=?", (doc["id"],)), pages
    doc = fetch.download(url, town=town, kind=kind, meeting_date=meeting_date, expect=expect)
    pages = pdf.ensure_text(doc)
    doc = cache.one("SELECT * FROM documents WHERE id=?", (doc["id"],))
    return doc, pages


def get_meeting_document(town, meeting_date, kind):
    e = registry.require(town)
    if kind == "video":
        v = e.get("video") or {}
        steps = []
        if v.get("url"):
            title = None
            if v.get("title_format") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", meeting_date or ""):
                y, mo, dd = (int(x) for x in meeting_date.split("-"))
                title = v["title_format"].format(year=y, month=mo, day=dd)
            steps.append(f"Open {v['url']} and search for \"{title}\" (the title starts with the meeting date; "
                         f"the date it was posted can be later)." if title else
                         f"Open {v['url']} and look for the Zoning Board of Adjustment meeting of "
                         f"{meeting_date} (recordings are usually titled with the board and the date).")
        if v.get("video_link_prefix"):
            steps.append(f"Open that recording, copy its address from the browser (it starts with "
                         f"{v['video_link_prefix']}) and paste it here, so the case keeps the link to that "
                         f"night's video.")
        else:
            steps.append("Open that recording, copy its address from the browser and paste it here, so the "
                         "case keeps the link to that night's video.")
        if v.get("download"):
            steps.append(f"To save the recording: {v['download']}.")
        if v.get("older"):
            steps.append(f"Older meetings that are not there are at {v['older']}.")
        steps.append("If the site offers a download, save the file and transcribe it on this computer with "
                     "the optional transcription tool; otherwise note the video's address and the times of "
                     "the passages you need.")
        return {"town": e["name"], "meeting_date": meeting_date, "video": v, "steps": steps,
                "ask_user": "Ask the user to find the recording with these steps and paste its link into the chat.",
                "note": "Video is given as a link only: the plugin does not search or download recordings. "
                        "For quotes with times, use a transcript or captions file the user provides, or a "
                        "recording transcribed on their computer."}
    rows = cache.query("SELECT url FROM meetings WHERE town=? AND meeting_date=? AND kind=?",
                       (e["id"], meeting_date, kind))
    if not rows:
        list_zba_meetings(town, meeting_date, meeting_date)
        rows = cache.query("SELECT url FROM meetings WHERE town=? AND meeting_date=? AND kind=?",
                           (e["id"], meeting_date, kind))
    if not rows:
        return {"found": False, "message": f"No {kind} listed for {meeting_date} in {e['name']}'s archive."}
    results = []
    for r in rows:
        try:
            doc, pages = _doc_with_text(r["url"], e["id"], kind, meeting_date, expect="pdf")
        except fetch.FetchError as ex:
            results.append({"url": r["url"], "error": str(ex), "code": ex.code})
            continue
        results.append(_doc_payload(doc, pages))
    return {"town": e["name"], "meeting_date": meeting_date, "kind": kind, "documents": results}


def _doc_payload(doc, pages, wanted=None):
    sel = [p for p in pages if not wanted or p["page"] in wanted]
    bare = [p["page"] for p in sel if len((p["text"] or "").strip()) < 40]
    out = {
        "url": doc["url"], "title": doc.get("title"), "page_count": doc.get("page_count") or len(pages),
        "fetched": doc["fetched_at"],
        "pages": [{"page": p["page"], "text": p["text"],
                   **({"needs_image_read": True} if p["page"] in bare else {})} for p in sel],
    }
    if bare:
        some = "All pages" if len(bare) == len(sel) else f"{len(bare)} of {len(sel)} pages"
        out["warning"] = (f"{some} have no text layer (a scan). Read them with get_document_page, or ask "
                          "the user to paste the words; don't quote a page you haven't read.")
    return out


def get_document_text(url, pages=None):
    doc, ps = _doc_with_text(url)
    wanted = set(_parse_pages(pages)) if pages else None
    if wanted and not any(p["page"] in wanted for p in ps):
        raise LookupError(f"The document has {len(ps)} page(s); none of the pages asked for ({pages}) exist.")
    return _doc_payload(doc, ps, wanted)


def check_quotes(quotes):
    """Whether each quote is word for word on the cited page of a public record or statute."""
    if not isinstance(quotes, list) or not 1 <= len(quotes) <= 40:
        raise ValueError("Give between 1 and 40 quotes, each with url, quote and (for documents) page.")
    out = []
    for q in quotes:
        if not isinstance(q, dict):
            out.append({"url": "", "page": None, "quote": "", "found": None,
                        "error": "each quote must be an object with url, quote and (for documents) page"})
            continue
        url, words, page = q.get("url") or "", q.get("quote") or "", q.get("page")
        r = {"url": url, "page": page, "quote": words}
        try:
            if not isinstance(url, str) or not isinstance(words, str):
                raise ValueError("url and quote must be text")
            if len(re.findall(r"\w", words)) < 3:
                raise ValueError("no quoted words given")
            sec = statutes.by_url(url)
            if sec:
                # the reference writes quotation marks inside a quote as single marks
                r["found"] = quotes_mod.on_page(str(words).replace('"', "'").replace("“", "'").replace("”", "'"),
                                                sec["quoted"].replace('"', "'"))
                r["source"] = f"{sec['section']} (reference copy checked {sec['checked']})"
                if not r["found"]:
                    r["note"] = "Not in the navigator's copy of this statute; compare with the official text."
                out.append(r)
                continue
            if not str(url).startswith("https://"):
                raise ValueError("give the https address of a town record or of a statute")
            doc, pages = _doc_with_text(url)
            hits = quotes_mod.find_pages(words, pages)
            if page is not None:
                page = int(page)
                if not 1 <= page <= len(pages):
                    raise LookupError(f"page {page} does not exist (the document has {len(pages)} pages)")
                r["found"] = page in hits
            else:
                r["found"] = bool(hits)
            if hits and not r["found"]:
                r["note"] = f"Not on page {page}, but found on page(s) {', '.join(map(str, hits[:5]))}."
            elif not hits:
                bare = [p["page"] for p in pages if len((p["text"] or "").strip()) < 40]
                listed = ", ".join(map(str, bare[:8])) + (f" and {len(bare) - 8} more" if len(bare) > 8 else "")
                some = "No page has a" if len(bare) == len(pages) else f"Page(s) {listed} have no"
                r["note"] = ("Not found in the text layer. " + (f"{some} text layer: look at the page image "
                             "to check." if bare else "Copy the words exactly."))
            elif page is None:
                r["found_on_pages"] = hits[:5]
        except (ValueError, LookupError, fetch.FetchError) as exc:
            r["found"] = None
            r["error"] = str(exc)
        out.append(r)
    ok = sum(1 for r in out if r.get("found"))
    return {"checked": len(out), "found": ok, "not_found": sum(1 for r in out if r.get("found") is False),
            "errors": sum(1 for r in out if r.get("found") is None), "results": out,
            "note": "Matching ignores case, curly quotes, spacing and line-end hyphens; every other "
                    "difference counts. Fix the quote, never weaken it to pass."}


def get_nh_statute(section=None):
    return statutes.get(section)


def _parse_pages(spec):
    if isinstance(spec, list):
        return [int(x) for x in spec]
    out = []
    for part in str(spec).split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not m:
            if part.strip():
                raise ValueError(f'pages must look like "1-3,7", not {spec!r}.')
            continue
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        out += range(a, min(b, a + 5000) + 1)
    return out


def get_document_page(url, page, region=None, dpi=150):
    _check_hosted_url(url)
    if re.match(r"(?i)[a-z][a-z0-9+.-]*://", url) and not re.match(r"(?i)(?:https|file)://", url):
        raise ValueError(f"Only https addresses (or a PDF or Word file on this computer) can be read: {url}")
    doc = fetch.download(url, expect="pdf") if url.startswith("https://") else _local_doc(_file_path(url))
    path = doc["file_path"]
    if doc["content_type"] == fetch.DOCX:
        # A Word file has no fixed page image: give the page's text to read and quote.
        pages = pdf.ensure_text(doc)
        hit = next((p for p in pages if p["page"] == int(page)), None)
        if not hit:
            raise LookupError(f"The Word file has {len(pages)} page(s) as marked in it; page {page} does not exist.")
        return {"source_url": url, "page": int(page), "text": hit["text"],
                "note": "Word file: page text, not an image. Pages follow the page breaks saved in the file, "
                        "so they may differ from a printed copy; quote the words, not the page layout."}
    if doc["content_type"] and "html" in doc["content_type"]:
        raise ValueError("This address is a web page, not a PDF: read it with get_document_text.")
    if region is not None:
        try:
            region = (region["x0"], region["y0"], region["x1"], region["y1"]) if isinstance(region, dict) else tuple(region)
        except (KeyError, TypeError):
            region = ()
        if len(region) != 4 or not all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in region) or region[0] >= region[2] \
                or region[1] >= region[3]:
            raise ValueError("region needs x0 < x1 and y0 < y1, each a fraction of the page from 0 to 1.")
    n = doc.get("page_count")
    if n and not 1 <= int(page) <= n:
        raise LookupError(f"The document has {n} page(s); page {page} does not exist.")
    try:
        r = pdf.render(path, int(page), region, int(dpi))
    except subprocess.CalledProcessError:
        raise LookupError(f"Page {page} could not be rendered (is it within the document's pages?).")
    r["source_url"] = url
    r["page"] = int(page)
    return r


# ---------------------------------------------------------------- cases

_MINUTES_HEAD = re.compile(r"^(?:[^\n]*\n){0,3}?[ \t]*Minutes\s+of\s+(?:the\s+)?(?:\w+\s+\d{1,2},?\s+\d{4}|"
                           r"\d{1,2}/\d{1,2}/\d{2,4}|(?:Regular\s+|Special\s+)?Meeting)", re.I)


def _heading_date(text, default):
    """The date in a 'Minutes of September 22, 2025' heading (ISO), else default."""
    m = re.search(r"Minutes\s+of\s+(?:the\s+)?([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", text)
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    if m and m.group(1)[:3].lower() in months:
        try:
            return date(int(m.group(3)), months.index(m.group(1)[:3].lower()) + 1, int(m.group(2))).isoformat()
        except ValueError:
            pass
    return default


def _index_agendas(e, years, confirm):
    """Fetch and parse every agenda in the years (once). Returns None or a needs_confirm dict."""
    lst = list_zba_meetings(e["id"], f"{years[0]}-01-01", f"{years[-1]}-12-31", confirm=confirm)
    if lst.get("needs_confirm"):
        return lst
    agendas = [m for m in lst["meetings"] if m["kind"] == "agenda"]
    todo = [m for m in agendas if not m["cached"]]
    if config.HOSTED and len(todo) > config.CONFIRM_THRESHOLD_REQUESTS:
        # Search what is saved; the nightly update reads the remaining agendas.
        return {"partial": True, "agendas_not_yet_read": len(todo),
                "years_not_yet_read": lst.get("years_not_yet_read", [])}
    if len(todo) > config.CONFIRM_THRESHOLD_REQUESTS and not confirm:
        return {"needs_confirm": True, "estimate": _estimate(len(todo), _host_delay(e)),
                "message": f"{len(todo)} agendas to read for the first time. Ask the user, then call "
                           f"again with confirm=true. Progress is saved, so it can be resumed."}
    key = (e["id"], "agendas", years[0], years[-1])
    cache.execute("INSERT OR REPLACE INTO index_jobs VALUES(?,?,?,?,?,?,?,?,?)",
                  (*key, len(agendas), len(agendas) - len(todo), "running", cache.now_iso(), cache.now_iso()))
    errors = []
    for i, m in enumerate(agendas):
        try:
            doc, pages = _doc_with_text(m["url"], e["id"], "agenda", m["meeting_date"], expect="pdf")
        except fetch.FetchError as ex:
            errors.append({"meeting_date": m["meeting_date"], "url": m["url"], "error": ex.code})
            if ex.code in ("blocked", "bot_check", "login", "rate_limited", "robots"):
                cache.execute("UPDATE index_jobs SET state='stopped' WHERE town=? AND kind=? AND from_year=? "
                              "AND to_year=?", key)
                raise
            continue
        # Parse every agenda: some dates have two postings (a site walk and the meeting).
        # Parsing cached text is cheap, and the UNIQUE key keeps one row per case and date.
        src_doc, how = doc, "pattern"
        as_minutes = bool(pages and _MINUTES_HEAD.search(pages[0]["text"][:400])
                          and not re.search(r"agenda", pages[0]["text"][:400], re.I))
        if as_minutes:
            # Minutes posted under Agendas (a deliberation session): list them as that date's
            # minutes, and read no cases from them.
            # The heading's date, not the posting's ("Minutes of September 22" posted October 16).
            when = _heading_date(pages[0]["text"][:400], m["meeting_date"])
            cache.execute("UPDATE documents SET kind='minutes', meeting_date=? WHERE id=?", (when, doc["id"]))
            cache.execute("INSERT OR IGNORE INTO meetings VALUES(?,?,?,?,?,?)",
                          (e["id"], when, "minutes", m["url"], "minutes posted as agenda", cache.now_iso()))
            found = []
        else:
            found = cases.parse_agenda([(p["page"], p["text"]) for p in pages], meeting_date=m["meeting_date"])
        if not found and not as_minutes and doc.get("content_type") == "application/pdf":
            inner = _attachment_index(e, m, doc, pages)
            if inner:
                doc, pages = inner
                cache.execute("UPDATE OR IGNORE cases SET agenda_doc=? WHERE town=? AND meeting_date=? AND agenda_doc=?",
                              (doc["id"], e["id"], m["meeting_date"], src_doc["id"]))
                src_doc = doc
                found = cases.parse_agenda([(p["page"], p["text"]) for p in pages], meeting_date=m["meeting_date"])
        if not found and not as_minutes and _is_placeholder(pages):
            # Some towns posted no agenda for older meetings ("please review the minutes"):
            # read the case list from that meeting's minutes instead.
            mins = cache.query("SELECT url FROM meetings WHERE town=? AND meeting_date=? AND kind='minutes'",
                               (e["id"], m["meeting_date"]))
            # Prefer the minutes posted under the same item number as this agenda.
            suffix = m["url"].rsplit("/", 1)[-1]
            mins.sort(key=lambda r: not r["url"].endswith(suffix))
            if mins:
                try:
                    src_doc, mp = _doc_with_text(mins[0]["url"], e["id"], "minutes", m["meeting_date"],
                                                 expect="pdf")
                    found = cases.parse_agenda([(p["page"], p["text"]) for p in mp], from_minutes=True)
                    how = "pattern-from-minutes"
                except fetch.FetchError as ex:
                    errors.append({"meeting_date": m["meeting_date"], "url": mins[0]["url"], "error": ex.code})
        # Rows from an earlier reading of this same document that the parser no longer finds
        # (an improved parser numbers or splits items differently) would otherwise stay as
        # duplicates; rows it finds again get the new reading but keep their decision.
        keep = [c["case_no"] for c in found]
        # (With nothing kept, "NOT IN (NULL)" would match no row: leave the clause out.)
        cache.execute("DELETE FROM cases WHERE town=? AND meeting_date=? AND agenda_doc=?"
                      + (f" AND case_no NOT IN ({','.join('?' * len(keep))})" if keep else ""),
                      (e["id"], m["meeting_date"], src_doc["id"], *keep))
        for c in found:
            cache.execute(
                "INSERT INTO cases(town, case_no, meeting_date, address, street_norm, map_lot, "
                "district, relief, sections, agenda_doc, agenda_page, extracted_by) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(town, case_no, meeting_date) DO UPDATE SET "
                + ", ".join(f"{col}=CASE WHEN cases.street_norm IS excluded.street_norm THEN cases.{col} END"
                            for col in ("decision", "vote", "decision_quote", "minutes_doc", "minutes_page",
                                        "decision_how", "vote_doc", "vote_page", "also_voted")) +
                ", address=excluded.address, "
                "street_norm=excluded.street_norm, map_lot=excluded.map_lot, district=excluded.district, "
                "relief=excluded.relief, sections=excluded.sections, agenda_page=excluded.agenda_page "
                "WHERE cases.agenda_doc=excluded.agenda_doc",
                (e["id"], c["case_no"], m["meeting_date"], c["address"], c["street_norm"], c["map_lot"],
                 c["district"], c["relief"], c["sections"], src_doc["id"], c["page"], how))
        cache.execute("UPDATE index_jobs SET done=?, updated_at=? WHERE town=? AND kind=? AND from_year=? "
                      "AND to_year=?", (i + 1, cache.now_iso(), *key))
    cache.execute("UPDATE index_jobs SET state='done' WHERE town=? AND kind=? AND from_year=? AND to_year=?", key)
    res = {"errors": errors} if errors else {}
    if lst.get("years_not_yet_read"):
        res.update(partial=True, years_not_yet_read=lst["years_not_yet_read"])
    return res or None


def _attachment_index(e, m, doc, pages):
    """Some agendas are an index of linked files ("20240109 ZBA AGENDA.PDF", packets, "ZBA
    DECISIONS.PDF"). Record the decisions file as kind 'decision' and return the real agenda."""
    text = "\n".join(p["text"] for p in pages)
    names = [l.strip() for l in text.splitlines() if re.search(r"\.pdf\s*$", l.strip(), re.I)]
    if not names or "Documents:" not in text:
        return None
    host = urlsplit(e["meetings"]["base"]).hostname
    urls = [u for u in pdf.links(doc["file_path"])
            if urlsplit(u).hostname == host and "/AgendaCenter/ViewFile/Item/" in u]
    if len(urls) != len(names):
        return None  # cannot tell which link is which
    pairs = list(zip(names, urls))
    for name, url in pairs:
        if re.search(r"decision", name, re.I):
            cache.execute("INSERT OR IGNORE INTO meetings(town, meeting_date, kind, url, label, listed_at) "
                          "VALUES(?,?,?,?,?,?)", (e["id"], m["meeting_date"], "decision", url, name, cache.now_iso()))
    agendas = [(n, u) for n, u in pairs if re.search(r"agenda", n, re.I)]
    if not agendas:
        return None
    agendas.sort(key=lambda p: bool(re.search(r"amended|revised", p[0], re.I)))  # amended last = preferred
    try:
        return _doc_with_text(agendas[-1][1], e["id"], "agenda", m["meeting_date"], expect="pdf")
    except fetch.FetchError:
        return None


def _is_placeholder(pages):
    text = " ".join(p["text"] for p in pages)
    return len(text.strip()) < 400 and re.search(r"no agenda|review the minutes", text, re.I) is not None


# Minutes that could not be fetched in this session: not asked again for an hour, so that
# retrying undecided cases doesn't request a missing file once per case on every search.
_FAILED = {}
_STOP_CODES = ("blocked", "bot_check", "login", "rate_limited", "robots")


def _minutes_doc(url, town, meeting_date, kind="minutes"):
    hit = _FAILED.get(url)
    if hit and time.time() - hit[1] < 3600:
        raise fetch.FetchError(hit[0], f"{url} was not available a moment ago ({hit[0]}).")
    try:
        return _doc_with_text(url, town, kind, meeting_date, expect="pdf")
    except fetch.FetchError as ex:
        if ex.code != "busy":  # a spent request budget says nothing about the file
            _FAILED[url] = (ex.code, time.time())
        raise


def _is_rehearing_request(relief):
    """The request is a motion for rehearing ("Request for Rehearing - ...", "12 MAIN ST -
    REHEARING REQUEST"), not a variance heard again after a rehearing was granted."""
    r = (relief or "")[:300]
    if re.search(r"rehearing\s+(?:was\s+)?granted|rehearing\s+of\b|reheard", r, re.I):
        return False
    return bool(re.search(r"(?:^|[-–:]\s*|\(\s*)\W*(?:motion|request|application|petition)\s+for\s+(?:a\s+)?"
                          r"(?:rehearing|reconsideration)|\b(?:rehearing|reconsideration)\s+request", r, re.I))


def _is_extension_request(relief):
    """A request to extend an earlier approval ("222 Main Street – Extension Request", "requests a
    one-year extension of the variances granted ..."), not new relief."""
    r = (relief or "")[:300]
    return bool(re.search(r"[-–—:]\s*(?:\w+\s+){0,2}?Extension\s+Request\b|\brequest(?:s|ing)?\s+(?:an?\s+|the\s+)?"
                          r"(?:(?:one|two|1|2)[- ]year\s+)?extension\s+of\b", r, re.I))


def _item_order(case_no):
    m = re.search(r"\((\d+)\)$", case_no or "")
    return int(m.group(1)) if m else 1


# Notes the town adds to a revised agenda, in capitals: "[WITHDRAWN]", "(WITHDRAWN PER APPLICANT
# REQUEST.)", "POSTPONED PER APPLICANT'S REQUEST TO THE AUGUST 17, 2031 MEETING.", "[POSTPONED TO
# THE MAY 28, 2031 MEETING PER APPLICANT REQUEST]" (not "[POSTPONED FROM ...]").
_AGENDA_NOTE_RE = re.compile(r"[\[(]\s*(WITHDRAWN|POSTPONED|CONTINUED|TABLED)\b(?!\s+FROM)[^\])]{0,120}[\])]|"
                             r"^\W*(POSTPONED|CONTINUED|TABLED)\s+(?:PER|BY|TO|AT|UNTIL)\b(?:[ \t]+[A-Z0-9’',/&-]+(?![a-z]))*|"
                             r"\b(WITHDRAWN)\W*$")


def _agenda_note(e, row):
    m = _AGENDA_NOTE_RE.search(row["relief"] or "")
    if not m:
        return None
    w = next(g for g in m.groups() if g)
    cache.execute("UPDATE cases SET minutes_doc=agenda_doc, minutes_page=agenda_page, decision=?, vote=NULL, "
                  "decision_quote=?, decision_how='agenda', vote_doc=NULL, vote_page=NULL, also_voted=NULL WHERE id=?",
                  ("withdrawn" if w == "WITHDRAWN" else "continued", " ".join(m.group(0).split())[:160], row["id"]))
    return {"confidence": "agenda"}


def _fill_decision(e, row):
    """Open the minutes of the meeting (once) and find the deciding motion for one case row.

    A date can have more than one minutes file (a site walk and the meeting); each is tried.
    """
    # Minutes first; some towns also post letters of decision or action sheets ("decision").
    # Case numbers like LU-26-126 come with letters of decision: read those first.
    if re.match(r"\s*(?:\W\s*)?WITHDRAWN\b", row["relief"] or ""):  # the agenda says so
        cache.execute("UPDATE cases SET minutes_doc=agenda_doc, minutes_page=agenda_page, decision='withdrawn', "
                      "decision_quote=?, decision_how='agenda', also_voted=NULL WHERE id=?",
                      (" ".join((row["relief"] or "").split())[:120], row["id"]))
        return {"confidence": "agenda"}
    first = "decision" if not re.fullmatch(r"\d{1,3}-\d{4}", row["case_no"]) else "minutes"
    mins = cache.query("SELECT url FROM meetings WHERE town=? AND meeting_date=? AND kind IN ('minutes','decision') "
                       "ORDER BY kind<>?, url DESC", (e["id"], row["meeting_date"], first))
    if not mins:
        # No minutes for that night (not posted yet): a later deliberative session may have decided it.
        return _decided_later(e, row) or _agenda_note(e, row) or {"minutes": "not listed"}
    errors, first_doc = [], None
    night = cache.query("SELECT case_no, address, sections, relief FROM cases WHERE town=? AND meeting_date=? AND id<>?",
                        (e["id"], row["meeting_date"], row["id"]))
    others = [x for o in night for x in (o["case_no"], o["address"]) if x]
    # Earlier requests for the same property citing the same sections ("item at 2 Main St" before
    # "item at 2 Main St (2)"): the k-th such request takes the k-th motion that fits.
    secs = lambda v: sorted(re.sub(r"[^0-9a-z]", "", x.lower()) for x in (v or "").split(","))
    twin = sum(1 for o in night if row["address"] and o["address"] == row["address"]
               and secs(o["sections"]) == secs(row["sections"]) and cases.request_kind(o["relief"]) == cases.request_kind(row["relief"])
               and _item_order(o["case_no"]) < _item_order(row["case_no"]))
    # Other requests for the same property that night (several variances, each its own item).
    siblings = [o["relief"] for o in night if row["address"] and o["address"] == row["address"] and o["relief"]]
    for mn in mins:
        try:
            doc, pages = _minutes_doc(mn["url"], e["id"], row["meeting_date"])
        except fetch.FetchError as ex:
            if ex.code in _STOP_CODES:
                raise  # the site said stop: end the search's decision reading, as indexing does
            errors.append({"minutes": f"not available ({ex.code})", "minutes_url": mn["url"]})
            continue
        first_doc = first_doc or doc
        pp = [(p["page"], p["text"]) for p in pages]
        r = cases.parse_minutes_for(row["case_no"], pp) or \
            cases.parse_decision_for(row["case_no"], row["address"], pp, others, row["sections"], twin, row["relief"],
                                     night_sections=[o["sections"] for o in night])
        if r and r.get("how") == "address" and r["decision"] in ("granted", "denied") \
                and cases.figures_conflict(row["relief"], siblings, r["quote"]):
            r = None  # the motion's figures are another request's for the property ("12 x 12 deck, 23 ft")
        r = r or cases.parse_twin_by_figures(row["address"], pp, row["relief"], siblings, others) \
            or cases.parse_by_own_heading(row["address"], pp, row["relief"], siblings, others)
        vote_from = (None, None)
        if r and (not r.get("vote") or r["vote"] == "unanimous"):
            # Letters of decision rarely give the vote; take it from the minutes when they agree
            # (a tally such as 7-0 also replaces a bare "unanimous" from an action sheet).
            for other in mins:
                if other["url"] == mn["url"]:
                    continue
                try:
                    od, op = _minutes_doc(other["url"], e["id"], row["meeting_date"], kind=None)
                except fetch.FetchError:
                    continue
                o = cases.parse_decision_for(row["case_no"], row["address"], [(p["page"], p["text"]) for p in op], others,
                                             row["sections"], twin, row["relief"],
                                             night_sections=[o["sections"] for o in night])
                if o and o["decision"] == r["decision"] and o.get("vote") and (
                        not r.get("vote") or re.fullmatch(r"\d+-0", o["vote"])):
                    r["vote"], vote_from = o["vote"], (od["id"], o["page"])
                    break
        if r and r["decision"] in ("granted", "denied") and _is_rehearing_request(row["relief"]):
            r["decision"] = "rehearing " + r["decision"]  # the request was a motion for rehearing
        elif r and r["decision"] in ("granted", "denied") and _is_extension_request(row["relief"]):
            r["decision"] = "extension " + r["decision"]  # an extension of an earlier approval, not new relief
        if r:
            cache.execute("UPDATE cases SET minutes_doc=?, minutes_page=?, decision=?, vote=?, decision_quote=?, "
                          "decision_how=?, vote_doc=?, vote_page=?, also_voted=? WHERE id=?",
                          (doc["id"], r["page"], r["decision"], r["vote"], r["quote"], r["how"], *vote_from,
                           json.dumps(r["also"]) if r.get("also") else None, row["id"]))
            return {"confidence": r["confidence"]}
    later = _decided_later(e, row) or _agenda_note(e, row)
    if later:
        return later
    if first_doc:
        cache.execute("UPDATE cases SET minutes_doc=? WHERE id=?", (first_doc["id"], row["id"]))
        d = cache.one("SELECT has_text_layer FROM documents WHERE id=?", (first_doc["id"],))
        if d and d["has_text_layer"] == 0:
            return {"minutes": "scanned (no text layer): read the pages as images with get_document_page"}
        return {"confidence": "not found"}
    return errors[0]


def _decided_later(e, row):
    """Boards that hear a case one night and deliberate at a later meeting (often one with no
    hearings on its agenda): the minutes of up to three later meetings within 60 days. Only for
    case numbers (an address may come back with a new request), and only a motion about the same
    kind of relief as a request for one kind."""
    if not (cases._number_key(row["case_no"]) or re.fullmatch(r"\d{1,3}[a-z]?-\d{4}", row["case_no"])):
        return None
    kinds = {k for k, rx in cases._KINDS if re.search(rx, (row["relief"] or "")[:600], re.I)}
    later = cache.query("SELECT meeting_date, url FROM meetings WHERE town=? AND kind='minutes' AND meeting_date>? "
                        "AND meeting_date<=date(?, '+60 days') ORDER BY meeting_date, url DESC",
                        (e["id"], row["meeting_date"], row["meeting_date"]))
    # A later meeting where the case has its own row decides it there (that row is filled in its
    # own right, and this one points to it with decided_later).
    own = {o["meeting_date"] for o in cache.query("SELECT meeting_date FROM cases WHERE town=? AND case_no=?",
                                                  (e["id"], row["case_no"]))}
    dates = [d for d in dict.fromkeys(m["meeting_date"] for m in later)][:3]
    if any(d in own for d in dates):
        return None
    around = [o["case_no"] for o in cache.query(
        "SELECT DISTINCT case_no FROM cases WHERE town=? AND meeting_date BETWEEN date(?, '-90 days') AND ? "
        "AND case_no<>?", (e["id"], row["meeting_date"], dates[-1] if dates else row["meeting_date"], row["case_no"]))
              if not o["case_no"].startswith("item ")]

    def sources():
        for m in [m for m in later if m["meeting_date"] in dates]:
            try:
                doc, pages = _minutes_doc(m["url"], e["id"], m["meeting_date"])
            except fetch.FetchError as ex:
                if ex.code in _STOP_CODES:
                    raise
                continue
            yield m["meeting_date"], doc, [(p["page"], p["text"]) for p in pages]
        # Minutes of a deliberative session posted only inside a later agenda packet (up for
        # approval): saved agendas only, nothing fetched.
        for d in cache.query("SELECT * FROM documents WHERE town=? AND kind='agenda' AND meeting_date>? "
                             "AND meeting_date<=date(?, '+60 days') ORDER BY meeting_date",
                             (e["id"], row["meeting_date"], row["meeting_date"])):
            pages = cache.get_pages(d["id"])
            cut = next((i for i, p in enumerate(pages) if i and cases._ATTACHED_MINUTES.search(p["text"][:400])), None)
            if cut:
                when = _heading_date(pages[cut]["text"][:400], d["meeting_date"])
                if when > row["meeting_date"] and when not in own:
                    yield when, d, [(p["page"], p["text"]) for p in pages[cut:]]

    for when, doc, pp in sources():
        r = cases.parse_minutes_for(row["case_no"], pp) or \
            cases.parse_decision_for(row["case_no"], None, pp, around, row["sections"], 0, row["relief"])
        if not r or r.get("how") != "named":
            continue  # only a motion that names the case number
        head = cases._CLAUSE_END.split(r["quote"] or "", maxsplit=1)[0]
        mk = cases.request_kind(head)
        several = len(kinds) > 1 and re.search(
            r"(?:variance|exception|waiver|appeal)s?\b[^.]{0,200}?(?:\band\b|\bas\s+well\s+as\b|,)\s*(?:an?\s+)?(?:[\w-]+\s+){0,2}?"
            r"(?:variance|special\s+exception|equitable\s+waiver|appeal)", row["relief"] or "", re.I)
        # A motion naming every kind of relief asked for ("approve the Equitable Waiver and the Variance").
        every = all(re.search(rx, head, re.I) for k, rx in cases._KINDS if k in kinds)
        if r["decision"] not in ("withdrawn",) and not every and (several or (mk and kinds and mk not in kinds)):
            continue  # "approve the special exception" for a variance-and-special-exception request
        if r["decision"] in ("granted", "denied") and _is_rehearing_request(row["relief"]):
            r["decision"] = "rehearing " + r["decision"]
        elif r["decision"] in ("granted", "denied") and _is_extension_request(row["relief"]):
            r["decision"] = "extension " + r["decision"]
        cache.execute("UPDATE cases SET minutes_doc=?, minutes_page=?, decision=?, vote=?, decision_quote=?, "
                      "decision_how='later', vote_doc=NULL, vote_page=NULL, also_voted=NULL WHERE id=?",
                      (doc["id"], r["page"], r["decision"], r["vote"], r["quote"], row["id"]))
        return {"confidence": r["confidence"], "decided_on": when}
    return None


def _decided_on(r, dates):
    """The date of the session that decided a 'later' row: the minutes' own date, or for minutes
    attached to a later agenda, the date in their heading ("Minutes of October 29, 2031")."""
    if r["minutes_page"]:
        d = cache.one("SELECT kind, meeting_date FROM documents WHERE id=?", (r["minutes_doc"],))
        p = cache.one("SELECT text FROM pages WHERE document_id=? AND page=?", (r["minutes_doc"], r["minutes_page"]))
        if d and d["kind"] == "agenda" and p:
            # The attached minutes start on this page or an earlier one: the nearest heading before.
            for pg in cache.query("SELECT text FROM pages WHERE document_id=? AND page<=? ORDER BY page DESC",
                                  (r["minutes_doc"], r["minutes_page"])):
                if cases._ATTACHED_MINUTES.search(pg["text"][:400]):
                    return _heading_date(pg["text"][:400], d["meeting_date"])
    return dates.get(r["minutes_doc"])


def search_zba_cases(town, street=None, section=None, text=None, frm=None, to=None, confirm=False,
                     with_decisions=True):
    e = registry.require(town)
    _meeting_adapter(e)
    years = _years(frm, to)
    pending = _index_agendas(e, years, confirm)
    if pending and pending.get("needs_confirm"):
        return pending
    partial = {k: pending[k] for k in ("years_not_yet_read", "agendas_not_yet_read") if pending.get(k)} \
        if pending and pending.get("partial") else None
    lo = str(frm) if frm and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(frm)) else f"{years[0]}-01-01"
    hi = str(to) if to and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(to)) else f"{years[-1]}-12-31"
    where, params = ["town=?", "meeting_date>=?", "meeting_date<=?"], [e["id"], lo, hi]
    rows = cache.query("SELECT * FROM cases WHERE " + " AND ".join(where) + " ORDER BY meeting_date", params)
    if street:
        wanted = [s for s in re.split(r"\s*[;|]\s*", street) if s.strip()]
        rows = [r for r in rows if r["address"] and any(cases.same_street(r["address"], w) for w in wanted)]
    if section:
        want = {s.strip().lower() for s in section.split(",") if s.strip()}
        rows = [r for r in rows if r["sections"] and want & {s.strip().lower() for s in re.split(r"[,;/&]|\band\b", r["sections"])}]
    if text:
        rows = [r for r in rows if text.lower() in (r["relief"] or "").lower()]
    notes, stopped = {}, None
    if with_decisions and not confirm and not config.HOSTED:
        # Reading decisions fetches each meeting's minutes once: ask first when that is many requests.
        undecided = {r["meeting_date"] for r in rows if r["decision"] is None}
        listed = {m["meeting_date"] for m in cache.query(
            "SELECT DISTINCT meeting_date FROM meetings WHERE town=? AND kind='minutes'", (e["id"],))}
        saved = {d["meeting_date"] for d in cache.query(
            "SELECT DISTINCT meeting_date FROM documents WHERE town=? AND kind='minutes'", (e["id"],))}
        need = (undecided & listed) - saved
        if len(need) > config.CONFIRM_THRESHOLD_REQUESTS:
            return {"needs_confirm": True, "estimate": _estimate(len(need), _host_delay(e)),
                    "message": f"Reading the decisions needs the minutes of {len(need)} meetings from the "
                               "town's site. Ask the user, then call again with confirm=true, or narrow "
                               "the dates."}
    if with_decisions:
        for r in rows:
            # Retry every undecided case: minutes may have been posted since, or the parser
            # improved. Saved minutes are read from this computer, not fetched again.
            if r["decision"] is None and not stopped:
                try:
                    notes[r["id"]] = _fill_decision(e, r)
                except fetch.FetchError as ex:  # only the stop codes reach here
                    stopped = f"Stopped reading decisions: {ex} [{ex.code}]. Try again later."
        if rows:
            ids = ",".join(str(r["id"]) for r in rows)
            rows = cache.query(f"SELECT * FROM cases WHERE id IN ({ids}) ORDER BY meeting_date")
    docs, dates = {}, {}
    for d in cache.query("SELECT id, url, meeting_date FROM documents WHERE town=?", (e["id"],)):
        docs[d["id"]], dates[d["id"]] = d["url"], d["meeting_date"]
    decided = {}
    for r in rows:
        if r["decision"]:
            decided.setdefault(r["case_no"], []).append(r["meeting_date"])
    out = []
    for r in rows:
        later = [d for d in decided.get(r["case_no"], []) if d > r["meeting_date"]]
        note = notes.get(r["id"]) if not r["decision"] else None
        out.append({
            **({"decided_later": min(later)} if not r["decision"] and later else {}),
            # Decided here and again later under the same number: part of the request postponed, a
            # revised request, an extension or a rehearing.
            **({"also_decided_later": later,
                "also_decided_later_note": "The same case number has a decision at a later meeting too (part "
                                           "of the request postponed, a revised request, an extension or a "
                                           "rehearing). Read both before relying on either."}
               if r["decision"] and r["decision"] != "continued" and later
               and not r["case_no"].startswith("item ") else {}),
            **({"decision_note": note} if note and note.get("confidence") != "not found" else {}),
            "meeting_date": r["meeting_date"], "case_no": r["case_no"], "address": r["address"],
            "map_lot": r["map_lot"], "district": r["district"], "sections": r["sections"],
            "relief": r["relief"],
            "decision": r["decision"], "vote": r["vote"], "decision_quote": r["decision_quote"],
            "listed_in": {"kind": "minutes" if r["extracted_by"] == "pattern-from-minutes" else "agenda",
                          "url": docs.get(r["agenda_doc"]), "page": r["agenda_page"]},
            "minutes": {"url": docs.get(r["minutes_doc"]), "page": r["minutes_page"]} if r["minutes_doc"] else None,
            **({"vote_from": {"url": docs.get(r["vote_doc"]), "page": r["vote_page"],
                              "note": "The vote is in this document, not on the decision's page."}}
               if r.get("vote_doc") else {}),
            "unverified": [f for f, v in (("decision", r["decision"]), ("vote", r["vote"])) if not v]
                          or None,
            **({"check": "The motion in the minutes does not name this case number (it sits in this "
                         "case's section of the minutes). Read the page before relying on it."}
               if r.get("decision_how") == "section" else {}),
            **({"check": "The minutes name neither a case number nor an address for this request: the motion "
                         "was matched by the ordinance sections it cites, which no other request that night "
                         "cites. Read the page before relying on it."}
               if r.get("decision_how") == "sections" else {}),
            **({"check": "The agenda itself notes this request as withdrawn or postponed (see "
                                   "decision_quote); not from the minutes."}
               if r.get("decision_how") == "agenda" else {}),
            **({"decided_on": _decided_on(r, dates),
                "check": "Decided at a later meeting (deliberations), whose minutes are linked: the vote "
                         "date for appeal deadlines is decided_on, not meeting_date."}
               if r.get("decision_how") == "later" else {}),
            **({"check": "The decision was matched by the request's own wording, reprinted in the minutes (no "
                         "case number or house number to match). Read the page to confirm."}
               if r.get("decision_how") == "text" else {}),
            **({"check": "Several requests for this property that night: the motion was matched by the figures it "
                         "repeats from this request only (distances, sizes), not by a case number or address. "
                         "Read the page to confirm."}
               if r.get("decision_how") == "figures" else {}),
            **({"check": "Several requests for this property that night: the motion was matched by its place under "
                         "this request's own item heading (it names neither the case number, the address nor figures "
                         "of its own). Read the page to confirm."}
               if r.get("decision_how") == "heading" else {}),
            **({"check": "The minutes announce this by item number only (\"Applications #1 and #2 have been "
                         "postponed\"): matched by the number of this request's own item heading. Read the page to confirm."}
               if r.get("decision_how") == "item" else {}),
            **({"check": "The decision was matched by the applicant's name, in the motion, an announcement or the "
                         "item heading the motion falls under (the minutes name neither the case number nor the "
                         "address). Read the page to confirm it is this request."}
               if r.get("decision_how") == "applicant" else {}),
            **({"check": "The request gives a street without a house number: the motion was matched by that street "
                         "and lot number and by this request's own section. Read the page to confirm it is this "
                         "request."}
               if r.get("decision_how") == "place" else {}),
            **({"also_voted": {**json.loads(r["also_voted"]),
                               "note": "A later motion in this case's part of the minutes reached another outcome "
                                       "(part of the request decided the other way, a revised request, or another request heard "
                                       "with it). "
                                       "Read the page before relying on the decision above."}}
               if r.get("also_voted") else {}),
            **({"recommendation_only": "The board only recommended: another body makes the decision (for "
                                       "Portsmouth's Pease property, the Pease Development Authority board). "
                                       "Find that body's action before relying on the outcome or computing a deadline."}
               if (r["decision"] or "").startswith("recommended") else {}),
            **({"check": "The decision was matched by the property address, not a case number. If the "
                         "property had more than one request that night, read the page to see which "
                         "one this motion decided."}
               if r.get("decision_how") == "address" else {}),
        })
    # Meetings that mention a case without a hearing row (reconsideration, rehearing request,
    # findings): searched in saved documents only.
    other = {}
    for cn in dict.fromkeys(r["case_no"] for r in rows):
        heard = {r["meeting_date"] for r in rows if r["case_no"] == cn}
        seen = set()
        if re.fullmatch(r"\d{1,3}-\d{4}", cn):
            num, yr = cn.split("-")
            # The search splits "18-2031" into two words, so dates ("March 18, 2031") match too.
            exact = re.compile(rf"(?<![\d/]){int(num)}\s*-\s*{yr}(?!\d)|(?<![\d/])0{int(num)}\s*-\s*{yr}(?!\d)")
            hits = cache.search(f"{int(num):02d}-{yr}", e["id"], None, 100)
            if int(num) < 10:  # "5-2024" as well as "05-2024"
                hits += cache.search(f"{int(num)}-{yr}", e["id"], None, 100)
        elif cases._number_key(cn):
            # Other numbering ("Z2031-03", "LU-31-27"): deliberations at a later session, rehearings.
            exact = re.compile(cases._number_key(cn), re.I)
            hits = cache.search(cn, e["id"], None, 100)
        else:
            continue
        for h in hits:
            if not h["meeting_date"] or h["meeting_date"] in heard or h["meeting_date"] < min(heard) or (h["meeting_date"], h["kind"]) in seen:
                continue
            pg = cache.one("SELECT p.text FROM pages p JOIN documents d ON d.id=p.document_id "
                           "WHERE d.url=? AND p.page=?", (h["url"], h["page"]))
            if not pg or not exact.search(pg["text"]):
                continue
            seen.add((h["meeting_date"], h["kind"]))
            other.setdefault(cn, []).append({k: h[k] for k in ("meeting_date", "kind", "url", "page", "snippet")})
        if cn in other:
            other[cn].sort(key=lambda x: (x["meeting_date"], x["kind"] or ""))
    return {"town": e["name"], "years": f"{years[0]}-{years[-1]}", "count": len(out), "cases": out,
            **({"also_mentioned": other,
                "also_mentioned_note": "Later meetings whose saved agenda or minutes name the case (for "
                                       "example a rehearing request or reconsideration). Only documents "
                                       "already saved are searched; open the minutes of those meetings "
                                       "to see what happened."} if other else {}),
            **({"stopped": stopped} if stopped else {}),
            **({"not_yet_read": partial, "note": HOSTED_PARTIAL} if partial else {}),
            "method": "Cases found in agendas (or in the minutes where the town posted no agenda); decisions and votes read from that meeting's minutes by "
                      "pattern. Rows with 'unverified' fields, or a 'check' note, need the minutes page read. A case heard at "
                      "several meetings appears once per meeting.",
            **({"fetch_errors": pending["errors"]} if pending and pending.get("errors") else {})}


def index_status(town=None):
    q = "SELECT * FROM index_jobs" + (" WHERE town=?" if town else "") + " ORDER BY updated_at DESC"
    jobs = cache.query(q, (registry.require(town)["id"],) if town else ())
    cov = cache.query("SELECT town, min(meeting_date) AS first, max(meeting_date) AS last, count(*) AS docs "
                      "FROM documents WHERE kind IN ('agenda','minutes') GROUP BY town")
    return {"jobs": jobs, "cached_meeting_documents": cov, "full_text_search": cache.has_fts()}


def search_index(query, town=None, kind=None):
    t = registry.require(town)["id"] if town else None
    query = "".join(ch for ch in str(query) if ch.isprintable() or ch == " ")
    return {"query": query, "hits": cache.search(query, t, kind),
            "note": "Searches only documents already saved on this computer; nothing new is fetched."}


def deadline(vote_date, kind, holidays=None):
    return deadlines.compute(vote_date, kind, holidays or ())


def get_property_card(town, address=None, map_lot=None):
    e = registry.require(town)
    pc = e.get("property_cards") or {}
    if pc.get("adapter") in (None, "manual"):
        return {"manual": True, "town": e["name"], "card_site": pc.get("url"),
                "reason": pc.get("automation_note") or "The property-card site does not allow automated access.",
                "how_to": ["Open the card site in your browser and search the address or map/lot.",
                           "Save each card as PDF (Print > Save as PDF) into the case folder's inputs/cards/.",
                           "Then ask Claude to read the saved cards."]}
    if pc.get("adapter") != "vision":
        return {"error": f"Property-card adapter '{pc.get('adapter')}' is not supported.", "card_site": pc.get("url")}
    if not (address or map_lot):
        return {"error": "Give an address or a map/lot."}
    cands = vision.lookup(pc, address, map_lot)
    if not cands:
        return {"found": False, "card_site": pc.get("url"),
                "message": "No parcel matched. Try the street number and name as the assessor writes them "
                           "(e.g. '12 MAIN ST'), or the map/lot."}
    if map_lot and len(cands) > 1:  # an address with several parcels: narrow by map/lot
        def parts(s):
            return [x.lstrip("0") or "0" for x in re.split(r"[\s/\-]+", s or "") if x]
        by_ml = [c for c in cands if parts(c.get("mblu") or c["value"])[:len(parts(map_lot))] == parts(map_lot)]
        cands = by_ml or cands
    want = (address or "").upper().split()
    exact = [c for c in cands if want and c["value"].split() == want] if len(cands) > 1 else cands
    if len(cands) > 1 and len(exact) != 1:
        return {"found": False, "choose_one": cands[:15],
                "message": "More than one parcel matched. Ask the user which one, then call again with "
                           "that exact address or map/lot."}
    c = (exact or cands)[0]
    # The site's look-up completes what was typed ("1 MAIN ST" finds "10 MAIN ST"): a different
    # street number is another property, so ask instead of returning it as the answer.
    if want and not map_lot and c["value"].split()[:1] != want[:1] and want[0][:1].isdigit():
        return {"found": False, "choose_one": cands[:15],
                "message": f"No parcel is listed at exactly {' '.join(want)}; the closest match is shown. "
                           "Ask the user to confirm the address, or call again with the map/lot."}
    url = vision.parcel_url(pc, c["pid"])
    # Read through the document cache, so quotes from the card can be cited and checked later.
    doc, _ = _doc_with_text(url, e["id"], "property_card", expect="html")
    from pathlib import Path
    card = vision.parse_parcel(Path(doc["file_path"]).read_bytes().decode("utf-8", "replace"))
    if not card.get("location"):
        return {"error": "The card page did not look as expected.", "card_url": url,
                "registry_field": f"{e['id']}.property_cards"}
    return {"town": e["name"], "card_url": url, "card": card, "read_on": doc["fetched_at"][:10],
            "note": "Assessor data: useful evidence but not the official public record (the site says so). "
                    "Cite the card URL; confirm areas and dates on the plans and deeds."}
