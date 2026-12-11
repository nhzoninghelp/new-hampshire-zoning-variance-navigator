"""Polite HTTP: robots.txt, per-host delay, back-off, block detection, local file cache.

Every request goes through `get()`. Rules:
- https only; one request at a time per host;
- delay between requests to a host = max(1 s, robots.txt Crawl-delay, registry min_delay_s);
- robots.txt is honoured for our User-Agent (cached 24 h);
- 429/503: honour Retry-After, else back off 60, 120, 240 s; stop after 3;
- 401/403, a login page or a CAPTCHA/bot check: stop and report; never work around it.
"""

import hashlib
import ipaddress
import re
import socket
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

from . import cache, config


class FetchError(Exception):
    """A request that could not be completed; `code` is a short machine-readable reason."""

    def __init__(self, code, message, url=None):
        super().__init__(message)
        self.code = code
        self.url = url


BLOCK_MARKERS = re.compile(
    r"captcha|cf-challenge|challenge-platform|cf_chl_|attention required|are you a robot|"
    r"access denied|please enable javascript and cookies",
    re.I,
)
LOGIN_MARKERS = re.compile(r"<input[^>]+type=[\"']?password", re.I)

_host_delay = {}  # host -> extra delay requested by the caller (registry min_delay_s)


def set_min_delay(host, seconds):
    _host_delay[host] = max(_host_delay.get(host, 0), float(seconds or 0))


