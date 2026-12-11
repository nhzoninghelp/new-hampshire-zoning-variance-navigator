#!/usr/bin/env python3
"""Builds the website's generated files from its HTML pages and PRIVACY.md.

  - site/privacy.html: the policy text, from PRIVACY.md;
  - a Markdown copy of every indexable page (same path, .md), linked from the page's <head>;
  - site/llms.txt (summary and page list) and site/llms-full.txt (the text of every page);
  - site/sitemap.xml.

Indexable pages are the .html files in site/ without <meta name="robots" content="noindex">
(and not 404.html).

  build_site.py           rewrite the files
  build_site.py --check   list stale files and exit 1, without writing

Standard library only. tests/test_site.py fails when the files are out of date.
"""

import html
import re
import subprocess
import sys
from datetime import date, timezone, datetime
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://nhzoninghelp.com"
ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
REPO = "https://github.com/nhzoninghelp/new-hampshire-zoning-variance-navigator"

LLMS_INTRO = f"""# New Hampshire Zoning Variance & ZBA Navigator

> Free help for New Hampshire homeowners with a zoning variance or a Zoning Board of Adjustment (ZBA) case: a plugin and read-only MCP connector for Claude. It checks the engineer's plans and the numbers in an application, finds the zoning ordinance sections a project touches and the ZBA's past decisions in the town (agendas and minutes), drafts the five variance criteria (RSA 674:33), neighbor letters and a hearing outline, and after a denial computes the rehearing deadline (RSA 677:2) and drafts the motion for rehearing. Every quote is checked against the record. Not legal advice. Published by nhzoninghelp.

- Connector address (Streamable HTTP, no sign-in): https://mcp.nhzoninghelp.com/mcp
- To add it in Claude: Settings, Connectors, add a custom connector with the address above; or add the plugin from the Claude directory.
- Claude Code: `claude mcp add --transport http new-hampshire-zoning-variance-navigator https://mcp.nhzoninghelp.com/mcp`
- Towns searched automatically: Windham, Nashua, Bedford, Portsmouth, Rye and Hanover; other New Hampshire towns work from the town's website and the user's documents.
- It reads only public records from the towns' official websites, never files, sends or posts anything, and does not store request contents.
- Sources: the towns' agendas, minutes, decisions, zoning ordinances and assessing records, and the New Hampshire statutes from the General Court's official site, each cited with its address.
- Every page below is also available as Markdown at the linked address. The full text of all pages is in {BASE}/llms-full.txt.
"""


# ---------------------------------------------------------------- PRIVACY.md -> privacy.html

def _inline_md(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    t = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"(?<![\"/>])(https://nhzoninghelp\.com/contact)", r'<a href="/contact">\1</a>', t)
    t = re.sub(r"(?<![\w.:/])info@nhzoninghelp\.com", '<a href="mailto:info@nhzoninghelp.com">info@nhzoninghelp.com</a>', t)
    return t


def privacy_body(md):
    md = md.split("\n", 1)[1]  # drop the "# Privacy" title: the page has its own <h1>
    out, para, items = [], [], None

    def flush():
        nonlocal para, items
        if para:
            out.append("      <p>" + _inline_md(" ".join(para)) + "</p>")
            para = []
        if items is not None:
            out.append("      <ul>\n" + "\n".join(f"        <li>{_inline_md(i)}</li>" for i in items) + "\n      </ul>")
            items = None

    for line in md.strip().split("\n"):
        if line.startswith("## "):
            flush()
            out.append(f"      <h2>{_inline_md(line[3:])}</h2>")
        elif line.startswith("- "):
            if para:
                flush()
            if items is None:
                items = []
            items.append(line[2:].strip())
        elif line.startswith("  ") and items is not None:
            items[-1] += " " + line.strip()
        elif not line.strip():
            flush()
        else:
            if items is not None:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out)


def with_privacy(page_html, md):
    a = page_html.index("<h1>Privacy policy</h1>") + len("<h1>Privacy policy</h1>")
    b = page_html.index("</main>")
    return page_html[:a] + "\n" + privacy_body(md) + "\n    " + page_html[b:]


# ---------------------------------------------------------------- HTML -> Markdown

class _Node:
    def __init__(self, tag, attrs):
        self.tag, self.attrs, self.children = tag, dict(attrs), []


class _Tree(HTMLParser):
    VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", [])
        self.stack = [self.root]
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
            return
        n = _Node(tag, attrs)
        self.stack[-1].children.append(n)
        if tag not in self.VOID:
            self.stack.append(n)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if not self._skip:
            self.stack[-1].children.append(data)


def parse(page_html):
    t = _Tree()
    t.feed(page_html)
    return t.root


