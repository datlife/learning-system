#!/usr/bin/env python3
"""Extract and resolve references from CS336 lecture files.

This script parses lecture_*.py files using the Python AST to find all
link(), article_link(), post_link(), and video_link() calls. It:

1. Categorizes each reference by type (paper, article, social_post, video,
   course_link, tool, dataset)
2. Resolves variable references through references.py for full metadata
3. Extracts surrounding lecture context (the text() call on the same line
   or immediately before) to capture *why* the reference was mentioned
4. Filters out course infrastructure links (GitHub assignment repos,
   course website, leaderboards, interactive tools, Google Docs)
5. Outputs structured JSON and an unclassified Markdown inventory

Usage:
    python3 skills/lecture-reference-triage/scripts/extract_refs.py \
      --lecture lectures/lecture_01.py \
      --references lectures/references.py \
      --output-md notes/papers/lecture_01_papers.md \
      --output-json var/cache/lecture-reference-triage/lecture_01_papers.json
"""

import ast
import os
import sys
import json
import re
import argparse
import importlib.util
import types
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# URL classification helpers
# ---------------------------------------------------------------------------

ARXIV_PATTERN = re.compile(
    r"arxiv\.org/(abs|pdf)/(\d{4}\.\d{4,5})(v\d+)?(\.pdf)?$"
)


def extract_arxiv_id(url: str) -> str | None:
    """Extract the bare arXiv ID (e.g., '1706.03762') from a URL."""
    match = ARXIV_PATTERN.search(url or "")
    if match:
        return match.group(2)
    return None

COURSE_LINK_PATTERNS = [
    re.compile(r"github\.com/stanford-cs336/"),
    re.compile(r"stanford-cs336\.github\.io/"),
    re.compile(r"docs\.google\.com/"),
    re.compile(r"tiktokenizer\.vercel\.app"),
    re.compile(r"cgoe\.stanford\.edu"),
]

SOCIAL_DOMAINS = {"x.com", "twitter.com"}

VIDEO_DOMAINS = {"youtube.com", "www.youtube.com", "youtu.be"}

WIKI_DOMAINS = {"en.wikipedia.org", "meta.wikimedia.org"}

DATASET_PATTERNS = [
    re.compile(r"huggingface\.co/(datasets|spaces)/"),
    re.compile(r"paperswithcode\.com/dataset/"),
]


def classify_url(url: str, func_name: str) -> str:
    """Return a reference type string for the given URL and call function.

    Types: paper, article, social_post, video, course_link, tool,
           dataset, wiki, book_resource
    """
    if not url:
        return "unknown"

    parsed = urlparse(url)
    domain = parsed.hostname or ""

    # Course infrastructure
    for pat in COURSE_LINK_PATTERNS:
        if pat.search(url):
            return "course_link"

    # ArXiv papers
    if ARXIV_PATTERN.search(url):
        return "paper"

    # Known paper hosts
    paper_domains = {
        "www.jmlr.org", "proceedings.mlr.press", "aclanthology.org",
        "cdn.openai.com", "research.nvidia.com",
    }
    paper_extensions = url.endswith(".pdf") and ("arxiv" in url or any(d in url for d in paper_domains))
    if domain in paper_domains or paper_extensions:
        return "paper"
    if url.endswith(".pdf") and ("paper" in url.lower() or "report" in url.lower()):
        return "paper"
    # Catch-all PDF heuristic for academic papers
    if url.endswith(".pdf"):
        return "paper"

    # Social posts
    if domain in SOCIAL_DOMAINS:
        return "social_post"

    # Videos
    if domain in VIDEO_DOMAINS:
        return "video"
    if func_name == "video_link":
        return "video"

    # Datasets
    for pat in DATASET_PATTERNS:
        if pat.search(url):
            return "dataset"

    # Wiki
    if domain in WIKI_DOMAINS:
        return "wiki"

    # Function-based hints
    if func_name == "post_link":
        return "article"  # blog posts etc.
    if func_name == "article_link":
        return "article"

    # Known blog / report domains
    blog_patterns = [
        "blog", "substack", "medium.com", "wordpress",
        "readthedocs", ".io/", "baseten.co",
    ]
    if any(p in url.lower() for p in blog_patterns):
        return "article"

    # HuggingFace model pages, org pages
    if "huggingface.co" in url:
        return "dataset"

    # Company product pages used as reference
    if any(d in domain for d in ["minimax.io", "mimo.xiaomi.com", "ai.meta.com", "qwen.ai"]):
        return "article"

    return "article"


