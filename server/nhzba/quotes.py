"""Whether quoted words appear on a page: the rules the citation checks share. Standard library only."""

import re


_LEAD_NO = re.compile(r"^[ \t]*(\d{1,4})(?=[ \t]|$)")


def strip_margin_numbers(text):
    """Remove margin line numbers when a page is numbered line by line (same rule as the server's
    case parser). They are not part of the record's words."""
    lines = text.splitlines()
    filled = [l for l in lines if l.strip()]
    nums = [int(m.group(1)) for l in filled for m in [_LEAD_NO.match(l)] if m]
    if len(filled) < 5 or len(nums) < 0.5 * len(filled):
        return text
    if sum(1 for a, b in zip(nums, nums[1:]) if b == a + 1) < 0.6 * (len(nums) - 1):
        return text
    return "\n".join(_LEAD_NO.sub("", l, count=1).lstrip(" \t") if _LEAD_NO.match(l) else l for l in lines)


def on_page(quote, text):
    """True when the quote is on the page, with or without margin line numbers."""
    q = norm(quote)
    for t in (text, strip_margin_numbers(text)):
        if q in norm(t) or q in norm(t, keep_hyphen=True):
            return True
    return False


def norm(s, keep_hyphen=False):
    """Lower-case, straight quotes, single spaces. A hyphen at a line end joins the word
    ("single-\nfamily"); keep_hyphen keeps it ("single-family") for the other reading."""
    s = s.replace("\u00ad", "").replace("\x02", "-")
    s = re.sub(r"-\s*\n\s*", "-" if keep_hyphen else "", s)
    s = re.sub(r"(?<=\d)-[ \t]+(?=\d)", "-" if keep_hyphen else "", s)  # "275- 22A": a line-break hyphen, joined
    s = s.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                                   "—": "-", " ": " ", "…": "..."}))
    return " ".join(s.lower().split())


def find_pages(quote, pages):
    """Page numbers (1-based) whose text holds the quote. pages: [{"page", "text"}]."""
    return [p["page"] for p in pages if on_page(quote, p["text"] or "")]
