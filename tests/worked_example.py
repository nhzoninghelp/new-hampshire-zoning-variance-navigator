"""The worked example's case folders, as the skills write them (all fictional: Alder Hollow).

  build_mode_a(fixtures, case)      before the hearing: review, criteria, relief, engineer,
                                    property history, prior cases, neighborhood, letters, hearing
  build_mode_b(fixtures, a, case)   after the 4-1 denial: hearing review, motion for rehearing,
                                    options after the rehearing was denied

`fixtures` is the folder written by make_fixtures.py. Statute quotes are checked against the
plugin's own references/statutes.md, so no network is needed.

Usage: python3 tests/worked_example.py FIXTURES_DIR OUT_DIR   (writes OUT_DIR/mode-a, OUT_DIR/mode-b)
"""
import json
import shutil
import sys
from pathlib import Path

STATUTES = "${CLAUDE_PLUGIN_ROOT}/references/statutes.md"

PRE_HEARING_TOWN = ["ordinance-extract.pdf", "rules-of-procedure.pdf", "legal-notice.pdf", "assessor-cards.pdf",
                    "building-permit-2009-114.pdf", "minutes-2016-05-10.pdf", "minutes-2018-09-11.pdf",
                    "minutes-2019-06-11.pdf", "minutes-2020-03-10.pdf", "minutes-2021-07-13.pdf",
                    "minutes-2022-10-11.pdf", "minutes-2024-04-09.pdf", "minutes-2026-08-11.pdf",
                    "minutes-2030-06-10.pdf"]
INPUTS = ["plan-set.pdf", "application.pdf", "narrative.pdf", "engineer-proposal.pdf", "abutter-emails.txt"]

ORD = "inputs/town/ordinance-extract.pdf"
RULES = "inputs/town/rules-of-procedure.pdf"
NOTICE = "inputs/town/legal-notice.pdf"
NARR = "inputs/narrative.pdf"
PLANS = "inputs/plan-set.pdf"
PROP = "inputs/engineer-proposal.pdf"
CARDS = "inputs/town/assessor-cards.pdf"
APP = "inputs/application.pdf"


def fact(v, unit="", src="", verified=True, decimals=None):
    f = {"value": v, "unit": unit, "source": src, "verified": verified}
    if decimals is not None:
        f["decimals"] = decimals
    return f


FACTS = {
    "lot_area_sf": fact(18400, "sf", "plan-set.pdf p.1 (C-1) and p.2 (C-2 zoning summary)"),
    "existing_house_sf": fact(1650, "sf", "plan-set.pdf p.1 (C-1): 33' x 50'"),
    "existing_porch_sf": fact(290, "sf", "plan-set.pdf p.1 (C-1): 29' x 10'; permit 2009-114"),
    "existing_coverage_sf": fact(1940, "sf", "C-1: 1,650 + 290"),
    "existing_coverage_pct": fact(10.5, "%", "computed: 1,940 / 18,400 = 10.54%", decimals=1),
    "addition_sf": fact(1085, "sf", "plan-set.pdf p.2 (C-2, scanned): 49.32' x 22.00' = 1,085.04"),
    "deck_sf": fact(240, "sf", "plan-set.pdf p.2 (C-2): uncovered deck"),
    "proposed_coverage_sf": fact(2735, "sf", "computed: 1,650 + 1,085; C-2 zoning summary agrees"),
    "proposed_coverage_pct": fact(14.9, "%", "computed: 2,735 / 18,400 = 14.86%", decimals=1),
    "net_new_sf": fact(795, "sf", "computed: 2,735 - 1,940"),
    "net_new_pct": fact(41.0, "%", "computed: 795 / 1,940 = 40.98%", decimals=1),
    "narrative_pct": fact(80, "%", "narrative.pdf p.1"),
    "narrative_after_sf": fact(2975, "sf", "narrative.pdf p.1"),
    "front_required_ft": fact(30, "ft", "ordinance p.3, Table 5-1, R-2"),
    "front_proposed_ft": fact(21.5, "ft", "C-2 zoning summary and dimension", decimals=1),
    "adjoining_front_avg_ft": fact(20.5, "ft", "computed: (19.0 + 22.0) / 2 from C-1 survey notes", decimals=1),
    "side_required_ft": fact(15, "ft", "ordinance p.3, Table 5-1, R-2"),
    "side_existing_ft": fact(12.0, "ft", "C-1 dimension", decimals=1),
    "side_proposed_ft": fact(9.0, "ft", "C-2 zoning summary and dimension", decimals=1),
    "hearing_date": fact("Tuesday, April 8, 2031", "", "legal-notice.pdf p.1"),
    "neighbors_larger": fact(3, "", "assessor-cards.pdf p.1: 3,340, 3,120 and 2,950 sf"),
    "neighbor_median_sf": fact(2295, "sf", "computed: median of 10 footprints on the street"),
    "prior_granted": fact(7, "", "minutes 2016-2030, Quarry Brook, Ledge Hill and Wrenfield Shore Roads"),
}

