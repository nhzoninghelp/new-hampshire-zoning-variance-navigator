---
name: package-builder
description: Assemble, check and export a New Hampshire ZBA case document package (variance filing review, or motion for rehearing) from the case folder - main document with to-do checklist and side notes, sources, records check, neighborhood data, prior cases, support letters, lettered exhibits packet and engineer findings - with every quote checked against the source pages before each export and version-numbered Word and PDF files. Use when the user wants to build, update, check or print their case package.
---

# Case document package

Say once: *This package helps you prepare; it is not legal advice. Have a New Hampshire
land-use attorney review the final draft before anything is filed. Nothing is filed or sent
for you.*

Every other skill writes into the case folder; this skill keeps it consistent and exports it.

## Where the case lives

When you can save files (a folder on the user's computer, or a project), keep the case folder
below. Otherwise keep the same sections in the conversation and give the user each finished
document to save. File names below leave out the ending: `case` and the two lists in
`exhibits/` and `sources/` are JSON, tables in `data/` are CSV with a Markdown copy, and every
other file is Markdown.

## Folder (create what's missing)

- `case`: the facts, as `{"facts": {"<id>": {"value", "unit", "source", "verified"}}, "mode", "town", ...}`
- `checklist`: open items, every [CONFIRM], filing steps, deadline, fees, where and how to file
- `main/`: Mode A `criteria`; Mode B `motion`. A neighbor's case has no main document: its
  review is `analysis/application-review` and its letter is in `letters/`
- `analysis/`: `relief-needed`, `plan-findings`, `board-profile`, `hearing-review`,
  `criteria-selfcheck`, `application-review` (a neighbor's review)
- `sources/sources`: authorities, each with id, title, url, pages_relied_on, used_in, checked (date)
- `records/`: word-for-word extracts from town records, one file per document, and
  `property-history` (the list of them for the lot)
- `data/`: `neighborhood`, `prior-cases`, `abutters`
- `letters/`: drafts for neighbors and for the land use office, and `mailing-labels` (Word)
- `exhibits/exhibits`: a list of `{"letter": "A", "file": "inputs/<file>", "title", "description", "include": true}`
- `engineer/`: `findings`, `questions`, `engagement-checklist`
- `hearing/`: `outline`, `correct-the-record` (optional)
- `inputs/`: the user's own documents, never altered (a hearing transcript is kept here as
  `transcript` with its original ending, so `[[vid:]]` tags can be checked)
- `exports/`: versioned outputs and `CHANGES`

## Writing rules (one source of truth)

- Facts live in `case`; documents refer to them as `{{fact:id}}`, never retyped. A fact may
  set `"decimals": 1` so 41.0 prints as "41.0%" rather than "41%".
- Citations are tags that can be checked:
  - `[[ex:C p.3]]` exhibit C, page 3 of that exhibit;
  - `[[rec:<url-or-file> p.4 "exact words"]]` a town record page with a quote (a record, never one
    of the package's own drafts or notes);
  - `[[src:<source-id> p.12 "exact words"]]` an authority from the sources list: the tag holds the
    source's id, and the sources list holds its address. For a statute, that address is the
    official one `get_nh_statute` returns; no page is needed;
  - `[[vid:01:12:33 "exact words"]]` a hearing transcript time.
- Side notes, beside the paragraph they explain, marked as not part of the filing:
  `> [!NOTE] WHY: ...` / `THE BOARD MAY SAY:` / `YOUR ANSWER:` / `CHECK:` / `UPDATE 2026-12-02:`.
- Anything not verified carries `[CONFIRM]` and appears in `checklist`.
- The main document opens with the to-do checklist (taken from `checklist`).

## Records check

A citation tag prints as a short reference such as "(minutes, p. 4)", not as the words. To show
the words, write them in the text in quotation marks directly before the tag, the same words as
in the tag: `"Vote 5-0." [[rec:<url> p.4 "Vote 5-0."]]`. They must match exactly.

For every quote the main document uses, `records/` holds the extract: document title, source
address, page, the exact words, and the date read. Use `get_document_text` and copy, never
paraphrase.

## Check before every export

1. Collect every `rec` and `src` tag whose target is a town record or a statute address and send
   them to `check_quotes` (up to 40 at a time, each with `url` (the address), `page` and
   `quote` (the exact words)).
2. Check the rest by reading: `rec` tags pointing at the user's own files (open the page and
   compare word for word), `ex` tags (the exhibit and page exist in the exhibit list), `vid` tags
   (the words are in the transcript within a few seconds of the time), and `{{fact:id}}` (the id
   exists in `case`).
3. Also check that the words quoted in the text before each tag are the same as in the tag, and
   list quoted words in the filing with no citation after them, and quotes of one or two words.
4. Write the result as `exports/verification_vN`: every tag with found / not found / not
   checked. **Fix every error before exporting**; never weaken a quote to make it pass. Cite each
   quotation (or make clear it is not a quotation from the record), and quote enough to support
   the sentence.

## Export

Make the files in `exports/`, with the version number in the name: the main document as Word
and PDF, then Sources, Records, Prior cases, Neighborhood, Abutters, Analysis, Engineer, Letters (Word
and PDF) and Hearing (Word and PDF). Citation tags print as short references; side notes print
in a shaded box marked "Note, not part of the filing"; `{{fact:id}}` prints the value.

The exhibits packet: a lettered index, then each included exhibit in order with "Exhibit C -
page 2 of 5" on every page inside the print margin. Large sheets are reduced to letter or 11x17.

Add a line to `CHANGES` for each export. A document's version goes up only when its content
changed. Removing an exhibit: set `"include": false`, re-letter the rest, rewrite every `[[ex:]]`
reference, and tell the user what moved.

If you can't make Word or PDF files here, give each document in the conversation as formatted
text the user can paste into a word processor, with the same order and headings.
