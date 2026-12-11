#!/usr/bin/env python3
"""Copy a data folder's cache for the hosted service, keeping only public records.

Usage: export_public_cache.py SOURCE_DATA_DIR DEST_DATA_DIR [PATH_WHERE_IT_WILL_RUN]

PATH_WHERE_IT_WILL_RUN is the data folder's path on the server (e.g. /data in a container);
file paths in the cache are rewritten to it. Default: DEST_DATA_DIR.

Keeps documents fetched from https addresses (town records) with their pages, files, meetings,
listings, cases and robots.txt copies. Drops everything else: files read from the computer,
property cards (they show which parcels were looked up), the fetch log, page images and any reading-tools environment or speech model. DEST must not
exist yet. Standard library only.
"""

import shutil
import sqlite3
import sys
from pathlib import Path


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    src, dest = Path(sys.argv[1]), Path(sys.argv[2])
    run_at = sys.argv[3] if len(sys.argv) == 4 else str(dest.resolve())
    if dest.exists():
        sys.exit(f"{dest} already exists")
    (dest / "files").mkdir(parents=True)
    out = dest / "cache.sqlite"
    with sqlite3.connect(f"file:{src / 'cache.sqlite'}?mode=ro", uri=True) as a, sqlite3.connect(out) as b:
        a.backup(b)
    c = sqlite3.connect(out)
    # Drop files read from the computer, and property cards: which parcels were looked up says
    # who was interested in them. Cards are fetched again when someone asks.
    drop = "url NOT LIKE 'https://%' OR kind = 'property_card'"
    gone = [r[0] for r in c.execute(f"SELECT id FROM documents WHERE {drop}")]
    for did in gone:
        c.execute("DELETE FROM pages WHERE document_id=?", (did,))
        c.execute("DELETE FROM pages_fts WHERE document_id=?", (did,))
        c.execute("UPDATE cases SET agenda_doc=NULL WHERE agenda_doc=?", (did,))
    c.execute(f"DELETE FROM documents WHERE {drop}")
    c.execute("DELETE FROM meetings WHERE url NOT LIKE 'https://%'")
    c.execute("DELETE FROM fetch_log")
    kept = 0
    for (fp,) in c.execute("SELECT file_path FROM documents WHERE file_path IS NOT NULL").fetchall():
        name = Path(fp).name
        p = src / "files" / name
        if p.exists():
            shutil.copy2(p, dest / "files" / name)
            kept += 1
    c.execute("UPDATE documents SET file_path = ? || substr(file_path, instr(file_path, 'files/'))",
              (run_at.rstrip("/") + "/",))
    c.commit()
    c.execute("VACUUM")
    left = c.execute("SELECT count(*) FROM documents WHERE url NOT LIKE 'https://%'").fetchone()[0]
    print(f"removed {len(gone)} local documents and property cards; kept {kept} files; non-https left: {left}")


if __name__ == "__main__":
    main()
