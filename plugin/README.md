# New Hampshire Zoning Variance & ZBA Navigator

Help for New Hampshire homeowners with a zoning variance or a Zoning Board of Adjustment (ZBA)
case. It pairs the New Hampshire Zoning Variance & ZBA Navigator connector with skills that tell
Claude how to use it. Before the hearing it checks the engineer's plans and the numbers in the
application, finds the zoning ordinance sections the project touches and earlier ZBA decisions
in your town, builds the abutter list and mailing labels, drafts the five-criteria argument,
neighbor letters, messages to the land use office and a hearing outline. After a denial it
reviews what the Board relied on, computes the deadlines and drafts a motion for rehearing.
Neighbors can use it too, to review an application they were notified about. Every quote is
checked against the record before it goes into a draft.

Not legal advice: have a New Hampshire land-use attorney review anything before it is filed.
Nothing is filed, sent or posted for you.

## Use it

Ask a question such as:

- "I have a ZBA hearing in Windham next month for a garage addition. Help me get ready."
- "What has the Nashua ZBA decided on Elm Street in the last ten years?"
- "Check my engineer's plan set: is the lot coverage right?"
- "The Board denied my variance on March 3. When is the rehearing deadline, and what should the
  motion say?"
- "Make the abutter list and mailing labels for my application."
- "I got a hearing notice for my neighbor's addition. What are they asking for, and does it hold
  up?"

Or start with the `nhzba-start` skill. Town records are covered best for Windham, Nashua,
Bedford, Portsmouth, Rye and Hanover; for other towns it works from the documents you share and
the town's own website.

## Skills

| Skill                | What it does                                                                                 |
| -------------------- | -------------------------------------------------------------------------------------------- |
| Case intake          | Asks where you are (applicant before or after the vote, or neighbor), gathers documents and deadlines |
| Ordinance check      | Every ordinance section the project touches, and whether the notice lists them all           |
| Abutter notice       | Who must be notified, the abutter table, mailing labels in the sets the town asks for, and fees |
| Plan review          | Recomputes lot area, setbacks, coverage and net new footprint from the plans                 |
| Engineer engagement  | What your engineer or surveyor was hired to do, and what is missing                          |
| Property history     | Earlier variances, conditions and permits on the property                                    |
| Precedent research   | Earlier ZBA cases on your street or under the same sections, with decisions and votes        |
| Board profile        | What this Board asks about and how it usually decides similar requests                       |
| Neighborhood data    | Lot sizes and building footprints nearby, from the assessor's records                        |
| Criteria builder     | The five variance criteria, argued from the verified facts                                   |
| Neighbor outreach    | A plain explanation for abutters and an optional support letter                              |
| Town correspondence  | Short messages to the land use office: one packet submission, questions, records requests, minutes corrections |
| Application review   | For neighbors: review an application you were notified about and draft a comment letter     |
| Hearing prep         | A timed outline and a one-page "correct the record" sheet                                    |
| Hearing review       | What was said and relied on at the hearing, with times, and what may be grounds for rehearing |
| After decision       | Deadlines, the motion for rehearing, the appeal options, and appeals of administrative decisions |
| Variance pitfalls    | The twelve problems that most often sink a request, each with the skill that finds it        |
| Package builder      | Checks every quote and assembles the versioned case package and lettered exhibits            |

## What it runs and sends

- The plugin is text only: instructions written in Markdown. Nothing in it runs on your
  computer. Your own files (plans, applications, letters) are read by Claude in your
  conversation; they are never sent to the connector.
- The plugin includes the New Hampshire Zoning Variance & ZBA Navigator connector, a remote
  server. Claude sends it the details a tool needs: a town, dates, a street or ordinance
  section, a document's address on the town's website, quotes to check, or, for a property
  card, an address or map and lot.
- To answer, the server reads public records from the towns' official websites, politely and
  within each site's published rules, and keeps a copy of those public records. For a property
  card it sends the address or map and lot you asked about to the town's assessing site. It
  sends nothing else anywhere and never files, sends or posts anything.
- Meeting videos are never opened or saved: you find the recording and paste its address.

## Where it works

The connector is hosted, so the plugin works in Claude chat, Cowork and Claude Code, with
nothing to set up.

## Data sources

The towns' own agendas, minutes, decisions, zoning ordinances and assessing records, and the
New Hampshire statutes quoted from the General Court's official site, each cited with its
address and the date it was read.

## Privacy Policy

Full policy: https://nhzoninghelp.com/privacy

- **Collection:** the server receives only what Claude sends in a tool call. It asks for no
  account and no sign-in.
- **Use and storage:** request contents are used only to produce that answer and are not
  stored: not in a database, files or logs. Logs record the time, the tool name, success and
  timing only. Public records read from the towns' websites, including the property
  cards looked up, are kept to answer later questions, with no record of who asked.
- **Sharing:** nothing is shared with third parties. The only outgoing requests are to the
  towns' official websites, as described above.
- **Retention:** request contents are not retained. Logs are kept for at most 30 days.
- **Network addresses:** used only for rate limiting, held in memory for at most one hour,
  never logged.
- **Contact:** https://nhzoninghelp.com/contact

License: MIT.
