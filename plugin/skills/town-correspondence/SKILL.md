---
name: town-correspondence
description: "Draft short, factual e-mails and letters to a New Hampshire town's land use office or zoning administrator about a ZBA case: one consolidated submission for the Board's packet, a procedural question, a request for the written decision and minutes (RSA 676:3, II), a public records request under RSA 91-A, a request to correct draft minutes with exact video times, and the owner's authorization for a representative. Use when someone needs to write to the town about their own case, or as a neighbor about a case they follow."
---

# Writing to the land use office

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

Staff answer many people and pass material to the Board in a packet. What works: **one clear
purpose per message**, the case number and property in the subject, short and neutral, facts
and dates rather than opinions, a list of attachments, and a clear ask. What doesn't: many
messages a day with new material, arguments addressed to staff, material sent to Board members
directly. Boards notice the volume and may set a cutoff that pushes late material to a later
meeting.

Before drafting, find the office's own instructions (`find_town_sources`, the ZBA page and the
Rules of Procedure): who receives material, the deadline before a meeting, the format (paper
copies, digital copy) and the case number. Quote them in `checklist`. If the Rules come back
with empty pages (a scan with no text), read the pages as images or ask the user to paste the
rule; mark anything you could not read `[CONFIRM]`.

## The drafts

Each draft goes in `letters/`, one file per message, named for its purpose. Each has a
subject line, the body, and a list of attachments. Sign e-mails with the user's name only;
letters and filings use the signature block they need (name, mailing address, date). Leave
blanks for anything you don't have.

1. **Consolidated submission.** Subject: case number, property, "material for the Board's
   packet". Body: what is attached (numbered list, matching the exhibit letters), that this
   replaces any earlier version of the same document, and a request to confirm it will be in
   the packet for the meeting date. Send it once, before the office's deadline. If something
   must change later, send one corrected set, marked as replacing the earlier one.
2. **Procedural question.** One question per message, with the rule it concerns if known
   ("Does the Board's rule on new material apply to letters from abutters?"). Ask early; staff
   often answer procedural questions quickly. Save the answer in `inputs/` with its date.
3. **Written decision and minutes.** After a vote: ask for the written decision and the minutes
   (or the draft minutes) for the meeting date and case. Quote RSA 676:3, II and RSA 91-A:2, II
   with `get_nh_statute`: both are due within 5 business days (RSA 676:3, II counts from the
   vote, RSA 91-A:2, II from the meeting; for a vote they are the same day). Get the due date
   from `deadline` (its records date). Record in `case` the date each was received or first
   seen, with its source; if they were late, the motion for rehearing can be amended (RSA 677:2).
   The rehearing deadline itself does not move.
4. **Public records request (RSA 91-A:4).** Describe the records reasonably: the application
   file for the case, staff reports, correspondence received about the case, other boards'
   comments (such as the Conservation Commission), the meeting recording, and the notes or
   recordings used to prepare the minutes (RSA 91-A:4, II). Before a hearing, ask instead for
   the application as filed with every plan revision, the abutter list and its certification,
   the mailing receipts for the notices, the newspaper notice with its date, staff and other
   boards' comments, and correspondence received. Ask for electronic copies where they exist.
   Note the law: records available at once are to be provided then; otherwise, within 5
   business days the office must make them available, deny the request in writing with the
   specific exemption, or say how long it will take with a cost estimate (RSA 91-A:4, IV(a)
   to (c)); inspection is free, copies may cost
   the actual cost (IV(d)). Quote with `get_nh_statute`. Count the 5 business days from the
   day the office receives the request, skipping weekends and the holidays in RSA 288:1
   (`get_nh_statute` "288:1"), and put that date in `checklist`.
5. **Correcting draft minutes.** Before the Board approves its minutes, the public can point out
   errors. List each one: the page and line of the draft, what it says, what was said, and the
   video time (`[[vid:hh:mm:ss "exact words"]]`, checked against the transcript and the video).
   Only factual corrections; no argument. If there is no transcript or video yet, leave a
   `[CONFIRM]` placeholder for the time and words; never paraphrase what was said. Ask that the request be given to the Board when it
   approves the minutes.
6. **Owner's authorization for a representative.** When an engineer, attorney or relative presents for
   the owner, many Boards ask for the owner's signed authorization at the start of the hearing.
   Draft a short letter: owner, property (map and lot), case, who may act and for what, date,
   signature line. If the application form asks for it, file it with the application;
   otherwise before the hearing.

## Tone check before the user sends

Read each draft once more for: one purpose; no accusations or adjectives about staff or members;
every date and number matching `case`; attachments named as in the exhibit list; nothing
confidential the user didn't mean to share. Remind the user that whatever they send may become
part of the public record.

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