EXHIBITS = [
    ("A", PLANS, "Plan set, Example Engineering LLC (C-1, C-2, A-1, A-2)", "C-2 is a scan; values read from crops."),
    ("B", ORD, "Zoning Ordinance extract (amended through March 11, 2030)", "Sections 2, 5.3, Table 5-1, 7.1."),
    ("C", CARDS, "Assessing summaries, Quarry Brook Road", "Footprints include roofed porches."),
    ("D", "inputs/town/minutes-2019-06-11.pdf", "ZBA minutes June 11, 2019, Case 2019-12 (this lot)", "Shed variance; buffer condition."),
    ("E", "inputs/town/building-permit-2009-114.pdf", "Building Permit 2009-114 (roofed porch)", "Proves the porch was lawfully built."),
    ("F", "inputs/town/minutes-2016-05-10.pdf", "ZBA minutes, Case 2016-04, 22 Quarry Brook Road", "Front 18 ft granted."),
    ("G", "inputs/town/minutes-2020-03-10.pdf", "ZBA minutes, Case 2020-03, 30 Quarry Brook Road", "Front 20 ft, side 8 ft granted."),
    ("H", "inputs/town/minutes-2026-08-11.pdf", "ZBA minutes, Case 2026-14, 26 Quarry Brook Road", "Front 17 ft and Section 7.1 granted."),
    ("I", "inputs/town/minutes-2030-06-10.pdf", "ZBA minutes, Case 2030-09, 3 Wrenfield Shore Road", "Side 7 ft granted."),
]

SOURCES = [
    {"id": "rsa-674-33", "title": "RSA 674:33 Powers of Zoning Board of Adjustment", "short": "RSA 674:33",
     "url": "https://gc.nh.gov/rsa/html/LXIV/674/674-33.htm", "file": STATUTES, "pages_relied_on": "I(a)(2) five criteria; I(b) hardship",
     "used_in": "main/criteria.md", "checked": "2026-11-30"},
    {"id": "ordinance", "title": "Alder Hollow Zoning Ordinance (extract, amended through March 11, 2030)",
     "short": "Zoning Ordinance", "file": ORD, "pages_relied_on": "Sections 2, 5.3, Table 5-1 note 3, 7.1",
     "used_in": "analysis/relief-needed.md, main/review.md", "checked": "2031-03-25"},
    {"id": "rules", "title": "Alder Hollow ZBA Rules of Procedure (adopted January 14, 2027)", "short": "Rules of Procedure",
     "file": RULES, "pages_relied_on": "Section 6", "used_in": "hearing/outline.md", "checked": "2031-03-25"},
]


def q(path, page, words):
    return f'"{words}" [[rec:{path} p.{page} "{words}"]]'


FILES_A = {}
FILES = FILES_A

FILES["checklist.md"] = f"""# To-do checklist (Case 2031-07, hearing {{{{fact:hearing_date}}}})

1. Ask Example Engineering to correct the narrative's footprint figure: net new building coverage is {{{{fact:net_new_sf}}}} ({{{{fact:net_new_pct}}}}), not {{{{fact:narrative_pct}}}} (main/review.md, finding 1).
2. Ask for a current rendering (A-2 is Rev. 0, the site plan Rev. 3) before the hearing (finding 2).
3. Get the engineer of record named in writing as the hearing presenter (engineer/engagement-checklist.md).
4. Ask the engineer whether front-yard averaging (Table 5-1, note 3) removes the need for front setback relief; if so, ask the land use office how to amend the request (analysis/relief-needed.md).
5. Add a Section 7.1 argument to the narrative (main/criteria.md).
6. Ask the two supportive abutters for signed letters, submitted to the land use office before the hearing (letters/).
7. Decide how to present the septic design and the study before the hearing (finding 10).
8. Bring the neighborhood table and the prior cases as exhibits (data/).
9. Use the applicant's response under Rule 6.4 before the public portion closes (hearing/outline.md).
10. [CONFIRM] the ordinance extract is the current edition with the land use office.
11. Have a New Hampshire land-use attorney review the final filing.
"""