def is_course_noise(ref: dict) -> bool:
    """Return True if this reference is course infrastructure noise."""
    if ref["ref_type"] == "course_link":
        return True
    if ref["ref_type"] == "wiki":
        return True
    # Interactive tools, tokenizer vocab links, etc.
    url = ref.get("url") or ""
    if "tiktokenizer" in url:
        return True
    if "smoltalk/viewer" in url:
        return True
    if "SWE-rebench" in url:
        return True
    return False


# ---------------------------------------------------------------------------
# AST extraction
# ---------------------------------------------------------------------------

def extract_line_map(source: str) -> dict[int, str]:
    """Build a map from line number to source text."""
    lines = source.split("\n")
    return {i + 1: line for i, line in enumerate(lines)}


def get_context_text(line_map: dict[int, str], lineno: int) -> str | None:
    """Extract the text() string argument from the same line or preceding line.

    Handles patterns like:
        text("Some context "), link(ref)
        text("Context"), link(ref)
    and on the previous line:
        text("Context")
        link(ref)
    """
    for offset in [0, -1]:
        target_line = lineno + offset
        line = line_map.get(target_line, "")
        # Extract text("...") content from the line
        match = re.search(r'text\(\s*["\'](.+?)["\']', line)
        if match:
            ctx = match.group(1).strip().rstrip(",").strip()
            if ctx:
                return ctx
    return None


def parse_lecture_links(lecture_path: str) -> list[dict]:
    """Parse a lecture file and extract all link/article_link/post_link/video_link calls."""
    with open(lecture_path, "r", encoding="utf-8") as f:
        source = f.read()

    tree = ast.parse(source)
    line_map = extract_line_map(source)
    extracted = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Name):
            continue

        func_name = node.func.id
        if func_name not in ("link", "article_link", "post_link", "video_link"):
            continue

        lineno = node.lineno
        context = get_context_text(line_map, lineno)

        # Also find the enclosing function name for section context
        entry = {
            "func": func_name,
            "type": None,
            "value": None,
            "url": None,
            "title": None,
            "lineno": lineno,
            "context": context,
        }

        if node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                entry["type"] = "literal"
                entry["value"] = arg.value
            elif isinstance(arg, ast.Name):
                entry["type"] = "variable"
                entry["value"] = arg.id

        # Handle keyword arguments (link(title=..., url=...))
        kw_url = None
        kw_title = None
        for kw in node.keywords:
            if kw.arg == "url" and isinstance(kw.value, ast.Constant):
                kw_url = kw.value.value
            elif kw.arg == "title" and isinstance(kw.value, ast.Constant):
                kw_title = kw.value.value

        if kw_url:
            entry["type"] = "kwargs"
            entry["url"] = kw_url
            entry["title"] = kw_title

        # Skip entries where we couldn't resolve to a URL/variable
        # (e.g., link(Tokenizer) referencing a class, or link(url=fn_call()))
        if entry["type"] is not None:
            extracted.append(entry)

    # Find enclosing function names for section context
    _annotate_sections(tree, extracted)

    return extracted


def _annotate_sections(tree: ast.AST, entries: list[dict]):
    """Add 'section' field to each entry based on enclosing function."""
    # Collect function defs with their line ranges
    functions = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            end = getattr(node, "end_lineno", node.lineno + 1000)
            functions.append((node.lineno, end, node.name))

    functions.sort()

    for entry in entries:
        lineno = entry["lineno"]
        section = None
        for start, end, name in functions:
            if start <= lineno <= end:
                section = name
        entry["section"] = section


# ---------------------------------------------------------------------------
# Reference resolution
# ---------------------------------------------------------------------------

