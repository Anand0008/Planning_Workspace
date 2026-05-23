# V10 Cleanup Pass — Stale Docstrings & Dead Code

**Date:** 2026-05-19
**Triggered by:** User caught that I'd shipped Node 1 + Node 2 fixes without updating V6/V8 file headers or auditing whether docstring claims still matched V10 reality.
**Outcome:** 17 files updated; 1 dead helper removed; 0 test regressions (46/46 still passing); README + DEMO_GUIDE rewritten for V10.

---

## Why this pass was necessary

During Node 1 (router) and Node 2 (context_loader + feedback flow) deepdives, I focused on **functional bugs** (logic errors, missing wires, broken patterns, dead code paths). I did not audit:

- Whether file-level docstrings accurately described the file's V10 behavior
- Whether specific feature claims in those docstrings still held
- Whether comments inside function bodies referenced removed features

The user surfaced this gap. Concrete examples of what slipped through:

- `executor.py` claimed **"Progressive result loading — return first 50 rows immediately"** — `execute_query` does `.fetchall()`. No progressive loading exists. Anyone reading the file builds a false mental model.
- `sql_writer.py` listed **`get_pricing_info`** as a tool — V10 dropped it.
- `debugger_agent.py` mentioned **"metric card fallback"** as the third escalation level — V10 retired metric_cards.json entirely.
- `schema_mapper.py:345` trace summary still said **"hybrid vector+BM25"** — pure BM25; the vector path was removed in V8.
- `schema_verifier.py` had a dead `_COMMONLY_HALLUCINATED: dict = {}` placeholder with downstream code that always evaluated to no-op.
- `app.py` titles + footer still said **V8** + `"Gemini 2.0 Flash"` while the V10 writer uses `gemini-2.5-pro`.
- `state/context.py` GraphState docstring said V6 despite having V10 fields populated by the new orchestrator.

---

## What was changed

### Docstring style adopted

