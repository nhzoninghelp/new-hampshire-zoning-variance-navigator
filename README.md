# New Hampshire Zoning Variance & ZBA Navigator

A free Claude plugin that helps New Hampshire homeowners prepare for the Zoning
Board of Adjustment (ZBA) and, after a denial, prepare a motion for rehearing. Neighbors who
receive a hearing notice can use it to review the application.

It reads the town's own public records (agendas, minutes, decisions, the zoning ordinance,
property cards) and your own documents (the engineer's plans, the application, a hearing
transcript), and builds a version-numbered case package in which every citation is checked
against its source.

> **This helps you prepare; it is not legal advice.** Have a New Hampshire land-use attorney
> review anything before it is filed. The plugin never files, sends or posts anything for you.

## What it does

**Before the hearing (Mode A)**

- **Plan review:** reads the plan set, including scanned sheets, records every value with its
  sheet and region, recomputes lot coverage and the net new footprint, and lists what is wrong,
  missing or unclear, with questions for your engineer.
- **Ordinance check:** finds every section of the current ordinance the project touches and
  checks that the relief requested and noticed matches the relief needed.
- **Precedents and property history:** earlier ZBA cases on your street, nearby or under the
  same sections, with the decision, the vote and a quote from the minutes.
- **Neighborhood data:** a table of nearby lot sizes and building footprints from assessing
  records, with your proposal placed in it.
- **Abutter list and mailing labels:** who must be notified (RSA 672:3, RSA 676:7), checked
  against the owner records you copy from the town, the abutter table, label sheets in the
  number of sets the town asks for, and the fees. The plugin never looks up owners itself.
- **Messages to the land use office:** one consolidated packet submission, procedural
  questions, records requests under RSA 91-A, and the owner's authorization for a representative.
- **Hearing preparation:** a draft argument on the five variance criteria (RSA 674:33) with a
  self-check for template text and claims without facts, a timed presentation outline, a
  "correct the record" sheet, and letters for abutters.

**After a decision (Mode B)**

- **Hearing review:** what members said and relied on, with timestamped quotes from a
  transcript, and wrong facts that entered the record.
- **Deadlines:** the 30-day rehearing deadline (RSA 677:2) computed from the vote date, and the
  date the minutes and written decision are due (5 business days, RSA 676:3, II).
- **Motion for rehearing:** a draft that sets out every ground, because grounds left out of the
  motion cannot be raised on appeal unless the court allows them for good cause: a one-page summary, the Board's words quoted and answered
  from the record, and an exhibit index. Also an appeal of a zoning administrator's decision.
- **Minutes and records:** requests for the written decision, minutes and case file, and
  corrections to draft minutes with exact video times.

**For neighbors**

- **Application review:** whether you were entitled to notice and got it, what is requested,
  whether the numbers and the five criteria hold up, a factual comment letter to the Board, a
  three-minute speaking outline, and who may move for rehearing after the vote (RSA 677:2).
  Start with `/nhzba-neighbor-review`.

**The package:** PDF and Word files, numbered by version, with a lettered exhibits packet.
Every quote is checked against its source before export.

## Towns

| Town | Meetings online from | Ordinance | Property cards | Hearing video |
|---|---|---|---|---|
| Bedford | 2007 | eCode360 | Vision | link |
| Hanover | 2019 | PDF | open the town's site | link |
| Nashua | 2010 | eCode360 | open the town's site | link |
| Portsmouth | 2017 | PDF | Vision | link |
| Rye | 2025 | eCode360 | Vision | link |
| Windham | 2014 (older minutes linked) | PDF | open the town's site | link + steps to find the recording |

Other New Hampshire towns work in a reduced mode: the plugin finds the town's website and you
supply documents it cannot read on its own.

**Video:** the plugin never searches or downloads recordings. It tells you where the
recording is and asks you to paste its address into the chat.

## Use it in Claude

