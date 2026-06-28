---
name: lecture-reference-triage
description: Triage CS336 lecture references. Use when the user asks to extract, classify, categorize, prioritize, or update papers from one or more lecture files, including natural language requests like "help me identify important papers for lecture 1". The skill resolves the user query into explicit script flags; the triage script itself does not parse a free-form request.
---

# Lecture Reference Triage

Use this skill to turn a user request into explicit triage parameters, then run the repo scripts.

## Query To Params

Map the user request to `triage_lecture_refs.py` flags before invoking the script.

| User request | Script flags |
|---|---|
| `Triage lecture 1` | `--lecture lectures/lecture_01.py` |
| `Triage lecture 1 for assignment1-basics` | `--lecture lectures/lecture_01.py --assignment assignment1-basics --sync-paper-links` |
| `Refresh lecture 2 metadata` | `--lecture lectures/lecture_02.py --refresh-metadata` |
| `Rebuild lecture 1 from scratch` | `--lecture lectures/lecture_01.py --refresh-refs --refresh-metadata --ignore-existing` |

## Script Arguments

`triage_lecture_refs.py` accepts:

- `--lecture` required: `lectures/lecture_XX.py`, `lecture_XX`, or `lecture X`
- `--assignment` optional: assignment directory or alias
- `--output-md` optional: override the markdown output path
- `--refresh-refs` optional: rerun reference extraction
- `--refresh-metadata` optional: rerun metadata fetching
- `--ignore-existing` optional: do not reuse existing markdown context
- `--offline` optional: use only existing cache files
- `--dry-run` optional: print markdown instead of writing files
- `--sync-paper-links` optional: update assignment `PAPER_LINKS.md`

## Storage

- `notes/papers/lecture_XX_papers.md` stays in the notes tree.
- `var/cache/lecture-reference-triage/lecture_XX_papers.json` stores extracted refs.
- `var/cache/lecture-reference-triage/lecture_XX_arxiv_metadata.json` stores fetched metadata.
- `var/papers/lecture_XX/` remains the PDF/text cache for evidence.

## Workflow

This skill handles script execution. The agent handles classification. Keep them separate.

**Phase 1 — Script (automated):** Extract refs → fetch metadata → read JSON.
**Phase 2 — First-pass classify (agent, no PDFs):** Using abstracts + lecture context, lock in Skim and Reference-only. Hold all others.
**Phase 3 — PDF evidence (script + agent):** For every held paper, download PDF → `pdftotext -layout` → read first ~100 lines.
**Phase 4 — Finalize (agent, with evidence):** Re-evaluate held papers. Write `notes/papers/lecture_XX_papers.md` with evidence checkboxes.

## Classification Criteria

Be **strict** about Core Candidates. Only promote papers that meet clear thresholds.

### Core

Papers you will **deeply implement or study** in an assignment. Rare — usually 0–2 per lecture.

Criteria (meet at least one):
- You will **implement** a key algorithm/architecture from this paper in an assignment
- The paper provides the **foundational mechanism** you'll build (e.g., the Transformer architecture paper for a Transformer implementation assignment)

Examples:
- `sennrich_2016` — BPE tokenizer (implemented in Assignment 1)
- `transformer_2017` — Transformer architecture (implemented in Assignment 1)

### Core Candidates

Papers that are **directly actionable** in current or near-future assignments, or **foundational** to understanding a key concept you'll build.

Criteria (meet at least one):
- You will **use** a key algorithm/technique from this paper in an assignment (e.g., AdamW optimizer, Xavier initialization)
- The paper establishes a **core concept** you'll build upon in the next 1–2 assignments (e.g., Adam optimizer as foundation for AdamW)
- The paper provides an **implementation reference** you'll return to while coding

Examples:
- `adamw_2017` — AdamW optimizer (used in Assignment 1)
- `glorot_2010` — Xavier initialization (used in Assignment 1)
- `kaplan_scaling_laws_2020` — Scaling laws (foundation for Assignment 3)

**Do NOT promote to Core Candidate just because:**
- The paper is **mentioned in passing** in the lecture
- The paper is a **model card/technical report** — these are Skim
- The paper covers a **topic that will be its own lecture** — these are Skim for now
- The paper is **historically important but not directly actionable** — these are Skim

### Skim

Papers worth **reading the abstract and introduction** for context, but not deeply studying.

Includes:
- **Historical context papers** (Shannon 1950, LSTM 1997, n-gram LMs)
- **Model cards and technical reports** (LLaMA, GPT-4, DeepSeek, etc.) — skim for architecture/data choices
- **Architecture refinements** that will be covered in later lectures (RoPE, GQA, MLA, Mamba, etc.)
- **Training ingredients** mentioned in passing (normalization variants, LR schedules, other optimizers)
- **Alignment papers** for future reference (PPO, DPO, GRPO) — Skim now, deep read in Assignment 5
- **Data papers** for future reference (The Pile, RegMix, etc.) — Skim now, deep read in Assignment 4
- **Systems papers** for future reference (Megatron-LM, ZeRO, GPipe) — Skim now, deep read in Assignment 2

For each Skim paper, include a **1-line reason** explaining what to take away.

### Reference-only

Papers to **archive** until a specific question arises.

Includes:
- **Model announcements without technical depth** (e.g., MiniMax M2.5 blog post, Xiaomi MIMO v2 announcement)
- **Social posts, articles, blog posts, videos** (non-paper sources)
- **Tangentially related papers** that are only mentioned once with no assignment connection
- **Course-related links** (bitter lesson, emergence, fairness, openness) — cite for context, don't read

## Scripts

```bash
python3 skills/lecture-reference-triage/scripts/triage_lecture_refs.py --lecture lectures/lecture_01.py
python3 skills/lecture-reference-triage/scripts/triage_lecture_refs.py --lecture lectures/lecture_01.py --assignment assignment1-basics --sync-paper-links
python3 skills/lecture-reference-triage/scripts/triage_lecture_refs.py --lecture lectures/lecture_02.py --refresh-metadata
```

Lower-level helpers:

```bash
python3 skills/lecture-reference-triage/scripts/extract_refs.py \
  --lecture lectures/lecture_XX.py \
  --references lectures/references.py \
  --output-json var/cache/lecture-reference-triage/lecture_XX_papers.json

python3 skills/arxiv-fetch/scripts/fetch_paper_metadata.py \
  --refs-json var/cache/lecture-reference-triage/lecture_XX_papers.json \
  --output-json var/cache/lecture-reference-triage/lecture_XX_arxiv_metadata.json
```

## Output Format

Each paper entry must include evidence checkboxes showing what was read:

```
### Paper Title

Source: [arXiv:XXXX](url)  
Authors: ...  
Date: ...

**Thesis:** one-line summary.  
**Mechanism:** how it works.  
**Relevance:** why this lecture cares.

**Reading evidence:**
- [x] Abstract (from metadata)
- [ ] Introduction (from PDF extraction)
- [ ] Key section (from PDF, if Core)
```

Do not add repo JSON outputs under `notes/papers/`; those live under `var/cache/`. Skim papers need only abstract evidence (`[x] Abstract` only).
