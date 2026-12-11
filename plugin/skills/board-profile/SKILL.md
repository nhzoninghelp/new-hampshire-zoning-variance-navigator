---
name: board-profile
description: "Summarize how a New Hampshire Zoning Board of Adjustment has handled requests like the homeowner's - recurring questions, concerns the members raise, grant and denial rates for similar relief, and how the hearing usually runs - using only the town's own minutes, each point cited to its source. Use when preparing for a hearing and the user asks what this Board cares about or how it usually decides."
---

# Board profile (facts only)

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

1. Scope: the last 12-24 months of meetings, plus similar cases from precedent-research.
   `list_zba_meetings` then `get_meeting_document` for the minutes; `search_index` for words such
   as "character", "footprint", "hardship", "neighborhood", "septic", "shoreland".
2. Record only what the minutes say, with page and quote: questions members asked, reasons
   given in denials, conditions commonly attached, which criteria were found not met.
3. Count similar requests (same kind of relief) granted and denied, each with its source address.
4. The order of the hearing and any time limits from the Rules of Procedure (quote them).

Never characterize individual members (no "strict" or "friendly"), never guess motives, and
don't use anything that isn't in an official record.

## Output

`analysis/board-profile`: recurring questions (each with 1-3 cited examples), common
conditions, grant/deny counts for similar relief, procedure, and "questions to be ready for".

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