FILES["main/review.md"] = f"""# Filing review: 14 Quarry Brook Road, Alder Hollow (Case 2031-07)

Fictional worked example. This review checks the filing before the hearing on {{{{fact:hearing_date}}}}. It is not legal advice.

The ten findings below are in order of importance. Each one says where it comes from.

## 1. The key number is wrong

The narrative says {q(NARR, 1, "The footprint of the home grows from 1,650 sf to 2,975 sf, an increase of about 80%.")}

That figure leaves out the roofed porch the addition replaces and counts the new uncovered deck. Under the ordinance, roofed porches are building coverage and uncovered decks are not: {q(ORD, 2, "including roofed porches, measured to the outside of exterior walls. Uncovered decks, patios and steps are not building coverage.")}

Existing building coverage is the house ({{{{fact:existing_house_sf}}}}) plus the porch ({{{{fact:existing_porch_sf}}}}) = {{{{fact:existing_coverage_sf}}}} [[ex:A p.1]]. Proposed coverage is {{{{fact:proposed_coverage_sf}}}} [[ex:A p.2]]. The net increase is {{{{fact:net_new_sf}}}}, or {{{{fact:net_new_pct}}}} of existing coverage, about half of what the narrative says.

> [!NOTE] WHY: Boards remember one number. If the record says 80%, members decide on a house almost twice the real increase.
> THE BOARD MAY SAY: "It is still a much bigger house."
> YOUR ANSWER: Give the correct figure, explain the porch, and show where the result sits among homes on the street (finding 4).
> CHECK: The engineer confirms the corrected figures in writing before the hearing.

## 2. The rendering is out of date

The rendering is {q(PLANS, 4, "Date: 2030-10-02 Revision: 0")}, while the site plan is {q(PLANS, 1, "Date: 2031-02-20 Revision: 3")}. It shows a different design: {q(PLANS, 4, "Shows a one-story addition with a front porch.")} The floor plans show {q(PLANS, 3, "FLOOR PLANS - ADDITION (2 STORIES)")}

> [!NOTE] WHY: A member who sees two designs will ask which one is requested; a variance is granted for a plan.
> YOUR ANSWER: File a rendering of the Rev. 3 design, or withdraw A-2.

## 3. Nobody is named to present

The engineer's proposal includes {q(PROP, 1, "4. Prepare and attend ZBA hearing $800")} but also says {q(PROP, 1, "Staff assignments are at the discretion of Example Engineering LLC.")} See engineer/engagement-checklist.md.

## 4. No neighborhood data, though size is the likely concern

The application gives no sizes of nearby homes. The town's assessing summaries show {{{{fact:neighbors_larger}}}} homes on Quarry Brook Road with larger footprints than the proposed {{{{fact:proposed_coverage_sf}}}}, and a median of {{{{fact:neighbor_median_sf}}}} [[ex:C p.1]]. See data/neighborhood.md.

## 5. Prior variances on the road are not cited

{{{{fact:prior_granted}}}} variances were granted on Quarry Brook Road and the adjacent roads from 2016 to 2030, four with setbacks smaller than requested here, including one under Section 7.1 [[ex:H p.1]]. See data/prior-cases.md.

## 6. Sections missed, and relief that may not be needed

The notice includes {q(NOTICE, 1, "Section 7.1 (enlargement of a nonconforming structure)")}, but the narrative argues only {q(NARR, 1, "Relief requested: Section 5.3 and Table 5-1 (front and side setbacks).")} And footnote 3 to Table 5-1 may make the front setback relief unnecessary. See analysis/relief-needed.md.

## 7. Supportive neighbors, no letters

Two abutters wrote that they support the project {q("inputs/abutter-emails.txt", 1, "We have no objection and are happy to support the addition.")} Nothing has been submitted to the Board. See letters/.

## 8. The Rules of Procedure give the applicant a response

{q(RULES, 2, "6.4 The applicant shall be given an opportunity to respond to comments and questions before the public portion is closed.")} The presenter should use it (hearing/outline.md).

## 9. Property history is not used

A 2019 variance on this lot carries a condition: {q("inputs/town/minutes-2019-06-11.pdf", 1, "Motion to grant with the condition that the vegetated buffer along the pond be maintained.")} [[ex:D p.1]]. The porch was built under a permit: {q("inputs/town/building-permit-2009-114.pdf", 1, "construct a 29 ft x 10 ft roofed open front porch")} [[ex:E p.1]], which supports counting it as existing building coverage. See records/property-history.md.

## 10. Sensitive side issues

The site plan notes a septic system designed for 3 bedrooms (C-2 note 3, a scanned sheet) [[ex:A p.2]]; the existing house has {q(PLANS, 3, "EXISTING HOUSE: 3 BEDROOMS (NO CHANGE)")}, and the addition includes {q(PLANS, 3, "SECOND FLOOR: STUDY 12' x 11' (WITH CLOSET)")}

> [!NOTE] WHY: A room with a closet can be counted as a bedroom; a member or the health officer may ask whether the septic system is large enough.
> CHECK: Decide with the engineer before the hearing: remove the closet, or confirm the septic design covers it. This is the owner's decision.
"""

FILES["analysis/relief-needed.md"] = f"""# Relief needed, requested and noticed

Ordinance edition: extract as amended through March 11, 2030 [CONFIRM] current with the land use office.

| Rule | Needed by the plan? | In the application? | In the notice? | Argued in the narrative? |
|---|---|---|---|---|
| Table 5-1 front setback 30 ft | Maybe not (note 3, below) | Yes | Yes | Yes |
| Table 5-1 side setback 15 ft | Yes: {{{{fact:side_proposed_ft}}}} | Yes | Yes | Yes |
| Section 7.1 nonconforming structure | Yes: the house is already {{{{fact:side_existing_ft}}}} from the side line | No | Yes | **No** |
| Building coverage 20% | No: {{{{fact:proposed_coverage_pct}}}} | n/a | n/a | n/a |

## Front-yard averaging may remove the front setback relief

Table 5-1 note 3: {q(ORD, 3, "where the average front setback of the principal buildings on the two adjoining lots fronting the same street is less than the required front setback, the required front setback is that average, but not less than 15 feet.")}

The existing conditions plan shows the two adjoining houses at {q(PLANS, 1, "19.0' TO FRONT LINE (PER SURVEY)")} and {q(PLANS, 1, "22.0' TO FRONT LINE (PER SURVEY)")} The average is {{{{fact:adjoining_front_avg_ft}}}}, so the required front setback would be {{{{fact:adjoining_front_avg_ft}}}}, and the proposed {{{{fact:front_proposed_ft}}}} would meet it.

> [!NOTE] WHY: Less relief is easier to grant, and the Board would decide only the side setback and Section 7.1.
> CHECK: [CONFIRM] the survey distances with the engineer, and ask the land use office whether the request can be narrowed before the hearing.

## Section 7.1 is noticed but not argued

{q(ORD, 4, "It may be enlarged only if the enlargement itself conforms to this ordinance; any other enlargement requires a variance from this Section.")} The house is {{{{fact:side_existing_ft}}}} from the side line where {{{{fact:side_required_ft}}}} is required, so it is a nonconforming structure, and the addition does not itself conform. The Board will vote on Section 7.1 because it is in the notice; the narrative must address it (main/criteria.md).
"""

