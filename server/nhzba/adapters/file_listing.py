"""Meeting files listed on an ordinary web page: a date heading followed by that meeting's links.

Used where a town publishes ZBA files as a dated list (for example a Drupal "archived meetings"
view). Registry fields under `meetings`:

  "adapter": "file_listing",
  "url": "https://.../archived-meetings",        # first page of the list (newest first)
  "pager": "?page={n}",                            # optional; pages are numbered from 0
  "max_pages": 20,
  "date_heading": "<h2>\\s*([A-Z][a-z]+ \\d{1,2}, \\d{4})\\s*</h2>",   # optional regex, group 1 = date
  "kinds": {"minutes": "minutes", "agenda": "agenda", ...}   # link text (lower case) -> kind

Links are matched to a kind by the first `kinds` key found in the link text, so put the more
specific keys first ("revised agenda" before "agenda"). Links with no matching key are skipped.
"""
import html as htmlmod
import re
from datetime import date, datetime
from urllib.parse import urljoin, urlsplit

from .. import cache, fetch

DEFAULT_HEADING = r"<h2[^>]*>\s*([A-Z][a-z]+\.? \d{1,2}, \d{4})\s*</h2>"
LINK_RE = re.compile(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)


class SiteChanged(Exception):
    pass


def _parse_date(s):
    s = s.replace(".", "")
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def heading_dates(page_html, heading=None):
    """The meeting dates (ISO) a listing page shows, whether or not their links are recognised."""
    found = (_parse_date(htmlmod.unescape(m.group(1)).strip())
             for m in re.compile(heading or DEFAULT_HEADING).finditer(page_html))
    return [d.isoformat() for d in found if d]


def parse_page(page_html, base_url, kinds, heading=None):
    """Return [(meeting_date ISO, kind, url, label)] from one listing page."""
    hre = re.compile(heading or DEFAULT_HEADING)
    marks = [(m.start(), m.end(), _parse_date(htmlmod.unescape(m.group(1)).strip())) for m in hre.finditer(page_html)]
    out = []
    for i, (_, end, d) in enumerate(marks):
        if not d:
            continue
        block = page_html[end: marks[i + 1][0] if i + 1 < len(marks) else len(page_html)]
        for lm in LINK_RE.finditer(block):
            href = htmlmod.unescape(lm.group(1)).strip()
            text = " ".join(htmlmod.unescape(re.sub(r"<[^>]+>", " ", lm.group(2))).split())
            low = text.lower()
            kind = next((v for k, v in kinds.items() if k in low), None)
            if not kind or href.startswith(("data:", "mailto:", "#")):
                continue
            url = urljoin(base_url, href).replace(" ", "%20")
            if urlsplit(url).scheme != "https":
                continue
            out.append((d.isoformat(), kind, url, text))
    return out


def list_year(entry, year, refresh=False):
    """Walk the list from the newest page until meetings older than `year` appear."""
    m = entry["meetings"]
    town = entry["id"]
    done = cache.one("SELECT fetched_at FROM listings WHERE town=? AND year=?", (town, year))
    open_year = year == date.today().year or (done and done["fetched_at"][:10] < f"{year + 1}-03-01")
    if not done or (refresh and open_year and _age_hours(done["fetched_at"]) > 12):
        host = urlsplit(m["url"]).hostname
        fetch.set_min_delay(host, m.get("min_delay_s", 0))
        oldest_seen, newest_seen, ended = None, None, True
        for n in range(int(m.get("max_pages", 20))):
            url = m["url"] if n == 0 else m["url"] + m.get("pager", "?page={n}").format(n=n)
            body, _, final = fetch.get(url, expect="html")
            page = body.decode("utf-8", "replace")
            rows = parse_page(page, final, m["kinds"], m.get("date_heading"))
            # A page of meetings with no file of a known kind (cancelled, packet only) is not the end.
            shown = heading_dates(page, m.get("date_heading"))
            if not rows and not shown:
                if n == 0:
                    raise SiteChanged(f"The {entry['name']} meeting list did not look as expected. Check "
                                      f"registry entry {town}.meetings (url, date_heading, kinds; last "
                                      f"verified {entry.get('last_verified')}).")
                break  # past the last page
            for d, kind, u, label in rows:
                cache.execute("INSERT OR IGNORE INTO meetings(town, meeting_date, kind, url, label, listed_at) "
                              "VALUES(?,?,?,?,?,?)", (town, d, kind, u, label, cache.now_iso()))
            dates = [r[0] for r in rows] + shown + [x for x in (oldest_seen, newest_seen) if x]
            oldest_seen, newest_seen = min(dates), max(dates)
            if oldest_seen < f"{year}-01-01":
                ended = False
                break
        else:
            ended = False  # stopped at max_pages, not at the end of the list
        # The oldest year seen is complete only if the list ended there; later years are complete.
        y0 = year if not oldest_seen else int(oldest_seen[:4]) + (0 if ended else 1)
        y1 = max(year, int(newest_seen[:4])) if newest_seen else year
        # A list walked to its end also settles years older than anything on it (no meetings).
        for y in range(min(y0, year) if ended else y0, y1 + 1):
            cache.execute("INSERT OR REPLACE INTO listings(town, year, fetched_at) VALUES(?,?,?)",
                          (town, y, cache.now_iso()))
        if not ended and year < y0:
            raise LookupError(f"The {entry['name']} meeting list is longer than the {m.get('max_pages', 20)} pages "
                              f"read; {year} lies beyond them. Open {m['url']} in a browser for those years.")
    return cache.query("SELECT meeting_date, kind, url, label FROM meetings WHERE town=? "
                       "AND substr(meeting_date,1,4)=? ORDER BY meeting_date", (town, str(year)))


def _age_hours(iso):
    from datetime import timezone
    t = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600
