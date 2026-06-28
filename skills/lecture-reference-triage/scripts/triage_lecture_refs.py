#!/usr/bin/env python3
"""Orchestrate incremental CS336 lecture reference triage.

This script is intentionally conservative: it extracts and merges context, but
it does not pretend to read papers or make final Core judgments on its own.
Existing manual triage is preserved, and final Core entries require explicit
reading evidence for abstract, introduction, and conclusion.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
EXTRACT_REFS = SCRIPT_DIR / "extract_refs.py"
FETCH_METADATA = REPO_ROOT / "skills" / "arxiv-fetch" / "scripts" / "fetch_paper_metadata.py"
SYNC_PAPER_LINKS = SCRIPT_DIR / "sync_paper_links.py"
CACHE_ROOT = REPO_ROOT / "var" / "cache" / "lecture-reference-triage"

ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5})(?:v\d+)?(?:\.pdf)?")
LECTURE_RE = re.compile(r"(?:lecture|lectures/lecture)[_\s-]*(\d{1,2})(?:\.py)?", re.I)
ASSIGNMENT_NUM_RE = re.compile(r"\bassignment\s*(\d+)\b", re.I)
FIELD_RE = re.compile(r"^([A-Za-z][A-Za-z /-]*):\s*(.*)$")


@dataclass
class ExistingEntry:
    title: str
    tier: str
    url: str | None = None
    citation_key: str | None = None
    fields: dict[str, str] = field(default_factory=dict)
    evidence: dict[str, bool] = field(default_factory=dict)
    reason: str | None = None
    status: str | None = None

    @property
    def key(self) -> str:
        return stable_key(self.url, self.title)

    def evidence_complete(self) -> bool:
        return all(self.evidence.get(name, False) for name in ("abstract", "introduction", "conclusion"))


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def normalize_lecture_id(number: str | int) -> str:
    return f"lecture_{int(number):02d}"


def resolve_lecture(explicit: str) -> Path:
    value = explicit
    direct = Path(value)
    if direct.suffix == ".py":
        path = direct if direct.is_absolute() else REPO_ROOT / direct
        if path.is_file():
            return path

    match = LECTURE_RE.search(value)
    if not match:
        raise SystemExit(
            "Could not resolve a lecture. Use a selector like 'lecture 1', 'lecture_01', or 'lectures/lecture_01.py'."
        )
    lecture_id = normalize_lecture_id(match.group(1))
    path = REPO_ROOT / "lectures" / f"{lecture_id}.py"
    if not path.is_file():
        available = ", ".join(p.stem for p in sorted((REPO_ROOT / "lectures").glob("lecture_*.py")))
        raise SystemExit(f"Missing {rel(path)}. Available lecture files: {available}")
    return path


def resolve_assignment(explicit: str | None) -> Path | None:
    if not explicit:
        return None
    value = explicit
    num_match = ASSIGNMENT_NUM_RE.fullmatch(value)
    if num_match and value.lower().startswith("assignment") and "-" not in value and "_" not in value:
        prefix = f"assignment{int(num_match.group(1))}-"
        matches = sorted(p for p in REPO_ROOT.glob(f"{prefix}*") if p.is_dir())
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise SystemExit("Assignment alias is ambiguous: " + ", ".join(rel(p) for p in matches))
    path = Path(value)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.is_dir():
        raise SystemExit(f"Assignment directory not found: {rel(path)}")
    return path


def stable_key(url: str | None, title: str | None) -> str:
    arxiv_id = extract_arxiv_id(url)
    if arxiv_id:
        return f"arxiv:{arxiv_id}"
    if url:
        return f"url:{url.rstrip('/')}"
    normalized_title = " ".join((title or "").lower().split())
    return f"title:{normalized_title}"


def ref_key(ref: dict) -> str:
    return stable_key(ref.get("url"), ref.get("title") or ref.get("source_value"))


def extract_arxiv_id(url: str | None) -> str | None:
    if not url:
        return None
    match = ARXIV_RE.search(url)
    return match.group(1) if match else None


def lecture_paths(lecture_path: Path, output_md: Path | None) -> tuple[Path, Path, Path]:
    lecture_id = lecture_path.stem
    refs_json = CACHE_ROOT / f"{lecture_id}_papers.json"
    metadata_json = CACHE_ROOT / f"{lecture_id}_arxiv_metadata.json"
    triage_md = output_md or REPO_ROOT / "notes" / "papers" / f"{lecture_id}_papers.md"
    return refs_json, metadata_json, triage_md


def should_refresh_refs(lecture_path: Path, refs_json: Path, force: bool) -> bool:
    if force or not refs_json.is_file():
        return True
    return lecture_path.stat().st_mtime > refs_json.stat().st_mtime


def run_extract(lecture_path: Path, refs_json: Path, dry_run: bool) -> Path:
    output_path = refs_json
    tmp_name = None
    if dry_run:
        tmp = tempfile.NamedTemporaryFile(prefix=f"{lecture_path.stem}_", suffix="_papers.json", delete=False)
        tmp.close()
        output_path = Path(tmp.name)
        tmp_name = output_path
    else:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        str(EXTRACT_REFS),
        "--lecture",
        rel(lecture_path),
        "--references",
        "lectures/references.py",
        "--output-json",
        str(output_path),
    ]
    result = subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        if tmp_name:
            tmp_name.unlink(missing_ok=True)
        raise SystemExit(result.stderr.strip() or result.stdout.strip() or "extract_refs.py failed")
    print(result.stdout.strip())
    return output_path


def metadata_ids(refs_json: Path) -> list[str]:
    refs = json.loads(refs_json.read_text(encoding="utf-8"))
    ids: list[str] = []
    for ref in refs:
        arxiv_id = extract_arxiv_id(ref.get("url"))
        if arxiv_id and arxiv_id not in ids:
            ids.append(arxiv_id)
    return ids


def existing_metadata_ids(metadata_json: Path) -> list[str]:
    if not metadata_json.is_file():
        return []
    try:
        data = json.loads(metadata_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    requested_ids = data.get("requested_ids")
    if isinstance(requested_ids, list):
        return [str(item) for item in requested_ids]
    papers = data.get("papers", [])
    ids: list[str] = []
    for paper in papers:
        arxiv_id = paper.get("arxiv_id")
        if arxiv_id and arxiv_id not in ids:
            ids.append(arxiv_id)
    return ids


def run_metadata_fetch(
    refs_json: Path,
    metadata_json: Path,
    refresh: bool,
    offline: bool,
    dry_run: bool,
) -> None:
    ids = metadata_ids(refs_json)
    if metadata_json.is_file() and not refresh:
        if existing_metadata_ids(metadata_json) == ids:
            print(f"Reusing metadata: {rel(metadata_json)}")
            return
    if metadata_json.is_file() and offline:
        print(f"Reusing metadata: {rel(metadata_json)}")
        return
    if dry_run:
        print(f"Dry run: would fetch metadata for {len(ids)} arXiv IDs")
        return

    cmd = [
        sys.executable,
        str(FETCH_METADATA),
        "--refs-json",
        str(refs_json),
        "--output-json",
        str(metadata_json),
    ]
    if offline:
        cmd.append("--offline")
    result = subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=False)
    if result.stdout.strip():
        print(result.stdout.strip())
    if result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr)
    if result.returncode != 0:
        print("Metadata fetch was incomplete; continuing with available metadata.", file=sys.stderr)


def parse_existing_markdown(path: Path) -> dict[str, ExistingEntry]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    entries: dict[str, ExistingEntry] = {}
    parse_heading_entries(text, entries)
    parse_table_entries(text, entries)
    return entries


def canonical_tier(heading: str) -> str | None:
    normalized = heading.strip().lower()
    if normalized == "core":
        return "core"
    if normalized in {"core candidates", "core candidate"}:
        return "core_candidate"
    if normalized == "skim":
        return "skim"
    if normalized in {"reference-only", "reference only"}:
        return "reference_only"
    if normalized in {"unclassified papers", "unclassified"}:
        return "unclassified"
    return None


def parse_heading_entries(text: str, entries: dict[str, ExistingEntry]) -> None:
    current_tier: str | None = None
    current: ExistingEntry | None = None
    current_field: str | None = None

    def finish() -> None:
        if current:
            if "Reason" in current.fields and not current.reason:
                current.reason = current.fields["Reason"].strip()
            if "Status" in current.fields and not current.status:
                current.status = current.fields["Status"].strip()
            entries[current.key] = current

    for line in text.splitlines():
        if line.startswith("## "):
            finish()
            current = None
            current_field = None
            current_tier = canonical_tier(line[3:].strip())
            continue
        if line.startswith("### ") and current_tier:
            finish()
            title = line[4:].strip()
            current = ExistingEntry(title=title, tier=current_tier)
            current_field = None
            continue
        if not current:
            continue

        field_match = FIELD_RE.match(line)
        if field_match:
            current_field = field_match.group(1).strip()
            value = field_match.group(2).strip()
            current.fields[current_field] = value
            if current_field.lower() == "source":
                current.url = first_markdown_url(value) or value or current.url
            elif current_field.lower() == "citation key":
                current.citation_key = value.strip("`")
            elif current_field.lower() == "status":
                current.status = value
            elif current_field.lower() == "reason":
                current.reason = value
            continue

        stripped = line.strip()
        if stripped.startswith("- ["):
            checked = stripped.startswith("- [x]") or stripped.startswith("- [X]")
            lower = stripped.lower()
            for name in ("abstract", "introduction", "conclusion"):
                if name in lower:
                    current.evidence[name] = checked
        elif current_field and stripped:
            previous = current.fields.get(current_field, "")
            current.fields[current_field] = (previous + "\n" + stripped).strip()

    finish()


def parse_table_entries(text: str, entries: dict[str, ExistingEntry]) -> None:
    current_tier: str | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current_tier = canonical_tier(line[3:].strip())
            continue
        if not current_tier or not line.startswith("|") or line.startswith("|---"):
            continue
        if "Paper |" in line or "Reference |" in line or "Tier |" in line:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not cells:
            continue
        title, url = title_url_from_cell(cells[0])
        if not title:
            continue
        entry = ExistingEntry(title=title, tier=current_tier, url=url)
        if len(cells) > 1:
            entry.citation_key = cells[1].strip("`")
            entry.fields["Citation key"] = entry.citation_key
        if len(cells) > 2:
            entry.reason = cells[2]
            entry.fields["Reason"] = cells[2]
        if len(cells) > 3:
            entry.status = cells[3]
            entry.fields["Status"] = cells[3]
        entries.setdefault(entry.key, entry)


def first_markdown_url(value: str) -> str | None:
    match = re.search(r"\]\(([^)]+)\)", value)
    return match.group(1) if match else None


def title_url_from_cell(value: str) -> tuple[str | None, str | None]:
    match = re.search(r"\[([^\]]+)\]\(([^)]+)\)", value)
    if match:
        return match.group(1), match.group(2)
    cleaned = re.sub(r"[*_`]", "", value).strip()
    return (cleaned or None), None


def read_metadata(metadata_json: Path) -> dict[str, dict]:
    if not metadata_json.is_file():
        return {}
    try:
        data = json.loads(metadata_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return {paper.get("arxiv_id"): paper for paper in data.get("papers", []) if paper.get("arxiv_id")}


def paper_title(ref: dict, metadata: dict[str, dict]) -> str:
    arxiv_id = extract_arxiv_id(ref.get("url"))
    meta_title = metadata.get(arxiv_id, {}).get("title") if arxiv_id else None
    return ref.get("title") or meta_title or ref.get("source_value") or ref.get("url") or "Untitled"


def short_authors(authors) -> str:
    if not authors:
        return ""
    if isinstance(authors, list):
        return ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
    return str(authors)


def short_domain(url: str | None) -> str:
    if not url:
        return ""
    return urlparse(url).hostname or url


def build_entry_lines(ref: dict, metadata: dict[str, dict], existing: ExistingEntry | None, tier: str) -> list[str]:
    title = existing.title if existing else paper_title(ref, metadata)
    url = (existing.url if existing else None) or ref.get("url")
    arxiv_id = extract_arxiv_id(url)
    meta = metadata.get(arxiv_id, {}) if arxiv_id else {}
    lines = [f"### {title}", ""]
    if url:
        lines.append(f"Source: [{short_domain(url)}]({url})")
    citation_key = (
        (existing.citation_key if existing else None)
        or ref.get("variable_name")
        or ref.get("source_value")
        or ""
    )
    if citation_key:
        lines.append(f"Citation key: `{citation_key}`")
    authors = ref.get("authors") or meta.get("authors")
    if authors:
        lines.append(f"Authors: {short_authors(authors)}")
    date = ref.get("date") or (meta.get("published") or "")[:10]
    if date:
        lines.append(f"Date: {date}")
    if ref.get("organization"):
        lines.append(f"Org: {ref['organization']}")
    if ref.get("context"):
        lines.append(f"Lecture context: {ref['context']}")
    if ref.get("section"):
        lines.append(f"Section: `{ref['section']}`")

    fields = existing.fields if existing else {}
    if tier == "core":
        append_field(lines, "Reason", fields.get("Reason") or existing_reason(existing))
        append_field(lines, "Concept", fields.get("Concept"))
        append_field(lines, "Relevance", fields.get("Relevance") or fields.get("Assignment relevance"))
        append_field(lines, "Suggested reading", fields.get("Suggested reading") or "Deep read method/results next.")
        append_evidence(lines, existing, default_complete=True)
        status = fields.get("Status") or existing_status(existing) or "triaged after abstract/introduction/conclusion; deep-read pending"
        lines.append(f"Status: {status}")
    elif tier == "core_candidate":
        append_field(lines, "Reason", fields.get("Reason") or existing_reason(existing) or "Likely relevant; needs reading evidence before final Core.")
        append_field(lines, "Concept", fields.get("Concept"))
        append_field(lines, "Relevance", fields.get("Relevance") or fields.get("Assignment relevance"))
        append_field(lines, "Suggested reading", fields.get("Suggested reading") or "Read abstract, introduction, and conclusion.")
        append_evidence(lines, existing, default_complete=False)
        lines.append(f"Status: {fields.get('Status') or existing_status(existing) or 'core candidate; evidence needed'}")
    elif tier == "skim":
        append_field(lines, "One-line thesis", fields.get("One-line thesis") or fields.get("Reason") or existing_reason(existing))
        append_field(lines, "Relevance", fields.get("Relevance") or fields.get("Assignment relevance"))
        lines.append(f"Status: {fields.get('Status') or existing_status(existing) or 'unread'}")
    else:
        append_field(lines, "Reason", fields.get("Reason") or existing_reason(existing))
        lines.append(f"Status: {fields.get('Status') or existing_status(existing) or 'needs triage'}")
    lines.append("")
    return lines


def append_field(lines: list[str], label: str, value: str | None) -> None:
    if value:
        lines.append(f"{label}: {value}")
    else:
        lines.append(f"{label}:")


def append_evidence(lines: list[str], existing: ExistingEntry | None, default_complete: bool) -> None:
    evidence = existing.evidence if existing else {}
    lines.append("Reading evidence:")
    for label, key in (("Abstract", "abstract"), ("Introduction", "introduction"), ("Conclusion", "conclusion")):
        checked = evidence.get(key, default_complete)
        marker = "x" if checked else " "
        lines.append(f"- [{marker}] {label}")


def existing_reason(existing: ExistingEntry | None) -> str | None:
    return existing.reason if existing else None


def existing_status(existing: ExistingEntry | None) -> str | None:
    return existing.status if existing else None


def bucket_refs(refs: list[dict], existing: dict[str, ExistingEntry]) -> dict[str, list[tuple[dict, ExistingEntry | None]]]:
    buckets: dict[str, list[tuple[dict, ExistingEntry | None]]] = {
        "core": [],
        "core_candidate": [],
        "skim": [],
        "reference_only": [],
        "unclassified": [],
    }
    for ref in refs:
        if ref.get("ref_type") != "paper":
            continue
        entry = existing.get(ref_key(ref))
        if not entry:
            buckets["unclassified"].append((ref, None))
            continue
        if entry.tier == "core" and entry.evidence_complete():
            buckets["core"].append((ref, entry))
        elif entry.tier == "core":
            buckets["core_candidate"].append((ref, entry))
        elif entry.tier in buckets:
            buckets[entry.tier].append((ref, entry))
        else:
            buckets["unclassified"].append((ref, entry))
    return buckets


def nonpaper_refs(refs: list[dict], ref_type: str) -> list[dict]:
    return [ref for ref in refs if ref.get("ref_type") == ref_type]


def markdown_link(title: str, url: str | None) -> str:
    return f"[{title}]({url})" if url else title


def write_triage_markdown(
    refs: list[dict],
    metadata: dict[str, dict],
    existing: dict[str, ExistingEntry],
    lecture_path: Path,
    assignment_path: Path | None,
    output_md: Path,
    dry_run: bool,
) -> None:
    buckets = bucket_refs(refs, existing)
    articles = nonpaper_refs(refs, "article")
    social_posts = nonpaper_refs(refs, "social_post")
    videos = nonpaper_refs(refs, "video")
    datasets = nonpaper_refs(refs, "dataset")

    lines: list[str] = [
        f"# {lecture_path.stem.replace('_', ' ').title()} Papers",
        "",
        "## Triage Context",
        "",
        f"Mode: {'assignment-specific' if assignment_path else 'lecture-level'}",
        f"Lecture: {rel(lecture_path)}",
        f"Assignment: {rel(assignment_path) if assignment_path else ''}",
        "Relevant tasks:",
        "Relevant files: var/cache/lecture-reference-triage/*.json; notes/papers/*.md",
        "",
        "## Summary",
        "",
        "| Tier | Count | Purpose |",
        "|---|---:|---|",
        f"| Core | {len(buckets['core'])} | Deep read |",
        f"| Core candidates | {len(buckets['core_candidate'])} | Needs evidence before Core |",
        f"| Skim | {len(buckets['skim'])} | Skim |",
        f"| Reference-only | {len(buckets['reference_only'])} | Archive |",
        f"| Unclassified | {len(buckets['unclassified'])} | Needs triage |",
        "",
    ]

    section_specs = [
        ("Core", "core"),
        ("Core Candidates", "core_candidate"),
        ("Skim", "skim"),
        ("Reference-only", "reference_only"),
        ("Unclassified Papers", "unclassified"),
    ]
    for heading, bucket in section_specs:
        lines.extend([f"## {heading}", ""])
        entries = buckets[bucket]
        if entries:
            if bucket == "reference_only":
                for ref, entry in entries:
                    title = entry.title if entry else paper_title(ref, metadata)
                    reason = existing_reason(entry) or ref.get("context") or "Archive for later."
                    lines.append(f"- {markdown_link(title, ref.get('url'))} - {reason}")
                lines.append("")
            else:
                for ref, entry in entries:
                    lines.extend(build_entry_lines(ref, metadata, entry, bucket))
        else:
            lines.extend(["*(None)*", ""])

    write_nonpaper_section(lines, "Articles & Blog Posts", articles)
    write_nonpaper_section(lines, "Social Posts", social_posts)
    write_nonpaper_section(lines, "Videos", videos)
    write_nonpaper_section(lines, "Datasets", datasets)

    content = "\n".join(lines).rstrip() + "\n"
    if dry_run:
        print(content)
        return
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(content, encoding="utf-8")
    print(f"Saved triage Markdown to {rel(output_md)}")


def write_nonpaper_section(lines: list[str], heading: str, refs: list[dict]) -> None:
    if not refs:
        return
    lines.extend([f"## {heading}", ""])
    for ref in refs:
        title = ref.get("title") or short_domain(ref.get("url")) or ref.get("source_value") or "(untitled)"
        context = f" - {ref['context']}" if ref.get("context") else ""
        lines.append(f"- {markdown_link(title, ref.get('url'))}{context}")
    lines.append("")


def maybe_sync_links(triage_md: Path, assignment_path: Path | None, dry_run: bool) -> None:
    if not assignment_path:
        return
    cmd = [
        sys.executable,
        str(SYNC_PAPER_LINKS),
        "--triage-md",
        str(triage_md),
        "--assignment",
        str(assignment_path),
    ]
    if dry_run:
        cmd.append("--dry-run")
    result = subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=False)
    if result.stdout.strip():
        print(result.stdout.strip())
    if result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Incrementally triage CS336 lecture paper references.")
    parser.add_argument("--lecture", required=True, help="Lecture path or selector")
    parser.add_argument("--assignment", help="Assignment directory or alias")
    parser.add_argument("--output-md", type=Path, help="Override triage Markdown path")
    parser.add_argument("--refresh-refs", action="store_true", help="Rerun reference extraction")
    parser.add_argument("--refresh-metadata", action="store_true", help="Refresh arXiv metadata")
    parser.add_argument("--ignore-existing", action="store_true", help="Do not reuse existing Markdown triage context")
    parser.add_argument("--offline", action="store_true", help="Only use cached metadata when fetching")
    parser.add_argument("--dry-run", action="store_true", help="Print Markdown instead of writing files")
    parser.add_argument("--sync-paper-links", action="store_true", help="Sync assignment PAPER_LINKS.md after triage")
    args = parser.parse_args(argv)

    lecture_path = resolve_lecture(args.lecture)
    assignment_path = resolve_assignment(args.assignment)
    refs_json, metadata_json, triage_md = lecture_paths(lecture_path, args.output_md)

    existing = {} if args.ignore_existing else parse_existing_markdown(triage_md)
    if existing:
        print(f"Loaded existing triage context from {rel(triage_md)} ({len(existing)} entries)")

    if should_refresh_refs(lecture_path, refs_json, args.refresh_refs):
        refs_source = run_extract(lecture_path, refs_json, args.dry_run)
    else:
        refs_source = refs_json
        print(f"Reusing extracted refs: {rel(refs_json)}")

    run_metadata_fetch(refs_source, metadata_json, args.refresh_metadata, args.offline, args.dry_run)

    refs = json.loads(refs_source.read_text(encoding="utf-8"))
    metadata = read_metadata(metadata_json)
    write_triage_markdown(
        refs,
        metadata,
        existing,
        lecture_path,
        assignment_path,
        triage_md,
        args.dry_run,
    )

    if args.sync_paper_links:
        if args.dry_run:
            print("Dry run: skipping PAPER_LINKS sync because triage Markdown was not written.")
        elif assignment_path:
            maybe_sync_links(triage_md, assignment_path, dry_run=False)
        else:
            print("Skipping PAPER_LINKS sync: no assignment was resolved.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
