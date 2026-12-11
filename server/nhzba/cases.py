"""Extract ZBA cases from agenda text, and decisions and votes from minutes text.

Pattern-based and deliberately conservative: anything it can't read with confidence is left
empty and flagged, so Claude reads that page instead of trusting a guess. Every value keeps the
document and page it came from.
"""

import datetime
import re

CASE_NO = r"(\d{1,3})\s*-\s*\n?\s*((?:19|20)\d{2})"
HEADER_RE = re.compile(
    r"^[ \t]*(?:\d{1,4}[ \t]+)?(?:(?:Lots?|Parcels?|Map)\s+[\w-]+(?:\s*(?:&|and|,)\s*\d[\w-]*)*,?\s*)?"
    r"(?:(?:Request|Application)\s+for\s+Re-?hearing\s*[:–—-]?\s*)?"
    r"(?:(?:(?:[A-Za-z]|\d{1,2})[.)]\s*)?Case\s*(?:No\.?|Number|#)?\s*#?\s*|(?:[A-Za-z]|\d{1,2})[.)]\s*)" + CASE_NO + r"\b[^\n]*", re.I | re.M)
LOCATION_RE = re.compile(r"^\s*(?:\d{1,4}\s+)?(?:Locations?|Location\(s\)|Property Location|Address)\s*[-–—:]\s*(.+)$", re.I | re.M)
DISTRICT_RE = re.compile(r"^\s*(?:\d{1,4}\s+)?(?:Zoning District|Zone)\s*[-–—:]?\s*(.+)$", re.I | re.M)
PARCEL_RE = re.compile(r"(?:Parcel|Lot)(?:\(s\))?s?\s*#?\s*:?\s*([0-9A-Z]+-[0-9A-Z]+(?:-[0-9A-Z]+)*(?:\s*(?:&|and|,)\s*"
                       r"[0-9A-Z]+-[0-9A-Z]+(?:-[0-9A-Z]+)*)*)", re.I)
_SEC = r"(?:\d{1,4}(?:[.-]\d+)*(?:[A-Za-z](?![A-Za-z]))?|Appendix\s+[A-Z]-?\d*|Table\s+\d+(?:-\d+)?)"
SECTION_RE = re.compile(r"(?:Sec(?:tion)?s?\.?|§+)(?:\(s\))?\s*:?\s*(" + _SEC + r"(?:\s*(?:,?\s*(?:&|\band\b)|,|/)\s*" + _SEC + r")*)",
                        re.I)
LABEL_LINE_RE = re.compile(r"^[ \t]*(?:Applicants?|Owners?|Owner/applicant|Location|Property Location|"
                           r"Address|Zoning District|Zoning|Zone)(?:\(s\))?\s*[-–—:][^\n]*\n"
                           r"(?:[ \t]*\([^\n]*\)[ \t]*\r?\n|[ \t]*[A-Z][^\n.]{0,60}(?:District|\([A-Z]{2,6}\))[ \t]*\r?\n)?",
                           re.I | re.M)
RELIEF_KIND_RE = re.compile(r"\b(variance|special exception|equitable waiver|appeal(?:ing)?\s+(?:of\s+|to\s+)?(?:an\s+)?administrative\s+"
                            r"decision|administrative appeal|rehearing)\b", re.I)

STREET_SUFFIX = {
    "road": "rd", "rd": "rd", "street": "st", "st": "st", "avenue": "ave", "ave": "ave", "lane": "ln",
    "ln": "ln", "drive": "dr", "dr": "dr", "circle": "cir", "cir": "cir", "court": "ct", "ct": "ct",
    "way": "way", "place": "pl", "pl": "pl", "terrace": "ter", "ter": "ter", "highway": "hwy",
    "hwy": "hwy", "boulevard": "blvd", "blvd": "blvd", "extension": "ext", "ext": "ext", "trail": "trl",
}


def street_key(s):
    """Comparison key that ignores spacing: 'Pineridge Rd' and 'Pine Ridge Road' match."""
    return norm_street(s).replace(" ", "")


def street_core(s):
    """Street name without its type, spacing ignored: 'Pine Ridge Road' and 'Pineridge Rd' -> 'pineridge'."""
    words = norm_street(s).split()
    if len(words) > 1 and words[-1] in STREET_SUFFIX.values():
        words = words[:-1]
    return "".join(words)


def _suffix(s):
    w = norm_street(s).split()
    return w[-1] if len(w) > 1 and w[-1] in STREET_SUFFIX.values() else None


def same_street(a, b):
    """Same street name; a different street type (Road vs Drive) is a different street. An
    address naming two streets ("Oak Road and Elm Street") matches either."""
    def one(x, y):
        cx, cy = street_core(x), street_core(y)
        sx, sy = _suffix(x), _suffix(y)
        return bool(cx) and cx == cy and (sx is None or sy is None or sx == sy)
    split = re.compile(r"\s+(?:and|&)\s+", re.I)
    return any(one(x, y) for x in split.split(a or "") for y in split.split(b or ""))


def norm_street(address):
    """'7 Pine Ridge Road (Unit 2)' -> 'pine ridge rd'. Numbers and unit details dropped. If the
    address is only a map/lot number with the street in brackets, the bracketed street is used."""
    raw = (address or "").lower()
    outside = re.sub(r"\(.*?\)", " ", raw)
    if not re.search(r"[a-z]{3,}", re.sub(r"\b(?:map|lot|lots|parcel|tax)\b", " ", outside)):
        inner = re.findall(r"\((.*?)\)", raw)
        outside = " ".join(inner) if inner else outside
    a = outside
    # What follows the street is not part of its name: ", Unit B", "Apt 2", ", Tax Map 4, Lot 7", "Rear".
    head = re.split(r",|\b(?:unit|apt|apartment|suite|ste|rear|tax\s+map)\b", a, maxsplit=1)[0]
    if re.search(r"[a-z]{3,}", re.sub(r"\b(?:map|lot|parcel)\b", " ", head)):
        a = head
    a = re.sub(r"[^a-z0-9 ]", " ", a)
    words = []
    for w in a.split():
        # the number is the name of a numbered route ("Route 101"); other numbers are dropped
        if w in ("rte", "rt"):
            w = "route"
        if w == "route" and words and words[-1] in ("nh", "us", "state"):
            words.pop()  # "NH Route 28" is "Route 28"
        if re.fullmatch(r"\d+[a-z]?", w) and words and words[-1] in ("route", "hwy", "highway"):
            words.append(w)
        elif not re.fullmatch(r"\d+[a-z]?|unit|lot|apt|map", w):
            words.append(w)
    if words and words[-1] in STREET_SUFFIX:
        words[-1] = STREET_SUFFIX[words[-1]]
    return " ".join(words)


def _clean(s):
    return " ".join((s or "").split())


_ATTACHED_MINUTES = re.compile(r"^(?:[^\n]*\n){0,4}?[ \t]*Minutes\s+of\s+(?:the\s+)?(?:\w+\s+\d{1,2},?\s+\d{4}|"
                               r"\d{1,2}/\d{1,2}/\d{2,4})", re.I)


def parse_agenda(pages, from_minutes=False, meeting_date=None):
    """pages: list of (page_no, text). Returns list of case dicts with page numbers.

    from_minutes: the pages are minutes (used when a town posted no agenda). The relief then
    ends at the first line that closes a sentence, because testimony follows it directly.
    """
    if not from_minutes:
        # An agenda packet with the minutes up for approval attached ("Minutes of July 31, 2031"
        # heading a later page): the cases there were heard at that meeting, not this one.
        cut = next((i for i, (_, t) in enumerate(pages) if i and _ATTACHED_MINUTES.search(t[:400])), None)
        pages = pages[:cut] if cut else pages
    # Join pages, remembering where each page starts.
    text, starts = "", []
    for no, t in pages:
        t = strip_margin_numbers(t)
        starts.append((len(text), no))
        text += t + "\n"

    def page_at(pos):
        p = starts[0][1]
        for off, no in starts:
            if off <= pos:
                p = no
        return p

    heads = list(HEADER_RE.finditer(text))
    # Only keep headers that look like case headers (a parcel or a location follows soon).
    heads = [h for h in heads if re.search(r"Parcel|Location|Applicant", text[h.start(): h.start() + 400], re.I)]
    # "Case #62-2031 (Continued from ...)" over "Application for Rehearing - Case 54-2031; Parcel ...":
    # the request carries the first number; the second names the decision it asks to rehear.
    head_text, kept = {}, []
    for h in heads:
        prev = kept[-1] if kept else None
        if (prev and re.match(r"[ \t]*(?:Request|Application)\s+for\s+Re-?hearing", h.group(0), re.I)
                and not text[prev.end(): h.start()].strip()
                and not re.search(r"Parcel|Lot\b|Map\b|Re-?hearing", prev.group(0), re.I)):
            head_text[prev.start()] = prev.group(0) + " " + h.group(0)
            continue
        kept.append(h)
    heads = kept
    cases = []
    for i, h in enumerate(heads):
        htext = head_text.get(h.start(), h.group(0))
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        block = text[h.start(): end]
        stop = re.search(r"\n\s*(?:\d+\.\s+|[IVX]+\.\s+)?(?:Public Meeting|Review and Approval|Other Business|"
                         r"Non-?Public|Adjournment|Approval of Minutes)", block, re.I)
        if stop:
            block = block[: stop.start()]
        case_no = f"{int(h.group(1)):02d}-{h.group(2)}"
        loc = LOCATION_RE.search(block)
        if not loc:
            # "Request for rehearing: Case #26-2031 (Parcel 90-Z-5) 13 Sample Road"; "Application for
            # Rehearing – Case 06-2031: Parcel 90-Z-6, 17 Example Street"
            loc = re.search(r"Parcel[^\n)]*?[0-9A-Z]+-[0-9A-Z]+(?:-[0-9A-Z]+)*\)?\s*(?:[,–—-]\s*)?(\d{1,5}\s+[A-Z][^\n(]{2,60})",
                            htext)
        dist = DISTRICT_RE.search(block)
        parcel = PARCEL_RE.search(block)
        # The relief is the paragraph after the labelled lines (Applicant, Owner, Location, Zoning);
        # older agendas put it on a line that starts with the kind of relief.
        # Only the labels that follow this heading: in minutes a block can run on into the next
        # case when that heading has no case number ("Appeal of an Administrative decision- Lot ...").
        run_end = None
        for lab in LABEL_LINE_RE.finditer(block):
            gap = block[run_end if run_end is not None else len(h.group(0)): lab.start()]
            if len(gap.strip()) > 120 or re.search(r"[.!?]\s*\n", gap):
                break
            run_end = lab.end()
        body = block[run_end:] if run_end is not None else ""
        kind_in_body = RELIEF_KIND_RE.search(body)
        relief_start = RELIEF_KIND_RE.search(block)
        if body.strip() and (kind_in_body or re.search(r"\brelief\b|\brequest|\bappeal", body[:300], re.I)):
            relief_text, relief_start = body.strip(), kind_in_body or relief_start
        else:
            relief_text = block[relief_start.start():] if relief_start else ""
        if re.search(r"request\s+for\s+rehearing|\brehearing\b", htext, re.I):
            relief_start = RELIEF_KIND_RE.search(htext)
            if not body.strip():
                relief_text = "Request for rehearing"
        if from_minutes and relief_text:
            end = re.search(r"\.[ \t]*\r?\n", relief_text)
            if end and re.search(r"following\s+sections?\b", relief_text[: end.start()], re.I):
                # "... from the following section ... allowed.\nSection 616.6 to allow ...\nwhere 30% is
                # allowed.": keep the listed sections (and their wrapped lines) too.
                lines, keep, pos = relief_text[end.end():].splitlines(keepends=True), [], end.end()
                for ln in lines:
                    if re.match(r"[ \t]*(?:Sec(?:tion)?s?\.?\s*\d|&|and\s)", ln, re.I) or (keep and re.match(r"[ \t]*[a-z0-9(]", ln)):
                        keep.append(ln)
                    else:
                        break
                relief_text = relief_text[: pos + sum(map(len, keep))].rstrip() if keep else relief_text[: end.start() + 1]
            else:
                relief_text = relief_text[: end.start() + 1] if end else relief_text
        relief = _clean(relief_text)
        sec_src = relief_text if from_minutes else block
        sections = sorted({s.strip() for m in SECTION_RE.finditer(sec_src)
                           for s in re.split(r"\s*(?:,|&|/|\band\b)\s*", m.group(1)) if s.strip()})
        cases.append({
            "case_no": case_no,
            # "Location- Location- 33 Sample Rd" (the label typed twice)
            "address": _clean(re.sub(r"^(?:Locations?\s*[-–—:]\s*)+", "", loc.group(1))) if loc else None,
            "street_norm": norm_street(re.sub(r"^(?:Locations?\s*[-–—:]\s*)+", "", loc.group(1))) if loc else None,
            "map_lot": _clean(parcel.group(1)) if parcel else None,
            "district": _clean(dist.group(1)) if dist else None,
            "relief": relief[:1500] or None,
            "relief_kind": (re.sub(r"^appeal\w*\s.*", "appeal of administrative decision", relief_start.group(1).lower())
                            if relief_start else None),
            "sections": ", ".join(sections) or None,
            "page": page_at(h.start()),
            "continued": bool(re.search(r"continued from", block, re.I)),
        })
    # A case number can appear more than once (a heading, then a motion): keep the most complete block.
    best = {}
    for c in cases:
        score = sum(1 for k in ("address", "map_lot", "relief", "sections") if c[k])
        if c["case_no"] not in best or score > best[c["case_no"]][0]:
            best[c["case_no"]] = (score, c)
    out = [best[k][1] for k in dict.fromkeys(c["case_no"] for c in cases)]
    if not out and not from_minutes:
        out = parse_request_agenda(pages, meeting_date)  # paragraph-style agendas
        # Not a request: "1. Call to Order • Discuss need for independent counsel" (a joint work session)
        out = [c for c in out if (c.get("address") or c.get("map_lot") or c.get("sections")
                                  or RELIEF_KIND_RE.search(c.get("relief") or ""))
               and not re.match(r"\s*Call\s+to\s+Order\b", c.get("relief") or "", re.I)]
    return out


# "R. Oak moved in Case No. 05-21-2031-1 to grant the request ..." (Londonderry).
_MOTION_START = r"(?:\bmotion\s+(?:was\s+)?made(?!\s+at\s+\d)|\bmade\s+a\s+motion|(?<!\bbe\s)(?<!\bbe\r\n)(?<!\bbeen\s)(?<!\bbeing\s)\bmoved\s+to\b|\bmoved\s+in\s+Case\s+(?:No\.?|#)\s*[\w./-]+(?:\s*(?:,|and|&)\s*Case\s+(?:No\.?|#)\s*[\w./-]+)*(?![\w./-])|\b(?-i:[A-Z][\w'-]+)\s+moved\s+that\b|(?:\b(?-i:Mr|Mrs|Ms|Dr)\.\s+)?\b(?-i:[A-Z][\w'-]+)\s+motion(?:ed|s)\s+(?:to|for|that|in)\b|\bMotion\s+(?-i:Mr|Mrs|Ms|Dr)\.\s+(?-i:[A-Z][\w'-]+)\s+(?:to|for)\b|\bA\s+motion\s+(?-i:(?:Vice\s+)?Chair(?:man|woman|person)?|Mr\.|Ms\.|Mrs\.|Dr\.)\s|\bA\s+motion\s+(?-i:[A-Z][\w'-]+)\s+(?:to|for)\b|(?<!\bsecond\sthe\s)(?<!\bseconded\sthe\s)\bmotion\s+by|\bit\s+was\s+moved\s+by|\bseconded\s+a\s+motion\s+to\b|(?:\bmoves|\bI\s+move)\s+(?:that|to|the\s+(?:Zoning\s+)?Board)\b)"
# A motion runs to its result ("Motion passes", "Vote: 5-0") but never into the next motion,
# and never across pages of testimony ("... would move to the neighbor's property ...").
_LOOSE_MOTION_RE = re.compile(_MOTION_START + r"(?:[^.]|\.(?=\S)|\b(?:Mr|Ms|Mrs|Dr|St|No|Sec)\.\s){10,600}?(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bSt)(?<!\bNo)(?<!\bSec)\.(?=\s)",
                              re.I)