The plugin is a set of skills plus a hosted connector, so it works in Claude chat, Cowork and
Claude Code with nothing to set up. Add it from the Claude directory
(https://claude.ai/directory/new-hampshire-zoning-variance-navigator), or in Claude Code:

```
/plugin install new-hampshire-zoning-variance-navigator --marketplace nhzoninghelp/new-hampshire-zoning-variance-navigator
```

Then ask a question ("I have a ZBA hearing in Windham next month, help me get ready") or start
with `/nhzba-start`. Website: https://nhzoninghelp.com. Connector address (no sign-in):
`https://mcp.nhzoninghelp.com/mcp`.

The connector reads the towns' public records for you; your own files (plans, applications,
letters) are read by Claude in your conversation and never sent to the connector. A nightly
update reads each town's latest agendas and minutes, so a question about a long period answers
from what is already saved.

| Skill command | What it does |
|---|---|
| `/nhzba-start` | Set up a case folder, deadlines and a checklist |
| `/nhzba-review-plan` | Review the plan set, application, narrative and engineer's terms |
| `/nhzba-check-ordinance` | Sections the project touches; relief requested vs needed |
| `/nhzba-abutters` | Abutter list, mailing labels and notice fees |
| `/nhzba-precedents` | Property history and earlier cases |
| `/nhzba-neighborhood` | Neighborhood lot and footprint table |
| `/nhzba-hearing-prep` | Five-criteria argument, abutter letters, hearing outline |
| `/nhzba-after-decision` | Hearing review and motion for rehearing |
| `/nhzba-build-package` | Check every quote and export the package |
| `/nhzba-neighbor-review` | Review a neighbor's application and draft a comment letter |

## Run it on your own computer

Everything in this repository also runs locally, with nothing hosted. You need Python 3.10 or
later (tested with 3.13); the server uses the standard library only.

- **The server over stdio**, for Claude Code. It can also read PDF and Word files on your
  computer and render pages of your own plan sets:

  ```
  claude mcp add nh-zoning -- python3 /path/to/repo/server/nhzba_server.py
  ```

  Its cache lives in `~/.new-hampshire-zoning-variance-navigator` (or `NHZBA_DATA_DIR`).
- **Reading tools** (scanned pages, page crops, PDF and Word export; about 90 MB, into the data
  folder only): `python3 tools/setup_reading_tools.py <data folder>`.
- **Citation checker:** `<data folder>/venv/bin/python tools/verify_citations.py <case folder>
  --data <data folder>` checks every `[[ex:]]`, `[[rec:]]`, `[[src:]]` and `[[vid:]]` tag and
  every `{{fact:id}}` in a case folder.
- **Package builder:** `<data folder>/venv/bin/python tools/build_package.py <case folder> --data <data folder> --note "what
  changed"` writes the versioned PDF and Word files and the exhibits packet.
- **Transcription** (optional; about 150 MB of packages plus a speech model of about 150 MB
  from huggingface.co the first time): `python3 tools/setup_reading_tools.py <data folder>
  --transcription`, then `<data folder>/venv/bin/python tools/transcribe.py <recording>
  <case>/inputs/transcript.srt --data <data folder>`. Add `--start`/`--end hh:mm:ss` for part
  of a meeting, `--offset hh:mm:ss` for an excerpt, and `--model large-v3-turbo` (about 1.6 GB)
  for the passages you plan to quote. It is a machine transcript: check every quote against
  the video.
- **Hosting the connector yourself:** `server/http_server.py` serves the same tools over
  Streamable HTTP with `NHZBA_HOSTED=1` (public records only, request limits, content-free
  logs); `scripts/hosted_refresh.py` is the nightly update and `scripts/export_public_cache.py`
  copies a cache keeping only public records.

## How it treats your data

The hosted connector receives only what a tool call contains, logs only the time, tool name,
result and timing, and contacts only the towns' official websites. Run locally, everything
stays on your computer. Either way it honours each site's robots.txt and waits between
requests. Details: [PRIVACY.md](PRIVACY.md).

## Worked example

[`examples/alder-hollow`](examples/alder-hollow/README.md) is a fictional case, with every
name, address and number invented, that shows both modes end to end.

## Contributing and contact

Corrections to a town's sources are especially welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
Contact: the form at https://nhzoninghelp.com/contact, or info@nhzoninghelp.com.

## License

MIT; see [LICENSE](LICENSE).
