---
name: criteria-builder
description: "Draft a New Hampshire homeowner's argument on the five variance criteria of RSA 674:33 - public interest, spirit of the ordinance, substantial justice, property values, unnecessary hardship - from verified facts, with each point tied to a document or exhibit and side notes on what the Board may say and how to answer. Use when someone needs to write or fix the five-criteria narrative for a ZBA variance."
---

# The five criteria

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

Quote the criteria and the hardship test with `get_nh_statute` (RSA 674:33, I(a)(2) and I(b)). Build
from facts already verified in `case` and the analysis files; if a fact is missing, say
which skill gets it.

## For each criterion

Write 1-3 short paragraphs: the claim, the facts that support it (each with `{{fact:id}}` or
a citation tag), and the exhibit. Then a side note:

> [!NOTE] WHY: what the Board must find and why this fact matters
> THE BOARD MAY SAY: the likely objection (from board-profile or the hearing record)
> YOUR ANSWER: the short reply, with the exhibit letter
> CHECK: anything still [CONFIRM]

- **Public interest and spirit of the ordinance** (usually argued together): does the
  variance alter the essential character of the neighborhood or threaten health, safety or
  welfare? Use neighborhood-data (sizes), precedent-research (similar relief granted nearby),
  and the purpose of the specific rule (why setbacks exist: light, air, separation, access).
- **Substantial justice:** the loss to the owner if denied is not outweighed by a gain to the
  public.
- **Property values:** facts only (neighbors' support, similar grants without harm); don't
  claim an appraisal unless there is one.
- **Unnecessary hardship:** start with the **special conditions of this property that
  distinguish it from other properties in the area**. A condition every lot on the road shares
  is not one. Then (A) no fair and substantial relationship between the general purpose of the
  rule and its application to this property, and (B) the use is reasonable; or the alternative
  test of I(b)(2). Quote the statute; never state case law without a verified source.

Cover **every section in the hearing notice** (from ordinance-check), and use the correct
numbers (from plan-review), never the ones the Board misunderstood.

## Self-check before it goes to the Board

Run this on the draft (and on a narrative someone else wrote, such as the engineer's, or the
applicant's when a neighbor reviews it). Each problem found is a finding with the sentence it
concerns. Write them to `analysis/criteria-selfcheck`:

1. **Template text left in:** sentences about things this project doesn't involve (wildlife
   habitat, aquifers, commercial traffic for a home addition), another property's name or
   numbers, or a sentence that stops halfway. Boards notice, especially when it is read aloud.
2. **Claims without facts:** "similar to others in the neighborhood", "will not affect values",
   "in keeping with the character" with no table, photos, prior decisions or letters behind them.
   Each such claim needs a fact or exhibit, or should go.
3. **Hardship:** are the special conditions of this property named, and are both parts of the
   test (A and B) answered, or the alternative test? An answer that only describes what the
   owner wants is not a hardship argument. Phrases such as "the owner needs more room" or "the
   owner bought the lot knowing" point to a personal or self-created situation; the answer should
   rest on the land, not on the owner.
4. **Public interest and spirit of the ordinance:** does the answer show the variance would not
   alter the essential character of the neighborhood and would not threaten public health,
   safety or welfare, with facts for each, rather than repeating the words of the test?
5. **Every section in the notice argued**, including the nonconforming-structure section, and any
   footnote to the dimensional table that reduces the relief (front-yard averaging with abutting
   lots, lots of record).
6. **Definitions:** the ordinance's definition of the measure in question (what counts as lot
   coverage or building area: roofed area, decks, porches) quoted and applied. When the town
   publishes its ordinance only on an outside page the tools can't read, ask the user to paste
   the sections into `inputs/` and check against that.
7. **The key figures** (size increase, coverage before and after) the same as plan-review's
   recomputation, with the method stated in one line the presenter can say aloud.
8. **The plans described are the current ones** (dates match the plan set filed).

## Output

`main/criteria` (Mode A) or the grounds section of `main/motion` (Mode B, via
after-decision). Add the exhibits it relies on to `exhibits/exhibits`.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
