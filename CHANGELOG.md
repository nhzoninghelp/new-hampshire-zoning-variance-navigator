# Changelog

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
