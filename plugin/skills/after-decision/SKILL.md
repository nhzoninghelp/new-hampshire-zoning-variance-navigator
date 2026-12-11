---
name: after-decision
description: "Help a New Hampshire homeowner after a ZBA decision: compute the deadline, draft a motion for rehearing that sets out every ground (grounds left out are lost on appeal), list the filing steps, and after a rehearing is denied explain the paths - superior court, Housing Appeals Board, or a new application - with their deadlines and costs. Use when a variance was denied or granted with conditions, or a rehearing was denied."
---

# After the decision

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.* Say clearly that a motion for rehearing or an appeal is a legal filing and an attorney
should review it before it is filed.

## 1. Deadline first

`deadline` with the vote date (from hearing-review; `[CONFIRM]` if from video only):
`rehearing` after the decision, `superior_court` or `hab` after a rehearing is denied. Put the
date, rule and source at the top of `checklist` and of the main document.

## 2. Motion for rehearing (`main/motion`)

Quote RSA 677:2 and RSA 677:3, I with `get_nh_statute`: the motion must "set forth fully every ground",
and **a ground not in the motion cannot be raised later in court**. So list every ground, each
as its own numbered section:

- the ground in one sentence ("The Board relied on an incorrect footprint increase");
- what the record shows, with citations (`[[vid:]]`, `[[rec:]]`, exhibits);
- why it matters (which criterion or rule);
- what the Board should do (grant rehearing and consider the correct figure).

Typical grounds to check (from hearing-review, plan-review, ordinance-check): wrong facts
relied on; criteria applied incorrectly (for example hardship judged on a condition every lot
shares instead of the property's special conditions); sections noticed but not decided;
missing findings or reasons (RSA 676:3, I); procedure not followed (Rules of Procedure);
evidence that existed but wasn't presented (explain why). New evidence has limits: the
rehearing is decided on the record; ask the attorney.

Side notes on each ground: WHY / THE BOARD MAY SAY / YOUR ANSWER / CHECK. Then the checklist:
the town's rehearing form and fee if any, who must receive a copy, and filing in person or how
the town accepts it, by the deadline (received, not mailed).

## 3. After a rehearing is denied

Explain, quoting the statutes (`get_nh_statute`):
- **Superior court** (RSA 677:4): petition within 30 days of the vote denying rehearing; the
  burden is on the appellant (RSA 677:6); filing fee `[CONFIRM]` with the court.
- **Housing Appeals Board** (RSA 679:6, 679:7): appeal within 30 days; choosing it waives the
  superior court; fee `[CONFIRM]` on the board's site; decided on the certified record.
- **A new, different application** (smaller or relocated), avoiding the same request.
Compute both deadlines with `deadline`. Never recommend one path over another; list the
questions to take to an attorney.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
