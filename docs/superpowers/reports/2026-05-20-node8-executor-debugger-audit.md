# Node 8 — Executor + Debugger — V1→V10 Audit + Architecture Decisions

**Date:** 2026-05-20
**Scope:** `agents/executor.py` + `agents/debugger_agent.py` + the orchestrator routing that connects them (`_route_after_debugger`, `_route_after_executor`, `_route_after_validator`). Renumbered from "Node 7" to Node 8 after user moved sql_validator ahead.
**Method:** V10 full reads of both agents inline; size sweep V1→V10; orchestrator routing inspection; smoke-test S4/S6 root-cause analysis.
**Empirical-test disclaimer:** No quantitative accuracy claims. Per `[[project-v10-test-framework-flaws]]`, pre-V10 staging numbers are tainted. Architectural reasoning + concrete smoke-run reproductions only.

---

## 1. Per-version file inventory

| Path | V1/V2 | V3/V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|---|---|---|---|---|---|---|---|
| `agents/executor.py`        | 3 142 B / 90 L  | 4 021 / 104 | 4 021 / 104 | **6 860 / 198** | 6 860 / 198 | 6 860 / 198 | 6 860 / 198 | **10 694 / 282** |
| `agents/debugger_agent.py`  | 7 703 B / 183 L | 7 703 / 183 | 8 121 / 190 | **12 624 / 322** | 12 624 / 322 | 12 624 / 322 | 12 624 / 322 | **13 329 / 337** |

Key transitions:

1. **V5+ → V6**: executor +71 % (read-replica routing, materialization, query-frequency tracking); debugger +56 % (LLM-assisted UNKNOWN classification, per-error retry strategy, knowledge base, progressive escalation).
2. **V6 → V9**: both agents byte-identical across four versions (architectural stability).
3. **V9 → V10**: executor +56 % (`:now` binder, 100K row cap, env override `V10_DISABLE_ROW_CAP`, OTEL spans); debugger +6 % (escalation prompt tweak per V10 history claim).

---

## 2. What V10 already does well

Both agents are **feature-complete with V10 additions already merged** — they're not rotted V6 code waiting for cleanup. The audit found mostly **edge bugs around the seam with orchestrator/state**, not dead helpers.

**Executor (V10 baseline):**
- `:now` placeholder substitution via `_bind_now(sql, now_iso)` — UTC fallback if no anchor.
- 100K row cap via `_enforce_limit` (auto-appends LIMIT, except for aggregate-without-GROUP BY).
- Read-replica routing for analytical (GROUP BY / ORDER BY) queries.
- Materialized cache at `data/materialized_results/<sha>.json`, 1 h TTL, triggers when same hash has been seen ≥ 3 times AND result > 100 rows.
- 30 s online timeout / 120 s CSV-download timeout.
- OTEL `v10.db.query` child span.

**Debugger (V10 baseline):**
- 13 regex patterns covering HALLUCINATED_COLUMN, HALLUCINATED_TABLE, AMBIGUOUS_COLUMN, SYNTAX_ERROR, TIMEOUT, DIVISION_BY_ZERO, TYPE_MISMATCH, SAFETY_VIOLATION, WRONG_STATEMENT_TYPE, LOCK_TIMEOUT.
- LLM fallback (`_llm_classify_error`) for attempts ≥ 2 when regex doesn't match.
- Per-attempt escalation prompt: rewrite → simplify → minimal.
- Error knowledge base (`data/error_knowledge_base.json`) — `_save_error_fix` writes every call; `mark_fix_success` updates outcome from `_track_fix_result` after the retry completes; `_kb_lookup` reads only `success=True` entries on the next debugger run for the same error_type.
- Per-error retry strategy: `abort` for SAFETY_VIOLATION + WRONG_STATEMENT_TYPE; `retry_as_is` for LOCK_TIMEOUT; `suggest_filter` for TIMEOUT; `rewrite` otherwise.
- Returns `debug_error_type` + `debug_retry_strategy` for orchestrator routing.

---

## 3. Concrete issues identified in V10

### Important

**I1 — `abort` retry strategy is silently dropped (smoke-test S6).**

Root cause **isolated** to a TypedDict-schema gap.

- `agents/debugger_agent.py:330-336` returns `debug_retry_strategy: result.retry_strategy` and `debug_error_type: result.error_type`.
- `core/orchestrator.py:100-108` (`_route_after_debugger`) reads `state.get("debug_retry_strategy", "rewrite")` and routes to `max_retry_error` if strategy is `"abort"`.
- **`state/context.py:GraphState` does NOT declare `debug_retry_strategy` or `debug_error_type` as fields.** LangGraph's state-merge applies the TypedDict schema; undeclared keys are dropped from the merged state seen by the conditional edge.
- Net effect: `_route_after_debugger` always sees the default `"rewrite"` → routes to `increment_retry` → pipeline burns 3 retries on inherently-unfixable WRONG_STATEMENT_TYPE / SAFETY_VIOLATION errors.
- Smoke prompt #3 (`list arbitrators with most active cases`) demonstrates this — three full sql_writer retries on the same WRONG_STATEMENT_TYPE error from the parser bug, when one immediate abort would have been correct.

