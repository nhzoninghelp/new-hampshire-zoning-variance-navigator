"""Print the text layer of every page of a PDF as JSON: {"pages": ["...", ...]}.

Runs in the plugin's reading-tools environment (pypdfium2). Usage: pdf_text.py FILE.pdf
"""

import json
import sys

import pypdfium2 as pdfium


def main(path):
    pdf = pdfium.PdfDocument(path)
    pages = []
    for i in range(len(pdf)):
        page = pdf[i]
        tp = page.get_textpage()
        pages.append(tp.get_text_bounded().replace("\x02", "-"))  # pdfium writes some hyphens as \x02
        tp.close()
        page.close()
    pdf.close()
    json.dump({"pages": pages}, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
