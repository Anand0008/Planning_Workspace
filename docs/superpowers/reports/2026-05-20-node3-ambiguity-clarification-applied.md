# V10 Node 3 — Ambiguity Scorer + Clarification Agent Applied

**Date:** 2026-05-20
**Scope:** `ambiguity_scorer_node` + `clarification_agent_node` (paired — share state, threshold, and `data/clarification_history.json` / `data/ambiguity_calibration.jsonl` ecosystem)
**Outcome:** 5 diffs applied across 5 files + 2 new test files + 1 new shared helper; 65/65 tests pass (19 new + 46 prior).
**Repos touched:** `v10_reports_bot/` only.

---

## What was wrong

### Critical

1. **Auto-answer feature has been structurally broken since V6.**
   `_save_clarification_answer(query, flags, question)` was called with no `answer` arg → every history entry written with `user_answer=""` → `_find_auto_answer` always returned `""` → `if auto_answer:` always False. Feature never produced a cache hit in V6, V7, V8, V9, or V10.

   V10 spec §8.7 #4 explicitly flagged "Clarification auto-answered with heuristic dict" as a prior testing mistake to remove.

2. **Clarification LLM call could crash the whole pipeline.** Same bug as pre-Node-2 context_loader — no try/except around `llm.invoke()`.

### High

3. **Calibration log (`data/ambiguity_calibration.jsonl`) written but never read.** ~50 MB/year unbounded growth on a busy bot. Zero consumers in codebase.

4. **Adaptive-threshold `acceptance_rate` branch was structurally inert.** Nothing in V10 populates `user_preferences.clarification_acceptance_rate` — the whole adaptive logic ran but always fell through.

5. **Threshold env var read independently in two agents.** Could diverge silently.

6. **Data-preview SQL had a 10-status hardcoded enum list** that diverged from `business_rules.json:terminal_statuses` (9 entries — missing `FINAL_DETERMINATION_RENDERED`) and matched `business_glossary.json:"terminal status"` (10 entries). Three sources of truth.

7. **Clarification LLM `temperature=0.3`** → non-deterministic clarification questions.

---

## What was changed

### `utils/ambiguity_threshold.py` (NEW)

Single source of truth. `resolve_threshold(user_preferences)`. Priority: env override → user_prefs.ambiguity_threshold → DEFAULT_THRESHOLD (0.30). Both agents import from here.

### `agents/ambiguity_scorer.py`

- Dropped `import json`, `import os`, `from datetime ...` (no longer needed)
- Dropped `_CALIBRATION_LOG` constant
- Dropped `_log_calibration` function
- Dropped `_get_adaptive_threshold` (the inert acceptance_rate branch and the duplicated env logic)
- Dropped the `_log_calibration(query, score, flags)` call in node
- Import `resolve_threshold` from new helper; use it in node
- Updated docstring history to record cleanup

### `agents/clarification_agent.py` (substantial rewrite)

- Dropped `_load_clarification_history`, `_save_clarification_history`, `_find_auto_answer`, `_save_clarification_answer`, `_CLARIFICATION_HISTORY_PATH`
- Removed `_CALIBRATION_LOG` and `data/clarification_history.json` writes
- Dropped the entire "auto-answer from history" block in `clarification_agent_node`
- `_generate_clarification` now returns `tuple[str, dict] | None` — wraps Gemini call in try/except, returns None on any failure
- On None: node sets `error_message="clarification_llm_failure"` + `formatted_response=_LLM_FAILURE_USER_MESSAGE` + `needs_clarification=False`. Pipeline halts via `_route_after_clarification → audit_trail → END` (matches the Node 2 pattern).
- `_terminal_status_filter()` looks up the `"terminal status"` entry in `config/business_glossary.json` via `find_matches` and returns its `sql_filter` field. Single source of truth.
- `_get_data_preview` now uses `_terminal_status_filter()` instead of the hardcoded 10-status list.
- `temperature=0.0` (was 0.3) for deterministic clarifications.
- Import `resolve_threshold` from new helper; use it in node.
- Updated docstring with full V6-broken-auto-answer history note.

### `core/orchestrator.py`

- `_route_after_clarification` now also returns `"__end__"` when clarification_agent set `error_message + formatted_response` (LLM-failure halt). Piggybacks on the existing `__end__ → audit_trail` edge.

### Tests (2 new files, 19 tests total)

