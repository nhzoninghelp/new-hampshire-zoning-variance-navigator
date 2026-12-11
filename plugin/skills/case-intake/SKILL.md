---
name: case-intake
description: "Start or resume a New Hampshire Zoning Board of Adjustment case folder for a homeowner or a neighbor: asks whether the hearing is still ahead (review the filing) or a decision has been made (rehearing or appeal), gathers the documents and key dates, computes the filing deadlines, and sets up the case facts file, the to-do checklist and the folder. Use when someone says they have a ZBA hearing, a variance application, a denial, or wants help with a zoning board case in NH."
---

# Case intake: set up the case folder

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

## 1. Which situation?

Ask first whether the user is the **applicant or owner**, or a **neighbor or abutter** following
someone else's case.
- **Mode N, a neighbor:** save the hearing notice in `inputs/` with the date it was received;
  run `find_town_sources`; record the hearing date, the office's deadline for written comments
  and the newspaper notice date if known; create the folder (section 4) with `mode` set to
  `neighbor`; then go to the application-review skill. Sections 3a and 5 are for applicants.

For the applicant, ask one question: **has the Board already voted?**
- **Mode A, before the first hearing:** the goal is a filing the Board can grant: correct
  numbers, every section addressed, neighborhood facts, support letters, a plan for the hearing.
- **Mode B, after a decision:** the goal is a motion for rehearing (RSA 677:2) and, if that is
  denied, the choice between the superior court (RSA 677:4) and, for housing cases, the
  Housing Appeals Board (RSA 679). Quote the rules with `get_nh_statute`; do not paraphrase deadlines.

## 2. What the user has

Ask for the files they have, and save them unchanged in `inputs/`: application, narrative,
plan set, hearing notice, engineer's proposal or contract, letters or e-mails from neighbors;
in Mode B also the notice of decision, the minutes, and the meeting video or a transcript
(keep a transcript in `inputs/` as `transcript`, with its original ending). Ask for the property address,
town, map and lot, and zoning district. Never ask for anything the town's records don't need.

Then `find_town_sources` for the town and show the user which official sources exist (ordinance
edition, Rules of Procedure, agendas and minutes, assessing). Sources under `link_only` can't be
opened by the plugin: give the user the address and the steps it returns, and ask them to save the
files into `inputs/`. If the town isn't covered, say so and continue with the documents the user
provides and pages on the town's own website.

## 3. Dates and deadlines

- Mode B: the **vote date** (not the date the notice was mailed). Take it from the minutes or the
  notice of decision; if it only comes from a video, mark it `[CONFIRM]`. Call `deadline` with
  `type` = `rehearing` (or `superior_court` / `hab` after a rehearing was denied) and copy the
  result's rule, date and source into `checklist` at the top. Also note RSA 676:3, II: minutes
  and the written decision must be on file within 5 business days of the vote; if they were late,
  RSA 677:2 allows the motion to be amended (quote both with `get_nh_statute`).
- Mode A: hearing date, the town's filing deadline for new material, and when abutter letters
  must be in.

## 3a. Mode A: before filing

Put a pre-filing list in `checklist`, each line with the town's own wording and source:

- the application form, signed by the owner, and the owner's authorization if someone else
  applies or presents (town-correspondence drafts it);
- paper copies and the digital copy the town asks for (a missing digital copy can get a package
  returned);
- the abutter list and mailing labels, in the number of sets required, and the fees
  (abutter-notice);
- every ordinance section the project needs, so the notice lists them all (ordinance-check); a
  section left out means the case is advertised again and heard a month later;
- reviews by other boards that the property's location triggers (Conservation Commission for
  wetland or shoreland overlays, a historic district commission), and when they meet;
- plans that are current and match the narrative (plan-review).

## 4. Create the folder

`case` with `mode`, `town`, `case_no`, `address`, `map_lot`, `district`, and facts such as
`vote_date`, `hearing_date`, `deadline_*` (each with `source` and `verified`); `checklist`
(deadline first, then documents to get, then the next skills to run); empty `main/`, `analysis/`,
`records/`, `data/`, `engineer/`, `letters/`, `hearing/`, `inputs/`, `exports/`, `exhibits/exhibits` (`[]`), `sources/sources`.

## 5. Next steps to suggest

- Modes A and B: go through variance-pitfalls, the twelve problems that most often sink a request.
- Mode A: ordinance-check, abutter-notice, plan-review, property-history, precedent-research,
  neighborhood-data, then criteria-builder, neighbor-outreach and hearing-prep;
  town-correspondence for the submission and any questions to the office.
- Mode B: hearing-review first (what the Board relied on), then ordinance-check and
  precedent-research for grounds, then after-decision; town-correspondence to ask for the
  written decision and minutes if they are not yet out.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
