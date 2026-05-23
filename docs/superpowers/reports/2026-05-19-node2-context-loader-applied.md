# V10 Node 2 — Context Loader + Feedback Flow Applied

**Date:** 2026-05-19
**Scope:** `context_loader_node` + the after-feedback path (Flow B) + supporting infra
**Outcome:** 9 diffs applied across 5 files + 3 new test files; 46/46 tests pass (28 new + 18 existing)
**Repos touched:** `v10_reports_bot/` only

---

## What was wrong

Discovered during the deepdive of `context_loader_node` and its companions:

### Critical issues

1. **`_resolve_from_registry` produced ungrammatical resolved queries.**
   When the entity registry held `status_filter="PENDING_RFI"`, the resolver
   substituted it raw: `"show me payment totals for those cases"` →
   `"show me payment totals for PENDING_RFI"`. Downstream schema_mapper +
   SQL writer interpreted the enum value as an entity, generating nonsense.

2. **`now_anchor_iso` field was typed in GraphState but never populated.**
   The V10 temporal-anchoring promise (`:now` resolved at request start so
   bot SQL and harness ground-truth SQL see the same logical instant) was
   broken — no node set the field, no node read it.

3. **LLM resolver could crash the whole pipeline.** `_resolve_query` had
   no try/except. Any Gemini outage / rate limit / malformed response
   propagated up as a raw exception.

### High-impact issues

4. **`_REFERENCE_PATTERN` over-triggered LLM resolution.** Standalone
   `this`, `that`, `same`, `it` matched many self-contained queries
   ("this month's revenue", "the same week", "show me that summary"),
   spending ~1-2s of LLM latency on queries that needed no resolution.

5. **Status-filter regex drifted from reality.** Hardcoded 8 enum values;
   `knowledge/v10/enum_catalog.json` shows 21. Missing CLOSED_DEFAULT_IP,
   FINAL_DETERMINATION_PENDING, INELIGIBLE_PENDING_ADMIN_FEE, and 8 more.

6. **Feedback retry path unreachable from the harness.**
   `harness_entrypoint.run_query_v10` didn't accept
   `feedback_correction_context` or `is_feedback_retry`. Flow B was
   UI-only, untestable.

### Medium issues

7. **`feedback_injector` still wrote `proposed_metric_cards.json`** —
   V10 explicitly removed metric_cards.json; this was dead code creating
   phantom debug artifacts that nothing read.

8. **Default role `"ES"` doesn't exist.** Hardcoded in context_loader,
   silently fell back to VO via permissions module's default_role logic.
   Misleading.

### Cleanup

9. **Unused `import numpy as np`** — V6 cosine-similarity relic, removed
   in V8 when embeddings were dropped from history scoring.

---

## What was changed

### `agents/context_loader.py`

- Dropped `import numpy as np`
- Added `import json` + `from pathlib import Path` for catalog reading
- Replaced `_REFERENCE_PATTERN` — single-word `this/that/same/such` removed; multi-word forms (`those cases`, `same filter`, `that org`) preserved
- Added `_build_status_filter_pattern()` — reads `knowledge/v10/enum_catalog.json` → `rds_sampled.case.status` (falls back to `typescript_enums.CaseStatus`) and compiles the regex from live enum values + colloquial aliases
- Rewrote `_resolve_from_registry` to use formatter callables that wrap registry values in grammatical context (`"those cases"` → `"cases with status PENDING_RFI"`, not `"PENDING_RFI"`)
- Rewrote `_resolve_query` to return `tuple[str, dict] | None`. Wraps the Gemini call in try/except; on any failure returns `None`. Also guards against malformed LLM responses (empty content, content >4× input length).
- Added `_LLM_FAILURE_USER_MESSAGE` constant — the user-facing string returned when the LLM resolver dies
- `context_loader_node`: when `_resolve_query` returns `None`, the node sets `error_message = "context_loader_llm_failure"` and `formatted_response = _LLM_FAILURE_USER_MESSAGE`, returning early. Permissions are still populated so the audit trail has them.
- Changed `role = state.get("user_role") or "ES"` → `role = state.get("user_role") or ""`. Permissions module's `_load_acl` already resolves missing/unknown roles to `default_role` (VO). No more misleading "ES" intermediate.

### `agents/feedback_injector.py`

