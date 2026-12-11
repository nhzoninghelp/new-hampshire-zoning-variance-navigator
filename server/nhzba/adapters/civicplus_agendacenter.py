"""CivicPlus Agenda Center (used by many NH towns): yearly listings and agenda/minutes files.

Listing: POST {base}/AgendaCenter/UpdateCategoryList with year and catID returns an HTML
fragment; files are /AgendaCenter/ViewFile/{Agenda|Minutes}/_MMDDYYYY-ID.
"""

import re
from datetime import date

from .. import cache, fetch

FILE_RE = re.compile(r'href="(/AgendaCenter/ViewFile/(Agenda|Minutes)/_(\d{2})(\d{2})(\d{4})-(\d+))"([^>]*)', re.I)
LABEL_RE = re.compile(r'aria-label="([^"]*)"', re.I)


class SiteChanged(Exception):
    pass


def _cfg(entry):
    m = entry.get("meetings") or {}
    if m.get("adapter") != "civicplus_agendacenter":
        raise ValueError("not a CivicPlus Agenda Center town")
    for k in ("base", "category_id"):
        if not m.get(k):
            raise SiteChanged(f"registry entry {entry['id']}.meetings.{k} is missing")
    return m


def list_year(entry, year, refresh=False):
    """Fetch (once) and parse one year's listing into the meetings table. Returns rows."""
    m = _cfg(entry)
    town = entry["id"]
    done = cache.one("SELECT fetched_at FROM listings WHERE town=? AND year=?", (town, year))
    # Past years are fetched once. The current year's listing (and last year's, until March) is
    # refreshed at most every 12 hours, and only when the caller asks for it.
    # Last year's listing also stays open until March: minutes are often posted weeks later.
    open_year = year == date.today().year or (done and done["fetched_at"][:10] < f"{year + 1}-03-01")
    stale = bool(done) and bool(open_year) and _age_hours(done["fetched_at"]) > 12
    if not done or (refresh and stale):
        fetch.set_min_delay(_host(m["base"]), m.get("min_delay_s", 0))
        url = m["base"].rstrip("/") + "/AgendaCenter/UpdateCategoryList"
        try:
            body, _, _ = fetch.get(url, data={"year": str(year), "catID": str(m["category_id"])}, expect="html")
        except fetch.FetchError as ex:
            if "HTTP 400" not in str(ex):
                raise
            # Some sites accept only the newer form of the request: a GET with all its fields.
            body, _, _ = fetch.get(f"{url}?year={year}&catID={m['category_id']}&startDate=&endDate=&term="
                                   f"&prevVersionScreen=false", expect="html")
        html = body.decode("utf-8", "replace")
        found = 0
        for mm in FILE_RE.finditer(html):
            path, kind, mo, dd, yy, _id, rest = mm.groups()
            lm = LABEL_RE.search(rest)
            label = lm.group(1) if lm else None
            if int(yy) != year:
                continue
            url = m["base"].rstrip("/") + path
            cache.execute("INSERT OR IGNORE INTO meetings(town, meeting_date, kind, url, label, listed_at) "
                          "VALUES(?,?,?,?,?,?)",
                          (town, f"{yy}-{mo}-{dd}", kind.lower(), url, label, cache.now_iso()))
            found += 1
        if found == 0 and "AgendaCenter" not in html and "table" not in html:
            raise SiteChanged(f"The {entry['name']} Agenda Center listing for {year} did not look as expected. "
                              f"Check registry entry {town}.meetings (base, category_id; last verified "
                              f"{entry.get('last_verified')}).")
        cache.execute("INSERT OR REPLACE INTO listings(town, year, fetched_at) VALUES(?,?,?)",
                      (town, year, cache.now_iso()))
    return cache.query("SELECT meeting_date, kind, url, label FROM meetings WHERE town=? "
                       "AND substr(meeting_date,1,4)=? ORDER BY meeting_date", (town, str(year)))


def _age_hours(iso):
    from datetime import datetime, timezone
    t = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600


def _host(url):
    from urllib.parse import urlsplit
    return urlsplit(url).hostname
