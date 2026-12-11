"""Core tests with invented data only. Run: python3 -m unittest discover -s tests"""

import json
import re
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
os.environ["NHZBA_DATA_DIR"] = tempfile.mkdtemp(prefix="nhzba-test-")
os.environ.pop("NHZBA_REGISTRY_DIR", None)

from nhzba import cache, cases, deadlines, fetch, registry  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import verify_citations  # noqa: E402

AGENDA = """ZONING BOARD OF ADJUSTMENT
MEETING AGENDA
March 4, 2031
Public Hearing
Case #07-2031: Parcel 31-B-8
Applicant - Example Engineering LLC
Owner - A. Homeowner
Location - 14 Quarry Brook Road
Zoning District - Residential District R-2
Variance relief is requested from Section(s) 5.3, 7.1 & Appendix A-1 to allow an addition
21.5' from the front lot line where 30' is required.

B. 08-2031                     Parcel 12-C-40
Applicant- B. Owner
Location- 3 Wrenfield Pond Rd
Zoning District- Residential District R-1
The application requests a special exception from Section 6.2 to allow an accessory dwelling unit.
Public Meeting
Review and Approval of Meeting Minutes
"""

MINUTES = """Case #07-2031: Parcel 31-B-8
12  Discussion followed.
13  A motion was made by Mr. Example to continue Case #07-2031 to April 1, 2031. Seconded by
14  Ms. Sample. Vote 5-0. Motion passes.
Later, Ms. Sample made a motion to deny the variance for Case #07-
2031 as presented. Seconded by Mr. Example. Yes to deny: Vote 4-1. Motion passes.
A motion was made by Ms. Sample to approve the Findings of Fact for Case #07-2031. Vote 5-0.
Mr. Example made a motion to grant Case 08-2031 per plan submitted. Seconded. Vote 3-2. Motion passes.
"""


class Deadlines(unittest.TestCase):
    def test_counts_from_day_after_vote(self):
        r = deadlines.compute("2031-03-04", "rehearing")
        self.assertEqual(r["day_30"], "2031-04-03")
        self.assertEqual(r["due"], "2031-04-03")

    def test_weekend_rolls_to_monday(self):
        r = deadlines.compute("2031-03-02", "rehearing")  # day 30 = Tue 2031-04-01? check weekday logic
        d = r["due"]
        from datetime import date
        self.assertLess(date.fromisoformat(d).weekday(), 5)

    def test_saturday(self):
        r = deadlines.compute("2026-10-01", "rehearing")  # 2026-10-31 is a Saturday
        self.assertEqual(r["day_30"], "2026-10-31")
        self.assertEqual(r["due"], "2026-11-02")

    def test_holiday(self):
        r = deadlines.compute("2026-10-12", "rehearing")  # 2026-11-11 Veterans Day
        self.assertEqual(r["due"], "2026-11-12")
        self.assertTrue(any("Veterans Day" in x for x in r["rolled_forward"]))

    def test_election_day_even_years_only(self):
        h26 = deadlines.nh_legal_holidays(2026)
        h27 = deadlines.nh_legal_holidays(2027)
        self.assertIn("State general election day", h26.values())
        self.assertNotIn("State general election day", h27.values())

    def test_sunday_holiday_observed_monday(self):
        from datetime import date
        h = deadlines.nh_legal_holidays(2033)  # July 4, 2033 is a Monday; Christmas 2033 is a Sunday
        self.assertIn(date(2033, 12, 26), h)

    def test_records_due_five_business_days(self):
        r = deadlines.compute("2031-03-04", "rehearing")  # Tue; 5 business days later is Tue 2031-03-11
        self.assertEqual(r["records_due"]["date"], "2031-03-11")
        self.assertIn("RSA 676:3, II", r["records_due"]["rule"])
        # Thanksgiving week 2030: vote Tue Nov 26, holiday Thu Nov 28 skipped -> Wed Dec 4
        self.assertEqual(deadlines.compute("2030-11-26", "superior_court")["records_due"]["date"], "2030-12-04")
        self.assertEqual(deadlines.compute("2031-03-04", "rehearing", ["2031-03-07"])["records_due"]["date"],
                         "2031-03-12")
        self.assertNotIn("records_due", deadlines.compute("2031-03-04", "hab"))
        self.assertNotIn("records_due", deadlines.compute("2031-03-04", "admin_appeal"))

    def test_records_due_skips_national_holidays(self):
        # Juneteenth 2031 is a Thursday: vote Thu Jun 12 -> Fri Jun 20, not Thu Jun 19
        self.assertEqual(deadlines.compute("2031-06-12", "rehearing")["records_due"]["date"], "2031-06-20")
        # July 4, 2026 is a Saturday, observed federally on Fri Jul 3: vote Fri Jun 26 -> Mon Jul 6
        self.assertEqual(deadlines.compute("2026-06-26", "rehearing")["records_due"]["date"], "2026-07-06")
        # New Year's Day 2028 is a Saturday, observed Fri Dec 31, 2027
        self.assertIn(deadlines.date(2027, 12, 31), deadlines.national_holidays(2027))
        self.assertIn("amended", deadlines.compute("2031-03-04", "rehearing")["records_due"]["if_late"])
        self.assertNotIn("amended", deadlines.compute("2031-03-04", "superior_court")["records_due"]["if_late"])

    def test_vote_date_must_be_a_full_date(self):
        for bad in ("2031", "March 4", ""):
            with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
                deadlines.compute(bad, "rehearing")

    def test_quotes_carry_statute_and_confirm(self):
        for kind in deadlines.RULES:
            r = deadlines.compute("2031-01-10", kind)
            self.assertTrue(r["source"].startswith("https://gc.nh.gov/"))
            self.assertIn("[CONFIRM]", r["confirm"])


class CaseParsing(unittest.TestCase):
    def test_a_motion_without_a_written_result_stops_at_the_next_case_heading(self):
        h7 = "Case #07-2031: Parcel 31-B-8\nLocation - 14 Quarry Brook Road\nVariance from Section 5.3.\n"
        h8 = "Case #08-2031: Parcel 12-C-40\nLocation - 3 Wrenfield Pond Rd\nSpecial exception, Section 6.2.\n"
        text = (h7 + "Mr. Example made a motion to continue Case #07-2031 to April 1, 2031. Seconded by "
                "Ms. Sample. All in favor.\n" + h8 + "Discussion followed. Motion to deny Case #08-2031: "
                "Ms. Sample. Second: Mr. Example. Vote: 4-1.\n")
        r7 = cases.parse_minutes_for("07-2031", [(1, text)])
        self.assertEqual((r7["decision"], r7["vote"]), ("continued", None))
        r8 = cases.parse_minutes_for("08-2031", [(1, text)])
        self.assertNotEqual((r8 or {}).get("decision"), "continued")
        # a case number that only starts a wrapped line of the motion is not a heading
        text = (h7 + "A motion was made by Mr. Example to continue Case #07-2031, Case #08-2031 and\n"
                "Case #09-2031 to a date certain of June 8, 2031. Seconded by Ms. Sample. Vote 5-0. Motion passes.\n")
        r = cases.parse_minutes_for("07-2031", [(1, text)])
        self.assertEqual((r["decision"], r["vote"]), ("continued", "5-0"))

    def test_street_matching_ignores_what_follows_the_street(self):
        for a in ("14 Quarry Brook Road, Unit B", "14 Quarry Brook Road Apt B", "14 Quarry Brook Rd., Tax Map 4, Lot 7",
                  "Oak Road and Quarry Brook Road", "Map 12, Lot 3 (Quarry Brook Road)", "12 Quarrybrook Rd"):
            self.assertTrue(cases.same_street(a, "Quarry Brook Road"), a)
        self.assertFalse(cases.same_street("Quarry Brook Drive", "Quarry Brook Road"))
        self.assertFalse(cases.same_street("12 Route 101", "Route 28"))
        self.assertTrue(cases.same_street("445 Rte 101", "NH Route 101"))

    def test_agenda(self):
        cs = cases.parse_agenda([(1, AGENDA)])
        self.assertEqual([c["case_no"] for c in cs], ["07-2031", "08-2031"])
        a, b = cs
        self.assertEqual(a["address"], "14 Quarry Brook Road")
        self.assertEqual(a["map_lot"], "31-B-8")
        self.assertIn("5.3", a["sections"] or "")
        self.assertEqual(b["street_norm"], "wrenfield pond rd")
        self.assertEqual(b["relief_kind"], "special exception")

    def test_minutes_final_decision(self):
        r = cases.parse_minutes_for("07-2031", [(3, MINUTES)])
        self.assertEqual(r["decision"], "denied")
        self.assertEqual(r["vote"], "4-1")
        r2 = cases.parse_minutes_for("08-2031", [(3, MINUTES)])
        self.assertEqual((r2["decision"], r2["vote"]), ("granted", "3-2"))

    def test_numbered_list_headings(self):
        text = ("2. Continued Cases\na) 61-2030 (Continued from 3/4/2031) Parcels 31-K-7 & 31-K-8\n"
                "Location- 5 Mill Rd\n3. New Cases\nB. Case13-2031 Parcel 31-C-5\nLocation- 8 Birch Hill Rd\n"
                "4. 05-2031 Parcel 31-E-4\nLocation- 2 Wrenfield Pond Rd\n")
        self.assertEqual([c["case_no"] for c in cases.parse_agenda([(1, text)])],
                         ["61-2030", "13-2031", "05-2031"])

    def test_mistyped_case_number_in_own_section(self):
        text = ("Case 18-2031 Parcel 31-C-6\nLocation- 3 Mill Rd\nDiscussion.\n"
                "Mr. Example made a motion to grant the variance as proposed for Case 18-2013. Seconded. "
                "Vote 3-2. Motion passes.\n"
                "Case 19-2031 Parcel 31-D-2\nMs. Sample made a motion to deny Case 19-2031. Vote 5-0. "
                "Motion passes.\n")
        r = cases.parse_minutes_for("18-2031", [(5, text)])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "3-2"))
        self.assertTrue(r["confidence"].startswith("section"))
        r30 = cases.parse_minutes_for("19-2031", [(5, text)])
        self.assertEqual(r30["decision"], "denied")

    def test_motion_across_page_break_and_grant_outranks_not_required(self):
        p3 = ("Lot 31-F-3, Case #44-2031\nA motion was made by Mr. Example to grant variance relief for "
              "Case #44-2031 to allow an increase in\n")
        p4 = ("volume. Second by Ms. Sample Vote 4-1-0 Ms. Sample opposed. Motion carries\n"
              "MOTION: Mr. Example made a motion that relief from Section 5.1 is not required for "
              "Case #44-2031. Vote 5-0. Motion carried.\n")
        r = cases.parse_minutes_for("44-2031", [(3, p3), (4, p4)])
        self.assertEqual((r["decision"], r["vote"], r["page"]), ("granted", "4-1-0", 3))

    def test_margin_numbers_stripped_only_when_numbered(self):
        numbered = "\n".join(f"{100 + i} line {i} of the minutes" for i in range(8))
        self.assertTrue(cases.strip_margin_numbers(numbered).startswith("line 0"))
        prose = "3 feet from the side line\nwhere 30 is required\nand more\ntext here\nend\nfin"
        self.assertEqual(cases.strip_margin_numbers(prose), prose)

    def test_motion_does_not_run_into_next_motion(self):
        text = ("Case 5-2031. Motion by Mr. Sample to continue Case 5-2031 to next month. All in favor.\n"
                "Case 6-2031. Motion by Ms. Example to grant the variance for Case 6-2031.\n"
                "Seconded. Vote: 5-0. Motion passes.\n")
        self.assertEqual(cases.parse_minutes_for("6-2031", [(1, text)])["decision"], "granted")
        self.assertNotEqual((cases.parse_minutes_for("5-2031", [(1, text)]) or {}).get("decision"), "granted")

    def test_case_number_split_across_lines(self):
        text = "Case #54-\n2031\nA motion was made to grant the variance for Case #54-\n2031. Vote: 5-0. Motion passes.\n"
        self.assertEqual(cases.parse_minutes_for("54-2031", [(1, text)])["decision"], "granted")

    def test_not_found_is_none(self):
        self.assertIsNone(cases.parse_minutes_for("99-2031", [(1, MINUTES)]))

    def test_street_key(self):
        self.assertEqual(cases.street_key("3B Pineridge Rd"), cases.street_key("9 Pine Ridge Road (Unit 2)"))


class Robots(unittest.TestCase):
    def setUp(self):
        cache.execute("INSERT OR REPLACE INTO robots(host, fetched_at, status, body) VALUES(?,?,?,?)",
                      ("town.example.org", time.time(), 200,
                       "User-agent: *\nDisallow: /admin\nCrawl-delay: 10\n\n"
                       "User-agent: ClaudeBot\nDisallow: /private-docs/\n"))

    def test_allowed_and_disallowed(self):
        self.assertTrue(fetch.allowed("https://town.example.org/AgendaCenter/ViewFile/Agenda/_01012031-1"))
        self.assertFalse(fetch.allowed("https://town.example.org/admin/x"))
        # A rule written for Anthropic's crawler applies to this tool too.
        self.assertFalse(fetch.allowed("https://town.example.org/private-docs/a.pdf"))

    def test_crawl_delay(self):
        self.assertEqual(fetch.crawl_delay("town.example.org"), 10.0)

    def test_failing_robots_txt_means_do_not_crawl(self):
        cache.execute("INSERT OR REPLACE INTO robots(host, fetched_at, status, body) VALUES(?,?,?,?)",
                      ("down.example.org", time.time(), 503, ""))
        self.assertFalse(fetch.allowed("https://down.example.org/AgendaCenter/"))

    def test_https_only(self):
        with self.assertRaises(fetch.FetchError):
            fetch.get("http://town.example.org/x")


class Registry(unittest.TestCase):
    def test_overlay_overrides_and_unknown_town(self):
        d = tempfile.mkdtemp()
        Path(d, "testtown.json").write_text(json.dumps({"id": "testtown", "name": "Test Town",
                                                        "meetings": {"adapter": "manual"}}))
        os.environ["NHZBA_REGISTRY_DIR"] = d
        try:
            self.assertEqual(registry.find("TEST TOWN")["_origin"], "local")
            self.assertIsNone(registry.find("Nowhere"))
        finally:
            os.environ.pop("NHZBA_REGISTRY_DIR")


class Server(unittest.TestCase):
    def rpc(self, *msgs):
        p = subprocess.run([sys.executable, "-I", str(ROOT / "server/nhzba_server.py")],
                           input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True,
                           env={**os.environ}, timeout=60)
        return [json.loads(l) for l in p.stdout.splitlines()]

    def test_tools_have_titles_and_read_only(self):
        out = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
                       {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = out[1]["result"]["tools"]
        self.assertGreaterEqual(len(tools), 10)
        for t in tools:
            self.assertTrue(t["title"] and t["annotations"]["title"])
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.assertLessEqual(len(t["name"]), 64)
            self.assertNotRegex(t["description"], r"\b(call|use) (the )?`?[a-z_]+`? tool")

    def test_tool_error_is_reported_not_crash(self):
        out = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "deadline", "arguments": {"vote_date": "2031-01-10", "type": "nope"}}})
        self.assertTrue(out[0]["result"]["isError"])

    def test_arguments_checked_before_any_work(self):
        sys.path.insert(0, str(ROOT / "server"))
        import nhzba_server as S
        spec = lambda n: next(t for t in S.TOOLS if t["name"] == n)["inputSchema"]
        self.assertEqual(S.check_args(spec("find_town_sources"), {"town": 5}), "town must be a string.")
        self.assertIn("not a real date", S.check_args(spec("deadline"), {"vote_date": "2031-02-30", "type": "hab"}))
        self.assertIn("YYYY-MM-DD", S.check_args(spec("list_zba_meetings"), {"town": "x", "from": "yesterday"}))
        self.assertIsNone(S.check_args(spec("list_zba_meetings"), {"town": "x", "from": "2031"}))
        self.assertEqual(S.check_args(spec("deadline"), {"vote_date": "2031-02-03", "type": "hab", "holidays": "2031"}),
                         "holidays must be an array.")
        self.assertEqual(S.check_args(spec("get_document_page"), {"url": "https://x", "page": 0}), "page must be at least 1.")
        a = {"url": "https://x", "page": "2"}
        self.assertIsNone(S.check_args(spec("get_document_page"), a))
        self.assertEqual(a["page"], 2)

    def test_local_files_only_pdf_or_word(self):
        from nhzba import service
        with tempfile.TemporaryDirectory() as d:
            secret = Path(d) / "id_sample"
            secret.write_text("PRIVATE KEY")
            with self.assertRaises(LookupError):
                service.get_document_text(secret.as_uri())
            with self.assertRaises(ValueError):
                service.get_document_text("http://localhost/x.pdf")
        with self.assertRaises(ValueError):
            service._parse_pages("a,b")
        self.assertEqual(service._parse_pages("1-3, 7"), [1, 2, 3, 7])

    def test_no_requests_to_this_computer_or_local_network(self):
        ip = lambda *n: ".".join(map(str, n))  # (no address literals in the sources)
        for u in (f"https://{ip(127, 0, 0, 1)}/x", "https://localhost/x", f"https://{ip(192, 168, 1, 1)}/",
                  f"https://{ip(10, 0, 0, 5)}/", "https://[::1]/", f"https://{ip(169, 254, 169, 254)}/latest",
                  f"https://{ip(100, 64, 1, 1)}/", f"https://{ip(172, 17, 0, 1)}/",
                  "http://www.example.com/"):
            self.assertFalse(fetch._public(u), u)
            with self.assertRaises(fetch.FetchError):
                fetch.get(u)


