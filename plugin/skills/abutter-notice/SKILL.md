---
name: abutter-notice
description: "Build and check the abutter list for a New Hampshire ZBA application and make the mailing labels the town asks for: who must be notified under RSA 672:3 and RSA 676:7 (abutters across the street or stream, condominium associations, restriction holders, the applicant, the owner and the professionals the town form names), the printed abutter table, label sheets in the number of sets required, and the notice fees. Works from owner records the user copies from the town's assessing office or map viewer. Use when someone is preparing a variance or special exception application, or wants to check that the notice for a hearing went to everyone it should."
---

# Abutter list and mailing labels

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

A notice that misses someone can mean the hearing is held again a month later. The list is
the applicant's responsibility in most towns, and the town mails the notices from it.

## 1. The town's own rules first

Find the application packet (`find_town_sources`: forms and fees, or the user's copy in
`inputs/`) and copy into `checklist`, word for word, what it asks for:

- who counts as an abutter on the form. Some forms word it more widely than the statute (for
  example adding lots within a set distance diagonally). **Use whichever is wider**, and note both;
- how many sets of labels, which label size, and whether a printed list must go with them;
- the fee per abutter (notice by verified mail) and the newspaper notice fee;
- how fresh the owner records must be (some forms ask you to certify the assessing records as of
  a date only a few days before filing) and whether the rules differ for residential and
  commercial applications (some towns ask only commercial applicants for labels);
- the number of paper copies of the application and whether a digital copy is required.
  A package missing any of these may be returned and is not "received", so the hearing date
  moves.

Quote RSA 672:3 and RSA 676:7, I(a) with `get_nh_statute`; RSA 21:53 defines verified mail.

## 2. Who must be on the list

- **Abutters:** every lot that adjoins the property, and every lot directly across a street or
  stream, found the way RSA 672:3 says: perpendicular lines from the property's corners along the
  street or stream; any lot between the projected points, or within 50 feet of one, is an
  abutter. Draw it on the town's map viewer or tax map; don't judge by eye from a street view.
- **Shared ownership:** for a condominium or other association, the officers of the association
  (RSA 672:3). Assessing records usually show only the association's name: get the officers'
  names and mailing address from the association or its management company, and mark the row
  `[CONFIRM]` until you have them. For a manufactured housing park, the park owner and the tenants who own homes
  that adjoin or are across from the property.
- **Holders of conservation, preservation or agricultural preservation restrictions** on the
  property (RSA 676:7, I(a)): check the deed and any recorded easements.
- **The applicant, and the owner if different.**
- **Professionals**, when the town form asks for them: the engineer, surveyor, architect,
  wetland or soil scientist, and attorney whose work is in the application.

## 3. Owner records: the user supplies them

The plugin does not look up owners' names or mailing addresses. Ask the user to copy them from
the town's assessing office, the online assessing records or the map viewer, for each lot:
map and lot, owner name as recorded, mailing address, and the property's street address. A
property card from `get_property_card` can confirm a lot's map and lot and street address
(it does not include owners). Keep the user's copy unchanged in `inputs/`.

Check every row:

1. **Match by map and lot, not by street address.** A vacant lot may have no number, a
   "0 Road Name" address, or a letter suffix; listings and real estate sites are often wrong.
2. **Narrow strips and small unbuilt lots:** a strip between the property and a house can make
   the strip's owner the abutter and the house not one. Look closely at the tax map.
3. **Recent changes:** a lot line adjustment, subdivision or sale in the last year may not be
   on the map or the assessing records yet. Ask the user, and check the registry of deeds if
   anything looks out of date. Mark these rows `[CONFIRM]`.
4. **Trusts and companies:** use the name of the trust or company as owner, with the trustee's
   or registered representative's mailing address as recorded.
5. **Mailing address, not property address:** owners who live elsewhere get the notice at
   their mailing address.
6. **Several owners of one lot:** one row (and one label) per different mailing address, marked
   5a, 5b; owners at the same address share one row, with all names as recorded.
7. **Town-owned and state-owned land, roads and water bodies:** include the town or the state
   agency when the lot is theirs; a public road itself is not an owner.
8. **Duplicates:** RSA 672:3 defines an abutter as a person, so one owner of several abutting
   lots normally gets one notice. List every lot in the table, but print one label, unless the
   town's form says one notice per lot.

## 4. Outputs

- `data/abutters` (table, with a Markdown copy): map and lot, owner as recorded, mailing
  address, why the lot is on the list (adjoins, across the street, within 50 feet of a projected
  point, association, restriction holder, applicant, owner, professional), and source with the
  date it was read. Print it as the town's form wants (often map, lot, name, mailing address).
- `letters/mailing-labels` as a Word file laid out for the label size the town names. If it
  names none, use the common sheet of 30 labels (3 across, 10 down, each 2.625 by 1 inch, on letter
  paper), and say so. One label per row of the table: name on the first line, care-of line if
  any (for a trust, "care of" the trustee), street, then town, state and ZIP. Records often read
  "LAST FIRST": print the name as the record has it unless the town's form asks otherwise. Keep
  each line to about 30 characters and at most 5 lines, shortening only words like "Association"
  to "Assn", so nothing is cut off; a label whose text does not fit is clipped without warning. Repeat the whole set as many times as the town asks,
  each set starting on a new sheet. Tell the user to print one test sheet on plain paper and
  hold it against a label sheet first.
- Fees in `checklist`: number of notices (count them the way the town's form counts
  abutters; if it is unclear, ask the land use office) times the fee per abutter, plus the other fees, with
  the source of each amount.

## 5. Check the notice that went out

When a hearing notice exists, compare it with the list: was every abutter notified, by
verified mail, at least 5 days before the hearing (RSA 676:7, I(a)), and was it in the
newspaper at least 5 days before (I(b))? Some towns mail earlier by their own rules; quote
them. A missing abutter or a missing section in the notice is something to raise with the land
use office before the hearing, not after (see town-correspondence).

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
