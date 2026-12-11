"""check_quotes and get_nh_statute (invented records only)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("NHZBA_DATA_DIR", tempfile.mkdtemp(prefix="nhzba-quotes-"))

from nhzba import service, statutes  # noqa: E402

PAGES = [{"page": 1, "text": "Minutes of the Zoning Board\nCase 90-Z-2031, 12 Oak Road."},
         {"page": 2, "text": "Mr. Roe moved to deny the vari-\nance. Vote 3-2. The “spirit of the ordinance” was discussed."},
         {"page": 3, "text": " "}]


class Quotes(unittest.TestCase):
    def setUp(self):
        self._orig = service._doc_with_text
        service._doc_with_text = lambda url, *a, **k: ({"url": url}, PAGES)

    def tearDown(self):
        service._doc_with_text = self._orig

    def check(self, **q):
        return service.check_quotes([{"url": "https://town.example.gov/minutes.pdf", **q}])["results"][0]

    def test_found_on_page(self):
        r = self.check(page=2, quote='moved to deny the variance. Vote 3-2. The "spirit')
        self.assertTrue(r["found"])

    def test_wrong_page_says_where(self):
        r = self.check(page=1, quote="Vote 3-2")
        self.assertFalse(r["found"])
        self.assertIn("page(s) 2", r["note"])

    def test_not_found_mentions_image_pages(self):
        r = self.check(page=2, quote="Vote 4-1")
        self.assertFalse(r["found"])
        self.assertIn("Page(s) 3", r["note"])

    def test_no_page_searches_all(self):
        r = self.check(quote="12 Oak Road")
        self.assertEqual((r["found"], r["found_on_pages"]), (True, [1]))

    def test_errors(self):
        self.assertIsNone(self.check(page=9, quote="Vote 3-2")["found"])
        self.assertIsNone(self.check(page=1, quote="")["found"])
        r = service.check_quotes([{"url": "/srv/files/a.pdf", "quote": "Vote 3-2"}])["results"][0]
        self.assertIsNone(r["found"])
        with self.assertRaises(ValueError):
            service.check_quotes([])
        r = service.check_quotes(["words", {"url": statutes.find("677:2")["urls"][0], "quote": "... "},
                                  {"url": 5, "quote": "a b c d"}])
        self.assertEqual([x["found"] for x in r["results"]], [None, None, None])

    def test_statute_quote(self):
        url = statutes.find("677:2")["urls"][0]
        words = statutes.find("677:2")["text"]
        sample = words[words.index('"') + 1:][:60]
        res = service.check_quotes([{"url": url, "quote": sample}, {"url": url, "quote": "within 90 days"}])
        self.assertEqual([r["found"] for r in res["results"]], [True, False])

    def test_statute_notes_are_not_statute_text(self):
        url = statutes.find("677:3")["urls"][0]
        res = service.check_quotes([
            {"url": url, "quote": "no statutory requirement of a hearing on the motion itself"},
            {"url": url, "quote": "set forth fully every ground upon which it is claimed"}])
        self.assertEqual([r["found"] for r in res["results"]], [False, True])

    def test_statute_quote_with_inner_quotation_marks(self):
        for sec, q in (("21:53", 'The term "verified mail" means any method of mailing'),
                       ("672:3", 'the term “abutter” includes the manufactured housing park owner'),
                       ("672:3", '"Abutter" means any person whose property is located in New Hampshire'),
                       ("672:3", "'Abutter' means any person whose property")):
            url = statutes.find(sec)["urls"][0]
            self.assertTrue(service.check_quotes([{"url": url, "quote": q}])["results"][0]["found"], q)

    def test_reference_has_no_nested_double_quotes(self):
        for s in statutes.sections():
            parts = s["text"].split('"')
            self.assertEqual(len(parts) % 2, 1, s["section"])
            for i in range(2, len(parts) - 1, 2):   # text between two quotes
                gap = parts[i]
                self.assertFalse(gap.strip() and "\n" not in gap and len(gap.split()) <= 2
                                 and gap == gap.strip() , (s["section"], gap))


class ScannedPages(unittest.TestCase):
    def test_warning_when_pages_have_no_text(self):
        doc = {"url": "https://example.org/a.pdf", "fetched_at": "2031-01-01"}
        r = service._doc_payload(doc, PAGES)
        self.assertIn("1 of 3 pages", r["warning"])
        self.assertTrue(r["pages"][2]["needs_image_read"])
        self.assertNotIn("warning", service._doc_payload(doc, PAGES, {1, 2}))
        self.assertIn("All pages", service._doc_payload(doc, PAGES, {3})["warning"])


class PropertyCard(unittest.TestCase):
    def test_a_different_street_number_is_not_returned_as_the_answer(self):
        from nhzba.adapters import vision
        keep = vision.lookup
        vision.lookup = lambda cfg, address=None, map_lot=None: [
            {"pid": "7", "value": "10 OAK RD", "source": "Address", "mblu": "1/ 2/"}]
        try:
            r = service.get_property_card("Bedford", address="1 Oak Rd")
        finally:
            vision.lookup = keep
        self.assertIs(r["found"], False)
        self.assertEqual(r["choose_one"][0]["value"], "10 OAK RD")


class Statutes(unittest.TestCase):
    def test_list_and_get(self):
        self.assertGreaterEqual(len(service.get_nh_statute()["sections"]), 15)
        s = service.get_nh_statute("RSA 674:33")
        self.assertTrue(s["official_urls"][0].startswith("https://gc.nh.gov/"))
        self.assertEqual(service.get_nh_statute("679:6")["section"], "RSA 679")
        for q, want in (("91-A:4", "RSA 91-A:4"), ("RSA 91-A:2, II", "RSA 91-A:2"), ("21:53", "RSA 21:53"),
                        ("674:33-a", "RSA 674:33-a")):
            self.assertEqual(service.get_nh_statute(q)["section"], want)
        u = statutes.find("91-A:4")["urls"][0]
        r = service.check_quotes([{"url": u, "quote": "within 5 business days of a request"}])
        self.assertTrue(r["results"][0]["found"] if "results" in r else r[0]["found"])
        with self.assertRaises(LookupError):
            service.get_nh_statute("123:4")
        self.assertEqual(service.get_nh_statute("288")["section"], "RSA 288:1 and 288:2")
        with self.assertRaisesRegex(LookupError, "one section of chapter 674"):
            service.get_nh_statute("674")
        with self.assertRaises(LookupError):
            service.get_nh_statute("677:5")

    def test_every_section_has_address_and_date(self):
        for s in statutes.sections():
            self.assertTrue(s["urls"] and s["checked"], s["section"])


if __name__ == "__main__":
    unittest.main()