def _public(url, schemes=("https",)):
    """Only public https hosts: never this computer or the local network (a router's admin page),
    whatever address a document or a redirect names."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in schemes or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return True  # unresolvable: the request itself will fail and say so
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:  # also shared space such as 100.64.0.0/10
            return False
    return True


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _public(newurl, ("https", "http")):  # a town site moving a file: any public address
            raise FetchError("not_public", f"The site redirected to an address that is not a public https site: "
                                           f"{newurl}", newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirect)


def _raw_request(url, data=None, headers=None):
    if not _public(url):
        raise FetchError("not_public", f"Only public https sites are fetched, not this computer or the local "
                                       f"network: {url}", url)
    req = urllib.request.Request(url, data=data, headers={"User-Agent": config.USER_AGENT, **(headers or {})})
    try:
        with _opener.open(req, timeout=config.REQUEST_TIMEOUT_S) as r:
            body = r.read(config.MAX_DOWNLOAD_BYTES + 1)
            if len(body) > config.MAX_DOWNLOAD_BYTES:
                raise FetchError("too_large", "File is larger than the 80 MB limit.", url)
            return r.status, dict(r.headers), body, r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() if e.fp else b"", url


def _robots(host, scheme="https"):
    row = cache.one("SELECT fetched_at, status, body FROM robots WHERE host=?", (host,))
    # Keep a verdict for a day; retry a failed robots.txt (429/5xx) after 10 minutes.
    if not row or time.time() - row["fetched_at"] > (600 if row["status"] == 429 or row["status"] >= 500 else 86400):
        _wait_turn(host, 1.0)
        try:
            status, _, body, _ = _raw_request(f"{scheme}://{host}/robots.txt")
        except (urllib.error.URLError, OSError, FetchError) as e:
            raise FetchError("unreachable", f"Could not reach {host} ({e}).")
        _log(host, f"{scheme}://{host}/robots.txt", status, len(body))
        text = body.decode("utf-8", "replace") if status == 200 else ""
        cache.execute("INSERT OR REPLACE INTO robots(host, fetched_at, status, body) VALUES(?,?,?,?)",
                      (host, time.time(), status, text))
        row = {"status": status, "body": text}
    rp = urllib.robotparser.RobotFileParser()
    if row["status"] in (401, 403) or row["status"] == 429 or row["status"] >= 500:
        rp.disallow_all = True  # RFC 9309: an unreachable robots.txt means "do not crawl"
    else:
        rp.parse(row["body"].splitlines())
    return rp


# We are a user-directed tool working for Claude, so rules a site writes for Anthropic's agents
# apply to us too: a request must be allowed for our own name AND for each of these.
ANTHROPIC_AGENTS = ("Claude-User", "ClaudeBot", "anthropic-ai")


def crawl_delay(host):
    rp = _robots(host)
    delays = [rp.crawl_delay(a) for a in (config.USER_AGENT, "*") + ANTHROPIC_AGENTS]
    d = max([float(x) for x in delays if x] or [0])
    return max(config.MIN_DELAY_S, d, _host_delay.get(host, 0))


def allowed(url):
    p = urllib.parse.urlsplit(url)
    rp = _robots(p.hostname)
    return all(rp.can_fetch(a, url) for a in (config.USER_AGENT,) + ANTHROPIC_AGENTS)


def _wait_turn(host, delay):
    row = cache.one("SELECT max(ts) AS ts FROM fetch_log WHERE host=?", (host,))
    if row and row["ts"]:
        wait = row["ts"] + delay - time.time()
        if wait > 0:
            time.sleep(wait)


def _log(host, url, status, nbytes):
    # The hosted service keeps no record of which address was asked for: host and time only
    # (all the crawl delay needs).
    cache.execute("INSERT INTO fetch_log(ts, host, url, status, bytes) VALUES(?,?,?,?,?)",
                  (time.time(), host, None if config.HOSTED else url, status, nbytes))


_budget = threading.local()


def start_budget(n):
    """Allow at most n new requests to town sites until the next start_budget (None = no limit)."""
    _budget.left = n


def _spend():
    left = getattr(_budget, "left", None)
    if left is None:
        return
    if left <= 0:
        raise FetchError("busy", "This request needs more documents from the town's site than the hosted "
                                 "service fetches at once. What is already saved is shown; ask again later "
                                 "for the rest, or narrow the dates.", None)
    _budget.left = left - 1


def get(url, data=None, expect=None, json_body=None):
    """Fetch a URL politely. `data` (dict) makes it a form POST; `json_body` a JSON POST.
    `expect` = 'pdf' or 'html'.

    Returns (body_bytes, content_type, final_url). Raises FetchError.
    """
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https":
        raise FetchError("not_https", "Only https:// addresses are fetched.", url)
    host = p.hostname
    if not _public(url):
        raise FetchError("not_public", f"Only public https sites are fetched, not this computer or the local "
                                       f"network: {url}", url)
    if not allowed(url):
        raise FetchError("robots", f"The site's robots.txt asks automated tools not to open this address. "
                                   f"Open it in your browser and save it instead: {url}", url)
    _spend()
    delay = crawl_delay(host)
    encoded = urllib.parse.urlencode(data).encode() if data else None
    headers = {"Content-Type": "application/x-www-form-urlencoded"} if data else None
    if json_body is not None:
        encoded = json.dumps(json_body).encode()
        headers = {"Content-Type": "application/json; charset=utf-8"}
    for attempt in range(4):
        _wait_turn(host, delay)
        try:
            status, hdrs, body, final = _raw_request(url, encoded, headers)
        except (urllib.error.URLError, OSError) as e:
            _log(host, url, 0, 0)
            raise FetchError("unreachable", f"Could not reach {host} ({e}).", url)
        _log(host, url, status, len(body))
        if status in (429, 503):
            if attempt == 3:
                raise FetchError("rate_limited", f"{host} keeps asking us to slow down; stopped. Try later.", url)
            ra = hdrs.get("Retry-After") or hdrs.get("retry-after")
            wait = int(ra) if ra and ra.isdigit() else 60 * 2 ** attempt
            if wait > 300:
                raise FetchError("rate_limited", f"{host} asks us to wait {wait // 60} minutes. Try later.", url)
            time.sleep(wait)
            continue
        if status in (401, 403):
            raise FetchError("blocked", f"{host} refused the request (HTTP {status}). Not retried. "
                                        f"Open the page in your browser and save it instead: {url}", url)
        if status == 404:
            raise FetchError("not_found", f"Not found (HTTP 404): {url}", url)
        if status >= 400:
            raise FetchError("http_error", f"HTTP {status} from {host}.", url)
        ctype = (hdrs.get("Content-Type") or hdrs.get("content-type") or "").lower()
        is_pdf = body[:5] == b"%PDF-"
        if not is_pdf and is_docx(body):
            # Some towns post agendas and minutes as Word files; read like a PDF.
            return body, DOCX, final
        if not is_pdf:
            head = body[:20000].decode("utf-8", "replace")
            if BLOCK_MARKERS.search(head):
                raise FetchError("bot_check", f"{host} answered with a bot check or CAPTCHA. Stopped; not "
                                              f"worked around. Open it in your browser instead: {url}", url)
            if LOGIN_MARKERS.search(head):
                raise FetchError("login", f"{host} asks for a login. Stopped: {url}", url)
        if expect == "pdf" and not is_pdf:
            raise FetchError("not_pdf", "The address returned a web page, not a PDF (the document may "
                                        "not be posted yet).", url)
        return body, ("application/pdf" if is_pdf else ctype), final
    raise FetchError("rate_limited", "Gave up after repeated slow-down requests.", url)


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def is_docx(body):
    """A Word (.docx) file: a zip archive holding word/document.xml."""
    if body[:4] != b"PK\x03\x04":
        return False
    import io
    import zipfile
    try:
        return "word/document.xml" in zipfile.ZipFile(io.BytesIO(body)).namelist()
    except zipfile.BadZipFile:
        return False


def download(url, town=None, kind=None, meeting_date=None, title=None, expect=None, refresh=False):
    """Fetch once and keep: returns the documents row (dict). Cached unless refresh=True."""
    row = cache.one("SELECT * FROM documents WHERE url=?", (url,))
    if row and row["file_path"] and not refresh:
        return row
    body, ctype, _ = get(url, expect=expect)
    sha = hashlib.sha256(body).hexdigest()
    ext = ".pdf" if ctype == "application/pdf" else (".docx" if ctype == DOCX else ".html")
    files = config.data_dir() / "files"
    files.mkdir(exist_ok=True)
    path = files / (sha + ext)
    path.write_bytes(body)
    cache.execute(
        "INSERT INTO documents(url, town, kind, meeting_date, title, fetched_at, http_status, sha256, "
        "file_path, content_type) VALUES(?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(url) DO UPDATE SET fetched_at=excluded.fetched_at, sha256=excluded.sha256, "
        "file_path=excluded.file_path, content_type=excluded.content_type, "
        "town=coalesce(excluded.town, town), kind=coalesce(excluded.kind, kind), "
        "meeting_date=coalesce(excluded.meeting_date, meeting_date), title=coalesce(excluded.title, title)",
        (url, town, kind, meeting_date, title, cache.now_iso(), 200, sha, str(path), ctype),
    )
    return cache.one("SELECT * FROM documents WHERE url=?", (url,))