class ToolScripts(unittest.TestCase):
    def test_missing_case_folder_is_not_a_clean_check(self):
        p = subprocess.run([sys.executable, str(ROOT / "tools/verify_citations.py"), str(ROOT / "no-such-case")],
                           capture_output=True, text=True, timeout=60)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Case folder not found", p.stderr)
        p = subprocess.run([sys.executable, str(ROOT / "tools/verify_citations.py"), "--help"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0)
        self.assertIn("Usage", p.stdout)

    def test_citations_need_records_and_real_quotes(self):
        with tempfile.TemporaryDirectory() as d:
            c = Path(d)
            (c / "main").mkdir(); (c / "analysis").mkdir(); (c / "inputs").mkdir()
            (c / "inputs/notice.txt").write_text("The Board voted 4-1 to deny the variance for 12 Sample Road.")
            (c / "analysis/notes.md").write_text("The Board granted the variance unanimously.")
            (c / "main/letter.md").write_text(
                '[[rec:analysis/notes.md p.1 "The Board granted the variance unanimously"]]\n'
                '[[rec:inputs/notice.txt p.1 "   "]]\n'
                '[[rec:inputs/notice.txt p.1 "deny"]]\n'
                '[[rec:inputs/notice.txt p.1 "voted 4-1 to deny the variance"]]\n'
                'The Board said "it is far too big for the lot" at the hearing.\n')
            sys.path.insert(0, str(ROOT / "tools"))
            import verify_citations as vc
            r = vc.check(c)
            self.assertEqual(len(r["errors"]), 2, r)
            self.assertIn("own drafts or notes", r["errors"][0])
            self.assertIn("no quoted words", r["errors"][1])
            self.assertTrue(any("one or two words" in w for w in r["warnings"]))
            self.assertTrue(any("no citation after them" in w and "far too big" in w for w in r["warnings"]))
            self.assertEqual(r["checked_ok"], 2)


class PluginFiles(unittest.TestCase):
    def test_directory_file_rules(self):
        files = [p for p in (ROOT / "plugin").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        self.assertLess(len(files), 512)
        for p in files:
            if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
                self.assertLess(p.stat().st_size, 256 * 1024, p)
                p.read_text("utf-8")  # text only


class Verifier(unittest.TestCase):
    def _case(self, md, record):
        d = Path(tempfile.mkdtemp())
        (d / "main").mkdir()
        (d / "inputs").mkdir()
        (d / "main" / "a.md").write_text(md)
        (d / "inputs" / "r.txt").write_text(record)
        return d

    RECORD = "\n".join(f"{40 + i} {w}" for i, w in enumerate(
        ["A motion was made to grant", "the variance as presented.", "Seconded by Ms. Sample.",
         "Vote 4-1.", "Motion passes.", "Next case."]))

    def test_quote_across_margin_numbers_and_prose_match(self):
        q = "A motion was made to grant the variance as presented."
        r = verify_citations.check(self._case(f'The minutes: "{q}" [[rec:inputs/r.txt p.1 "{q}"]]', self.RECORD))
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["checked_ok"], 2)

    def test_prose_quote_differs_from_checked_quote(self):
        q = "A motion was made to grant the variance as presented."
        r = verify_citations.check(self._case(f'"A motion to deny." [[rec:inputs/r.txt p.1 "{q}"]]', self.RECORD))
        self.assertEqual(len(r["errors"]), 1)
        self.assertIn("differ", r["errors"][0])

    def test_quote_not_on_page(self):
        r = verify_citations.check(self._case('[[rec:inputs/r.txt p.1 "Vote 5-0."]]', self.RECORD))
        self.assertEqual(len(r["errors"]), 1)


    def test_exhibit_quote_needs_page(self):
        d = self._case('[[ex:A "words that are nowhere"]]', self.RECORD)
        (d / "exhibits").mkdir()
        (d / "exhibits" / "exhibits.json").write_text('[{"letter": "A", "file": "inputs/r.txt"}]')
        r = verify_citations.check(d)
        self.assertEqual(len(r["errors"]), 1)
        self.assertIn("page number", r["errors"][0])

    def test_hyphen_at_line_end_both_readings(self):
        rec = "The lot holds a single-\nfamily home and an accessory dwell-\ning unit."
        md = '[[rec:inputs/r.txt p.1 "a single-family home"]] [[rec:inputs/r.txt p.1 "accessory dwelling unit"]]'
        self.assertEqual(verify_citations.check(self._case(md, rec))["errors"], [])

    def test_section_number_broken_over_a_line(self):
        # Quotes the case search returns have the line break as a space: "Section 275- 28A".
        rec = "grant the variance from Article IV, Section 275-\n28A, to allow a carport"
        md = '[[rec:inputs/r.txt p.1 "the variance from Article IV, Section 275- 28A, to allow"]]'
        self.assertEqual(verify_citations.check(self._case(md, rec))["errors"], [])
        md = '[[rec:inputs/r.txt p.1 "Section 275-28A"]] [[rec:inputs/r.txt p.1 "Section 27528A"]]'
        self.assertEqual(verify_citations.check(self._case(md, rec))["errors"], [])

    def test_page_taken_from_last_word_only(self):
        m = verify_citations.PAGE.search("https://town.example.gov/files/p3/minutes.pdf p.4")
        self.assertEqual(m.group(1), "4")
        self.assertIsNone(verify_citations.PAGE.search("https://town.example.gov/files/p3/minutes.pdf"))

    def test_webvtt_without_hours(self):
        d = self._case('[[vid:00:01:05 "we will vote now"]]', "x")
        (d / "inputs" / "transcript.vtt").write_text("WEBVTT\n\n01:03.000 --> 01:07.500\nOkay, we will vote now.\n")
        self.assertEqual(verify_citations.check(d)["errors"], [])


class TranscribeTimes(unittest.TestCase):
    def test_round_trip_and_offset(self):
        import transcribe
        self.assertEqual(transcribe.hms(8895.25), "02:28:15,250")
        self.assertEqual(transcribe.secs("02:28:00") + transcribe.secs("00:00:15.5"), 8895.5)
        self.assertEqual(transcribe.hms(59.9996), "00:01:00,000")


class CacheSearch(unittest.TestCase):
    def test_blank_query(self):
        self.assertEqual(cache.search("   "), [])


class RequestAgendas(unittest.TestCase):
    AGENDA = ("REGULAR MEETING\nBOARD OF ADJUSTMENT\nAGENDA\nI. OLD BUSINESS\nA. Request for Rehearing - 9 Example Lane\n"
              "II. NEW BUSINESS\n"
              "A. The request of Sample Family Trust (Owner), for property located at 14 Quarry Brook\n"
              "Road whereas relief is needed to construct an addition which requires the following: 1)\n"
              "Variance from Section 10.521 to allow a 9 foot side yard where 15 feet is required. Said\n"
              "property is located on Assessor Map 41 Lot 7 and lies within the Single Residence B\n"
              "(SRB) District. (LU-31-104)\n"
              "B. The request of Example Holdings LLC (Owner), for property located at 3 Wrenfield Way\n"
              "whereas relief is needed for a fence which requires the following: 1) Variance from\n"
              "Section 10.515.13 to allow a 6 foot fence. Said property is located on Assessor Map 12\n"
              "Lot 3 and lies within the General Residence A (GRA) District. (LU-31-105)\n"
              "III. OTHER BUSINESS\nA. Election of officers\n")
    OLD = ("AGENDA\nII. PUBLIC HEARINGS - NEW BUSINESS\n1) Case #1-1\nPetitioners: A. Sample\n"
           "Property: 27 Alder Hollow Road\nAssessor Plan 207, Lot 49\nZoning District: Single Residence B\n"
           "Requests: Variances from Section 10.521 to allow a lot area of 7,749 s.f.\n")

    def test_second_night_items_and_spaced_case_numbers(self):
        # The first night's agenda lists the second night's items too; they are that night's rows.
        two = self.AGENDA.replace("(LU-31-105)", "(LU-31- 105)").replace(
            "B. The request of Example Holdings", "THE FOLLOWING ITEMS WILL BE HEARD ON TUESDAY, OCTOBER 28, 2031\n"
                                                  "II. NEW BUSINESS\nB. The request of Example Holdings")
        self.assertEqual([c["case_no"] for c in cases.parse_agenda([(1, two)], meeting_date="2031-10-21")],
                         ["item at 9 Example Lane", "LU-31-104"])
        self.assertEqual([c["case_no"] for c in cases.parse_agenda([(1, two)], meeting_date="2031-10-28")],
                         ["item at 9 Example Lane", "LU-31-104", "LU-31-105"])
        # "Board voted to approve the applicants' request to withdraw" is a withdrawal.
        r = cases.parse_decision_for("LU-31-105", "3 Wrenfield Way", [(1, "C. The request of Example Holdings LLC "
                                     "(LU-31-105) Board voted to approve the applicants’ request to withdraw.\n")])
        self.assertEqual(r["decision"], "withdrawn")
        r = cases.parse_decision_for("LU-31-105", "3 Wrenfield Way", [(1, "The Chair stated that Old Business Petition B, "
                                     "3 Wrenfield Way, was re-noticed to the May 27 meeting.\nB. The request of Example "
                                     "Holdings LLC (LU-31-105)\nC. The request of Sample LLC (LU-31-106)\n")])
        self.assertEqual((r["decision"], r["quote"]), ("continued", "The Chair stated that Old Business Petition B, "
                                                       "3 Wrenfield Way, was re-noticed to the May 27 meeting"))

    def test_request_paragraphs(self):
        cs = cases.parse_agenda([(1, self.AGENDA)], meeting_date="2031-10-27")
        self.assertEqual([c["case_no"] for c in cs], ["item at 9 Example Lane", "LU-31-104", "LU-31-105"])
        self.assertEqual(cs[0]["address"], "9 Example Lane")  # a rehearing request is listed too
        self.assertEqual(cs[1]["address"], "14 Quarry Brook Road")
        self.assertEqual(cs[1]["map_lot"], "41-7")
        self.assertEqual(cs[1]["sections"], "10.521")
        self.assertIn("Single Residence B", cs[1]["district"])
        self.assertNotIn("Election", cs[2]["relief"])

    def test_other_paragraph_shapes(self):
        pages = [(1, "IV. New Business:\n1. A. Sample (Applicant and Owner) - Request for a variance from Article III,\n"
                     "Section 275-22A and Table 1 to permit a porch 20 feet from the front line where 35 feet is\n"
                     "required, at 28 Alder Hollow Road, Lot 19-5-22, Zone R&A.\nV. Adjournment\n"),
                 (2, "1. Sample Holdings, LLC (Owner) 75 Example Dr., LLC, B. Sample (Applicant) 111 Quarry Brook Street\n"
                     "(Sheet 48 Lot 47) requesting variance from Land Use Code Section 190-16, Table 16-3. RA Zone, Ward 3.\n"
                     "2. Approve minutes.\n"),
                 (3, "CASE #05075-Z2031-24: A. Sample, Agent for B. Example, a wetlands special exception under\n"
                     "Sections 1103.2.C and 1103.7 at 5 Wrenfield Rd., Tax Map 47, Lot 73 in the RR District.\n"),
                 (4, "1. Sample Trust for property owned and located at 36 Example Rd, Tax Map 8.4, Lot 7 requests\n"
                     "variances from §190-6.3.A for expansion. Property is in the General Residence District. Case #37-2031.\n")]
        cs = cases.parse_agenda(pages, meeting_date="2031-03-05")
        got = {c["case_no"]: (c["address"], c["map_lot"]) for c in cs}
        self.assertEqual(got["item at 28 Alder Hollow Road"], ("28 Alder Hollow Road", "19-5-22"))
        self.assertEqual(got["Z2031-24"], ("5 Wrenfield Rd", "47-73"))
        self.assertEqual(got["37-2031"], ("36 Example Rd", "8.4-7"))
        nashua_like = cases.parse_request_agenda([pages[1]])
        self.assertEqual((nashua_like[0]["address"], nashua_like[0]["map_lot"]), ("111 Quarry Brook Street", "48-47"))

    def test_short_case_numbers_get_the_year(self):
        cs = cases.parse_agenda([(1, self.OLD)], meeting_date="2031-01-17")
        self.assertEqual(cs[0]["case_no"], "1-1/2031")
        self.assertEqual(cs[0]["address"], "27 Alder Hollow Road")
        self.assertEqual(cs[0]["map_lot"], "207-49")

    def test_decision_letter_and_procedural_motion(self):
        letters = ("RE: Board of Adjustment Request for property located at 14 Quarry Brook Road (LU-31-104)\n"
                   "As a result of said consideration, the Board voted to deny the request as presented.\n"
                   "RE: Board of Adjustment Request for property located at 3 Wrenfield Way (LU-31-105)\n"
                   "As a result of said consideration, the Board voted to grant the request as presented.\n")
        self.assertEqual(cases.parse_decision_for("LU-31-104", None, [(1, letters)])["decision"], "denied")
        self.assertEqual(cases.parse_decision_for("LU-31-105", None, [(1, letters)])["decision"], "granted")
        minutes = ("14 Quarry Brook Road (LU-31-104)\nMr. Sample moved to grant the applicant 25 minutes to "
                   "speak. Motion passes.\nMs. Example moved to deny the variance. Mr. Sample seconded. "
                   "The motion passed by a vote of 5-2.\n")
        r = cases.parse_decision_for("LU-31-104", "14 Quarry Brook Road", [(1, minutes)])
        self.assertEqual((r["decision"], r["vote"]), ("denied", "5-2"))


class AgendaLabelsAndRehearings(unittest.TestCase):
    def test_plural_and_doubled_location_labels(self):
        t = ("Case #27-2031\nApplicant- Sample Builders LLC\nOwner- Sample Builders LLC\n"
             "Locations- 43 Oak Rd & 36 Elm Rd\nZoning District- Rural\nParcel 90-Z-1 & 90-Z-2\n"
             "The application requests relief from Section 601.3 to permit a lot line adjustment.\n"
             "Case #24-2031\nApplicant- Roe\nLocation- Location- 33 Fir Rd\nParcel 91-Z-3\n"
             "The application requests relief from Section 716.4 to permit a shed.\nAdjournment\n")
        found = cases.parse_agenda([(1, t)])
        self.assertEqual([c["address"] for c in found], ["43 Oak Rd & 36 Elm Rd", "33 Fir Rd"])

    def test_rehearing_headings_carry_the_address(self):
        t = ("Application for Rehearing \u2013 Case 06-2031: Parcel 92-Z-4, 17 Example Street\n"
             "Request for rehearing: Case #26-2031 (Parcel 93-Z-5) 13 Sample Road\n"
             "Meeting Minutes-Review and Approve: 01/11/2031\nAdjournment\n")
        found = {c["case_no"]: c for c in cases.parse_agenda([(1, t)])}
        self.assertEqual(found["06-2031"]["address"], "17 Example Street")
        self.assertEqual(found["26-2031"]["address"], "13 Sample Road")
        self.assertEqual(found["06-2031"]["relief"], "Request for rehearing")

    def test_rehearing_request_numbered_under_its_own_case(self):
        t = ("Public Meeting\nCase #62-2031 (Continued from December 28, 2031)\n"
             "Application for Rehearing - Case 54-2031; Parcel 94-Z-6, 155 Ash Rd\n"
             "The applicant has requested to withdraw this application, which the Board shall consider.\n"
             "Adjournment\n")
        found = cases.parse_agenda([(1, t)])
        self.assertEqual([c["case_no"] for c in found], ["62-2031"])
        self.assertEqual((found[0]["address"], found[0]["map_lot"]), ("155 Ash Rd", "94-Z-6"))

    def test_appeal_wordings_give_the_relief(self):
        for line in ("The applicant is seeking an appeal to an Administrative Decision by the Planning Board.",
                     "Application to Appeal an Administrative Decision \u2013 Appealing a notice of violation.",
                     "Applicant is appealing an Administrative Decision by the Town Planner.",
                     "This is an Appeal to the ZBA under the provisions of RSA 674:41, II."):
            t = ("Case #33-2031: Parcel 95-Z-7\nApplicant \u2013 Sample LLC\nOwner \u2013 Same\n"
                 "Location \u2013 32 Oak Road\nZoning District \u2013 Rural\n" + line + "\nPublic Meeting\n")
            found = cases.parse_agenda([(1, t)])
            self.assertEqual(found[0]["relief"], line)
            if "Administrative" in line:
                self.assertEqual(found[0]["relief_kind"], "appeal of administrative decision")

    def test_minutes_block_running_into_an_unnumbered_case(self):
        t = ("Lot 96-Z-8, Case # 33-2031\nApplicant/Owner \u2013 Sample Roe\nLocation-30 Elm Street\n"
             "Zoning District-Residence A\nVariance relief is requested from Section 702 to allow a shed.\n"
             "Ms. Roe read the case into the record. The Board voted to continue the hearing.\n"
             "Appeal of an Administrative decision- Lot 97-Z-9, 49 Oak Road\nApplicant-49 Oak Road LLC\n"
             "The applicant is appealing a decision of the Code Enforcement Administrator.\n")
        found = cases.parse_agenda([(1, t)], from_minutes=True)
        self.assertEqual(found[0]["relief"], "Variance relief is requested from Section 702 to allow a shed.")

    def test_minutes_listing_the_following_sections(self):
        t = ("Lots 98-Z-10 & 98-Z-11 Case #39-2031\nApplicant \u2013 Sample Development\nLocation \u2013 102 Fir Road\n"
             "Zone- Gateway Commercial District\nVariance relief from the following section of the Zoning Ordinance\n"
             "to allow more impervious surfaces than allowed.\nSection616.6.4.2 to allow impervious surfaces of 55.2 %\n"
             "where 30% is allowed.\nSample Development presented the case and reviewed the criteria.\n")
        found = cases.parse_agenda([(1, t)], from_minutes=True)
        self.assertEqual(found[0]["sections"], "616.6.4.2")
        self.assertTrue(found[0]["relief"].endswith("where 30% is allowed."))

    def test_work_session_is_not_a_request(self):
        t = "1. Call to Order \u2022 Discuss need for independent counsel to both boards\n2. Adjournment\n"
        self.assertEqual(cases.parse_agenda([(1, t)], meeting_date="2031-04-16"), [])


class AgendaPageBreaks(unittest.TestCase):
    P1 = ("Agenda, Board of Adjustment Meeting, May 6, 2031 Page 1\n"
          "A. The request of Sample Family Trust (Owner), for property located at 14 Quarry Brook\n"
          "Road whereas relief is needed to construct an addition which requires the following: 1)\n"
          "Variance from Section 10.521 to allow a 20 foot rear yard where\n")
    P2 = ("Agenda, Board of Adjustment Meeting, May 6, 2031 Page 2\n"
          "30 feet is required; and\n"
          "2) Variance from Section 10.321 to allow a nonconforming structure to be enlarged. Said\n"
          "property is located on Assessor Map 41 Lot 7 and lies within the Single Residence B\n"
          "(SRB) District. (LU-31-107)\n"
          "B. The request of Example Holdings LLC (Owner), for property located at 3 Wrenfield Way\n"
          "whereas relief is needed for a deck which requires a Variance from Section 10.521. (LU\x0231-108)\n")

    def test_request_continues_over_page_break(self):
        found = cases.parse_request_agenda([(1, self.P1), (2, self.P2)], "2031-05-06")
        self.assertEqual([c["case_no"] for c in found], ["LU-31-107", "LU-31-108"])
        self.assertNotIn("Page", found[0]["relief"])  # running header left out
        self.assertIn("where 30 feet is required; and 2) Variance from Section 10.321", found[0]["relief"])
        self.assertEqual(found[0]["map_lot"], "41-7")

    def test_item_printed_twice(self):
        t = ("9. 12 WRENFIELD WAY - VARIANCE\n Documents:\n VARIANCE - 12 WRENFIELD WAY.PDF\n"
             "10. 3 QUARRY BROOK ROAD - REHEARING REQUEST\n Documents:\n\f VARIANCE - 12 WRENFIELD WAY.PDF\n"
             "10. 3 QUARRY BROOK ROAD - REHEARING REQUEST\n Documents:\n REHEARING - 3 QUARRY BROOK ROAD.PDF\n")
        found = cases.parse_request_agenda([(1, t)], "2031-11-04")
        self.assertEqual([c["case_no"] for c in found], ["item at 12 WRENFIELD WAY", "item at 3 QUARRY BROOK ROAD"])

    def test_capital_letter_addresses(self):
        found = cases.parse_request_agenda([(1, "1. 14 QUARRY BROOK ROAD - VARIANCE\nDocuments:\n")], "2031-05-06")
        self.assertEqual(found[0]["address"], "14 QUARRY BROOK ROAD")

    def test_decision_sheet_outcome_line(self):
        page = ("1. Example Holdings LLC (Owner) 3 Wrenfield Way requesting a variance. RB Zone.\n"
                "MOTION TO: Table MOTION BY: Sample SECONDED BY: Example\n"
                "1. The Board found that the request is not contrary to the public interest.\n"
                "2. Substantial justice will be served to the applicant by granting this request.\nVOTE: 5-0\n")
        r = cases.parse_decision_for("item 1", "3 Wrenfield Way", [(1, page)])
        self.assertEqual((r["decision"], r["vote"]), ("continued", "5-0"))
        self.assertTrue(r["quote"].startswith("MOTION TO: Table"))

    def test_keys_do_not_match_inside_longer_ones(self):
        P = lambda t: [(1, t)]
        r = cases.parse_decision_for("LU-31-12", None, P("RE: LU-31-120 The Board voted to deny the request.\n"
                                                          "RE: LU-31-12 Motion by Sample to grant. Motion passes 5-0."))
        self.assertEqual(r["decision"], "granted")
        self.assertIsNone(cases.parse_decision_for("item at 12 Wrenfield Way", "12 Wrenfield Way",
                                                   P("112 Wrenfield Way: Motion by Sample to deny. Motion passes 5-0.")))
        self.assertIsNone(cases.parse_decision_for("5-2031", None, P("Case 15-2031 Motion by Sample to grant. "
                                                                     "Motion passes 5-0.")))

    def test_votes_on_minutes_do_not_decide_cases(self):
        r = cases.parse_decision_for("LU-31-5", None, [(1, "Case LU-31-5 Motion by Sample to deny the variance. "
                                                           "Motion passes 5-0. Other business: The Board voted to "
                                                           "approve the minutes of May 1, 2031.")])
        self.assertEqual(r["decision"], "denied")

    def test_outcome_line_with_punctuation(self):
        page = ("3 Wrenfield Way\nMOTION TO: Approve, with conditions MOTION BY: A SECONDED BY: B\n"
                "1. The Board found the request would not deny the owner reasonable use.\nVOTE: 5-0\n")
        self.assertEqual(cases.parse_decision_for("item at 3 Wrenfield Way", "3 Wrenfield Way", [(1, page)])["decision"],
                         "granted")

    def test_findings_and_ties(self):
        self.assertEqual(cases._classify("moved to grant the variance as advertised. He said allowing it to "
                                         "continue as a home is reasonable. Motion passes 5-0."), "granted")
        self.assertEqual(cases._classify("Motion by Sample to grant a variance. Vote: Approved 2, Deny 2. "
                                         "Tie Vote 2-2"), "denied (motion to grant failed)")

    def test_first_sub_item_after_colon(self):
        t = ("A. The request of Example Holdings LLC (Owner), for property located at 12 Wrenfield Way whereas "
             "relief is needed to build a deck which requires the following:\n"
             "1) Variance from Section 10.521 to allow a 5 foot side yard; and\n"
             "2) Variance from Section 10.321 to allow a nonconforming structure to be enlarged. (LU-31-120)\n")
        found = cases.parse_request_agenda([(1, t)], "2031-01-01")
        self.assertEqual([(c["case_no"], c["address"]) for c in found], [("LU-31-120", "12 Wrenfield Way")])

    def test_lower_case_numbered_list_inside_a_request(self):
        t = ("4. Ann Roe (Owner) 12 Sample Street (Sheet 45 Lot 237) requesting the following variances from Land "
             "Use Code Section 190-16: 1) for minimum lot\narea, 6,000 sq.ft is required, 3,696 sq.ft exists,\n"
             "2) for maximum density, 3,696 sq.ft exists, and 3) for minimum lot depth, 80 feet required, 60 feet "
             "proposed. RB Zone, Ward 3.\n5. Ben Ash (Owner) 9 Fir Lane (Sheet 2 Lot 7) requesting a variance from "
             "Land Use Code Section 190-16 for a rear yard setback. RA Zone, Ward 1.\n")
        found = cases.parse_agenda([(1, t)], meeting_date="2031-01-01")
        self.assertEqual([c["address"] for c in found], ["12 Sample Street", "9 Fir Lane"])
        self.assertIn("maximum density", found[0]["relief"])

    def test_board_approve_wording_and_continuance(self):
        self.assertEqual(cases._classify("MOTION by Ms. Sample that the Zoning Board of Adjustment approve the "
                                         "variance request at 12 Wrenfield Way. Vote taken - all in favor. "
                                         "Motion carried."), "granted")
        self.assertEqual(cases._classify("Motion by Mr. Sample to grant continuance until March 24, 2031 "
                                         "Vote 5-0-0, motion carried"), "continued")
        page = ("Applications: 1. Example Holdings LLC - Request for a variance at 12 Wrenfield Way, Lot 4-7.\n"
                + "Testimony. " * 900 + "\nMOTION by Ms. Sample to move into deliberations. Vote taken - all in "
                "favor. Motion carried.\nMOTION by Ms. Sample that the Zoning Board of Adjustment approve the "
                "variance request at 12 Wrenfield Way. Mr. Example duly seconded the motion. Vote taken - all in "
                "favor. Motion carried.\n")
        r = cases.parse_decision_for("item at 12 Wrenfield Way", "12 Wrenfield Way", [(1, page)])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "unanimous"))

    def test_several_requests_for_one_property(self):
        page = ("2. Example Holdings LLC - Request for a variance from Section 275-21B(2) at 12 Wrenfield Way.\n"
                "3. Example Holdings LLC - Request for a variance from Section 275-33B at 12 Wrenfield Way.\n"
                "4. Example Holdings LLC - Request for a variance from Section 275-32H at 12 Wrenfield Way.\n"
                "MOTION: Ms. Sample moves that the Board grant the variance from Section 275-21B(2) at 12 Wrenfield "
                "Way. Vote taken - All in favor. Motion Carries.\n"
                "MOTION: Ms. Sample moves that the Board grant the variance from Section 275-32H at 12 Wrenfield "
                "Way. Vote taken - All in favor. Motion Carries.\n")
        rows = [("item at 12 Wrenfield Way", "275-21B(2)"), ("item at 12 Wrenfield Way (2)", "275-33B"),
                ("item at 12 Wrenfield Way (3)", "275-32H")]
        others = [x for n, _ in rows for x in (n, "12 Wrenfield Way")]
        got = [cases.parse_decision_for(n, "12 Wrenfield Way", [(1, page)], others, s) for n, s in rows]
        self.assertEqual([g and g["decision"] for g in got], ["granted", None, "granted"])
        self.assertIn("275-32H", got[2]["quote"])

    def test_clerk_rehearing_phrase_and_withdrawal(self):
        self.assertEqual(cases._classify("made a motion to grant the variance. Second: Ms. Sample. Vote: 5-0-0 "
                                         "vote unanimous, motion for rehearing passed."), "granted")
        page = ("Petition #01-2031-00001 12 Wrenfield Way EXAMPLE HOLDINGS hereby requests a VARIANCE. "
                "The Chair said this petition has been withdrawn by the applicant.\n"
                "Petition #02-2031-00002 3 Quarry Brook Road SAMPLE TRUST hereby requests a VARIANCE for a sign. "
                "Motion: Ms. Sample made a motion to approve. Vote: 4-1\n")
        r = cases.parse_decision_for("item at 12 Wrenfield Way", "12 Wrenfield Way", [(1, page)],
                                     ["item 2"], None)
        self.assertEqual(r["decision"], "withdrawn")

    def test_second_review_cases(self):
        C = cases._classify
        self.assertEqual(C("Mr. Pine moved to grant the special exception to permit the continuance of the existing "
                           "home occupation. Motion passed 5-0."), "granted")
        self.assertEqual(C("Mr. Pine moved to grant the variance. Motion passed for Lot 3-4. Vote: 5-0."), "granted")
        self.assertEqual(C("Mr. Pine moved to grant the variance. Motion passed; hours 5-6 p.m. only."), "granted")
        self.assertEqual(C("Motion to grant failed."), "denied (motion to grant failed)")
        self.assertEqual(C("Motion by Mr. Sample to grant a withdrawal for Case #5-2031 as requested. Vote 5-0."),
                         "withdrawn")
        P = lambda t: [(1, t)]
        r = cases.parse_decision_for("item at 14 Maple Road", "14 Maple Road", P(
            "Case: 14 Maple Road. Mr. Fir, an abutter, said he withdrew his earlier letter of objection. "
            "Mr. Pine moved to grant the variance. Motion passed 5-0."), [])
        self.assertEqual(r["decision"], "granted")
        self.assertIsNone(cases.parse_decision_for("item at 14 Maple Road", "14 Maple Road", P(
            "Case: 14 Maple Road - variance. To be taken up next month.\nCase: 9 Birch Ln - special exception.\n"
            "Mr. Pine moved to deny the special exception. Motion passed 5-0."), ["9 Birch Lane"]))
        t = ("I. CONTINUED HEARINGS\n1. Variance Application\nProperty: 5 Willow Lane, Map 3 Lot 7. Variance from "
             "Section 4.2.\nII. NEW HEARINGS\n1. Variance Application\nProperty: 80 Spruce Road, Map 9 Lot 2. "
             "Variance from Section 6.1.\n")
        self.assertEqual(len(cases.parse_request_agenda([(1, t)], "2031-01-01")), 2)
        from nhzba import service
        self.assertFalse(service._is_rehearing_request("Rehearing of a variance request (rehearing granted April 2)"))
        self.assertTrue(service._is_rehearing_request("Request for Rehearing - 9 Example Lane"))
        note = lambda t: (lambda m: m and m.group(0))(service._AGENDA_NOTE_RE.search(t))
        self.assertEqual(note("POSTPONED PER APPLICANT’S REQUEST TO THE AUGUST 17, 2031 MEETING. Sample Spa"),
                         "POSTPONED PER APPLICANT’S REQUEST TO THE AUGUST 17, 2031 MEETING")
        self.assertEqual(note("POSTPONED TO FEBRUARY The request of Ann Roe"), "POSTPONED TO FEBRUARY")
        self.assertEqual(note("Lot 10-4, Zoned SI. [WITHDRAWN] New Business:"), "[WITHDRAWN]")
        self.assertEqual(note("zoned R&A. (WITHDRAWN PER APPLICANT REQUEST.)"), "(WITHDRAWN PER APPLICANT REQUEST.)")
        self.assertIsNone(note("Ward 6. [POSTPONED FROM 5-28-2031 ZBA MEETING]."))
        self.assertIsNone(note("REMAINING APPLICATIONS SHALL BE CONTINUED"))
        self.assertIsNone(note("a request that was withdrawn"))

    def test_speakers_far_motions_and_street_suffixes(self):
        page = ("3. Sample Trust - Request for a variance for a garage at 58 Old Mill Road.\n"
                "Ann Birch, 22 Wrenfield Way, stated I think you should grant the variance for the garage.\n"
                "MOTION by Mr. Pine that the Board grant the variance for the garage at 58 Old Mill Road. "
                "Vote taken - all in favor. Motion carried.\n"
                "4. Ann Birch - Request for a variance to rent rooms at 22 Wrenfield Way.\n"
                + "Testimony and deliberation. " * 2000 +
                "\nMOTION by Mr. Pine that the Board deny the request for a use variance at 22 Wrenfield Way, "
                "Lot 3-4. Ms. Fir duly seconded the motion. With all Board members voting in the affirmative, "
                "the motion to deny carried.\n")
        r = cases.parse_decision_for("item at 22 Wrenfield Way", "22 Wrenfield Way", [(1, page)],
                                     ["item at 58 Old Mill Road", "58 Old Mill Road"])
        self.assertEqual((r["decision"], r["vote"]), ("denied", "unanimous"))
        r = cases.parse_decision_for("item at 58 Old Mill Rd", "58 Old Mill Rd", [(1, page)], ["22 Wrenfield Way"])
        self.assertEqual(r["decision"], "granted")

    def test_talk_about_another_case_and_moved_petitions(self):
        page = ("Petition #05-2025-00039 Map 28, Lot 5067 209 SAMPLE DRIVE JANE ROE hereby requests a VARIANCE.\n"
                "Mr. Pine said the agenda repeats the request for 205 Sample Drive. He said they could renotice it.\n"
                "Motion: Mr. Pine made a motion to grant the variance subject to a shoreland permit.\n"
                "Second: This was seconded by Ms. Fir.\nVote: 5-0\n"
                "Petition #05-2025-00040 Map 28, Lot 5068 205 SAMPLE DRIVE JOHN ROE hereby requests a VARIANCE.\n"
                "Mr. Pine said Petition number 4 has been withdrawn.\n"
                "Motion: Mr. Pine made a motion to move petition 4 to the November 4, 2025, meeting.\n"
                "Second: This was seconded by Ms. Fir.\nVote: 5-0\n")
        r = cases.parse_decision_for("item at 209 SAMPLE DRIVE", "209 SAMPLE DRIVE", [(1, page)], ["205 SAMPLE DRIVE"])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "5-0"))
        r = cases.parse_decision_for("item at 205 SAMPLE DRIVE", "205 SAMPLE DRIVE", [(1, page)], ["209 SAMPLE DRIVE"])
        self.assertEqual(r["decision"], "continued")
        self.assertEqual(cases._classify("Motion: Mr. Pine made a motion to move this petition to March 3, 2026. "
                                         "Second: Ms. Fir. Vote: 5-0"), "continued")

    def test_roll_call_without_tally(self):
        page = ("Petition #03-2026-00004 Map 90, Lot 1 177 SAMPLE STREET JANE ROE hereby requests a VARIANCE.\n"
                "Motion: Mr. Pine made a motion to move this petition to March 3, 2026. Second: Mr. Fir.\n"
                "Mr. Fir In favor Ms. Oak In favor Mr. Pine In favor Mr. Ash In favor Ms. Elm In favor\n"
                "The Board took a 5-minute recess.\n"
                "Petition #04-2026-00005 Map 81, Lot 2 6 EXAMPLE LANE JOHN ROE hereby requests a VARIANCE.\n"
                "Motion: Ms. Oak made a motion to grant the variance. Second: Mr. Fir.\n"
                "Mr. Fir In favor Ms. Oak Opposed Mr. Pine Opposed Mr. Ash Opposed Ms. Elm In favor\n")
        r = cases.parse_decision_for("item at 177 SAMPLE STREET", "177 SAMPLE STREET", [(1, page)], ["6 EXAMPLE LANE"])
        self.assertEqual((r["decision"], r["vote"]), ("continued", "5-0"))
        r = cases.parse_decision_for("item at 6 EXAMPLE LANE", "6 EXAMPLE LANE", [(1, page)], ["177 SAMPLE STREET"])
        self.assertEqual((r["decision"], r["vote"]), ("denied (motion to grant failed)", "2-3"))
        r = cases._classify("Mr. Pine made a motion to deny the waiver. Second: Ms. Fir. Ms. Fir In favor Ms. Oak Opposed "
                            "Ms. Elm In favor Chairman Ash In favor Mr. Pine In favor Vote: 4-1-0 vote, motion passed.")
        self.assertEqual(r, "denied")
        m = cases.MOTION_RE.search("Mr. Pine made a motion to deny the waiver. Ms. Fir In favor Ms. Oak Opposed "
                                   "Ms. Elm In favor Chairman Ash In favor Mr. Pine In favor Vote: 4-1-0 vote, motion passed.")
        self.assertIn("Vote: 4-1", m.group(0))

    def test_long_amended_motions_and_board_phrasing(self):
        C = cases._classify
        self.assertEqual(C("Vice Chair Pine moves the Zoning Board Table Item Number 1, regarding 23 Sample Road, "
                           "to the next meeting date. Vote taken - all in favor. Motion carries."), "continued")
        P = lambda t: [(1, t)]
        motion = ("MOTION by Ms. Fir that the Zoning Board of Adjustment deny hearing the request at 201 Sample Road, "
                  "Section 275-28, as it is not a material change. " + "Discussion of the plans. " * 350 +
                  "With all members voting in the affirmative, the amended motion carried.")
        r = cases.parse_decision_for("item at 201 Sample Road", "201 Sample Road", P(
            "MOTION by Ms. Fir that the Zoning Board of Adjustment deny the request to revisit the variance at "
            "201 Sample Road, Section 275-28. " + motion), [], "275-28")
        self.assertEqual((r["decision"], r["vote"]), ("dismissed", "unanimous"))
        r = cases.parse_decision_for("item at 70 Sample Ct", "70 Sample Ct", P(
            "MOTION by Mr. Pine that the Zoning Board of Adjustment approve the variance from Section 275-34.F(2)(a) "
            "for a shed at 70 Sample Court. With all members voting in favor, the motion carried."), [], "274-34.F (2)(a)")
        self.assertEqual((r["decision"], r["vote"]), ("granted", "unanimous"))

    def test_several_requests_take_motions_covering_their_sections(self):
        page = ("moves that the Board grant the variance from Section 275-28(a) for a shed at 7 Sample Road. Vote: 5-0\n"
                "moves that the Board approve an after-the-fact variance from Section 275-28(a) for a pool at "
                "7 Sample Road. Vote: 5-0\n"
                "moves that the Board deny the special exception from Section 275-39(B)(5) at 7 Sample Road. Vote: 5-0\n")
        P = [(1, page)]
        f = lambda n, secs, twin=0: (cases.parse_decision_for(n, "7 Sample Road", P, ["7 Sample Road"], secs, twin) or {}).get("quote", "")
        self.assertIn("shed", f("item at 7 Sample Road (2)", "275-28A"))
        self.assertIn("pool", f("item at 7 Sample Road (3)", "275-28A", 1))
        self.assertIn("special exception", f("item at 7 Sample Road", "275-39.B(5)"))
        self.assertEqual(f("item at 7 Sample Road (4)", "275-39.B(5), 275-43.A"), "")  # no motion covers both
        self.assertEqual(f("item at 7 Sample Road (4)", "275-22A"), "")

    def test_request_kinds_and_measurements(self):
        page = ("MOTION by Mr. Pine that the Board grant the request requesting an Equitable Waiver from Section 275-28 "
                "for a deck at 201 Sample Road. Vote taken - all in favor. Motion carried.\n"
                "MOTION by Mr. Pine that the Board deny the request requesting a variance from Section 275-28 "
                "for a pool at 201 Sample Road. Vote: 5-0\n")
        P = [(1, page)]
        r = cases.parse_decision_for("item at 201 Sample Road", "201 Sample Road", P, ["201 Sample Road"], "275-28", 0,
                                     "Ann Roe (Owner) - Request for a variance from Article IV, Section 275-28")
        self.assertEqual(r["decision"], "denied")
        r = cases.parse_decision_for("item at 201 Sample Road (2)", "201 Sample Road", P, ["201 Sample Road"], "275-28", 0,
                                     "Ann Roe (Owner) - Request for an Equitable Waiver from Section 275-28")
        self.assertEqual(r["decision"], "granted")
        self.assertEqual(cases.request_kind("Request to revisit the variance"), "rehearing")
        got = cases.parse_request_agenda([(1, "1. Ann Roe - Request for a variance from Article III, Section 275-22A, "
                                                "to reduce frontage from 104.29 feet to 98.20 feet at 5 Sample Street.\n")],
                                         "2031-01-01")
        self.assertEqual(got[0]["sections"], "275-22A")
        got = cases.parse_request_agenda([(1, "1. Sample Academy - Request for a variance to fill 12,122 square feet of "
                                                "wetland at the corner of Oak Road and Elm Road, Lot 4-2.\n"
                                                "2. Ann Roe - Request for a variance at 14 Market Square, Lot 3-4.\n")], "2031-01-01")
        self.assertEqual([c["address"] for c in got], [None, "14 Market Square"])

    def test_leading_word_streets_and_mistyped_streets(self):
        got = cases.parse_request_agenda([(1, "5. 24 VIA ESEMPIO/SAMPLE DRIVE - VARIANCE\n")], "2031-01-01")
        self.assertEqual(got[0]["address"], "24 VIA ESEMPIO")
        self.assertEqual([m.group(1) for m in cases._ADDR_ANY.finditer("two members joined 3 via Zoom")], [])
        page = ("Petition #01-2031-00018 Map 7, Lot 12 97 SAMPLEVILE STREET ANN ROE hereby requests a VARIANCE.\n"
                "Motion: Ms. Oak made a motion to approve this variance.\nSecond: Mr. Fir.\nVote: 5-0\n")
        r = cases.parse_decision_for("item at 97 SAMPLEVILLE STREET", "97 SAMPLEVILLE STREET", [(1, page)], [], None, 0,
                                     "97 SAMPLEVILLE STREET - VARIANCE")
        self.assertEqual(r["decision"], "granted")
        self.assertIsNone(re.search(cases._address_key("97 Sampleville Street", loose=True), "197 Sampleville St"))

    def test_several_requests_with_motions_that_name_neither(self):
        page = ("Petition #01-2031-00002 Map 8, Lot 4 6 SAMPLE JOY LANE ANN ROE hereby requests a variance from "
                "Article III. Mr. Fir showed the plan.\nMotion: Ms. Oak made a motion to approve the variance with "
                "the stipulation of one curb cut.\nSecond: Ms. Elm.\nVote: 3-1-0, motion passes.\n"
                "Mr. Fir said if this is not appealed the rehearing request will be withdrawn.\n")
        P = [(1, page)]
        r = cases.parse_decision_for("item at 6 SAMPLE JOY LANE", "6 SAMPLE JOY LANE", P, ["6 SAMPLE JOY LANE"], None,
                                     0, "6 SAMPLE JOY LANE - VARIANCE APPLICATION")
        self.assertEqual((r["decision"], r["vote"]), ("granted", "3-1"))
        r = cases.parse_decision_for("item at 6 SAMPLE JOY LANE (2)", "6 SAMPLE JOY LANE", P, ["6 SAMPLE JOY LANE"],
                                     None, 0, "6 SAMPLE JOY LANE - REHEARING REQUEST")
        self.assertIsNone(r)
        page = ("Petition 213 SAMPLE RIVER ROAD Ann Roe requests variances.\nMr. Fir moves that the Board grant the "
                "variance from Article IV, Section 275-27.A, to fill a wetland. Vote: 5-0\nMr. Fir moves that the Board "
                "grant the variance from Article IV, Section 275-28.A, to build in the buffer. Vote: 4-1\n")
        f = lambda cn, sec: cases.parse_decision_for(cn, "213 SAMPLE RIVER ROAD", [(1, page)], ["213 SAMPLE RIVER ROAD"],
                                                     sec, 0, "Ann Roe - Request for a variance from Section " + sec)
        self.assertEqual(f("item at 213 SAMPLE RIVER ROAD", "275-27.A")["vote"], "5-0")
        self.assertEqual(f("item at 213 SAMPLE RIVER ROAD (2)", "275-28.A")["vote"], "4-1")

    def test_same_kind_requests_under_item_headings(self):
        a = "58 Sample Court"
        page = ("I. OLD BUSINESS\nA. 58 Sample Court – Request for rehearing (Abutters)\nThe Board voted to deny the "
                "request for rehearing.\nMotion: A. Fir; Second: B. Oak\nB. 58 Sample Court – Request for rehearing "
                "(Owners)\nThe Board voted to grant the request for rehearing.\nMotion: C. Elm; Second: B. Oak\n"
                "II. NEW BUSINESS\nA. The request of Ann Roe for property located at 3 Example Road.\n")
        got = [(cases.parse_decision_for("item at " + a + ("" if k == 0 else f" ({k + 1})"), a, [(1, page)],
                                         [a, "3 Example Road"], None, k, a + " – Request for rehearing") or {}).get("decision")
               for k in range(2)]
        self.assertEqual(got, ["denied", "granted"])

    def test_motion_ending_in_vote_taken_all_in_favor(self):
        t = ("MOTION: Chair Pine moves that the Zoning Board deny the request for a variance to permit a 1,630 sq. ft. "
             "unit at 9 Sample Street. Mr. Fir duly seconds the motion. Mr. Oak asked a question. Roll call vote taken "
             "– ALL IN FAVOR – unanimous. The variance is denied.")
        r = cases.parse_decision_for("item at 9 Sample Street", "9 Sample Street", [(1, t)], [], None, 0, "Ann Roe")
        self.assertEqual((r["decision"], r["vote"]), ("denied", "unanimous"))
        self.assertTrue(r["quote"].endswith("unanimous."))

    def test_word_agendas_are_read(self):
        import io
        import zipfile
        from nhzba import pdf
        xml = ('<?xml version="1.0"?><w:document xmlns:w="x"><w:body>'
               '<w:p><w:r><w:t>NOTICE OF PUBLIC HEARINGS</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>CASE #1-Z2031-11: Ann Roe &amp; Sam Roe</w:t><w:tab/><w:t>at 5 Sample Road</w:t></w:r></w:p>'
               '<w:p><w:r><w:br w:type="page"/><w:t>Page two</w:t></w:r></w:p></w:body></w:document>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("word/document.xml", xml)
        self.assertTrue(fetch.is_docx(buf.getvalue()))
        self.assertFalse(fetch.is_docx(b"%PDF-1.7"))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.docx"
            path.write_bytes(buf.getvalue())
            pages = pdf.docx_pages(str(path))
        self.assertEqual(len(pages), 2)
        self.assertIn("CASE #1-Z2031-11: Ann Roe & Sam Roe\tat 5 Sample Road", pages[0])
        self.assertEqual(pages[1], "Page two")

    def test_appeals_phrased_as_appealing(self):
        got = cases.parse_request_agenda([(1, "CASE #1-Z2031-11: Ann and Sam Roe, are appealing the decision of the Zoning "
                                                "Administrator that site work at 34 Sample Road, Map 2, Lot 16 was permitted.\n")],
                                         "2031-01-01")
        self.assertEqual((got[0]["case_no"], got[0]["address"]), ("Z2031-11", "34 Sample Road"))
        self.assertEqual(cases.request_kind(got[0]["relief"]), "appeal")

    def test_continuance_grants_rehearing_motions_and_affirmative_votes(self):
        P = [(1, "CASE #1-Z2031-11: Roe appeal. The Board voted to grant the Appellants’ request to continue the case "
                 "to October 23.\n")]
        self.assertEqual(cases.parse_decision_for("Z2031-11", None, P, [], None, 0, "CASE #1-Z2031-11")["decision"],
                         "continued")
        P = [(1, "The Board discussed a motion for rehearing of the denial in: CASE #1-Z2031-14: Sample Trust appeal "
                 "of the decision at 3 Sample St. Following discussion, Fir moved and Oak seconded a motion to deny the "
                 "motion. Fir, Oak, Elm, and Ash voted in the affirmative.\n")]
        r = cases.parse_decision_for("Z2031-14", None, P, [], None, 0, "CASE #1-Z2031-14: Sample Trust appeal")
        self.assertEqual((r["decision"], r["vote"]), ("rehearing denied", "4-0"))
        self.assertEqual(cases.roll_call("Fir, Oak, and Elm voted in the affirmative; Ash voted in the negative."), (3, 1))
        self.assertEqual(cases.roll_call("Voted in Favor: Fir, Oak, Elm, Ash, Pine"), (5, 0))
        self.assertEqual(cases.roll_call("Voted in Favor: Fir, Oak Opposed: Elm"), (2, 1))

    def test_dismissed_appeals_and_motions_past_the_cut(self):
        t = ("MOTION: Mr. Fir moves that the Zoning Board of Adjustment decline to take jurisdiction over the appeal "
             "of the Planning Board's decision of September 14, 2031 to approve the Sample subdivision. And further "
             "deny the application for appeal. Ms. Oak duly seconded the motion. Vote taken – all in favor.")
        self.assertEqual(cases._classify(t), "dismissed")
        talk = "Ms. Oak said the garage matches the house. " * 660  # 29,000 characters: the vote falls past the cut
        page = ("Item 2. Ann Roe - Request for a variance at 60 Sample Road.\n" + talk +
                "Fahey moved that the Board grant the variance from Article III, Section 275-22A. The motion is supported "
                "by the following findings of fact: " + "the request meets the criteria. " * 60 +
                "Mr. Pine duly seconded the motion. Vote taken – All in Favor. Unanimous. Motion carries 5-0.\n")
        r = cases.parse_decision_for("item at 60 Sample Road", "60 Sample Road", [(1, page)], [], "275-22A", 0,
                                     "Ann Roe - Request for a variance from Section 275-22A")
        self.assertEqual((r["decision"], r["vote"]), ("granted", "5-0"))

    def test_requests_without_the_word_variance(self):
        t = ("II. OLD BUSINESS\nA. 222 Sample Court Street – Extension Request (LU-31-12)\n"
             "B. The request of Ann Roe (Appellant), for appeal of decision of administrative officials for property "
             "located at 28 Sample Street. Said property is located on Assessor Map 111 Lot 40. (LU-31-114)\n"
             "C. The request of Sample Biologics INC (Owner), for property located at 34 Sample Way whereas relief "
             "is needed to install signs, which requires relief from Section 306.01(d). (LU-31-13)\n"
             "5. Bo Elm for property owned and located at 901 Sample Rd., Tax Map 11, Lot 13 requests from "
             "190-6.3.A/B for expansion of a structure on a nonconforming lot. Case # 33-2031.\n"
             "6. Cy Fir, Trustee, for property owned and located at 1373 Sample Blvd., Tax Map 17, Lot 14 requests an "
             "Administrative Appeal from the Zoning Administrator's decision. Case #11-2031.\n"
             "CASE #25014-Z2031-19: Ann Roe appeals the Zoning Administrator’s interpretation for 28 Sample Rd.\n"
             "Case #21001-Z2031-20: Sample Shops Corp. is requesting a Variance at 225 Sample St.\n")
        got = {c["case_no"]: c["address"] for c in cases.parse_request_agenda([(1, t)], "2031-01-01")}
        self.assertEqual(got, {"LU-31-12": "222 Sample Court Street", "LU-31-114": "28 Sample Street",
                               "LU-31-13": "34 Sample Way", "33-2031": "901 Sample Rd", "11-2031": "1373 Sample Blvd",
                               "Z2031-19": "28 Sample Rd", "Z2031-20": "225 Sample St"})
        from nhzba import service
        self.assertTrue(service._is_extension_request("222 Sample Street – Extension Request (LU-31-12)"))
        self.assertTrue(service._is_extension_request("Ann Roe ... requests a two-year extension of the variances granted"))
        self.assertFalse(service._is_extension_request("Ann Roe requests a variance to allow an extension of a porch"))

    def test_town_number_before_z_case_number(self):
        # "CASE #Z41052-2031-04" (Z on the town's number) is case Z2031-04.
        self.assertTrue(re.search(cases._number_key("Z2031-04"), "CASE #Z41052-2031-04: Ann Roe"))
        self.assertFalse(re.search(cases._number_key("Z2031-04"), "CASE #Z41052-2031-041"))
        self.assertTrue(re.search(cases._number_key("Z2031-05"), "read a proposed decision in Case #Z2031-\n05: Ann Roe"))
        self.assertFalse(re.search(cases._number_key("Z2031-05"), "Case #Z2031-\n055"))
        got = cases.parse_request_agenda([(1, "CASE #Z41052-2031-04: Sample Trust is requesting a Special Exception "
                                                "to allow a second driveway at 13 Sample Road.\n")], "2031-01-01")
        self.assertEqual(got[0]["case_no"], "Z2031-04")

    def test_case_ranges_and_trailing_section_headings(self):
        self.assertTrue(re.search(cases._number_key("Z2031-07"), "CASE #34064-Z2031-07-9: Ann Roe"))
        self.assertFalse(re.search(cases._number_key("Z2031-07"), "Z2031-07-123"))
        got = cases.parse_request_agenda([(1, "CASE #3505-Z2031-06: Sample Trust is requesting a Special Exception to "
                                                "allow a second driveway at 11 Sample Road.\nConsider Request for Rehearing in:\n")],
                                         "2031-01-01")
        self.assertTrue(got[0]["relief"].endswith("11 Sample Road."))

    def test_recommendations(self):
        P = [(1, "(LU-31-122) Dear Property Owner: The Board considered your application for 5 Sample Drive. As a "
                 "result of said consideration, the Board voted to recommend approval, as presented and advertised.")]
        self.assertEqual(cases.parse_decision_for("LU-31-122", None, P, [], None, 0, "Sample LLC")["decision"],
                         "recommended approval")

    def test_matching_by_the_request_wording(self):
        rel = "City of Sample (Owner) “L” Sample Brook Road, Sample Park (Sheet B Lot 2189) requesting special exception"
        page = ("3. Ann Roe (Owner) 12 Example Street requesting a variance. MOTION TO: Deny MOTION BY: Oak VOTE: 5-0\n"
                "4. City of Sample (Owner) “L” Sample Brook Road, Sample Park (Sheet B Lot 2189) requesting special "
                "exception to work in a wetland buffer. MOTION TO: Approve MOTION BY: Fir SECONDED BY: Elm "
                "1. This use is listed in the Table of Uses. VOTE: 5-0\n")
        r = cases.parse_decision_for("item 1", None, [(1, page)], ["12 Example Street"], None, 0, rel)
        self.assertEqual((r["decision"], r["how"]), ("granted", "text"))

    def test_requests_that_start_alike_and_spaced_sections(self):
        page = ("4. Sample Holdings, LLC and 206 Sample Route, LLC - Request for a variance from Article IV, Section "
                "275-28A to allow a retaining wall.\n5. Sample Holdings, LLC and 206 Sample Route, LLC - Request for a "
                "variance from Article IV, Section 275-28A to allow a retaining wall.\nMr. Fir moves that the Board grant "
                "the variance from Section 275-28A. Vote: 5-0\n")
        rel = "Sample Holdings, LLC and 206 Sample Route, LLC - Request for a variance from Article IV, Section 275-28A to allow a retaining wall."
        self.assertIsNone(cases.parse_decision_for("item 1", None, [(1, page)], [], "275-28A", 0, rel))
        page = ("4. Jeff Roe (Owner) – Requests an Equitable Waiver from Section 275-22.A to keep a pool.\n"
                "5. Jeff Roe (Owner) – Requests a variance from Section 275-22.A to build a garage.\n"
                "MOTION by Ms. Oak that the Board grant the equitable waiver requested by Jeff Roe (Owner) to keep a "
                "pool. Vote taken – all in favor.\nMOTION by Mr. Fir that the Board table the variance request of Jeff "
                "Roe (Owner). Vote taken – all in favor.\n")
        f = lambda cn, rel: (cases.parse_decision_for(cn, None, [(1, page)], [], None, 0, rel) or {}).get("decision")
        self.assertEqual(f("item 1", "Jeff Roe (Owner) – Requests an Equitable Waiver from Section 275- 22.A to keep a pool."), "granted")
        self.assertEqual(f("item 2", "Jeff Roe (Owner) – Requests a variance from Section 275-22.A to build a garage."), "continued")
        got = cases.parse_request_agenda([(1, "1. Ann Roe - Request for a variance from Section 275 -21.C (2) to keep "
                                                "an apartment.\n")], "2031-01-01")
        self.assertEqual(got[0]["sections"], "275-21.C (2)")

    def test_joint_motions_typo_chapters_and_withdrawn_twins(self):
        # One motion grants "the variances and special exceptions": both requests are decided.
        page = ("Motion by Mr. Fir to grant the variances and special exceptions requested by Sample, LLC for property "
                "owned and located at 12 Sample Rd, seconded by Ms. Oak. Vote: 4-0-0, all in favor.\n")
        r = cases.parse_decision_for("19b-2031", "12 Sample Rd", [(1, page)], ["19a-2031", "12 Sample Rd"], "",
                                     1, "Sample, LLC - special exception for a dock at 12 Sample Rd")
        self.assertEqual((r["decision"], r["vote"]), ("granted", "4-0"))
        # The agenda's mistyped chapter ("271-22A") against the motion's "275-22A".
        page = ("1. Ann Roe – Request for a variance from Article III, Section 271-22A. Table 1. Table of Dimensional "
                "regulations to install an in-ground pool within 16 feet of the rear setback.\nMs. Roe presents.\n"
                "MOTION by Ms. Oak that the Board grant the variance from Article III, Section 275-22A, Table 1, to permit "
                "an in-ground pool. Mr. Fir duly seconded the motion. Vote taken – All in favor. Motion Carries.\n")
        r = cases.parse_decision_for("item 1", None, [(1, page)], [], "271-22A", 0,
                                     "Ann Roe – Request for a variance from Article III, Section 271-22A. Table 1. Table of "
                                     "Dimensional regulations to install an in-ground pool within 15 feet of the rear setback.")
        self.assertEqual((r["decision"], r["how"]), ("granted", "text"))
        # The second of two like requests, withdrawn under its own heading.
        page = ("3. 21 Sample Street, L.P. – Requests a variance from Section 275-22.A to build a garage.\n"
                "4. 21 Sample Street, L.P. – Requests a variance from Section 275-22.A to build an addition.\n"
                "Chairman Pine stated Application #4 has been withdrawn by the applicant.\n"
                "5. 21 Sample Street, L.P. – Requests a variance from Section 275-23(B) to add a floor.\n"
                "Chairman Pine stated we will now deliberate.\n")
        r = cases.parse_decision_for("item at 21 Sample Street (2)", "21 Sample Street", [(1, page)],
                                     ["21 Sample Street"], "275-22.A", 1,
                                     "21 Sample Street, L.P. – Requests a variance from Section 275-22.A to build an addition.")
        self.assertEqual(r["decision"], "withdrawn")

    def test_revised_requests_colon_votes_and_refusals_to_hear(self):
        page = ("1. Ann Roe – Requests a variance from Section 275-28.A to build a garage 31 feet from a wetland at "
                "49 Sample Dr.\nDeliberations.\nMOTION by Mr. Pine that the Zoning Board of Adjustment deny the request "
                "for a variance to build a garage 31 feet from a wetland at 49 Sample Dr. Ms. Oak duly seconded the "
                "motion. Vote taken – Mr. Pine, Ms. Oak, Mr. Fir and Ms. Ash in favor; Mr. Elm against. 4:1 vote. "
                "Motion carried.\nThe applicant offered a smaller garage.\nMOTION by Mr. Pine that the Zoning Board of "
                "Adjustment approve the variance to build a garage 43 feet from a wetland at 49 Sample Dr. Ms. Oak duly "
                "seconded the motion. Vote taken 5:0 - all in favor. Motion carried.\n")
        r = cases.parse_decision_for("item 1", None, [(1, page)], [], "275-28.A", 0,
                                     "Ann Roe – Requests a variance from Section 275-28.A to build a garage 31 feet from a "
                                     "wetland at 49 Sample Dr.")
        self.assertEqual((r["decision"], r["vote"]), ("denied", "4-1"))
        self.assertEqual(r["also"]["decision"], "granted")
        self.assertIn("43 feet", r["also"]["quote"])
        for t in ("MOTION by Mr. Fir that the Board deny the request to hear the variance applications at 2 Sample "
                  "Road, per our deliberations. Vote taken – all in favor.",
                  "MOTION by Mr. Fir that the Board deny hearing the application on the basis that it is precluded "
                  "by Fisher vs City of Dover. Vote taken - all in favor. Motion carried."):
            self.assertEqual(cases._classify(t), "dismissed")
        self.assertIsNone(cases._colon_vote("The meeting began at 7:30 vote taken later"))

    def test_short_case_references_and_board_continued(self):
        P = [(1, "CASE #25014-Z2031-19: Ann Roe appeals the Zoning Administrator's interpretation.\nAfter discussion, "
                 "Fir moved and Oak seconded a motion to dismiss Case #2031-19 for lack of jurisdiction. All voted in "
                 "favor.\nCases #06028-Z2030-016 & 019. As the Applicants were not prepared to go forward, the Board "
                 "continued the hearing in those cases to April 24, 2031, at 7:00 p.m.\n")]
        r = cases.parse_decision_for("Z2031-19", "28 Sample Rd", P, [], None, 0, "appeal")
        self.assertEqual((r["decision"], r["vote"]), ("dismissed", "unanimous"))
        for cn in ("Z2030-016", "Z2030-019"):
            r = cases.parse_decision_for(cn, "7 Sample Rd", P, [], None, 0, "variance")
            self.assertEqual((r["decision"], r["quote"][-9:]), ("continued", "7:00 p.m."))
        self.assertFalse(re.search(cases._number_key("Z2031-16"), "CASE #1-Z2031-17, 18, 160"))

    def test_section_split_across_lines(self):
        self.assertEqual(cases._section_set("grant the variance from Article III, Section 275-\r\n22A, Table 1"), {"27522a"})
        page = ("MOTION Mr. Fir moves that the Board grant the variance from Article III, Section 275-\r\n22A, Table 1, "
                "to permit a home within 14.5 feet of the front property line at 25 Sample Lane. Vote taken – All in "
                "favor.\nMOTION Mr. Fir moves that the Board grant the from Article III, Section 275-22A, Table 1, to "
                "permit a home within 24.3 feet of the side property line at 25 Sample Lane. Vote taken – All in favor.\n")
        got = [cases.parse_decision_for(cn, "25 Sample Lane", [(1, page)], ["25 Sample Lane"], "275-22A", tw,
                                        "Ann Roe – Request for a variance from Section 275-22A at 25 Sample Lane.")["quote"]
               for cn, tw in (("item at 25 Sample Lane", 0), ("item at 25 Sample Lane (2)", 1))]
        self.assertIn("14.5 feet", got[0])
        self.assertIn("24.3 feet", got[1])

    def test_case_named_inside_a_motion_and_misnamed_addresses(self):
        # The case is named only inside its continuance motion; the next case's grant is not its own.
        page = ("6. Sample Development Corp. at 4 Sample Rd. requests variances.\nThe Board paused to address the Roe "
                "application. Motion by Mr. Fir to continue the application for Roe Family Trust for property owned and "
                "located at 175 Sample Road, Tax Map 17, Lot 20 to the June 4 meeting, seconded by Ms. Oak. Vote: 5-0-0 "
                "all in favor.\nMore talk on the Sample Development plan.\nMotion by Ms. Oak to grant the variances and "
                "special exceptions requested by Sample Development Corp. for property located at 4 Sample Rd., seconded "
                "by Mr. Fir. Vote: 5-0-0 all in favor.\n")
        others = ["4 Sample Rd", "175 Sample Road", "175 Sample Road"]
        r = cases.parse_decision_for("22a-2031", "175 Sample Road", [(1, page)], others, "190-2.3", 0,
                                     "Roe Family Trust at 175 Sample Road requests variances from 190-2.3")
        self.assertEqual((r["decision"], r["vote"]), ("continued", "5-0"))
        # Two agreeing motions name the address; the second belongs to another applicant (a misnamed address).
        page = ("MOTION by Mr. Fir that the Board approve a variance from Section 275-28 to fill approximately 3,814 "
                "square feet of wetland for a 125,000 square-foot facility at 308 Sample Rd. Vote taken – all in favor.\n"
                "MOTION by Ms. Oak that the Board approve the application from Other Road LLC for a variance from Section "
                "275-28 to build a 16,000 square-foot warehouse 9.7 feet from a wetland at 308 Sample Rd. Vote taken – "
                "all in favor.\n")
        r = cases.parse_decision_for("item at 308 Sample Rd", "308 Sample Rd", [(1, page)], [], "275-28", 0,
                                     "Roe LLC – Request for a variance from Section 275-28 to fill approximately 3,814 "
                                     "square feet of wetland for a 125,000 square-foot facility at 308 Sample Rd.")
        self.assertIn("3,814", r["quote"])

    def test_more_motion_wordings(self):
        C = cases._classify
        tail = " Mr. Fir duly seconded the motion. Roll call vote taken - all in favor."
        self.assertEqual(C("Ms. Oak moves that the Zoning Board approves the request for a variance from Section "
                           "275-22A to permit a shed at 15 Sample Road." + tail), "granted")
        self.assertEqual(C("MOTION by Ms. Oak that the Zoning Board of Adjustment allow the request for a variance "
                           "from Section 275-22.A to construct a shed at 10 Sample Rd." + tail), "granted")
        self.assertEqual(C("MOTION by Mr. Pine that the request of Ann Roe for a variance from Section 275-22.A to "
                           "construct a garage at 1 Sample Drive, Zoned R&A. in accordance with these deliberations be "
                           "approved." + tail), "granted")
        self.assertEqual(C("MOTION by Mr. Pine that the request by Ann Roe for a variance in order to continue to "
                           "operate a home business at 11 Sample Rd. be denied." + tail), "denied")
        self.assertEqual(C("MOTION by Mr. Pine that we continue the three variance applications of 21 Sample Street, LP "
                           "to the February 21, 2031 meeting." + tail), "continued")
        self.assertEqual(C("MOTION by Mr. Pine that the applications for an equitable waiver and variance from Ann Roe "
                           "at 8 Sample Court until the July 19, 2031 Zoning Board of Adjustment meeting and this will "
                           "serve as public notice." + tail), "continued")
        # "a variance to allow ..." is the request's wording, not the board's verb.
        self.assertEqual(C("Mr. Pine moves that the request for rehearing of the denial of a variance to allow a 28-unit "
                           "development, be denied per our discussion." + tail), "denied")
        self.assertIsNone(C("Mr. Pine moved to allow the applicant an additional ten minutes, seconded by Ms. Oak. "
                            "The motion passed unanimously, 7-0."))

    def test_blank_decision_forms_and_bracketed_postponements(self):
        form = ("MOTION TO: Approve/ Deny/ Table MOTION BY: SECONDED BY: 1. The Board found that the variance is/isn’t "
                "needed. 2. Substantial justice will/will not be served. Stipulations: Special Conditions: VOTE:\n")
        page = ("4. Sample Investments, LLC (Owner) 115 Sample Boulevard (Sheet 140 Lot 52) requesting variances. PI Zone, "
                "Ward 6. [POSTPONED BY APPLICANT REQUEST TO JUNE 25, 2031 MEETING]\nVOTING MEMBERS: REQUEST #1-2\n" + form +
                "5. Ann Roe (Owner) 67 Sample Road requesting a variance.\nMOTION TO: Approve MOTION BY: Fir SECONDED BY: "
                "Oak 1. The Board found that the variance is needed. VOTE: 4-0 to approve\n")
        r = cases.parse_decision_for("item at 115 Sample Boulevard", "115 Sample Boulevard", [(1, page)], ["67 Sample Road"],
                                     None, 0, "Sample Investments, LLC requesting variances")
        self.assertEqual((r["decision"], r["quote"]), ("continued", "POSTPONED BY APPLICANT REQUEST TO JUNE 25, 2031 MEETING"))
        # A tabled case fills in the verb but not the findings: still a motion to table.
        tabled = form.replace("Approve/ Deny/ Table MOTION BY: SECONDED BY:", "Table MOTION BY: Fir SECONDED BY: Oak").replace(
            "VOTE:", "VOTE: 5-0 to table to the 3/26/2031 meeting")
        r = cases.parse_decision_for("item at 9 Sample Street", "9 Sample Street", [(1, "4. Bo Roe 9 Sample Street "
                                     "requesting a use variance.\n" + tabled)], [], None, 0, "use variance")
        self.assertEqual((r["decision"], r["vote"]), ("continued", "5-0"))
        self.assertTrue(cases._unfilled_form(form))
        self.assertFalse(cases._unfilled_form(form.replace("is/isn’t", "is").replace("will/will not", "will")))

    def test_board_voted_statement_runs_past_section_numbers(self):
        m = cases._VOTED_RE.search("The Board voted to grant the following variances requested as presented:\r\n"
                                   "• 190-6.3.B for replacement of a nonconformity.\r\n• 190-2.4.C(2) for a deck.")
        self.assertTrue(m.group(0).endswith("190-6.3.B for replacement of a nonconformity."))

    def test_postponements_announced_by_applicant(self):
        P = [(1, "Chair Pine said, in case anyone is here for that item, New Business Item #3, 90 Sample River Road, LLC "
                 "was postponed by the applicant to the February meeting.\nOn the Agenda, items 4 and 5, Annette Roe, will be "
                 "postponed until the next meeting, December 20, 2031.\nItem 6 and Item 7. 209 Sample Route, LLC and "
                 "Sample Running – have been postponed to the July 16, 2031, meeting at the request of the applicant.\n")]
        f = lambda cn, addr, others, rel: (cases.parse_decision_for(cn, addr, P, others, None, 0, rel) or {}).get("decision")
        self.assertEqual(f("item at 256 Sample Road", "256 Sample Road", [],
                           "90 Sample River Road, LLC (c/o Sample) - Request for a variance"), "continued")
        self.assertEqual(f("item at 161 Sample Road (2)", "161 Sample Road", ["161 Sample Road"],
                           "Annette Roe – Request for a variance from Section 275-22A"), "continued")
        self.assertEqual(f("item at 137 Sample Center Road", "137 Sample Center Road", [],
                           "209 Sample Route, LLC and Sample Running - Request for a variance"), "continued")
        self.assertEqual(cases.applicant_of("90 Sample River Road, LLC (c/o Sample) - Request"), "90 Sample River Road, LLC")
        self.assertIsNone(cases.applicant_of("12 Main Street - Variance"))

    def test_withdrawal_stated_under_its_own_heading(self):
        P = [(1, "2. Ann Roe – Request for an equitable waiver from Section 275-22.A at 96 Sample Rd.\n"
                 "MOTION by Mr. Oak that the Board grant the equitable waiver requested by Ann Roe from Section 275-22.A at "
                 "96 Sample Road. Mr. Fir duly seconded the motion. Vote taken – all in favor. Motion carried.\n"
                 "3. Ann Roe – Request for a variance from Section 275-22.A for a barn at 96 Sample Rd. Lot 27-1-1.\n"
                 "Mr. Pine stated we withdraw this request for a variance. The chair said it is not needed.\n"
                 "4. Bo Elm – Request for a variance from Section 275-28.A at 45 Sample Way.\n")]
        f = lambda cn, rel: cases.parse_decision_for(cn, "96 Sample Rd", P, ["96 Sample Rd", "45 Sample Way"],
                                                     "275-22.A", 0, rel)
        r = f("item at 96 Sample Rd (2)", "Ann Roe – Request for a variance from Section 275-22.A for a barn")
        self.assertEqual((r["decision"], r["quote"]), ("withdrawn", "Mr. Pine stated we withdraw this request for a variance"))
        self.assertEqual(f("item at 96 Sample Rd", "Ann Roe – Request for an equitable waiver from Section 275-22.A")["decision"],
                         "granted")

    def test_requests_without_address_matched_by_their_own_sections(self):
        P = [(1, "MOTION: Mr. Oak moves that the Zoning Board approve the request for a variance from Article III, "
                 "Section 275-21 F(2)(a) for impacts to the buffer. Mr. Fir duly seconded the motion. Roll call vote "
                 "taken - all in favor. Motion carried 5-0.\nMOTION: Mr. Elm moves that the Sample Spa LLC request for "
                 "a variance from Article III, Section 275-21 B(2)(a)(1) to allow elderly housing be denied. Mr. Oak "
                 "duly seconds the motion. Motion was defeated 3-2.\nMOTION: Ms. Ash moves that the Zoning Board grant "
                 "the request for a variance from Article III, Section 275-21 B(2)(a)(1) to allow elderly housing. "
                 "Mr. Fir duly seconds the motion. Motion carried 3-2.\n")]
        f = lambda secs, night: cases.parse_decision_for(
            "item 1", None, P, [], secs, 0, "Sample Spa, LLC – Request for a variance from Section " + secs,
            night_sections=night)
        r = f("275-21 F(2)(a)", ["275-21 B(2)(a)(1)"])
        self.assertEqual((r["decision"], r["vote"], r["how"]), ("granted", "5-0", "sections"))
        self.assertTrue(r["quote"].startswith("Mr. Oak moves"))
        r = f("275-21 B(2)(a)(1)", ["275-21 F(2)(a)"])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "3-2"))  # the failed motion to deny is passed over
        self.assertIsNone(f("275-21 F(2)(a)", ["275-21 F(2)(a)"]))  # another request that night cites it
        self.assertIsNone(f("275-21 F(2)(a)", None))  # not told what the night's other requests cite
        self.assertEqual(cases._classify("moves that the request by Ann Roe for a variance from Section 275-21B(2)(d) "
                                         "be DENIED as per our deliberations. Mr. Fir duly seconded the motion."), "denied")

    def test_continuance_requested_then_moved(self):
        P = [(1, "Chair Pine explained the applications for Sample 1087, LLC for property owned and located at\r\n"
                 "87 Sample Blvd requested a continuance to the July 9, 2031 meeting.\r\nMotion by Ann Oak to continue "
                 "the application\r\nII. APPLICATIONS\n")]
        rel = "Sample 1087, LLC for property owned and located at 87 Sample Blvd requests variances"
        r = cases.parse_decision_for("23a-2031", "87 Sample Blvd", P, ["23b-2031", "87 Sample Blvd"], None, 0, rel)
        self.assertEqual(r["decision"], "continued")
        # A request alone, with no motion to grant it, decides nothing.
        P2 = [(1, P[0][1].replace("Motion by Ann Oak to continue the application", "The Board discussed it."))]
        self.assertIsNone(cases.parse_decision_for("23a-2031", "87 Sample Blvd", P2, [], None, 0, rel))

    def test_decision_sheet_postponed_item_does_not_take_next_items_motion(self):
        # A blank decision form under a postponed item; the next item's heading runs over two lines.
        P = [(1, "5. Sample Holdings, LLC & Oak Realty, LLC (Owners) Ann Roe (Applicant) 12-14 Sample Street "
                 "(Sheet A Lot 1) requesting a use variance. R30 Zone.\n[POSTPONED INDEFINITELY]\n"
                 "MOTION TO: Approve/ Deny/ Table\nMOTION BY: SECONDED BY:\nVOTE:\n"
                 "6. City of Sample, Fir Door Corporation, Elm Realty Trust, and Ash \nRealty, LLC (Owners) "
                 "Pine Holdings, LLC (Applicant) Sample Parkway requesting special exception.\n"
                 "MOTION TO: Approve\nMOTION BY: Oak SECONDED BY: Fir\n1. This use is listed.\nVOTE: 5-0 to approve\n")]
        r = cases.parse_decision_for("item at 12-14 Sample Street", "12-14 Sample Street", P, [], None, 0,
                                     "requesting a use variance")
        self.assertEqual((r["decision"], r["quote"]), ("continued", "POSTPONED INDEFINITELY"))

    def test_withdrawal_noted_in_a_multi_line_heading(self):
        P = [(1, "1. Sample Homes, LLC (Applicant), Ann Roe, Trustee, Oak Revocable \r\nTrust (Owner) – Requests a "
                 "variance from Article III, Section 275-23.A \r\nin order to build at 33 Sample Rd. \r\nZoned R&A. "
                 "(Continued from June 16, 2031) (Application \r\nwithdrawn by the Applicant)\r\nChair Fir read a letter.\r\n"
                 "2. Sample Homes, LLC (Applicant), Ann Roe, Trustee (Owners) – Requests a variance from Article III, "
                 "Section 275-22.A and Table 1 at 33 Sample Rd.\r\nAttorney Elm was present.\r\n")]
        night = ["item at 33 Sample Rd (2)", "33 Sample Rd"]
        r = cases.parse_decision_for("item at 33 Sample Rd", "33 Sample Rd", P, night, "275-23.A", 0,
                                     "Requests a variance from Article III, Section 275-23.A in order to build")
        self.assertEqual((r["decision"], r["quote"]), ("withdrawn", "(Application withdrawn by the Applicant)"))
        # The other request at the property (another section) was not withdrawn.
        self.assertIsNone(cases.parse_decision_for("item at 33 Sample Rd (2)", "33 Sample Rd", P,
                                                   ["item at 33 Sample Rd", "33 Sample Rd"], "275-22.A", 0,
                                                   "Requests a variance from Article III, Section 275-22.A and Table 1"))

    def test_votes_listed_by_name_with_and_loose_address_twins(self):
        R = cases.roll_call
        self.assertEqual(R("Vote taken. With Ms. Oak, Mr. Fir, Councilor Ash, and Vice Chairman \r\nPine voting to deny, "
                           "and Mr. Elm voting in opposition, the motion carried."), (4, 1))
        self.assertEqual(R("With Mr. Elm voting in opposition, and Acting Chairman Pine, Councilor Ash, Ms. Oak, and "
                           "Mr. Fir voting in favor, the motion to deny carried."), (4, 1))
        self.assertIsNone(R("With all members voting in the affirmative, the amended motion carried."))
        self.assertEqual(cases._VOTE_OF_RE.search("The motion passed with all in favor, 5-0. D. REQUEST").groups(),
                         ("5", "0"))
        self.assertEqual(cases._VOTE_OF_RE.search("The motion passed by a vote of 6-,1, with Mr. Elm opposed").groups(),
                         ("6", "1"))
        # The vote after a long discussion of the motion is its own; the next motion's vote is not.
        talk = "Mr. Fir said the request was reasonable and met each criterion. " * 30
        page = ("DECISION OF THE BOARD Mr. Fir moved to grant the variances for the application as presented and "
                "advertised, seconded by Ms. Oak. " + talk + "The motion passed unanimously, 7-0.\n"
                "B. The request of Ann Roe for property located at 9 Sample Street. Ms. Oak moved to deny the request, "
                "seconded by Mr. Fir. The motion failed by a vote of 3-4.\n")
        r = cases.parse_decision_for("LU-31-115", "15 Sample Street", [(1, "A. The request of Bo Roe for property "
                                     "located at 15 Sample Street (LU-31-115). " + page)], ["LU-31-116"], None, 0, "variance")
        self.assertEqual((r["decision"], r["vote"]), ("granted", "7-0"))
        page2 = page.replace("The motion passed unanimously, 7-0.", "Mr. Elm concurred.")
        r = cases.parse_decision_for("LU-31-115", "15 Sample Street", [(1, "A. The request of Bo Roe for property "
                                     "located at 15 Sample Street (LU-31-115). " + page2)], ["LU-31-116"], None, 0, "variance")
        self.assertNotEqual(r["vote"], "3-4")
        page = ("MOTION by Ms. Oak to deny the rehearing request for 9 Sample Road. Mr. Fir duly seconded the motion. "
                "Roll call vote was taken – ALL IN FAVOR – unanimous. MOTION carries.\n")
        r = cases.parse_decision_for("item at 9 Sample Road", "9 Sample Road", [(1, page)], [], None, 0, "rehearing")
        self.assertEqual(r["vote"], "unanimous")
        # The agenda says "Rd", the motions "Road": the k-th motion naming the property still counts.
        page = "".join(f"MOTION by Ms. Oak that the Board deny the request for a variance from Section 275-22.A to permit "
                       f"{what} at 33 Sample Road. Vote taken – all in favor.\n"
                       for what in ("91 feet of frontage", "1.0 acre", "a 19.5 foot setback"))
        got = [cases.parse_decision_for(f"item at 33 Sample Rd ({k})", "33 Sample Rd", [(1, page)], ["33 Sample Rd"],
                                        "275-22.A", k - 1, "Request for a variance from Section 275-22.A")["quote"]
               for k in (2, 3)]
        self.assertIn("1.0 acre", got[0])
        self.assertIn("19.5 foot", got[1])

    def test_extensions_and_applicant_names(self):
        page = ("Chair Pine stated applications for Ann B. Roe and Sample Burgers, LLC had both requested continuances. "
                "Motion by Mr. Fir to continue the applications for Ann B. Roe and Sample Burgers, LLC to the October 1, "
                "2031 meeting, seconded by Ms. Oak. Vote: 5-0-0 all in favor. Chair Pine stated the application for "
                "Jane Q. Example Revocable Trust had been withdrawn.\n"
                "Motion by Mr. Fir to extend the variance granted for John Roe for property at 60 Sample Road to "
                "September 6, 2032, seconded by Ms. Oak. Vote: 5-0-0 all in favor.\n")
        P = [(1, page)]
        f = lambda relief: (cases.parse_decision_for("item 1", None, P, [], None, 0, relief) or {}).get("decision")
        self.assertEqual(f("Ann B. Roe for property owned and located at 106 Sample Rd, Tax Map 1, Lot 2"), "continued")
        self.assertEqual(f("Sample Burgers, LLC for property owned and located at 5 Sample St"), "continued")
        self.assertEqual(f("Jane Q. Example Revocable Trust of 2007 for property owned and located at 45 Sample Rd"),
                         "withdrawn")
        self.assertIsNone(f("Other Person for property owned and located at 9 Sample St"))
        self.assertIsNone(cases.applicant_of("12 Main Street - Variance"))
        r = cases.parse_decision_for("item at 60 Sample Road", "60 Sample Road", P, [], None, 0, "John Roe for property")
        self.assertEqual((r["decision"], r["vote"]), ("extension granted", "5-0"))

    def test_city_agenda_lot_numbers_and_letterhead(self):
        t = ("3. Ann Roe (Owner) 22-44 Sample Boulevard (Sheet I Lots 32-33) requesting use variance from Land Use "
             "Code Section 190-15. GB Zone, Ward 1.\n"
             "4. Sample Realty Trust (Owner) 84 Sample Street (Sheet 102 Lot \n"
             "4) requesting the following variances from Land Use Code Section 190-16: 1) to exceed height.\n"
             "5. Jo & Al Roe (Owners) 33 \nExample Street (Sheet 21 Lot 26) requesting the following: \n"
             "Planning & Zoning 555-3090\nFax 555-3119\nWEB www.example.gov\n"
             "1) Use Variance from Land Use Code Section 190-36 (B), to allow child care.\n"
             "OTHER BUSINESS:\n1. Review of Motion for Rehearing:\n2. Approval of Minutes.\n")
        got = [c["address"] for c in cases.parse_request_agenda([(1, t)], "2031-01-01")]
        self.assertEqual(got, ["22-44 Sample Boulevard", "84 Sample Street", "33 Example Street"])

    def test_named_votes_and_parcel_prefixed_numbers(self):
        page = ("CASE #38002-Z2031-14: Sample Trust appeals the decision of the Zoning Administrator at 38 Sample St. "
                "After discussion, it was moved by Oak, seconded by Pine to deny without prejudice the appeal for the "
                "reasons in the written decision.\nNext the Board took up deliberations in:\n"
                "CASE #24060-Z2031-13: Ann Roe is requesting a Variance from Section 504.1.C at 65 Sample St.\n"
                "After discussion, it was moved by Fir and seconded by Elm, to grant the request for a variance.\n"
                "Voted in Favor: Oak, Elm, Fir, Ash\nOpposed: Pine\nThe Board next deliberated upon:\n"
                "CASE #22023-Z2031-15: Jo Roe is requesting a Special Exception at 10 Sample St.\n"
                "Following discussion, it was moved by Ash, seconded by Fir, to grant the special exception.\n"
                "Voted in Favor: All Opposed: None\n"
                "CASE #47073-Z2031-16: Al Roe asked the Board to continue his case. The Board agreed to table the case "
                "on the condition that the applicants cover the costs of new notice.\n"
                "CASE #34064-Z2031-19: Request for rehearing. Oak moved that the Board deny the request for rehearing. "
                "Oak, Pine, and Fir voted in favor.\n")
        P = [(1, page)]
        nums = ["Z2031-14", "Z2031-13", "Z2031-15", "Z2031-16", "Z2031-19"]
        f = lambda n: (lambda r: r and (r["decision"], r["vote"]))(
            cases.parse_decision_for(n, None, P, [o for o in nums if o != n]))
        self.assertEqual(f("Z2031-14"), ("denied", None))
        self.assertEqual(f("Z2031-13"), ("granted", "4-1"))
        self.assertEqual(f("Z2031-15"), ("granted", "unanimous"))
        self.assertEqual(f("Z2031-16"), ("continued", None))
        self.assertEqual(f("Z2031-19"), ("rehearing denied", "3-0"))

    def test_seconded_a_motion_and_being_continued(self):
        page = ("The Board noted that CASE #34014-Z2031-16: Sample Corporation was being continued to November 20 as "
                "the Applicant had requested a full board.\n"
                "CASE #05075-Z2031-24: Ann Roe requested a special exception at 5 Sample Rd. Following discussion, "
                "Oak moved and Pine seconded a motion to approve the requested special exception on the grounds set "
                "forth in the written decision. All voted in favor.\n")
        P = [(1, page)]
        r = cases.parse_decision_for("Z2031-24", None, P, ["Z2031-16"])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "unanimous"))
        r = cases.parse_decision_for("Z2031-16", None, P, ["Z2031-24"])
        self.assertEqual(r["decision"], "continued")

    def test_negated_grants(self):
        C = cases._classify
        self.assertEqual(C("MOTION by Chairman Pine that the Zoning Board of Adjustment pursuant to RSA 677:3 finds no good "
                           "reason that exists to grant the rehearing requested by the applicant. Motion carried 4-0."),
                         "rehearing denied")
        self.assertEqual(C("Mr. Pine moved not to grant the variance. Motion carried 5-0."), "denied")
        self.assertEqual(C("Mr. Pine moved to grant the variance, which does not alter the neighborhood. Vote: 5-0"),
                         "granted")
        self.assertEqual(C("Mr. Pine, who was not present last month, moved to grant the variance. Vote: 5-0"), "granted")

    def test_web_agenda_repeating_items(self):
        page = ("1. AGENDA\n Documents:\n AGENDA.PDF\n"
                "9. 59 SAMPLE STREET - VARIANCE\n Documents:\n VARIANCE PACKET - 59 SAMPLE STREET.PDF\n"
                "10. 2 EXAMPLE CIRCLE - VARIANCE\n"
                "9. 59 SAMPLE STREET - VARIANCE\n Documents:\n VARIANCE PACKET - 59 SAMPLE STREET.PDF\n"
                "10. 2 EXAMPLE CIRCLE - VARIANCE\n Documents:\n VARIANCE PACKET - 2 EXAMPLE CIRCLE.PDF\n"
                "11. 29 OTHER STREET - VARIANCE\n")
        got = [c["case_no"] for c in cases.parse_request_agenda([(1, page)], "2025-10-07")]
        self.assertEqual(got, ["item at 59 SAMPLE STREET", "item at 2 EXAMPLE CIRCLE", "item at 29 OTHER STREET"])

    def test_act_favorably(self):
        self.assertEqual(cases._classify("made a motion that the Board act favorably on this application. Vote: 5-0-0"),
                         "granted")
        self.assertEqual(cases._classify("made a motion to act unfavorably on the petition. Vote: 4-1"), "denied")


