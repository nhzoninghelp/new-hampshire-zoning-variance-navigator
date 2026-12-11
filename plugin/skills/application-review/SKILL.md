---
name: application-review
description: "Help a New Hampshire abutter or neighbor review someone else's ZBA application before the hearing: whether they were entitled to notice and got it, what relief is requested and under which sections, whether the numbers and plans hold up, how the five variance criteria are argued, and a factual comment letter to the Board and a short speaking outline. After the decision, points to the rehearing rights abutters have under RSA 677:2. Use when someone received a hearing notice about a neighbor's project, or wants to understand or respond to an application."
---

# Reviewing a neighbor's application

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

The goal is a fair, factual review. A neighbor may support, object or simply want to
understand. Work only from the public record (the notice, the application file, the plans,
the town's records) and what the user knows first-hand. Don't look up personal details about
the applicant beyond what is in the record, and keep every comment about the project, not the
people.

## 1. Standing and notice

- Quote RSA 672:3 with `get_nh_statute`: is the user an abutter (entitled to notice), or a
  person whose land is directly affected (may testify but is not entitled to notice)?
- The statute doesn't define "adjoins". A lot that touches the property only at a corner point
  is often treated as adjoining, but mark it `[CONFIRM]` for an attorney and note whether the
  town mailed a notice. For a lot across a street or stream, apply the perpendicular-line and
  50-foot test on the tax map (abutter-notice, section 2), not a judgment by eye.
- A notice missing for someone else is that owner's right to raise. The user can ask the office
  about it once, neutrally, in writing.
- Did the notice reach them by verified mail at least 5 days before the hearing, and was it in
  the newspaper (RSA 676:7, I)? Does it list every section the project needs? Use the
  abutter-notice and ordinance-check skills. A defect is something to raise in writing before
  or at the hearing; raised only afterwards it carries less weight.

## 2. Get the application file

The application, narrative, plans and staff comments are public records. Many towns post them
with the agenda (`list_zba_meetings`, `get_meeting_document`); otherwise draft a request with
town-correspondence (RSA 91-A:4). Save copies unchanged in `inputs/`.

## 3. Review

Use the same checks the applicant should have done, from the other side. When the other
skills are run for a neighbor, their findings go into `analysis/application-review`, not
`engineer/findings` or `main/criteria`; their "questions for your engineer" become questions
for the Board, and their options needing less relief become conditions the user could suggest.
Go through variance-pitfalls as well, to see what the application is missing.

- **Relief:** ordinance-check: what the project needs against what was requested and noticed.
- **Numbers and plans:** plan-review: recompute coverage, setbacks and the size increase with
  the method shown; compare the sheets, the application and the narrative; check the plans are
  current.
- **The five criteria** (RSA 674:33, I(a)(2) and I(b)): run the criteria self-check in the
  criteria-builder skill on the applicant's narrative. Note which criteria are argued with facts
  about this lot and which are not, and whether both parts of the hardship test are addressed.
- **History and neighborhood:** property-history (earlier variances and conditions on the lot),
  precedent-research (what the Board granted or denied nearby), neighborhood-data (sizes nearby).
  Cite earlier cases by date, case number and map and lot, not by the applicant's name.
- **Effects on the user's property:** distance to their line, view, drainage, light, privacy,
  traffic. Ask for facts the user can show: photos with dates, measurements, a survey.

Write `analysis/application-review`: what is requested; what checks out; what doesn't, each
with its source; open questions; and what the user's concerns or support rest on.

Hold the user's own claims to the same standard as the applicant's: lower property values,
flooding, lost light or privacy need a dated fact or exhibit, or are stated as a concern, not
as a fact. Say what checks out in the application, including special conditions of the lot the
applicant could have argued. No guesses about future use or about the people.

## 4. Comment letter and speaking outline

- A letter to the Board through the land use office, by the office's deadline (see
  town-correspondence): who the user is and where their property is, the facts, which criterion
  each fact concerns, and what they ask (deny, grant, grant with a condition such as screening
  or a drainage plan). One or two pages; exhibits lettered.
- Neighbors who support the project can use the neighbor-outreach support letter instead.
- A three-minute speaking outline for the public part of the hearing (hearing-prep, the
  neighbor's part): name, address and whether the user is an abutter; the points in order, the
  exhibit for each, and the correct figures; any condition the user asks for. A neighbor usually
  speaks once, in the part for those in favor or opposed, with no rebuttal, so every correction
  goes into that turn. Once the Board starts deliberating, the public can no longer speak.

## 5. After the decision

Quote RSA 677:2 with `get_nh_statute`: since 2024 a motion for rehearing may be filed by the
selectmen, any party to the action or proceedings, or an abutter as defined by RSA 672:3. A
person who is only "directly affected" counts as an abutter for testimony only, so may not
qualify; mark it `[CONFIRM]` and suggest asking an attorney. If the town's Rules or handouts
word this differently (many predate 2024), quote both and go by the statute.

The 30 days run from the vote (`deadline` with `rehearing`), which may be at a later meeting
than the hearing. The rules for the motion are the same as for the applicant: see
after-decision. Grounds must come from the record, so what the user said or filed before the
vote matters.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
