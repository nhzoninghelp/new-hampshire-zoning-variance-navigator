"""The hosted connector: the same tools as nhzba_server.py over MCP Streamable HTTP (JSON responses).

Standard library only. Configuration by environment:
  NHZBA_HOSTED=1           hosted mode (no local files, no long jobs on request, small fetch budget)
  NHZBA_PUBLIC_HOST        the public host name; other Host headers are refused (unset = any)
  NHZBA_SITE_URL           where a web browser opening / or /mcp is sent (unset = no redirect)
  NHZBA_BIND / NHZBA_PORT  where to listen (default 127.0.0.1:8789)
  NHZBA_TRUST_CF=1         take the client address from CF-Connecting-IP (only behind Cloudflare)
  NHZBA_RATE_MINUTE / NHZBA_RATE_HOUR   tool calls allowed per client (default 30 / 300)
  NHZBA_RATE_GLOBAL_MINUTE  tool calls allowed per minute for all clients together (default 120)
  NHZBA_MAX_WAITING         requests allowed to wait for their turn (default 8; more get 503)

POST /mcp takes one JSON-RPC message or a batch; every call in a batch counts toward the limit.
GET /healthz answers "ok"; GET /favicon.ico and /icon.png give the connector's icon. Logs hold the time, method, tool name, status and duration only:
never arguments, results or client addresses.
"""

import json
import os
import sys
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import nhzba_server  # noqa: E402

MAX_BODY = 64 * 1024
DRAIN_LIMIT = 1024 * 1024
PUBLIC_HOST = os.environ.get("NHZBA_PUBLIC_HOST", "").lower()
SITE_URL = os.environ.get("NHZBA_SITE_URL", "")
TRUST_CF = os.environ.get("NHZBA_TRUST_CF") == "1"
PER_MINUTE = int(os.environ.get("NHZBA_RATE_MINUTE", "30"))
PER_HOUR = int(os.environ.get("NHZBA_RATE_HOUR", "300"))
GLOBAL_PER_MINUTE = int(os.environ.get("NHZBA_RATE_GLOBAL_MINUTE", "120"))
MAX_WAITING = int(os.environ.get("NHZBA_MAX_WAITING", "8"))
ALLOWED_ORIGINS = {"https://claude.ai", "https://claude.com"}
ICON_PATHS = ("/favicon.ico", "/icon.png")
ICON = (Path(__file__).resolve().parent / "static" / "icon.png").read_bytes()

_TOOL_NAMES = {t["name"] for t in nhzba_server.TOOLS}
_work = threading.Lock()  # one tool call at a time: the cache and the politeness delays are shared
_seen = defaultdict(deque)
_all = deque()  # every client's calls in the last minute, for the overall ceiling (no addresses)
_seen_lock = threading.Lock()
_waiting = 0  # requests queued for _work


def _allow(client, n):
    """Record n calls for this client; False if that would pass a limit."""
    now = time.monotonic()
    with _seen_lock:
        q = _seen[client]
        while q and now - q[0] > 3600:
            q.popleft()
        while _all and now - _all[0] > 60:
            _all.popleft()
        last_minute = sum(1 for t in q if now - t <= 60)
        if last_minute + n > PER_MINUTE or len(q) + n > PER_HOUR or len(_all) + n > GLOBAL_PER_MINUTE:
            return False
        q.extend([now] * n)
        _all.extend([now] * n)
        return True


def _enter_queue():
    """Count a request waiting for its turn; False when too many already wait."""
    global _waiting
    with _seen_lock:
        if _waiting >= MAX_WAITING:
            return False
        _waiting += 1
        return True


def _leave_queue():
    global _waiting
    with _seen_lock:
        _waiting -= 1


def _forget_old():
    """Drop every record of a client's calls once it is an hour old (run each minute)."""
    now = time.monotonic()
    with _seen_lock:
        for k in list(_seen):
            q = _seen[k]
            while q and now - q[0] > 3600:
                q.popleft()
            if not q:
                del _seen[k]


def _sweeper():
    while True:
        time.sleep(60)
        _forget_old()