class FileListing(unittest.TestCase):
    def test_dated_link_list(self):
        from nhzba.adapters import file_listing
        page = ('<h2>\nOctober 27, 2031\n</h2><article><a href="https://files.example.gov/a/10-27 Meeting/AG.pdf">Agenda</a>'
                '<a href="/x/min.pdf">Meeting Minutes</a><a href="https://video.example.com/v">Meeting Video</a>'
                '<a href="data:text/calendar,x">Add to calendar</a></article>'
                '<h2>October 20, 2031</h2><a href="https://files.example.gov/b/LOD.pdf">Letters of Decision</a>')
        rows = file_listing.parse_page(page, "https://www.example.gov/boa",
                                       {"letters of decision": "decision", "minutes": "minutes", "agenda": "agenda"})
        self.assertEqual([(r[0], r[1]) for r in rows],
                         [("2031-10-27", "agenda"), ("2031-10-27", "minutes"), ("2031-10-20", "decision")])
        self.assertEqual(rows[0][2], "https://files.example.gov/a/10-27%20Meeting/AG.pdf")
        self.assertEqual(rows[1][2], "https://www.example.gov/x/min.pdf")


    def test_years_beyond_max_pages_are_not_marked_listed(self):
        from nhzba.adapters import file_listing
        pages = {y: (f'<h2>May 5, {y}</h2><a href="https://files.example.gov/{y}/AG.pdf">Agenda</a>').encode()
                 for y in (2031, 2030, 2029)}
        order = [2031, 2030, 2029]
        entry = {"id": "listtest", "name": "Example", "meetings": {
            "url": "https://www.example.gov/boa", "kinds": {"agenda": "agenda"}, "max_pages": 2}}
        real = fetch.get
        fetch.get = lambda url, **kw: (pages[order[int(url.rsplit("=", 1)[1]) if "=" in url else 0]],
                                       "text/html", url)
        try:
            with self.assertRaises(LookupError):
                file_listing.list_year(entry, 2027)
        finally:
            fetch.get = real
        listed = {r["year"] for r in cache.query("SELECT year FROM listings WHERE town='listtest'")}
        self.assertEqual(listed, {2031})  # 2030 was only partly seen; 2027-2029 never reached