_MEMBER = r"(?:Mr|Ms|Mrs|Dr|(?:Vice[\s-]+)?Chair(?:man|woman|person)?|Councilor|Selectman|Selectwoman)\.?\s+[A-Z][\w'-]+"
MOTION_RE = re.compile(_MOTION_START +
                       r"(?:(?!" + _MOTION_START + r").){0,12000}?(?:Motion(?:\s+to\s+\w+)?\s+(?:passes|passed|carries|carried|fails|failed|approved)(?:\s*:?\s*\d\s*-\s*\d(?:\s*-\s*\d)?)?[^.\n]*\.?"
                       r"|Vote\s*:?\s*\d\s*-\s*\d(?:\s*-\s*\d)?[^\n.]{0,80}\.?"
                       r"|\b(?:Request|Variance|Relief|Appeal)\s+(?:granted|denied|approved)\s*:?\s*\d\s*-\s*\d(?:\s*-\s*\d)?"
                       r"|Voted\s+in\s+Favou?r\s*:[\s\S]{0,200}?Opposed\s*:[ \t]*(?:None|[A-Z][\w'-]+(?:,?[ \t]+(?:and[ \t]+)?[A-Z][\w'-]+)*)"
                       r"|Voted\s+in\s+Favou?r\s*:[ \t]*[A-Z][\w'-]+(?:,[ \t]*(?:and[ \t]+)?[A-Z][\w'-]+)*"
                       r"|(?:[A-Z][\w'-]+,\s+)+(?:and\s+)?[A-Z][\w'-]+\s+voted\s+in\s+(?:favou?r|the\s+affirmative)\b[^.\n]{0,80}\.?"
                       r"|\bAll\s+(?:members\s+)?voted\s+in\s+favou?r\b\.?"
                       r"|\bvote\s+(?:was\s+)?taken\s*[-–—:,]?\s*all\s+in\s+favou?r\b(?:\s*[-–—,]\s*unanimous(?:ly)?)?\.?"
                       r"|(?:" + _MEMBER + r"\s+(?:In\s+favou?r|Opposed|Against)\b\s*){3,}"
                       r"(?![\s\S]{0,200}?\bVote\s*:?\s*\d))",  # a tally written after the roll call wins
                       re.I | re.S)
class _Motion:
    """A motion's text and place, like a regex match."""
    def __init__(self, start, text):
        self._s, self._t = start, text

    def start(self):
        return self._s

    def end(self):
        return self._s + len(self._t)

    def group(self, _=0):
        return self._t


def _motions(full, heads):
    """Motions in the minutes. A motion whose result is not written ("All in favor.") must not run
    on through the next case's heading and take that case's vote: it ends at the heading."""
    pos = 0
    while True:
        m = MOTION_RE.search(full, pos)
        if not m:
            return
        cut = None
        for h, hn, hy in heads:
            if m.start() < h < m.end():
                before = {(int(a), b) for a, b in _CASE_REF_RE.findall(full[m.start():h])}
                # A case number that only starts a wrapped line of the motion itself ("... and\n
                # Case #17-2031 to a date certain") is not a heading: a heading follows a finished
                # sentence.
                if full[:h].rstrip()[-1:] not in ".!?:":
                    continue
                if (before and (hn, hy) not in before) or (not before and h - m.start() > 200):
                    cut = h
                    break
        if cut is None:
            yield m
            pos = m.end()
        else:
            yield _Motion(m.start(), full[m.start():cut])
            pos = cut


# A roll call ("Ms. Garon In favor Mr. Conte In favor Mr. Guild Opposed ...") when no tally is written.
_ROLL_RE = re.compile(_MEMBER + r"\s+(In\s+favou?r|Opposed|Against)\b", re.I)


def roll_call(text):
    """(yes, no) from a roll call of three or more members, or from the names voting ("Voted in
    Favor: Eggleton, Epps, Jayne Opposed: Waugh"; "Waugh, Green, and Jayne voted in favor"), else
    None. "Voted in Favor: All Opposed: None" is left to the unanimous check."""
    votes = [v.group(1).lower().startswith("in") for v in _ROLL_RE.finditer(text)]
    if len(votes) >= 3:
        return sum(votes), len(votes) - sum(votes)
    names = lambda t: [w for w in re.split(r",\s*|\s+and\s+|\s+", t.strip()) if re.fullmatch(r"[A-Z][\w'-]+", w)]
    m = re.search(r"Voted\s+in\s+[Ff]avou?r\s*:\s*([\s\S]{0,200}?)\s*Opposed\s*:[ \t]*(None|[A-Z][\w'-]+(?:,?[ \t]+(?:and[ \t]+)?"
                  r"[A-Z][\w'-]+)*)", text)
    if m and m.group(1).strip().lower() != "all":
        yes, no = names(m.group(1)), ([] if m.group(2) == "None" else names(m.group(2)))
        if yes:
            return len(yes), len(no)
    m = None if m else re.search(r"Voted\s+in\s+[Ff]avou?r\s*:[ \t]*([A-Z][\w'-]+(?:,[ \t]*(?:and[ \t]+)?[A-Z][\w'-]+)*)", text)
    if m and m.group(1) != "All":
        return len(names(m.group(1))), 0  # "Voted in Favor: Waugh, Green, Jayne" with no one opposed
    m = re.search(r"((?:[A-Z][\w'-]+,\s+)+(?:and\s+)?[A-Z][\w'-]+)\s+voted\s+in\s+(?:favou?r|the\s+affirmative)", text)
    if m:
        # "..., and Epps voted in the affirmative; Green voted in the negative."
        n = re.match(r"[^.\n]{0,40}?[.;,]?\s*((?:[A-Z][\w'-]+,\s+)*(?:[A-Z][\w'-]+\s+and\s+)?[A-Z][\w'-]+)\s+"
                     r"(?:voted\s+(?:in\s+the\s+negative|against|in\s+opposition)|opposed)", text[m.end():])
        return len(names(m.group(1))), (len(names(n.group(1))) if n else 0)
    # "With Ms. Oak, Mr. Fir, Councilor Ash, and Vice Chairman Pine voting to deny, and Mr. Elm voting
    # in opposition, the motion carried."
    m = re.search(r"\bWith\s+(?!all\b|the\b|everyone\b)([^;]{3,360}?\svoting\s[^;]{2,40}?),?\s+the\s+(?:amended\s+)?motion",
                  text, re.I)
    if m:
        # Groups in either order: "With Mr. Elm voting in opposition, and A, B, and C voting in favor".
        count = lambda t: len([x for x in re.split(r",\s*(?:and\s+)?|\s+and\s+", t) if x.strip()])
        yes = no = 0
        for g in re.finditer(r"(?:^|,?\s+and\s+)(.+?)\s+voting\s+(in\s+favou?r|in\s+the\s+affirmative|to\s+\w+|"
                             r"in\s+opposition|against|in\s+the\s+negative|no)\b", m.group(1), re.I | re.S):
            if re.match(r"in\s+opp|against|in\s+the\s+neg|no", g.group(2), re.I):
                no += count(g.group(1))
            else:
                yes += count(g.group(1))
        if yes + no >= 3:
            return yes, no
    return None
LINE_NO_RE = re.compile(r"^[ \t]*\d{1,4}(?:[ \t]{2,}|$)", re.M)
VOTE_RE = re.compile(r"Vote\s*:?\s*(\d)\s*-\s*(\d)(?:\s*-\s*(\d))?", re.I)


_LEAD_NO = re.compile(r"^[ \t]*(\d{1,4})(?=[ \t]|$)")


def strip_margin_numbers(text):
    """Remove margin line numbers when a page is numbered line by line (most lines start with
    consecutive numbers). Pages without that pattern are returned unchanged."""
    text = text.replace("\x02", "-")  # pdfium writes some hyphens as \x02 ("LU\x0226-53")
    lines = text.splitlines()
    filled = [l for l in lines if l.strip()]
    nums = [int(m.group(1)) for l in filled for m in [_LEAD_NO.match(l)] if m]
    if len(filled) < 5 or len(nums) < 0.5 * len(filled):
        return text
    steps = sum(1 for a, b in zip(nums, nums[1:]) if b == a + 1)
    if steps < 0.6 * (len(nums) - 1):
        return text
    return "\n".join(_LEAD_NO.sub("", l, count=1).lstrip(" \t") if _LEAD_NO.match(l) else l for l in lines)


def _flat(text):
    # Rejoin case numbers broken across lines ("Case #54-\n2024") and normalise spaces.
    t = re.sub(r"(\d)-[ \t]*\n\s*(\d{4})\b", r"\1-\2", strip_margin_numbers(text))
    return LINE_NO_RE.sub("", t)  # margin line numbers used by some towns' minutes


_CASE_REF_RE = re.compile(r"Cases?\s*(?:No\.?|#)?\s*#?\s*(\d{1,3})\s*-\s*(\d{4})(?!\d)", re.I)

# Final disposition first; a "relief not required" motion often follows the real grant.
_RANK = {"granted": 5, "denied": 5, "denied (motion to grant failed)": 5, "withdrawn": 5,
         "rehearing granted": 5, "rehearing denied": 5, "dismissed": 5, "granted in part": 5,
         "recommended approval": 5, "recommended denial": 5, "relief found not required": 2,
         "motion to deny failed (read the page)": 1, "rehearing motion failed (read the page)": 1,
         "continued": 0, None: -1}


# End of the motion's first sentence, not "Mr." / "Ms." / "No." / "Sec." / "St." inside it.
_CLAUSE_END = re.compile(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bSt)(?<!\bNo)(?<!\bSec)(?<!\bAtty)"
                         r"(?<=[a-z\)])\.\s")


# "grant the Appellants' request to continue the case to October 23" is a continuance.
_GRANT_CONTINUANCE = re.compile(r"\b(?:grant|approve)\s+(?:the\s+)?(?:[\w’']+\s+){0,2}?(?:request|motion)\s+"
                                r"(?:to\s+(?:continue|postpone|table)|for\s+(?:a\s+)?(?:continuance|postponement))", re.I)


def _classify(mt):
    """Decide from the motion's opening clause ("moved to grant the variance ..."), so words in
    the findings that follow ("allowing it to continue as a home") cannot change the outcome."""
    head = _CLAUSE_END.split(mt, maxsplit=1)[0][:300]
    fails = re.search(r"motion\s+(?:to\s+\w+\s+)?fail|tie\s+vote|motion\s+(?:did\s+not|does\s+not)\s+(?:pass|carry)",
                      mt.lower())
    vm = _MOTION_VOTE_RE.search(mt)
    rc = None if vm else roll_call(mt)
    if (vm or rc) and not fails:
        yes, no = (int(vm.group(1)), int(vm.group(2))) if vm else rc
        # A motion needs three concurring members (RSA 674:33, III); a tie or fewer fails.
        fails = yes <= no or yes < 3
    # The verb right after "moved to" / "motion to" / "moves that the Board ..." decides; words
    # later in the clause ("to permit the continuance of the home occupation") do not.
    if re.search(r"\b(?:moved?|moves|motion)\b.{0,80}?\bto\s+extend\s+(?:the\s+)?(?:variances?|approvals?|"
                 r"special\s+exceptions?|approval\s+date|deadline|expiration)", head, re.I | re.S) and not fails:
        return "extension granted"  # "Motion ... to extend the variance granted ... to September 6, 2026"
    if re.search(r"\bmove\s+(?:the\s+|this\s+)?(?:petition|application|case|item|hearing|request|matter)s?\b[^.]{0,40}?"
                 r"\bto\s+(?:the\s+[^.]{0,40}?\bmeeting|the\s+first\s+(?:case|item)\s+on\s+the\s+agenda\b|"
                 r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d)",
                 head, re.I):
        return "continued"  # "made a motion to move petition 4 to the November 4, 2025, meeting"
    if re.search(r"\bto\s+Case\s*#?\s*\d{1,3}\s*-\s*\d{4}\s+to\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d",
                 head, re.I) and not fails:
        return "continued"  # the verb left out: "a motion was made by Mr. Oak to Case #25-2031 to September 15th"
    if re.search(r"\bmotion\b(?:[^.]|(?<=\bMr)\.|(?<=\bMs)\.|(?<=\bMrs)\.|(?<=\bDr)\.){0,40}?\bthat\s+(?:the\s+)?[^.]{0,260}?\bbe\s+(?:tabled|continued|postponed)\s+(?:to|until)\s+"
                 r"[^.]{0,80}?(?:\bmeeting\b|\d)", _CLAUSE_END.split(mt, maxsplit=1)[0][:600], re.I) and not fails:
        return "continued"  # "MOTION by Mr. Oak that the two applications of ... be tabled to the September 15 meeting"
    if re.search(r"\baccepts?\s+the\s+(?:request|application|petition)\s+for\s+(?:an?\s+)?(?:variance|special\s+exception|"
                 r"equitable\s+waiver)\b", head, re.I):
        # "moves that the Zoning Board accept the application for a variance ... to permit a garage"
        return "denied (motion to grant failed)" if fails else "granted"
    if _GRANT_CONTINUANCE.search(head) and not fails:
        return "continued"
    if re.search(r"\bmoved\s+in\s+Case\s+(?:No\.?|#)\s*[\w./-]+\s+to\s+allow\s+(?:an?\s+|the\s+)?(?:variance|special\s+exception|"
                 r"equitable\s+waiver)\b", head, re.I):
        # "R. Oak moved in Case No. 4.16.2031-3 to allow a special exception for ..."
        return "denied (motion to grant failed)" if fails else "granted"
    # "a motion to affirm in part and to reverse and remand in part the Zoning Administrator's
    # decision"; "grant in part and deny in part".
    if re.search(r"\b(?:affirm|uphold|grant|approve|deny)\w*\s+in\s+part\s*,?\s+and\s+(?:to\s+)?(?:reverse|overturn|"
                 r"grant|approve|deny)\w*(?:\s+and\s+remand)?\s+in\s+part\b", head, re.I) and not fails:
        return "granted in part"
    # Administrative appeals: "uphold the appeal ... and overturn the decision of the Code Official"
    # grants the appeal; "uphold the Zoning Administrator's decision" denies it.
    if re.search(r"\b(?:uphold|sustain)s?\s+(?:the\s+)?(?:\w+[’']?s?\s+)?appeal\b|\b(?:overturn|reverse)s?\s+(?:the\s+)?"
                 r"(?:[\w’']+\s+){0,3}?(?:decision|determination|interpretation)s?\b", head, re.I):
        return "denied (motion to grant failed)" if fails else "granted"
    if re.search(r"\b(?:uphold|affirm|sustain)s?\s+the\s+(?:[\w’']+\s+){0,4}?(?:decision|determination|interpretation)s?\b", head, re.I):
        return "motion to deny failed (read the page)" if fails else "denied"
    rec = re.search(r"\bto\s+recommend\s+(approval|denial)", head, re.I)
    if rec and not fails:
        # Pease properties: the board recommends; the Pease Development Authority decides.
        return "recommended " + rec.group(1).lower()
    if re.search(r"\bdecline[sd]?\s+to\s+(?:take|accept|exercise|assume|hear)\b[^.]{0,30}?\bjurisdiction|"
                 r"\bdismiss(?:es|ed)?\s+(?:the\s+)?(?:appeal|application|request|petition|case)\b|"
                 r"\b(?:deny|denies|denied)\s+(?:the\s+request\s+to\s+hear|hearing)\b|\b(?:decline|refuse)[sd]?\s+to\s+hear\b|"
                 # "that the Board is without jurisdiction to hear the case based on Fisher v. Dover"
                 r"\b(?:is\s+without|does\s+not\s+have|has\s+no|lacks?)\s+(?:the\s+)?juris\w*|\b(?:was|is)\s+outside\s+(?:of\s+)?(?:the\s+)?juris\w*",
                 head, re.I) and not fails:
        # "decline to take jurisdiction over the appeal ... and further deny the application"; "deny the
        # request to hear the variance applications" (a re-filing not materially different).
        return "dismissed"
    if re.search(r"\bno\s+(?:good\s+)?(?:reason|basis|grounds?|cause)\b.{0,60}?\bto\s+(?:grant|approve|rehear)\b|"
                 r"\bnot\s+(?:\w+\s+){0,2}?to\s+(?:grant|approve|rehear)\b", head, re.I | re.S):
        # "finds no good reason that exists to grant the rehearing"; "not to rehear"
        reh = re.search(r"rehear|reconsideration", head, re.I)
        return ("rehearing motion failed (read the page)" if reh else "motion to deny failed (read the page)") \
            if fails else ("rehearing denied" if reh else "denied")
    verb = _VERB_RE.search(head)
    if verb:
        # "the Board approves the request", "allow the request for a variance", "that we continue"
        v = {"denies": "deny", "allow": "grant", "allows": "grant"}.get(verb.group(1).lower(),
                                                                        re.sub(r"s$", "", verb.group(1).lower()))
        after = head[verb.end(): verb.end() + 40]
        reh = re.search(r"rehearing|reconsideration", head, re.I)
        if v.startswith("accept") or (v in ("grant", "approve") and re.search(
                r"withdraw", head[verb.end(): verb.end() + 120], re.I)):
            return "withdrawn"  # "to grant a withdrawal", "to grant ... for Case #48 to be withdrawn"
        if v in ("continue", "postpone", "table") or (
                v in ("grant", "approve") and re.match(r"\s+(?:a\s+|the\s+)?(?:continuance|postponement)", after, re.I)):
            return "continued"
        if v == "deny":
            if reh:
                return "rehearing motion failed (read the page)" if fails else "rehearing denied"
            return "motion to deny failed (read the page)" if fails else "denied"
        if reh:
            return "rehearing motion failed (read the page)" if fails else "rehearing granted"
        return "denied (motion to grant failed)" if fails else "granted"
    # "that the request of A for a variance ... be approved"; "that the applications of A ... until
    # the July 19, 2016 Zoning Board of Adjustment meeting" (the verb left out).
    body = re.split(r"\bseconded\b", mt, maxsplit=1, flags=re.I)[0]
    # Londonderry: "moved in Case No. 02-18-2031-2 request for variance ... be denied"; "moved in Case
    # No. 02-18-2031-1, a request for special exception ..., the request ... be allowed".
    if re.match(r"(?:MOTION\s+by\s+[^,]{2,40}?|(?:\w[\w.\s]{0,40}?)?\bmove[sd]?)(?:\s+that\s+the|"
                r"\s+in\s+Case\s+(?:No\.?|#)\s*[\w./-]+,?\s+(?:that\s+)?(?:the\s+|a\s+)?)\s*(?:request|application|petition|appeal|"
                r"variance|special\s+exception)s?\b", mt, re.I | re.S):
        pas = re.search(r"\bbe\s+(approved|granted|allowed|denied|continued|tabled|postponed)\b", body, re.I)
        if pas:
            w = pas.group(1).lower()
            if w in ("continued", "tabled", "postponed"):
                return "continued"
            if w == "denied":
                return "motion to deny failed (read the page)" if fails else "denied"
            return "denied (motion to grant failed)" if fails else "granted"
        if re.search(r"\buntil\s+the\s+[A-Z][a-z]+\s+\d{1,2},?\s+\d{4}\s+(?:[\w ]{0,40}\s)?meeting\b", body) and not fails:
            return "continued"
    # Whether a grant is of a rehearing is taken from the request itself (see service), not from
    # nearby words: some clerks end every motion with "motion for rehearing passed".
    r = _classify_text(head.lower(), fails) or _classify_text(mt.lower(), fails)
    if not r and re.search(r"(?:\bfor\s+Case\s*#?\s*\d{1,3}\s*-\s*\d{4}\b[^.]{0,80}?|\bmade\s+by\s+(?:Vice\s+Chair|Chair(?:man|woman)?|"
                           r"Mr\.|Ms\.|Mrs\.)\s*[A-Z][\w'-]+\s+)(?:\bto\s+allow\b|\bvariance\s+relief\b|"
                           r"\brelief\s+(?:as\s+requested\s+)?from\b|\bfrom\s+Sections?\b|\bto\s+prove\s+the\s+(?:equitable\s+waiver|"
                           r"variance|special\s+exception|application|request)\b)", head, re.I):
        # The verb left out: "motion ... for Case #50-2031: Parcel 95-Z-3 to allow construction of a
        # pool"; "for Case #43-2031: Parcel 96-Z-4 variance relief as requested from Section(s) 405.2".
        return "denied (motion to grant failed)" if fails else "granted"
    return r


