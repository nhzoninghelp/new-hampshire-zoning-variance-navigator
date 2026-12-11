"""Print the web links in a PDF, page by page in reading order, as JSON: {"links": ["https://...", ...]}.

Runs in the plugin's reading-tools environment (pypdf). Usage: pdf_links.py FILE.pdf
Some town agendas are an index page whose entries are links to the real files.
"""

import json
import sys

from pypdf import PdfReader


def main(path):
    links = []
    for page in PdfReader(path).pages:
        found = []
        for a in page.get("/Annots") or []:
            a = a.get_object()
            act = a.get("/A")
            uri = act.get_object().get("/URI") if act else None
            if uri:
                rect = [float(x) for x in a.get("/Rect", [0, 0, 0, 0])]
                found.append((-rect[3], rect[0], str(uri)))  # top to bottom, then left to right
        links += [u for _, _, u in sorted(found)]
    json.dump({"links": links}, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