class VisionCards(unittest.TestCase):
    PAGE = ('<span id="MainContent_lblLocation">14 QUARRY BROOK RD</span><span id="MainContent_lblMblu">41/  7/  /  /</span>'
            '<span id="MainContent_lblGenOwner">SAMPLE FAMILY TRUST</span><span id="MainContent_lblZone">SRB</span>'
            '<span id="MainContent_lblLndSize">0.42</span><span id="MainContent_ctl02_lblYearBuilt">1962</span>'
            '<table id="MainContent_ctl02_grdSub"><tr><th>Code</th><th>Description</th><th>Gross Area</th></tr>'
            '<tr><td>BAS</td><td>First Floor</td><td>1,650</td></tr><tr><td>FOP</td><td>Porch, Open</td><td>290</td></tr>'
            '<tr><td>UBM</td><td>Basement, Unfinished</td><td>1,650</td></tr><tr><td>WDK</td><td>Deck, Wood</td><td>240</td></tr>'
            '<tr><td>UST</td><td>Utility, Storage, Unfinished</td><td>120</td></tr><tr><td></td><td></td><td>3,950</td></tr></table>'
            '<table id="MainContent_ctl01_grdSales"><tr><th>Owner</th><th>Sale Price</th><th>Sale Date</th></tr>'
            '<tr><td>EXAMPLE PERSON</td><td>$250,000</td><td>05/01/2015</td></tr></table>'
            '<table id="MainContent_ctl02_grdCns"><tr><th>Field</th><th>Description</th></tr>'
            '<tr><td>Style:</td><td>Cape</td></tr></table>')

    def test_parse_card_leaves_owner_out(self):
        from nhzba.adapters import vision
        c = vision.parse_parcel(self.PAGE)
        self.assertEqual(c["location"], "14 QUARRY BROOK RD")
        self.assertEqual(c["zone"], "SRB")
        self.assertEqual(c["building_sub_areas"][1]["Gross Area"], "290")
        self.assertEqual(c["construction"], {"Style": "Cape"})
        self.assertEqual(c["buildings_detail"][0]["year_built"], "1962")
        self.assertNotIn("SAMPLE FAMILY TRUST", json.dumps(c))
        self.assertNotIn("EXAMPLE PERSON", json.dumps(c))  # sales history without names
        self.assertEqual(c["sales"], [{"Sale Price": "$250,000", "Sale Date": "05/01/2015"}])

    def test_footprint_from_sub_areas(self):
        from nhzba.adapters import vision
        fp = vision.parse_parcel(self.PAGE)["footprint_from_sub_areas"]
        self.assertEqual(fp["sf"], 1940)  # first floor + roofed porch; basement and deck left out
        self.assertEqual(len(fp["excluded"]), 2)
        self.assertEqual(fp["not_classified"], ["UST Utility, Storage, Unfinished 120 sf"])

    def test_map_lot_variants(self):
        from nhzba.adapters import vision
        self.assertEqual(vision._mblu_variants("12-54"), ["12/  54", "012/  054", "0012/  0054"])