- Deleted `_PROPOSED_CARDS_PATH` constant
- Deleted `_propose_metric_card` function
- Deleted the `if count >= 3: _propose_metric_card(...)` call
- Updated trace detail string: `"Metric card proposed"` → `"Repeated correction (#N for this pattern)"`
- Updated docstring: "V6" → "V10" with cleanup note

### `core/orchestrator.py`

- Added `import json, os, datetime, Path` for new helpers
- Added `_KNOWLEDGE_SHA_CACHE` + `_knowledge_git_sha()` — reads `knowledge/v10/manifest.json`'s `idre_git_sha` once and caches
- Added `_normalize_now_anchor()` — accepts None / datetime / NowAnchor-like / str, returns ISO string
- `run_query` signature: added `now_anchor=None` parameter
- `_route_after_context_loader` now returns `"halt"` when `error_message` + `formatted_response` are both set. Maps to `audit_trail` in the conditional_edges dict so the LangGraph short-circuits to END.
- `initial_state` now populates the 5 V10 fields that were dead in state/context.py: `now_anchor_iso`, `knowledge_git_sha`, `router_decision={}`, `idre_api_response={}`, `was_capped=False`

### `harness_entrypoint.py`

- `run_query_v10` signature: added `feedback_correction_context: dict | None = None` and `is_feedback_retry: bool = False`
- `_run_derived` signature: added the same two params + `now_anchor=None`
- Both threading the new fields through to `core.orchestrator.run_query`
- `_run_derived` return dict now also surfaces `formatted_response` and `error_message` — so the harness/caller can see when the pipeline halted due to LLM failure (or any other error_message route)
- Docstrings updated

### `agents/executor.py`

- Added `_bind_now(sql, now_iso)` helper — substitutes `:now` placeholder with a MySQL DATETIME literal derived from `state["now_anchor_iso"]`. Falls back to `UTC_TIMESTAMP()` if no anchor is provided. This finally makes `find_filter_pattern`'s SQL templates executable end-to-end.
- `executor_node` binds `:now` before computing the SQL hash, so the materialized cache key reflects the bound (not unbound) SQL.

---

## New tests

| File | Tests | Covers |
|---|---:|---|
| `tests/test_context_loader.py` | 16 | `_needs_resolution` tightened pattern; `_resolve_from_registry` grammar fix; status-filter enum coverage; LLM failure halts pipeline; unknown role fallback |
| `tests/test_glossary_matcher.py` | 7 | `find_matches` + `format_glossary_context` basics |
| `tests/test_feedback_injector.py` | 5 | No-op without correction; correction block prepend; correction log written; metric_card path stays dead (regression lock); trace detail |

All tests use `tmp_path` + `monkeypatch` for file I/O isolation — they don't touch `v10_reports_bot/data/`.

### Full suite result

```
46 passed in 16.65s
```

- 16 new context_loader
- 7 new glossary_matcher
- 5 new feedback_injector
- 10 existing router (still pass)
- 8 existing tracing (still pass)

---

## How the two flows behave now

### Flow A — Normal (cold query, self-contained prompt)

```
run_query() → initial_state with now_anchor_iso set →
context_loader_node:
   • _needs_resolution() = False (tightened pattern)
   • No LLM call
   • Extract entities (status_filter regex now covers 18+ enum values)
   • find_matches(query) for glossary
→ _route_after_context_loader = "ambiguity_scorer"
→ rest of pipeline as before
```

### Flow A — Normal (anaphoric prompt)

```
run_query() → context_loader_node:
   • _needs_resolution() = True (multi-word reference detected)
   • _resolve_from_registry attempts first; if it produces a grammatical
     resolution, return early
   • Otherwise → _resolve_query (Gemini)
     ↳ success: resolved query has wrapped entity context ("cases with status X")
     ↳ failure: error_message set, formatted_response = friendly user message,
                _route_after_context_loader = "halt" → audit_trail → END
```

### Flow B — Feedback retry

```
harness_entrypoint.run_query_v10(prompt, feedback_correction_context=ctx,
                                is_feedback_retry=True)
→ _run_derived (threads feedback fields through)
→ orchestrator.run_query (cache skipped because is_feedback_retry=True)
→ initial_state with is_feedback_retry=True + feedback_correction_context set
→ context_loader_node (runs identically to Flow A)
→ _route_after_context_loader = "feedback_injector"
→ feedback_injector_node:
   • _log_correction (writes to data/correction_success_log.json)
   • Build correction block from error_categories + free_text_note
   • Prepend to state.retry_context
   • [METRIC CARD PROPOSAL REMOVED — V10 cleanup]
→ ambiguity_scorer_node → rest of pipeline
```

