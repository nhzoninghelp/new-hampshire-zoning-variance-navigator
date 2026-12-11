#!/usr/bin/env python3
"""Privacy scan: fail if private terms, local paths, personal e-mails or file metadata
would become public.

Terms come from a git-ignored list (default: private/privacy-terms.txt, one term per line,
matched case-insensitively; lines starting with # are ignored). Without that list the scan
fails, so it can never pass silently.

Usage:
  privacy_scan.py --staged          files staged for the next commit (pre-commit hook)
  privacy_scan.py --tracked         every tracked file in the working tree
  privacy_scan.py --message FILE    a commit message (commit-msg hook)
  privacy_scan.py --history         every commit on every branch: contents, messages, authors
  privacy_scan.py --identity        the commit identity, e-mail and time zone in use

Standard library only. Exit code 0 = clean, 1 = findings, 2 = setup problem.
"""

import os
import re
import subprocess
import sys
import zipfile

TERMS_FILE = os.environ.get("PRIVACY_TERMS", "private/privacy-terms.txt")
ALLOWED_NAME = "nhzoninghelp"
ALLOWED_EMAIL_RE = re.compile(r"^\d+\+nhzoninghelp@users\.noreply\.github\.com$")
# Addresses that may appear in public files.
ALLOWED_EMAILS = {"info@nhzoninghelp.com", "contact-form@nhzoninghelp.com", "noreply@anthropic.com"}
ALLOWED_EMAIL_PATTERNS = [ALLOWED_EMAIL_RE, re.compile(r"@example\.(com|org|net)$")]