class VideoLinks(unittest.TestCase):
    def test_video_is_a_link_with_steps_for_that_date(self):
        from nhzba import service
        got = service.get_meeting_document("windham", "2031-10-27", "video")
        self.assertTrue(got["video"]["url"].startswith("https://"))
        self.assertIn('"10-27-2031 Zoning Board Meeting"', got["steps"][0])
        self.assertTrue(any("Download Video" in s for s in got["steps"]))
        self.assertTrue(any("paste it here" in s and got["video"]["video_link_prefix"] in s for s in got["steps"]))
        self.assertIn("paste its link", got["ask_user"])
        got = service.get_meeting_document("windham", "2031-03-04", "video")
        self.assertIn('"3-4-2031 Zoning Board Meeting"', got["steps"][0])  # no leading zeros
        self.assertIn(got["video"]["url"], got["steps"][0])
        self.assertTrue(any(got["video"]["older"] in s for s in got["steps"]))
        self.assertIn("does not search or download", got["note"])


class PublicRegistry(unittest.TestCase):
    ADAPTERS = {"meetings": {"civicplus_agendacenter", "file_listing"},
                "archives": {"civicclerk", "civicplus_documentcenter"},
                "ordinance": {"pdf_ordinance", "ecode360"},
                "property_cards": {"vision", "manual"}}

    def test_every_public_entry(self):
        files = sorted((ROOT / "server/registry/towns").glob("*.json"))
        self.assertEqual([f.stem for f in files], ["bedford", "hanover", "nashua", "portsmouth", "rye", "windham"])

        def urls(o):
            if isinstance(o, dict):
                for v in o.values():
                    yield from urls(v)
            elif isinstance(o, list):
                for v in o:
                    yield from urls(v)
            elif isinstance(o, str) and "://" in o:
                yield o
        for f in files:
            e = json.loads(f.read_text())
            with self.subTest(town=f.stem):
                self.assertEqual(e["id"], f.stem)
                for k in ("name", "county", "last_verified", "zba_page", "meetings", "ordinance", "property_cards"):
                    self.assertIn(k, e)
                self.assertRegex(e["last_verified"], r"^\d{4}-\d{2}-\d{2}$")
                self.assertIn(e["meetings"]["adapter"], self.ADAPTERS["meetings"])
                for a in e["meetings"].get("archives", []):
                    self.assertIn(a["adapter"], self.ADAPTERS["archives"])
                self.assertIn(e["ordinance"]["adapter"], self.ADAPTERS["ordinance"])
                self.assertIn(e["property_cards"]["adapter"], self.ADAPTERS["property_cards"])
                for u in urls(e):
                    self.assertTrue(u.startswith("https://"), u)
                y = e["meetings"].get("years") or []
                self.assertTrue(len(y) == 2 and (y[1] is None or y[0] <= y[1]))