FILES["main/criteria.md"] = f"""# The five criteria (corrected draft)

The Board must find all five [[src:rsa-674-33 "The variance will not be contrary to the public interest"]]. This draft replaces the narrative's one-line answers and covers Section 5.3 / Table 5-1 and Section 7.1.

## 1 and 2. Public interest and the spirit of the ordinance

The addition replaces an existing roofed porch; net new building coverage is {{{{fact:net_new_sf}}}} ({{{{fact:net_new_pct}}}}), and total coverage stays at {{{{fact:proposed_coverage_pct}}}} where 20% is allowed [[ex:A p.2]]. The proposed footprint would rank fourth of eleven on the street; {{{{fact:neighbors_larger}}}} homes are larger [[ex:C p.1]]. The Board has granted similar setbacks on this road, including Section 7.1 relief at 26 Quarry Brook Road [[ex:H p.1]].

> [!NOTE] THE BOARD MAY SAY: "It changes the character of the street."
> YOUR ANSWER: Exhibit C (sizes) and Exhibits F to I (similar relief granted nearby).

## 3. Substantial justice

The loss to the owner if denied (no reasonable way to add living space on this lot) is not outweighed by any gain to the public: the side setback reduction faces an abutter who supports the project.

## 4. Values of surrounding properties

Both abutters who reviewed the plans support it (letters to be filed). Similar additions on the road were granted without evidence of harm [[ex:G p.1]].

## 5. Unnecessary hardship

The test starts from [[src:rsa-674-33 "owing to special conditions of the property that distinguish it from other properties in the area"]]. "The lot is undersized" is not enough: many lots on the road are. Special conditions to confirm with the engineer [CONFIRM]: the house was placed {{{{fact:side_existing_ft}}}} from the side line long before the current setbacks, so any addition on that side needs Section 7.1 relief; the rear of the lot is limited by the pond buffer condition of 2019 [[ex:D p.1]]; the front addition replaces an existing roofed porch rather than adding a new structure.

> [!NOTE] WHY: Hardship is where most residential variances fail.
> CHECK: [CONFIRM] each special condition with the plans; never state one the record doesn't support.
"""

FILES["engineer/findings.md"] = f"""# Findings for the engineer

| # | Status | What | Where | Our figure | Why it matters |
|---|---|---|---|---|---|
| 1 | wrong | Footprint increase "about 80%" | narrative p.1 | net {{{{fact:net_new_sf}}}} = {{{{fact:net_new_pct}}}} of {{{{fact:existing_coverage_sf}}}} | The Board will use the headline number |
| 2 | wrong | Rendering A-2 Rev. 0 (2030-10-02), one story | plan set p.4 | site plan Rev. 3 (2031-02-20), two stories | Two designs in one filing |
| 3 | missing | Section 7.1 argument | narrative p.1 | noticed, not argued | The Board votes on it |
| 4 | unclear | Front-yard averaging (Table 5-1 note 3) not used | C-1 notes; ordinance p.3 | {{{{fact:adjoining_front_avg_ft}}}} | May remove front relief |
| 5 | confirmed | Lot area 18,400 sf; coverage table | C-2 zoning summary (scan, crop x0.38-0.98 y0.05-0.50) [[ex:A p.2]] | 1,940 to 2,735 sf | |
| 6 | sensitive | Septic for 3 bedrooms; study with closet | C-2 note 3; A-1 | | Owner decides first |
"""

FILES["engineer/questions.md"] = """# Questions for your engineer

1. The narrative says the footprint grows "about 80%". With the roofed porch counted (ordinance Section 2) and the uncovered deck excluded, we get 1,940 sf to 2,735 sf, a 41.0% increase. Could you confirm and correct the narrative?
2. Sheet A-2 is Rev. 0 and shows a one-story addition. Could you provide a rendering of the Rev. 3 design?
3. Table 5-1 note 3 (front-yard averaging): C-1 shows the adjoining houses at 19.0 ft and 22.0 ft. Does that make the required front setback 20.5 ft, so the 21.5 ft addition conforms?
4. Could you add a Section 7.1 section to the narrative?
5. Who from your office will present at the hearing? We would like the engineer who prepared the plans.
6. Can the study's closet be removed, or does the septic design need review?
"""

FILES["engineer/engagement-checklist.md"] = f"""# Engagement checklist

| Item | The proposal says | Why it matters | Ask for |
|---|---|---|---|
| Who attends the hearing | {q(PROP, 1, "4. Prepare and attend ZBA hearing $800")} | A substitute may not know the plans | The engineer of record, by name, with a backup who has read the file |
| Staff | {q(PROP, 1, "Staff assignments are at the discretion of Example Engineering LLC.")} | | Named presenter in writing |
| Corrections | {q(PROP, 1, "Revisions after filing are billed hourly.")} | Findings 1 and 2 are drafting errors | Corrections before the hearing at no charge |
"""

