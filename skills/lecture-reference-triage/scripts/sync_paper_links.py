#!/usr/bin/env python3
"""Sync assignment PAPER_LINKS.md from a lecture triage file."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]

FIELD_RE = re.compile(r"^([A-Za-z][A-Za-z /-]*):\s*(.*)$")


@dataclass
class PaperEntry:
    title: str
    tier: str
    source: str | None = None
    fields: dict[str, str] = field(default_factory=dict)


def rel(path: Path, start: Path = REPO_ROOT) -> str:
    try:
        return str(path.relative_to(start))
    except ValueError:
        return str(path)


def canonical_tier(heading: str) -> str | None:
    normalized = heading.strip().lower()
    if normalized == "core":
        return "Core"
    if normalized == "skim":
        return "Skim"
    return None


def first_markdown_url(value: str) -> str | None:
    match = re.search(r"\]\(([^)]+)\)", value)
    return match.group(1) if match else None


def parse_triage_entries(path: Path) -> list[PaperEntry]:
    text = path.read_text(encoding="utf-8")
    entries: list[PaperEntry] = []
    current_tier: str | None = None
    current: PaperEntry | None = None
    current_field: str | None = None

    def finish() -> None:
        if current:
            entries.append(current)

    for line in text.splitlines():
        if line.startswith("## "):
            finish()
            current = None
            current_field = None
            current_tier = canonical_tier(line[3:].strip())
            continue
        if line.startswith("### ") and current_tier:
            finish()
            current = PaperEntry(title=line[4:].strip(), tier=current_tier)
            current_field = None
            continue
        if not current:
            continue

        match = FIELD_RE.match(line)
        if match:
            current_field = match.group(1).strip()
            value = match.group(2).strip()
            current.fields[current_field] = value
            if current_field.lower() == "source":
                current.source = first_markdown_url(value) or value or current.source
            continue
        if current_field and line.strip():
            previous = current.fields.get(current_field, "")
            current.fields[current_field] = (previous + "\n" + line.strip()).strip()

    finish()
    return entries


def lecture_label(triage_md: Path) -> str:
    match = re.search(r"lecture_(\d+)_papers\.md$", triage_md.name)
    if match:
        return f"Lecture {int(match.group(1)):02d}"
    return triage_md.stem.replace("_", " ").title()


def block_bounds(text: str, heading: str) -> tuple[int, int] | None:
    pattern = re.compile(rf"^## {re.escape(heading)}\s*$", re.M)
    match = pattern.search(text)
    if not match:
        return None
    next_match = re.search(r"^##\s+", text[match.end():], re.M)
    if next_match:
        return match.start(), match.end() + next_match.start()
    return match.start(), len(text)


def clean_value(value: str | None, fallback: str = "") -> str:
    if not value:
        return fallback
    return value.strip()


def source_display(url: str | None) -> str:
    if not url:
        return ""
    host = urlparse(url).hostname or url
    return f"[{host}]({url})"


def parse_existing_statuses(text: str) -> dict[str, list[str]]:
    statuses: dict[str, list[str]] = {}
    current_title: str | None = None
    in_status = False
    current_lines: list[str] = []

    def finish() -> None:
        nonlocal current_lines
        if current_title and current_lines:
            statuses[current_title] = current_lines
        current_lines = []

    for line in text.splitlines():
        if line.startswith("### "):
            finish()
            current_title = line[4:].strip()
            in_status = False
            continue
        if line.startswith("## "):
            finish()
            current_title = None
            in_status = False
            continue
        if not current_title:
            continue
        if line.strip() == "Status:":
            in_status = True
            current_lines = []
            continue
        if in_status:
            if line.startswith("- ["):
                current_lines.append(line)
            elif not line.strip():
                finish()
                in_status = False
    finish()
    return statuses


def build_block(
    entries: list[PaperEntry],
    triage_md: Path,
    assignment_dir: Path,
    existing_statuses: dict[str, list[str]],
) -> str:
    heading = lecture_label(triage_md)
    triage_rel = rel(triage_md, assignment_dir)
    lines = [f"## From {heading}", ""]
    if not entries:
        lines.extend(["*(No Core or Skim papers synced from this lecture.)*", ""])
        return "\n".join(lines)

    for entry in entries:
        why = clean_value(
            entry.fields.get("Relevance")
            or entry.fields.get("Assignment relevance")
            or entry.fields.get("Reason")
            or entry.fields.get("One-line thesis"),
            "Relevant to this assignment's reading queue.",
        )
        task = clean_value(entry.fields.get("Assignment task"), "TBD")
        likely_files = clean_value(entry.fields.get("Likely files affected"), "TBD")
        status_lines = existing_statuses.get(
            entry.title,
            [
                "- [ ] unread",
                "- [ ] skimmed",
                "- [ ] deep-read",
                "- [ ] implementation implications extracted",
            ],
        )
        lines.extend(
            [
                f"### {entry.title}",
                "",
                "Source triage:",
                f"- `{triage_rel}`",
                "",
                "Source paper:",
                f"- {source_display(entry.source)}" if entry.source else "-",
                "",
                "Tier:",
                f"- {entry.tier}",
                "",
                "Why relevant:",
                why,
                "",
                "Assignment task:",
                task,
                "",
                "Likely files affected:",
                likely_files,
                "",
                "Status:",
                *status_lines,
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def update_paper_links(path: Path, heading: str, new_block: str) -> str:
    old = path.read_text(encoding="utf-8") if path.is_file() else "# Assignment Paper Links\n\n"
    if not old.strip():
        old = "# Assignment Paper Links\n\n"
    bounds = block_bounds(old, f"From {heading}")
    if bounds:
        start, end = bounds
        prefix = old[:start].rstrip() + "\n\n"
        suffix = old[end:].lstrip()
        return prefix + new_block.rstrip() + ("\n\n" + suffix if suffix else "\n")
    return old.rstrip() + "\n\n" + new_block.rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync assignment PAPER_LINKS.md from lecture triage.")
    parser.add_argument("--triage-md", type=Path, required=True, help="notes/papers/lecture_XX_papers.md")
    parser.add_argument("--assignment", type=Path, required=True, help="Assignment directory")
    parser.add_argument("--output", type=Path, help="Override PAPER_LINKS.md path")
    parser.add_argument("--dry-run", action="store_true", help="Print updated content instead of writing")
    args = parser.parse_args(argv)

    triage_md = args.triage_md if args.triage_md.is_absolute() else REPO_ROOT / args.triage_md
    assignment_dir = args.assignment if args.assignment.is_absolute() else REPO_ROOT / args.assignment
    if not triage_md.is_file():
        raise SystemExit(f"Triage file not found: {rel(triage_md)}")
    if not assignment_dir.is_dir():
        raise SystemExit(f"Assignment directory not found: {rel(assignment_dir)}")

    output = args.output or assignment_dir / "PAPER_LINKS.md"
    entries = parse_triage_entries(triage_md)
    heading = lecture_label(triage_md)
    old_content = output.read_text(encoding="utf-8") if output.is_file() else ""
    block = build_block(entries, triage_md, assignment_dir, parse_existing_statuses(old_content))
    updated = update_paper_links(output, heading, block)

    if args.dry_run:
        print(updated)
        return 0
    output.write_text(updated, encoding="utf-8")
    print(f"Synced {len(entries)} papers to {rel(output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
