"""Render one PDF page to PNG for Claude to read, optionally cropped to a region.

Usage: render_page.py FILE.pdf PAGE DPI REGION MAX_PX OUT.png
  PAGE    1-based page number
  REGION  "full" or "x0,y0,x1,y1" as fractions of the page (0 = left/top, 1 = right/bottom)
  MAX_PX  the longest side of the output is reduced to this many pixels (keep <= 2400 so small
          drawing text stays legible after Claude's own resizing)
Prints JSON with the output path, its pixel size and the page size in inches.
Runs in the plugin's reading-tools environment (pypdfium2, Pillow). No OCR.
"""

import json
import sys

import pypdfium2 as pdfium


def main(path, page_no, dpi, region, max_px, out):
    pdf = pdfium.PdfDocument(path)
    n = len(pdf)
    page_no = int(page_no)
    if not 1 <= page_no <= n:
        sys.exit(f"page {page_no} out of range (document has {n} pages)")
    page = pdf[page_no - 1]
    w_pt, h_pt = page.get_size()
    img = page.render(scale=float(dpi) / 72.0).to_pil()
    if region != "full":
        x0, y0, x1, y1 = (float(v) for v in region.split(","))
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            sys.exit("region must be x0,y0,x1,y1 with 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
        W, H = img.size
        img = img.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
    max_px = int(max_px)
    if max(img.size) > max_px:
        s = max_px / max(img.size)
        img = img.resize((max(1, int(img.size[0] * s)), max(1, int(img.size[1] * s))))
    img.save(out, "PNG")
    json.dump({"path": out, "width_px": img.size[0], "height_px": img.size[1],
               "page_width_in": round(w_pt / 72, 2), "page_height_in": round(h_pt / 72, 2),
               "page_count": n}, sys.stdout)


if __name__ == "__main__":
    main(*sys.argv[1:7])
