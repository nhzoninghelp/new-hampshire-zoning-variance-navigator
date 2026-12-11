---
name: ordinance-check
description: "Find every section of a New Hampshire town's current zoning ordinance that a homeowner's project touches - dimensional table, its footnotes, definitions such as building coverage, nonconforming structures, overlay districts - and compare the relief actually needed with the relief requested in the application and the relief published in the hearing notice. Quotes exact text with section, page and edition. Use when someone asks which zoning rules apply, whether they asked for the right relief, or what the ordinance says about setbacks, coverage or expansion of a nonconforming house."
---

# Ordinance check: what relief is really needed?

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

## Get the right text

1. `find_town_sources` gives the ordinance address and edition held in the registry. Open it with
   `get_document_text`. If the ordinance is under `link_only` (eCode360 and similar code sites
   ask automated readers to stay away), ask the user to save the zoning chapter as PDF from their
   browser and share it (in the case folder, `inputs/ordinance/`) with the "current through" date
   shown on the site, then read that file. State the edition and amendment date at the top of every output, and
   check the town's website for a newer edition (towns amend at Town Meeting each spring). If the
   edition can't be confirmed as current, mark every quote `[CONFIRM] edition`.
2. Search the text (`search_index` after it is saved, or read the table of contents) for:
   - the dimensional table for the district (lot area, frontage, setbacks, coverage, height) and
     **every footnote to it**: front-yard averaging, corner lots, lots of record, shore frontage;
   - definitions used by the table: building coverage (do roofed porches, decks, sheds count?),
     lot coverage or impervious surface, setback, front yard, structure, story, height;
   - nonconforming structures and lots (enlargement, expansion of volume, replacement);
   - overlays: shoreland, wetland, watershed, aquifer, flood;
   - accessory structures, decks and steps, and anything the plan shows that is unusual.
3. Quote each rule word for word with its page:
   `[[rec:<ordinance url or file> p.N "exact words"]]`, one extract file per document in
   `records/ordinance-<edition>`.

## Compare three lists

| Rule (section) | Needed by the plan? | Requested in the application? | In the published notice? | Argued in the narrative? |

- Needed but not requested or not noticed: a notice gap can mean the Board cannot grant it
  without re-noticing. Flag it first.
- Requested but not needed (for example, a footnote such as front-yard averaging reduces the
  required setback): say so with the arithmetic; less relief is easier to grant.
- Noticed but not argued: the narrative must address every section the Board will vote on.

## Output

`analysis/relief-needed`: the table above, then one paragraph per gap with the quote and the
arithmetic, and side notes (WHY / THE BOARD MAY SAY / YOUR ANSWER / CHECK). Facts such as
`required_front_setback_ft` and `averaged_front_setback_ft` go into `case` with sources.
Plain English: explain "setback", "nonconforming", "relief", "notice" the first time.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
