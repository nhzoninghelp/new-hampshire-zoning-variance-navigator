"""PDF text and page images, through the optional reading tools (pypdfium2 in the plugin's own
environment) or, if those aren't set up, poppler's pdftotext/pdftoppm when installed.

No OCR here: pages without a text layer are reported as such, and Claude reads the page image.
"""

import re
import json
import shutil
import subprocess
from pathlib import Path

from . import cache, config


class ReadingToolsMissing(Exception):
    pass


SETUP_HINT = ("The PDF reading tools are not set up. Run the plugin's one-time setup "
              "(tools/setup_reading_tools.py, about 90 MB) or install poppler (pdftotext, pdftoppm).")


def _helper(script, *args, timeout=300):
    py = config.venv_python()
    if not py:
        return None
    out = subprocess.run([str(py), "-I", str(config.TOOLS_DIR / script), *map(str, args)],
                         capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"{script} failed: {out.stderr.strip()[-400:]}")
    return json.loads(out.stdout)


def extract_pages(pdf_path):
    """Return (list of page texts, method)."""
    res = _helper("pdf_text.py", pdf_path)
    if res is not None:
        return res["pages"], "pdfium-text"
    if shutil.which("pdftotext") and shutil.which("pdfinfo"):
        info = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True).stdout
        n = int(next((l.split()[-1] for l in info.splitlines() if l.startswith("Pages:")), "0"))
        pages = []
        for i in range(1, n + 1):
            t = subprocess.run(["pdftotext", "-layout", "-f", str(i), "-l", str(i), str(pdf_path), "-"],
                               capture_output=True, text=True).stdout
            pages.append(t)
        return pages, "pdftotext"
    raise ReadingToolsMissing(SETUP_HINT)


def links(pdf_path):
    """Web links in a PDF in reading order ([] without the reading tools)."""
    res = _helper("pdf_links.py", pdf_path)
    return res["links"] if res else []


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_DOCX_MAX = 50 * 1024 * 1024  # uncompressed document.xml; larger is not a real agenda (zip bomb)


def docx_pages(path):
    """Text of a Word (.docx) file, one entry per page where the file marks page breaks. Read
    with plain patterns rather than an XML parser, so a hostile file cannot expand entities."""
    import html as h
    import zipfile
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("word/document.xml")
        if info.file_size > _DOCX_MAX:
            raise ValueError("Word file too large to read")
        xml = z.read(info).decode("utf-8", "replace")
    xml = re.sub(r'<w:br\b[^>]*w:type="page"[^>]*/>|<w:lastRenderedPageBreak\s*/>', "\f", xml)
    xml = re.sub(r"<w:tab\s*/>", "\t", xml)
    xml = re.sub(r"<w:br\b[^>]*/>|<w:cr\s*/>", "\n", xml)
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:instrText\b[^>]*>.*?</w:instrText>", "", xml, flags=re.S)  # field codes
    text = h.unescape(re.sub(r"<[^>]+>", "", xml))
    pages = [p.strip("\n") for p in text.split("\f")]
    return [p for p in pages if p.strip()] or [""]


def ensure_text(doc):
    """Make sure a cached document's pages are extracted. Returns list of page dicts."""
    pages = cache.get_pages(doc["id"])
    if pages:
        return pages
    if doc["content_type"] == DOCX:
        texts = docx_pages(doc["file_path"])
        cache.store_pages(doc["id"], texts, "docx-text")
        cache.execute("UPDATE documents SET page_count=?, has_text_layer=1 WHERE id=?", (len(texts), doc["id"]))
    elif doc["content_type"] != "application/pdf":
        raw = Path(doc["file_path"]).read_text("utf-8", "replace")
        text = _html_to_text(raw)
        cache.store_pages(doc["id"], [text], "html-text")
    else:
        texts, method = extract_pages(doc["file_path"])
        cache.store_pages(doc["id"], texts, method)
        has_text = sum(1 for t in texts if len(t.strip()) > 40)
        cache.execute("UPDATE documents SET page_count=?, has_text_layer=? WHERE id=?",
                      (len(texts), 1 if has_text == len(texts) else (0 if has_text == 0 else 2), doc["id"]))
    return cache.get_pages(doc["id"])


def render(pdf_path, page, region=None, dpi=150, max_px=2400):
    """Render one page (1-based) to PNG, optionally cropped to region (x0,y0,x1,y1 as 0-1 fractions).

    Returns dict(path, width_px, height_px, page_width_in, page_height_in).
    """
    out_dir = config.data_dir() / "renders"
    out_dir.mkdir(exist_ok=True)
    reg = ",".join(f"{v:.4f}" for v in region) if region else "full"
    stem = f"{Path(pdf_path).stem[:16]}-p{page}-{dpi}-{reg.replace(',', '_')}"
    out = out_dir / f"{stem}.png"
    res = _helper("render_page.py", pdf_path, page, dpi, reg, max_px, out)
    if res is not None:
        return res
    if shutil.which("pdftoppm") and not region:
        base = out_dir / stem
        subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(page), "-l", str(page),
                        "-singlefile", "-scale-to", str(max_px), str(pdf_path), str(base)], check=True)
        return {"path": str(base) + ".png", "note": "rendered with pdftoppm; cropping needs the reading tools"}
    raise ReadingToolsMissing(SETUP_HINT)


def _html_to_text(html):
    import html as h
    import re
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>|</h[1-6]>", "\n", html)
    text = h.unescape(re.sub(r"<[^>]+>", " ", html))
    return "\n".join(" ".join(l.split()) for l in text.splitlines() if l.strip())