- `tests/test_ambiguity_scorer.py` — 10 tests: threshold helper (4), `score_ambiguity` flag triggers + suppressions (5), node-level env override + cleanup regression (2). One test was tuned because `_DEFAULT_RESOLUTIONS["vague_time"]` suppresses on entity words (cases/disputes/payments) — used "show me recent activity" to fire vague_time cleanly.
- `tests/test_clarification_agent.py` — 9 tests: 4 fast-path scenarios (no flags, below threshold, already clarified, env override), 1 LLM call mocked, 1 LLM failure halt path, 1 glossary-sourced filter, 2 V10 cleanup regressions (auto-answer + history paths gone for good).

---

## Verification

```bash
$ py311 -m pytest tests/
65 passed in 14.52s

$ grep -rn "_find_auto_answer\|_save_clarification_answer\|_CLARIFICATION_HISTORY_PATH" v10_reports_bot/agents
# No matches (only the test regression check + the historical mention in the docstring)

$ grep -rn "_log_calibration\|_CALIBRATION_LOG" v10_reports_bot/agents
# No matches
```

---

## Pipeline halt unified across nodes

Now THREE agents short-circuit the pipeline via `error_message + formatted_response`:

1. `context_loader_node` (Node 2) — on LLM resolver failure → halt via `_route_after_context_loader`
2. `clarification_agent_node` (Node 3) — on LLM clarification failure → halt via `_route_after_clarification`
3. (Future nodes can adopt the same pattern)

All three route to `audit_trail → END`, returning the friendly user message and writing the failure to `data/audit_log.jsonl`.

---

## Carry-over for Phase 2

- **Test coverage gap remains:** baseline tests run with `V10_AMBIGUITY_THRESHOLD=1.0` → the clarification gate is bypassed in all 60 baseline tests. The cleanup removed dead code but did not fix the underlying test-strategy gap. A future plan should specify how to test clarification flows (mocked answers? scripted bot responses?). Noted as carry-over.
- **Data-preview SQL latency** still untreated — every clarification with `ambiguous_closure_type` / `broad_entity` / `ambiguous_payment_type` does 1-3 synchronous DB calls. Should become async with timeout fallback in a future pass. Out of Node 3 scope.
- **Adaptive threshold** is now fully removed. If the team ever wants per-user adaptation, the proper design is: feedback_log analytics → user_preferences.ambiguity_threshold (single explicit value) populated at session start. Don't bring back the acceptance_rate heuristic.

## Files modified

| File | Change |
|---|---|
| `v10_reports_bot/utils/ambiguity_threshold.py` | NEW — `resolve_threshold()` shared helper |
| `v10_reports_bot/agents/ambiguity_scorer.py` | Drop calibration + adaptive deadcode; use shared helper |
| `v10_reports_bot/agents/clarification_agent.py` | Drop broken auto-answer; LLM halt pattern; glossary-sourced data preview; temp=0; use shared helper |
| `v10_reports_bot/core/orchestrator.py` | `_route_after_clarification` halts on error_message |
| `v10_reports_bot/tests/test_ambiguity_scorer.py` | NEW — 10 tests |
| `v10_reports_bot/tests/test_clarification_agent.py` | NEW — 9 tests |

## Suggested commit message

```
feat(node3): ambiguity_scorer + clarification_agent cleanup

- Drop broken V6-era auto-answer feature (never produced a cache hit
  since V6 — _save_clarification_answer never received the actual
  user_answer; V10 spec §8.7 #4 flagged this as a prior testing mistake)
- Wrap clarification LLM call in try/except → halt via
  error_message + formatted_response (same pattern as context_loader)
- Drop inert calibration log (no V10 consumer reads it)
- Drop inert adaptive-threshold acceptance_rate branch (never populated)
- Move threshold resolution to utils.ambiguity_threshold (single source
  of truth for both agents)
- Source data-preview terminal-status SQL from business_glossary.json
  (was hardcoded 10-status list diverging from business_rules.json)
- Lower clarification temperature 0.3 → 0.0 for deterministic tests
- Add _route_after_clarification halt path for LLM failure

19 new tests (test_ambiguity_scorer + test_clarification_agent).
65/65 passing (no regressions across Node 1, Node 2, or Node 3).

Refs: docs/superpowers/reports/2026-05-20-node3-ambiguity-clarification-applied.md
```