if __name__ == "__main__":
    unittest.main()


class DecidedAgain(unittest.TestCase):
    def test_final_decision_with_a_later_one_is_flagged(self):
        from nhzba import service
        town = registry.require("portsmouth")["id"]
        rows = [("LU-31-9", "2031-04-22", "granted"), ("LU-31-9", "2031-05-20", "continued"),
                ("LU-31-9", "2031-06-17", "granted"), ("item at 1 Sample Avenue", "2031-04-22", "granted"),
                ("item at 1 Sample Avenue", "2031-06-17", "denied")]
        for cn, dt, d in rows:
            cache.execute("INSERT OR REPLACE INTO cases(town, case_no, meeting_date, address, decision, extracted_by) "
                          "VALUES(?,?,?,?,?,?)", (town, cn, dt, "1 Sample Avenue", d, "pattern"))
        saved = service._index_agendas, service._meeting_adapter
        service._index_agendas, service._meeting_adapter = (lambda *a: None), (lambda *a: None)
        try:
            out = service.search_zba_cases("portsmouth", frm="2031-01-01", to="2031-12-31", with_decisions=False)
        finally:
            service._index_agendas, service._meeting_adapter = saved
            cache.execute("DELETE FROM cases WHERE meeting_date LIKE '2031-%'")
        got = {(r["case_no"], r["meeting_date"]): r.get("also_decided_later") for r in out["cases"]}
        self.assertEqual(got[("LU-31-9", "2031-04-22")], ["2031-05-20", "2031-06-17"])
        self.assertIsNone(got[("LU-31-9", "2031-05-20")])  # a continuance is expected to have a later decision
        self.assertIsNone(got[("LU-31-9", "2031-06-17")])
        self.assertIsNone(got[("item at 1 Sample Avenue", "2031-04-22")])  # no case number to tie them


class DeliberativeSessions(unittest.TestCase):
    def test_minutes_attached_to_an_agenda_are_not_its_items(self):
        P = [(1, "ZONING BOARD OF ADJUSTMENT\nAGENDA\nAugust 28, 2031\nPublic hearings:\n"
                 "CASE #34064-Z2031-11: Ann Roe, property owner of record, is requesting a variance from Section 405.8 "
                 "at 16 Sample Lane, Tax Map 34, Lot 64 in the SR-2 District.\nApprove Minutes of 7/31/2031.\n"),
             (2, "ZONING BOARD OF ADJUSTMENT\nMinutes of July 31, 2031\nMembers Present: Oak (Chair), Fir, Elm\n"
                 "The Board commenced deliberations in the following case:\nCASE #1025-Z2031-10: Sample Trust, property "
                 "owner of record, is requesting a variance from Section 507.2 at 55 Sample Road.\nFollowing discussion, "
                 "it was moved by Oak, seconded by Fir, to grant the requested variance.\nVoted in favor: Oak, Fir, Elm\n")]
        self.assertEqual([c["case_no"] for c in cases.parse_agenda(P, meeting_date="2031-08-28")], ["Z2031-11"])
        r = cases.parse_decision_for("Z2031-10", None, [P[1]])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "3-0"))  # "Voted in favor:" in lower case

    def test_later_mentions_of_non_year_case_numbers(self):
        from nhzba import service
        town = registry.require("portsmouth")["id"]
        cache.execute("INSERT OR REPLACE INTO cases(town, case_no, meeting_date, address, extracted_by) VALUES(?,?,?,?,?)",
                      (town, "LU-31-27", "2031-04-15", "1 Sample Avenue", "pattern"))
        cache.execute("INSERT OR REPLACE INTO documents(id, url, town, kind, meeting_date) VALUES(?,?,?,?,?)",
                      (90001, "https://example.org/m.pdf", town, "minutes", "2031-05-20"))
        cache.store_pages(90001, ["The Board voted to deny the request for rehearing of LU-31-27."], "text")
        # A saved document with no kind (an action sheet) on the same date sorts without error.
        cache.execute("INSERT OR REPLACE INTO documents(id, url, town, kind, meeting_date) VALUES(?,?,?,?,?)",
                      (90002, "https://example.org/as.pdf", town, None, "2031-05-20"))
        cache.store_pages(90002, ["Rehearing request (LU-31-27): denied."], "text")
        saved = service._index_agendas, service._meeting_adapter
        service._index_agendas, service._meeting_adapter = (lambda *a: None), (lambda *a: None)
        try:
            out = service.search_zba_cases("portsmouth", frm="2031-01-01", to="2031-12-31", with_decisions=False)
        finally:
            service._index_agendas, service._meeting_adapter = saved
            cache.execute("DELETE FROM cases WHERE meeting_date LIKE '2031-%'")
        self.assertEqual([(x["meeting_date"], x["kind"]) for x in out["also_mentioned"]["LU-31-27"]],
                         [("2031-05-20", None), ("2031-05-20", "minutes")])

    def test_decision_in_minutes_attached_to_a_later_agenda(self):
        from nhzba import service
        town = registry.require("hanover")["id"]
        cache.execute("INSERT OR REPLACE INTO cases(town, case_no, meeting_date, address, relief, extracted_by) "
                      "VALUES(?,?,?,?,?,?)", (town, "Z2031-17", "2031-10-22", "12 Sample Rd",
                                              "CASE #18020-Z2031-17: Ann Roe is requesting a Variance from Section 405.8.C "
                                              "and an Equitable Waiver at 12 Sample Rd.", "pattern"))
        cache.execute("INSERT OR REPLACE INTO documents(id, url, town, kind, meeting_date) VALUES(?,?,?,?,?)",
                      (90003, "https://example.org/ag.pdf", town, "agenda", "2031-11-19"))
        cache.store_pages(90003, ["ZONING BOARD OF ADJUSTMENT\nAGENDA\nNovember 19, 2031\nApprove Minutes of 10/29/2031\n",
                                  "ZONING BOARD OF ADJUSTMENT\nMinutes of October 29, 2031\nThe Board began deliberations in:\n"
                                  "CASE #18020-Z2031-17: Ann Roe is requesting a Variance and an Equitable Waiver at 12 Sample "
                                  "Rd.\nFollowing discussion, Oak moved and Fir seconded a motion to approve the Equitable "
                                  "Waiver and the Variance requested. All voted in favor.\n"], "text")
        saved = service._index_agendas, service._meeting_adapter
        service._index_agendas, service._meeting_adapter = (lambda *a: None), (lambda *a: None)
        try:
            out = service.search_zba_cases("hanover", frm="2031-01-01", to="2031-12-31")
        finally:
            service._index_agendas, service._meeting_adapter = saved
            cache.execute("DELETE FROM cases WHERE meeting_date LIKE '2031-%'")
        row = [r for r in out["cases"] if r["case_no"] == "Z2031-17"][0]
        self.assertEqual((row["decision"], row["decided_on"], row["minutes"]["page"]), ("granted", "2031-10-29", 2))

    def test_continuance_with_no_mover_in_the_case_section(self):
        P = [(1, "2. Ann & Ed Roe for property owned and located at 40 Sample Rd, Tax Map 5.2, Lot 140 request variances "
                 "from 190-2.4.C(1).\nCase #14-2031.\nMember Oak leaves and Fir reseated.\nMotion to continue the Roe 40 "
                 "Sample Rd, Tax Map 5.2, Lot 140 to the May 21, 2031 \nmeeting.\n3. Ash Trust for property at 1 Sample "
                 "Blvd request variances.\nCase #15-2031.\nMotion by Elm to grant the variances. Vote: 5-0-0.\n")]
        r = cases.parse_minutes_for("14-2031", P)
        self.assertEqual((r["decision"], r["how"]), ("continued", "section"))
        self.assertEqual(cases.parse_minutes_for("15-2031", P)["decision"], "granted")


class TwinRequests(unittest.TestCase):
    REQ = ["Ann Roe – Request for a variance from Article III, Section 275-22A and Table 1 to permit a 28’ x 30’ garage "
           "18.2 feet at its closest point to the front setback where 35 feet is required, at 77 Sample Road, Lot 22-78.",
           "Ann Roe – Request for a variance from Article III, Section 275-22A and Table 1 to permit a 28’ x 30’ garage "
           "11.1 feet at its closest point to the side setback where 25 feet is required, at 77 Sample Road, Lot 22-78."]
    MIN = ("1. " + REQ[0] + "\n2. " + REQ[1] + "\nMr. Fir presented. Motion on Item 1, front setback. MOTION: Mr. Oak moves "
           "that the Zoning Board grant the variance from Article III, Section 275-22A and Table 1, to permit a garage "
           "18.2 feet at its closest point to the front property line where 35 feet is required. Vote: 5-0.\n"
           "Motion on Item 2, side setback. MOTION: Mr. Elm moves that the Zoning Board deny the variance from Article "
           "III, Section 275-22A and Table 1, to permit a garage 11.1 feet at its closest point to the side property "
           "line where 25 feet is required. Vote: 4-1.\n")

    def test_figures(self):
        self.assertEqual(cases._figures("1) lot area 6,000 sq.ft; 5) density. Vote 5-0. Section 275-22.A, a pool 6 feet "
                                        "where 35-feet is required; 20’ x 24’ shed; 23.9% coverage"),
                         {"6000", "6", "35", "20", "24", "23.9"})

    def test_each_request_takes_the_motion_with_its_own_figures(self):
        P = [(1, self.MIN)]
        r1 = cases.parse_twin_by_figures("77 Sample Road", P, self.REQ[0], [self.REQ[1]])
        r2 = cases.parse_twin_by_figures("77 Sample Road", P, self.REQ[1], [self.REQ[0]])
        self.assertEqual((r1["decision"], r1["how"]), ("granted", "figures"))
        self.assertEqual(r2["decision"], "denied")
        self.assertTrue(r2["quote"].startswith("Mr. Elm moves"))

    def test_conflict_and_joint_motions(self):
        other = "MOTION: Mr. Oak moves that the Board grant the variance to permit a garage 11.1 feet from the side where 25 feet is required."
        self.assertTrue(cases.figures_conflict(self.REQ[0], [self.REQ[1]], other))
        self.assertFalse(cases.figures_conflict(self.REQ[1], [self.REQ[0]], other))
        joint = "MOTION: Mr. Oak moves to deny the requests for rehearings for the variance, 11.1 feet where 25 feet is required."
        self.assertFalse(cases.figures_conflict(self.REQ[0], [self.REQ[1]], joint))

    def test_administrative_appeal_wording(self):
        C = cases._classify
        self.assertEqual(C("The Board voted to uphold the appeal of the appellant and overturn the decision of the Code "
                           "Official. Motion: A. Oak"), "granted")
        self.assertEqual(C("Motion by Mr. Oak to uphold the Zoning Administrator's decision. Vote: 5-0"), "denied")
        self.assertEqual(C("MOTION: Mr. Oak moves the Board uphold the decisions of the Building Inspector and Town "
                           "Planner regarding the height. Vote taken – all in favor."), "denied")
        self.assertEqual(C("Motion by Ms. Fir to overturn the Building Inspector's determination. Vote: 4-1"), "granted")
        r = cases.parse_decision_for("LU-31-168", None, [(1, "F. The request of Sample Trust for appeal of the administrative "
                                     "decision (LU-31-168) The Board voted to uphold the appeal of the appellant and overturn "
                                     "the decision of the Code Official Motion: A. Oak; Second: B. Fir.\nG. The request of "
                                     "Sample Trust for a variance (LU-31-168) The Board voted to deny the request.\n")])
        self.assertEqual(r["decision"], "granted")
        q = cases._from_sentence_start("The vote. Mr. Oak moved that the Board grant it.", 14, "Oak moved that the Board grant it.")
        self.assertEqual(q, "Mr. Oak moved that the Board grant it.")


class OwnHeading(unittest.TestCase):
    REQ = ["Sample Office Park LLC – Request for a variance from Article III, Section 275-22.A and Table 1, footnote 17, "
           "in order to construct a third floor addition where only two floors are allowed at 2 Sample Lane, Lot 10-23-9.",
           "Sample Office Park LLC – Request for a variance from Article III, Section 275-22.A and Table 1, footnote 17, "
           "in order to construct a building addition resulting in a structure with a 41,700 sq. ft. footprint where "
           "only 25,000 sq. ft. is allowed at 2 Sample Lane, Lot 10-23-9."]
    MIN = [(1, "2. " + REQ[0] + "\nMr. Fir presented.\nMOTION by Mr. Oak to move into deliberations on this variance "
               "application. Vote taken – all in favor. Motion carried 5-0.\n1. Granting the variance would not be "
               "contrary to the public interest.\nMOTION by Mr. Oak that the Zoning Board of Adjustment approve the "
               "request for a variance to build a third-floor addition where only 2-floors are allowed as per our "
               "deliberations. Ms. Elm duly seconded the motion. Roll call vote taken – all in favor. Motion carried 4-0.\n"),
           (2, "3. " + REQ[1] + "\nMr. Fir presented.\nMOTION by Mr. Elm that the Zoning Board approve a variance from "
               "Article III, Section 275-22.A to construct a building addition resulting in a structure with a 41,700 "
               "sq. ft. footprint where only 25,000 sq. ft. is allowed at 2 Sample Lane. Vote taken – all in favor. "
               "Motion carried 5-0.\n")]

    def test_motion_under_own_heading(self):
        r = cases.parse_by_own_heading("2 Sample Lane", self.MIN, self.REQ[0], [self.REQ[1]])
        self.assertEqual((r["decision"], r["page"], r["how"], r["vote"]), ("granted", 1, "heading", "4-0"))
        self.assertIn("third-floor addition", r["quote"])

    def test_sibling_figures_are_not_taken(self):
        # The second request's heading leads to a motion with its own figures, but the first's
        # wording is closest to heading 2 only; a motion stating the sibling's figures is refused.
        P = [(1, "2. " + self.REQ[0] + "\nMOTION by Mr. Elm that the Zoning Board approve a variance for a structure "
                 "with a 41,700 sq. ft. footprint where only 25,000 sq. ft. is allowed. Vote taken – all in favor.\n")]
        self.assertIsNone(cases.parse_by_own_heading("2 Sample Lane", P, self.REQ[0], [self.REQ[1]]))


class ApplicantWithOwner(unittest.TestCase):
    def test_joint_continuance_names_the_applicant_only(self):
        req = ["Samplefuel Corporation (Applicant), Two Sample Road, LLC (Owner) – Request a variance from Article III, "
               "Section 275-21.A(1) in order to permit a fueling station at 2 Sample Road, Lot 28-20.",
               "Samplefuel Corporation (Applicant), Two Sample Road, LLC (Owner) – Request a variance from Article IV, "
               "Section 275-28.A in order to permit a retaining wall at 2 Sample Road, Lot 28-20."]
        P = [(1, "5. " + req[0] + "\nAttorney Fir presented.\n6. " + req[1] + "\nAttorney Fir presented.\n"),
             (2, "MOTION by Mr. Oak that the Zoning Board of Adjustment continue the hearing on the two Samplefuel "
                 "Corporation variance request applications to the April 15, 2031 meeting. Seconded by Ms. Elm. Vote "
                 "taken - all in favor. Motion carried.\nNew Business: None\n")]
        others = ["item at 2 Sample Road", "2 Sample Road", "item at 2 Sample Road (2)"]
        for cn, sec, rel in (("item at 2 Sample Road", "275-21.A(1)", req[0]), ("item at 2 Sample Road (2)", "275-28.A", req[1])):
            r = cases.parse_decision_for(cn, "2 Sample Road", P, others, sec, 0, rel)
            self.assertEqual((r["decision"], r["page"]), ("continued", 2), cn)
            # By the applicant's name alone ("Samplefuel Corporation", not "... (Applicant), Two").
            full = "\n".join(t for _, t in P) + "\n"
            r = cases._by_applicant(full, [(0, 1), (len(P[0][1]) + 1, 2)], rel, sec)
            self.assertEqual((r["decision"], r["how"], r["page"]), ("continued", "applicant", 2), cn)


class BeTabledTo(unittest.TestCase):
    def test_classify(self):
        C = cases._classify
        self.assertEqual(C("MOTION by Mr. Oak that the two applications of Sample Towers 06-\r\n2 LLC and Sample "
                           "Partnership (Applicants), Town of Example (Owner) be tabled to the September 15, 2031 Zoning "
                           "Board of Adjustment meeting. Ms. Elm duly seconded the motion. Vote taken - all in favor."),
                         "continued")
        long_one = ("MOTION by Mr. Oak that the four variance applications of Ann Sample Homes, LLC (Applicant), Ben Roe, "
                    "Trustee, Example Revocable Trust & Cal Fir (Owners), as noticed on the August 18, 2031 Zoning Board of "
                    "Adjustment agenda, be tabled to the next Zoning Board of Adjustment meeting of September 15, 2031. "
                    "Ms. Elm duly seconded the motion. Vote taken - all in favor.")
        self.assertEqual(C(long_one), "continued")

    def test_long_applicant_with_owner(self):
        self.assertEqual(cases.applicant_of("Sample Castle Towers 06-2 LLC & Sample Partnership d/b/a Example Wireless "
                                            "(Applicants), Town of Example (Owner) – Requests a special exception"),
                         "Sample Castle Towers 06-2 LLC & Sample Partnership d/b/a Example Wireless (Applicants), Town of "
                         "Example")


class SeveralRequestsAnnouncements(unittest.TestCase):
    VAR = ("Sample Wireless (Applicant), Roe Trust (Owners) - Requests a variance from Article III, Section 275-22.A & "
           "Table 1 in order to construct a 75 foot tall silo where 35 feet is allowed at 5 Sample Road, Lot 39-45.")
    SE = ("Sample Wireless (Applicant), Roe Trust (Owners) - Requests a special exception from Article VI, Section 275-\r\n"
          "39.B(5) in order to construct a new telecommunications facility within a 75 foot tall silo at 5 Sample Road, "
          "Lot 39-45.")
    P = [(1, "1. " + VAR + "\nAttorney Fir presented.\nChairman Oak stated we will table this agenda item until next "
             "month’s Zoning Board of Adjustment meeting, the date being September 19, 2031 and this announcement will "
             "serve as public notice.\n2. " + SE + "\nAttorney Fir stated we would like to continue that as well. This "
             "application for a Special Exception is tabled to the September 19, 2031 Zoning Board of Adjustment meeting and\r\n"
             "this announcement will serve as public notice.\n3. Ann Elm (Owner) – Requests a variance at 4 Example Circle.\n"
             "MOTION by Chairman Oak that the Board grant a variance to Ann Elm to keep a camper at 4 Example Circle, "
             "with the condition that it would be moved to the right side of the driveway. Mr. Ash duly seconded the "
             "motion. Vote taken - all in favor. Motion carried.\n")]
    OTHERS = ["item at 5 Sample Road", "5 Sample Road", "item at 5 Sample Road (2)", "item at 4 Example Circle",
              "4 Example Circle"]

    def test_each_request_under_its_own_heading(self):
        r = cases.parse_decision_for("item at 5 Sample Road", "5 Sample Road", self.P, self.OTHERS, "275-22.A", 0, self.VAR)
        self.assertEqual(r["decision"], "continued")
        self.assertTrue(r["quote"].startswith("Chairman Oak stated we will table this agenda item until"), r["quote"])
        r = cases.parse_decision_for("item at 5 Sample Road (2)", "5 Sample Road", self.P, self.OTHERS, "275-39.B(5)", 0,
                                     self.SE)
        self.assertEqual(r["decision"], "continued")
        self.assertTrue(r["quote"].startswith("This application for a Special Exception is tabled to"), r["quote"])

    def test_be_moved_to_is_not_a_motion(self):
        r = cases.parse_decision_for("item at 4 Example Circle", "4 Example Circle", self.P, self.OTHERS[:3], None, 0,
                                     "Ann Elm (Owner) – Requests a variance")
        self.assertEqual((r["decision"], r["vote"]), ("granted", "unanimous"))
        self.assertTrue(r["quote"].startswith("MOTION by Chairman Oak that the Board grant"), r["quote"])

    def test_ampersand_or_and_in_applicant(self):
        P = [(1, "4. Ann & Ben Roe (Owner) – Request a Special Exception at 3 Sample Terrace.\n5. Ann & Ben Roe (Owner) – "
                 "Request a Variance from Section 275-18 at 3 Sample Terrace.\nMr. Fir presented.\n"),
             (2, "MOTION by Mr. Oak that the Zoning Board of Adjustment table the two applications of Ann and Ben Roe to "
                 "the next regularly scheduled meeting on Tuesday, September 16, 2031. Seconded by Mr. Elm. Vote taken – "
                 "all in favor. Motion carried.\n")]
        full = "\n".join(t for _, t in P) + "\n"
        r = cases._by_applicant(full, [(0, 1), (len(P[0][1]) + 1, 2)], "Ann & Ben Roe (Owner) – Request a Variance from "
                                "Section 275-18", "275-18")
        self.assertEqual((r["decision"], r["how"], r["page"]), ("continued", "applicant", 2))