FILES["records/property-history.md"] = f"""# Property history: 14 Quarry Brook Road, Map 31 Lot 8

| Date | Record | Quote | Still applies? |
|---|---|---|---|
| 2009-05-04 | Building Permit 2009-114 | {q("inputs/town/building-permit-2009-114.pdf", 1, "Final inspection passed September 30, 2009.")} | The porch is lawful and counted as existing coverage |
| 2019-06-11 | ZBA Case 2019-12, shed | {q("inputs/town/minutes-2019-06-11.pdf", 1, "Vote 5-0. Motion carries.")} | Yes: the buffer condition; plan note 2 on C-2 keeps it [[ex:A p.2]] |
"""

prior = [("2016-05-10", "2016-04", "22 Quarry Brook Road", "front setback 18 ft where 30 ft is required for a garage", "Vote 5-0", "F"),
         ("2018-09-11", "2018-15", "7 Ledge Hill Road", "side setback 12 ft where 15 ft is required for an addition", "Vote 4-1", None),
         ("2020-03-10", "2020-03", "30 Quarry Brook Road", "front setback 20 ft and side setback 8 ft for a two-story addition", "Vote 5-0", "G"),
         ("2021-07-13", "2021-11", "5 Wrenfield Shore Road", "side setback 10 ft for a replacement dwelling", "Vote 5-0", None),
         ("2022-10-11", "2022-19", "18 Quarry Brook Road", "a 6 ft fence in the front yard where 4 ft is allowed", "Vote 4-1", None),
         ("2024-04-09", "2024-06", "11 Ledge Hill Road", "front setback 24 ft for a porch", "Vote 5-0", None),
         ("2026-08-11", "2026-14", "26 Quarry Brook Road", "front setback 17 ft and expansion of a nonconforming structure (Section 7.1)", "Vote 4-1", "H"),
         ("2030-06-10", "2030-09", "3 Wrenfield Shore Road", "side setback 7 ft for a garage addition", "Vote 5-0", "I")]
rows = []
for d, c, a, relief, vote, ex in prior:
    f = f"inputs/town/minutes-{d}.pdf"
    dec = "denied" if c == "2022-19" else "granted"
    rows.append(f"| {d} | {c} | {a} | {q(f, 1, relief)} | {dec}, {q(f, 1, vote)} | {('Exhibit ' + ex) if ex else ''} |")
FILES["data/prior-cases.md"] = """# Prior cases on Quarry Brook Road and adjacent roads, 2016-2030

Seven granted, one denied. Earlier variances do not bind the Board; they show what it found acceptable nearby.

| Date | Case | Address | Relief | Decision | Exhibit |
|---|---|---|---|---|---|
""" + "\n".join(rows) + """

Closest to this request: 2026-14 (front setback and Section 7.1, same road) and 2020-03 (front and side setbacks for a two-story addition, same road).
"""

nb = [("5 Quarry Brook Road", 21800, 1480, 1910, 1958), ("9 Quarry Brook Road", 19600, 2950, 3820, 2004),
      ("12 Quarry Brook Road", 17900, 2210, 2640, 1972), ("16 Quarry Brook Road", 18800, 3120, 4100, 2015),
      ("18 Quarry Brook Road", 16500, 1890, 2230, 1966), ("20 Quarry Brook Road", 22400, 2640, 3300, 1999),
      ("22 Quarry Brook Road", 18100, 2380, 2950, 1988), ("24 Quarry Brook Road", 15700, 1720, 2050, 1961),
      ("26 Quarry Brook Road", 24300, 3340, 4460, 2019), ("30 Quarry Brook Road", 20100, 2060, 2610, 1980)]
nrows = [f"| {a} | {l:,} | {f:,} | {la:,} | {y} | {f / l * 100:.1f}% |" for a, l, f, la, y in sorted(nb, key=lambda r: -r[2])]
FILES["data/neighborhood.md"] = f"""# Homes on Quarry Brook Road (assessing summaries)

Source: {q(CARDS, 1, "Footprint is the building footprint on the card sketch, including roofed porches.")}

| Address | Lot (sf) | Footprint (sf) | Living area (sf) | Year built | Coverage |
|---|---|---|---|---|---|
""" + "\n".join(nrows[:3]) + f"""
| **14 Quarry Brook Road, proposed** | 18,400 | **2,735** | | | **14.9%** |
""" + "\n".join(nrows[3:]) + """

The proposed footprint would rank 4th of 11; three homes are larger; the median of the ten is 2,295 sf.
"""
FILES["letters/abutter-explanation.md"] = """# A note for our neighbors

We have applied to the Zoning Board of Adjustment to replace our front porch with a two-story addition. The new building footprint is 795 sf more than today (41.0%), and the house stays well under the town's 20% coverage limit. The addition would be 9 ft from our side line, 3 ft closer than the house is now. The hearing is on Tuesday, April 8, 2031 at 7:00 pm at the Town Hall. We are glad to show you the plans.
"""
FILES["letters/support-letter.md"] = """# Support letter (draft for a neighbor to edit and sign)

To the Alder Hollow Zoning Board of Adjustment, Case 2031-07, 14 Quarry Brook Road.

I live at ______________________. I have reviewed the plans for the addition at 14 Quarry Brook Road and I support the request.

Name: ______________________   Signature: ______________________   Date: __________
"""

