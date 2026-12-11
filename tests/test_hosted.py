"""The hosted connector: HTTP transport limits and hosted-mode restrictions (invented data only)."""

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("NHZBA_DATA_DIR", tempfile.mkdtemp(prefix="nhzba-hosted-"))
os.environ.pop("NHZBA_REGISTRY_DIR", None)

import http_server  # noqa: E402
import nhzba_server  # noqa: E402
from nhzba import config, fetch  # noqa: E402


class Hosted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config.HOSTED = True
        cls.saved_tools = nhzba_server.TOOLS
        nhzba_server.TOOLS = nhzba_server.hosted_tools(cls.saved_tools)
        http_server.PUBLIC_HOST = "zoning-mcp.example.com"
        http_server.PER_MINUTE = 20
        cls.httpd = http_server.ThreadingHTTPServer(("127.0.0.1", 0), http_server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}/mcp"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        config.HOSTED = False
        nhzba_server.TOOLS = cls.saved_tools

    def setUp(self):
        http_server._seen.clear()

    def post(self, body, host="zoning-mcp.example.com", origin=None, raw=None):
        h = {"Content-Type": "application/json", "Host": host}
        if origin:
            h["Origin"] = origin
        req = urllib.request.Request(self.url, data=raw or json.dumps(body).encode(), headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    def tool(self, name, args, i=1):
        st, b = self.post({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})
        return st, b and b["result"]["content"][0]["text"]

    def test_a_host_origin_and_size(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        self.assertEqual(self.post(msg)[0], 200)
        self.assertEqual(self.post(msg, host="other.example.com")[0], 403)
        self.assertEqual(self.post(msg, origin="https://other.example.com")[0], 403)
        self.assertEqual(self.post(msg, origin="https://claude.ai")[0], 200)
        self.assertEqual(self.post(None, raw=b"x" * (70 * 1024))[0], 413)

    def get(self, path, accept, host="zoning-mcp.example.com"):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        req = urllib.request.Request(self.url[:-4] + path, headers={"Accept": accept, "Host": host})
        try:
            with urllib.request.build_opener(NoRedirect).open(req, timeout=30) as r:
                return r.status, r.headers.get("Location")
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Location")

    def test_l_browsers_go_to_the_website(self):
        page = "text/html,application/xhtml+xml,*/*;q=0.8"
        self.assertEqual(self.get("/mcp", page), (405, None))  # no site set: unchanged
        http_server.SITE_URL = "https://zoning.example.com"
        self.addCleanup(setattr, http_server, "SITE_URL", "")
        self.assertEqual(self.get("/mcp", page), (302, "https://zoning.example.com"))
        self.assertEqual(self.get("/", page), (302, "https://zoning.example.com"))
        self.assertEqual(self.get("/mcp", "application/json, text/event-stream"), (405, None))
        self.assertEqual(self.get("/mcp", "text/html, text/event-stream"), (405, None))
        self.assertEqual(self.get("/other", page), (404, None))
        self.assertEqual(self.get("/mcp", page, host="other.example.com"), (403, None))

    def test_m_icon(self):
        for path in ("/favicon.ico", "/icon.png"):
            req = urllib.request.Request(self.url[:-4] + path, headers={"Host": "zoning-mcp.example.com"})
            with urllib.request.urlopen(req, timeout=30) as r:
                self.assertEqual((r.status, r.headers["Content-Type"]), (200, "image/png"))
                self.assertIn("max-age", r.headers["Cache-Control"])
                self.assertTrue(r.read().startswith(b"\x89PNG"))
        self.assertEqual(self.get("/favicon.ico", "image/*", host="other.example.com"), (403, None))
        self.assertEqual(self.get("/icon.svg", "image/*"), (404, None))

    def test_b_no_local_files_or_other_sites(self):
        for url in ("file:///etc/hostname", "/etc/hostname", "https://other.example.com/a.pdf"):
            st, text = self.tool("get_document_text", {"url": url})
            self.assertIn("only from the towns' official sources", text)
        st, text = self.tool("get_document_page", {"url": "/etc/hostname", "page": 1})
        self.assertIn("only from the towns' official sources", text)

    def test_c_descriptions_and_confirm(self):
        for t in nhzba_server.TOOLS:
            self.assertNotIn("confirm", t["inputSchema"]["properties"])
        st, text = self.tool("deadline", {"vote_date": "2031-03-03", "type": "rehearing", "confirm": True})
        self.assertNotIn("invalid_arguments", text)

    def test_d_rate_limit_counts_batch_calls(self):
        http_server._seen.clear()
        http_server.PER_MINUTE = 3
        self.addCleanup(setattr, http_server, "PER_MINUTE", 20)
        call = {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "deadline",
                "arguments": {"vote_date": "2031-03-03", "type": "rehearing"}}}
        st, b = self.post([dict(call, id=i) for i in range(3)])
        self.assertEqual((st, len(b)), (200, 3))
        self.assertEqual(self.post(dict(call, id=9))[0], 429)

    def test_j_overall_ceiling_across_clients(self):
        http_server._seen.clear()
        http_server._all.clear()
        self.addCleanup(http_server._all.clear)
        http_server.GLOBAL_PER_MINUTE = 3
        self.addCleanup(setattr, http_server, "GLOBAL_PER_MINUTE", 120)
        self.assertTrue(http_server._allow("198.51.100.1", 2))
        self.assertTrue(http_server._allow("198.51.100.2", 1))
        self.assertFalse(http_server._allow("198.51.100.3", 1))  # a new client, but the total is spent

    def test_k_too_many_waiting_get_503(self):
        http_server._seen.clear()
        http_server._all.clear()
        http_server._waiting = http_server.MAX_WAITING
        self.addCleanup(setattr, http_server, "_waiting", 0)
        st, _ = self.post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(st, 503)
        http_server._waiting = 0
        st, _ = self.post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(st, 200)
        self.assertEqual(http_server._waiting, 0)  # released after the answer

    def test_f_client_records_forgotten_after_an_hour(self):
        http_server._seen.clear()
        http_server._seen["198.51.100.7"].append(http_server.time.monotonic() - 3601)
        http_server._seen["198.51.100.8"].append(http_server.time.monotonic())
        http_server._forget_old()
        self.assertEqual(list(http_server._seen), ["198.51.100.8"])

    def test_g_years_before_an_archive_starts_are_not_missing(self):
        from nhzba import service
        e = {"id": "invented-town", "meetings": {"years": [2027, None]}}
        self.assertEqual(service._listing_requests_needed(e, list(range(2020, 2031))), [2027, 2028, 2029, 2030])

    def test_h_registry_sources_are_allowed(self):
        from nhzba import registry, service
        hosts = service._registry_hosts()
        self.assertIn("www.windhamnh.gov", hosts)
        for e in registry.all_towns().values():
            pc = e.get("property_cards") or {}
            if pc.get("adapter") == "vision":
                self.assertIsNone(service._check_hosted_url(pc["url"].rstrip("/") + "/Parcel.aspx?pid=1"))
        # Videos are only linked, and sites marked manual refuse automated access: never read.
        for host in ("cloud.castus.tv", "wctv.viebit.com", "www.axisgis.com", "assessing.nashuanh.gov"):
            self.assertNotIn(host, hosts)

    def test_i_spent_budget_answers_from_saved_listings(self):
        from unittest import mock
        from nhzba import registry, service

        e = {"id": "invented-town", "name": "Invented Town", "meetings": {"years": [2027, 2031]}}
        saved = {2027: [{"meeting_date": "2027-05-04", "kind": "agenda", "url": "https://invented.example/a1"}]}

        class Adapter:
            def list_year(self, entry, year, refresh=False):
                if year in saved and not refresh:
                    return saved[year]
                raise fetch.FetchError("busy", "budget spent", None)

        with mock.patch.object(registry, "require", return_value=e), \
                mock.patch.object(service, "_meeting_adapter", return_value=Adapter()), \
                mock.patch.object(service, "_listing_requests_needed", return_value=[2028, 2029]):
            res = service.list_zba_meetings("invented-town", "2027", "2029")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["years_not_yet_read"], [2028, 2029])
        self.assertEqual(res["note"], service.HOSTED_PARTIAL)

    def test_e_fetch_budget(self):
        fetch.start_budget(0)
        with self.assertRaises(fetch.FetchError) as cm:
            fetch._spend()
        self.assertEqual(cm.exception.code, "busy")
        fetch.start_budget(None)


if __name__ == "__main__":
    unittest.main()