_VERB_RE = re.compile(r"\b(?:moved?|moves|motion)\b.{0,80}?\b(?:to|that\s+we|that\s+the\s+[\w\s]{1,40}?|"
                      r"the\s+(?:Zoning\s+)?Board(?:\s+of\s+Adjustment)?)\s+"
                      r"(grants?|approves?|deny|denies|postpones?|tables?|accept\s+the\s+withdrawal|"
                      # not "a variance in order to continue to operate a business"
                      r"continues?(?!\s+to\s+(?:operate|use|run|keep|allow|have|be|maintain|conduct)\b)|"
                      r"(?<=Board\s)allows?(?=\s+the\s+(?:request|application|appeal))|"
                      r"(?<=Adjustment\s)allows?(?=\s+the\s+(?:request|application|appeal)))\b",
                      re.I | re.S)
# The vote itself: "Vote: 5-0", "vote of 4-1", "carried 5-0", "Motion denied 4-0", "passed by a vote of 3-2", "Tie Vote 2-2";
# not lot numbers ("Lot 3-4") or hours ("5-6 p.m.").
_MOTION_VOTE_RE = re.compile(r"(?:vote\s+of|vote\s*(?:taken\s*)?[:\-–]?|carried|carries|passed|passes|failed|fails|"
                             r"(?:motion|request|variance|relief|appeal)\s+(?:denied|approved|granted))"
                             r"(?:\s+by\s+a\s+vote\s+of)?\s*[,:]?\s*(\d)\s*(?:-|to)\s*(\d)(?!\s*[ap]\.?m\b)(?!\d)",
                             re.I)


def _classify_text(low, fails):
    if re.search(r"\bto\s+continue|\bcontinue[ds]?\s+(?:the\s+)?(?:case|hearing|application|matter)\b|\bto\s+table|continuance|\bpostpone|"
                 r"\bbe\s+continued\b|\b(?:schedule|hold)\s+a\s+site\s+walk\b|\bcontinuation\s+of\s+the\s+(?:case|hearing)\b", low):
        return "continued"
    if re.search(r"withdraw", low):
        return "withdrawn"
    if re.search(r"rehearing", low):
        if fails:
            return "rehearing motion failed (read the page)"
        return "rehearing granted" if re.search(r"to\s+grant", low) else "rehearing denied"
    if re.search(r"\bto\s+deny|\bdeny\b|act\s+unfavorabl|unfavorable\s+action", low):
        return "denied" if not fails else "motion to deny failed (read the page)"
    if re.search(r"\bto\s+(grant|approve)|\bgrant\b|\bapprove\b|act\s+favorabl|favorable\s+action", low):
        return "granted" if not fails else "denied (motion to grant failed)"
    if re.search(r"not required|\bno\s+variance\s+(?:was|is)\s+(?:necessary|needed|required)|\bdoes\s+not\s+need\s+a\s+variance|"
                 r"\b(?:is|was|are|were)\s+not\s+(?:needed|necessary)\b", low):
        return "relief found not required"
    return None


def _cites_other_request(mt, full, heads, sections, at):
    """The motion's sections are all in the request of the case whose heading it sits under, but
    not all in the named case's own request ("Case #44-2031 to grant relief from Sections 405.2,
    405.3, 702" in the 45-2031 hearing, where 44-2031 asked for 702 and 703). A motion citing no
    section goes by the heading alone."""
    def secs(t):  # "Section 702", "Section(s) 405.2, 405.3, 702 & Appendix A-1"
        t = t[t.lower().find("section"):] if "section" in t.lower() else ""
        return _section_set(t) | set(re.findall(r"(?<![\d.\-])\d{3}(?:\.\d+)*(?![\d\-]|\.\d)", t))
    cited = secs(_CLAUSE_END.split(mt, maxsplit=1)[0])
    if not cited:
        return True  # nothing to compare: the heading it sits under decides
    h = max(x for x, _, _ in heads if x < at)
    nxt = min([x for x, _, _ in heads if x > h] + [len(full)])
    own = set().union(*(secs(full[s:min(e, s + 1500)]) for s, e in sections))
    there = secs(full[h:min(nxt, h + 1500, at)])  # the request as read, not the motion itself
    return cited <= there and not cited <= own


def parse_minutes_for(case_no, pages):
    """Find the deciding motion for a case in minutes pages [(page_no, text)].

    Pages are read as one text so a motion that runs onto the next page is kept whole. A motion
    counts when it names the case, or when it sits in the case's own section of the minutes and
    names no other case (minutes sometimes mistype the number); the second kind is marked
    "section" so it gets read on the page.

    Returns dict(decision, vote, quote, page, confidence) or None when not found.
    """
    if not re.fullmatch(r"\d{1,3}-\d{4}", case_no):
        return None
    n, year = case_no.split("-")
    n = int(n)
    parts, offsets, pos = [], [], 0
    for page_no, text in pages:
        t = _flat(text)
        offsets.append((pos, page_no))
        parts.append(t)
        pos += len(t) + 1
    full = "\n".join(parts)

    def page_at(i):
        pg = offsets[0][1] if offsets else 1
        for o, p in offsets:
            if o <= i:
                pg = p
        return pg

    # The case's sections: from its header to the next header of another case.
    heads = []
    for m in HEADER_RE.finditer(full):
        r = re.search(CASE_NO, m.group(0))
        if r:
            heads.append((m.start(), int(r.group(1)), r.group(2)))
    others = {(hn, hy) for _, hn, hy in heads} - {(n, year)}
    sections = []
    for k, (s, hn, hy) in enumerate(heads):
        if (hn, hy) != (n, year):
            continue
        e = next((s2 for s2, n2, y2 in heads[k + 1:] if (n2, y2) != (n, year)), len(full))
        sections.append((s, e))

    found = []
    prev_end = 0  # end of the motion before this one
    motions = list(_motions(full, heads))
    named_any = {(int(a), b) for x in motions for a, b in _CASE_REF_RE.findall(x.group(0))}
    for m in motions:
        mt = m.group(0)
        low = mt.lower()
        prev_end, m_prev_end = m.end(), prev_end
        if re.search(r"findings of fact|(?:go|going|enter|entering|exit|exiting)\s+(?:into\s+|out\s+of\s+)?(?:a\s+|the\s+)?deliberative|"
                     r"(?:into|out\s+of)\s+(?:a\s+|the\s+)?deliberative\s+session|go into|come out of|non-?public|approve\s+(?:the\s+)?(?:[\w,]+\s+){0,6}?minutes",
                     low) and not re.search(r"\bcontinue\s+(?:the\s+)?case\s+(?:to|until)\b", low):
            continue  # but "come out of deliberative session ... and continue the case to July 8th"
        refs = {(int(a), b) for a, b in _CASE_REF_RE.findall(mt)}
        for lst in re.finditer(r"\bCases\s*(?:Nos?\.?|#)?\s*\d{1,3}\s*-\s*\d{4}(?:\s*(?:,|and|&)\s*#?\d{1,3}\s*-\s*\d{4})+", mt, re.I):
            refs |= {(int(a), b) for a, b in re.findall(r"(\d{1,3})\s*-\s*(\d{4})", lst.group(0))}  # "Cases 21-2031 and 22-2031"
        if (n, year) in refs:
            how = "named"
            if sections and not any(s <= m.start() < e for s, e in sections) and (_classify(mt) or "").startswith(("granted", "denied")) \
                    and any(h < m.start() and (hn, hy) != (n, year) for h, hn, hy in heads) \
                    and next((hn, hy) for h, hn, hy in reversed(heads) if h < m.start()) not in named_any | {(n, year)} \
                    and (n, year) not in {(int(a), b) for a, b in re.findall(
                        CASE_NO, full[max(0, m.start() - 300, m_prev_end): m.start()])} \
                    and _cites_other_request(mt, full, heads, sections, m.start()):
                # A grant or denial under another case's heading, away from this case's own
                # section, where no motion names that other case: the minutes mistyped its number
                # ("Case #50-2031" in the 56-2031 hearing).
                continue
        elif any(s <= m.start() < e for s, e in sections) and not (
                refs & others or any(rn != n for rn, ry in refs)):
            # Inside this case's section and naming no other case (a mistyped year such as
            # "18-2013" for 18-2031 is kept; another number, of any year, is not).
            how = "section"
            if _PROCEDURAL_RE.search(_CLAUSE_END.split(mt, maxsplit=1)[0][:300]) or not re.search(
                    r"variance|special\s+exception|relief|appeal|section|case|application|request|petition|"
                    r"waiver|rehearing|continu|table|postpone|withdr|grant|deny|denied", low):
                continue  # other business after the last case: "to approve Ann Roe to an alternate position"
        else:
            continue
        vote = VOTE_RE.search(mt) or _MOTION_VOTE_RE.search(mt)  # "Motion passed: 5-0"
        found.append({
            "decision": _classify(mt),
            "vote": "-".join(g for g in vote.groups() if g) if vote else None,
            "quote": " ".join(mt.split())[:900],
            "page": page_at(m.start()),
            "conditions": bool(re.search(r"condition", low)),
            "how": how,
        })
    if not any(f["decision"] for f in found):
        # A motion naming the case whose result is written another way ("Roll call vote- All voted
        # no. Reasons for denial: ..."): its outcome from the wording, no vote.
        for m in _LOOSE_MOTION_RE.finditer(full):
            mt = m.group(0)
            if (n, year) not in {(int(a), b) for a, b in _CASE_REF_RE.findall(mt)} or _PROCEDURAL_RE.search(mt[:200]):
                continue
            d = _classify(mt)
            if d in ("granted", "denied", "continued", "withdrawn", "dismissed", "relief found not required"):
                after = full[m.end(): m.end() + 300]
                nx = re.search(_MOTION_START, after, re.I)
                v = _MOTION_VOTE_RE.search(after[: nx.start()] if nx else after)
                found = [{"decision": d, "vote": f"{v.group(1)}-{v.group(2)}" if v else None, "quote": " ".join(mt.split())[:900], "page": page_at(m.start()),
                          "conditions": bool(re.search(r"condition", mt, re.I)), "how": "named"}]
    if not found:
        # "The Chair stated Case #16-2031 has been moved to May 27, 2031 due to an error in the posting."
        for a in re.finditer(r"\bCases?\s*(?:No\.?|#)?\s*#?\s*0?" + str(n) + r"\s*-\s*" + year + r"(?!\d)[^.]{0,40}?\b(?:has\s+been|"
                             r"was|is|will\s+be)\s+(?:moved|continued|postponed|tabled|rescheduled)\s+(?:to|until)\s+[^.]{3,120}\.|"
                             # "Case 08-2031: Parcel 97-Z-3 WAS NOT POSTED - WILL BE HEARD AUGUST 10, 2031"
                             r"\bCases?\s*(?:No\.?|#)?\s*#?\s*0?" + str(n) + r"\s*-\s*" + year + r"(?!\d)[^.\n]{0,80}?\bwill\s+be\s+heard\s+"
                             r"(?:on\s+|at\s+the\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s*\d{4}",
                             full, re.I):
            q = " ".join(_sentence_of(full, a.start(), a.group(0), always=True).split())[:400]
            return {"decision": "continued", "vote": None, "quote": q, "page": page_at(a.start()),
                    "conditions": False, "how": "named", "confidence": "low"}
        # "The Board is in favor of accepting the withdrawal. Vote 4-0. Motion passes." in the case's
        # own section.
        for s, e in sections:
            w = re.search(r"\b(?:in\s+favou?r\s+of\s+)?accept(?:ing|s|ed)?\s+the\s+withdrawal\b[^.]{0,80}\.\s*Vote\s*:?\s*(\d)\s*-\s*(\d)",
                          full[s:e], re.I)
            if w:
                return {"decision": "withdrawn", "vote": f"{w.group(1)}-{w.group(2)}",
                        "quote": " ".join(_sentence_of(full, s + w.start(), w.group(0), always=True).split())[:400],
                        "page": page_at(s + w.start()), "conditions": False, "how": "section",
                        "confidence": "section (the motion does not name this case number; read the page)"}
        # "Motion to continue the Roe 40 Sample Rd ... to the May 21, 2031 meeting." with no mover or
        # vote written, in the case's own section; "The applicant requested the case be continued to
        # the next available date, March 25th."
        for s, e in sections:
            c = re.search(r"\brequested\s+(?:that\s+)?(?:the|this|their|its)\s+(?:case|application|request|hearing)\s+be\s+"
                          r"(?:continued|tabled|postponed)\s+(?:to|until)\s+[^.]{3,120}\.", full[s:e], re.I)
            if c:
                return {"decision": "continued", "vote": None,
                        "quote": " ".join(_sentence_of(full, s + c.start(), c.group(0), always=True).split())[:400],
                        "page": page_at(s + c.start()), "conditions": False, "how": "section",
                        "confidence": "section (the motion does not name this case number; read the page)"}
            c = re.search(r"\bMotion\s+to\s+(?:continue|postpone|table)\b(?:[^.]|\.(?=\d)){0,200}?\bto\s+the\s+[^.]{3,60}?\bmeeting\b\.?",
                          full[s:e], re.I)
            if c:
                return {"decision": "continued", "vote": None, "quote": " ".join(c.group(0).split()),
                        "page": page_at(s + c.start()), "conditions": False, "how": "section",
                        "confidence": "section (the motion does not name this case number; read the page)"}
        return None
    best_rank = max(_RANK.get(f["decision"], 0) for f in found)
    top = [f for f in found if _RANK.get(f["decision"], 0) == best_rank]
    named = [f for f in top if f["how"] == "named"]
    pick = (named or top)[-1]  # a motion naming the case wins a tie ...
    if pick["decision"] == "denied (motion to grant failed)":
        # ... but a failed grant ("No second. Motion fails.") followed by the denial that passed,
        # in the case's own section, is decided by that denial.
        later = [f for f in top[top.index(pick) + 1:] if f["decision"] == "denied"]
        pick = later[-1] if later else pick
    best = dict(pick)
    if best["how"] == "section":
        best["confidence"] = "section (the motion does not name this case number; read the page)"
    else:
        best["confidence"] = "pattern" if best["decision"] and best["vote"] else "low"
    best["all_motions"] = len(found)
    # Another motion for the case with the other outcome (relief from two sections granted, a
    # third denied without prejudice): reported beside the decision, as parse_decision_for does.
    other = next((f for f in found if f["decision"] in ("granted", "denied") and best["decision"] in ("granted", "denied")
                  and f["decision"] != best["decision"] and f["how"] == "named"), None)
    if other:
        best["also"] = {"decision": other["decision"], "quote": other["quote"][:300], "page": other["page"]}
    return best