FILES["hearing/outline.md"] = f"""# Hearing outline (about 10 minutes)

1. (1 min) The request: replace the roofed porch with a two-story addition; net new coverage {{{{fact:net_new_sf}}}} ({{{{fact:net_new_pct}}}}).
2. (2 min) Correct the record: hand out hearing/correct-the-record.md.
3. (2 min) Front-yard averaging and Section 7.1 (analysis/relief-needed.md).
4. (3 min) The five criteria with Exhibits A to I.
5. (1 min) Neighbors' support letters.
6. After public comment, ask for the response the Rules provide [[src:rules p.2 "6.4 The applicant shall be given an opportunity to respond to comments and questions before the public portion is closed."]].
"""
FILES["hearing/correct-the-record.md"] = f"""# The correct numbers

| | Narrative | Correct | Source |
|---|---|---|---|
| Existing building coverage | 1,650 sf (porch left out) | {{{{fact:existing_coverage_sf}}}} | [[ex:A p.1]] |
| Proposed building coverage | 2,975 sf (deck counted) | {{{{fact:proposed_coverage_sf}}}} | [[ex:A p.2]] |
| Increase | about 80% | {{{{fact:net_new_sf}}}} = {{{{fact:net_new_pct}}}} | |
| Coverage of the lot | | {{{{fact:proposed_coverage_pct}}}} of 20% allowed | [[ex:A p.2]] |
"""

# ------------------------------------------------------------------ Mode B

MIN = "inputs/town/minutes-2031-04-08.pdf"
NOD = "inputs/town/notice-of-decision-2031-07.pdf"
REH = "inputs/town/minutes-2031-05-27.pdf"


def v(t, words):
    return f'"{words}" [[vid:{t} "{words}"]]'


def s(sid, words):
    return f'"{words}" [[src:{sid} "{words}"]]'


FILES_B = {}
FILES = FILES_B
FILES["checklist.md"] = """# To-do checklist (Case 2031-07, after the decision)

1. Motion for rehearing: due **{{fact:rehearing_due}}** (RSA 677:2). Filed May 6, 2031 (main/motion.md).
2. The Board denied rehearing on {{fact:rehearing_vote_date}}. Superior court petition (RSA 677:4) or Housing Appeals Board appeal (RSA 679:6): due **{{fact:appeal_due}}**. Choosing the Housing Appeals Board waives the superior court (main/after-denial.md).
3. Take main/after-denial.md to a New Hampshire land-use attorney before choosing a path.
4. [CONFIRM] court and Housing Appeals Board filing fees on their own websites.
5. Consider a new, smaller application in parallel (main/after-denial.md, option 3).
"""

FILES["analysis/hearing-review.md"] = f"""# Hearing review: April 8, 2031

Source: the meeting video's transcript (inputs/transcript.srt). Speaker labels are as written in the transcript.

| Time | Who | What was said | Why it matters |
|---|---|---|---|
| 00:04:10 | Presenter | {v("00:04:10", "I'm filling in tonight; I didn't prepare these plans myself.")} | Questions went unanswered |
| 00:05:02 | Presenter | {v("00:05:02", "the footprint goes up about 80 percent")} | Wrong figure enters the record |
| 00:07:40 | Member 2 | {v("00:07:40", "What about Section 7.1?")} | Section 7.1 not argued |
| 00:09:15 | Member 3 | {v("00:09:15", "The rendering shows a one-story addition. The floor plans show two stories.")} | Outdated drawing |
| 00:12:05 | Member 1 | {v("00:12:05", "That would be the biggest house on the road.")} | Unsupported by assessing data |
| 00:19:30 | Chair | {v("00:19:30", "Then I'll close the public portion and we'll go into deliberation.")} | No applicant response offered |
| 00:21:00 | Member 1 | {v("00:21:00", "The lot is undersized, but so is every lot on this road.")} | Hardship judged on a shared condition |
| 00:26:21 | Chair | {v("00:26:21", "The motion carries four to one.")} | Vote |

## Wrong facts in the record

The minutes record the same figure: {q(MIN, 1, "Mr. Ellery noted the footprint would increase about 80% and the house would be the largest on the road.")} The correct increase is {{{{fact:net_new_sf}}}} ({{{{fact:net_new_pct}}}}) and three homes on the road are larger [[ex:C p.1]].

## Findings and reasons

The notice of decision gives reasons: {q(NOD, 1, "the increase in footprint of about 80% is contrary to the public interest")} and {q(NOD, 1, "the lot's small size is shared by other lots on the road and is not a special condition.")} Both rest on facts above that are wrong or incomplete.

## Procedure

The Rules of Procedure: {q(RULES, 2, "6.4 The applicant shall be given an opportunity to respond to comments and questions before the public portion is closed.")} The transcript shows the public portion closed without that opportunity (00:15:30 to 00:19:30).

Filing: the decision was {q(NOD, 1, "Filed with the Town Clerk April 10, 2031.")}, two business days after the vote, within the 5 business days of RSA 676:3, II.
"""