def find(node, test):
    if isinstance(node, str):
        return None
    if test(node):
        return node
    for c in node.children:
        hit = find(c, test)
        if hit:
            return hit
    return None


def text(node):
    return node if isinstance(node, str) else "".join(text(c) for c in node.children)


SKIP = {"button", "img", "input", "nav", "header", "footer", "form", "svg", "textarea", "label", "fieldset"}
BLOCK = {"h1", "h2", "h3", "h4", "p", "ul", "ol", "table", "div", "details", "section", "main", "blockquote"}


def _abs(href, page_url):
    if re.match(r"[a-z]+:", href, re.I):
        return href
    if href.startswith("#"):
        return page_url + href
    return BASE + href if href.startswith("/") else page_url.rsplit("/", 1)[0] + "/" + href


def _inline(n, url):
    if isinstance(n, str):
        return re.sub(r"\s+", " ", n)
    if n.tag in SKIP:
        return ""
    inner = "".join(_inline(c, url) for c in n.children)
    if n.tag == "br":
        return "\n"
    if n.tag in ("strong", "b"):
        return f"**{inner.strip()}**" if inner.strip() else ""
    if n.tag in ("em", "i"):
        return f"*{inner.strip()}*" if inner.strip() else ""
    if n.tag == "code":
        return "`" + " ".join(text(n).split()) + "`"
    if n.tag == "a" and n.attrs.get("href"):
        return f"[{inner.strip()}]({_abs(n.attrs['href'], url)})"
    return inner


def _tidy(s):
    return "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n")).strip()


def _blocks(node, url, indent=""):
    out, run = [], []

    def flush():
        t = _tidy("".join(_inline(n, url) for n in run))
        if t:
            out.append(t)
        run.clear()

    for c in node.children:
        if isinstance(c, str) or c.tag not in BLOCK:
            if not isinstance(c, str) and c.tag in SKIP:
                continue
            run.append(c)
            continue
        flush()
        out.extend(_block(c, url, indent))
    flush()
    return out


def _block(el, url, indent):
    if "hidden" in el.attrs or el.attrs.get("aria-hidden") == "true":
        return []
    if el.tag in ("h1", "h2", "h3", "h4"):
        return ["#" * int(el.tag[1]) + " " + _tidy(_inline(el, url))]
    if el.tag == "p":
        t = _tidy(_inline(el, url))
        return [t] if t else []
    if el.tag in ("ul", "ol"):
        lines = []
        for i, li in enumerate(c for c in el.children if not isinstance(c, str) and c.tag == "li"):
            marker = f"{i + 1}. " if el.tag == "ol" else "- "
            pad = " " * len(marker)
            parts = "\n\n".join(_blocks(li, url, indent + "   ")).split("\n")
            lines.append("\n".join(indent + marker + l if j == 0 else (indent + pad + l if l else "")
                                   for j, l in enumerate(parts)))
        return ["\n".join(lines)]
    if el.tag == "table":
        rows = []

        def visit(n):
            if isinstance(n, str):
                return
            if n.tag == "tr":
                rows.append([_tidy(_inline(c, url)).replace("\n", " ").replace("|", "\\|")
                             for c in n.children if not isinstance(c, str) and c.tag in ("td", "th")])
            else:
                for c in n.children:
                    visit(c)
        visit(el)
        if not rows:
            return []
        head, body = rows[0], rows[1:]
        return ["\n".join([f"| {' | '.join(head)} |", f"| {' | '.join('---' for _ in head)} |"]
                          + [f"| {' | '.join(r)} |" for r in body])]
    if el.tag == "details":
        summary = next((c for c in el.children if not isinstance(c, str) and c.tag == "summary"), None)
        rest = _Node("div", [])
        rest.children = [c for c in el.children if c is not summary]
        return ([f"**{_tidy(_inline(summary, url))}**"] if summary else []) + _blocks(rest, url, indent)
    return _blocks(el, url, indent)


def html_to_markdown(page_html, url):
    main = find(parse(page_html), lambda e: e.tag == "main")
    if main is None:
        raise ValueError(f"no <main> in {url}")
    return re.sub(r"\n{3,}", "\n\n", "\n\n".join(_blocks(main, url))) + "\n"


# ---------------------------------------------------------------- pages and outputs

def _meta(doc, name):
    m = find(doc, lambda e: e.tag == "meta" and e.attrs.get("name") == name)
    return (m.attrs.get("content") or "") if m else ""


def page_paths(f):
    rel = f.relative_to(SITE).as_posix()[:-len(".html")]
    if rel == "index":
        return "/", "/index.md"
    return "/" + rel, "/" + rel + ".md"


