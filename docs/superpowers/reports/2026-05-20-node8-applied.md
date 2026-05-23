# V10 Node 8 — Executor + Debugger Cleanup Applied

**Date:** 2026-05-20
**Scope:** `agents/executor.py` + `agents/debugger_agent.py` + the `state/context.py` TypedDict that connects the debugger to the orchestrator's routing edges. Renumbered from "Node 7" to Node 8 after user moved sql_validator ahead.
**Outcome:** 4 implementation tasks applied. **153/153 tests pass** (114 prior + 39 new). Diffs in working tree pending user commit.
**Repos touched:** `v10_reports_bot/` only.
**Audit doc:** `local/docs/superpowers/reports/2026-05-20-node8-executor-debugger-audit.md` (combined history + decisions in the Node-7 "quickly" pattern).

---

## What was wrong

### I1 — Abort retry-strategy silently dropped (smoke-test S6)

The debugger correctly classified WRONG_STATEMENT_TYPE + SAFETY_VIOLATION as `abort` strategy, and `_route_after_debugger` correctly read `state.get("debug_retry_strategy")` to route abort cases to `max_retry_error`. But **`GraphState` (TypedDict in `state/context.py`) didn't declare `debug_retry_strategy` or `debug_error_type` as fields**. LangGraph's state merge applies the TypedDict schema; undeclared keys were dropped from the merged state. The routing function always saw the default `"rewrite"`, so the pipeline burned 3 retries on inherently-unfixable errors.

Sanity-verified: `_route_after_debugger` returns `"max_retry_error"` when `debug_retry_strategy="abort"` is passed manually, confirming the routing logic was sound — only the state propagation was broken.

### I2 — `:current_user_id` not bound by the executor (smoke-test S4)

`_bind_now(sql, now_iso)` substituted only `:now`. SQL Writer emitted `:current_user_id` for queries like "cases assigned to me", and the executor passed those through to SQLAlchemy without a bind value, raising `(sqlalchemy.exc.InvalidRequestError) A value is required for bind parameter 'current_user_id'`. No recovery.

### I3 — Zero unit-test coverage on either agent

`tests/test_executor.py` and `tests/test_debugger.py` did not exist. The two agents together govern the 100K row cap, `:now` binding, materialized cache TTL+frequency, 13 error classifiers, LLM-fallback classification, per-attempt escalation, and the abort strategy — none of it regression-pinned.

### I4 — Stale "metric card template" reference in third-escalation prompt

`_escalated_instruction(attempt=3)` told the LLM: *"If a metric card template exists for this query pattern, use it directly with parameter substitution."* V10 retired `metric_cards.json` (per `[[project-node6-sql-writer-tools]]`); the instruction asked the LLM to use a tool that no longer exists. The module docstring even claimed this was already removed in V10, but the code disagreed.

---

## What was changed

### `state/context.py` (+8 net lines)

- Declared `debug_error_type: str` and `debug_retry_strategy: str` as GraphState TypedDict fields. Added a comment block pointing at the Node 8 audit doc + smoke-test S6 origin so a future reader knows why these need to stay declared.

### `agents/executor.py` (+39 net)

- Renamed `_bind_now(sql, now_iso)` → `_bind_runtime_params(sql, state)`. New helper handles both `:now` (from `state.now_anchor_iso` with `UTC_TIMESTAMP()` fallback) and `:current_user_id` (from `state.user_identity`, gated by `^[A-Za-z0-9_\-]+$` regex — unsafe values leave the placeholder so SQLAlchemy raises a clear bind error rather than the executor risking a malformed substitution).
- Added `_USER_IDENTITY_SAFE_RE` constant.
- Updated `executor_node` to call `_bind_runtime_params(raw_sql, state)`.
- Updated module docstring with a new V10 Node 8 history bullet documenting the rename + smoke-S4 fix.

### `agents/debugger_agent.py` (−4 net)