The harness can now exercise Flow B identically to how `app.py` does.

### Temporal anchoring (now wired)

```
Caller passes now_anchor=<datetime|NowAnchor|str|None>
→ _normalize_now_anchor() → ISO string in state.now_anchor_iso
→ ... downstream agents see it (no consumers today other than executor)
→ executor._bind_now(sql, now_iso) substitutes ':now' literal in SQL
→ MySQL receives DATETIME literal
```

If a future agent needs `:now` (the find_filter_pattern tool already
generates SQL with it), this wiring makes it work without further code
changes — bind happens at the boundary.

---

## Pipeline halt — error_message routing

Before this change, errors at context_loader had no graceful exit path:
either an exception propagated (LLM failure) or the bad query continued
to schema_mapper which would then process garbage. Now:

1. context_loader_node sets `state.error_message` + `state.formatted_response`
2. `_route_after_context_loader` returns `"halt"`
3. LangGraph edge `"halt" → "audit_trail"`
4. audit_trail runs (writes the failure to data/audit_log.jsonl)
5. END

User sees the friendly message. Logs capture what happened.

This is a small change but unlocks proper error handling for any future
node that needs to halt cleanly — just set `error_message + formatted_response`
and route through the same edge.

---

## Files modified

| File | Change |
|---|---|
| `v10_reports_bot/agents/context_loader.py` | Major: pattern fix, registry rewrite, LLM error handling, enum auto-source, role default fix, numpy removal |
| `v10_reports_bot/agents/feedback_injector.py` | Drop dead metric_card path |
| `v10_reports_bot/agents/executor.py` | Add `_bind_now` + invoke before SQL hash |
| `v10_reports_bot/core/orchestrator.py` | Error short-circuit edge, now_anchor + knowledge_sha wiring, normalize_now_anchor helper |
| `v10_reports_bot/harness_entrypoint.py` | Feedback hooks + now_anchor threading |
| `v10_reports_bot/tests/test_context_loader.py` | NEW — 16 tests |
| `v10_reports_bot/tests/test_glossary_matcher.py` | NEW — 7 tests |
| `v10_reports_bot/tests/test_feedback_injector.py` | NEW — 5 tests |

## Suggested commit message

```
feat(node2): context_loader + feedback flow + temporal anchoring

context_loader:
- Fix _resolve_from_registry: substitutions are now grammatical
  ("those cases" → "cases with status X", not raw enum)
- Tighten _REFERENCE_PATTERN: drop standalone 'this/that/same'
- Source status_filter regex from knowledge/v10/enum_catalog.json
  (eliminates drift; adds 11 missing CaseStatus values)
- Wrap Gemini resolver in try/except; on failure halt pipeline with
  user-facing message via error_message + formatted_response
- Drop unused numpy import
- Drop misleading 'ES' default role; let permissions own fallback

feedback_injector:
- Drop dead _propose_metric_card path (V10 retired metric_cards.json)

orchestrator:
- Add 'halt' route after context_loader → audit_trail → END
- Populate now_anchor_iso + knowledge_git_sha in initial_state
- Normalize now_anchor input (datetime/NowAnchor/str/None)

harness_entrypoint:
- Accept feedback_correction_context + is_feedback_retry
- Thread now_anchor through to orchestrator
- Surface formatted_response + error_message on derived path return

executor:
- Add _bind_now() — substitutes :now with MySQL DATETIME literal from
  state.now_anchor_iso before query execution and cache hashing

Tests: 28 new tests (context_loader, glossary_matcher, feedback_injector).
46/46 passing (no regressions on router or tracing).

Refs: docs/superpowers/reports/2026-05-19-node2-context-loader-applied.md
```

---

## Carry-over for future nodes / Phase 2

- The `_route_after_context_loader → "halt"` pattern is reusable. Future
  nodes that need graceful pipeline exit just set `error_message +
  formatted_response` and the edge does the work.
- `_bind_now` is currently only invoked by `executor`. If `verify_sql_executes`
  (one of the 8 SQL Writer tools) ever runs a query containing `:now`, it
  should also bind first. Out of scope for Node 2; revisit in Node 8.
- Tests that depend on file I/O all use `tmp_path` + `monkeypatch.setattr`
  on module path constants. Establishes the pattern for future agent tests.