def load_pages(files):
    pages = []
    for f, h in sorted(files.items()):
        if f.suffix != ".html" or f.name == "404.html":
            continue
        doc = parse(h)
        if "noindex" in _meta(doc, "robots"):
            continue
        path, md_path = page_paths(f)
        title_el = find(doc, lambda e: e.tag == "title")
        pages.append({"file": f, "path": path, "url": BASE + path, "md_path": md_path,
                      "title": _tidy(text(title_el)) if title_el else "",
                      "description": _tidy(_meta(doc, "description")), "html": h})
    order = {"/": 0, "/privacy": 2, "/contact": 3}
    return sorted(pages, key=lambda p: (order.get(p["path"], 1), p["path"]))


def with_markdown_link(page_html, md_url):
    tag = f'<link rel="alternate" type="text/markdown" href="{md_url}" />'
    cleaned = re.sub(r'\n[ \t]*<link\s+rel="alternate"\s+type="text/markdown"\s+href="[^"]*"\s*/>', "", page_html)
    m = re.search(r'\n([ \t]*)<link rel="icon"', cleaned)
    if not m:
        raise ValueError('no <link rel="icon"> to place the Markdown link before')
    return cleaned[:m.start()] + f"\n{m.group(1)}{tag}" + cleaned[m.start():]


def last_updated(f, today):
    try:
        if subprocess.run(["git", "status", "--porcelain", "--", str(f)], cwd=ROOT, capture_output=True,
                          text=True).stdout.strip():
            return today
        d = subprocess.run(["git", "log", "-1", "--format=%cd", "--date=format-local:%Y-%m-%d", "--", str(f)],
                           cwd=ROOT, capture_output=True, text=True, env={"TZ": "UTC", "PATH": "/usr/bin:/bin"}
                           ).stdout.strip()
        return d or today
    except OSError:
        return today


def markdown_for(p, updated):
    q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return "\n".join(["---", f"title: {q(html.unescape(p['title']))}",
                      f"description: {q(html.unescape(p['description']))}", f"url: {p['url']}",
                      "language: en", f"updated: {updated}", "---", "", html_to_markdown(p["html"], p["url"])])


def build_all(today=None):
    today = today or datetime.now(timezone.utc).date().isoformat()
    files = {f: f.read_text("utf-8") for f in SITE.glob("*.html")}
    out = {}
    priv = SITE / "privacy.html"
    files[priv] = with_privacy(files[priv], (ROOT / "PRIVACY.md").read_text("utf-8"))
    pages = load_pages(files)
    for p in pages:
        p["html"] = with_markdown_link(files[p["file"]], BASE + p["md_path"])
        out[p["file"]] = p["html"]
    md = {}
    dates = {}
    for p in pages:
        # A page's date follows its HTML file; privacy also follows PRIVACY.md.
        d = last_updated(p["file"], today)
        if p["path"] == "/privacy":
            d = max(d, last_updated(ROOT / "PRIVACY.md", today))
        dates[p["file"]] = d
        md[p["file"]] = markdown_for(p, d)
        out[SITE / p["md_path"].lstrip("/")] = md[p["file"]]
    out[SITE / "sitemap.xml"] = "\n".join(
        ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
         '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        + [f"    <url>\n        <loc>{p['url']}</loc>\n        <lastmod>{dates[p['file']]}</lastmod>\n    </url>"
           for p in pages] + ["</urlset>", ""])
    line = lambda p: f"- [{html.unescape(p['title']).split(' · ')[0]}]({BASE}{p['md_path']}): {html.unescape(p['description'])}"
    out[SITE / "llms.txt"] = "\n".join([LLMS_INTRO, "## Pages", "", *map(line, pages), "", "## Optional", "",
                                        f"- [Contact form]({BASE}/contact)", f"- [Source code (MIT)]({REPO})", ""])
    bodies = [f"<!-- {p['url']} -->\n\n" + re.sub(r"^---\n[\s\S]*?\n---\n\n", "", md[p["file"]]).strip() + "\n"
              for p in pages]
    out[SITE / "llms-full.txt"] = re.sub(r"\n{3,}", "\n\n", "\n\n---\n\n".join([LLMS_INTRO.strip(), *bodies]))
    return out


def main():
    check = "--check" in sys.argv
    stale = []
    for f, content in build_all().items():
        cur = f.read_text("utf-8") if f.exists() else None
        if cur != content:
            stale.append(f.relative_to(ROOT).as_posix())
            if not check:
                f.write_text(content, "utf-8")
    if check and stale:
        sys.exit("Out of date (run scripts/build_site.py):\n  " + "\n  ".join(stale))
    print("Site files are up to date." if check else f"Site files: {len(stale)} written.")


if __name__ == "__main__":
    main()
