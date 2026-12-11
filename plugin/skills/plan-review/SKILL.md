---
name: plan-review
description: Audit an engineer's or surveyor's work for a New Hampshire ZBA variance before the hearing. Reads the plan set (including scanned sheets), application and five-criteria narrative; recomputes lot area, setbacks, building coverage and net new footprint; checks plan dates against what was filed; and produces a findings report (confirmed / wrong / missing / unclear, each tied to a sheet and region) plus a polite numbered list of questions for the engineer. Use when a homeowner shares plans, a site plan, an application or a narrative for a zoning variance.
---

# Plan review: check the engineer's work before the Board sees it

Say once, at the start: *This is a document check, not legal or engineering advice. Have a New
Hampshire land-use attorney review the final filing, and the engineer confirm any corrected
figures.*

The goal is the first hearing. Numbers the Board relies on must be right, current and explained.
**Recompute, don't trust.** Never guess a value: if it can't be read clearly it is `unclear`.

## Inputs

Ask for (or find in the case folder's `inputs/`): the plan set PDF, the application form, the
narrative (five criteria), the hearing notice if published, and the town's coverage and
setback rules (from the ordinance-check skill or `records/`). Keep the user's files unchanged.

## Method

1. **Sheet index first.** Read every page of the plan set the user shared; scanned sheets have
   no text, so look at the page image. When the plans are also posted by the town (a meeting
   packet), `get_document_text` gives the text and flags scans with `needs_image_read`. List each
   sheet: number, title, date, revision, preparer. Save as a table in `analysis/plan-findings`.
2. **Read values area by area.** A full 24x36 sheet is too small to read reliably. For plans the
   town posted, use `get_document_page` with `region` (fractions of the page) around the zoning
   table, the building footprints, each dimension and the notes, at 150-200 dpi. For the user's
   own file, if you can't zoom in yourself, ask the user for a close-up screenshot of each area
   (zoning table, each dimension, the notes). For each value record: value, unit, sheet, area
   (e.g. `C-2, zoning table, upper right`), and confidence (clear / faint / unclear). Do not
   scale distances off the drawing; only written dimensions count.
3. **Recompute and show the arithmetic**, line by line, in a "Recomputation" table:
   - lot area from stated dimensions where possible, against the stated area;
   - existing and proposed building coverage = footprint / lot area;
   - each setback, measured to the **property line** (distance to pavement or road edge is
     stated separately if shown, never substituted);
   - **net new footprint** = proposed total footprint − existing footprint, where existing
     includes structures being removed, replaced or enclosed (porches, decks, sheds) **if the
     town's definition counts them as building coverage**. Quote the definition and its page.
     Show both the gross figure and the net figure and say which one the narrative uses.
4. **Compare** every number across sheets, the application, the narrative and the notice.
   Any difference is a finding.
5. **Dates and versions.** Are all sheets the same revision? Is any rendering or elevation
   older than the site plan? Is the plan the Board will see the one that was filed?
6. **Plan notes against town records.** Prior variances, conditions (buffers, limits), permits
   cited in notes: check them with the property-history skill or `search_zba_cases`
   (street = the property's street) and quote the record.
7. **Side issues the Board or Conservation Commission may raise:** septic design vs bedroom
   count (rooms that could be called bedrooms, e.g. a study with a closet), well, stormwater,
   shoreland or wetland setbacks, height, lot coverage limits, abutter list against current
   assessor records. Flag these as **sensitive**: the user decides how to handle them before
   filing.
8. **Narrative check.** Does it address all five criteria with facts about *this* lot? Does the
   hardship section start from the **special conditions of this property** that distinguish it
   from others in the area, and then show both parts of RSA 674:33, I(b)(1): (A) no fair and
   substantial relationship between the ordinance's general purposes and their application to
   this property, and (B) the proposed use is reasonable? (Or, failing that, the alternative
   test in I(b)(2).) Quote with `get_nh_statute`. Does it argue every section listed in
   the notice? Run the self-check in the criteria-builder skill (template text left in, claims
   without facts, missing hardship parts, footnotes, definitions).
9. **Could the need for relief be reduced or removed?** Smaller footprint, different placement,
   using the existing footprint, a lot line adjustment. List options for the engineer to price.

## Output

Write into the case folder (see the package-builder skill for conventions):

- `engineer/findings`: one row per finding: **Status** (confirmed / wrong / missing /
  unclear), **What**, **Where** (sheet + region, or document + page), **Our figure with
  arithmetic**, **Why it matters at the hearing**. Most important first.
- `engineer/questions`: a polite, numbered "Questions for your engineer" list the user can
  e-mail: short, specific, each tied to a sheet and a finding. No accusations.
- A **one-line figure for the presenter** for each key number, with its method ("the footprint
  grows from 1,400 to 1,820 square feet, 30 percent, counting the porch being enclosed as
  existing"), so no one has to work it out at the hearing.
- Facts into `case` (`lot_area_sf`, `existing_coverage_sf`, `net_new_footprint_sf`, ...),
  each with its source (`"source": "plan set p.2 C-2 zoning table"`) and `verified`.

**Records to compare the plans with:** the lot area on the plan, in the assessing records and in
earlier decisions (they often differ; say which one the plan uses and why), earlier variances
and their conditions, and the septic approval's bedroom count.

Plain English: explain "building coverage", "setback", "nonconforming" the first time.
