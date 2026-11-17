#!/usr/bin/env python3
"""Extract plain text from a PDF file.

Examples:
    python3 pdf_to_text.py input.pdf                       # print all text
    python3 pdf_to_text.py input.pdf -o out.txt            # write to a file
    python3 pdf_to_text.py input.pdf --pages 10-25         # 1-based, inclusive
    python3 pdf_to_text.py input.pdf --split-dir parts/ \
        --split-regex '^Chapter \\d+'                      # one file per heading
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path


def parse_pages(spec: str | None, total: int) -> range:
    """Turn '5-9', '5-' or '7' into a 0-based range of page indexes."""
    if not spec:
        return range(total)
    start_s, _, end_s = spec.partition("-")
    start = int(start_s) if start_s else 1
    end = int(end_s) if end_s else (total if "-" in spec else start)
    if not 1 <= start <= end <= total:
        raise ValueError(f"Page range {spec!r} is outside 1-{total}")
    return range(start - 1, end)


def extract_with_pypdf(pdf: Path, pages: str | None) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf))
    return [reader.pages[i].extract_text() or "" for i in parse_pages(pages, len(reader.pages))]


def extract_with_pdftotext(pdf: Path, pages: str | None) -> list[str]:
    """Fallback. pdftotext (poppler) often keeps reading order better."""
    from pypdf import PdfReader

    idx = parse_pages(pages, len(PdfReader(str(pdf)).pages))
    cmd = ["pdftotext", "-layout", "-f", str(idx.start + 1), "-l", str(idx.stop), str(pdf), "-"]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return out.split("\f")


def clean(text: str) -> str:
    """Join words broken by end-of-line hyphens and collapse blank-line runs."""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def split_by_heading(text: str, pattern: str) -> list[tuple[str, str]]:
    """Split text at lines that match pattern. Returns (heading, body) pairs."""
    rx = re.compile(pattern, re.MULTILINE)
    marks = list(rx.finditer(text))
    parts = []
    for n, m in enumerate(marks):
        end = marks[n + 1].start() if n + 1 < len(marks) else len(text)
        parts.append((m.group(0).strip(), text[m.start():end].strip() + "\n"))
    return parts


def safe_name(s: str) -> str:
    return re.sub(r"[^\w-]+", "_", s).strip("_")[:60] or "part"


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract plain text from a PDF.")
    ap.add_argument("pdf", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="Output .txt (default: stdout)")
    ap.add_argument("--pages", help="1-based page range, e.g. 5-20, 7, or 30-")
    ap.add_argument("--engine", choices=["auto", "pypdf", "pdftotext"], default="auto")
    ap.add_argument("--split-regex", help="Regex for heading lines to split on")
    ap.add_argument("--split-dir", type=Path, help="Folder for split files")
    ap.add_argument("--raw", action="store_true", help="Skip text cleanup")
    args = ap.parse_args()

    if not args.pdf.is_file():
        ap.error(f"File not found: {args.pdf}")
    if bool(args.split_regex) != bool(args.split_dir):
        ap.error("--split-regex and --split-dir must be used together")

    engine = args.engine
    if engine == "auto":
        engine = "pdftotext" if shutil.which("pdftotext") else "pypdf"
    extract = extract_with_pdftotext if engine == "pdftotext" else extract_with_pypdf
    try:
        pages = extract(args.pdf, args.pages)
    except ValueError as e:
        ap.error(str(e))

    text = "\n\n".join(pages)
    if not args.raw:
        text = clean(text)
    if not text.strip():
        print("No text found. The PDF may be scanned images; it needs OCR.", file=sys.stderr)
        return 1

    if args.split_regex:
        parts = split_by_heading(text, args.split_regex)
        if not parts:
            print("No heading matched --split-regex.", file=sys.stderr)
            return 1
        args.split_dir.mkdir(parents=True, exist_ok=True)
        for n, (heading, body) in enumerate(parts, 1):
            (args.split_dir / f"{n:03d}_{safe_name(heading)}.txt").write_text(body, encoding="utf-8")
        print(f"Wrote {len(parts)} files to {args.split_dir}", file=sys.stderr)
    elif args.output:
        args.output.write_text(text, encoding="utf-8")
        print(f"Wrote {len(text):,} chars to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
