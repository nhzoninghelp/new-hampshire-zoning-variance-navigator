"""Acceptance tests 6 and 7 on the fictional worked example (Alder Hollow).

Needs the reading-tools Python (pypdf, pypdfium2, reportlab, python-docx, pillow):
    <venv>/bin/python -m unittest tests.test_package
Skipped automatically when those packages are missing.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(ROOT / "tests"))

try:
    import pypdfium2 as pdfium
    from pypdf import PdfReader
    import make_fixtures
    import worked_example
    HAVE_TOOLS = True
except ImportError:  # plain python3 without the reading tools
    HAVE_TOOLS = False

import verify_citations  # noqa: E402


def run(tool, *args):
    return subprocess.run([sys.executable, str(TOOLS / tool), *map(str, args)], capture_output=True, text=True)


def all_markdown(case):
    files = [case / n for n in verify_citations.SCAN_ROOT_FILES if (case / n).exists()]
    for d in verify_citations.SCAN_DIRS:
        files += sorted((case / d).rglob("*.md")) if (case / d).exists() else []
    return "\n".join(f.read_text() for f in files)


@unittest.skipUnless(HAVE_TOOLS, "reading tools not installed")
class WorkedExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        make_fixtures.main(cls.tmp / "fx")
        cls.truth = json.loads((cls.tmp / "fx" / "truth.json").read_text())
        cls.a = worked_example.build_mode_a(cls.tmp / "fx", cls.tmp / "mode-a")
        cls.b = worked_example.build_mode_b(cls.tmp / "fx", cls.a, cls.tmp / "mode-b")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def copy(self, case, name):
        dst = self.tmp / name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(case, dst, ignore=shutil.ignore_patterns("exports"))
        return dst

    # ---------------------------------------------------------------- AT6
    def test_at6_ten_problems_reported(self):
        text = all_markdown(self.a).lower()
        missing = [p["problem"] for p in self.truth["ten_problems"]
                   if not all(k.lower() in text for k in p["keywords"])]
        self.assertEqual(missing, [], f"problems not reported in Mode A: {missing}")

    def test_at6_key_numbers_recomputed(self):
        v = self.truth["values"]
        self.assertEqual(v["existing_house_footprint_sf"] + v["existing_porch_sf"], v["existing_building_coverage_sf"])
        self.assertEqual(v["existing_house_footprint_sf"] + v["addition_footprint_sf"], v["proposed_building_coverage_sf"])
        net = v["proposed_building_coverage_sf"] - v["existing_building_coverage_sf"]
        self.assertEqual(net, v["net_new_footprint_sf"])
        self.assertAlmostEqual(net / v["existing_building_coverage_sf"] * 100, v["net_new_footprint_pct_of_existing"], 1)
        facts = json.loads((self.a / "case.json").read_text())["facts"]
        self.assertEqual(facts["net_new_sf"]["value"], net)

    # ---------------------------------------------------------------- AT7
    def test_at7_both_modes_verify_offline(self):
        for case in (self.a, self.b):
            r = verify_citations.check(case, None)
            self.assertEqual(r["errors"], [], case.name)

    def test_at7_export_complete_and_clean(self):
        case = self.copy(self.a, "export-a")
        r = run("build_package.py", case, "--note", "v1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        names = {p.name for p in (case / "exports").iterdir()}
        for n in ("Main_v1.pdf", "Main_v1.docx", "Sources_v1.pdf", "Records_v1.pdf", "PriorCases_v1.pdf",
                  "Neighborhood_v1.pdf", "Analysis_v1.pdf", "Engineer_v1.pdf", "Letters_v1.docx",
                  "Hearing_v1.pdf", "Exhibits_v1.pdf", "verification_v1.md", "CHANGES.md"):
            self.assertIn(n, names)
        for pdf in (case / "exports").glob("*.pdf"):
            self.assertFalse(PdfReader(str(pdf)).metadata, f"{pdf.name} has metadata")

    def test_at7_exhibit_labels_inside_margins(self):
        case = self.copy(self.a, "labels")
        self.assertEqual(run("build_package.py", case).returncode, 0)
        doc = pdfium.PdfDocument(str(case / "exports" / "Exhibits_v1.pdf"))
        labelled = 0
        for i in range(1, len(doc)):  # page 0 is the index
            page = doc[i]
            w, h = page.get_size()
            tp = page.get_textpage()
            s = tp.search("Exhibit ")
            hit = None
            while (m := s.get_next()) is not None:
                hit = m  # the label is the last "Exhibit " on the page
            self.assertIsNotNone(hit, f"no label on exhibit page {i + 1}")
            idx, cnt = hit
            boxes = [tp.get_charbox(j) for j in range(idx, idx + 20)]
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
            self.assertTrue(x0 >= 36 and y0 >= 36 and x1 <= w - 36 and y1 <= h - 36, f"page {i + 1}: label at {x0, y0, x1, y1}")
            labelled += 1
        self.assertGreater(labelled, 10)

    def test_at7_broken_citations_stop_export(self):
        for name, old, new in [
            ("wrong-page", '[[rec:inputs/town/ordinance-extract.pdf p.4 "It may be enlarged',
             '[[rec:inputs/town/ordinance-extract.pdf p.3 "It may be enlarged'),
            ("altered-quote", "an increase of about 80%.\" [[rec", "an increase of about 60%.\" [[rec"),
            ("missing-exhibit", "[[ex:C p.1]]", "[[ex:Q p.1]]"),
        ]:
            case = self.copy(self.a, name)
            hit = False
            for f in case.rglob("*.md"):
                t = f.read_text()
                if old in t:
                    f.write_text(t.replace(old, new, 1))
                    hit = True
                    break
            self.assertTrue(hit, f"{name}: test text not found")
            r = run("build_package.py", case)
            self.assertEqual(r.returncode, 1, name)
            self.assertIn("Export stopped", r.stdout, name)
            self.assertFalse((case / "exports" / "Main_v1.pdf").exists(), name)

    def test_at7_removing_an_exhibit_reletters_references(self):
        case = self.copy(self.a, "remove")
        ex = json.loads((case / "exhibits/exhibits.json").read_text())
        # Exhibit G (2020-03) is cited once in criteria.md; replace that citation, then remove G.
        crit = case / "main" / "criteria.md"
        crit.write_text(crit.read_text().replace(" [[ex:G p.1]]", ""))
        for f in case.rglob("*.md"):
            self.assertNotIn("[[ex:G", f.read_text(), f"{f} still cites G")
        next(e for e in ex if e["letter"] == "G")["include"] = False
        (case / "exhibits/exhibits.json").write_text(json.dumps(ex))
        r = run("build_package.py", case)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        moves = json.loads(r.stdout[r.stdout.index("{"):])["relettered"]
        self.assertEqual(moves, {"H": "G", "I": "H"})
        text = all_markdown(case)
        self.assertNotIn("[[ex:I", text)
        self.assertIn("Section 7.1 relief at 26 Quarry Brook Road [[ex:G p.1]]", text)

    def test_at7_reference_to_removed_exhibit_stops_export(self):
        case = self.copy(self.a, "remove-cited")
        ex = json.loads((case / "exhibits/exhibits.json").read_text())
        next(e for e in ex if e["letter"] == "C")["include"] = False
        (case / "exhibits/exhibits.json").write_text(json.dumps(ex))
        r = run("build_package.py", case)
        self.assertEqual(r.returncode, 1)
        self.assertIn("exhibit you removed", r.stdout)

    def test_at7_changed_fact_makes_v2_everywhere(self):
        case = self.copy(self.a, "v2")
        self.assertEqual(run("build_package.py", case, "--note", "first").returncode, 0)
        cj = json.loads((case / "case.json").read_text())
        cj["facts"]["hearing_date"]["value"] = "Tuesday, May 13, 2031"
        (case / "case.json").write_text(json.dumps(cj))
        r = run("build_package.py", case, "--note", "hearing moved")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        written = json.loads(r.stdout[r.stdout.index("{"):])["written"]
        self.assertIn("Main_v2.pdf", written)
        self.assertNotIn("Exhibits_v2.pdf", written)  # unchanged documents keep their version
        main = "".join(p.extract_text() for p in PdfReader(str(case / "exports" / "Main_v2.pdf")).pages)
        self.assertIn("May 13, 2031", main)
        self.assertNotIn("April 8, 2031", main.split("Filing review")[0])
        self.assertIn("hearing moved", (case / "exports" / "CHANGES.md").read_text())

    def test_at7_mode_b_motion_lists_every_ground(self):
        motion = (self.b / "main" / "motion.md").read_text()
        self.assertEqual(motion.count("## Ground "), 6)
        r = run("build_package.py", self.copy(self.b, "export-b"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_TOOLS, "reading tools not installed")
class PdfLinks(unittest.TestCase):
    def test_links_in_reading_order(self):
        from reportlab.pdfgen import canvas
        d = Path(tempfile.mkdtemp())
        try:
            c = canvas.Canvas(str(d / "index.pdf"), pagesize=(612, 792))
            for i, (name, url) in enumerate([("20310109 ZBA AGENDA.PDF", "https://town.example.gov/a/1"),
                                             ("20310109 12 EXAMPLE ST.PDF", "https://town.example.gov/a/2"),
                                             ("20310109 ZBA DECISIONS.PDF", "https://town.example.gov/a/3")]):
                y = 700 - 30 * i
                c.drawString(72, y, name)
                c.linkURL(url, (72, y - 4, 300, y + 12))
            c.save()
            out = run("pdf_links.py", d / "index.pdf")
            self.assertEqual(json.loads(out.stdout)["links"],
                             ["https://town.example.gov/a/1", "https://town.example.gov/a/2", "https://town.example.gov/a/3"])
        finally:
            shutil.rmtree(d)
