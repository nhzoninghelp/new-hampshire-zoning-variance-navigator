"""The New Hampshire statutes the navigator quotes, from its own reference copy.

Each section of the reference holds the official address(es), the date checked and the words
quoted from the NH General Court's site. Standard library only.
"""

import re
from functools import lru_cache

from . import config

REFERENCE = config.SERVER_DIR / "references" / "statutes.md"
_URL = re.compile(r"https://[^\s)>\]]+")
_KEY = re.compile(r"\b(\d{1,3}(?:-[a-z])?(?::\d{1,3}(?:-[a-z])?)?)\b", re.I)


def _clean_url(u):
    return u.rstrip(".,;")


@lru_cache(maxsize=1)
def sections():
    text = REFERENCE.read_text("utf-8")
    out = []
    for block in re.split(r"(?m)^(?=## )", text)[1:]:
        head, _, body = block.partition("\n")
        head = head[3:].strip()
        m = re.match(r"RSA\s+(.+?)\s+(?=[A-Z][a-z])", head + " X")
        keys = [k.lower() for k in _KEY.findall(m.group(1))] if m else []
        body = re.sub(r"(?m)^---\s*$", "", body).strip()
        checked = re.search(r"checked (\d{4}-\d{2}-\d{2})", body)
        urls = [_clean_url(u) for line in body.splitlines()
                if re.match(r"(URL|Chapter index):", line) for u in _URL.findall(line)]
        out.append({"section": "RSA " + (m.group(1) if m else head), "title": head, "keys": keys,
                    "urls": urls, "checked": checked.group(1) if checked else None, "text": body,
                    "quoted": quoted_words(body)})
    return out


def quoted_words(text):
    """Only the words in double quotation marks: the statute's own text, without the notes."""
    return "\n\n|\n\n".join(re.findall(r'"([^"]*)"', text))


def _key(s):
    s = re.sub(r"(?i)^\s*rsa\s*", "", str(s)).strip().lower()
    s = re.sub(r"\s+", "", s)
    return s.split(",")[0]


def find(section):
    """The reference section for e.g. "674:33", "RSA 677:2", "679:6" (falls back to the chapter)."""
    k = _key(section)
    for want in (k, k.split(":")[0]):
        for s in sections():
            if want in s["keys"]:
                return s
    return None


def by_url(url):
    """The section an official statute address belongs to, or None."""
    url = _clean_url(url or "")
    for s in sections():
        if url in s["urls"]:
            return s
    m = re.search(r"/rsa/html/[^/]+/\d+/(\d+)-(\d+(?:-[a-z])?)\.htm$", url)
    return find(f"{m.group(1)}:{m.group(2)}") if m else None


def by_reference_path(target):
    """The whole reference, for case folders written when it shipped inside the plugin."""
    if str(target).replace("\\", "/").endswith("references/statutes.md"):
        return {"text": REFERENCE.read_text("utf-8")}
    return None


def get(section=None):
    if not section:
        return {"sections": [{"section": s["section"], "title": s["title"], "checked": s["checked"]}
                             for s in sections()],
                "note": "Ask for one section to get its official address and the quoted words."}
    s = find(section)
    if not s:
        chapter = _key(section).split(":")[0]
        held = [x["section"] for x in sections() if any(k.split(":")[0] == chapter for k in x["keys"])]
        if len(held) == 1 and ":" not in _key(section):
            s = next(x for x in sections() if x["section"] == held[0])
        elif held and ":" not in _key(section):
            raise LookupError(f"Ask for one section of chapter {chapter.upper()}. Sections held: {', '.join(held)}.")
        if not s:
            raise LookupError(f"{section} is not in the navigator's statute reference. Sections held: "
                              + ", ".join(x["section"] for x in sections()) + ".")
    return {"section": s["section"], "title": s["title"], "official_urls": s["urls"], "checked": s["checked"],
            "text": s["text"],
            "note": "Quoted from the NH General Court's official site on the date checked. Statutes change: "
                    "check the official address before relying on the words, and quote them exactly."}