- Stripped the "If a metric card template exists for this query pattern, use it directly with parameter substitution." sentence from `_escalated_instruction(attempt=3)`. Final-attempt prompt is now purely structural: 2 tables max, simple WHERE, no subqueries/HAVING/complex aggregates.
- Rewrote the module docstring's V10 history entry to reflect what the code actually does + pointer to the Node 8 audit doc.

### `tests/test_executor.py` (NEW — 18 tests, 1 file)

Pins the V10-critical executor behaviour:

**Phase 2 (`_bind_runtime_params`) — 6 tests:**
- `:now` substitution from state with ISO→MySQL DATETIME conversion (fractional + timezone stripped).
- `:now` fallback to `UTC_TIMESTAMP()` when anchor missing.
- `:current_user_id` substitution for safe identity values.
- `:current_user_id` skipped (placeholder retained) for unsafe identity values — defence-in-depth.
- Both placeholders bound in the same SQL.
- No-op when SQL contains neither.

**Row cap (`_enforce_limit`) — 5 tests:**
- LIMIT appended to plain SELECT.
- Existing LIMIT preserved.
- Aggregate-without-GROUP-BY (single-row) skips LIMIT.
- Aggregate-with-GROUP-BY still capped.
- `V10_DISABLE_ROW_CAP=1` env override bypasses cap entirely.

**Helpers — 2 tests:**
- `_sql_hash` is whitespace + case stable (equivalent SQL → identical key).
- `_is_analytical_query` true on GROUP BY + ORDER BY; false on plain SELECT.

**Frequency + materialized cache — 4 tests:**
- `_track_query_frequency` increments + survives missing file (uses tmp_path).
- `_check_materialized` returns None when file absent.
- `_check_materialized` returns None when TTL expired (and removes the expired file).
- `_save_materialized` + `_check_materialized` roundtrip preserves row content.

**Public-surface pin — 1 test:** 13-symbol capability assertion.

### `tests/test_debugger.py` (NEW — 21 tests, 1 file)

Pins error-classification + retry-strategy behaviour:

**Classifier coverage — 13 tests:** one per pattern (HALLUCINATED_COLUMN × 2, HALLUCINATED_TABLE × 2, AMBIGUOUS_COLUMN, SYNTAX_ERROR, TIMEOUT (+ strategy=`suggest_filter`), DIVISION_BY_ZERO, TYPE_MISMATCH, SAFETY_VIOLATION (+ strategy=`abort`), WRONG_STATEMENT_TYPE (+ strategy=`abort`), LOCK_TIMEOUT (+ strategy=`retry_as_is`), UNKNOWN fallback).

**Phase 3 (metric-card removal) — 2 tests:**
- `test_third_escalation_no_metric_card_reference` — "metric card" not in the third-escalation prompt.
- `test_escalated_instruction_differs_by_attempt` — pins the per-attempt escalation shape (a1==base, a2 contains "ESCALATION (attempt 2)", a3 contains "ESCALATION (attempt 3").

**Retry-context content — 1 test:** `_build_retry_context` includes error_type, strategy, failing_element, and the original failing SQL.

**Phase 1 (debugger_node + state) — 2 tests:**
- `test_debugger_node_propagates_abort_strategy_in_state` — confirms `debug_retry_strategy="abort"` is in the returned state for WRONG_STATEMENT_TYPE input. Combined with the GraphState declaration from Phase 1, this means the field now reaches `_route_after_debugger`.
- `test_debugger_node_clears_error_fields_after_classifying` — debugger clears `execution_error` + `error_message` after building the retry context so downstream nodes don't re-trigger on stale state.

**KB roundtrip — 2 tests:**
- Lookup returns `""` when no success-marked entry exists.
- Save + `mark_fix_success(True)` + lookup returns the saved hint.

**Public-surface pin — 1 test:** 12-symbol capability assertion + `len(_PATTERNS) == 13` per V10 docstring claim.