# ------------------------------------------------------------------ paragraph-style agendas
# Many towns list each application as one numbered or lettered paragraph instead of a "Case
# N-YYYY" heading block. Seen so far:
#   "A. The request of X (Owner), for property located at 12 Main Street whereas ... (LU-26-120)"
#   "1) Case #1-1 / Property: 27 Main Road / Assessor Plan 207, Lot 49" (no year in the number)
#   "CASE #05075-Z2024-24: X, Agent for Y, a special exception ... at 5 Main Rd., Tax Map 47, Lot 73"
#   "1. X for property owned and located at 36 Main Rd, Tax Map 8.4, Lot 7 requests ... Case #37-2024."
#   "1. X (Applicant and Owner) - Request for a variance from ... at 28 Main Road, Lot 19-5-22, Zone R&A."
#   "1. X (Owner) 111 Main Street (Sheet 48 Lot 47) requesting variance from ... RA Zone, Ward 3."
# Items without any number get "item N" (unique within that agenda only).

# "Case #21001-Z2026-20" in mixed case only in the parcel-and-Z form (Rye's "Case # 33-2025." can
# start a wrapped line inside an item).
_ITEM_RE = re.compile(r"(?m)^[ \t]*(?:(?:[A-Z]|\d{1,2})[.)][ \t]+|\d{1,2}\.\)[ \t]+|Item[ \t]+\d{1,2}[.:)][ \t]+|CASES?\s*#|"
                      r"(?i:case)\s*#\s*\d+-Z\d{4}-)")
_RELIEF_WORDS = re.compile(r"variance|special\s+exception|appeal\s+(?:of|from)\s+(?:an\s+)?administrative|"
                           r"equitable\s+waiver|rehearing|waiver\s+(?:of|from|under)|674:41|"
                           # "are appealing the decision of the Zoning Administrator", "appeal the
                           # Zoning Administrator's interpretation"
                           r"\bappeal(?:s|ing)?\s+(?:of\s+|from\s+)?(?:the|an|a)\s+(?:[\w’']+\s+){0,3}?"
                           r"(?:decision|interpretation|determination)|"
                           # "for appeal of decision of administrative officials", "requests an
                           # Administrative Appeal", "222 Court Street – Extension Request", Pease
                           # requests ("relief is needed ... from Section 306.01(d)"), and Rye's
                           # "requests from 190-6.3.A/B" (the word "variances" left out).
                           r"\bappeal\s+of\s+decision|administrative\s+appeal|extension\s+request|"
                           r"request(?:s|ing)?\s+(?:an?\s+)?extension\b|relief\s+is\s+needed|"
                           r"requests?\s+(?:relief\s+)?from\s+(?:Section\s+)?\d{2,3}-\d", re.I)
_LU_RE = re.compile(r"\b([A-Z]{2,4}-\d{2}-\d{1,4})\b")
_ZNUM_RE = re.compile(r"CASES?\s*#\s*(?:\d+-)?(Z\d{4}-\d+)", re.I)
# Londonderry style: "Case No. 03-19-2031-2", "Case No. 03/19/2031-2", "Case No. 4.16.2031-1" (the
# date first heard, then the item).
_DATE_CASE_RE = re.compile(r"Case\s*(?:No\.?|#)\s*#?\s*(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*((?:19|20)\d{2})\s*-\s*(\d{1,3})(?![\d.]\d)",
                           re.I)
_YEAR_CASE_RE = re.compile(r"Case\s*(?:No\.?|#)\s*#?\s*(\d{1,3}[a-z]?-\d{4})\b", re.I)
_SHORT_CASE_RE = re.compile(r"Case\s*#?\s*(\d{1,2}-\d{1,2})\b", re.I)
_SUFFIX = (r"(?i:Road|Rd|Street|St|Avenue|Ave|Drive|Dr|Lane|Ln|Way|Court|Ct|Circle|Cir|Place|Pl|Terrace|Ter|"
           r"Highway|Hwy|Boulevard|Blvd|Parkway|Pkwy|Bypass|By-Pass|Trail|Path|Hill|Row|Square|Sq|Extension|Ext)")
# Not "12,122 square feet": a house number never follows a thousands separator, and a street
# suffix is not followed by a unit.
_STREET = (r"((?<![\d,.])\d+[A-Za-z]?(?:\s*(?:&|and|-)\s*[\"“”']?\w{1,4}[\"“”']?)?\s+(?:(?!For\s)[A-Z0-9][\w.'’-]*\s+){0,4}?"
           # "222 Court Street", "4 Oak Hill Road": a second street word after the first.
           + _SUFFIX + r"\b(?:[ \t]+" + _SUFFIX + r"\b)?(?!\s+(?:feet|foot|ft\b|f\.t\.|meters?|miles?|yards?))\.?|(?<![\d,.])\d+\s+(?:(?:US|NH|N\.H\.|State)\s+)?(?:Route|Rte\.?)\s+\w+(?:\s+By-?pass)?"
           # Streets named with a leading word: "24 Via Toscana", "5 Rue Lafayette" (not "3 via Zoom").
           r"|(?<![\d,.])\d+\s+(?:Via|VIA|Rue|RUE|Calle|CALLE|Camino|CAMINO)\s+"
           r"(?!(?i:zoom|teams|e-?mail|phone|webex|video|mail)\b)[A-Z][\w'’-]+)")
_ADDR_BEFORE_PARCEL = re.compile(_STREET + r"\s*[,(]?\s*(?:\(?\s*(?:Sheet|Tax\s+Map|Map|Lot|Assessor))", re.S)
_ADDR_LOCATED = re.compile(r"located\s+(?:at\s+)?" + _STREET, re.I | re.S)  # "The Parcel Is Located 7 Sample Drive"
_ADDR_AT = re.compile(r"\bat\s+" + _STREET, re.S)
_ADDR_ANY = re.compile(_STREET, re.S)
_LBL_ADDR_RE = re.compile(r"^\s*Property:\s*(.+)$", re.I | re.M)
_MAPLOT_RE = re.compile(r"(?:(?:Tax\s+|Assessor\s+)?(?:Map|Plan|Sheet)\s+([\w.\-]+)\s*,?\s*)?\bLots?\s+"
                        r"(\d[\w.\-]*(?:\s*&\s*\d[\w.\-]*)?)", re.I)
_DIST_RES = [re.compile(r"lies\s+within\s+(?:the\s+)?(.{3,80}?)\s+District", re.I),
             re.compile(r"Zoning\s+District:\s*(.+)", re.I),
             re.compile(r"\bin\s+the\s+(.{2,60}?)\s+(?:zoning\s+)?[Dd]istricts?\b"),
             re.compile(r"Property\s+is\s+in\s+the\s+(.{2,80}?)\s+Districts?", re.I),
             re.compile(r"\bZone\s+([A-Z][\w&\-]{0,8})\b"),
             re.compile(r"\b([A-Z][\w&\-]{0,8})\s+Zone\b")]
# "Variance From LZO 4.3.2.A" (the Londonderry Zoning Ordinance, "Section" left out).
_ITEM_SECTION_RE = re.compile(r"(?:(?i:sections?)|§+|\bfrom|\b(?i:from\s+LZO)\b)\s*((?:\d+(?:[ \t]?-[ \t]?|\.)\d+(?:[.\-]?\s?[A-Z0-9]{1,3}\b)*(?:\s*\([A-Za-z0-9]+\))*"
                              r"(?:\s*(?:,|and|&|/)\s*)?)+)")
# "from 104.29 feet to 98.20 feet": a measurement, not a section.
_MEASURE_AFTER = re.compile(r"\s*(?:feet|ft\b|foot|acres?\b|sq\b|sq\.|square|%|percent|inch|to\s+\d)", re.I)
_SECTION_HEAD_RE = re.compile(r"(?m)^[ \t]*(?:[IVX]+)\.[ \t]+[A-Z][A-Za-z &]{3,}:?[ \t]*$")


def _first(regexes, text):
    for rx in regexes:
        m = rx.search(text)
        if m:
            return m
    return None


_LETTERHEAD_LINE = re.compile(r"^[ \t]*(?:.*\b\d{3}[-.]\d{4}\b.*|Fax\b.*|WEB\b.*|www\..*|.*\bPage\s+\d+(?:\s+of\s+\d+)?)[ \t]*$",
                              re.I | re.M)


def _sub_item(text, h):
    """'2) Variance from Section ...' at the start of a line, continuing the '1) Variance ...'
    list of the request above it, is part of that request, not a new item. Nor is '4)' closing
    '(Sheet 102 Lot\n4)'."""
    if re.search(r"\w-[ \t]*\r?\n[ \t]*$", text[max(0, h.start() - 40): h.start()]):
        return True  # "In The Agricultural Residential (AR-\n1) Zoning District": a word broken over the line
    if re.search(r"\b(?:Lots?|Sheet|Map|Parcel|No\.?|#)[ \t]*\r?\n?[ \t]*$", text[max(0, h.start() - 40): h.start()]) \
            and re.match(r"[ \t]*\d{1,4}\)", text[h.start(): h.start() + 8]):
        return True
    # "... For 12 Sample Street – 1) for minimum lot area ... exists,\n2) for maximum density ...":
    # a lower-case line in the request's own numbered list.
    m = re.match(r"[ \t]*(\d{1,2})\)[ \t]+[a-z]", text[h.start(): h.start() + 12])
    if m and int(m.group(1)) > 1 and re.search(rf"(?<![\w(]){int(m.group(1)) - 1}\)[ \t]+[a-z]",
                                               text[max(0, h.start() - 800): h.start()]):
        return True
    m = re.match(r"[ \t]*(\d{1,2})\)[ \t]+(?:(?:Use|Area|Dimensional)\s+)?(?:Variances?|Special\s+Exceptions?|Equitable|Waivers?|Appeal)\b",
                 text[h.start(): h.start() + 80], re.I)
    if not m:
        return False
    before = text[max(0, h.start() - 1500): h.start()]
    if m.group(1) == "1":  # "... which requires the following:\n1) Variance from ..." (letterhead between)
        return _LETTERHEAD_LINE.sub("", before).rstrip().endswith(":")
    return f"{int(m.group(1)) - 1})" in before


def _running_lines(pages):
    """Header or footer lines repeated on several pages ("Agenda, ... Meeting, May 1, 2025 Page 2"),
    compared with their numbers removed. Returns the set of such keys."""
    def key(l):
        return re.sub(r"\d+", "#", " ".join(l.split()).lower())
    seen, paged = {}, set()
    for _, t in pages:
        lines = [l for l in t.splitlines() if l.strip()]
        for l in set(lines[:2] + lines[-2:]):
            seen[key(l)] = seen.get(key(l), 0) + 1
            if len(l) < 120 and re.search(r"\bPage\s+\d+(?:\s+of\s+\d+)?\s*$", l, re.I):
                paged.add(key(l))  # "Agenda, ... May 1, 2025 Page 2" even when only one page has it
    return {k for k, n in seen.items() if n >= 2 and len(k) > 8} | paged


def parse_request_agenda(pages, meeting_date=None):
    running = _running_lines(pages) if len(pages) > 1 else set()
    if running:
        pages = [(no, "\n".join(l for l in t.splitlines()
                                if re.sub(r"\d+", "#", " ".join(l.split()).lower()) not in running))
                 for no, t in pages]
    text, starts = "", []
    for no, t in pages:
        starts.append((len(text), no))
        text += strip_margin_numbers(t) + "\n"
    year = (meeting_date or "")[:4]

    def page_at(pos):
        p = starts[0][1] if starts else 1
        for off, no in starts:
            if off <= pos:
                p = no
        return p

    heads = [h for h in _ITEM_RE.finditer(text) if not _sub_item(text, h)]
    # "THE FOLLOWING ITEMS WILL BE HEARD ON TUESDAY, MAY 27, 2031": the items below it are the
    # second night's, listed again on that night's own agenda.
    other_night = []
    for hm in re.finditer(r"FOLLOWING\s+(?:ITEMS|PETITIONS|APPLICATIONS)\s+WILL\s+BE\s+HEARD\s+ON\s+(?:[A-Z]+DAY,?\s+)?"
                          r"([A-Z]+\s+\d{1,2},?\s+\d{4})", text, re.I):
        try:
            d = datetime.datetime.strptime(" ".join(hm.group(1).replace(",", " ").split()).title(), "%B %d %Y").date().isoformat()
        except ValueError:
            d = None
        other_night.append((hm.start(), bool(d and meeting_date and d != meeting_date)))
    out, seen, prev_line, lines_before = [], set(), None, set()
    for i, h in enumerate(heads):
        if [f for pos, f in other_night if pos < h.start()][-1:] == [True]:
            continue
        block = text[h.start(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        first_line = " ".join(block.split("\n", 1)[0].split()).lower()
        dup = None
        if i and first_line == prev_line and (
                "\f" in text[heads[i - 1].start(): h.start()]
                or any(heads[i - 1].start() < off <= h.start() for off, _ in starts)):
            # The item above printed again after a page break (some exported agendas): keep the
            # fuller copy (the first may be cut off at the foot of the page).
            dup = out[-1] if out and out[-1].get("_head") == i - 1 else None
            if dup is None:
                continue
        if (first_line in lines_before and re.match(r"\d{1,2}[.)]\s+\S*\d", first_line)
                and len(first_line) > 15):  # numbered and naming a property or case, not "1. Variance Application"
            continue  # "9. 59 Mill Street - Variance" printed twice in one web agenda (same number, same heading)
        lines_before.add(first_line)
        prev_line = first_line
        sec = _SECTION_HEAD_RE.search(block, 1)
        block = block[: sec.start()] if sec else block
        # The next section's heading on the last line ("Consider Request for Rehearing in:").
        tail = re.search(r"\n[ \t]*([A-Z][^\n:]{2,80}):[ \t]*\s*$", block)
        if tail and len(tail.group(1).split()) <= 8:
            block = block[: tail.start()]
        # Web agendas list each item's attachments under it ("Documents:\n CASE NO. 4.16.2031-1 84
        # SAMPLE ROAD.PDF"): not part of the request.
        block = re.split(r"\n[ \t]*Documents:[ \t]*\n", block, maxsplit=1)[0]
        block = re.sub(r"(?im)^[ \t]*(?:CASE\s+NO\.|REQUEST\s+FOR|EXHIBIT)[^\n]*\.PDF[ \t]*$", "", block)
        flat = " ".join(block.split())
        if not _RELIEF_WORDS.search(flat) or re.match(r"(?:[A-Z]|\d{1,2})[.)]\s*(?:Approv|Minutes|Adjourn)", flat, re.I):
            continue
        # "CASE #Z41052-2025-04": the letter put before the parcel number instead of the year.
        num = _LU_RE.search(re.sub(r"\b([A-Z]{2,4}-\d{2}-)\s+(?=\d{1,4}\b)", r"\1", flat)) or _ZNUM_RE.search(re.sub(r"(CASES?\s*#\s*)Z(\d+)-(\d{4}-\d+)", r"\1\2-Z\3", flat)) \
            or _YEAR_CASE_RE.search(flat)
        dated = None if num else _DATE_CASE_RE.search(flat[:200])
        short = None if dated else _SHORT_CASE_RE.search(flat[:40])
        if dated:
            num = dated
            case_no = f"{int(dated.group(1)):02d}-{int(dated.group(2)):02d}-{dated.group(3)}-{int(dated.group(4))}"
        elif num:
            case_no = num.group(1)
        elif short:
            case_no = f"{short.group(1)}/{year}" if year else short.group(1)
        lbl = _LBL_ADDR_RE.search(block)
        am = _first([_ADDR_LOCATED, _ADDR_BEFORE_PARCEL, _ADDR_AT, _ADDR_ANY], flat)
        address = _clean(lbl.group(1)) if lbl else (_clean(am.group(1)).rstrip(".,") if am else None)
        if not (num or short or address) and len(_LETTERHEAD_LINE.sub("", block).split()) <= 8:
            continue  # a standing line ("1. Review of Motion for Rehearing:"), not a request
        if not (num or short):
            # No case number: key the item by its property, so a second posting of the same
            # agenda and a later meeting on the same request line up with it. Item numbers
            # restart in each agenda section, so they can't serve as keys.
            if address:
                case_no = f"item at {address}"
                k = 2
                while case_no in seen and not (dup and case_no == dup["case_no"]):  # two requests for one property
                    case_no, k = f"item at {address} ({k})", k + 1
            else:
                case_no = f"item {sum(1 for c in out if re.fullmatch(r'item \d+', c['case_no'])) + 1}"
        if case_no in seen and not (dup and case_no == dup["case_no"]):
            continue
        ml = _MAPLOT_RE.search(flat)
        map_lot = (f"{ml.group(1)}-{ml.group(2)}" if ml.group(1) else ml.group(2)) if ml else None
        dm = _first(_DIST_RES, flat)
        sections = sorted({s.strip(" ,") for m in _ITEM_SECTION_RE.finditer(flat)
                           if not (m.group(0).lower().startswith("from") and _MEASURE_AFTER.match(flat, m.end()))
                           for s in re.split(r"\s*(?:,|&|/|\band\b)\s*", re.sub(r"(?<=\d)[ \t]?-[ \t]?(?=\d)", "-", m.group(1)))
                           if s.strip(" ,")})
        relief = re.sub(r"^\s*(?:(?:[A-Z]|\d{1,2})[.)]\)?\s*|Item\s+\d{1,2}[.:)]\s*)", "", flat)
        if re.match(r"Call\s+to\s+Order", relief, re.I):
            # The agenda's preamble ("Call to Order ... IV. New Business:") before an unnumbered request.
            relief = re.split(r"\b(?:New|Old)\s+Business(?:\s*&\s*Continued\s+Hearings)?\s*:\s*(?:\W?\s*None\s*)?(?:[IVX]+\.\s+[^:]{0,60}:\s*)?",
                              relief)[-1]
        relief = re.sub(r"\s*\[(?:PACKET|REHEARING)\]", "", relief)
        if dup:
            if len(relief) <= len(dup["relief"] or "") and not (address and not dup["address"]):
                continue
            out.remove(dup)
            seen.discard(dup["case_no"])
        seen.add(case_no)
        out.append({"_head": i,
            "case_no": case_no, "address": address, "street_norm": norm_street(address) if address else None,
            "map_lot": map_lot, "district": _clean(dm.group(1)) if dm else None,
            "relief": relief[:1500] or None, "relief_kind": None, "sections": ", ".join(sections) or None,
            "page": page_at(h.start()),
            "continued": bool(re.search(r"continued\s+from|postponed\s+from|was\s+continued", flat, re.I)),
        })
    return [{k: v for k, v in o.items() if k != "_head"} for o in out]


_VOTED_RE = re.compile(r"(?:Board|members?)\s+(?:voted|moved)\s+(?:unanimously\s+)?to\s+(grant|approve|deny|postpone|continue|"
                       r"table|accept\s+the\s+withdrawal|recommend\s+(?:approval|denial)|uphold|overturn|reverse|affirm)(?:[^.]|\.(?=[\dA-Za-z]))*\.", re.I)  # "10.233.21", "190-6.3.B" do not end it
# Motions about running the meeting, not deciding the case.
_PROCEDURAL_RE = re.compile(r"minutes\s+to\s+speak|suspend\s+the\s+rules|out\s+of\s+order|take\s+up|"
                            r"\b(?:recess|adjourn)|extend\s+the\s+meeting|approve\s+the\s+[\w\s,]{0,40}minutes|"
                            r"\bnominat|\belect(?:ion)?\s+(?:of\s+)?officers|\bto\s+serve\s+as\s+(?:vice\s+)?chair|"
                            r"\bappointed\s+(?:as\s+)?(?:the\s+)?(?:vice\s+)?chair|"
                            r"non-?public|public\s+input|(?<!\bper)(?<!\bper\sour)(?<!\bper\sthe)(?<!\bper\sBoard)(?<!\btable\sthe)(?<!\bcontinue\sthe)(?<!\bpostpone\sthe)(?<!\s)\s+deliberat|(?<!\s)deliberat|appointed\s+.{0,40}\s+to\s+vote|continue\s+the\s+meeting|"
                            r"meeting\s+past|accept\s+the\s+[\w\s,]{0,40}minutes|to\s+the\s+next\s+item|"
                            r"elect\s+(?:a\s+)?(?:chair|vice|officers)|"
                            # Board business: "approve Ann Roe's application to be an alternate member";
                            # "appoint Chairman Oak as the Board's representative"; "approve the amendments
                            # to Section 3.5 of the Rules of Procedure".
                            r"\balternate\s+(?:\w+\s+){0,4}?(?:member|position)|\bto\s+appoint\b|"
                            r"amend\w*\s+(?:[\w.]+\s+){0,6}?Rules\s+of\s+Procedure|\bby-?laws\b", re.I)
# "Motion carried, with Ms. Oak and Mr. Elm voting in opposition": not unanimous.
_DISSENT_RE = re.compile(r"\bvot(?:ing|ed)\s+(?:in\s+)?(?:opposition|opposed|against|no\b|nay)|"
                         r"\bopposed\s*[:\-–]\s*(?!None\b|Zero\b|N/?A\b)[A-Z1-9]|"
                         r"\bin\s+opposition\b", re.I)
# "Vote taken – 4-1, Mr. Oak in opposition"; "Vote taken – 3 were in favor, Ms. Elm voted against. 3:1".
_VOTE_OF_RE = re.compile(r"(?:(?:by\s+a\s+)?vote\s+of|motion\s+(?:denied|approved|granted)|vote\s+taken\s*[-–—:]|vote\s+is|"
                         r"(?<=\.\s)(?=\d:\d\s+Motion\s+carrie)|"
                         r"(?:motion\s+)?(?:carried|carries|passed|passes|failed|fails)"
                         r"(?:\s+unanimously\s*,?|\s+with\s+all\s+in\s+favou?r\s*,?|\s*,)?(?:\s+by\s+a\s+vote\s+of)?|Vote\s*:?)"
                         r"\s*(\d)\s*(?:-|to|:)\s*,?\s*(\d)(?!\d)", re.I)  # "a vote of 6-,1" (a typo)


# "4:1 vote. Motion carried." / "Vote taken 5:0 - all in favor."
_VOTE_COLON_RE = re.compile(r"\b(\d)\s*:\s*(\d)\s+vote\b|\bvote\s+taken\s*[-–—,]?\s*(\d)\s*:\s*(\d)\b", re.I)


def _colon_vote(text):
    m = _VOTE_COLON_RE.search(text)
    return (int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4))) if m else None


