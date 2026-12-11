---
name: after-decision
description: "Help a New Hampshire homeowner after a ZBA decision: compute the deadline, draft a motion for rehearing that sets out every ground (grounds left out are lost on appeal), list the filing steps, and after a rehearing is denied explain the paths - superior court, Housing Appeals Board, or a new application - with their deadlines and costs. Also drafts an appeal of a zoning administrator's decision to the ZBA. Use when a variance was denied or granted with conditions, a rehearing was denied, or an administrative decision is being appealed."
---

# After the decision

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.* Say clearly that a motion for rehearing or an appeal is a legal filing and an attorney
should review it before it is filed.

## 1. Deadline first

`deadline` with the vote date (from hearing-review; `[CONFIRM]` if from video only):
`rehearing` after the decision, `superior_court` or `hab` after a rehearing is denied. Put the
date, rule and source at the top of `checklist` and of the main document, with the date the
minutes and written decision were due (the result's records date) and the date they actually
appeared.

## 2. Motion for rehearing (`main/motion`)

Quote RSA 677:2 and RSA 677:3, I with `get_nh_statute`: the motion must "set forth fully every ground",
and **a ground not in the motion cannot be raised later in court** unless the court allows it
for good cause (quote the statute's own words, not this summary). Town handouts may predate the
2024 change to who may file (RSA 677:2); go by the statute.

**Expect the paper to be all the Board reads.** Many Boards decide a motion for rehearing at
their next meeting, often in a few minutes and without hearing the person who filed it. A
presentation or slides are unlikely to be used. The question the Board asks itself is usually
"did we make an error of law, or is there new information that could not have been presented
at the hearing?" A motion that re-argues the case at length is easily read as disagreement with
the Board. Write for that reader.

### Format

1. **Caption:** the Board's name, the case number, the property (address, map and lot), the
   title "Motion for Rehearing under RSA 677:2", and who files it (applicant, owner or abutter).
2. **One-page summary:** the decision and vote date, the deadline met, and the grounds in one
   line each, numbered.
3. **Grounds**, each its own numbered section:
   - the ground in one sentence, framed as what the Board did wrong: an error of law, a finding
     the record doesn't support, a required finding missing, a procedure not followed, or new
     evidence that could not have been presented at the hearing (say why it could not);
   - **the Board's words first**, quoted from the written decision, minutes or video
     (`[[vid:]]` until minutes exist, then `[[rec:]]` with the page), then the rebuttal with the
     record that shows otherwise. If no decision, minutes or transcript exists yet, leave a
     `[CONFIRM]` placeholder; never paraphrase the Board;
   - **why it changes the outcome:** which criterion or rule the error decided. A wrong number
     that doesn't change the result is easily dismissed as "not significant"; show that it does;
   - what the Board should do (grant rehearing and decide on the correct figure, make the
     missing findings, and so on).
4. **Request for relief:** grant the rehearing; list anything else asked.
5. **Exhibit index:** lettered exhibits with page counts; the record cited by page or video
   time.
6. **Signature block** with name, mailing address and date, and a line stating how and when a
   copy was delivered to the land use office (and to the applicant, when the filer is not the
   applicant and the town asks for it).

### Grounds to check

From hearing-review, plan-review and ordinance-check:

- wrong facts the Board relied on (a percentage or area the plans don't support);
- a limit the Board applied that the ordinance doesn't contain (for example an "expansion
  percentage" where the ordinance only limits lot coverage): quote the ordinance;
- criteria applied incorrectly (hardship judged on a condition every lot shares instead of the
  property's special conditions);
- **findings missing**: no finding on one or both parts of the hardship test, or "no evidence"
  on a criterion where evidence was in the record (RSA 676:3, I requires written findings and
  reasons);
- sections noticed but not decided;
- procedure not followed under the Board's Rules of Procedure (an alternate who was not seated
  taking part, a motion worded so it is unclear what was voted, the applicant not allowed the
  response the rules give);
- evidence that existed but wasn't presented: explain why. New evidence has limits; the
  rehearing is decided on the record; ask the attorney.

Side notes on each ground: WHY / THE BOARD MAY SAY / YOUR ANSWER / CHECK.

### Filing

Checklist: the town's rehearing form and fee if any; the copies the office asks for; who must
receive a copy; filing in person or how the town accepts it, by the deadline (**received**, not
mailed). Some Rules of Procedure count the 30 days differently from the statute (for example
from the next day the office is open): compute both and file by the earlier date. If the
Rules are a scan the tools can't read, ask the user to paste the rule, and until then use the
statute date and mark it `[CONFIRM]`. Keep proof of
the date received. When the minutes or written decision came late, note the dates
(`deadline` gives the date they were due) for a possible amendment.

## 3. After a rehearing is denied

Explain, quoting the statutes (`get_nh_statute`):
- **Superior court** (RSA 677:4): petition within 30 days of the vote denying rehearing; the
  burden is on the appellant (RSA 677:6); grounds not in the motion for rehearing cannot be
  raised unless the court allows them for good cause (RSA 677:3, I). Prepare for the attorney a one-page outline: the decision, the grounds from the motion,
  the record citations, and the deadline. Filing fee `[CONFIRM]` with the court.
- **Housing Appeals Board** (RSA 679:6, 679:7): only for decisions on housing or housing
  development (RSA 679:5, I), so `[CONFIRM]` that the case qualifies; appeal within 30 days; choosing it gives up
  the superior court; filing fee $250 (RSA 679:13) `[CONFIRM]` on the board's own site; decided
  on the certified record.
- **A new, different application** (smaller or relocated), avoiding the same request.
Compute both deadlines with `deadline`. Never recommend one path over another; list the
questions to take to an attorney.

## 4. Appeal of an administrative decision

When the issue is a decision of the zoning administrator or building inspector (a permit
refused, an interpretation of the ordinance), the route is an appeal to the ZBA (RSA 674:33,
I(a)(1) and RSA 676:5): a notice of appeal "specifying the grounds thereof", filed with the
officer and with the Board within 30 days (`deadline` with `admin_appeal`; its notes explain
the uncertain start date). Draft it like a motion: the decision appealed (date, officer,
words), each ground with the ordinance text, and what the Board should decide.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
