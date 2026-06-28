---
name: arxiv-fetch
description: Fetch arXiv metadata and canonical PDF URLs for CS336 lecture triage. Use when the user asks for arXiv ID validation, metadata, abstracts, or a PDF URL. This skill no longer advertises full-text tiered reading.
license: MIT
compatibility: Requires Python 3.11+ and internet access to arxiv.org.
---

# arXiv Fetch

Use the low-level fetcher for a canonical PDF URL or the raw Atom feed, and use the metadata helper when triage needs structured JSON.

## Query To Params

| User request | Script |
|---|---|
| `Get metadata for 2501.11120` | `python3 skills/arxiv-fetch/scripts/fetch_paper_metadata.py --ids 2501.11120 --output-json /tmp/2501.json` |
| `Fetch metadata for lecture refs` | `python3 skills/arxiv-fetch/scripts/fetch_paper_metadata.py --refs-json var/cache/lecture-reference-triage/lecture_01_papers.json --output-json var/cache/lecture-reference-triage/lecture_01_arxiv_metadata.json` |
| `Get the PDF URL for 2501.11120` | `python3 skills/arxiv-fetch/scripts/arxiv_fetch.py 2501.11120` |

## Scripts

### `skills/arxiv-fetch/scripts/arxiv_fetch.py`

Minimal helper with two modes:

- default: print the canonical PDF URL
- `--metadata-only`: print the raw Atom feed XML from the arXiv API

Accepted arguments:

- positional `arxiv_id`
- `--metadata-only`
- `--pdf-url`

### `skills/arxiv-fetch/scripts/fetch_paper_metadata.py`

Deterministic metadata collector for lecture triage.

Accepted arguments:

- `--refs-json` optional: lecture refs JSON
- `--ids` optional: comma or whitespace separated arXiv IDs or URLs
- `--output-json` required: cache file to write
- `--offline` optional: do not fetch from the network
- `--sleep-seconds` optional: delay between uncached requests

## Storage

- Lecture triage metadata lives in `var/cache/lecture-reference-triage/`.
- This skill does not write markdown notes.

## Notes

- Use `fetch_paper_metadata.py` for structured triage input.
- Use `arxiv_fetch.py` only for the raw Atom feed or a canonical PDF URL.
- Keep PDF reading in `skills/pdf` and lecture triage logic in `skills/lecture-reference-triage`.
