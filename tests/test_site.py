"""The website: generated files up to date, links resolve, headers and pages consistent."""

import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
sys.path.insert(0, str(ROOT / "scripts"))

import build_site  # noqa: E402


class Site(unittest.TestCase):
    def test_generated_files_up_to_date(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_site.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_internal_links_and_assets_exist(self):
        for page in SITE.glob("*.html"):
            for ref in re.findall(r'(?:href|src)="(/[^"#?]*)', page.read_text("utf-8")):
                if ref.startswith("/api/") or ref == "/":
                    continue
                target = SITE / ref.lstrip("/")
                ok = target.exists() or target.with_suffix(".html").exists()
                self.assertTrue(ok, f"{page.name}: {ref}")

    def test_every_page_same_name_and_footer(self):
        for page in SITE.glob("*.html"):
            h = page.read_text("utf-8")
            self.assertIn("New Hampshire Zoning Variance &amp; ZBA Navigator", h, page.name)
            self.assertIn('href="/privacy"', h, page.name)

    def test_privacy_page_matches_policy(self):
        h = (SITE / "privacy.html").read_text("utf-8")
        for line in ("Cloudflare Web Analytics", "never sent to the connector", "at most one hour"):
            self.assertIn(line, h)

    def test_markdown_conversion(self):
        md = build_site.html_to_markdown('<main><h2>A</h2><p>x <a href="/b">y</a></p><ul><li>z</li></ul></main>',
                                         build_site.BASE + "/")
        self.assertEqual(md, f"## A\n\nx [y]({build_site.BASE}/b)\n\n- z\n")


if __name__ == "__main__":
    unittest.main()


class CrawlerFiles(unittest.TestCase):
    """robots.txt, the sitemap and and security.txt."""

    def test_robots_points_to_sitemap(self):
        robots = (SITE / "robots.txt").read_text("utf-8")
        self.assertIn(f"Sitemap: {build_site.BASE}/sitemap.xml", robots)
        self.assertIn("Disallow: /api/", robots)

    def test_sitemap_lists_every_indexable_page(self):
        listed = set(re.findall(r"<loc>([^<]+)</loc>", (SITE / "sitemap.xml").read_text("utf-8")))
        for page in SITE.glob("*.html"):
            if 'name="robots" content="noindex' in page.read_text("utf-8"):
                continue
            url = build_site.BASE + ("/" if page.stem == "index" else "/" + page.stem)
            self.assertIn(url, listed, page.name)

    def test_security_txt_current(self):
        from datetime import datetime, timedelta, timezone
        text = (SITE / ".well-known" / "security.txt").read_text("utf-8")
        self.assertIn(f"Contact: {build_site.BASE}/contact", text)
        self.assertIn(f"Canonical: {build_site.BASE}/.well-known/security.txt", text)
        expires = datetime.fromisoformat(re.search(r"Expires: (\S+)", text).group(1).replace("Z", "+00:00"))
        # Renew it when less than two months are left (the standard asks for under a year).
        self.assertGreater(expires, datetime.now(timezone.utc) + timedelta(days=60))
        self.assertLess(expires, datetime.now(timezone.utc) + timedelta(days=366))
