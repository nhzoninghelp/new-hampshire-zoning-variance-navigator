---
name: engineer-engagement
description: "Review what a homeowner's engineer or surveyor was hired to do for a New Hampshire ZBA variance - who prepares, who signs, who attends the hearing, what revisions cost - and produce a checklist of what to agree in writing before the hearing. Use when someone shares an engineer's proposal or contract, or worries the engineer won't be at the hearing or won't fix the plans."
---

# Engineer engagement: who does what, in writing

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

Read the proposal or contract the user shared (kept in `inputs/`). Quote each relevant line
(`[[rec:inputs/<file> p.N "..."]]`). Check:

1. **Who attends the hearing.** "Attend the hearing" without a name lets the firm send someone
   who did not prepare the plans and can't answer questions. Ask for the engineer of record by
   name, and a backup who has read the file.
2. **What is delivered and when:** sheets, revisions, the zoning summary, a stamped plan, the
   narrative, an exhibit board; the date it must be ready (the town's filing deadline before the
   hearing, from case-intake).
3. **Corrections:** that findings from the plan-review skill will be fixed before filing at no
   extra cost when they are the firm's errors; that all sheets carry the same revision and date.
4. **Responsibility for numbers:** the firm confirms coverage and setback figures in writing,
   using the ordinance definitions (from ordinance-check).
5. **Continuances and rehearing:** cost to attend a continued hearing or a rehearing.

## Output

`engineer/engagement-checklist`: each item with what the contract says (quoted) or
"not stated", why it matters, and the sentence to ask for. A short, polite e-mail draft the user
can adapt. Never send anything.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
