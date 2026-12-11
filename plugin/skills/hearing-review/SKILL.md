---
name: hearing-review
description: "Review what happened at a New Hampshire ZBA hearing from the meeting transcript, recording, minutes and written decision: timestamped quotes of what members said and relied on, wrong facts that entered the record, findings made or missing for each criterion, sections noticed but not decided, and whether the Board followed its Rules of Procedure. Use after a hearing or a denial, before a motion for rehearing or an appeal."
---

# Hearing review

Say once, at the start: *This helps you prepare; it is not legal advice. Have a New Hampshire land-use attorney review anything before it is filed. Nothing is filed or sent for you.*

## The record

- Hearing video: call `get_meeting_document` with `type` `video` and the hearing `date` and give the
  user its steps; ask them to find the recording and paste its address into the chat. Check the
  address starts with the `video_link_prefix` given (when there is one) and ask them to confirm
  the title they saw shows the hearing date. Save it in `case` as `hearing_video` (`url`,
  `title`, `meeting_date`, `source: "user"`) and cite it with the `[[vid:]]` times. Do not open
  the video page yourself.
- Before relying on a recording or transcript, check it covers this case: the case read into
  the record at the start, the address, the applicant's name as noticed. Meetings are often
  split into several files, and a file can hold another case.
- When the user transcribed only a clip, ask where the clip starts in the full recording and
  add that offset to every time, so each `[[vid:]]` time matches the full video.
- Transcript: if the user has one (captions as VTT or SRT, a text file, or pasted), keep it in
  `inputs/` as `transcript` with its original ending. If they have none, ask them to watch the
  passages that matter and give you the time and the exact words for each; machine transcripts
  the user made elsewhere are welcome too. A machine transcript has errors and unlabelled
  speakers, and often mishears the words that matter ("grant really" for "grant relief",
  "12-31" for "12-2031"): say so, and ask the user to check every quote against the video
  before it is cited. Never ask for the recording itself.
- Minutes and notice of decision: `get_meeting_document`, or the user's copies. Minutes are
  often posted weeks later; note what is missing.

## What to extract (each with `[[vid:hh:mm:ss "exact words"]]` or a record citation)

1. What each member said about each criterion, and what facts they relied on. **Speaker names
   in a machine transcript are inferred: say so.**
2. Wrong or unsupported facts that entered the record (for example a percentage the plans
   don't support), and whether anyone corrected them.
3. Findings: does the written decision give reasons and findings for a denial (RSA 676:3, I)?
   Which criteria did the motion say failed?
4. Every section in the notice: was each one decided?
5. Procedure: the Rules of Procedure order (presentation, public comment, **applicant's
   response**, deliberation, vote), who sat and voted, alternates seated, conflicts disclosed.
   Also check: did an alternate who was not seated give views on the criteria; was the motion
   worded so the vote is clear (a motion "to deny" voted down is not a grant); did the rules
   require members voting no to say which criterion failed, and did they.
6. Timing: was the decision filed within 5 business days (RSA 676:3, II)? Quote it with `get_nh_statute`;
   `deadline` gives the date. If not, town-correspondence drafts the request.
7. Minutes: when the draft minutes are out, compare them with the transcript. Errors that
   matter (a wrong figure, a wrong plan date, a missing statement) can be sent as a correction
   request with video times before the Board approves the minutes (town-correspondence).

## Output

`analysis/hearing-review`: a timeline table (time, speaker as written, quote, why it
matters), then sections for wrong facts, findings, sections not decided, procedure, and
"possible grounds" (to discuss with an attorney; not conclusions). Facts such as
`vote_date` and `vote` into `case` with source and `verified` (false if from video only).

Write into the case folder using the package-builder skill's conventions: facts in `case` referred to as `{{fact:id}}`, every quote as a citation tag that can be checked (`check_quotes` for town records and statutes), side notes as `> [!NOTE]`, `[CONFIRM]` on anything not verified (and a line for it in `checklist`).
