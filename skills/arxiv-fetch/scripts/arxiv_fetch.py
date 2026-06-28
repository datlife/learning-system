#!/usr/bin/env python3
"""Fetch minimal arXiv data for lecture triage.

This helper intentionally stays small:
- `--metadata-only` prints the arXiv Atom feed for a paper.
- default mode prints the canonical PDF URL.

Higher-level parsing and caching live in the lecture triage helper.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.parse
import urllib.request


ARXIV_ID_RE = re.compile(
    r"^(?:\d{4}\.\d{4,5}(v\d+)?|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}(v\d+)?)$"
)


def normalize_arxiv_id(raw: str) -> str:
    value = raw.strip()
    match = re.search(r"arxiv\.org/(?:abs|pdf|html)/([^\s?#]+)", value)
    if match:
        value = match.group(1)
    if value.endswith(".pdf"):
        value = value[:-4]
    value = value.rstrip("/")
    if not ARXIV_ID_RE.match(value):
        raise ValueError(f"not a valid arXiv ID: {raw!r}")
    return value


def fetch_metadata(arxiv_id: str) -> str | None:
    url = "http://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": arxiv_id})
    req = urllib.request.Request(url, headers={"User-Agent": "ai-skill-arxiv-fetch/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            if resp.status != 200:
                return None
            return resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def pdf_url(arxiv_id: str) -> str:
    return f"https://arxiv.org/pdf/{urllib.parse.quote(arxiv_id)}.pdf"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch minimal arXiv metadata or a PDF URL.")
    parser.add_argument("arxiv_id", help="arXiv ID or full URL")
    parser.add_argument(
        "--metadata-only",
        action="store_true",
        help="Print the arXiv Atom feed XML instead of a PDF URL.",
    )
    parser.add_argument(
        "--pdf-url",
        action="store_true",
        help="Print the canonical PDF URL explicitly.",
    )
    args = parser.parse_args(argv)

    try:
        arxiv_id = normalize_arxiv_id(args.arxiv_id)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    if args.metadata_only and args.pdf_url:
        parser.error("--metadata-only and --pdf-url are mutually exclusive")

    if args.metadata_only:
        metadata = fetch_metadata(arxiv_id)
        if not metadata:
            print("error: metadata fetch failed", file=sys.stderr)
            return 4
        print(metadata)
        return 0

    print(pdf_url(arxiv_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