FILES["main/motion.md"] = f"""# Motion for rehearing, Case 2031-07 (draft as filed May 6, 2031)

To the Alder Hollow Zoning Board of Adjustment. The applicant moves for rehearing of the decision of April 8, 2031 denying the variance for 14 Quarry Brook Road. Under RSA 677:3, I the motion must {s("rsa-677-3", "set forth fully every ground upon which it is claimed that the decision or order complained of is unlawful or unreasonable")}; every ground follows.

> [!NOTE] WHY: A ground not in this motion cannot be raised later in court (RSA 677:3, I). That is why every ground is listed, even the smaller ones.
> CHECK: A New Hampshire land-use attorney reviews this motion before it is filed.

## Ground 1: The decision rests on an incorrect footprint figure

The Board's first reason was {q(NOD, 1, "the increase in footprint of about 80% is contrary to the public interest")} The ordinance counts roofed porches and excludes uncovered decks [[ex:B p.2]]. The correct increase is {{{{fact:net_new_sf}}}}, {{{{fact:net_new_pct}}}} of existing building coverage [[ex:A p.1]] [[ex:A p.2]].

> [!NOTE] THE BOARD MAY SAY: "The applicant's own narrative said 80%."
> YOUR ANSWER: It did, and it was wrong; the plans filed with it show the correct figures. A decision based on a mistaken fact is unreasonable.

## Ground 2: "The biggest house on the road" is contradicted by the town's own records

{v("00:12:05", "That would be the biggest house on the road.")} The town's assessing summaries show three larger footprints on Quarry Brook Road [[ex:C p.1]].

## Ground 3: Hardship was judged on the wrong condition

The Board found {q(NOD, 1, "the lot's small size is shared by other lots on the road and is not a special condition.")} The statute asks about {s("rsa-674-33", "owing to special conditions of the property that distinguish it from other properties in the area")}. The special conditions argued here are different: the house already sits {{{{fact:side_existing_ft}}}} from the side line, so any addition on that side needs Section 7.1 relief; the pond-side buffer condition of 2019 limits the rear [[ex:D p.1]]; and the addition replaces an existing roofed porch built under permit [[ex:E p.1]].

## Ground 4: The front setback relief was not needed

Table 5-1 note 3 (front-yard averaging) sets the required front setback at the average of the adjoining houses, {{{{fact:adjoining_front_avg_ft}}}} [[ex:B p.3]]. The proposed {{{{fact:front_proposed_ft}}}} meets it, so the Board decided relief the ordinance did not require.

## Ground 5: The applicant was not given the response the Rules provide

{q(RULES, 2, "6.4 The applicant shall be given an opportunity to respond to comments and questions before the public portion is closed.")} The Chair closed the public portion directly: {v("00:19:30", "Then I'll close the public portion and we'll go into deliberation.")}

## Ground 6: Prior grants on the same road were not considered

The Board granted front setbacks of 18 ft, 20 ft and 17 ft, and Section 7.1 relief, on Quarry Brook Road between 2016 and 2026 [[ex:F p.1]] [[ex:G p.1]] [[ex:H p.1]].

## Request

Grant rehearing and decide the application on the correct figures, with the applicant given the opportunity Rule 6.4 provides.
"""

FILES["main/after-denial.md"] = f"""# After the rehearing was denied

The Board denied rehearing: {q(REH, 1, "Motion by Ms. Daley to deny the motion for rehearing. Seconded by Mr. Ostrander. Vote 3-2, Mr. Ingram and Ms. Whitcomb opposed. Motion carries.")}

There are three paths. This package does not recommend one; take these questions to a New Hampshire land-use attorney.

## 1. Superior court

{s("rsa-677-4", "within 30 days after the date upon which the board voted to deny the motion for rehearing")}. Due {{{{fact:appeal_due}}}}. The burden is on the appellant: {s("rsa-677-6", "the burden of proof shall be upon the party seeking to set aside any order or decision")}. Only grounds in the motion for rehearing can be argued (Grounds 1 to 6).

## 2. Housing Appeals Board

{s("rsa-679-6", "Appeals shall be filed with the board within 30 days of the final decision")}. Also due {{{{fact:appeal_due}}}}. Choosing it gives up the superior court: {s("rsa-679-7", "An election by any party to bring an action before the board shall be deemed a waiver of any right to bring an action in the superior court")}.

## 3. A new application

A smaller or relocated addition, filed with the corrected figures, neighborhood data, prior grants, support letters and a Section 7.1 argument. Ask the land use office whether a materially different application can be heard.

> [!NOTE] CHECK: [CONFIRM] filing fees and current procedures on the court's and the Housing Appeals Board's own websites.
"""