_LEAD_RE = re.compile(r"MOTION\s+TO\s*:\s*([A-Za-z][^\n]{0,60}?)\s*$", re.I)


_ANY_SECTION_RE = re.compile(r"(?:\bsections?|\bsec\.?|§+)\s*((?:\d+[\-.]\d+(?-i:[.\-]?[A-Z0-9]{1,3}\b)*"
                             r"(?:\s*\([A-Za-z0-9]+\))*(?:\s*(?:,|and|&|/)\s*)?)+)", re.I)


def _sec_norm(s):
    return re.sub(r"[^0-9a-z]", "", s.lower())  # "275-21.B" and "275-21B" are the same section


def _section_set(text):
    text = re.sub(r"(\d)[ \t]*-\s+(?=\d)", r"\1-", text)  # "275-\n22A" / "275- 22A" across a line break
    return {_sec_norm(s) for m in _ANY_SECTION_RE.finditer(text)
            for s in re.split(r"\s*(?:,|&|/|\band\b)\s*", m.group(1)) if _sec_norm(s)}


_KINDS = [("equitable waiver", r"equitable\s+waiver"), ("special exception", r"special\s+exception"),
          ("rehearing", r"rehearing|reconsideration|revisit"), ("appeal", r"appeal\s+(?:of|from)\s+(?:an?\s+)?administrative|"
                                                                     r"\bappeal(?:s|ing)?\s+(?:of\s+|from\s+)?(?:the|an|a)\s+"
                                                                     r"(?:[\w’']+\s+){0,3}?(?:decision|interpretation|determination)"),
          ("variance", r"variance")]


def request_kind(text):
    """The kind of relief a request or motion is about: the earliest kind named in its first 300
    characters ('equitable waiver' before the 'variance' it may mention later)."""
    hits = [(m.start(), k) for k, rx in _KINDS for m in [re.search(rx, (text or "")[:300], re.I)] if m]
    return min(hits)[1] if hits else None


def _sec_match(a, b):
    """'27591' and '27591c' are the same section cited with and without its subsection."""
    short, long_ = sorted((a, b), key=len)
    return long_.startswith(short) and (len(long_) == len(short) or not long_[len(short)].isdigit())


def _unfilled_form(text):
    """A decision form left blank (a postponed case): neither the motion's verb ("MOTION TO: Approve/
    Deny/ Table") nor the findings ("is/isn't needed") were filled in. A tabled case fills in the verb;
    some clerks leave the verb list but fill in the findings."""
    return bool(re.search(r"Approve\s*/\s*Deny\s*/", text[:200], re.I)
                and re.search(r"\bis/isn|\bwill/will\s+not|\bare/are\s+not|\bcannot/can\b", text, re.I))


def _likeness(relief, text):
    """How much of a request's own wording (figures, longer words) a motion repeats."""
    toks = lambda t: set(re.findall(r"\d[\d,.]*\d|\d|[a-z]{6,}", (t or "").lower()))
    return len(toks(relief) & toks(text))


def _joint_motion(d, t):
    """A continuance or withdrawal of several requests at once ("continue the three variance
    applications", "table both requests", "the applications ... are withdrawn")."""
    return d in ("continued", "withdrawn") and bool(re.search(
        r"\b(?:both|all|the\s+(?:two|three|four|five|six|2|3|4|5|6))\s+(?:of\s+the\s+)?(?:\w+\s+){0,2}?"
        r"(?:applications|requests|petitions|appeals|items|cases|variances)\b|\b(?:applications|requests|petitions)\b",
        _CLAUSE_END.split(t, maxsplit=1)[0][:300], re.I))


def _nth_motion_naming(full, starts, key, k, sections=None, several=False, twin=0, kind=None, relief=None):
    found = []
    for rx in (_VOTED_RE, MOTION_RE):
        for x in rx.finditer(full):
            t = x.group(0)
            if _PROCEDURAL_RE.search(t[:200]) or not re.search(key, t, re.I):
                continue
            d = ({"grant": "granted", "approve": "granted", "deny": "denied", "recommend approval": "recommended approval",
                  "recommend denial": "recommended denial"}.get(" ".join(x.group(1).lower().split()))
                 if rx is _VOTED_RE else None) or _classify(t)
            if d == "granted" and _classify(t) == "withdrawn":
                d = "withdrawn"  # "voted to approve the applicants' request to withdraw"
            if d:
                found.append((x.start(), d, t))
    found.sort()
    if several and kind:
        # A motion about another kind of request ("table the variance request of ...") is not this one's.
        # A joint motion ("grant the variances and special exceptions requested by ...") names both.
        named = lambda t: {k for k, rx in _KINDS if re.search(rx, _CLAUSE_END.split(t, maxsplit=1)[0][:300], re.I)}
        found = [f for f in found if not named(f[2]) or kind in named(f[2])]
    want = {_sec_norm(s) for s in (sections or "").split(",") if _sec_norm(s)}
    if several and want and any(_section_set(t) for _, _, t in found):
        # Several requests for the property: the motions that cite all of this request's
        # sections, in order; the (twin+1)-th when earlier requests cite the same sections.
        cover = [f for f in found if all(any(_sec_match(w, m) for m in _section_set(f[2])) for w in want)
                 and (not kind or request_kind(_CLAUSE_END.split(f[2], maxsplit=1)[0]) in (None, kind))]
        if len(cover) <= twin:
            j = [f for f in found if _joint_motion(f[1], f[2])]
            if not j:
                return None
            pos, d, t = j[-1]
        else:
            pos, d, t = cover[twin]
    elif want and len(found) > 1 and any(_section_set(t) for _, _, t in found):
        # Several motions name the property: the one citing this request's own sections; none
        # means not decided here. Motions that tie but agree ("deny ... to revisit", "deny
        # hearing ...") give their common outcome.
        scored = [(len(want & _section_set(t)), -i) for i, (_, _, t) in enumerate(found)]
        best = max(scored, default=(0, 0))
        tied = [found[-s[1]] for s in scored if s[0] == best[0]]
        if best[0] == 0 or len({d for _, d, _ in tied}) > 1:
            return None
        # Agreeing motions: the one repeating the request's own wording (a motion for the next case
        # may misname this address), else the last (an amended motion).
        pos, d, t = max(reversed(tied), key=lambda f: _likeness(relief, f[2])) if relief else tied[-1]
    elif len(found) < k:
        # One motion for all the property's requests ("continue the three variance applications of
        # 21 Sample Street, LP to the March 21 meeting") decides each of them.
        j = [f for f in found if _joint_motion(f[1], f[2])] if several else []
        if not j:
            return None
        pos, d, t = j[-1]
    else:
        pos, d, t = found[k - 1]
    page = starts[0][1]
    for off, no in starts:
        if off <= pos:
            page = no
    return {"decision": d, "vote": _motion_vote(full, pos, t),
            "quote": " ".join(t.split())[:400], "page": page, "how": "address", "confidence": "low"}


