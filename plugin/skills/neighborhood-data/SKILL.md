---
name: neighborhood-data
description: "Build a table of nearby New Hampshire properties from the town's assessing records - lot size, building footprint, living area, year built - and show where a homeowner's proposal falls in that range, with coverage computed and every row cited to its source. Use when the Board or neighbors say a house would be too big or out of character, or a homeowner wants facts about the size of homes on their street."
---

# Neighborhood data

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

1. Agree the set with the user: the same street and the adjacent streets, or the 10-20 nearest
   lots; include both sides of the street and any lots the Board mentioned.
2. `get_property_card` for each address or map/lot (one card per call; the site is asked once
   per lot). If it returns `choose_one`, ask the user which parcel and call again with that
   address and map/lot. Cite the returned `card_url` with the `read_on` date. Where it returns
   `manual` instructions (the town's assessing site can't be read automatically), give the user
   the steps and ask them to save each card as PDF and share it in the conversation (in the case
   folder, `inputs/cards/`); then read those files.
3. For each lot record only what the card states: lot area, building footprint (from the sketch
   areas: say which parts are included, for example roofed porches), finished living area, year
   built, style. Write "not on card" where missing. **Never estimate a footprint from an aerial
   photo or a guess.** Setbacks are rarely on cards; use them only when a survey or plan gives them.
   Vision cards come with `footprint_from_sub_areas`: the roofed ground-level parts it counted, the
   parts it left out, and `not_classified` parts for you to settle against the ordinance's
   definition of building coverage (say which way you decided). Lot area on these cards is in
   acres: multiply by 43,560 and say it is rounded when the card gives one decimal (0.05 acre is
   about 2,200 sf). Cards leave owner names out; keep it that way in the table.
4. Compute coverage = footprint / lot area for each, with the arithmetic.
5. Place the proposal: rank of the proposed footprint and coverage among the neighbors, the
   median, and the largest three. Compare like with like (footprint with footprint).

## Output

`data/neighborhood` (a CSV table and a Markdown copy): address, map/lot, lot sf, footprint sf, living
area sf, year built, coverage %, source address or card file and page. Cite each row
(`[[rec:<card url or file> p.1 "<a value from the card>"]]`). A short paragraph: "The proposed
footprint of X sf would rank N of M on the street; three homes are larger." Side note with
THE BOARD MAY SAY / YOUR ANSWER for "biggest house on the road".

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
