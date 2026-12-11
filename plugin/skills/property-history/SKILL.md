---
name: property-history
description: "Find the recorded history of one New Hampshire property relevant to a zoning case: earlier ZBA and Planning Board decisions and their conditions, building permits, and what the plan notes say about them. Use when a homeowner needs to know what was approved on their lot before, whether conditions still apply, or whether a porch, shed or deck was lawfully built."
---

# Property history

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

1. Earlier ZBA cases on the lot: `search_zba_cases` with the property's street and read the
   rows for the same address or map/lot (`map_lot` column). Read each decision in the minutes
   (`get_meeting_document`) and quote the motion, any **condition** (buffers, limits on use or
   size, "per plan") and the vote.
2. Planning Board approvals, if the town posts them (`find_town_sources`); otherwise ask the
   user to request them from the land use office.
3. Building permits and certificates of occupancy: usually not online. Ask the user for copies
   or tell them how to request the property file from the building department. A permit proves
   a structure (for example a roofed porch) was lawfully built, which matters when it is counted
   as existing building coverage or as a lawful nonconforming structure.
4. Plan notes that mention earlier approvals: compare what the note says with the record, word
   for word. A condition the plan breaks is a finding for plan-review.
5. Suggest photographs: of anything a condition protects (a vegetated buffer), of the structure
   being replaced, of the street.

## Output

`records/property-history`: one line per record (date, what, source address or "user's copy",
page, quote, conditions, still applies?). Exhibits worth attaching go into
`exhibits/exhibits` (the user's own copies stay in `inputs/`).

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
