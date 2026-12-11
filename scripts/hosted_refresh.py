#!/usr/bin/env python3
"""Nightly update for the hosted service: index this year's and last year's ZBA records.

Usage: hosted_refresh.py [TOWN ...]      (default: every town in the public registry)

Runs with the same data folder as the server (NHZBA_DATA_DIR). Requests keep the towns'
robots.txt rules and crawl delays; there is no per-request budget here. Also deletes page
images older than a day, and keeps the request log to the last day,
with no addresses. Prints counts only, never document text. Standard library only.
"""

import datetime
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

from nhzba import cache, config, fetch, registry, service  # noqa: E402


def clean_renders(max_age=86400):
    d = config.data_dir() / "renders"
    gone = 0
    for f in d.glob("*.png") if d.exists() else ():
        if time.time() - f.stat().st_mtime > max_age:
            f.unlink(missing_ok=True)
            gone += 1
    return gone


def main(towns):
    fetch.start_budget(None)
    year = datetime.date.today().year
    frm, to = str(year - 1), str(year)
    towns = towns or sorted(i for i, e in registry.all_towns().items() if e.get("_origin") == "public" and "_error" not in e)
    failed = 0
    for town in towns:
        try:
            m = service.list_zba_meetings(town, frm, to, confirm=True)
            c = service.search_zba_cases(town, frm=frm, to=to, confirm=True)
            print(f"{town}: {len(m.get('meetings', []))} meetings, {len(c.get('cases', []))} cases", flush=True)
        except Exception as exc:  # keep going with the other towns
            failed += 1
            print(f"{town}: failed ({type(exc).__name__})", flush=True)
    print(f"renders removed: {clean_renders()}", flush=True)
    cache.execute("UPDATE fetch_log SET url=NULL WHERE url IS NOT NULL")
    cache.execute("DELETE FROM fetch_log WHERE ts < ?", (time.time() - 86400,))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