class HeadingsListedTogether(unittest.TestCase):
    def H(self, n, sec, what):
        return (f"{n}. Sample Lane Next Gen, LLC and 206 NH Route 101, LLC - Request for a variance from Article III, "
                f"Section {sec} to allow {what}, at 206 NH Route 101, Lots 20-22-14 and 20-22-14-1, Zoned CO.\n")

    def test_agenda_address_with_state_route(self):
        out = cases.parse_agenda([(1, "ZONING BOARD OF ADJUSTMENT AGENDA\nIII. Old Business:\n" +
                                   self.H(1, "275-22A", "a retaining wall within 0 to 20 feet of the front setback") +
                                   self.H(2, "275-22A", "a retaining wall within 9 feet of the rear setback"))],
                                 meeting_date="2031-06-20")
        self.assertEqual([c["case_no"] for c in out], ["item at 206 NH Route 101", "item at 206 NH Route 101 (2)"])

    def test_joint_continuance_and_withdrawal_by_number(self):
        heads = (self.H(1, "275-22A", "a retaining wall within 0 to 20 feet of the front setback") +
                 self.H(2, "275-22A", "a retaining wall within 9 feet of the rear setback"))
        rel = [h.split(". ", 1)[1] for h in heads.strip().split("\n")]
        others = ["item at 206 NH Route 101", "206 NH Route 101", "item at 206 NH Route 101 (2)"]
        P = [(1, heads + "Mr. Fir presented the two requests.\nMOTION by Mr. Oak to continue the two variance requests "
                 "until next month, which is the July 18 meeting. Ms. Elm duly seconded the motion. Vote taken – All in "
                 "favor. Motion Carries.\n")]
        for cn, tw, rl in (("item at 206 NH Route 101", 0, rel[0]), ("item at 206 NH Route 101 (2)", 1, rel[1])):
            r = cases.parse_decision_for(cn, "206 NH Route 101", P, others, "275-22A", tw, rl)
            self.assertEqual((r["decision"], r["vote"]), ("continued", "unanimous"), cn)
        P = [(1, heads + "Vice Chair Oak said we did have two variance requests. My understanding is\nNumber 2 has been "
                 "withdrawn.\n")]
        r = cases.parse_decision_for("item at 206 NH Route 101 (2)", "206 NH Route 101", P, others, "275-22A", 1, rel[1])
        self.assertEqual((r["decision"], r["how"], r["quote"]),
                         ("withdrawn", "item", "My understanding is Number 2 has been withdrawn."))

    def test_i_would_like_to_withdraw(self):
        P = [(1, "1. Ann Roe - Request for a variance from Section 275-22A to allow a shed at 38 Sample Street.\nMs. Roe "
                 "asked can I withdraw without prejudice? Ms. Roe said for the record, I would like to withdraw the "
                 "application without prejudice.\n2. Ben Fir - Request for a variance at 9 Example Lane.\n")]
        r = cases.parse_decision_for("item at 38 Sample Street", "38 Sample Street", P, ["item at 9 Example Lane",
                                     "9 Example Lane"], "275-22A", 0, "Request for a variance from Section 275-22A")
        self.assertEqual(r["decision"], "withdrawn")
        self.assertTrue(r["quote"].startswith("Ms. Roe said for the record, I would like to withdraw the application"))


class AcceptAndMistypedAddress(unittest.TestCase):
    def test_accept_the_request_for_a_variance(self):
        self.assertEqual(cases._classify("MOTION: Mr. Oak moves that the Zoning Board accept the application for a variance "
                                         "from Article IV, Section 275-28 to permit a garage. Vote taken – all in favor. "
                                         "Motion carried 5-0."), "granted")
        self.assertEqual(cases._classify("MOTION by Ms. Elm that the Zoning Board of Adjustment accept the new zoning "
                                         "application and fees. Vote taken - all in favor. Motion carried."), None)

    def test_minutes_with_another_house_number(self):
        rel = ("Ann Sample Roe – Requests a variance from Article III, Section 275-22.A in order to keep an already "
               "existing above ground pool 11.6 feet from the side property boundary where 25 feet is required at 435 "
               "Example St., Lot 43-83, Zoned GR.")
        P = [(1, "2. " + rel.replace("435", "425") + "\nMs. Roe reviewed the criteria.\nMOTION by Mr. Oak that the Zoning "
                 "Board of Adjustment accept the request for a variance from Article III, Section 275-22.A in order to "
                 "keep an already existing above ground pool 11.6 feet from the side property boundary where 25 feet is "
                 "required at 425 Example St. per our deliberations. Mr. Elm duly seconded the motion. Mr. Fir opposed "
                 "Vote taken – 3:1. Motion carried.\n3. Ben Ash – Requests a variance at 9 Sample Lane.\n")]
        r = cases.parse_decision_for("item at 435 Example St", "435 Example St", P, ["item at 9 Sample Lane",
                                     "9 Sample Lane"], "275-22.A", 0, rel)
        self.assertEqual((r["decision"], r["how"]), ("granted", "text"))


class ItemEndsWithItsOwnNumber(unittest.TestCase):
    def test_own_number_does_not_end_the_item(self):
        P = [(2, "II. OLD BUSINESS\nA. The request of Ann Roe for property located at 12 Sample Road whereas relief is "
                 "needed to build a garage (LU-31-12). The Chair said the applicant was not present and then stated that "
                 "it would be postponed to the July meeting.\n"),
             (3, "C. REQUEST TO WITHDRAW The request of Ben Ash for property located at 636 Example Avenue whereas "
                 "relief is needed to add a porch (LU-31-27) - REQUEST TO WITHDRAW\nThe petition had no Quorum and was "
                 "postponed to the July 15th meeting.\nD. The request of Cy Elm for property located at 9 Fir Lane "
                 "(LU-31-30).\n")]
        r = cases.parse_decision_for("item at 636 Example Avenue", "636 Example Avenue", P,
                                     ["item at 12 Sample Road", "12 Sample Road", "item at 9 Fir Lane", "9 Fir Lane"],
                                     "", 0, "")
        self.assertEqual((r["decision"], r["page"]), ("continued", 3))
        self.assertIn("no Quorum", r["quote"])


class NoHouseNumber(unittest.TestCase):
    def test_rte_address_and_motion_denied_tally(self):
        rel = ("Example Fellowship – Application for Appeal from Administrative Decision of the Building Code "
               "Official to issue a Cease and Desist Order, at 445 Rte 101, Lot 31-44-1, Zoned R&A.")
        found = cases.parse_agenda([(1, "3. " + rel + "\n")], meeting_date="2031-01-01")
        self.assertEqual(found[0]["address"], "445 Rte 101")
        P = [(1, "Agenda Item Number 3 – " + rel + "\nTestimony.\nMOTION: Mr. Oak moves that the Zoning Board deny "
                 "the relief of an administrative decision of the Building Code Official at 445 Route 101, Lot "
                 "31-44-1, as per our deliberations. Mr. Elm duly seconded the motion. Roll call vote taken – all in "
                 "favor. Motion denied 4-0.\n")]
        r = cases.parse_decision_for("item at 445 Rte 101", "445 Rte 101", P, [], None, 0, rel)
        self.assertEqual((r["decision"], r["vote"]), ("denied", "4-0"))

    def test_motion_under_the_applicants_heading(self):
        rel = ("Sample Construction Company Inc. (Applicant), Oak Properties, LLC (Owner) – Request for approval of "
               "a variance from Article III, Section 275-21.F to allow a vegetated buffer of 25.9 feet at Example "
               "Drive, Lot 1-18-20, Zoned SI.")
        P = [(15, "2. Ann Roe – Request for a variance at 9 Fir Lane.\nMOTION by Mr. Oak to grant the variance at 9 "
                  "Fir Lane. Vote taken – all in favor. Motion carried 5-0.\n3. " + rel + "\nMr. Ash presented.\n"),
             (27, "MOTION by Ms. Elm to move into deliberations on this variance application. Motion carried 5-0.\n"
                  "1. Granting the variance would not be contrary to the public interest because:\nDiscussion.\n"),
             (31, "MOTION by Mr. Oak that the Zoning Board of Adjustment table the application until the July 21, "
                  "2031 meeting. Mr. Elm duly seconded the motion. Motion carried 5-0.\n5. New Business\n")]
        full, starts = self._joined(P)
        r = cases._by_applicant(full, starts, rel, "275-21.F")
        self.assertEqual((r["decision"], r["page"], r["how"]), ("continued", 31, "applicant"))
        self.assertIn("table the application until the July 21", r["quote"])

    @staticmethod
    def _joined(P):
        full, starts = "", []
        for no, t in P:
            starts.append((len(full), no))
            full += t + "\n"
        return full, starts

    def test_street_and_lot(self):
        a = ("Sample 101, LLC - Request for a variance from Article III, Section 275-21(D) to allow a warehouse use "
             "at NH Route 101, Lots 28-21 & 28-20, zoned CO.")
        b = ("Sample 101, LLC - Request for a variance from Article IV, Section 275-28(A) to permit a building "
             "within 10 feet of the edge of wetland at NH Route 101, Lots 28-21 & 28-20, zoned CO.")
        P = [(9, "Item 3. " + a + "\nItem 4. " + b + "\nPresentation.\n"),
             (24, "MOTION: Mr. Oak moves that the Zoning Board of Adjustment approve Sample 101, LLC request for a "
                  "variance from Article III, Section 275-21(D) to allow a warehouse use at NH Route 101, Lots 28-21 "
                  "& 28-20 per our deliberations. Motion carried 3-2.\n"),
             (25, "MOTION: Mr. Elm moves that the Zoning Board of Adjustment approve the request for a variance from "
                  "Article IV, Section 275-28(A) to permit a building within 10 feet of the edge of the wetland at NH "
                  "Route 101, Lots 28-21 & 28-20, zoned CO. Motion carried 4-1.\n")]
        full, starts = self._joined(P)
        r = cases._by_place(full, starts, b, "275-28(A)")
        self.assertEqual((r["decision"], r["vote"], r["how"], r["page"]), ("granted", "4-1", "place", 25))
        self.assertEqual(cases._by_place(full, starts, a, "275-21(D)")["page"], 24)

    def test_company_named_after_the_property(self):
        self.assertIsNone(re.search(cases._address_key("2 Sample Road"), "the application for 2 Sample \nRoad LLC and"))
        self.assertIsNone(re.search(cases._address_key("2 Sample Road"), "2 Sample Road, LLC - Request"))
        self.assertTrue(re.search(cases._address_key("2 Sample Road"), "at 2 Sample Road, Lot 28-20"))


class PermitNumbersAndVotes(unittest.TestCase):
    def test_permit_number_under_a_repeated_heading(self):
        rel = ("Sample Care (Applicant), Ann Roe Trust (Owner) – Requests a variance from Article IX, Section "
               "275-74.C(2) in order to have a second 44 SF sign where only one 32 SF wall sign is allowed at the "
               "corner of Rte 101 and Example Rd., Lot 20-21-1, Zoned CO. MUNIS #2031-00157")
        head = ("3. Sample Care (Applicant), Ann Roe Trust (Owner) – Requests a variance from Article IX, Section "
                "275-74.C(2) in order to have a second sign where only one 32 square foot wall sign is allowed at "
                "the corner of Route 101 and Example Rd., Lot 20-21-1, Zoned CO. MUNIS #2031-00157\n")
        P = [(10, head + "Mr. Ash presented.\n"),
             (17, "MOTION by Mr. Oak that the Zoning Board of Adjustment approve the application of Sample Care "
                  "requesting a variance from Article IX, Section 275-74.C(2) in order to have a second 32 square "
                  "foot wall sign. Seconded by Ms. Elm. Vote taken. Motion carried, with Ms. Fir and Mr. Ash voting "
                  "in opposition.\nMOTION by Ms. Fir to move out of deliberations on this application. Seconded by "
                  "Mr. Oak. Vote taken – all in favor. Motion carried.\n4. Ben Ash – Requests a variance at 9 Fir "
                  "Lane, MUNIS #2031-00158\n")]
        r = cases.parse_decision_for("item 3", None, P, ["item 2", "item at 9 Fir Lane", "9 Fir Lane"],
                                     "275-74.C(2)", 0, rel)
        self.assertEqual((r["decision"], r["vote"], r["page"], r["how"]), ("granted", None, 17, "named"))

    def test_granted_in_part(self):
        self.assertEqual(cases._classify("Following discussion, Oak moved and Elm seconded a motion to affirm in part "
                                         "and to reverse and remand in part the Zoning Administrator’s decision. All "
                                         "voted in favor."), "granted in part")
        self.assertEqual(cases._classify("Motion by Ms. Oak to grant in part and deny in part the variance requests. "
                                         "Motion carried 5-0."), "granted in part")

    def test_tallies(self):
        for t, v in (("MOTION by Mr. Oak to grant the variance. Mr. Elm duly seconded the motion. Vote taken – 4-1, "
                      "Mr. Ash in opposition. Motion carries.", "4-1"),
                     ("MOTION by Mr. Oak to grant the variance. Mr. Elm duly seconded the motion. Vote taken – 3 were "
                      "in favor, Chairman Ash voted against. 3:1 Motion carried.", "3-1"),
                     ("MOTION by Mr. Oak to grant the variance. Mr. Elm seconded. Voted in Favor: All Opposed: None "
                      "Approved 10/22/2031", "unanimous"),
                     ("MOTION by Mr. Oak to grant the variance. Seconded by Ms. Elm. Vote taken. Motion carried, with "
                      "Ms. Fir voting in opposition.", None),
                     ("MOTION: Mr. Oak moves to grant the variance. Ms. Elm seconded the motion. Motion carries, 5-0.",
                      "5-0"),
                     ("MOTION: Mr. Oak moves that the request for a rehearing be denied. Ms. Elm duly seconded the "
                      "motion. Roll call vote was taken - ALL IN FAVOR – vote is 4 to 1.", "4-1")):
            self.assertEqual(cases._motion_vote(t, 0, t), v, t)


class NoticeList(unittest.TestCase):
    def test_request_listed_under_a_notice(self):
        P = [(30, "MOTION: Mr. Oak moves that the Zoning Board go back into public input. Vote taken – All in favor. "
                  "Motion carried.\nPUBLIC NOTICE: The following application has been postponed to the next Zoning "
                  "Board\nmeeting, August 18th, 2031:\n1. Ann Roe (Applicant & Owner) - Request for a variance from "
                  "Article III, Section 275-21F to permit a home occupation at 12 Sample Road, Lot 39-21, Zoned R&A.\n"
                  "V. Election of Officers\n")]
        r = cases.parse_decision_for("item at 12 Sample Road", "12 Sample Road", P, [], "275-21F", 0, "")
        self.assertEqual((r["decision"], r["page"]), ("continued", 30))
        self.assertIn("following application has been postponed", r["quote"])

    def test_not_after_a_motion(self):
        full = ("The following applications have been withdrawn:\n1. Ben Ash at 9 Fir Lane.\nMOTION by Mr. Oak to "
                "grant the variance at 12 Sample Road. Motion carried 5-0.\n")
        self.assertIsNone(cases._by_notice(full, [(0, 1)], [cases._address_key("12 Sample Road")]))


class DatedCaseNumbers(unittest.TestCase):
    P1 = ("IV. Public Hearing Of Cases:\n"
          "   A. Case No. 03/19/2031-2\n"
          "        Request for variance from LZO Section 5.18F to allow an accessory dwelling unit. The parcel is\n"
          "        located at 9 Sample Hill Drive in the (AR-1) zoning district. Tax Map 3, Lot 116-05, Ann Roe.\n"
          "        Documents:\n\n"
          "               CASE NO. 03-19-2031-2 9 SAMPLE HILL DRIVE.PDF\n\n"
          "   B. Case No. 4.16.2031-1\n"
          "        Request For Variance From LZO 4.3.2.A To Allow A Use. The Parcel Is Located 12 Example\n")
    P2 = ("        Documents:\n\n"
          "               CASE NO. 03-19-2031-2 9 SAMPLE HILL DRIVE.PDF\n\n"
          "   B. Case No. 4.16.2031-1\n"
          "        Request For Variance From LZO 4.3.2.A To Allow A Use. The Parcel Is Located 12 Example\n"
          "        Road In The Agricultural Residential (AR-\n"
          "        1) Zoning District, Map 9, Lot 66-22, Ben Ash (Owner/Applicant).\n"
          " V. Communication And Miscellaneous\n")

    def test_agenda(self):
        found = cases.parse_agenda([(1, self.P1), (2, self.P2)], meeting_date="2031-05-21")
        got = {c["case_no"]: c for c in found}
        self.assertEqual(sorted(got), ["03-19-2031-2", "04-16-2031-1"])
        self.assertNotIn("PDF", got["03-19-2031-2"]["relief"])
        self.assertEqual(got["04-16-2031-1"]["address"], "12 Example Road")
        self.assertEqual(got["04-16-2031-1"]["sections"], "4.3.2.A")
        self.assertIn("Zoning District", got["04-16-2031-1"]["relief"])

    def test_minutes_key(self):
        k = cases._number_key("03-19-2031-2")
        for t, hit in (("CASE NO. 3.19.2031-2", True), ("Case 03/19/2031-2.", True), ("03-19-2031-21", False)):
            self.assertEqual(bool(re.search(k, t)), hit, t)

    def test_no_for_in_street(self):
        m = cases._ADDR_ANY.search("Request For Rehearing Of Case No. 07-15-\n2031-6 For 131 Sample Range Road")
        self.assertEqual(m.group(1), "131 Sample Range Road")


class DeliberationWording(unittest.TestCase):
    def test_procedural_or_not(self):
        for t, proc in (("MOTION by Mr. Oak to move into deliberations on this application.", True),
                        ("MOTION by Mr. Oak to move into\r\ndeliberations.", True),
                        ("MOTION by Mr. Oak to go into non-public/deliberation.", True),
                        ("MOTION by Ms. Elm that the Board table the\r\ndeliberations on this application to the May 16, "
                         "2031 meeting.", False),
                        ("MOTION by Mr. Oak to approve the variance as per our\ndeliberations.", False)):
            self.assertEqual(bool(cases._PROCEDURAL_RE.search(t)), proc, t)


class ItemNumberAnnouncement(unittest.TestCase):
    P = [(1, "Applications:\nChairman Oak stated Applications #1 and #2 have been postponed to the March 21, 2031 Zoning "
             "Board of Adjustment meeting per request of the applicant.\n1. Sample Tower Co. (Applicant) – Requests a "
             "special exception from Section 275-39(B)(5) to construct a facility at 25 Sample Road, Lot 26-1.\n2. Sample "
             "Tower Co. (Applicant) – Requests a variance from Section 275-43(A) to construct a tower 154 feet tall at 25 "
             "Sample Road, Lot 26-1.\n3. Ann Roe (Owner) – Requests a variance from Section 275-22.A to construct a garage "
             "at 21 Example Street.\nMr. Fir presented.\nMOTION by Mr. Oak that the Board grant the variance requested "
             "by Ann Roe at 21 Example Street. Vote taken – all in favor. Motion carried.\n")]
    OTHERS = ["item at 25 Sample Road", "25 Sample Road", "item at 25 Sample Road (2)", "item at 21 Example Street",
              "21 Example Street"]

    def test_by_number(self):
        for cn, rel in (("item at 25 Sample Road", "Sample Tower Co. (Applicant) – Requests a special exception from "
                                                  "Section 275-39(B)(5) to construct a facility"),
                        ("item at 25 Sample Road (2)", "Sample Tower Co. (Applicant) – Requests a variance from Section "
                                                      "275-43(A) to construct a tower 154 feet tall")):
            r = cases.parse_decision_for(cn, "25 Sample Road", self.P, self.OTHERS, None, 0, rel)
            self.assertEqual((r["decision"], r["how"]), ("continued", "item"), cn)
            self.assertIn("Applications #1 and #2 have been postponed", r["quote"])

    def test_heard_at_a_later_meeting_and_digit_led_heading(self):
        P = [(1, "4. 4Sample Homes, LLC (Owner) – Requests a variance from Section 275-22.A to subdivide a lot at 51 "
                 "Sample Road.\n5. Ann Roe (Owner) – Requests a special exception at 12 Example Drive.\nChairman Oak "
                 "stated Items 4 and 5 will be heard at the April 26, 2031 Zoning Board of Adjustment meeting.\n")]
        r = cases.parse_decision_for("item at 51 Sample Road", "51 Sample Road", P, ["item at 12 Example Drive",
                                     "12 Example Drive"], None, 0, "Requests a variance from Section 275-22.A to subdivide")
        self.assertEqual((r["decision"], r["how"]), ("continued", "item"))

    def test_other_numbers_are_not_this_item(self):
        r = cases.parse_decision_for("item at 21 Example Street", "21 Example Street", self.P, self.OTHERS, None, 0,
                                     "Ann Roe (Owner) – Requests a variance from Section 275-22.A to construct a garage")
        self.assertEqual(r["decision"], "granted")


