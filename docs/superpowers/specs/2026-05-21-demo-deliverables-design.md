# V10 Demo Deliverables — Design

**Date:** 2026-05-21
**Author:** drafted with Claude
**Status:** approved (3 deliverables: PPT, Demo Guide, Justification Doc)
**Scope:** Produce three artifacts for a client demo of the V10 IDRE Reports Bot.

## Why this exists

The bot was last shown to the client at V5. Since then: V5+, V6, V7, V8, V9, V10. V10 is now live on AWS (`http://13.217.51.13:8501`). The client demo needs three artifacts:

1. **PPT** — 23 slides total (17 main + 6 appendix), 30-min mixed business+technical demo, confidence-instilling, no issues mentioned
2. **Demo guide** — verified prompts the demoer can run live with 100% success rate, anchored on a real stakeholder screenshot (May 8 dispute pipeline summary)
3. **Architecture justification doc** — internal-facing rationale for every design choice and every agent

## Inputs locked

- **Demo prompts source:** the May 8 screenshot (13 dispute-pipeline questions) + a few generated "feature moments" (ambiguity gate, multi-table join, feedback loop). All verified against the live bot before locking.
- **Audience:** mixed business + technical
- **Length:** 30 minutes / ~22 PPT slides
- **PPT output format:** both .pptx (generated via python-pptx) + Markdown source (Marp-compatible)
- **Branding:** neutral professional; Veratru/IDRE references where the platform is named
- **V7 / V9 content:** sourced from `<HOME>\Downloads\v7_reports_bot\agents\sql_writer.py` docstring + `v9_reports_bot\agents\idre_verifier.py` docstring (see Part 4 below)

## Deliverable 1 — PPT

23 slides: 17 main (4 acts) + 6-slide appendix. Demo content does NOT live in the PPT (the live demo is run separately, guided by Deliverable 2).

### Act 1 — Frame (5 slides)
1. **Title** — "IDRE Reports Bot V10 — Production-ready"
2. **The problem** — manual report compilation; numbers go stale; stakeholders wait
3. **What it is** — one sentence: ask in plain English, get a verified answer from IDRE's data in seconds
4. **Before/after visual** — Slack DM asking "pull the pending-RFI count" vs. bot answering instantly
5. **What's different in V10** — 14 specialist agents (not one LLM), self-verifying SQL, learns from feedback

### Act 2 — Architecture (5 slides)
6. **3-layer overview** — UI → 14 agents → IDRE database
7. **The 14-agent flow** — left-to-right pipeline visual
8. **Why 14 agents** — team-of-specialists analogy
9. **The guardrails** — ambiguity gate, SQL validation, role-based table access, auto-retry
10. **Audit + feedback loop** — 12 reproducibility fields per query; one-click feedback re-runs with correction

### Act 3 — Adoption + Tech (5 slides)
11. **How to use it** — UI walkthrough (login → persona → ask → response → trace)
12. **How to give feedback** — in-app feedback panel
13. **What we capture** — audit log preview with 12 reproducibility fields
14. **Tech stack — Core platform** — logos: Python 3.11 · Streamlit · LangGraph · LangChain · OpenTelemetry
15. **Tech stack — LLM + Data + Infra** — logos: Gemini 3.1 Pro · MySQL/RDS · AWS EC2 · AWS CDK · Secrets Manager · Amazon Linux 2023

### Act 4 — Close (2 slides)
16. **The ask** — "Use it. Give feedback. It gets better every time."
17. **Thank you + Q&A**

### Appendix — History (6 slides, backup)
18. **V5 → V10 timeline** (visual)
19. **V5+ → V6** — context loader, ambiguity scorer, glossary matching, SQL template library, self-verification prompt, EXPLAIN check, few-shot examples
20. **V7** — report reference card injection (ground-truth query logic for known reports), CMS payment-type filter fix, due-dates metric card fix, Nomic Embed Code 7B replaces MiniLM
21. **V8** — RAG → MCP/Tool-use: Gemini function calling with 6 tools; no embedding model, no ChromaDB, no vector search
22. **V9** — `idre_verifier` agent: execution-based validation against live IDRE platform; calls IDRE report APIs and diffs against bot SQL output
23. **V10** — all 14 agents deepdived, persistent logging with 12 reproducibility fields, derived-only pipeline (V9 known-path retired), AWS deploy, model unified on gemini-3.1-pro-preview

### PPT production approach
- Python script `local/_demo_ppt.py` using python-pptx
- Two outputs: `local/demo/V10-client-demo.pptx` + `local/demo/V10-client-demo.md` (Marp-compatible)
- Stock visuals: SVG/PNG logos cached locally; diagrams generated as PowerPoint shapes (not raster images) so client can edit
- Theme: muted navy + neutral background; one accent color (green for "shipped", amber for appendix)

## Deliverable 2 — Demo Guide

Single markdown file: `local/demo/V10-demo-guide.md`. 11 sections.

