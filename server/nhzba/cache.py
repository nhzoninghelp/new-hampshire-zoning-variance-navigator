"""Local cache: fetched documents, their pages' text, extracted cases, index jobs.

SQLite with FTS5 full-text search when available (plain LIKE search otherwise).
"""

import sqlite3
import threading
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
  id INTEGER PRIMARY KEY, url TEXT UNIQUE, town TEXT, kind TEXT, meeting_date TEXT, title TEXT,
  fetched_at TEXT, http_status INTEGER, sha256 TEXT, file_path TEXT, content_type TEXT,
  page_count INTEGER, has_text_layer INTEGER, source_listing TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS pages(
  document_id INTEGER, page INTEGER, text TEXT, text_method TEXT,
  PRIMARY KEY(document_id, page));
CREATE TABLE IF NOT EXISTS meetings(
  town TEXT, meeting_date TEXT, kind TEXT, url TEXT, label TEXT, listed_at TEXT,
  PRIMARY KEY(town, meeting_date, kind, url));
CREATE TABLE IF NOT EXISTS listings(
  town TEXT, year INTEGER, fetched_at TEXT, PRIMARY KEY(town, year));
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, town TEXT, case_no TEXT, meeting_date TEXT, address TEXT,
  street_norm TEXT, map_lot TEXT, district TEXT, relief TEXT, sections TEXT,
  agenda_doc INTEGER, agenda_page INTEGER, minutes_doc INTEGER, minutes_page INTEGER,
  decision TEXT, vote TEXT, decision_quote TEXT, extracted_by TEXT, decision_how TEXT,
  UNIQUE(town, case_no, meeting_date));
CREATE TABLE IF NOT EXISTS index_jobs(
  town TEXT, kind TEXT, from_year INTEGER, to_year INTEGER, total INTEGER, done INTEGER,
  state TEXT, started_at TEXT, updated_at TEXT, PRIMARY KEY(town, kind, from_year, to_year));
CREATE TABLE IF NOT EXISTS fetch_log(ts REAL, host TEXT, url TEXT, status INTEGER, bytes INTEGER);
CREATE INDEX IF NOT EXISTS fetch_log_host ON fetch_log(host, ts);
CREATE TABLE IF NOT EXISTS robots(host TEXT PRIMARY KEY, fetched_at REAL, status INTEGER, body TEXT);
"""

_lock = threading.Lock()
_conn = None
_fts = None


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def db():
    global _conn, _fts
    if _conn is None:
        path = config.data_dir() / "cache.sqlite"
        _conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        cols = {r[1] for r in _conn.execute("PRAGMA table_info(cases)")}
        if "decision_how" not in cols:  # caches made by 0.1.0 development builds
            _conn.execute("ALTER TABLE cases ADD COLUMN decision_how TEXT")
        if "vote_doc" not in cols:  # where a vote came from when it is not on the decision's page
            _conn.execute("ALTER TABLE cases ADD COLUMN vote_doc INTEGER")
            _conn.execute("ALTER TABLE cases ADD COLUMN vote_page INTEGER")
        if "also_voted" not in cols:  # a later motion in the case's part of the minutes with another outcome
            _conn.execute("ALTER TABLE cases ADD COLUMN also_voted TEXT")
        try:
            _conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5("
                "text, document_id UNINDEXED, page UNINDEXED, tokenize='porter unicode61')"
            )
            _fts = True
        except sqlite3.OperationalError:
            _fts = False
        _conn.commit()
    return _conn


def has_fts():
    db()
    return _fts


def execute(sql, params=()):
    with _lock:
        cur = db().execute(sql, params)
        db().commit()
        return cur


def query(sql, params=()):
    with _lock:
        return [dict(r) for r in db().execute(sql, params).fetchall()]


def one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def store_pages(document_id, pages, method):
    """pages: list of strings, page 1 first."""
    with _lock:
        c = db()
        c.execute("DELETE FROM pages WHERE document_id=?", (document_id,))
        if _fts:
            c.execute("DELETE FROM pages_fts WHERE document_id=?", (document_id,))
        for i, text in enumerate(pages, start=1):
            c.execute(
                "INSERT INTO pages(document_id, page, text, text_method) VALUES(?,?,?,?)",
                (document_id, i, text, method),
            )
            if _fts:
                c.execute(
                    "INSERT INTO pages_fts(text, document_id, page) VALUES(?,?,?)",
                    (text, document_id, i),
                )
        c.commit()


def get_pages(document_id):
    return query("SELECT page, text, text_method FROM pages WHERE document_id=? ORDER BY page",
                 (document_id,))


def search(q, town=None, kind=None, limit=25):
    """Full-text search over cached pages. Returns hits with a short snippet."""
    db()
    params = []
    where = []
    if town:
        where.append("d.town = ?")
        params.append(town)
    if kind:
        where.append("d.kind = ?")
        params.append(kind)
    extra = (" AND " + " AND ".join(where)) if where else ""
    q = q.strip()
    if not q.replace('"', "").strip():
        return []
    if _fts:
        sql = (
            "SELECT d.url, d.town, d.kind, d.meeting_date, d.title, f.page, "
            "snippet(pages_fts, 0, '[', ']', ' … ', 24) AS snippet "
            "FROM pages_fts f JOIN documents d ON d.id = f.document_id "
            "WHERE pages_fts MATCH ?" + extra + " ORDER BY rank LIMIT ?"
        )
        fts_q = " ".join('"' + w.replace('"', "") + '"' for w in q.split() if w)
        return query(sql, [fts_q] + params + [limit])
    sql = (
        "SELECT d.url, d.town, d.kind, d.meeting_date, d.title, p.page, "
        "substr(p.text, max(1, instr(lower(p.text), lower(?)) - 80), 200) AS snippet "
        "FROM pages p JOIN documents d ON d.id = p.document_id "
        "WHERE lower(p.text) LIKE ?" + extra + " LIMIT ?"
    )
    q = q.replace('"', "")  # phrase quotes are search syntax, not text
    return query(sql, [q, f"%{q.lower()}%"] + params + [limit])