SOURCES_B = [
    {"id": "rsa-677-3", "title": "RSA 677:3 Rehearing by Board of Adjustment", "short": "RSA 677:3",
     "url": "https://gc.nh.gov/rsa/html/LXIV/677/677-3.htm", "file": STATUTES, "pages_relied_on": "I", "used_in": "main/motion.md", "checked": "2026-11-30"},
    {"id": "rsa-677-4", "title": "RSA 677:4 Appeal from Decision on Motion for Rehearing", "short": "RSA 677:4",
     "url": "https://gc.nh.gov/rsa/html/LXIV/677/677-4.htm", "file": STATUTES, "pages_relied_on": "30 days", "used_in": "main/after-denial.md", "checked": "2026-11-30"},
    {"id": "rsa-677-6", "title": "RSA 677:6 Burden of Proof", "short": "RSA 677:6",
     "url": "https://gc.nh.gov/rsa/html/LXIV/677/677-6.htm", "file": STATUTES, "pages_relied_on": "burden", "used_in": "main/after-denial.md", "checked": "2026-11-30"},
    {"id": "rsa-679-6", "title": "RSA 679:6 Housing Appeals Board appeals", "short": "RSA 679:6",
     "url": "https://gc.nh.gov/rsa/html/LXIV/679/679-6.htm", "file": STATUTES, "pages_relied_on": "I", "used_in": "main/after-denial.md", "checked": "2026-11-30"},
    {"id": "rsa-679-7", "title": "RSA 679:7 Jurisdiction", "short": "RSA 679:7",
     "url": "https://gc.nh.gov/rsa/html/LXIV/679/679-7.htm", "file": STATUTES, "pages_relied_on": "I (waiver)", "used_in": "main/after-denial.md", "checked": "2026-11-30"},
]


def _write(case, files):
    for rel, text in files.items():
        p = case / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def _sources_md(case, srcs):
    (case / "sources" / "sources.md").write_text(
        "# Sources\n\n| Source | Link or file | Relied on | Checked |\n|---|---|---|---|\n" +
        "\n".join(f"| {x['title']} | {x.get('url') or x.get('file')} | {x['pages_relied_on']} | {x['checked']} |"
                  for x in srcs) + "\n")


def build_mode_a(fixtures, case):
    fixtures, case = Path(fixtures), Path(case)
    if case.exists():
        shutil.rmtree(case)
    (case / "inputs" / "town").mkdir(parents=True)
    for f in INPUTS:
        shutil.copy(fixtures / "inputs" / f, case / "inputs" / f)
    for f in PRE_HEARING_TOWN:
        shutil.copy(fixtures / "town" / f, case / "inputs" / "town" / f)
    _write(case, FILES_A)
    (case / "data" / "neighborhood.csv").write_text(
        "address,lot_sf,footprint_sf,living_area_sf,year_built,coverage_pct,source\n" +
        "\n".join(f"{a},{l},{f},{la},{y},{f / l * 100:.1f},{CARDS} p.1" for a, l, f, la, y in nb) + "\n")
    (case / "case.json").write_text(json.dumps({"mode": "A", "town": "Alder Hollow (fictional)", "case_no": "2031-07",
                                                "address": "14 Quarry Brook Road", "facts": FACTS}, indent=1))
    (case / "exhibits").mkdir()
    (case / "exhibits" / "exhibits.json").write_text(json.dumps(
        [{"letter": l, "file": f, "title": t, "description": d, "include": True} for l, f, t, d in EXHIBITS], indent=1))
    (case / "sources").mkdir()
    (case / "sources" / "sources.json").write_text(json.dumps(SOURCES, indent=1))
    _sources_md(case, SOURCES)
    return case


def build_mode_b(fixtures, mode_a, case):
    fixtures, mode_a, case = Path(fixtures), Path(mode_a), Path(case)
    if case.exists():
        shutil.rmtree(case)
    shutil.copytree(mode_a, case, ignore=shutil.ignore_patterns("exports"))
    for d in ("main", "hearing", "letters", "engineer"):
        shutil.rmtree(case / d, ignore_errors=True)
    (case / "checklist.md").unlink()
    for f in ("minutes-2031-04-08.pdf", "notice-of-decision-2031-07.pdf", "minutes-2031-05-27.pdf"):
        shutil.copy(fixtures / "town" / f, case / "inputs" / "town" / f)
    shutil.copy(fixtures / "inputs" / "hearing-2031-04-08.srt", case / "inputs" / "transcript.srt")
    _write(case, FILES_B)
    cj = json.loads((case / "case.json").read_text())
    cj["mode"] = "B"
    cj["facts"].update({
        "vote_date": {"value": "April 8, 2031", "source": "minutes-2031-04-08.pdf p.1; notice of decision", "verified": True},
        "rehearing_due": {"value": "Thursday, May 8, 2031", "source": "deadline tool: RSA 677:2, RSA 21:35", "verified": True},
        "rehearing_vote_date": {"value": "May 27, 2031", "source": "minutes-2031-05-27.pdf p.1", "verified": True},
        "appeal_due": {"value": "Thursday, June 26, 2031", "source": "deadline tool: RSA 677:4 and RSA 679:6, I", "verified": True},
    })
    (case / "case.json").write_text(json.dumps(cj, indent=1))
    srcs = json.loads((case / "sources" / "sources.json").read_text()) + SOURCES_B
    (case / "sources" / "sources.json").write_text(json.dumps(srcs, indent=1))
    _sources_md(case, srcs)
    return case


if __name__ == "__main__":
    out = Path(sys.argv[2])
    build_mode_b(sys.argv[1], build_mode_a(sys.argv[1], out / "mode-a"), out / "mode-b")
    print(f"worked example case folders written to {out}")