### Sections
1. **Pre-demo checklist** — URL, password, browser, screen share, one warm-up prompt to keep the bot warm
2. **Demo flow at a glance** — timed table mapping 7 segments to ~10 min
3. **Segment 1 — Warm-up:** *"How many total disputes are there?"* → ~18,961 (screenshot row 1)
4. **Segment 2 — Status breakdown:** *"How many disputes are in pending RFI status?"* → ~1,306 (row 3)
5. **Segment 3 — Time-windowed:** *"How many disputes were filed today?"* → ~417 (row 1b)
6. **Segment 4 — Ambiguity gate (FEATURE moment):** *"Show me payment info"* → clarification question → reply → real query
7. **Segment 5 — Multi-table join:** *"Show me the top 5 organizations by case count this month"* → ranked table from `case` + `organization`
8. **Segment 6 — Agent trace (technical moment):** sidebar → enable "Show agent trace" → expand previous answer's trace
9. **Segment 7 — Feedback loop:** click "Bad result" → category → "Retry with correction"
10. **Recovery tips** — unexpected clarification responses; SQL Writer retries explanation; empty-result reformulation
11. **Q&A prep** — 6-8 likely client questions with crisp answers (security, accuracy, latency, who-sees-what, error rate, data location, etc.)

### Verification protocol
Every demo prompt MUST be tested against the live bot at `http://13.217.51.13:8501` (via SSM harness call) before being committed to the guide. For each prompt I record: actual numeric/textual response, agent trace summary, latency. The guide notes "Expected: ~X" rather than exact values, since live numbers move daily.

## Deliverable 3 — Architecture Justification Doc

Single markdown file: `local/demo/V10-architecture-justification.md`. 3 parts.

### Part 1 — Cross-cutting design decisions (10 sections)
1. Why 14 specialist agents instead of one big LLM
2. Why lexical RAG (BM25 + glossary + intent regex) instead of vector RAG
3. Why SQL Writer has tools (not just prompting)
4. Why the ambiguity gate exists before SQL generation, not after
5. Why platform context is separated from schema and glossary
6. Why three formatting stages (post-processor → output formatter → response formatter)
7. Why a separate validator + debugger instead of trusting the LLM
8. Why persistent logging captures 12 reproducibility fields
9. Why role-based table filtering happens at schema_mapper, not in SQL
10. Why temporal anchoring (`:now`) is a single parameter, not multiple

Each decision: 2-4 short paragraphs. Pattern: "The choice", "The alternative we considered", "Why this wins for IDRE specifically".

### Part 2 — Per-agent deep dive (14 agents)
Each agent gets: **Name** · **What it does (simple words)** · **Why this design is the best choice** · **What you can tune**.

In flow order:
1. Context Loader · 2. Ambiguity Scorer · 3. Clarification Agent · 4. Schema Mapper · 5. Platform Context · 6. Schema Verifier · 7. SQL Writer (with its 6 tools) · 8. SQL Validator · 9. Executor · 10. Debugger · 11. Post-Processor · 12. Output Formatter · 13. Response Formatter · 14. Feedback Injector (Flow B only)

### Part 3 — How the flow holds together
- GraphState object — every agent reads/writes specific keys
- Cache + retry semantics — query_cache, SQL Writer retries, debugger escalation L1→L2→L3
- Fail-open vs fail-closed — schema/role/SQL validation fail closed; platform context + knowledge files fail open
- Two flows — Flow A (fresh query), Flow B (feedback retry)

### Tone
- "In detail but simple words" per user instruction
- No issues, no caveats; this is a confidence-instilling document
- Cite specific filenames + line numbers when justifying a choice so the doc stays groundable

## Production order (Approach 1 — demo-first)

1. Write PPT script + generate both .pptx and .md
2. Write Demo Guide (verify each prompt against live bot)
3. Write Architecture Justification Doc

## File map (under `local/`)

```
local/
├─ _demo_ppt.py                          # generator script
├─ demo/
│  ├─ V10-client-demo.pptx               # generated
│  ├─ V10-client-demo.md                 # Marp-compatible source
│  ├─ V10-demo-guide.md                  # demo guide
│  ├─ V10-architecture-justification.md  # justification doc
│  └─ assets/                            # logos, screenshots, diagrams
└─ docs/superpowers/specs/2026-05-21-demo-deliverables-design.md  # this file
```

## Non-goals

- No HTML/reveal.js deck (user explicitly said "PPT")
- No video walkthrough
- No retraining or fine-tuning of the bot
- No new features (the bot is what it is — we present what's deployed)
- No live testing during the demo itself — every demo prompt is pre-verified

## Open questions (none blocking)

- Branding colors — defaulting to neutral navy + green accent unless the user specifies a corporate palette
- Logo licensing — using vendor logos (Streamlit, Gemini, AWS, etc.) under fair-use brand pages; if the user wants exact corporate-press-kit logos I'll swap

## Success criteria

- PPT opens cleanly in PowerPoint, edits are non-destructive
- Every Demo Guide prompt returns a sensible response on the live bot when tested in sequence
- Justification doc is consistent with the live codebase (filename:line citations resolve)
- All three artifacts can be opened by a non-technical reader without needing additional context