def import_references_module(references_path: str):
    """Dynamically import references.py."""
    _install_edtrace_stub_if_missing()
    module_name = "references_dynamic"
    spec = importlib.util.spec_from_file_location(module_name, references_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class _FallbackReference:
    """Small edtrace.Reference stand-in for offline metadata extraction."""

    def __init__(
        self,
        title=None,
        date=None,
        authors=None,
        url=None,
        organization=None,
        notes=None,
        **kwargs,
    ):
        self.title = title
        self.date = date
        self.authors = authors
        self.url = url
        self.organization = organization
        self.notes = notes
        for key, value in kwargs.items():
            setattr(self, key, value)


def _fallback_url_reference(url, **kwargs):
    return _FallbackReference(url=url, **kwargs)


def _install_edtrace_stub_if_missing():
    """Let references.py load without the lecture rendering dependency."""
    try:
        import edtrace  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    stub = types.ModuleType("edtrace")
    stub.Reference = _FallbackReference
    stub.url_reference = _fallback_url_reference
    sys.modules.setdefault("edtrace", stub)


def resolve_references(raw_links: list[dict], references_module) -> list[dict]:
    """Resolve raw link entries into full reference records."""
    resolved_list = []
    seen_keys = set()

    for item in raw_links:
        resolved = {
            "func": item["func"],
            "title": item.get("title"),
            "authors": None,
            "date": None,
            "url": item.get("url"),
            "organization": None,
            "notes": None,
            "ref_type": None,
            "source_type": item["type"],
            "source_value": item.get("value") or item.get("url"),
            "variable_name": item["value"] if item["type"] == "variable" else None,
            "lineno": item["lineno"],
            "context": item.get("context"),
            "section": item.get("section"),
        }

        ref_obj = None
        if item["type"] == "variable":
            ref_obj = getattr(references_module, item["value"], None)
        elif item["type"] == "literal":
            url_str = item["value"]
            resolved["url"] = url_str
            # Try to find a matching Reference by URL
            for attr_name in dir(references_module):
                val = getattr(references_module, attr_name)
                if hasattr(val, "url") and getattr(val, "url") == url_str:
                    ref_obj = val
                    resolved["variable_name"] = attr_name
                    break

        if ref_obj:
            resolved["title"] = getattr(ref_obj, "title", None)
            resolved["authors"] = getattr(ref_obj, "authors", None)
            resolved["date"] = getattr(ref_obj, "date", None)
            resolved["url"] = getattr(ref_obj, "url", None)
            resolved["organization"] = getattr(ref_obj, "organization", None)
            resolved["notes"] = getattr(ref_obj, "notes", None)

        # Classify the URL
        url = resolved["url"] or ""
        resolved["ref_type"] = classify_url(url, resolved["func"])

        # Deduplicate by URL (primary) — merge contexts for aliases
        url_key = resolved["url"]
        if url_key and url_key in seen_keys:
            # Merge context into existing entry
            for existing in resolved_list:
                if existing["url"] == url_key:
                    if resolved.get("context") and resolved["context"] != existing.get("context"):
                        old_ctx = existing.get("context") or ""
                        existing["context"] = f"{old_ctx}; {resolved['context']}"
                    break
        elif url_key:
            seen_keys.add(url_key)
            resolved_list.append(resolved)
        else:
            # No URL — deduplicate by title + source
            fallback_key = (resolved["title"], resolved["source_value"])
            if fallback_key not in seen_keys:
                seen_keys.add(fallback_key)
                resolved_list.append(resolved)

    return resolved_list


# ---------------------------------------------------------------------------
# Tier classification heuristics
# ---------------------------------------------------------------------------

def auto_tier(ref: dict) -> str:
    """Assign a preliminary tier based on reference type and metadata.

    This is a starting point — the agent should refine based on assignment context.
    Returns: 'core', 'skim', or 'reference_only'
    """
    ref_type = ref["ref_type"]

    # Non-paper types go to skim or reference
    if ref_type in ("social_post", "video"):
        return "skim"
    if ref_type in ("article",):
        return "skim"
    if ref_type in ("dataset", "book_resource"):
        return "reference_only"
    if ref_type == "course_link":
        return "reference_only"
    if ref_type == "wiki":
        return "reference_only"

    # Papers: use notes as a signal of importance
    if ref.get("notes"):
        return "skim"  # Has instructor notes = worth a skim at minimum

    return "reference_only"


# ---------------------------------------------------------------------------
# Output formatters
# ---------------------------------------------------------------------------

def format_author_str(authors) -> str:
    if not authors:
        return ""
    if isinstance(authors, list):
        if len(authors) > 2:
            return f"{authors[0]} et al."
        return ", ".join(authors)
    return str(authors)


def write_markdown(resolved: list[dict], output_path: str, lecture_basename: str):
    """Write an unclassified reference inventory scaffold.

    Final Core / Skim / Reference-only decisions require assignment context and,
    for final Core, reading evidence. Keep this helper deliberately neutral so
    it cannot create a misleading final triage artifact.
    """
    papers = [r for r in resolved if r["ref_type"] == "paper" and not is_course_noise(r)]
    articles = [r for r in resolved if r["ref_type"] == "article" and not is_course_noise(r)]
    social_posts = [r for r in resolved if r["ref_type"] == "social_post" and not is_course_noise(r)]
    videos = [r for r in resolved if r["ref_type"] == "video" and not is_course_noise(r)]
    datasets = [r for r in resolved if r["ref_type"] == "dataset" and not is_course_noise(r)]

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(f"# {lecture_basename} Reference Inventory\n\n")
        f.write("This is an extraction scaffold, not final triage. Use ")
        f.write("`triage_lecture_refs.py` plus assignment/lecture context before assigning final tiers.\n\n")

        f.write("## Triage Context\n\n")
        f.write("Mode: unclassified extraction scaffold\n")
        f.write("Assignment:\n")
        f.write("Relevant tasks:\n")
        f.write("Relevant files:\n\n")

        f.write("## Summary\n\n")
        f.write("| Category | Count |\n")
        f.write("|---|---:|\n")
        f.write(f"| Papers | {len(papers)} |\n")
        f.write(f"| Articles/Blog posts | {len(articles)} |\n")
        f.write(f"| Social posts | {len(social_posts)} |\n")
        f.write(f"| Videos | {len(videos)} |\n")
        f.write(f"| Datasets | {len(datasets)} |\n")
        total = len(papers) + len(articles) + len(social_posts) + len(videos) + len(datasets)
        f.write(f"| **Total** | **{total}** |\n\n")

        f.write("## Unclassified Papers\n\n")
        for p in papers:
            _write_paper_detail(f, p, tier="unclassified")
        if not papers:
            f.write("*(None)*\n")
        f.write("\n")

        if articles:
            f.write("---\n\n## Articles & Blog Posts\n\n")
            for a in articles:
                _write_nonpaper_line(f, a)
            f.write("\n")

        # Social posts
        if social_posts:
            f.write("## Social Posts\n\n")
            for s in social_posts:
                _write_nonpaper_line(f, s)
            f.write("\n")

        # Videos
        if videos:
            f.write("## Videos\n\n")
            for v in videos:
                _write_nonpaper_line(f, v)
            f.write("\n")

        # Datasets
        if datasets:
            f.write("## Datasets\n\n")
            for d in datasets:
                _write_nonpaper_line(f, d)
            f.write("\n")

    print(f"Saved Markdown to {output_path}")
    print(f"  Papers: {len(papers)} (unclassified scaffold)")
    print(f"  Articles: {len(articles)}, Social: {len(social_posts)}, Videos: {len(videos)}, Datasets: {len(datasets)}")


def _write_paper_detail(f, p: dict, tier: str):
    """Write a detailed paper entry for Core/Skim sections."""
    title = p["title"] or p["source_value"] or "Untitled"
    f.write(f"### {title}\n\n")
    if p["url"]:
        f.write(f"Source: [{_short_domain(p['url'])}]({p['url']})\n")
    authors = format_author_str(p.get("authors"))
    if authors:
        f.write(f"Authors: {authors}\n")
    if p.get("date"):
        f.write(f"Date: {p['date']}\n")
    if p.get("organization"):
        f.write(f"Org: {p['organization']}\n")
    if p.get("notes"):
        f.write(f"Notes: {p['notes']}\n")
    if p.get("context"):
        f.write(f"Lecture context: {p['context']}\n")
    if p.get("section"):
        f.write(f"Section: `{p['section']}`\n")
    f.write("Reason:\n")
    f.write("Reading evidence:\n")
    f.write("- [ ] Abstract\n")
    f.write("- [ ] Introduction\n")
    f.write("- [ ] Conclusion\n")
    f.write("Status: needs triage\n\n")


def _write_paper_line(f, p: dict):
    """Write a one-line paper entry for Reference-only section."""
    title = p["title"] or p["source_value"] or "Untitled"
    date = f" ({p['date']})" if p.get("date") else ""
    org = f" [{p['organization']}]" if p.get("organization") else ""
    authors = format_author_str(p.get("authors"))
    author_str = f" by {authors}" if authors else ""
    url_str = f" — [Link]({p['url']})" if p.get("url") else ""
    ctx = f" — _{p['context']}_" if p.get("context") else ""
    f.write(f"- **{title}**{date}{org}{author_str}{url_str}{ctx}\n")


def _write_nonpaper_line(f, r: dict):
    """Write a one-line entry for articles, social posts, videos, datasets."""
    title = r.get("title") or ""
    url = r.get("url") or ""
    ctx = r.get("context") or ""

    if title and url:
        line = f"- [{title}]({url})"
    elif url:
        line = f"- [{_short_url(url)}]({url})"
    else:
        line = f"- {title or '(unknown)'}"

    if ctx:
        line += f" — _{ctx}_"
    if r.get("section"):
        line += f" (`{r['section']}`)"
    f.write(line + "\n")


def _short_domain(url: str) -> str:
    parsed = urlparse(url)
    return parsed.hostname or url


def _short_url(url: str) -> str:
    """Shorten a URL for display."""
    # For x.com posts, show a readable form
    if "x.com/" in url or "twitter.com/" in url:
        parts = url.split("/")
        if len(parts) >= 4:
            return f"@{parts[3]} post"
    # For arxiv
    match = ARXIV_PATTERN.search(url)
    if match:
        return f"arxiv:{match.group(2)}"
    # Generic: show domain + last path segment
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    last_seg = path.split("/")[-1] if path else ""
    if last_seg:
        return f"{parsed.hostname}/.../{last_seg}"
    return parsed.hostname or url


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Extract and classify references from CS336 lecture files."
    )
    parser.add_argument("--lecture", required=True, help="Path to lecture_*.py file")
    parser.add_argument("--references", required=True, help="Path to references.py")
    parser.add_argument("--output-json", help="Path to save JSON output")
    parser.add_argument("--output-md", help="Path to save Markdown output")
    parser.add_argument(
        "--include-noise", action="store_true",
        help="Include course links, wiki links etc. in output"
    )
    parser.add_argument(
        "--arxiv-ids", action="store_true",
        help="Output only comma-separated arXiv IDs (for batch fetching)"
    )
    args = parser.parse_args()

    # Load references module
    try:
        references = import_references_module(args.references)
    except Exception as e:
        print(f"Error loading references file: {e}", file=sys.stderr)
        sys.exit(1)

    # Parse and resolve
    raw_links = parse_lecture_links(args.lecture)
    resolved = resolve_references(raw_links, references)

    # Filter noise unless requested
    if not args.include_noise:
        output_refs = [r for r in resolved if not is_course_noise(r)]
    else:
        output_refs = resolved

    # --arxiv-ids: just print arXiv IDs and exit
    if args.arxiv_ids:
        arxiv_ids = []
        for r in output_refs:
            aid = extract_arxiv_id(r.get("url") or "")
            if aid and aid not in arxiv_ids:
                arxiv_ids.append(aid)
        print(",".join(arxiv_ids))
        return

    # Sort: papers first (by date), then articles, then social, then rest
    type_order = {"paper": 0, "article": 1, "social_post": 2, "video": 3, "dataset": 4}
    output_refs.sort(key=lambda x: (
        type_order.get(x["ref_type"], 9),
        x.get("date") or "9999",
        x.get("title") or x.get("source_value") or ""
    ))

    lecture_basename = os.path.basename(args.lecture).replace(".py", "")
    lecture_label = lecture_basename.replace("_", " ").title()

    if args.output_json:
        # Clean up internal fields before saving
        json_refs = []
        for r in output_refs:
            jr = {k: v for k, v in r.items() if not k.startswith("_")}
            json_refs.append(jr)

        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(json_refs, f, indent=2)
        print(f"Saved {len(json_refs)} references to {args.output_json}")

    if args.output_md:
        write_markdown(output_refs, args.output_md, lecture_label)

    if not args.output_json and not args.output_md:
        # Print summary to stdout
        by_type = {}
        for r in output_refs:
            by_type.setdefault(r["ref_type"], []).append(r)

        for rtype, refs in sorted(by_type.items()):
            print(f"\n=== {rtype.upper()} ({len(refs)}) ===")
            for r in refs:
                title = r["title"] or r["source_value"] or r["url"]
                ctx = f"  [{r['context']}]" if r.get("context") else ""
                print(f"  - {title}{ctx}")

    # Print totals
    total = len(output_refs)
    noise = len([r for r in resolved if is_course_noise(r)])
    print(f"\nTotal: {total} references extracted ({noise} course links filtered)")


if __name__ == "__main__":
    main()