Verified `_route_after_debugger` logic is correct in isolation (sanity sub-test): with `debug_retry_strategy: "abort"` it returns `"max_retry_error"`. So the bug is exclusively in state propagation.

**I2 — `:current_user_id` placeholder not bound by the executor (smoke-test S4).**

`_bind_now(sql, now_iso)` substitutes only `:now`. SQL Writer occasionally emits `:current_user_id` for queries like "cases assigned to me" (smoke prompt #5 trace step 10 — the retry SQL contained `WHERE case.assignedToId = :current_user_id`). When the executor passes that through to SQLAlchemy without a bind value, it raises `(sqlalchemy.exc.InvalidRequestError) A value is required for bind parameter 'current_user_id'`. The pipeline doesn't recover.

Two possible resolutions:
- Teach the executor to bind `:current_user_id` from `state['user_identity']` (or whichever state field holds the actual user ID).
- Teach the SQL Writer never to emit `:current_user_id` — instead, inject the literal user id at prompt-build time.

The executor side is simpler + keeps the seam where `find_filter_pattern` lives (the existing placeholder mechanism for `:now`). State has a `user_identity: str` field — that's the natural source.

**I3 — Zero test coverage on either agent.**

`tests/test_executor.py` and `tests/test_debugger.py` do not exist. Combined, these two agents are responsible for:
- The 100K row cap (`_enforce_limit`).
- The `:now` binding correctness.
- The 30/120 s timeouts.
- The materialized cache TTL + ≥ 3 × frequency trigger.
- The 13 error classifiers + LLM fallback + 3-attempt escalation + abort strategy.
- The knowledge base lookup/write.

None of this is regression-pinned. Mirror of the pre-Node-7 sql_validator situation.

**I4 — Stale "metric card template" reference in debugger escalation prompt.**

`agents/debugger_agent.py:258-260`:
```
"ESCALATION (attempt 3 — final): ... If a metric card template exists for "
"this query pattern, use it directly with parameter substitution. ..."
```

V10 retired `metric_cards.json` (per `[[project-node6-sql-writer-tools]]` — metric_cards/sql_templates/successful_queries all dropped from sql_writer). The debugger's module docstring (line 18-21) **claims** the "metric card fallback path" was removed in V10, but the code still tells the LLM to use it on the final escalation. The LLM cannot use a tool that no longer exists; the instruction is misleading.

### Minor

**M1 — `_track_query_frequency` unbounded growth.** Every executor call writes to `data/query_frequency.json` and the file grows forever (no eviction). Operational debt; not critical.

**M2 — `execute_unlimited` is the CSV-download path** (1 caller in `app.py:172`). Not used by the main pipeline. Worth a comment marking it as the download seam.

**M3 — Debugger LLM uses `gemini-3.1-pro-preview`.** Same model name used by 4 other agents (clarification_agent, context_loader, response_formatter × 3). Cross-agent decision — out of Node 8 scope. If `gemini-3.1-pro-preview` is not a valid model name in the Google preview channel, the `_llm_classify_error` try/except swallows it and returns UNKNOWN. Worth a separate cross-cutting audit.

**M4 — Materialized-cache magic numbers** (≥ 3 frequency, > 100 rows, 3600 s TTL). Inline literals; could be module constants. Defer.

**M5 — Cache key built AFTER `:now` binding** — deliberate so the cache reflects the actual executed SQL. The same NL query at different `:now` anchors produces different cache keys. Note in docstring is already present.

**M6 — Debugger docstring history line is wrong.** Line 18-21 of `debugger_agent.py` says V10 "removed the metric card fallback path on the third escalation level" — but the code still has it. Same issue as I4 but from the documentation side.

**M7 — Knowledge base "successful only" lookup is reasonable** — `_kb_lookup` filters to `success=True`. No bug, just noting that until `mark_fix_success(True)` is called downstream, the KB doesn't influence future runs.

---

## 4. Decisions for Node 8

Each decision has 2-3 options. **Recommended in bold.**

### D1 — Fix the `abort`-strategy gap (I1)

| Option | Pros | Cons |
|---|---|---|
| **(a) Add `debug_retry_strategy: str` + `debug_error_type: str` to GraphState** | Single source of truth. Fixes the schema gap at its root. LangGraph state merge now preserves the fields. 2-line addition. | None significant. |
| (b) Pass strategy via a side-channel (e.g., put it in `retry_context`) | Avoids touching GraphState. | Hacky — the routing function would need to parse a string field for control flow. |
| (c) Make the fields part of a nested dict like `debug_info: Dict[str, Any]` | Lets you add fields without growing the top-level state. | Refactor cost; debugger_node + orchestrator both need to change. |

**Recommendation: (a).** Smallest change, cleanest semantics. The fields already exist — they just need declaration.

### D2 — Bind `:current_user_id` (I2)

| Option | Pros | Cons |
|---|---|---|
| **(a) Extend `_bind_now` → split into `_bind_runtime_params(sql, state)` that handles `:now` + `:current_user_id` (and is extensible)** | Keeps the placeholder mechanism (the find_filter_pattern + :now seam works well). Adds one helper that future placeholders can join. Trace records what got bound. | More moving parts than a single-purpose binder; need to handle quoting carefully (user_identity is a string ID, must be SQL-injection-safe — actually since it comes from session state and is wrapped in quotes, fine; but worth a regex sanity check). |
| (b) Teach SQL Writer never to emit `:current_user_id`; inject the literal user_id at prompt-build time | Simpler executor. | Couples Layer 2 (user message) to a runtime substitution that should belong with the rest of `:now`-style binding. Plus the same query at different user_ids would no longer share a cache key (currently they don't either, but the architectural intent matters). |
| (c) Use proper SQLAlchemy bind parameters (`text(sql).bindparams(now=..., current_user_id=...)`) | Most "correct" SQL practice. | Requires SQL Writer to emit SQLAlchemy-style named binds (`:now`, `:current_user_id`) — which it already does — AND requires the executor to call `text(sql).bindparams(...)` consistently. Behaviour change to existing `:now` binding. Worth doing eventually but bigger scope. |

**Recommendation: (a).** Extend `_bind_now` → `_bind_runtime_params(sql, state)` that does both `:now` and `:current_user_id`, with a safety check that `user_identity` matches `^[A-Za-z0-9_\-]+$` before substitution. Rename the trace field accordingly.

### D3 — Test coverage (I3)

| Option | Pros | Cons |
|---|---|---|
| **(a) Add `tests/test_executor.py` + `tests/test_debugger.py` with ~20-25 tests across both** | Mirrors Node 7 pattern. Pins the V10-critical features: 100K cap, `:now` binding, materialized cache TTL/threshold, all 13 debugger classifiers, abort routing, escalation levels, KB write/read. | ~250-300 LOC of test code. |
| (b) Skip — defer | Cheaper now. | Same risk as pre-Node-7 sql_validator — no static guarantee, refactors break things silently. |

**Recommendation: (a).** Necessary; pattern established. ~13 executor tests + ~12 debugger tests.

### D4 — Stale metric_cards reference (I4 + M6)

| Option | Pros | Cons |
|---|---|---|
| **(a) Strip the "metric card template" line from the third escalation prompt; update docstring to match** | Aligns prompt with V10 reality. No misleading LLM instruction. | Trivial. |
| (b) Leave it | Zero work. | Wrong instruction goes to the LLM on the third escalation attempt. |

**Recommendation: (a).**

### D5 — Smoke S1/S2 (sql_writer parser fragility + MALFORMED_FUNCTION_CALL)

| Option | Pros | Cons |
|---|---|---|
| (a) Fold into Node 8 ("we're already touching the retry plumbing") | One pass touches more. | Mixes sql_writer-internal changes with executor/debugger work. Scope creep. |
| **(b) Defer to a separate Node 6.1 follow-up after Node 8** | Scope discipline. Each touch stays small. | S1/S2 continue to bite until Node 6.1 runs. |

**Recommendation: (b).** S1/S2 are sql_writer-internal — they don't share files with executor/debugger or improve from being lumped together.

### D6 — Minor items (M1, M2, M4, M5, M7)

**Defer all.** M3 is cross-agent (4-agent decision, separate scope). M1 is operational debt without observed impact. M2 is a documentation comment-add. M4/M5/M7 are noted, no change needed.

---

## 5. Concrete Node 8 plan

### Phase 1 — Fix the abort-strategy state gap (I1) ~10 min

- Add `debug_retry_strategy: str` and `debug_error_type: str` to `GraphState` (`state/context.py`).
- Test: build a state with debugger output having `debug_retry_strategy="abort"`, run through `_route_after_debugger`, assert `"max_retry_error"`. (Already verified the function in isolation; this test guards against future TypedDict regressions.)
- Integration-style test in `tests/test_debugger.py`: instantiate a debugger node with an error matching WRONG_STATEMENT_TYPE, confirm returned state has `debug_retry_strategy="abort"`.

### Phase 2 — Bind `:current_user_id` (I2) ~25 min

- Rename `_bind_now(sql, now_iso)` → `_bind_runtime_params(sql, state)` in `agents/executor.py`.
- The new helper substitutes both `:now` (from `state.now_anchor_iso`, falling back to `UTC_TIMESTAMP()`) and `:current_user_id` (from `state.user_identity`, only if it matches `^[A-Za-z0-9_\-]+$` — otherwise leave the placeholder and let it raise the descriptive error).
- Update `executor_node` to call `_bind_runtime_params(raw_sql, state)`.
- Tests: 4-5 cases covering `:now`-only, `:current_user_id`-only, both, neither, and the safety-regex reject path.

### Phase 3 — Strip stale "metric card template" reference (I4 + M6) ~10 min

- Rewrite the third-escalation prompt in `_escalated_instruction` to drop the metric-card line.
- Sync the module docstring history to reflect what the code actually does.
- Test: assert "metric card" not in the third-escalation instruction.

### Phase 4 — Test scaffolding (I3) ~50 min

`tests/test_executor.py` (~13 tests):
- `_enforce_limit`: simple SELECT gets LIMIT appended; query already has LIMIT untouched; COUNT()-without-GROUP-BY untouched; aggregate WITH GROUP BY gets LIMIT.
- `_enforce_limit` env override: `V10_DISABLE_ROW_CAP=1` bypasses cap.
- `_bind_runtime_params`: see Phase 2.
- `_sql_hash` is stable + lowercase + whitespace-normalized.
- `_is_analytical_query` true on GROUP BY + ORDER BY; false on plain SELECT.
- `_track_query_frequency` increments; survives missing file.
- `_check_materialized` returns None when file absent / TTL expired; returns rows when fresh.
- `_save_materialized` truncates to ROW_LIMIT.
- (Skip the live DB path — that's smoke-test territory.)

`tests/test_debugger.py` (~12 tests):
- Each of the 13 patterns: feed an error string, assert `error_type` + `retry_strategy` from `_classify`.
- `_escalated_instruction` differs across attempts 1 / 2 / 3.
- `_build_retry_context` includes the failing element + the strategy + the raw error.
- `debugger_node` returns `debug_retry_strategy="abort"` for WRONG_STATEMENT_TYPE.
- KB roundtrip: `_save_error_fix` + `mark_fix_success(True)` + `_kb_lookup` returns the saved hint.
- KB lookup returns "" when no successful entry exists.

### Phase 5 — Closeout

- `local/docs/superpowers/reports/2026-05-20-node8-applied.md` mirroring Nodes 5/6/7.
- New memory entry `project_node8_executor_debugger_cleanup.md`.
- `MEMORY.md` index updated.
- Full pytest — expect 114 + ~25 ≈ ~139 tests.

---

## 6. Test count projection

Current: 114/114 (Node 7 close).

Node 8 additions:
- Phase 1: 1-2 tests (state schema + integration) → +1 to +2
- Phase 2: 4-5 tests (runtime-param binder) → +4 to +5
- Phase 3: 1 test (metric-card text gone) → +1
- Phase 4: 13 + 12 = 25 tests → +25

Expected after Node 8: **~140 tests** all passing.

---

## 7. Effort estimate

~1.5-2.0 hours total. Heavier than Node 7 because:
- Tests across two agents (~25 vs ~18).
- Phase 2 requires a non-trivial refactor (binder rename + safety regex + state plumbing).
- Phase 1 touches state schema (1-line addition but the implications of GraphState changes ripple to anyone who reads it).

Execution mode: **inline** for Phases 1, 3 (each is < 15 LOC). For Phases 2 + 4 the volume is larger but each task is still focused and inline edits remain the right choice — same conclusion as Nodes 6/7. **No subagent dispatch needed**; per `[[feedback-dev-workflow-preferences]]`, dispatch overhead doesn't pay for surgical changes.

---

## 8. What's deliberately NOT in Node 8

- **S1/S2 sql_writer parser fragility + MALFORMED_FUNCTION_CALL** — deferred to Node 6.1 follow-up (D5).
- **M3 Gemini model name (`gemini-3.1-pro-preview`)** — cross-agent decision; affects 4 agents besides debugger.
- **`_estimate_cost` revamp** — Node 7 follow-up; duplicated by Node 6's live EXPLAIN gate.
- **`query_frequency.json` cleanup** (M1) — operational debt; defer.
- **execute_unlimited audit** — single caller, CSV-download path, not in main pipeline (M2).
- **Materialized-cache magic-numbers → constants** (M4) — defer.

---

End of Node 8 audit + decisions.