---

## What is now correct

1. **Abort means abort.** WRONG_STATEMENT_TYPE and SAFETY_VIOLATION errors no longer burn 3 retries. The orchestrator routes immediately to `max_retry_error`, which surfaces a clean message to the user instead of letting Gemini grind on an unfixable parser-shaped failure.
2. **`:current_user_id` queries actually run.** "Cases assigned to me" — the smoke-test S4 prompt — gets the user_identity value substituted in-place, properly quoted, with a safety regex as a defence-in-depth check.
3. **The third-escalation prompt doesn't lie to the LLM.** No more "use the metric card template" instruction for a tool that doesn't exist.
4. **Both safety-critical agents now have regression tests** — same pattern as Node 7's sql_validator coverage. 18 + 21 = 39 net new tests.
5. **Smoke-test S4 and S6 are closed.** S6 was the highest-impact finding from the post-Node-6 smoke run; S4 was a real user-facing block.

## What is NOT done in Node 8 (deferred per audit doc §8)

- **S1 / S2 sql_writer parser fragility + MALFORMED_FUNCTION_CALL handling** — deferred to a Node 6.1 follow-up. Scope discipline: sql_writer-internal, doesn't share files with executor/debugger.
- **`gemini-3.1-pro-preview` model name** in 4 LLM-using agents — cross-agent decision; needs its own audit (debugger is one of the 4, but the others aren't Node 8 scope).
- **`query_frequency.json` unbounded growth** (M1) — operational debt.
- **`execute_unlimited` audit** (M2) — single caller, CSV-download seam.
- **Materialized-cache magic numbers** (M4) — defer.
- **`_estimate_cost` revamp** (Node 7 follow-up M4) — still pending; duplicated by Node 6's live EXPLAIN gate.

## Carried-over follow-ups (not Node 8's job)

- **Smoke-test S3** (`*_days` output-formatter mis-unit) → Node 9 (output + response formatters).
- **Smoke-test S5** (glossary entity over-capture) → Node 2 follow-up.
- **Node 5 leftovers** (stranded `import re` + vestigial trace counters in `schema_verifier_node`).
- **Phase 4 V10-harness validation** under byte-equal harness.
- **Column-level RBAC enforcement** — affects sql_validator + schema_mapper + schema_verifier.
- **Phase 5 Design A** — Prisma `@relation()` parsing + sample-values probe.

---

## Diff inventory (for user review before committing)

```
state/context.py            (+8 net: debug_error_type + debug_retry_strategy + comment)
agents/executor.py          (+39 net: _bind_runtime_params rename + extension + history)
agents/debugger_agent.py    (-4 net: metric_cards line stripped + docstring history fix)
tests/test_executor.py      NEW (~200 LOC, 18 tests)
tests/test_debugger.py      NEW (~220 LOC, 21 tests)
```

Test count: **153/153** (114 baseline from Node 7 + 39 new). Phase 2 (6) + Phase 3 (2) + Phase 4 executor (12) + Phase 4 debugger (19) = 39.

---

## Methodology notes

Followed the Node-7 pattern: combined history-summary + architecture-decision into a single audit doc, no separate implementation plan file. Each Phase was a small, well-scoped edit; inline execution; no subagent dispatch (per `[[feedback-dev-workflow-preferences]]`).

The audit isolated the smoke-test S6 root cause to a TypedDict-schema gap — a non-obvious bug because `_route_after_debugger`'s logic looked correct in isolation. The diagnostic process: trace state propagation through LangGraph, notice the field isn't declared in GraphState, infer that state-merge is dropping it. The two-line schema fix closes the gap permanently.

Per `[[project-v10-test-framework-flaws]]`, the test count is a structural measure (pytest function count + pass/fail), not a bot-quality measure. The smoke-run findings (S1-S6) are referenced by issue ID only — not as comparison data.

---

End of Node 8 applied report.