def _log(method, tool, status, started):
    ms = int((time.monotonic() - started) * 1000)
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {method or '-'} {tool or '-'} {status} {ms}ms",
          file=sys.stderr, flush=True)


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # a client that stops sending is dropped instead of holding a thread
    server_version = "nhzba"
    sys_version = ""

    def log_message(self, *args):  # the default log has client addresses and paths
        pass

    def _send(self, status, body=b"", ctype="application/json", extra=None, cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return not PUBLIC_HOST or host == PUBLIC_HOST

    def _is_browser(self):
        accept = (self.headers.get("Accept") or "").lower()
        return "text/html" in accept and "text/event-stream" not in accept

    def _client(self):
        if TRUST_CF and self.headers.get("CF-Connecting-IP"):
            return self.headers["CF-Connecting-IP"].strip()
        return self.client_address[0]

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, b"ok", "text/plain")
        if not self._host_ok():
            return self._send(403, b'{"error":"unknown host"}')
        if self.path in ICON_PATHS:
            return self._send(200, ICON, "image/png", cache="public, max-age=86400")
        if SITE_URL and self.path in ("/", "/mcp") and self._is_browser():
            return self._send(302, b"", "text/plain", extra={"Location": SITE_URL})
        if self.path == "/mcp":
            return self._send(405, b'{"error":"use POST"}', extra={"Allow": "POST"})
        return self._send(404, b'{"error":"not found"}')

    do_HEAD = do_GET

    def do_DELETE(self):
        self._send(405, b'{"error":"use POST"}', extra={"Allow": "POST"})

    def do_POST(self):
        started = time.monotonic()
        if not self._host_ok():
            return self._send(403, b'{"error":"unknown host"}')
        origin = self.headers.get("Origin")
        if origin and origin not in ALLOWED_ORIGINS and origin.lower() != f"https://{PUBLIC_HOST}":
            return self._send(403, b'{"error":"origin not allowed"}')
        if self.path != "/mcp":
            return self._send(404, b'{"error":"not found"}')
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if size < 0 or size > MAX_BODY:
            _log("-", None, 413, started)
            if size <= DRAIN_LIMIT:  # read a modest excess so the proxy delivers the 413, not a reset
                left = size
                while left > 0:
                    chunk = self.rfile.read(min(left, 16384))
                    if not chunk:
                        break
                    left -= len(chunk)
            return self._send(413, b'{"error":"request too large"}', extra={"Connection": "close"})
        try:
            msg = json.loads(self.rfile.read(size) or b"null")
        except ValueError:
            return self._send(400, json.dumps({"jsonrpc": "2.0", "id": None,
                                               "error": {"code": -32700, "message": "Parse error"}}).encode())
        batch = isinstance(msg, list)
        msgs = msg if batch else [msg]
        if not msgs or len(msgs) > 20:
            return self._send(400, b'{"error":"empty or oversized batch"}')
        calls = sum(1 for m in msgs if isinstance(m, dict) and m.get("method") == "tools/call")
        if calls and not _allow(self._client(), calls):
            _log("tools/call", None, 429, started)
            return self._send(429, b'{"error":"too many requests; wait a minute"}', extra={"Retry-After": "60"})
        if not _enter_queue():
            _log(None if not calls else "tools/call", None, 503, started)
            return self._send(503, b'{"error":"busy; try again in a minute"}', extra={"Retry-After": "60"})
        out = []
        try:
            for m in msgs:
                method = m.get("method") if isinstance(m, dict) else None
                params = m.get("params") if isinstance(m, dict) else None
                tool = params.get("name") if method == "tools/call" and isinstance(params, dict) else None
                with _work:
                    r = nhzba_server.respond(m)
                _log(method, tool if isinstance(tool, str) and tool in _TOOL_NAMES else None,
                     "error" if r and "error" in r else "ok", started)
                if r is not None:
                    out.append(r)
        finally:
            _leave_queue()
        if not out:
            return self._send(202)
        return self._send(200, json.dumps(out if batch else out[0], ensure_ascii=False).encode())


def main():
    bind = os.environ.get("NHZBA_BIND", "127.0.0.1")
    port = int(os.environ.get("NHZBA_PORT", "8789"))
    httpd = ThreadingHTTPServer((bind, port), Handler)
    threading.Thread(target=_sweeper, daemon=True).start()
    httpd.daemon_threads = True
    print(f"listening on {bind}:{port} (hosted={nhzba_server.config.HOSTED})", file=sys.stderr, flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
