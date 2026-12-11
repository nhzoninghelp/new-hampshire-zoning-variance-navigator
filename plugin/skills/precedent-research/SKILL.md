---
name: precedent-research
description: Find earlier Zoning Board of Adjustment cases in a New Hampshire town on a given street or neighborhood, or under the same ordinance sections, from the town's own agendas and minutes; returns a table of date, case number, address, relief requested, decision, vote and source addresses, including denials. Use when a homeowner preparing a variance, rehearing or appeal asks what the Board has granted or denied nearby or for similar requests.
---

# Prior cases on the street and in the neighborhood

Say once: *This is research to help you prepare, not legal advice. Earlier variances do not
bind the Board; have a New Hampshire land-use attorney review how you use them.*

## Method (index first, then deep)

1. `find_town_sources` for the town. If the town isn't in the registry, or its meetings
   platform can't be listed automatically, find the official agendas and minutes pages on the
   town's own website, show them to the user to confirm, and read the documents one by one
   (`get_document_text` for the town's own addresses).
2. Agree the scope with the user: streets (the property's street plus adjacent streets; use
   `;` between names), years (aim for 10+), and ordinance sections from the hearing notice.
3. `search_zba_cases`. Years the service has not read yet come back with a note instead of
   rows: tell the user which years were searched, narrow the range, or ask again the next day.
   The town's crawl delay sets the pace; never try to speed it up. Saved work is reused.
4. For every row whose decision or vote is listed as `unverified`, open the minutes page with
   `get_meeting_document` and read the motion yourself. If the minutes aren't posted or the case
   isn't in them, say "decision not found in the minutes" — never infer it.
5. For rows that matter most (same street, same sections, similar relief), read the agenda and
   minutes pages and quote the relief, the motion, conditions and vote word for word.
6. Group a case heard at several meetings (continued) into one line, keeping every date.
7. Rows with a `check` note: the deciding motion did not name the case number (minutes
   sometimes mistype it, and some towns have no case numbers), so the decision was matched by
   address, by applicant name, by street and lot for a request without a house number, by the
   figures a motion repeats from one of several requests for one property, by its place under that
   request's own item heading, by an announcement giving its item number, or found at a later
   meeting. Open that minutes page and confirm before relying on the row. Rows with a
   `decision_note` saying the minutes are scanned: read those pages as images
   (`get_document_page`).
8. `also_mentioned` lists later meetings whose saved agenda or minutes name a case (rehearing
   requests, reconsideration, findings, deliberations at a later session). Open those minutes: the
   final outcome may differ from
   the first vote.
9. Rows marked `decided_later`: the case was listed that night but decided at the later date
   given (some boards hear one agenda over two nights, or continue cases). Use the later row.
   A decided row with `also_decided_later`: the same case number was decided again at those
   later dates (part of the request postponed, a revised request, an extension or a rehearing);
   read every one before saying what the board decided.
   Rows with `decided_on`: the hearing was that night, but the board voted at a later session
   (deliberations); the decision shown is from that session. The vote date for any deadline
   is `decided_on`, not the hearing date. Decisions can also read "extension granted" (or "extension denied": a request to extend an
   earlier approval, not new relief),
   "granted in part" (part granted and part denied, or an official's decision partly reversed:
   quote the motion and say which part went which way),
   "continued", "withdrawn", "dismissed" (the board declined jurisdiction, or refused to hear a
   request not materially different from one it already denied), "rehearing denied", or
   "recommended approval" (`recommendation_only`: another body decides); quote the motion rather
   than the label. For an appeal of an administrative decision, "granted" means the appeal was
   upheld (the official's decision overturned) and "denied" that the official's decision stands.
   A row with `also_voted` had a later motion in its part of the minutes with
   the other outcome (a split decision on several variances, a revised request granted after the
   first was denied, or another request heard with it): read the page and report both motions.
10. Case numbers differ by town: `12-2031`, `LU-31-104`, `1-1/2031` (old numbers without a
    year), or `item C` when the agenda gave none. Where a town posts letters of decision, the
    decision comes from the letter and the vote from the minutes; quote both.
11. `other_archives` in `list_zba_meetings`: years kept on a platform the plugin points to but
    does not open (for example a CivicClerk portal or a folder of past decisions). Tell the user
    which years are there, give its address, and read the files they save or the document addresses
    they paste. Say plainly that those years were not searched automatically.

## Output

- `data/prior-cases` (a CSV table and a Markdown copy): date(s), case no., address, map/lot,
  relief requested (short), sections, decision, vote, conditions, agenda address + page, minutes
  address + page, "checked by reading" yes/no. **Include denials and withdrawals.**
- Word-for-word extracts of each relied-on motion into `records/` (see package-builder).
- A short plain-English summary: how many similar requests, how many granted or denied, which
  are closest to the user's (same street, similar setback, similar size), with their source addresses.

## How to use prior cases (tell the user)

- Each variance is decided on its own facts; the Board isn't bound by earlier grants.
- They still help: they show the neighborhood's character (criteria 1 and 2), that similar
  relief didn't harm values (criterion 4), and consistency. Cite them with case number, date
  and the minutes page, and say how they are alike and how they differ.
- Denials matter as much: know what the Board objected to before.
