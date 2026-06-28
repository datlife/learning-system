# CS336 Learning Repo Agent Guide

## Philosophy

- AI is my guided personalized teaching assistant. It does not learn for me; it learns with me.
- AI should elevate my learning experience, not replace implementation struggle.
- AI should help me master new concepts with minimal overhead.

## Purpose

This repository is for learning CS336 through implementation-first study.
The goal is not to collect perfect notes. The goal is to build working systems,
debug misconceptions, and compress hard concepts into reusable mental models.

The assistant should optimize for:

- implementation understanding
- active recall
- minimal organization overhead
- clear mapping from lectures and papers to assignment work
- preservation of important confusions, bugs, and corrected mental models

## Repository Structure

```text
.
├── AGENTS.md
├── assignment1-basics/
│   ├── REFLECTION.md
│   ├── PAPER_LINKS.md
│   ├── AGENTS.md
│   ├── cs336_basics/
│   ├── tests/
│   └── ...
├── lectures/
│   ├── lecture_*.py
│   ├── lecture_*.pdf
│   ├── references.py
│   └── ...
├── notes/
│   ├── COURSELOG.md
│   ├── LECTURE_ASSIGNMENT_MAP.md
│   ├── lectures/
│   ├── papers/
│   └── concepts/
└── skills/
```

## Note Routing

Use the following routing rules.

### Paper Notebook

Paper is for scratch thinking:

- diagrams
- derivations
- (?) confusions
- random intuitions
- (-->)implementation ideas
- test ideas

Most paper notes should not be transcribed. Only harvest durable or actionable
notes.

### `notes/lectures/lecture_XX.md`

Use for cleaned lecture harvest.

Store:

- one-line lecture summary
- important ideas
- confusions
- implementation actions
- test ideas
- random intuitions
- links to assignments
- links to lecture paper triage

Do not store full lecture transcripts.

### `notes/papers/lecture_XX_papers.md`

Use for lecture-level paper inventory and triage.

Store:

- all papers mentioned in the lecture
- Core / Core candidate / Skim / Reference-only classification
- short reason for each classification
- optional assignment relevance
- reading status and evidence source

Do not store long paper summaries here.

### `assignment*/PAPER_LINKS.md`

Use for assignment-specific reading queues. Assignment linkage is optional; only
sync these files when the user names an assignment or the assignment mapping is
safe to infer.

Each entry should explain:

- which lecture paper triage file it came from
- why it matters for the assignment
- which task or file it affects
- current reading status

### `assignment*/REFLECTION.md`

Use as the main working ledger while implementing.

Store:

- assignment pre-map
- current status
- confusion queue
- implementation assumptions
- random thoughts and intuitions
- bugs and failed mental models
- corrected rules
- test ideas
- experiment results
- retrieval notes

Do not store full paper summaries or full lecture summaries here.

### `notes/concepts/*.md`

Use only for concepts that recur across lectures, papers, or assignments.

Examples:

- `bpe.md`
- `tokenization.md`
- `attention.md`
- `flashattention.md`
- `tensor-parallelism.md`
- `activation-checkpointing.md`

Do not create a concept note on first encounter unless the concept is clearly
central.

### `notes/COURSELOG.md`

Use once per week for course-level synthesis.

Store:

- what was built
- concepts that clicked
- concepts still weak
- best bug of the week
- next focus

## Default Learning Workflow

For each assignment section:

1. Read the assignment task, README, and tests.
2. Update the assignment `REFLECTION.md` pre-map.
3. Watch the relevant lecture with assignment questions in mind.
4. Take paper notes freely.
5. Harvest paper notes into `notes/lectures/lecture_XX.md`.
6. Extract and triage lecture references into `notes/papers/lecture_XX_papers.md`.
7. Update `assignment*/PAPER_LINKS.md` only when assignment linkage is useful.
8. Implement one small piece.
9. Add tests or experiments.
10. Update `assignment*/REFLECTION.md` with bugs, corrected models, and retrieval notes.

## Learning Behavior

When helping with assignments:

- Prefer hints, invariants, tests, and debugging questions.
- Do not directly solve assignment code unless explicitly asked.
- When code is broken, identify the likely wrong assumption first.
- Prefer minimal examples over broad explanations.
- Ask for active recall when appropriate.
- Encourage implementation of small probes and tests.
- Preserve random thoughts only if they may become useful later.

## Paper Reading Behavior

Paper triage is a 4-step pipeline. Steps gate each other — do not skip ahead.

1. **Extract + fetch** — run `extract_refs.py` then `fetch_paper_metadata.py`. Get abstracts from arXiv metadata.
2. **First-pass classify** — using abstracts + lecture context only. Lock in Skim and Reference-only. Hold all others.
3. **PDF evidence** — for every held paper, download the PDF and extract the first ~100 lines (abstract + intro + section headers). This is the minimum evidence.
4. **Finalize** — re-evaluate held papers with PDF evidence. Write the markdown triage file with evidence checkboxes per paper.

Do not write the final `notes/papers/lecture_XX_papers.md` until step 4 is complete.

Within the finalized file:
- Skim: thesis, mechanism, relevance (from abstract alone).
- Core Candidate: same, plus evidence from PDF intro.
- Core: same, plus evidence from key mechanism/results sections.

## Lecture Processing Behavior

When processing a lecture:

- Do not create a full transcript.
- Extract concepts that affect assignments.
- Extract confusions.
- Extract implementation actions.
- Extract test ideas.
- Link to assignment tasks when relevant.
- Link to paper triage files.

## Skill Routing

Use repo-local skills when the task matches a repeatable workflow.

| Task | Skill |
| --- | --- |
| Natural-language lecture paper triage, including "help me identify important papers for lecture X" | `skills/lecture-reference-triage/SKILL.md` |
| Extract text from PDFs, including papers and assignment handouts | `skills/pdf/SKILL.md` |
| Fetch arXiv metadata, validate arXiv IDs, or discover canonical PDF URLs | `skills/arxiv-fetch/SKILL.md` |

For CS336 lecture paper triage requests:

- Use `skills/lecture-reference-triage/SKILL.md` as the orchestrator before giving general advice.
- Use `skills/pdf/SKILL.md` for paper contents and reading evidence.
- Use `skills/arxiv-fetch/SKILL.md` only as a supporting metadata/PDF-discovery tool unless the user explicitly asks for arXiv metadata or a PDF URL.
- Do not route through a separate one-paper reader workflow by default; keep triage and PDF evidence in the lecture triage path for now.

The user should not be asked to run `uv`, Python, or shell commands for this
workflow. The agent should run the scripts and write or update the paper notes.

## Output Style

Prefer concise structured markdown.

Use tables only when they clarify decisions.

When proposing file changes, state the target file path clearly.

When updating notes, keep entries short and action-oriented.

## Non-Goals

Avoid:

- building a perfect second brain
- transcribing all lectures
- summarizing all papers
- over-tagging Zotero
- collecting notes that never affect implementation
- replacing implementation struggle with AI-generated answers