GENERIC_PATTERNS = [
    ("home directory path", re.compile(r"(/home/[A-Za-z0-9_.-]+|/Users/[A-Za-z0-9_.-]+|[A-Za-z]:\\\\?Users\\\\?[A-Za-z0-9_.-]+)")),
    ("private IP address", re.compile(r"\b(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
    ("local host name", re.compile(r"\b[A-Za-z0-9-]+\.(local|lan|internal|home\.arpa)\b(?!\()")),
]
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

METADATA_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".docx", ".xlsx", ".pptx", ".tif", ".tiff", ".webp", ".heic"}


def git(*args, binary=False):
    out = subprocess.run(["git", *args], capture_output=True, check=True)
    return out.stdout if binary else out.stdout.decode("utf-8", "replace")


def load_terms():
    if not os.path.isfile(TERMS_FILE):
        print(f"privacy scan: term list {TERMS_FILE} not found; refusing to pass.", file=sys.stderr)
        sys.exit(2)
    terms = []
    with open(TERMS_FILE, encoding="utf-8") as f:
        for line in f:
            t = line.strip()
            if t and not t.startswith("#"):
                terms.append(t.lower())
    if not terms:
        print("privacy scan: term list is empty; refusing to pass.", file=sys.stderr)
        sys.exit(2)
    return terms


def email_allowed(addr):
    a = addr.lower()
    return a in ALLOWED_EMAILS or any(p.search(a) for p in ALLOWED_EMAIL_PATTERNS)


def scan_text(label, text, terms, findings):
    low = text.lower()
    for t in terms:
        i = low.find(t)
        if i >= 0:
            line = low.count("\n", 0, i) + 1
            # Never echo the term itself: the output may end up in a public CI log.
            findings.append(f"{label}:{line}: private term #{terms.index(t) + 1} from the term list")
    for name, pat in GENERIC_PATTERNS:
        for m in pat.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            findings.append(f"{label}:{line}: {name}")
    for m in EMAIL_RE.finditer(text):
        if not email_allowed(m.group(0)):
            line = text.count("\n", 0, m.start()) + 1
            findings.append(f"{label}:{line}: e-mail address not on the allowed list")


def metadata_problems(path, data):
    """Return a list of metadata problems for binary documents and images."""
    ext = os.path.splitext(path)[1].lower()
    probs = []
    if ext == ".pdf":
        for key in (b"/Author", b"/Creator", b"/Producer", b"<dc:creator", b"<xmp:CreatorTool", b"/Title"):
            if key in data:
                probs.append(f"PDF metadata {key.decode().strip('/<')}")
    elif ext in (".jpg", ".jpeg", ".tif", ".tiff", ".heic", ".webp"):
        if b"Exif\x00\x00" in data[:200000] or b"http://ns.adobe.com/xap/1.0/" in data[:200000]:
            probs.append("EXIF/XMP metadata")
    elif ext == ".png":
        for chunk in (b"tEXt", b"iTXt", b"zTXt", b"eXIf"):
            if chunk in data:
                probs.append(f"PNG {chunk.decode()} chunk")
    elif ext in (".docx", ".xlsx", ".pptx"):
        try:
            import io

            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "docProps/core.xml" in z.namelist():
                    core = z.read("docProps/core.xml").decode("utf-8", "replace")
                    if re.search(r"<dc:creator>[^<]+</dc:creator>|<cp:lastModifiedBy>[^<]+</cp:lastModifiedBy>", core):
                        probs.append("Office author / last-modified-by")
        except zipfile.BadZipFile:
            probs.append("unreadable Office file")
    return probs


def scan_blob(label, data, terms, findings):
    ext = os.path.splitext(label.split(":")[-1])[1].lower()
    if ext in METADATA_EXT:
        for p in metadata_problems(label, data):
            findings.append(f"{label}: {p} (strip it before committing)")
        # Terms can also hide in binary text (PDF strings, docx XML).
        text = data.decode("latin-1")
        low = text.lower()
        for t in terms:
            if t in low:
                findings.append(f"{label}: private term #{terms.index(t) + 1} inside binary file")
        return
    scan_text(label, data.decode("utf-8", "replace"), terms, findings)


def check_identity(findings):
    name = git("config", "user.name").strip()
    try:
        email = git("config", "user.email").strip()
    except subprocess.CalledProcessError:
        email = ""
    if name != ALLOWED_NAME:
        findings.append("identity: git user.name is not the public developer name")
    if not ALLOWED_EMAIL_RE.match(email):
        findings.append("identity: git user.email is not the GitHub no-reply address")
    tz = os.environ.get("TZ", "")
    offset = subprocess.run(["date", "+%z"], capture_output=True, text=True).stdout.strip()
    if offset != "+0000":
        findings.append(f"identity: commit time zone is not UTC (run with TZ=UTC); TZ={tz or 'unset'}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    mode = sys.argv[1]
    findings = []
    if mode == "--identity":
        check_identity(findings)
    else:
        terms = load_terms()
        if mode == "--staged":
            check_identity(findings)
            names = [n for n in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0") if n]
            for n in names:
                scan_text(f"(file name) {n}", n, terms, findings)
                scan_blob(n, git("show", f":{n}", binary=True), terms, findings)
        elif mode == "--tracked":
            for n in [n for n in git("ls-files", "-z").split("\0") if n]:
                scan_text(f"(file name) {n}", n, terms, findings)
                if os.path.isfile(n):
                    with open(n, "rb") as f:
                        scan_blob(n, f.read(), terms, findings)
        elif mode == "--message":
            with open(sys.argv[2], encoding="utf-8", errors="replace") as f:
                msg = "\n".join(l for l in f.read().splitlines() if not l.startswith("#"))
            scan_text("commit message", msg, terms, findings)
        elif mode == "--history":
            try:
                commits = git("rev-list", "--all").split()
            except subprocess.CalledProcessError:
                commits = []
            for c in commits:
                meta = git("show", "-s", "--format=%an%n%ae%n%cn%n%ce%n%ad%n%cd%n%B", "--date=iso", c)
                an, ae, cn, ce, ad, cd = meta.splitlines()[:6]
                if an != ALLOWED_NAME or cn != ALLOWED_NAME:
                    findings.append(f"commit {c[:10]}: author/committer name is not the public name")
                if not ALLOWED_EMAIL_RE.match(ae) or not ALLOWED_EMAIL_RE.match(ce):
                    findings.append(f"commit {c[:10]}: author/committer e-mail is not the no-reply address")
                if not ad.endswith("+0000") or not cd.endswith("+0000"):
                    findings.append(f"commit {c[:10]}: not committed in UTC")
                scan_text(f"commit {c[:10]} message", "\n".join(meta.splitlines()[6:]), terms, findings)
                for n in [n for n in git("ls-tree", "-r", "--name-only", "-z", c).split("\0") if n]:
                    scan_text(f"commit {c[:10]} (file name) {n}", n, terms, findings)
                    scan_blob(f"commit {c[:10]}:{n}", git("show", f"{c}:{n}", binary=True), terms, findings)
        else:
            print(__doc__)
            return 2
    # De-duplicate while keeping order.
    seen, unique = set(), []
    for f in findings:
        if f not in seen:
            seen.add(f)
            unique.append(f)
    if unique:
        print("Privacy scan FAILED:", file=sys.stderr)
        for f in unique:
            print("  " + f, file=sys.stderr)
        return 1
    print(f"Privacy scan passed ({mode}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