def _from_sentence_start(full, pos, quote):
    """A motion quote that starts mid-sentence ("moved, and Green seconded a motion to approve",
    "moves that the Board grant"): from the sentence's start, which names the member."""
    back = full[max(0, pos - 160): pos]
    if not re.match(r"(?:seconded|moved|moves)\b", quote):
        # "Mr. Mattson moved that ..." found at the name: keep the title before it.
        t = re.search(r"\b(?:Mr|Ms|Mrs|Dr|Atty)\.[ \t]*$", back)
        return back[t.start():] + quote if t else quote
    ends = [m.end() for m in re.finditer(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bAtty)(?<![\s(][A-Z])(?<!^[A-Z])\.\s+|[:;]\s+|\n\s*\n|\n(?=[A-Z])", back)]
    return back[ends[-1]:] + quote if ends and len(back) - ends[-1] < 140 else quote


def _sentence_of(full, pos, quote, always=False):
    """An announcement found mid-sentence ("is tabled to the May 16 meeting"): from its sentence's
    start ("Chairman Oak stated this application is tabled to ..."), line wraps included."""
    if not (always or quote[:1].islower()):
        return quote
    back = full[max(0, pos - 240): pos]
    # A page header ends with its page number ("... Minutes – August 15, 2031 22", "Page 18 of 31").
    ends = [m.end() for m in re.finditer(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bAtty)(?<!\bNo)(?<!\bNos)(?<![\s(][A-Z])(?<!^[A-Z])\.\s+|[:;]\s+|\n\s*\n|"
                                         r"^|\)\s*\n|\]\s*|\s\d{1,3}[ \t]*\r?\n", back)]
    out = back[ends[-1]:] + quote if ends and (ends[-1] > 0 or pos <= 240) else quote
    if out[:1] in "([" and {"(": ")", "[": "]"}[out[0]] not in out:
        out = out[1:]  # "[At the request of the applicant, this application was postponed to ..." (closed later)
    return out


def _motion_vote(full, pos, t):
    """The vote on the motion t found at pos in full: a tally, a roll call, or "unanimous"."""
    vm = _VOTE_OF_RE.search(full[pos: pos + len(t) + 300])
    rc = None if vm else (roll_call(t) or _colon_vote(full[pos: pos + len(t) + 300]))
    unanimous = not vm and not _DISSENT_RE.search(t) and re.search(r"unanimous|vote\s+(?:was\s+)?taken\s*[-–—:,]?\s*all\s+in\s+favou?r|motion\s+passed\s+with\s+all\s+in\s+favou?r|"
                                     r"all\s+(?:\w+\s+){0,4}members\s+voting\s+in\s+(?:the\s+affirmative|favou?r)|"
                                     r"voted\s+in\s+favou?r\s*:\s*all\b|\ball\s+(?:members\s+)?voted\s+in\s+favou?r", t, re.I)
    return f"{vm.group(1)}-{vm.group(2)}" if vm else (f"{rc[0]}-{rc[1]}" if rc else ("unanimous" if unanimous else None))


def _number_key(case_no):
    """Pattern for a case number in letters and minutes, never matching inside a longer one
    (LU-26-12 is not LU-26-120). Year-style numbers (5-2024) are left to parse_minutes_for;
    short ones ('1-1/2025') are written 'Case #1-1' in the documents."""
    if not case_no or case_no.startswith("item ") or re.fullmatch(r"\d{1,3}[a-z]?-\d{4}", case_no):
        return None
    dm = re.fullmatch(r"(\d\d)-(\d\d)-(\d{4})-(\d+)", case_no)
    if dm:  # "03-19-2031-2", written "3/19/2031-2" or "03.19.2031-2" too
        sep = r"\s*[-/.]\s*"
        return (r"(?<![\w.\-/])0?" + str(int(dm.group(1))) + sep + "0?" + str(int(dm.group(2))) + sep + dm.group(3)
                + r"\s*-\s*0?" + dm.group(4) + r"(?![\w-]|[.,]\d)")
    if "/" in case_no:
        return r"Case\s*#?\s*" + re.escape(case_no.split("/")[0]) + r"(?![\w-])"
    if case_no[:1].isalpha():  # "CASE #24060-Z2026-13": the parcel number before "Z2026-13"
        # ... and "Z2025-07-9" for cases 07 to 09 heard together.
        # "Case #Z2026-\n05": the number broken over a line.
        key = r"(?:(?<![\w-])|(?<=\d-))" + re.escape(case_no).replace(r"\-", r"-[ \t]*\n?[ \t]*") + r"(?!\w|-(?!\d{1,2}\b))"
        z = re.fullmatch(r"([A-Z])(\d{4})-0*(\d{1,3})", case_no)
        if z:
            # "a motion to dismiss Case #2026-19" (no letter); "Cases #06028-Z2024-016 & 019" (a list).
            n = r"0*" + z.group(3) + r"(?![\w-])"
            key = (r"(?:" + key + r"|Case\s*#?\s*" + z.group(2) + r"-" + n + r"|(?:(?<![\w-])|(?<=\d-))" + z.group(1) + z.group(2)
                   + r"-\d{1,3}(?:\s*(?:,|&|and)\s*\d{1,3}){0,4}?\s*(?:,|&|and)\s*" + n
                   # "Case #Z41052-2025-04": the letter before the parcel number.
                   + r"|(?<![\w-])" + z.group(1) + r"\d{3,6}-" + z.group(2) + r"-" + n + r")")
        return key
    return r"(?<![\w-])" + re.escape(case_no) + r"(?![\w-])"


def _address_key(address, loose=False):
    """'12 Main Street' but not inside '112 Main Street' or '12 Main Streets'. loose: the number
    and the first word of the street ('9 Birch' for '9 Birch Lane' / '9 Birch Ln')."""
    words = address.split()
    if loose and len(words) > 2 and words[0][:1].isdigit():
        words = words[:2]
    if loose and len(words) == 2 and words[0][:1].isdigit() and re.fullmatch(r"[A-Za-z]{5,}", words[1]):
        # Minutes mistype a doubled letter ("97 Millvile Street" for "97 Millville Street").
        core = re.sub(r"(\w)\1+", r"\1", words[1])
        return (r"(?<![\w-])" + re.escape(words[0]) + r"\s+" + "".join(c + "{1,2}" for c in core)
                + r"(?![\w])")
    # "445 Rte 101" on the agenda, "445 Route 101" in the motion.
    # Not a company named after the property ("the application for 2 Sample Road LLC and ...").
    return (r"(?<![\w-])" + r"\s+".join(r"(?:Route|Rte\.?|Rt\.)" if re.fullmatch(r"(?i)route|rte\.?|rt\.", w)
                                       else re.escape(w) for w in words)
            + r"(?![\w])(?!\s*,?\s*(?:LLC|L\.L\.C|Inc\b|Corp|Realty|Holdings|Properties|Associates|Trust\b))")


def _in_speech(text, pos):
    """Whether text[pos] sits in a sentence of reported speech ("He said ... 205 Shore Drive")."""
    sent = re.split(r"[.?!]\s", text[max(0, pos - 300): pos])[-1]
    return bool(re.search(r"\b(?:said|says|stated|asked|noted|explained|mentioned|added|commented|replied|"
                          r"pointed\s+out)\b", sent, re.I))


def _figures(text):
    """The measurements a request or motion states ("11.1 feet", "1,038 sq. ft.", "20’ x 24’"); not
    list numbers ("5)"), section numbers or tallies ("275-22", "5-0"), nor a lone digit without a unit."""
    out = set()
    for m in re.finditer(r"(?<![\w.,-])(\d+(?:,\d{3})*(?:\.\d+)?)(?![\w)]|\s*-\s*\d|-(?!\s*(?:feet|foot|ft)\b))", text or ""):
        x = m.group(1).replace(",", "")
        if len(x) > 1 or re.match(r"\s*(?:feet|foot|ft\b|[’'′]|%|sq|square|inch)", text[m.end(): m.end() + 8], re.I):
            out.add(x)
    return out


def figures_conflict(relief, siblings, motion):
    """True when a motion repeats the figures only another request for the property states (all of
    them, or two or more) and none only this one states: it decided the other request. A joint
    motion ("deny the requests for rehearings", "the variances") is not told apart."""
    if not (relief and siblings):
        return False
    text = re.split(r"findings\s+of\s+fact", motion or "", maxsplit=1, flags=re.I)[0][:700]
    if re.search(r"\b(?:requests|applications|variances|exceptions|rehearings|appeals)\b", text, re.I):
        return False
    head = _figures(text)
    mine = _figures(relief) - set().union(*(_figures(x) for x in siblings))
    theirs = [d for d in (_figures(x) - _figures(relief) for x in siblings) if d]
    return not head & mine and any(d <= head or len(d & head) >= 2 for d in theirs)


def parse_twin_by_figures(address, pages, relief, siblings, others=()):
    """One of several requests for one property that night, when the motions don't name the
    property: the deciding motion in the property's part of the minutes that repeats figures only
    this request states ("garage 11.1 feet from the side property line where 25 feet is required")
    and none that only another request states. `siblings`: the other requests' texts."""
    if not (address and relief and siblings):
        return None
    mine = _figures(relief) - set().union(*(_figures(x) for x in siblings))
    theirs = [_figures(x) - _figures(relief) for x in siblings]
    if not mine:
        return None
    full, starts = "", []
    for no, t in pages:
        starts.append((len(full), no))
        full += strip_margin_numbers(t) + "\n"
    hits = [m for m in re.finditer(_address_key(address, loose=True), full, re.I) if not _in_speech(full, m.start())]
    if not hits:
        return None
    other_keys = [_address_key(o, loose=True) for o in others
                  if o and not o.startswith("item ") and not re.search(r"\d-\d", o) and o != address]
    nxt = [m.start() for k in other_keys for m in re.finditer(k, full[hits[-1].end():], re.I)]
    region = full[hits[0].start(): hits[-1].end() + (min(nxt) if nxt else 45000)]
    found = []
    for x in MOTION_RE.finditer(region):
        t = x.group(0)
        if _PROCEDURAL_RE.search(t[:200]) or _unfilled_form(t):
            continue
        d = _classify(t)
        head = _figures(re.split(r"findings\s+of\s+fact", t, maxsplit=1, flags=re.I)[0][:700])
        if d and head & mine and not any(head & th for th in theirs):
            found.append((x, d))
    if not found:
        return None
    x, d = found[0]
    pos = hits[0].start() + x.start()
    page = starts[0][1]
    for off, no in starts:
        if off <= pos:
            page = no
    return {"decision": d, "vote": _motion_vote(full, pos, x.group(0)),
            "quote": " ".join(_from_sentence_start(full, pos, x.group(0)).split())[:400], "page": page,
            "how": "figures", "confidence": "low"}


_ITEM_HEAD = re.compile(r"(?:^|\n)[ \t]*\d{1,2}[.)][ \t]+[A-Z](?:[^\n]|\n(?![ \t]*\d{1,2}[.)][ \t])){0,160}?"
                        r"\s[–—-]\s+(?:Request|Appeal|Application)")


def parse_by_own_heading(address, pages, relief, siblings, others=()):
    """One of several requests for one property that night, when the motions name neither the
    property nor figures of its own ("third-floor addition where only two floors are allowed"): the
    first deciding motion under the request's own item heading (the one repeating its wording more
    than any other request's), up to the next item heading."""
    if not (address and relief and siblings):
        return None
    full, starts = "", []
    for no, t in pages:
        starts.append((len(full), no))
        full += strip_margin_numbers(t) + "\n"
    key = _address_key(address, loose=True)
    heads = list(_ITEM_HEAD.finditer(full))
    other_keys = [_address_key(o, loose=True) for o in others
                  if o and not o.startswith("item ") and not re.search(r"\d-\d", o) and o != address]
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(full)
        ht = full[h.start(): min(end, h.start() + 700)]
        am = re.search(key, ht, re.I)
        if not am:
            continue
        ht = ht[: am.end()]
        if _likeness(relief, ht) <= max(_likeness(x, ht) for x in siblings):
            continue
        seg = full[h.start() + am.end(): end]
        for x in MOTION_RE.finditer(seg):
            t = x.group(0)
            if _PROCEDURAL_RE.search(t[:200]) or _unfilled_form(t):
                continue
            d = _classify(t)
            if not d:
                continue
            if any(re.search(k, t, re.I) for k in other_keys) or figures_conflict(relief, siblings, t):
                break
            pos = h.start() + am.end() + x.start()
            page = starts[0][1]
            for off, no in starts:
                if off <= pos:
                    page = no
            return {"decision": d, "vote": _motion_vote(full, pos, t),
                    "quote": " ".join(_from_sentence_start(full, pos, t).split())[:400], "page": page,
                    "how": "heading", "confidence": "low"}
    return None


def parse_decision_for(case_no, address, pages, others=(), sections=None, twin=0, relief=None, night_sections=None):
    """Decision for a case keyed by a non-year number (LU-26-126) or by its address, from
    letters of decision, action sheets or minutes. Same result shape as parse_minutes_for.
    `others`: case numbers or addresses of the other cases that night; the case's part of the
    document ends where one of them is named. `twin`: how many earlier requests for the same
    property that night cite the same sections and ask for the same kind of relief; `relief`: the
    request's text, whose kind (variance, special exception, ...) a motion must not contradict.
    `night_sections`: the sections cited by the other requests that night (a request with neither
    case number nor address is matched by its own sections when no other request cites them)."""
    full, starts = "", []
    for no, t in pages:
        starts.append((len(full), no))
        full += strip_margin_numbers(t) + "\n"
    keys = [_number_key(case_no)] if _number_key(case_no) else []
    # A permit number printed with the request ("... Lot 20-21-1, Zoned CO. MUNIS #2031-00157") and
    # under its heading in the minutes: the key for a request without a house number.
    permit = re.search(r"\bMUNIS\s*#\s*(\d{4}-\d{3,6})\b", relief or "") if not address and not keys else None
    if permit:
        keys.append(r"\bMUNIS\s*#\s*" + re.escape(permit.group(1)) + r"(?!\d)")
    if address:
        keys.append(_address_key(address))
    if address and not keys[:-1] and address in others:
        # Several requests for one property that night ("item at 12 Main Street (2)"): the k-th
        # request takes the k-th deciding motion that names the property, or none at all.
        k = int(re.search(r"\((\d+)\)$", case_no).group(1)) if re.search(r"\((\d+)\)$", case_no) else 1
        r = None
        for ak in dict.fromkeys([_address_key(address), _address_key(address, loose=True)]):  # "Rd" / "Road"
            r = _nth_motion_naming(full, starts, ak, k, sections, several=True, twin=twin, kind=request_kind(relief))
            if r:
                break
        need_kind = None if r else request_kind(relief)
        if not need_kind:
            return r
        # No motion names the property ("Motion: Ms. A made a motion to approve the variance"): read
        # the property's part of the minutes, taking only a motion about this kind of request.
    else:
        need_kind = None
    if address and not keys[:-1] and not need_kind:
        # Keyed by address only: a deciding motion that names the property is the best evidence
        # (deliberations can run far past where the case was opened).
        for ak in dict.fromkeys([_address_key(address), _address_key(address, loose=True)]):
            r = _nth_motion_naming(full, starts, ak, 1, sections, relief=relief)
            if r:
                return r
    if address and _address_key(address, loose=True) not in keys:
        keys.append(_address_key(address, loose=True))  # "390 Wallace Rd" on the agenda, "Road" in minutes
    several_mode = bool(need_kind)  # one of several requests at one property
    text_key = None
    # Also when the minutes never name the address the agenda gives ("435 Donald St." on the agenda,
    # "425 Donald St." throughout the minutes).
    if relief and (keys in ([], [k for k in keys if permit]) or (address and not any(re.search(k, full, re.I) for k in keys))):
        # No case number or house number ("City of Sample (Owner) 'L' Sample Brook Road, ..."): the
        # opening words of the request as the agenda printed them, which decision sheets reprint.
        # The longest opening (10 to 40 words) the minutes reprint, so requests of one applicant
        # that start alike are told apart.
        words = re.sub(r"^\s*(?:[A-Z]|\d{1,2})[.)]\s+", "", relief).split()[:40]
        pat = lambda n: r"(?<!\w)" + r"\s+".join(re.escape(w) for w in words[:n])
        if len(" ".join(words[:10])) >= 40 and re.search(pat(10), full, re.I):
            n = 10
            while n < len(words) and re.search(pat(n + 1), full, re.I):
                n += 1
            heads = [h for h in re.finditer(pat(n), full, re.I)
                     if re.search(r"(?:^|\n)[ \t]*(?:Item\s+)?(?:[A-Z]|[IVX]+|\d{1,2})[.):][ \t]*$", full[max(0, h.start() - 14): h.start()])]
            if len(heads) <= 1:  # two item headings start alike: which is this request is unknown
                text_key = pat(n)
                keys.append(text_key)
                need_kind = need_kind or request_kind(relief)
    other_keys = [k for k in (
        (_number_key(o) if re.search(r"\d-\d", o) and not o.startswith("item ") else
         (None if o.startswith("item ") else _address_key(o, loose=True)))
        for o in others if o and o not in (case_no, address)) if k]
    how_of = lambda key: "text" if key == text_key else (
        "named" if key == keys[0] and (permit or not case_no.startswith("item ")) else "address")
    for key in keys:
        hits = list(re.finditer(key, full, re.I))
        heads, tail_heads = [], False
        if need_kind:
            # Several requests of one kind for the property: the twin-th item heading that names it
            # ("B. 58 Sample Court – Request for rehearing"), up to the next such heading.
            heads = [h for h in hits if re.search(r"(?:^|\n)[ \t]*(?:[A-Z]|[IVX]+|\d{1,2})[.)][ \t]+$",
                                                  full[max(0, h.start() - 12): h.start()])]
            tail_heads = bool(twin and not heads)
            if tail_heads:
                # Or the headings end with the address ("4. Ann Roe (Applicant) - Request for a
                # variance ... at 60 Sample Road"): the address inside each such heading, once.
                seen = set()
                for h in hits:
                    hd = list(re.finditer(r"(?:^|\n)[ \t]*\d{1,2}[.)][ \t]+[A-Z](?:[^\n]|\n(?![ \t]*\d{1,2}[.)][ \t])){0,160}?"
                                          r"\s[–—-]\s+(?:Request|Appeal|Application)", full[max(0, h.start() - 400): h.start()]))
                    if not hd:
                        continue
                    hs = max(0, h.start() - 400) + hd[-1].start()
                    if hs not in seen and request_kind(full[hs: h.start()]) == need_kind \
                            and not re.search(r"\n[ \t]*\d{1,2}[.)][ \t]", full[hs + 2: h.start()]):
                        seen.add(hs)
                        heads.append(h)
            if twin:
                hits = heads[twin: twin + 1]
        for i, m in enumerate(hits):
            if re.match(r",?\s*(?:\w+\s+){0,2}?(?:stated|said|asked|spoke|commented|added|noted)\b", full[m.end(): m.end() + 40]):
                continue  # "Jane Doe, 12 Main Street, stated ..." names a speaker, not the case
            if i < len(hits) - 1 and _in_speech(full, m.start()):
                continue  # talk during another hearing ("he said ... the request for 205 Shore Drive")
            # The case named inside a motion ("Motion by A to continue the application for B ... at 175
            # Sample Rd. to June 4"): its part starts with that motion.
            ms = m.start()
            for x in (y for rx in (_VOTED_RE, MOTION_RE) for y in rx.finditer(full[max(0, ms - 600): ms + 1500])):
                if x.start() + max(0, ms - 600) < ms < x.end() + max(0, ms - 600) and not _PROCEDURAL_RE.search(x.group(0)[:200]):
                    ms = x.start() + max(0, m.start() - 600)
                    break
            # The case's part of the document: up to the next letter, item or case number.
            tail = full[m.end(): m.end() + 90000]  # long deliberations: run to the next case's heading
            # The item's own number at the end of its text ("... at 636 Sample Avenue whereas relief is
            # needed ... (LU-31-27) - REQUEST TO WITHDRAW") is not the next case's.
            own_no = re.match(r"(?:(?!\n\s*(?:[A-Z]|\d{1,2})\.\s)[\s\S]){0,1500}?\(\s*[A-Z]{2,4}-\d{2}-\d{1,4}\s*\)", tail) \
                if case_no.startswith("item ") else None
            if own_no:
                tail = " " * own_no.end() + tail[own_no.end():]
            ends = [x.start() for x in [re.search(r"\n\s*RE:|\(\s*[A-Z]{2,4}-\d{2}-\d{1,4}\s*\)|\n\s*(?:[A-Z]|\d{1,2})[.)]\s+"
                                                  r"(?:The\s+)?(?:request|petition)|\n\s*\d{1,2}\.\s+[A-Z][^\n]{0,120}?\s[–—-]\s+"
                                                  r"(?:Request|Appeal|Application|Motion\s+for|Rehearing)|\bPetition\s+#\s*R?\d|"
                                                  # Nashua: "2. City of Sample, Sample Door Corp. (Owners) ..."
                                                  r"\n\s*\d{1,2}\.\s+[A-Z][^()]{0,240}?\((?:Owners?|Applicants?)\)|"
                                                  r"\n\s*(?:Case|Applicant|Property)\s*:", tail)] if x]
            for o in others:
                if o and o not in (case_no, address):
                    ok = _number_key(o) if re.search(r"\d-\d", o) and not o.startswith("item ") else (
                        None if o.startswith("item ") else _address_key(o, loose=True))
                    for om in (re.finditer(ok, tail, re.I) if ok else ()):
                        # "He said the agenda repeats the request for 205 Shore Drive" is talk, not
                        # the next case's heading.
                        if _in_speech(tail, om.start()):
                            continue
                        ends.append(om.start())
                        break
            # Without an end marker: long enough for a case's own deliberations (Bedford's run to
            # 16,000 characters from the address to the motion); headings of the next case end it sooner.
            ends += [h.start() - m.end() for h in heads if h.start() > m.end()]
            seg = full[ms: m.end() + (min(ends) if ends else 45000)]
            # The earliest motion or "Board voted to ..." that decides something; votes on the
            # minutes or on running the meeting don't count.
            # A motion that starts in the case's part is read to its end, even past the cut
            # (a long motion with findings and conditions before its vote).
            ext = full[ms: ms + len(seg) + 4000]
            cands = [x for rx in (_VOTED_RE, MOTION_RE) for x in rx.finditer(ext) if x.start() < len(seg)
                     if not _PROCEDURAL_RE.search(x.group(0)[:200])
                     and not _unfilled_form(x.group(0))]
            # A motion that names another case of the night and not this one decides that case.
            if other_keys:
                cands = [x for x in cands if re.search(key, x.group(0)[:400], re.I)
                         or not any(re.search(ok, x.group(0)[:400], re.I) for ok in other_keys)]
            if not cands:
                # A motion with no vote written after it ("it was moved by A, seconded by B to deny
                # the appeal for the reasons in the written decision."): its sentence, if it decides.
                cands = [x for x in _LOOSE_MOTION_RE.finditer(seg)
                         if not _PROCEDURAL_RE.search(x.group(0)[:200]) and _classify(x.group(0))
                         and not _unfilled_form(x.group(0))]
            if need_kind:
                # Only a motion about this kind of request that, if it cites sections, cites this
                # request's own ("grant the variance from Section 275-27.A" is not the 275-28.A request).
                want = {_sec_norm(x) for x in (sections or "").split(",") if _sec_norm(x)}
                cands = [x for x in cands if request_kind(x.group(0)) == need_kind or (
                    (key == text_key or re.search(key, x.group(0)[:400], re.I)) and request_kind(x.group(0)) is None)]
                cited = lambda w: [x for x in cands if not w or not _section_set(x.group(0))
                                   or all(any(_sec_match(a, c) for c in _section_set(x.group(0))) for a in w)]
                # Failing that, the same section under a mistyped chapter ("271-22A" on the agenda,
                # "275-22A" in the motion): the part after the chapter's hyphen.
                tails = {_sec_norm(x.split("-", 1)[1]) for x in (sections or "").split(",")
                         if "-" in x and _sec_norm(x.split("-", 1)[1])}
                cands = cited(want) or ([x for x in cands if _section_set(x.group(0)) and all(any(
                    re.fullmatch(r"\d{2,4}" + re.escape(t) + r"[a-z0-9]*", c) for c in _section_set(x.group(0)))
                    for t in tails)] if tails and key == text_key else [])
            mv = min(cands, key=lambda x: x.start()) if cands else None
            if mv and tail_heads and not _joint_motion(_classify(mv.group(0)), mv.group(0)):
                continue  # headings listed together, then one hearing: motions are matched by their figures
            # Withdrawn only when no motion decided the case and the application itself was
            # withdrawn (not an abutter's letter, nor one of two requests).
            several_req = need_kind and key != text_key  # one of several requests at the property
            # Its own item heading, up to the next one: what is said there is about this request
            # ("4. 21 Sample Street ... Chairman stated Application #4 has been withdrawn.").
            own = any(h.start() == ms for h in heads) and any(h.start() > m.end() for h in heads)
            if not own and need_kind and ms == m.start():
                # Or the address ends an item heading for this kind of request ("3. Ann Roe – Request
                # for a variance from Section 275-22.A ... at 96 Sample Rd."), up to the next heading.
                hd = list(re.finditer(r"(?:^|\n)[ \t]*\d{1,2}[.)][ \t]+[A-Z](?:[^\n]|\n(?![ \t]*\d{1,2}[.)][ \t])){0,160}?\s[–—-]\s+"
                                      r"(?:Request|Appeal|Application)",
                                      full[max(0, ms - 400): ms]))
                ht = full[max(0, ms - 400) + hd[-1].start(): ms] if hd else ""
                hw = {_sec_norm(x) for x in (sections or "").split(",") if _sec_norm(x)}
                # ... and it cites this request's sections, if it cites any ("275-23.A" is not the
                # 275-22.A request at the same address).
                own = bool(hd) and request_kind(ht) == need_kind and (
                    not hw or not _section_set(ht) or all(any(_sec_match(a, c) for c in _section_set(ht)) for a in hw))
            wd = None if mv or (several_req and not own) else re.search(
                r"\b(?:application|request|petition|appeal|case|item|matter)\s+(?:#?\w+\s+){0,3}?(?:has\s+been|was|is|"
                r"being)\s+withdrawn|\(\s*(?:application|request|petition|appeal)\s+withdrawn\s+by\s+(?:the\s+)?applicants?\s*\)|\bapplicants?\s+(?:has\s+|have\s+)?(?:withdrew|withdrawn|requested\s+to\s+withdraw)"
                r"\s+(?:the|this|their|his|her|its)\s+(?:(?:variance|special\s+exception|equitable\s+waiver)\s+)?(?:application|request|petition|appeal)s?\b(?!\s+and\s+proceed)|"
                # "Mr. Wichert stated we withdraw this request for a variance."
                r"\b(?:stated|said|indicated|announced)\s+(?:that\s+)?(?:for\s+the\s+record,?\s+)?(?:we|they|I|the\s+applicants?)\s+(?:would\s+like\s+to\s+|"
                r"wish\s+to\s+|will\s+|hereby\s+)?withdraw\s+(?:this|the|our|their|its)\s+(?:application|request|petition|"
                r"appeal)\b(?!\s+and\s+proceed)", seg, re.I)
            if wd:
                page = starts[0][1]
                for off, no in starts:
                    if off <= ms + wd.start():
                        page = no
                # The sentence's start (not a page header; "Mr. Oak stated ..." is one sentence).
                s0 = max([x.end() for x in re.finditer(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bAtty)\.|[?!]|\n",
                                                       seg[:wd.start()])] or [0])
                return {"decision": "withdrawn", "vote": None,
                        "quote": " ".join(wd.group(0).split()) if wd.group(0).startswith("(") else re.split(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bAtty)\.\s",
                                          " ".join(seg[s0: wd.end() + 80].split()))[0][:300], "page": page,
                        "how": how_of(key),
                        "confidence": "low"}
            if not mv and several_req:
                # "Applications #4, #5 and #6 listed above are tabled to the April 18, 2031 meeting":
                # one announcement for several requests.
                pl = re.search(r"\b(?:Applications|Items|Requests|Petitions)\b[^.]{0,80}?\bare\s+(?:tabled|continued|postponed)\s+"
                               r"(?:to|until)\s+[^.]{3,160}\.", seg)
                if pl:
                    page = starts[0][1]
                    for off, no in starts:
                        if off <= ms + pl.start():
                            page = no
                    return {"decision": "continued", "vote": None, "quote": " ".join(pl.group(0).split()),
                            "page": page, "how": how_of(key), "confidence": "low"}
            if not mv and (not several_req or own):  # one of several requests: under its own heading
                pm_re = re.compile(r"(?:has\s+been|was|is|are)(?:\s+being)?\s+(?:postponed|continued|tabled?)\s+(?:to|until)[^.]{0,160}\.|"
                               r"\b(?:has\s+been|was)\s+re-?(?:noticed|advertised)\s+(?:to|for)\s+the\s+[^.]{3,40}?\bmeeting\b|"
                               # "this item will be continued to the June 16, 2031 meeting"; "requested that their
                               # application be tabled until ..."; "tabled at the applicant's request";
                               # "(Postponed per applicant request to the March 18, 2031 ZBA meeting.)"
                               r"\b(?:will\s+be|would\s+be\s+considered)\s+(?:continued|tabled|postponed)\s+(?:to|until)\s+[^.]{3,160}\.|"
                               # "Chairman Oak officially tabled the variance to the October 15, 2031 meeting"
                               r"\b(?:Chair(?:man|woman|person)?|Board)\b[^.]{0,40}?\b(?:tabled|continued|postponed)\s+(?:the\s+)?"
                               r"(?:variance|application|request|case|hearing|matter|item|special\s+exception|appeal)s?\s+"
                               r"(?:to|until)\s+[^.]{3,160}\.|"
                               # "Ann and Ben Roe had requested to table, so their application will not be heard"
                               r"\b(?:has|have|had)\s+requested\s+to\s+(?:table|continue|postpone)\b[^.]{0,160}\.|"
                               # "Applicant has requested continuance until June 18, 2031."
                               r"\b(?:has|have|had)\s+requested\s+(?:a\s+)?(?:continuance|postponement)\s+(?:to|until)\s+[^.]{3,160}\.|"
                               # "we will table this agenda item until next month's meeting, the date being ..."
                               r"\b(?:we|the\s+Board)\s+will\s+(?:table|continue|postpone)\s+(?:this|the)\s+(?:agenda\s+)?"
                               r"(?:item|application|case|hearing|matter|request)s?\s+(?:to|until)\s+[^.]{3,160}\.|"
                               r"\brequested\s+that\s+(?:their|the|his|her|its)\s+(?:application|request|item|case)\s+be\s+"
                               r"(?:tabled|continued|postponed)\s+(?:to|until)\s+[^.]{3,80}\.|"
                               # "they will ask that this be continued so that they may come back"
                               r"\b(?:will\s+|would\s+)?ask(?:ed)?\s+that\s+(?:this|it|the\s+(?:application|request|item|case|"
                               r"hearing))\s+be\s+(?:continued|tabled|postponed)\b[^.]{0,160}\.|"
                               r"\b(?:has\s+been\s+)?tabled\s+(?:this\s+evening\s+)?at\s+the\s+(?:request\s+of\s+the\s+applicant|"
                               r"applicant[’']?s\s+request)|"
                               r"\bpostponed\s+per\s+(?:the\s+)?applicant(?:[’']s)?\s+request\s+(?:to|until)\s+[^.)]{3,60}|"
                               # Decision sheets: "[POSTPONED INDEFINITELY]" under the item; "has been
                               # indefinitely postponed".
                               r"(?<=\[)(?:POSTPONED|CONTINUED|TABLED)\b(?!\s+from\b)[^\]\n]{0,60}(?=\])|"
                               r"\b(?:has\s+been|was)\s+indefinitely\s+(?:postponed|tabled|continued)\b|"
                               r"\bBoard\s+agreed\s+to\s+(?:table|continue|postpone)\b[^.]{0,160}\.|"
                               r"\bpostponed\s+(?:by|at)\s+(?:the\s+)?applicant(?:[’']s)?\s+request\s+(?:to|until)\s+[^.\]]{3,60}|"
                               r"\bBoard\s+(?:continued|postponed|tabled)\s+(?:the\s+)?(?:hearing|case|application|request|"
                               r"matter)s?\b[^.]{0,80}?\b(?:to|until)\b[^.]{0,80}?(?:\b[ap]\.m\.|\.)", re.I)
                pms = list(pm_re.finditer(seg))
                # The first, unless one soon after names the date ("will be postponed until the next
                # meeting. PUBLIC NOTICE: ... is postponed until the May 20th ... meeting").
                pm = next((x for x in pms if x.start() - pms[0].start() < 400 and re.search(
                    r"\d|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b", x.group(0))), pms[0] if pms else None)
                if pm:
                    page = starts[0][1]
                    for off, no in starts:
                        if off <= ms + pm.start():
                            page = no
                    return {"decision": "continued", "vote": None,
                            "quote": " ".join(_sentence_of(full, ms + pm.start(), pm.group(0)).split())[:400],
                            "page": page, "how": how_of(key),
                            "confidence": "low"}
            if not mv:
                continue
            word = mv.group(1).lower() if mv.re is _VOTED_RE else None
            # Decision sheets put the outcome first: "MOTION TO: Deny  MOTION BY: X  SECONDED BY: Y
            # 1. The Board found ...". Quote and classify from that line, not from the findings.
            lead = _LEAD_RE.search(ext[max(0, mv.start() - 80): mv.start()]) if mv.re is not _VOTED_RE else None
            quote = (lead.group(0) + " " if lead else "") + mv.group(0)
            if not lead:
                quote = _from_sentence_start(full, ms + mv.start(), quote)
            decision = ({"grant": "granted", "approve": "granted", "deny": "denied", "postpone": "continued",
                         "continue": "continued", "table": "continued", "recommend approval": "recommended approval",
                         "recommend denial": "recommended denial"}.get(" ".join(word.split()) if word else None)
                        or ("withdrawn" if word and "withdraw" in word else None)
                        or (_classify("motion to " + lead.group(1).split()[0].strip(",.;:") + (" motion failed" if re.search(
                            r"motion\s+fail", mv.group(0), re.I) else "")) if lead else None)
                        or _classify(mv.group(0)))
            if not decision:
                continue
            if decision == "granted" and _GRANT_CONTINUANCE.search(mv.group(0)[:300]):
                decision = "continued"
            if decision == "granted" and word and _classify(mv.group(0)) == "withdrawn":
                decision = "withdrawn"  # "Board voted to approve the applicants' request to withdraw."
            if decision in ("granted", "denied") and re.search(
                    r"\b(?:deny|grant|approve)\s+the\s+motion\b(?!\s+(?:to|for)\b)", mv.group(0)[:300], re.I) \
                    and re.search(r"(?:motion|request)\s+for\s+(?:a\s+)?rehearing",
                                  full[max(0, ms - 400): ms + mv.start()], re.I):
                decision = "rehearing " + decision  # "discussed a motion for rehearing ... a motion to deny the motion"
            # The vote may follow a long discussion of the motion: read up to the next motion or item
            # (at most 4,000 characters), never into it.
            nxt = re.search(r"\b(?:moved|moves)\s+(?:to|that)\b|\bMOTION\s*(?:by\b|:)|\bmotion\s+was\s+made\b|\bmade\s+a\s+motion\b|\bmotioned\s+(?:to|for)\b|\n\s*[A-Z]\.\s+(?:The\s+)?request\b",
                            ext[mv.end(): mv.start() + 4000], re.I)
            after = ext[mv.start(): max(mv.start() + 1500, mv.end() + 300, mv.end() + nxt.start() if nxt else mv.start() + 4000)]
            if nxt:
                after = after[: max(mv.end() - mv.start() + nxt.start(), mv.end() - mv.start() + 1)]
            vm = _VOTE_OF_RE.search(after)
            rc = None if vm else (roll_call(mv.group(0)) or _colon_vote(ext[mv.start(): mv.end() + 200]))
            # Up to the next motion ("... Motion carried, with Ms. Oak and Mr. Elm voting in opposition.
            # MOTION by Ms. Oak to move out of deliberations ... Vote taken – all in favor").
            vw = after[: mv.end() - mv.start() + 200]
            nxm = re.compile(r"\bMOTION\b|\bMotion\s+(?:by|made|was\s+made)\b|\bmotion\s+was\s+made\b|\bmade\s+a\s+motion\b").search(vw, mv.end() - mv.start())
            vw = vw[: nxm.start()] if nxm else vw
            unanimous = not vm and not _DISSENT_RE.search(vw) and re.search(r"passed\s+unanimously|unanimous(?:ly)?\s+(?:vote|in\s+favor)|"
                                             r"vote\s+(?:was\s+)?taken\s*[-–—:,]?\s*all\s+in\s+favou?r|motion\s+passed\s+with\s+all\s+in\s+favou?r|voted\s+in\s+favou?r\s*:\s*all\b|\ball\s+(?:members\s+)?voted\s+in\s+favou?r|"
                                             r"all\s+(?:\w+\s+){0,4}members\s+voting\s+in\s+(?:the\s+affirmative|favou?r)",
                                             vw, re.I)
            page = starts[0][1]
            for off, no in starts:
                if off <= ms + mv.start():
                    page = no
            # A later motion here with another outcome ("deny ... 31.4 feet", then "approve ... 43
            # feet"): reported beside the first, never instead of it.
            also = None
            for x in sorted(cands, key=lambda x: x.start()):
                if x.start() <= mv.start() or x.start() < mv.end():
                    continue
                d2 = ({"grant": "granted", "approve": "granted", "deny": "denied"}.get(
                    " ".join(x.group(1).lower().split())) if x.re is _VOTED_RE else _classify(x.group(0)))
                if d2 in ("granted", "denied") and decision in ("granted", "denied") and d2 != decision:
                    pg2 = page
                    for off, no in starts:
                        if off <= ms + x.start():
                            pg2 = no
                    also = {"decision": d2, "quote": " ".join(x.group(0).split())[:300], "page": pg2}
                    break
            return {"decision": decision, **({"also": also} if also else {}),
                    "vote": f"{vm.group(1)}-{vm.group(2)}" if vm else (f"{rc[0]}-{rc[1]}" if rc else (
                        "unanimous" if unanimous else None)),
                    "quote": " ".join(quote.split())[:400], "page": page,
                    "how": how_of(key),
                    "confidence": "pattern" if vm or rc else "low"}
    r = (_by_notice(full, starts, keys, how_of) or _by_list_announcement(full, starts, keys[:1], how_of) or _by_item_number(full, starts, address, relief)
         or _by_applicant(full, starts, relief, sections, twin)
         or (None if address else _by_place(full, starts, relief, sections, twin)))
    if not r and not keys and night_sections is not None:
        r = _by_sections(full, starts, relief, sections, night_sections)
    # One of several requests at the property: only an announcement about the whole application.
    r = r if r and (not several_mode or r["decision"] in ("continued", "withdrawn")) else None
    if not r and twin:
        # Item headings listed together, then one hearing: a motion continuing or withdrawing all
        # of them ("continue the four variance requests until ...") decides each.
        r0 = parse_decision_for(case_no, address, pages, others, sections, 0, relief, night_sections)
        if r0 and _joint_motion(r0["decision"], r0["quote"]):
            return r0
    return r


