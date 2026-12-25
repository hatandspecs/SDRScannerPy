#!/usr/bin/env python3
"""Build the operator's manual for print: docs/manual/manual.md to a
half-letter PDF (5.5 x 8.5 in), and a booklet of it imposed two pages to a
letter sheet for saddle stitching.

    python3 tools/build_manual.py

Needs the Python packages `markdown` and `pypdf` (pip install markdown
pypdf), Google Chrome or Chromium, and poppler's `pdftotext`. Writes
docs/manual/sdrscannerpy-manual.pdf and
docs/manual/sdrscannerpy-manual-booklet.pdf.

Two passes: the first prints with no page numbers in the contents, the
second fills them in from where each heading landed. Blank pages are added
before the back page so the page count is a multiple of four, before the
page numbers are read.
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

import markdown
from pypdf import PageObject, PdfReader, PdfWriter, Transformation

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "..", "docs", "manual")
SRC = os.path.join(DIR, "manual.md")
CSS = os.path.join(DIR, "print.css")
OUT = os.path.join(DIR, "sdrscannerpy-manual.pdf")
BOOKLET = os.path.join(DIR, "sdrscannerpy-manual-booklet.pdf")
IN = 72                                     # PDF points per inch


def chrome():
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    sys.exit("Google Chrome or Chromium is needed to print the PDF")


def headings(body):
    """The chapters (h1) and sections (h2) after the contents, in order."""
    out = []
    for m in re.finditer(r"<h([12])[^>]*>(.*?)</h\1>", body, re.S):
        text = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if (int(m.group(1)), text) not in out:      # a form repeated on two pages
            out.append((int(m.group(1)), text))
    return out


def toc_html(items, pages):
    rows = []
    for (level, text), page in zip(items, pages):
        cls = "ch" if level == 1 else "sec"
        rows.append(f'<li class="{cls}"><span class="t">{html.escape(text)}</span>'
                    f'<span class="dots"></span><span class="n">{page or ""}</span></li>')
    return "<ol>" + "\n".join(rows) + "</ol>"


def page_html(body, css):
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<title>SDRScannerPy Operator's Manual</title>"
            f"<style>{css}</style></head><body>{body}</body></html>")


def print_pdf(doc, pdf, work):
    path = os.path.join(work, "manual.html")
    with open(path, "w") as fh:
        fh.write(doc)
    subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--no-first-run", f"--user-data-dir={os.path.join(work, 'profile')}",
                    f"--print-to-pdf={pdf}", "file://" + path],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def page_texts(pdf):
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], check=True,
                          capture_output=True, text=True).stdout
    return [re.sub(r"\s+", " ", t) for t in text.split("\f")]


def locate(items, texts, first):
    """The page each heading starts on, searching forward from `first`."""
    pages, at = [], first
    for _, text in items:
        key = re.sub(r"\s+", " ", text)
        for i in range(at, len(texts)):
            if key in texts[i]:
                pages.append(i + 1)
                at = i
                break
        else:
            pages.append(None)
    return pages


def pad_and_impose(pdf):
    reader = PdfReader(pdf)
    pages = list(reader.pages)
    w, h = float(pages[0].mediabox.width), float(pages[0].mediabox.height)
    # Blank pages go before the back page (the quick reference).
    while len(pages) % 4:
        pages.insert(len(pages) - 1, PageObject.create_blank_page(width=w, height=h))
    book = PdfWriter()
    for p in pages:
        book.add_page(p)
    with open(OUT, "wb") as fh:
        book.write(fh)

    # Saddle-stitch imposition: each letter sheet, landscape, two pages a side.
    n = len(pages)
    sheet = PdfWriter()
    for i in range(n // 4):
        for left, right in ((n - 1 - 2 * i, 2 * i), (2 * i + 1, n - 2 - 2 * i)):
            side = PageObject.create_blank_page(width=2 * w, height=h)
            side.merge_transformed_page(pages[left], Transformation())
            side.merge_transformed_page(pages[right], Transformation().translate(tx=w))
            sheet.add_page(side)
    with open(BOOKLET, "wb") as fh:
        sheet.write(fh)
    return n


def main():
    with open(SRC) as fh:
        md = fh.read()
    with open(CSS) as fh:
        css = fh.read()
    body = markdown.markdown(md, extensions=["tables", "md_in_html", "attr_list"])
    toc_at = body.index("<!-- TOC -->")
    items = headings(body[toc_at:])
    work = tempfile.mkdtemp(prefix="sdrscannerpy-manual-")
    try:
        blank_toc = toc_html(items, [None] * len(items))
        first = os.path.join(work, "pass1.pdf")
        print_pdf(page_html(body.replace("<!-- TOC -->", blank_toc), css), first, work)
        # Blank pages before the back page make the count a multiple of four.
        pad = -len(PdfReader(first).pages) % 4
        body = body.replace('<div class="quickref">', '<div class="blank"></div>' * pad
                            + '<div class="quickref">', 1)
        print_pdf(page_html(body.replace("<!-- TOC -->", blank_toc), css), first, work)
        texts = page_texts(first)
        toc_page = next(i for i, t in enumerate(texts) if "Contents" in t)
        pages = locate(items, texts, toc_page + 1)
        second = os.path.join(work, "pass2.pdf")
        print_pdf(page_html(body.replace("<!-- TOC -->", toc_html(items, pages)), css), second, work)
        if locate(items, page_texts(second), toc_page + 1) != pages:
            sys.exit("the contents moved the pages it lists; check the layout")
        missing = [t for (_, t), p in zip(items, pages) if p is None]
        if missing:
            print("not found in the PDF:", ", ".join(missing), file=sys.stderr)
        n = pad_and_impose(second)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"{os.path.relpath(OUT)}: {n} pages, half letter")
    print(f"{os.path.relpath(BOOKLET)}: {n // 2} letter sides, {n // 4} sheets")


if __name__ == "__main__":
    main()