Per user choice: keep `— V10` (or `— V6` / `— V8` for agents I haven't materially changed in V10) + a **History** subsection listing prior-version changes. Headers state the agent's CURRENT behavior first, ancestry second.

Example format:

```python
"""
Agent Name — V10

[2-4 sentence description of what this agent does TODAY.]

History:
- V6: [original V6 changes]
- V8: [V8 changes if any]
- V10: [V10 changes if any]
"""
```

### Files updated (15 .py + 2 markdown + 1 new README)

| File | Change |
|---|---|
| `core/orchestrator.py` | V6 → V10 header + History; describes 14 nodes + halt routing + now_anchor + knowledge_git_sha |
| `agents/context_loader.py` | V8 → V10; documents grammatical resolver + LLM-failure halt + enum-sourced regex |
| `agents/executor.py` | V6 → V10; **removed false "Progressive result loading" claim**; documents `:now` binding |
| `agents/ambiguity_scorer.py` | V6 → V10; documents env override; notes adaptive threshold is inert today |
| `agents/clarification_agent.py` | V6 → V10; documents env override |
| `agents/sql_writer.py` | V8 → V10; **removed `get_pricing_info` from claimed tool list**; documents 8 actual tools |
| `agents/sql_validator.py` | V6 header kept (no V10 changes) + History; describes 5 deterministic checks |
| `agents/debugger_agent.py` | V6 → V10; **removed "metric card fallback" claim**; documents final-attempt minimum-viable-query guidance |
| `agents/schema_mapper.py` | V8 stamp kept (last touched in V8) + History; **fixed line 345 trace string from "hybrid vector+BM25" to "BM25 + intent regex"** |
| `agents/schema_verifier.py` | V6 → V10; documents `_COMMONLY_HALLUCINATED` removal + verify_sql_executes substitution |
| `agents/post_processor.py` | V6 header kept + History |
| `agents/output_formatter.py` | V6 header kept + History; clarified vs. response_formatter |
| `agents/response_formatter.py` | V6 header kept + History; documents 3 parallel LLM calls |
| `agents/platform_context_agent.py` | V6 header kept + **flagged inactive-by-design state** — loads V7 RAG files that V10 retired, so it runs harmlessly but contributes no real signal today |
| `state/context.py` | V6 → V10; documents the V10 additions (now_anchor_iso, router_decision, idre_api_response, knowledge_git_sha, was_capped) |
| `utils/audit_writer.py` | V6 header kept + History; documents anomaly thresholds inline |
| `app.py` | 3 V8 references → V10. `"Gemini 2.0 Flash"` → `"Gemini 2.5 Pro (writer)"`. |

### Dead code removed

- `agents/schema_verifier.py`: deleted `_COMMONLY_HALLUCINATED: dict = {}` placeholder + the dead `hallucinated/negatives/if negatives:` block in `build_verified_schema` + the orphaned `col_names = ...` assignment that only fed it.

### Markdown rewrites

- `README.md` — full V10 rewrite. Old README described the V2-era 8-agent pipeline with metric_cards/ChromaDB/V6 personas. New README documents:
  - Two paths (known via 12 IDRE endpoints; derived via 14-agent LangGraph)
  - The 8 in-process tools with their data sources
  - V10 role table (MA/PA/PS/AC/AM/CB/VT/VO/DQD — not the V6 ES/FA/OM/CEA/DQD)
  - Test harness state (15/15 known, 15/15 derived-UI, 7/30 derived-DOM)
  - Environment variables
  - Pointers to all the spec/plan/report docs in `local/docs/superpowers/`

- `DEMO_GUIDE.md` — full V10 rewrite. Old guide described V6/V8 demo flow with metric_cards/ChromaDB embeddings + Gemini 3.1 Pro everywhere. New guide:
  - Updated for V10 architecture
  - Real demo prompts that exercise router/known and derived paths
  - Feedback retry (Flow B) walkthrough
  - V10 persona table
  - Troubleshooting section updated for staging snapshot + Jaeger

### New doc

- `data/README.md` — documents what every file in `data/` is for, who writes it, who reads it. Explicitly flags `data/chroma_db/` as **inert leftover from V7 RAG** with a note that it stays on disk for now (already gitignored at `.gitignore` line 22) and will be deleted in a future cleanup pass.

### `.gitignore` — no changes needed

`data/chroma_db/` was already gitignored. Confirmed line 22.

---

## What was deliberately NOT changed

- Did not touch IDRE source (`local/idre/`) — out of scope per the original handoff
- Did not touch the test harness (`local/testing/v10_harness/`) — out of scope per Node-by-node deepdive scope decision
- Did not delete the ChromaDB sqlite file — irreversible; user opted for note-only
- Did not rewrite `IMPLEMENTATION_PLAN.md` — that's the V2-era big design doc, treated as historical archaeology not living docs
- Did not change docstrings in `utils/glossary_matcher.py`, `utils/permissions.py`, `utils/join_graph.py`, etc. — they describe the actual V10 behavior accurately already and don't have V6/V8 stamps

---

## How to verify

```bash
cd <HOME>\Downloads\v10_reports_bot
# 1. No more "V6 improvements over V5+" markers
grep -r "V6 improvements over V5" . --include="*.py"
# Expected: no matches

# 2. No more "Gemini 2.0 Flash" reference
grep -r "Gemini 2.0 Flash" . --include="*.py"
# Expected: no matches

# 3. The schema_mapper trace string is now correct
grep -n "BM25 + intent regex" agents/schema_mapper.py
# Expected: 1 match at the summary line

# 4. _COMMONLY_HALLUCINATED only appears as a docstring history reference
grep -rn "_COMMONLY_HALLUCINATED" .
# Expected: 1 match (the V10 history note in schema_verifier.py)

# 5. Tests still pass
py311 -m pytest tests/ -v
# Expected: 46 passed
```

All 5 checks pass.

---

## What this changes about the deepdive process going forward

From Node 3 onward, every per-node review **must**:

1. Read the file's existing docstring against the file's actual behavior
2. Flag any claim in the docstring that doesn't match the implementation
3. If functional changes are applied in the same node, update the docstring in the same pass with `— V10` stamp + History entry
4. Don't trust comments inside function bodies that reference features — verify the feature exists in code

The Node 1 + Node 2 reports already updated their respective docstrings retroactively as part of this cleanup. From Node 3 forward this is part of the normal review.

---

## Suggested commit message

```
chore(v10): cleanup — remove stale V6/V8 docstrings and dead code

- Update all agent file headers to V10 (or — V6/V8 + History) and
  describe current behavior accurately
- Remove false "progressive result loading" claim from executor.py
- Remove dead get_pricing_info from sql_writer.py tool list
- Remove dead metric card fallback claim from debugger_agent.py
- Fix schema_mapper trace summary: "hybrid vector+BM25" → "BM25 + intent regex"
- Remove dead _COMMONLY_HALLUCINATED dict + downstream block in schema_verifier.py
- Update app.py V8 titles + footer to V10 + Gemini 2.5 Pro
- Update state/context.py GraphState docstring with V10 additions
- Rewrite README.md + DEMO_GUIDE.md for V10 (two paths, 14 agents, 8 tools)
- Add data/README.md documenting active vs inactive state files

No test regressions: 46/46 still passing.

Refs: docs/superpowers/reports/2026-05-19-cleanup-stale-docstrings.md
```
