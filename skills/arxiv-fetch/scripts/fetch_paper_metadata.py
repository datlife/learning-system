#!/usr/bin/env python3
"""Fetch arXiv metadata for lecture triage.

This is the deterministic metadata pipeline for lecture triage. It accepts
either explicit arXiv IDs or a lecture refs JSON, fetches Atom metadata via
the local arXiv helper, and writes a single cache file for the lecture.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
ARXIV_FETCH = SCRIPT_DIR / "arxiv_fetch.py"
ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}
ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([^\s?#]+)")


def normalize_arxiv_id(raw: str) -> str:
    value = raw.strip()
    match = ARXIV_URL_RE.search(value)
    if match:
        value = match.group(1)
    if value.endswith(".pdf"):
        value = value[:-4]
    return value.rstrip("/")


def base_arxiv_id(arxiv_id: str) -> str:
    return re.sub(r"v\d+$", "", arxiv_id)


def ids_from_refs(path: Path) -> list[str]:
    refs = json.loads(path.read_text(encoding="utf-8"))
    ids: list[str] = []
    for ref in refs:
        url = ref.get("url") or ""
        match = ARXIV_URL_RE.search(url)
        if not match:
            continue
        arxiv_id = normalize_arxiv_id(match.group(1))
        if arxiv_id not in ids:
            ids.append(arxiv_id)
    return ids


def parse_id_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    ids: list[str] = []
    for item in re.split(r"[\s,]+", raw):
        if not item:
            continue
        arxiv_id = normalize_arxiv_id(item)
        if arxiv_id not in ids:
            ids.append(arxiv_id)
    return ids


def text_or_none(parent: ET.Element, path: str) -> str | None:
    node = parent.find(path, ATOM_NS)
    if node is None or node.text is None:
        return None
    return " ".join(node.text.split())


def parse_atom(atom_xml: str, requested_id: str) -> dict:
    root = ET.fromstring(atom_xml)
    entry = root.find("atom:entry", ATOM_NS)
    if entry is None:
        raise ValueError("arXiv API response did not contain an entry")

    abs_url = text_or_none(entry, "atom:id")
    versioned_arxiv_id = requested_id
    if abs_url and "/abs/" in abs_url:
        versioned_arxiv_id = normalize_arxiv_id(abs_url.rsplit("/abs/", 1)[1])

    pdf_url = None
    for link in entry.findall("atom:link", ATOM_NS):
        if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
            pdf_url = link.attrib.get("href")
            break

    primary = entry.find("arxiv:primary_category", ATOM_NS)
    categories = [
        cat.attrib["term"]
        for cat in entry.findall("atom:category", ATOM_NS)
        if cat.attrib.get("term")
    ]

    return {
        "requested_id": requested_id,
        "arxiv_id": base_arxiv_id(versioned_arxiv_id),
        "versioned_arxiv_id": versioned_arxiv_id,
        "title": text_or_none(entry, "atom:title"),
        "summary": text_or_none(entry, "atom:summary"),
        "authors": [
            name.text.strip()
            for name in entry.findall("atom:author/atom:name", ATOM_NS)
            if name.text and name.text.strip()
        ],
        "published": text_or_none(entry, "atom:published"),
        "updated": text_or_none(entry, "atom:updated"),
        "primary_category": primary.attrib.get("term") if primary is not None else None,
        "categories": categories,
        "abs_url": abs_url,
        "pdf_url": pdf_url,
    }


def fetch_one(arxiv_id: str, offline: bool) -> tuple[dict | None, dict | None]:
    if offline:
        return None, {"arxiv_id": arxiv_id, "error": "offline mode"}

    result = subprocess.run(
        [sys.executable, str(ARXIV_FETCH), arxiv_id, "--metadata-only"],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return (
            None,
            {
                "arxiv_id": arxiv_id,
                "error": result.stderr.strip() or "metadata fetch failed",
                "returncode": result.returncode,
            },
        )

    try:
        metadata = parse_atom(result.stdout, arxiv_id)
    except (ET.ParseError, ValueError) as exc:
        return None, {"arxiv_id": arxiv_id, "error": str(exc)}

    return metadata, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch arXiv metadata for lecture refs.")
    parser.add_argument("--refs-json", type=Path, help="Reference JSON from extract_refs.py")
    parser.add_argument("--ids", help="Comma or whitespace separated arXiv IDs/URLs")
    parser.add_argument("--output-json", type=Path, required=True, help="Metadata JSON to write")
    parser.add_argument("--offline", action="store_true", help="Only use cached output data")
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=1.0,
        help="Delay between uncached arXiv API requests",
    )
    args = parser.parse_args(argv)

    ids = parse_id_list(args.ids)
    if args.refs_json:
        for arxiv_id in ids_from_refs(args.refs_json):
            if arxiv_id not in ids:
                ids.append(arxiv_id)
    if not ids:
        parser.error("provide --ids and/or --refs-json with arXiv references")

    if args.output_json.is_file() and args.offline:
        print(f"Reusing metadata: {args.output_json}")
        return 0

    papers: list[dict] = []
    errors: list[dict] = []
    for index, arxiv_id in enumerate(ids):
        metadata, error = fetch_one(arxiv_id, offline=args.offline)
        if metadata:
            papers.append(metadata)
        if error:
            errors.append(error)
        if index != len(ids) - 1 and args.sleep_seconds > 0 and not args.offline:
            time.sleep(args.sleep_seconds)

    output = {
        "generated_by": str(Path(__file__).relative_to(REPO_ROOT)),
        "source_refs_json": str(args.refs_json) if args.refs_json else None,
        "requested_ids": ids,
        "count": len(papers),
        "papers": papers,
        "errors": errors,
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(output, indent=2, sort_keys=True), encoding="utf-8")

    print(f"Saved metadata for {len(papers)}/{len(ids)} arXiv IDs to {args.output_json}")
    if errors:
        print(f"Errors: {len(errors)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
