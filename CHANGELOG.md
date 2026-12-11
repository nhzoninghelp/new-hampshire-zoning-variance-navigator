# Changelog

## Unreleased

- Hosted connector: serves its icon at /favicon.ico and /icon.png, so Claude can show it next to
  the connector.

## 0.2.2

Fixes from a full recheck of the code, the skills, the website and the hosted service.

- Quote check: statute quotes that contain quotation marks of their own are found again
  (a fault introduced in 0.2.1); a list with a malformed entry, or a quote with no words, gives
  a clear error.
- Deadlines: the date the minutes are due now also skips national holidays that New Hampshire
  does not list (Juneteenth, and federal holidays observed on a Friday or Monday); a vote date
  that is not a full date gets a clear message; the note about amending a motion appears only
  where it applies.
- Property cards: an address that the assessor's look-up completes to a different street number
  ("1 Main St" to "10 Main St") is no longer returned as the answer.
- Case search: a motion whose result is not written no longer takes the next case's vote;
  streets match with a unit, a map and lot or a second street after them, and numbered routes
  are told apart; reading many meetings' minutes asks first; last year's meeting list is read
  again until March; a list page with no recognised files no longer ends the list early.
- Hosted service: a spent request budget no longer blocks a minutes file for an hour; small
  input errors give plain messages.
- Skills: the package folder list, the neighbor path, the Housing Appeals Board's limit to
  housing cases, the good-cause exception for grounds on appeal, and the order of steps after
  a decision.
- Website: the copy button for the Claude Code command copies one line; the contact form
  accepts long messages in any language and recovers after the Back button; the questions on
  the page match the page's structured data.
- Update job: a build that failed is tried again the next night; a commit that fails the
  signature check no longer stops the records refresh.

## 0.2.1

Fixes from a worked test of the new skills on invented cases.

- Quote check: statute quotes are now checked only against the statute's own words, not the
  reference notes around them.
- Scanned documents: the text tool warns when pages have no text layer, and the quote check
  counts every such page.
- Abutter list: one notice per owner unless the town's form says per lot; co-owners at
  different addresses on separate rows; owner-record date rules; association officers; label
  line lengths.
- Neighbors: a neighbor path in case intake; corner-touching lots and lots across a stream;
  who may move for rehearing since the 2024 change to RSA 677:2; a neighbor's single turn at
  the hearing; the user's own claims held to the same standard; records to request before a
  hearing.
- Criteria self-check: public interest and spirit of the ordinance, self-created hardship
  wording, and a fallback when the ordinance can't be read by the tools.
- Messages and rehearing motion: placeholders instead of paraphrase when no transcript or
  decision exists yet, the records-request date counted by hand, signature blocks for letters.

## 0.2.0

- Abutter list and mailing labels: who must be notified under RSA 672:3 and RSA 676:7
  (including condominium associations and restriction holders), row-by-row checks of the owner
  records the user copies from the town, the abutter table, label sheets and notice fees.
- Messages to the land use office: a consolidated packet submission, procedural questions,
  requests for the written decision and minutes, RSA 91-A records requests, minutes
  corrections with video times, and the owner's authorization for a representative.
- Neighbors: a new application review for abutters, with a comment letter and speaking outline.
- Motion for rehearing: one-page summary, the Board's words quoted and answered, materiality,
  missing findings, caption, signature block and exhibit index; appeal of an administrative
  decision.
- Five-criteria self-check (template text, claims without facts, both hardship parts,
  footnotes and definitions) and a one-line figure for the presenter.
- Pre-filing checklist, hearing order and conditions in hearing prep, recording and
  procedure checks in hearing review; twelve pitfalls instead of ten.
- Deadline tool: the date the minutes and written decision are due (RSA 676:3, II).
- Statutes added: RSA 21:53, RSA 91-A:2 and RSA 91-A:4; RSA 672:3 notice to associations.

## 0.1.0

First public release.

- A skills-only plugin with a hosted connector, so it works in Claude chat, Cowork and Claude
  Code with nothing to set up. The same server runs locally over stdio from this repository.
- Connector tools to check quotes against public records and statutes, and to quote the New
  Hampshire statutes the skills rely on, with their official addresses.

- Mode A (before the hearing): plan review with recomputed coverage and net new footprint,
  ordinance check, precedents and property history, neighborhood data, five-criteria draft,
  hearing outline and abutter letters.
- Mode B (after a decision): hearing review with timestamped quotes, deadline computation,
  draft motion for rehearing.
- Version-numbered case package in PDF and Word; every quote is checked before export.
- Towns: Bedford, Hanover, Nashua, Portsmouth, Rye and Windham; a reduced mode for other
  New Hampshire towns.
- Case search over each town's agendas and minutes: decision, vote and a quote from the motion.
- Hearing video: where to find the recording, and the user pastes its address; optional local
  transcription when run from this repository.