# Each section with its own "Section": "Section 275-21 B(2)(a)(1)", "Section 275-21-A", "Section 275-27A."
_OWN_SECTION_RE = re.compile(r"(?:\bsections?|\bsec\.?|§+)\s*(\d+[\-.]\s?\d+(?:[ \t.\-]?(?-i:[A-Z])(?![A-Za-z]))?"
                             r"(?:\s*\([A-Za-z0-9]+\))*)", re.I)
_FINAL = ("granted", "denied", "granted in part", "continued", "withdrawn", "dismissed", "rehearing granted",
          "rehearing denied")


def _by_sections(full, starts, relief, sections, night_sections):
    """A request with neither case number nor address ("Sample Spa, LLC - Request for a variance from
    Section 275-21 F(2)(a) ..."): the deciding motions that cite all of its sections and only sections of
    it, when no other request that night cites any of them. Motions that disagree decide nothing,
    except a failed motion followed by one that carried."""
    want = {_sec_norm(x) for x in (sections or "").split(",") if _sec_norm(x)}
    if not want or not relief:
        return None
    theirs = {_sec_norm(x) for o in night_sections for x in (o or "").split(",") if _sec_norm(x)}
    if any(_sec_match(w, t) for w in want for t in theirs):
        return None
    kind = request_kind(relief)
    # The same section down to its letter ("275-21 F(2)(a)" is not "275-21 B(2)(a)(1)").
    base = lambda x: re.match(r"\d+[a-z]?", x).group(0)
    same = lambda w, c: base(w) == base(c) and _sec_match(w, c)
    found = []
    for rx in (_VOTED_RE, MOTION_RE):
        for x in rx.finditer(full):
            t = x.group(0)
            if _PROCEDURAL_RE.search(t[:200]) or _unfilled_form(t):
                continue
            head = _CLAUSE_END.split(t, maxsplit=1)[0]
            cited = {_sec_norm(m.group(1)) for m in _OWN_SECTION_RE.finditer(head[:600])}
            if not cited or not all(any(same(w, c) for c in cited) for w in want) \
                    or not all(any(same(w, c) for w in want) for c in cited):
                continue
            if kind and request_kind(head) not in (None, kind):
                continue
            d = _classify(t)
            if d:
                found.append((x.start(), d, t))
    if not found:
        return None
    found = sorted(dict((f[0], f) for f in found).values())
    final = [f for f in found if f[1] in _FINAL]
    if len({d for _, d, _ in final}) != 1:
        return None  # motions that disagree, or only failed ones
    pos, d, t = final[-1]
    vm = _VOTE_OF_RE.search(full[pos: pos + len(t) + 300])
    rc = None if vm else (roll_call(t) or _colon_vote(full[pos: pos + len(t) + 300]))
    unanimous = not vm and not _DISSENT_RE.search(t) and re.search(r"unanimous|all\s+in\s+favou?r", t, re.I)
    if re.match(r"(?:moves|moved|seconded)\b", t):
        # "MOTION: Mr. Oak moves that ...": from the sentence's start.
        back = full[max(0, pos - 160): pos]
        ends = [m.end() for m in re.finditer(r"(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bAtty)(?<![\s(][A-Z])(?<!^[A-Z])\.\s+|[:;]\s+|\n\s*\n|\n(?=[A-Z])", back)]
        if ends and len(back) - ends[-1] < 140:
            t = back[ends[-1]:] + t
    page = starts[0][1]
    for off, no in starts:
        if off <= pos:
            page = no
    return {"decision": d, "vote": f"{vm.group(1)}-{vm.group(2)}" if vm else (f"{rc[0]}-{rc[1]}" if rc else (
                "unanimous" if unanimous else None)),
            "quote": " ".join(t.split())[:400], "page": page, "how": "sections", "confidence": "low"}


