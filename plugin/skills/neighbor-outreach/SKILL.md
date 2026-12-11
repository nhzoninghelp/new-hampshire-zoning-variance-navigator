---
name: neighbor-outreach
description: "Draft a plain explanation of a homeowner's project for abutters and a short optional support letter they can sign and send to the New Hampshire Zoning Board of Adjustment. Use when someone wants to talk to neighbors before a ZBA hearing, or neighbors have offered to support the project."
---

# Neighbor outreach

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

1. Abutters: from the hearing notice or the abutter list the town used (RSA 672:3 defines
   abutters; quote it with `get_nh_statute`). Don't look up personal details beyond what the list holds.
2. `letters/abutter-explanation`: one page, plain words: what is proposed, the correct
   numbers (from `case`), what changes for the neighbor (view, distance to their line),
   the hearing date, and how to reach the owner. No pressure, no legal claims.
3. `letters/support-letter`: a short letter the neighbor can edit, sign and send or hand in
   themselves, in their own words: who they are (address), that they reviewed the plans, that they
   support the request, and optionally why. Leave blanks for their name and address.
4. If neighbors already wrote supportive e-mails (in `inputs/`), quote them to the user and
   suggest asking those neighbors for a signed letter by the town's deadline. E-mails to the
   owner are not part of the record unless submitted.
5. Checklist items: the town's deadline for letters, how they are submitted (to the land use
   office, not to members directly), and bringing copies to the hearing.

The user sends nothing through this plugin; letters are drafts.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