class ContinuanceWording(unittest.TestCase):
    def run_one(self, after, address="6 Sample Drive", others=()):
        P = [(1, f"3. Ann Roe – Requests a variance from Article III, Section 275-21.F.1 at {address}, Lot 22-75-2, "
                 f"Zoned R&A.\n{after}\nNew Business\nMOTION by Chairman Oak to nominate Mr. Fir as Vice Chair. Vote "
                 "taken – all in favor.\nMOTION by Chairman Oak that Ms. Elm be appointed Vice Chairman. Vote taken – all "
                 "in favor.\n")]
        return cases.parse_decision_for("item at " + address, address, P, list(others), None, 0, "Requests a variance")

    def test_forms(self):
        for after, want in [
            ("Chairman Oak indicated this variance request is tabled until December 17, 2031. This announcement serves "
             "as notice.", "is tabled until December 17, 2031."),
            ("Chairman Oak stated the applicants have requested that their application be tabled until the August 16, "
             "2031 Zoning Board of\nAdjustment meeting.", "requested that their application be tabled until the August 16, "
             "2031 Zoning Board of Adjustment meeting."),
            ("Chairman Oak stated this item will be continued to the June 16, 2031 Zoning Board of Adjustment meeting "
             "and this announcement will serve as public notice.", "will be continued to the June 16, 2031 Zoning Board "
             "of Adjustment meeting and this announcement will serve as public notice."),
            ("(Tabled at the request of the applicant).", "Tabled at the request of the applicant"),
            ("(Postponed per applicant request to the March 18, 2031 ZBA meeting.)",
             "Postponed per applicant request to the March 18, 2031 ZBA meeting"),
            ("Chairman Oak indicated this application would be considered tabled until next month and consider this "
             "notice for any abutters.", "would be considered tabled until next month"),
            ("As indicated earlier in the meeting, Ann Roe had requested to table, so her application will not be heard "
             "this evening.", "had requested to table"),
            ("Chairman Oak officially tabled the variance to the October 15, , 2031 Zoning Board meeting and this will "
             "serve as notice to all involved.", "officially tabled the variance to the October 15"),
            ("Mr. Roe said they will ask that this be continued so that they may come back and present to the board.",
             "will ask that this be continued so that they may come back and present to the board.")]:
            r = self.run_one(after)
            self.assertEqual(r["decision"], "continued", after)
            self.assertIn(want, r["quote"], after)
            self.assertTrue(r["quote"][:1].isupper() or r["quote"][:1] == "(", r["quote"])  # from the sentence's start

    def test_joint_motion_for_requests_citing_one_section(self):
        # Two requests cite the same section, so the second would take the second motion; the one
        # motion continues them all.
        P = [(1, "4. Sample Street, LP (Owner) – Requests a variance from Article III, Section 275-22.A to construct a "
                 "garage 16 feet from the side boundary line at 21 Sample Street, Lot 42-60-3.\n5. Sample Street, LP "
                 "(Owner) – Requests a variance from Article III, Section 275-22.A to construct an addition 3 feet from the "
                 "side boundary line at 21 Sample Street, Lot 42-60-3.\nAttorney Fir presented.\n"),
             (2, "MOTION by Mr. Oak that we continue the two variance applications of 21 Sample Street, LP to the "
                 "March 21, 2031 Zoning Board of Adjustment meeting. Mr. Elm duly seconded the motion. Vote taken - all in "
                 "favor. Motion carried.\nNew Business: None\n")]
        others = ["item at 21 Sample Street", "21 Sample Street", "item at 21 Sample Street (2)"]
        for cn, tw in (("item at 21 Sample Street", 0), ("item at 21 Sample Street (2)", 1)):
            r = cases.parse_decision_for(cn, "21 Sample Street", P, others, "275-22.A", tw, "Requests a variance")
            self.assertEqual((r["decision"], r["page"]), ("continued", 2), cn)

    def test_plural_applications_withdrawn(self):
        P = [(1, "3. Ann Roe (Applicant) - Request for a variance from Section 275-22A to permit a garage 7 feet from the "
                 "side property line at 60 Sample Road.\n4. Ann Roe (Applicant) - Request for a variance from Section "
                 "275-22A to permit a garage 5 feet from the rear property line at 60 Sample Road.\nMs. Roe said we will "
                 "withdraw and come back.\nThe applicant withdrew her applications.\n5. Ben Fir (Applicant) - Request for "
                 "a variance at 9 Example Lane.\n")]
        others = ["item at 60 Sample Road", "60 Sample Road", "item at 60 Sample Road (2)", "item at 9 Example Lane",
                  "9 Example Lane"]
        for cn, tw in (("item at 60 Sample Road", 0), ("item at 60 Sample Road (2)", 1)):
            r = cases.parse_decision_for(cn, "60 Sample Road", P, others, "275-22A", tw, "Request for a variance")
            self.assertEqual((r["decision"], r["quote"]), ("withdrawn", "The applicant withdrew her applications."), cn)

    def test_joint_announcement_for_several_requests(self):
        P = [(1, "5. Sample Energy (Owner) – Requests a special exception from Section 275-39.B(5) at 12 Sample Drive, "
                 "Zoned SI.\n6. Sample Energy (Owner) – Requests a variance from Section 275-41.G(2) at 12 Sample Drive, "
                 "Zoned SI.\nChairman Oak stated Applications #5 and #6 listed above are tabled to the April 18, 2031 "
                 "Zoning Board of Adjustment meeting.\nNew Business: None\n")]
        for cn, rel in (("item at 12 Sample Drive", "Requests a special exception from Section 275-39.B(5)"),
                        ("item at 12 Sample Drive (2)", "Requests a variance from Section 275-41.G(2)")):
            r = cases.parse_decision_for(cn, "12 Sample Drive", P, ["item at 12 Sample Drive", "12 Sample Drive",
                                                                     "item at 12 Sample Drive (2)"], None, 0, rel)
            self.assertEqual(r["decision"], "continued", cn)


class MovedInCaseNumber(unittest.TestCase):
    H = ("A. Case No. 05/21/2031-3\nRequest for variance from LZO Section 5.18F to allow an accessory dwelling unit at "
         "9 Sample Hill Drive. Ann Roe.\n")
    N = ("B. Case No. 06/18/2031-1\nRequest for special exception at 12 Example Road. Ben Ash.\nMs. Elm moved in Case "
         "No. 06/18/2031-1 to approve the special exception. Mr. Fir seconded. Vote 5-0.\n")

    def run_one(self, text):
        return cases.parse_decision_for("05-21-2031-3", "9 Sample Hill Drive", [(1, text)], ["06-18-2031-1"], "5.18F",
                                        0, "Request for variance from LZO Section 5.18F")

    def test_forms(self):
        for body, want in [
            ("Mr. Oak moved in Case No. 05/21/2031-3 to allow a variance from LZO Section 5.18F as presented. Ms. Elm "
             "seconded the motion. Vote: 5-0-0. Motion carried.", ("granted", "5-0")),
            ("Mr. Oak moved in Case No. 05/21/2031-3, that the request be denied for failing criterion 5. Ms. Elm "
             "seconded. Vote: 3-2-0. Motion carried.", ("denied", "3-2")),
            ("Mr. Oak moved in Case No. 05/21/2031-3 that the variance be allowed. Ms. Elm seconded. Vote 5-0-0, motion "
             "carried.", ("granted", "5-0")),
            ("Continued from March 19, 2031; Applicant has requested continuance until June 18, 2031.",
             ("continued", None)),
            ("The applicant withdrew this variance request without prejudice, as it is tied to the use that was denied.",
             ("withdrawn", None))]:
            r = self.run_one(self.H + body + "\n" + self.N)
            self.assertEqual((r["decision"], r["vote"]), want, body)
            self.assertEqual(r["how"], "named", body)

    def test_announcement_naming_several_case_numbers(self):
        r = self.run_one("B. Oak announced Case Nos. 06-18-2031-6 and 05-21-2031-3 are continued to the August 20, "
                         "2031, meeting.\n" + self.H + self.N)
        self.assertEqual(r["decision"], "continued")
        self.assertIn("Case Nos. 06-18-2031-6 and 05-21-2031-3 are continued", r["quote"])


class MotionedFor(unittest.TestCase):
    TEXT = ("Case #4-2031, Lot 98-Z-12\nApplicant – Ann Roe\nLocation – 12 Sample Road\n"
            "Mr. Oak motioned to go into Deliberative Session, seconded by Ms. Elm. Motion passed: 5-0.\n"
            "Mr. Oak motioned for Case #4-2031, Lot 98-Z-12, to grant relief from Section 406.2 to allow an addition, "
            "seconded by Ms. Elm. Motion passed: \n3-1-0 with Mr. Fir in opposition.\n"
            "Mr. Fir motioned for Case #4-2031, Lot 98-Z-12, to deny Section 616.8 without prejudice, seconded by "
            "Ms. Elm. Motion passed: 5-0.\n"
            "Mr. Ash motioned to approve Ben Ash of Sample Town to an alternate position, term ending May 31, 2032, "
            "seconded by Mr. Oak. Motion passed: 5-0.\n"
            "Mr. Oak motioned to approve the draft minutes of March 10, 2031 as amended, seconded by Ms. Elm. "
            "Motion passed: 4-0-1.\n")

    def test_motioned_for_case(self):
        r = cases.parse_minutes_for("04-2031", [(2, self.TEXT)])
        self.assertEqual(r["how"], "named")
        self.assertTrue(r["quote"].startswith("Mr. "), r["quote"])
        self.assertEqual(r["also"]["decision"], "granted" if r["decision"] == "denied" else "denied")

    def test_vote_on_the_next_line(self):
        text = self.TEXT.split("Mr. Fir motioned")[0]
        r = cases.parse_minutes_for("04-2031", [(2, text)])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "3-1"))

    def test_other_business_is_not_the_case(self):
        # The grant names no case number, so it counts by section; the appointment and the
        # minutes approval after it are other business, not this case's decision.
        text = ("Case #4-2031, Lot 98-Z-12\nApplicant – Ann Roe\n"
                "Mr. Oak motioned for Lot 98-Z-12 to grant relief from Section 406.2, seconded by Ms. Elm. "
                "Motion passed: 5-0.\n" + self.TEXT.split("Motion passed: 5-0.\n", 3)[3])
        r = cases.parse_minutes_for("04-2031", [(2, text)])
        self.assertEqual((r["decision"], r["how"]), ("granted", "section"))
        self.assertIn("Section 406.2", r["quote"])


class OtherBoardBusiness(unittest.TestCase):
    def test_not_the_case(self):
        for other in ("A motion was made by Mr. Oak to approve the February 26th, 2031 draft minutes as amended.",
                      "Ms. Elm made a motion to approve the amendments to Section 3.5 of the Rules of Procedure.",
                      "A motion was made by Ms. Elm to approve Mr. Ben Ash's application to be an alternate Zoning "
                      "Board of Adjustment member for a 1-year term.",
                      "A motion was made by Mr. Fir to appoint Chairman Oak as the Board's representative for the "
                      "housing grant application."):
            text = ("Case #9-2031: Parcel 93-Z-09\nLocation – 12 Sample Road\nMr. Roe presented.\n"
                    + other + " Seconded by Ms. Elm. Vote 5-0.\n")
            self.assertIsNone(cases.parse_minutes_for("09-2031", [(1, text)]), other)
            self.assertIsNone(cases.parse_decision_for("item at 12 Sample Road", "12 Sample Road", [(1, text)], [], None,
                                                       0, "Variance"), other)

    def test_vote_belongs_to_its_motion(self):
        text = ("Case #8-2031: Parcel 93-Z-09\nLocation – 12 Sample Road\nA motion was made by Mr. Oak to continue Case #08-2031: Parcel 93-Z-09 to "
                "May 14, 2031. Seconded by Ms. Elm.\nPublic Meeting\nA motion was made by Mr. Oak to approve the "
                "February 26th, 2031 draft minutes as amended. Seconded by Ms. Elm. Vote 3-0-1.\n")
        r = cases.parse_decision_for("08-2031", "12 Sample Road", [(1, text)], ["09-2031"], None, 0, "Variance")
        self.assertEqual((r["decision"], r["vote"]), ("continued", None))


class CasesMovedTogether(unittest.TestCase):
    def test_list_of_cases_moved_to_a_date(self):
        text = ("The Chair read a letter from the Applicant to move the first 2 Cases (21-2031 and 22-2031) to August 11.\n"
                "Motion made by Mr. Oak and seconded by Ms. Elm to move Cases 21-2031 and 22-\n2031 to August 11.\n"
                "Motion approved 5-0. These cases were not read into the record at this time.\n"
                "Lot 92-Z-13, Case# 25-2031\nMotion made by Ms. Elm and seconded by Mr. Fir to accept the Applicant's "
                "request to\nwithdraw Case 25-2031.\nMotion approved 5-0.\n")
        for cn in ("21-2031", "22-2031"):
            r = cases.parse_minutes_for(cn, [(1, text)])
            self.assertEqual((r["decision"], r["vote"], r["how"]), ("continued", "5-0", "named"), cn)
        r = cases.parse_minutes_for("25-2031", [(1, text)])
        self.assertEqual((r["decision"], r["vote"]), ("withdrawn", "5-0"))


class OlderMinutesForms(unittest.TestCase):
    def test_second_the_motion_by_and_request_granted(self):
        t = ("Lot 90-Z-12, Case # 6-2031\nApplicant- Sample Engineering\nLocation- 5 Oak Road\n"
             "Variance relief from the following section of the Zoning Ordinance.\n"
             "Motion by Mr. Roe to grant relief for Lot 90-Z-12, Case # 6-2031 Section 702 to allow a garage\n"
             "to be 8 ft. from the rear lot line where 30 ft. is required.\nSecond the motion by Mr. Ash\n"
             "Request granted 5-0-0\nThere is a 30 day appeal period\n")
        r = cases.parse_minutes_for("06-2031", [(1, t)])
        self.assertEqual((r["decision"], r["vote"]), ("granted", "5-0"))
        self.assertTrue(r["quote"].startswith("Motion by Mr. Roe to grant relief"))

    def test_failed_grant_then_passed_denial(self):
        t = ("Case #30-2031: Parcel 93-Z-4\nApplicant \u2013 Sample LLC\nLocation \u2013 7 Ash Road\n"
             "A motion was made by Ms. Roe to grant variance relief for Case #30-2031 from Section 401. No second. "
             "Motion fails.\nA motion was made by Mr. Fir to deny variance relief from Section 401. Seconded by "
             "Mr. Ash. Vote 3-2. Motion passes.\n")
        r = cases.parse_minutes_for("30-2031", [(1, t)])
        self.assertEqual((r["decision"], r["vote"]), ("denied", "3-2"))

    def test_named_withdrawal_beats_another_cases_motion_in_the_section(self):
        t = ("Lot 91-Z-1, Case #40-2031 (a request to withdraw this case has been received)\n"
             "Applicant \u2013 Sample Development\nLocation \u2013 102 Elm Road\n"
             "A motion was made by Mr. Roe to accept the withdraw as requested by for Case #40-2031\n"
             "Second by Mr. Ash\nVote 4-1-0 Mr. Fir opposed\nMotion carries\n"
             "Variance renewal request for Case # 4-2029, lot 92-Z-3\n"
             "A motion was made by Mr. Fir to deny variance renewal request for Case #4-2029. Second by Mr. Ash.\n"
             "Vote 5-0-0\n")
        r = cases.parse_minutes_for("40-2031", [(1, t)])
        self.assertEqual(r["decision"], "withdrawn")


class MistypedNumberUnderAnotherHeading(unittest.TestCase):
    TEXT = ("1. Continued Cases\nA. 56-2031 Parcel 95-Z-63\nLocation- 25 Sample Rd\n"
            "A motion was made by Ms. Elm to grant the variance as requested for Case #50-2031. Seconded by Mr. Oak. "
            "Vote 2-3. Motion fails.\n"
            "A motion was made by Ms. Fir to deny the variance for Case #50-2031 for all the reasons listed above. "
            "Seconded by Mr. Oak. Vote 3-2. Motion passes.\n"
            "B. 50-2031 Parcel 97-Z-8\nLocation- 9 Example Rd\nMr. Ash was seated for Cases 50-2031 59-2031.\n"
            "A motion was made by Ms. Fir to continue the case to January 7th at 7 pm. This would be deliberative "
            "only. Seconded by Ms. Elm. Vote 5-0. Motion passes.\n")

    def test_the_named_case_keeps_its_own_section(self):
        r = cases.parse_minutes_for("50-2031", [(1, self.TEXT)])
        self.assertEqual((r["decision"], r["how"]), ("continued", "section"))

    def test_sections_show_whose_motion_it_is(self):
        text = ("Case #44-2031: Parcel(s) 96-Z-231\nLocation – 13 Sample Road\nVariance relief is requested from "
                "Section(s) 702, 703 & Appendix 1 to allow a detached garage.\n"
                "A motion was made by Ms. Elm for Case #44-2031 to deny relief as requested. Seconded by Mr. Oak. "
                "Vote 5-0.\nMotion passes.\n"
                "Case #45-2031: Parcel(s) 94-Z-173\nLocation – 28 Example Street\nVariance relief is requested from "
                "Section(s) 405.2, 405.3, 702 & Appendix A-1 to raze a seasonal dwelling.\n"
                "A motion was made by Ms. Elm for Case #44-2031 to grant relief as requested from Section(s) 405.2, "
                "405.3, 702 & Appendix A-1 to raze a seasonal dwelling. Seconded by Mr. Oak. Vote 5-0.\nMotion passes.\n"
                "Request for rehearing: Case #26-2031 (Parcel 90-Z-531)\n"
                "A motion was made by Mr. Oak for Case #47-2031 for Parcel 91-Z-2 to grant relief from Section 702 "
                "to construct a deck. Seconded by Ms. Elm. Vote 5-0. Motion passes.\n"
                "Case #47-2031: Parcel 91-Z-2\nVariance relief is requested from Section 702.\n")
        r = cases.parse_minutes_for("44-2031", [(1, text)])
        self.assertEqual(r["decision"], "denied")
        self.assertNotIn("also", r)
        # A motion whose section is not in the request it sits under keeps its own number.
        r = cases.parse_minutes_for("47-2031", [(1, text)])
        self.assertEqual((r["decision"], r["how"]), ("granted", "named"))


class YearNumberedMinutesWordings(unittest.TestCase):
    def run_one(self, body, cn="22-2031"):
        n = cn.split("-")[0].lstrip("0")
        text = (f"Case #{n}-2031 Parcel 90-Z-1\nLocation – 1 Sample Road\nMr. Roe presented.\n" + body
                + "\nCase #99-2031 Parcel 90-Z-2\nLocation – 2 Sample Road\n")
        return cases.parse_minutes_for(cn, [(1, text)])

    def test_forms(self):
        for body, want in [
            ("Mr. Oak motions to approve the setbacks for Case #22-2031. Grant the variance for section 611.6. Vote "
             "5-0-0 - Motion carries", ("granted", "named")),
            ("Motion Mr. Oak to continue the Case # 22-2031 to July 14, 2031\nSecond Ms. Elm\nVote 5-0-0, motion "
             "carries", ("continued", "named")),
            ("A motion was made by Ms. Elm for Case #22-2031: Parcel 90-Z-1 to allow construction of an 18’x36’ "
             "in-ground pool. Seconded by Mr. Fir. Vote 5-0. Motion passes.", ("granted", "named")),
            ("A motion was made by Ms. Elm for Case#22-2031: Parcel 90-Z-1 variance relief as requested from "
             "Section(s) 405.2, 702. Seconded by Mr. Fir. Vote 5-0. Motion passes.", ("granted", "named")),
            ("A motion was made Mr. Oak to move Case #22-2031 to the first case on the agenda on March 26th, 2031. "
             "Seconded by Ms. Elm. Vote 5-0. Motion passes.", ("continued", "named")),
            ("A motion was made by Mr. Oak to take Case #33-2031 out of order and to continue Cases #22-2031 and Case "
             "#34-2031 to October 1st, 2031. Seconded by Ms. Elm. Vote 5-0. Motion passes.", ("continued", "named")),
            ("A motion was made by Ms. Elm for Case #22-2031: Parcel 90-Z-1 that the Board is without jurisdiction "
             "to hear the case based on the Fisher v. Dover doctrine. Seconded by Mr. Fir. Vote 4-1. Motion passes.",
             ("dismissed", "named")),
            ("A motion was made by Ms. Elm that Case #22-2031 was outside the juristiction of the ZBA. Seconded by "
             "Mr. Fir. Vote 5-0. Motion passes.", ("dismissed", "named")),
            ("A motion was made by Mr. Oak to Case #22-2031 to September 15th, 2031. Seconded by Ms. Elm. Vote "
             "3-0. Motion passes.", ("continued", "named")),
            ("A motion was made by Ms. Elm that the Board finds that no variance was necessary for the existing "
             "court as per the plan submitted. Seconded by Mr. Fir. Vote 5-0. Motion passes.",
             ("relief found not required", "section")),
            ("A motion Vice Chair Oak for Case #22-2031 to grant variance relief as requested from Sections 406.2. "
             "Seconded by Ms. Elm. Vote 5-0. Motion passes.", ("granted", "named")),
            ("A motion Oak to continue Case 22-2031 to the second case at 7 pm on June 25th, 2031. Seconded by Ms. "
             "Elm. Vote 5-0. Motion passes.", ("continued", "named")),
            ("The applicant will withdraw the application.\nThe Board is in favor of accepting the withdrawal. "
             "Vote 4-0. Motion passes.", ("withdrawn", "section")),
            ("A motion was made by Ms. Elm for Case #22-2031 to continue in deliberative session to February "
             "13th. Seconded by Mr. Fir. Vote 5-0. Motion passes.", ("continued", "named")),
            ("A motion was made by Ms. Elm to schedule a site walk for Case #22-2031 on April 23rd and then the "
             "first case of the evening. Seconded by Mr. Fir. Vote 5-0. Motion passes.", ("continued", "named")),
            ("Mr. Oak made a motion to hold a site walk for Case 22-2031 on Sept 10th at 6:00 pm and a "
             "continuation of the case to Sept 22nd at 6:30 pm. Seconded by Ms. Elm. Vote 5-0. Motion passes.",
             ("continued", "named")),
            ("A motion was made by Mr. Oak to continue the Case #22-2301 to 11/18 at 4 pm for a site walk. Motion "
             "was made at 8:30 pm. Seconded by Ms. Elm. Vote 5-0. Motion passes.", ("continued", "section")),
            ("The applicant requested the case be continued to the next available date, March 25th.",
             ("continued", "section")),
            ("A motion was made by Mr. Oak to prove the equitable waiver under RSA 674:33-A to allow a fence "
             "that is 6 ft in height. Seconded by Ms. Elm. Vote 5-0. Motion passes.", ("granted", "section")),
            ("A motion was made by Ms. Elm for Case #22-2031: Parcel 90-Z-1 to deny variance relief as requested "
             "from Section 702. Seconded by Mr. Fir.\nRoll call vote- All voted no. Reasons for denial: 1, 2.",
             ("denied", "named"))]:
            r = self.run_one(body)
            self.assertIsNotNone(r, body)
            self.assertEqual((r["decision"], r["how"]), want, body)

    def test_announcements(self):
        r = self.run_one("Meeting notes.", "16-2031")
        self.assertIsNone(r)
        text = ("The Chair stated Case #16-2031 has been moved to May 27, 2031 due to an error in the posting of the "
                "hearing.\nCase 08-2031: Parcel 90-Z-3 WAS NOT POSTED - WILL BE HEARD AUGUST 10, 2031\n")
        r = cases.parse_minutes_for("16-2031", [(1, text)])
        self.assertEqual((r["decision"], r["how"]), ("continued", "named"))
        r = cases.parse_minutes_for("08-2031", [(1, text)])
        self.assertEqual((r["decision"], r["how"]), ("continued", "named"))