_APPLICANT_RE = re.compile(r"^\s*(?:\d{1,2}[.)]\s+)?([A-Z0-9][^\n]{3,160}?)(?:\s*\((?:Owner|Applicant)s?\))?\s*(?:,\s*)?"
                           r"(?:\bfor\s+(?:the\s+)?property|[–—-]\s*Requests?\b|\brequests?\b|\bon\s+behalf\s+of\b)")
_GENERIC_APPLICANT = re.compile(r"^(?:the|town|city|request|application|petition|appeal|case|item)\b", re.I)


def applicant_of(relief):
    """'Barbara P. Lavoie' from 'Barbara P. Lavoie for property owned and located at ...'; None when
    the request does not open with a name."""
    m = _APPLICANT_RE.match(relief or "")
    name = m and m.group(1).strip(" ,–—-")
    if not name or _GENERIC_APPLICANT.match(name) or len(name.split()) < 2:
        return None
    if name[0].isdigit():
        # "90 Sample River Road, LLC" is a company named for its address, not an address: kept with
        # its LLC/Inc so that it never matches the bare address.
        ent = re.match(r"(.{3,60}?[\s,]+(?:LLC|L\.L\.C\.|Inc\.?|Corp\.?|Corporation|L\.?P\.?|Trust))\b", name)
        return ent.group(1) if ent else None
    return name


def _by_item_number(full, starts, address, relief):
    """An announcement by item number ("Chairman Oak stated Applications #1 and #2 have been postponed
    to the March 21, 2031 meeting"): the number of the request's own item heading, the one naming the
    property that repeats the request's wording best."""
    if not (address and relief):
        return None
    key = _address_key(address, loose=True)
    heads = list(re.finditer(r"(?:^|\n)[ \t]*(\d{1,2})[.)][ \t]+(?=[A-Z0-9])", full))  # "4. 4NH Homes, LLC"
    # Both up to the address: lot numbers after it, and the item's own number, say nothing.
    rm = ([None] + list(re.finditer(key, relief, re.I)))[-1]
    rel = relief[: rm.end()] if rm else relief
    mine = []
    for i, h in enumerate(heads):
        ht = full[h.end(): min(heads[i + 1].start() if i + 1 < len(heads) else len(full), h.start() + 700)]
        # The last mention: "Sample Lane, LLC and 206 NH Route 101, LLC - Request ... at 206 NH Route 101"
        am = ([None] + list(re.finditer(key, ht, re.I)))[-1]
        if am and request_kind(ht[: am.end()]):
            mine.append((_likeness(rel, ht[: am.end()]), int(h.group(1))))
    if not mine:
        return None
    best = max(x[0] for x in mine)
    nos = {n for lk, n in mine if lk == best}
    if len(nos) != 1:
        return None
    no = nos.pop()
    for m in re.finditer(r"\b(?:Applications?|Items?|Petitions?|Agenda\s+items?|(?:Item\s+)?Numbers?)\s+((?:No\.\s*|#\s*)?\d{1,2}(?:\s*(?:,|and|&)\s*"
                         r"(?:#\s*)?\d{1,2})*)\s+(?:listed\s+above\s+)?(?:has|have|had|was|were|is|are|will\s+be)\s+"
                         r"(?:been\s+)?(postponed|continued|tabled|withdrawn|heard\s+(?:at|on)\s+the\s+(?=[^.]{0,40}\d))"
                         r"[^.]{0,160}", full, re.I):
        if no not in {int(x) for x in re.findall(r"\d{1,2}", m.group(1))}:
            continue
        page = starts[0][1]
        for off, pg in starts:
            if off <= m.start():
                page = pg
        return {"decision": "withdrawn" if m.group(2).lower() == "withdrawn" else "continued", "vote": None,
                "quote": " ".join(_sentence_of(full, m.start(), full[m.start(): m.end() + 1], always=True).split())[:300],
                "page": page, "how": "item", "confidence": "low"}
    return None


_NOTICE_RE = re.compile(r"\bfollowing\s+(?:applications?|requests?|items?|petitions?|cases?)\s+(?:has|have|is|are|was|were)\s+"
                        r"(?:been\s+)?(postponed|continued|tabled|withdrawn)\b[^:\n]{0,40}(?:\n[^:\n]{0,80})?:", re.I)


def _by_list_announcement(full, starts, keys, how_of=lambda k: "address"):
    """"B. Oak announced Case Nos. 06-18-2031-6 and 06-18-2031-7 are continued to the August 20,
    2031, meeting": one announcement naming several case numbers."""
    item = r"(?:Case\s+(?:Nos?\.?|#)\s*)?[\w./-]+"
    for key in keys:
        # A list of case numbers, so not "the case at 12 Sample Road will be postponed" (that one
        # goes to the paths that check it is this request's).
        sep = r"\s*(?:,|and|&)\s*"
        rx = (r"\bCase\s+Nos\.?\s*(?:(?:" + item + sep + r"){1,4}" + key + r"(?:" + sep + item + r"){0,4}|" + key + r"(?:"
              + sep + item + r"){1,4})\s+(?:are|were|have\s+been|will\s+be)\s+(continued|postponed|tabled|withdrawn)\b"
              r"[^.]{0,160}\.")
        m = re.search(rx, full, re.I)
        if m:
            page = starts[0][1]
            for off, no in starts:
                if off <= m.start():
                    page = no
            return {"decision": "withdrawn" if m.group(1).lower() == "withdrawn" else "continued", "vote": None,
                    "quote": " ".join(_sentence_of(full, m.start(), m.group(0), always=True).split())[:400],
                    "page": page, "how": how_of(key), "confidence": "low"}
    return None


def _by_notice(full, starts, keys, how_of=lambda k: "address"):
    """"PUBLIC NOTICE: The following application has been postponed to the next Zoning Board
    meeting, August 18th, 2031:\n1. Ann Roe - Request for a variance ... at 12 Sample Road": the
    request listed under a notice, with no motion between them."""
    for key in keys:
        for m in re.finditer(key, full, re.I):
            before = full[max(0, m.start() - 2500): m.start()]
            n = None
            for n in _NOTICE_RE.finditer(before):
                pass
            if not n or re.search(r"\bMOTION\b|\bmoved\b|\bmoves\b|\bvote", before[n.end():], re.I):
                continue
            pos = m.start() - len(before) + n.start()
            page = starts[0][1]
            for off, no in starts:
                if off <= pos:
                    page = no
            word = n.group(1).lower()
            return {"decision": "withdrawn" if word == "withdrawn" else "continued", "vote": None,
                    "quote": " ".join(_sentence_of(full, pos, full[pos: pos + n.end() - n.start()], always=True).split())[:400],
                    "page": page, "how": how_of(key), "confidence": "low"}
    return None


def _by_place(full, starts, relief, sections=None, twin=0):
    """A request at a street without a house number ("... at NH Route 101, Lots 28-21 & 28-20"):
    the one motion naming that street and lot that fits the request's sections and kind."""
    m = re.search(r"\bat\s+((?:(?:US|NH|N\.H\.|State)\s+)?(?:Route|Rte\.?)\s+\w+|(?:[A-Z][\w.'’-]*\s+){1,3}?"
                  + _SUFFIX + r"\b\.?),?\s+(?:Tax\s+Map\s+|Map\s+)?Lots?\s+(\d+[-/]\d+(?:[-/]\d+)?)", relief or "")
    if not m:
        return None
    key = (r"(?<![\w-])" + r"\s+".join(r"(?:Route|Rte\.?)" if re.fullmatch(r"(?i)route|rte\.?", w) else re.escape(w)
                                       for w in m.group(1).rstrip(".").split())
           + r"\.?,?\s+(?:Tax\s+Map\s+|Map\s+)?Lots?\s+" + re.escape(m.group(2)) + r"(?![\w-])")
    kind = request_kind(relief)
    r = _nth_motion_naming(full, starts, key, 1, sections, several=True, twin=twin, kind=kind)
    if r and not _nth_motion_naming(full, starts, key, 2, sections, several=True, twin=twin + 1, kind=kind):
        r["how"] = "place"
        return r
    return None


def _by_applicant(full, starts, relief, sections=None, twin=0):
    """Last resort: a motion or announcement that names the applicant ("Motion to continue the
    applications for Barbara P. Lavoie and Flippin Bergers, LLC"; "the application for Janet V.
    Lombardo Revocable Trust had been withdrawn")."""
    # Without role labels ("Hess Sample Corporation (Applicant), Two Sample Road, LLC (Owner)").
    name = re.sub(r"\s*\([^)]{0,40}\)", "", applicant_of(relief) or "").strip()
    if not name:
        return None
    # The first three words: "Janet V. Lombardo Revocable Trust of 2007" is "Janet V. Lombardo
    # Revocable Trust" in the minutes.
    head = name.split(",")[0].split()
    if not name[0].isdigit() and len(head) >= 2 and len(" ".join(head)) >= 8:
        name = " ".join(head)  # "Hess Sample Corporation, Two Sample Road, LLC": the applicant before the owner
    words = [w.strip(",.") for w in name.split() if w.strip(",.")][: 8 if name[0].isdigit() else 3]
    if len(" ".join(words)) < 8:
        return None
    key = r"(?<![\w])" + r"[\s,.]*".join(r"(?:&|and)" if w.lower() in ("&", "and") else re.escape(w)
                                          for w in words) + r"(?![\w])"  # "Ann & Ben Roe" is "Ann and Ben Roe"
    # Motions naming the applicant must fit the request's sections and kind, as for several
    # requests at one property. A grant or denial by name only when one motion fits (an applicant
    # with two requests that night is otherwise ambiguous); a joint continuance or withdrawal is not.
    kind = request_kind(relief)
    r = _nth_motion_naming(full, starts, key, 1, sections, several=True, twin=twin, kind=kind)
    if r and (r["decision"] in ("continued", "withdrawn")
              or not _nth_motion_naming(full, starts, key, 2, sections, several=True, twin=twin + 1, kind=kind)):
        r["how"] = "applicant"
        return r
    for m in re.finditer(key, full, re.I):
        s0 = max(full.rfind(". ", 0, m.start()), full.rfind("\n", 0, m.start())) + 1
        end = full.find(".", m.end())
        sent = full[s0: end + 1 if end > 0 else m.end() + 200]
        w = re.search(r"\b(?:has|had|have)\s+been\s+withdrawn|\bwithdrew\b|\bwithdrawn\s+by\b", sent, re.I)
        # "Item 6 and Item 7. 209 Sample Route, LLC – have been postponed to the July 16 meeting";
        # "items 4 and 5, Ann Roe, will be postponed until the next meeting".
        p = None if w else re.search(r"\b(?:has|had|have)\s+been\s+(?:postponed|continued|tabled)\b|\bwill\s+be\s+"
                                     r"(?:postponed|continued|tabled)\b|\b(?:was|were)\s+postponed\b|"
                                     r"\b(?:is|are)\s+(?:postponed|continued|tabled)\s+(?:to|until)\b", sent, re.I)
        if not (w or p) and re.search(r"\brequest(?:ed|s)?\s+(?:a\s+)?(?:continuance|postponement)\b|\brequest(?:ed|s)?\s+to\s+"
                                      r"(?:be\s+)?(?:continue|postpone)", sent, re.I):
            # "the applications for Ann Roe ... requested a continuance to the July 9 meeting. Motion by
            # Oak to continue the application": the request, then the board's motion to grant it.
            p = re.match(r"\s*(?:\S+\s+){0,4}?(?:motion\b[^.]{0,60}?|\w+\s+moved\s+)to\s+(?:continue|postpone)\b",
                         full[end + 1: end + 300] if end > 0 else "", re.I)
        if (w or p) and len(sent) < 400:
            page = starts[0][1]
            for off, no in starts:
                if off <= m.start():
                    page = no
            return {"decision": "withdrawn" if w else "continued", "vote": None, "quote": " ".join(sent.split())[:300],
                    "page": page, "how": "applicant", "confidence": "low"}
    # "3. Sample Construction Inc. (Applicant), ... at Example Drive, Lot 1-18-20" in the minutes, the
    # hearing, then "MOTION ... table the application until the July 21 meeting" pages later: the
    # first deciding motion under the applicant's own item heading, up to the next one. Only when
    # one heading names the applicant, and not a motion naming a street address.
    heads = [h for h in re.finditer(r"(?:^|\n)[ \t]*\d{1,2}[.)][ \t]+(?=" + key + r")", full, re.I)]
    if twin or len(heads) != 1:
        return None
    h = heads[0]
    n = int(re.search(r"\d+", h.group(0)).group(0))
    # The next item ("4. Ann Roe ...", "5. New Business"), not the five criteria discussed under
    # this one ("1. Granting the variance would not be contrary to the public interest").
    nxt = next((x for x in re.finditer(r"\n[ \t]*(\d{1,2})[.)][ \t]+(?!(?:Granting|The|By|If|Substantial|Literal|"
                                       r"Owing|Special|Values?|Whether|Unnecessary|Surrounding|Public|Spirit|"
                                       r"Denial|Denying|Diminution)\b)[A-Z]", full[h.end():])
                if int(x.group(1)) > n), None)
    seg_end = min(h.end() + nxt.start() if nxt else len(full), h.end() + 60000)
    for x in MOTION_RE.finditer(full, h.end(), seg_end):
        t = x.group(0)
        if _PROCEDURAL_RE.search(t[:200]) or _unfilled_form(t):
            continue
        d = _classify(t)
        if not d:
            continue
        if _ADDR_ANY.search(t[:400]):
            return None
        page = starts[0][1]
        for off, no in starts:
            if off <= x.start():
                page = no
        return {"decision": d, "vote": _motion_vote(full, x.start(), t),
                "quote": " ".join(_from_sentence_start(full, x.start(), t).split())[:400], "page": page,
                "how": "applicant", "confidence": "low"}
    return None
