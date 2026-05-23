# V10 Persistent Logging — Design Spec

**Date:** 2026-05-21
**Status:** Approved (brainstorming complete, awaiting implementation plan)
**Working repo:** `<HOME>/Downloads/v10_reports_bot/`
**Starting commit:** HEAD of `master` (post known-path removal + post sql_validator A1+B1 fix)
**Test baseline:** 242/242 passing
**Target after change:** ~248 (242 baseline + ~6 new pinning tests)

---

## 1. Motivation

The bot needs every single prompt to be reproducible from on-disk logs days later, so a user-reported issue (via feedback Yes/No / Retry-with-Correction OR via a casual mention "the bot got X wrong last Tuesday") can be debugged without re-running the original session live.

Two persistent logs exist today:

- **`data/audit_log.jsonl`** — written by `utils/audit_writer.py` after every pipeline invocation (560 entries today). Captures ~20 fields. **Missing 7-8 reproducibility fields** that sit unused in `state`.
- **`data/feedback_log.jsonl`** — written by `utils/feedback_store.py` when a user clicks Yes/No or "Retry with Correction". Captures ~24 fields including `schema_context` + `agent_trace`. **Missing the same 7-8 reproducibility fields** as audit.

The fields are already populated in `state` by various agents during a run. The writers simply don't read them.

Result: when a feedback report lands, the engineer has 80% of the context they need. The other 20% (which rules fired, which tools the SQL Writer called, what the temporal anchor was, etc.) is gone.

This spec closes that gap.

---

## 2. Goals

- Every run writes a fully-reproducible audit entry to `audit_log.jsonl` containing every piece of context the pipeline saw + every decision it made.
- Every Yes/No / Retry-with-Correction feedback writes the same fully-reproducible context to `feedback_log.jsonl`.
- Schema is **symmetric** between the two logs — same field set on both records — so any tooling built later works against both files identically.
- Zero new dependencies, zero new background processes, zero new UI.
- Pipeline stays non-blocking (existing daemon-thread writers preserve this).

## 3. Non-goals

- No CLI viewer (per session-2026-05-21 user direction: "agent trace in UI is enough; just give me rich JSON").
- No CLI replay command.
- No raw LLM-response capture per agent. The parsed outputs (`generated_sql`, `assumptions`, `query_explanation`, `query_narrative`, `proactive_suggestions`) cover 99% of debug paths. Raw text would push entries to 50-100 KB.
- No PII / cookie / token redaction in logs. EC2 is single-tenant; the `.env` file already sits next to the logs with creds. Compliance work is later.
- No backfill of the 560 existing audit entries. Forward-only — new schema applies to new runs.
- No file rotation in v1. Worst-case ~1 GB/year fits 30 GB EBS. Rotation is retrofittable via a 40-line swap of `_write_sync` if it ever becomes a real concern.
- No new state fields **except one**: `tool_calls_log` (the SQL Writer already builds it locally; just needs propagation to state).
- No changes to any of the 14 derived-path agents beyond the single `sql_writer_node` return-dict edit.

---

## 4. Final architecture

```
LangGraph derived pipeline (14 agents, unchanged)
        │
        ▼  state dict with all reproducibility fields populated
core.orchestrator._audit_trail node (fires on every path — END / halt / max-retries)
        │
        ▼  build_and_log(state, total_ms)
utils/audit_writer.py
   AuditEvent dataclass — EXTENDED with 13 new fields
   build_and_log()      — EXTENDED to read each new field from state
        │
        ▼  daemon thread (existing — non-blocking)
data/audit_log.jsonl                              ← every run

Streamlit feedback UI (existing — Yes/No + Retry-with-Correction)
        │
        ▼  build_feedback_record() + write_feedback()
utils/feedback_store.py
   FeedbackRecord dataclass     — EXTENDED with 7 new fields (4 already present)
   build_feedback_record()      — EXTENDED to read each new field from pipeline_result
        │
        ▼  daemon thread (existing)
data/feedback_log.jsonl                           ← every Yes/No or retry

One side-edit:
agents/sql_writer.py — surface tool_calls_log into state so writers can read it
state/context.py       — add `tool_calls_log: List[Dict[str, Any]]` to GraphState
core/orchestrator.py   — add `"tool_calls_log": []` to initial_state
```

No new modules, no new dependencies, no new background processes, no UI changes.

---

## 5. Field-by-field schema (post-change)

**Symmetry note:** The post-change shapes of AuditEvent and FeedbackRecord
end up symmetric (same reproducibility field set on both). The DELTAS
differ because the starting points did — FeedbackRecord already had
`schema_context`, `agent_trace`, `assumptions`, `conversation_history`,
`query_result`, and `query_complexity` from prior work; AuditEvent
didn't. After this change both records carry the same reproducibility
context per run.

### 5.1 New fields on `AuditEvent`

| Field | Type | Source in state | Why captured |
|---|---|---|---|
| `now_anchor_iso` | str | `state['now_anchor_iso']` | `:now` substitution input; "last 7 days" is unreproducible without it |
| `knowledge_git_sha` | str | `state['knowledge_git_sha']` | rule snippets change; need to know which knowledge set fired |
| `permitted_tables` | list[str] | `state['permitted_tables']` | RBAC snapshot at request time; `access_control.json` can drift |
| `schema_context` | str | `state['schema_context']` | the exact table/column block SQL Writer read |
| `platform_context` | str | `state['platform_context']` | the matched rule text injected into the `<rules>` XML block |
| `retry_context` | str | `state['retry_context']` | the `<previous_attempt_failed>` block fed to SQL Writer across attempts |
| `tool_calls_log` | list[dict] | `state['tool_calls_log']` (NEW) | which of the 7 MCP tools fired, with args + result sizes |
| `explain_plan` | dict | `state['explain_plan']` | EXPLAIN dry-run + full_scan_tables warnings |
| `assumptions` | list[str] | `state['assumptions']` | LLM's stated interpretive choices |
| `agent_trace` | list[dict] | `state['agent_trace']` | every status + summary + detail per agent (already in feedback; missing from audit) |
| `conversation_history` | list[dict] | `state['conversation_history']` | session memory at request time |
| `query_result_head` | list[dict] | `state['query_result'][:5]` | first 5 rows of the actual answer |
| `query_complexity` | dict | `state['query_complexity']` | sql_validator cost estimate (already partially captured — keeps the existing dict) |

### 5.2 New fields on `FeedbackRecord`

FeedbackRecord already has `schema_context`, `agent_trace`, `assumptions`, `conversation_history`, and `query_result` (capped at 50 rows). It needs the same anchor/version/decision fields as audit:

| Field | Type | Source in pipeline_result | Why |
|---|---|---|---|
| `now_anchor_iso` | str | `pipeline_result['now_anchor_iso']` | same as audit |
| `knowledge_git_sha` | str | `pipeline_result['knowledge_git_sha']` | same as audit |
| `permitted_tables` | list[str] | `pipeline_result['permitted_tables']` | same as audit |
| `platform_context` | str | `pipeline_result['platform_context']` | same as audit |
| `retry_context` | str | `pipeline_result['retry_context']` | same as audit |
| `tool_calls_log` | list[dict] | `pipeline_result['tool_calls_log']` | same as audit |
| `explain_plan` | dict | `pipeline_result['explain_plan']` | same as audit |

### 5.3 `tool_calls_log` propagation (the one new wiring)

`agents/sql_writer.py:_generate_sql_with_tools()` already builds `tool_calls_log` as a local list and returns it from the function. `sql_writer_node` currently uses it only to construct the "Tools called: …" detail line in the agent_trace, then drops it.

Change inside `sql_writer_node`:

Before:
```python
sql, assumptions, tok, tool_calls = _generate_sql_with_tools(state, error_context)
...
return {
    **state,
    "generated_sql": sql,
    "assumptions": assumptions,
    "agent_trace": trace,
    "execution_error": None,
    "token_usage": token_usage,
    "explain_plan": explain,
}
```

After:
```python
sql, assumptions, tok, tool_calls = _generate_sql_with_tools(state, error_context)
...
return {
    **state,
    "generated_sql": sql,
    "assumptions": assumptions,
    "agent_trace": trace,
    "execution_error": None,
    "token_usage": token_usage,
    "explain_plan": explain,
    # Cumulative across retries — the audit captures every tool call
    # across every SQL Writer attempt for a single run.
    "tool_calls_log": (state.get("tool_calls_log") or []) + tool_calls,
}
```

Plus matching declarations in `state/context.py` GraphState and `core/orchestrator.py` initial_state.

---

## 6. Data flow

Per run:

1. Orchestrator initializes `state` with empty defaults for all reproducibility fields (`tool_calls_log: []` is the only new key needed in initial_state).
2. Agents populate their respective state fields as they run (already do — unchanged behaviour).
3. `sql_writer_node` additionally appends to `state['tool_calls_log']` on every invocation (cumulative across retries).
4. `_audit_trail` node fires at the END of every flow — success path, halt path, max-retries-exhausted path, clarification halt.
5. `build_and_log(state, total_ms)` reads every field from state using `state.get(name, default)`.
6. `AuditEvent` instance is created; the daemon thread writes one JSON line to `audit_log.jsonl`.

Feedback path is identical but triggered from Streamlit UI (`_submit_feedback` / `_submit_and_retry` in `app.py`):

1. UI's Yes/No or "Retry with Correction" button fires.
2. `build_feedback_record(msg, session_state, pipeline_result, ...)` reads from the stored pipeline_result (which IS the orchestrator's returned state dict).
3. `FeedbackRecord` instantiated; daemon thread writes one JSON line to `feedback_log.jsonl`.

The two paths share the same source-of-truth (state dict) so the captured shapes are identical.

---

## 7. Error handling

- The writers already wrap in `try / except` at the function boundary (`audit_writer.py:198-238` for `build_and_log`; `feedback_store.py` similarly). Pipeline is never blocked by audit failures.
- Missing fields fall back to dataclass defaults (empty string / empty list / empty dict).
- A query that halts at `context_loader` (LLM failure) writes an entry with empty `schema_context`, `platform_context`, etc. — correct semantics: those agents never ran.
- No new failure modes introduced. The new fields are pure data passthrough.

---

## 8. Testing

Two test additions:

### 8.1 `tests/test_audit_writer.py` (NEW or extend)

- Pin: an AuditEvent built from a fully-populated state captures every one of the 13 new fields with the correct value.
- Pin: an AuditEvent built from a halt-at-context-loader state has safe empty defaults for the agents-never-ran fields (`schema_context==""`, `platform_context==""`, `tool_calls_log==[]`, etc.) — no crashes, no missing keys.
- Pin: `tool_calls_log` accumulates across multiple sql_writer attempts (simulate retry by passing a state with pre-existing `tool_calls_log` entries; verify the new entries append, not replace).
- ~30 LOC of test code, 4 tests.

### 8.2 `tests/test_feedback_store.py` (NEW or extend)

- Pin: a FeedbackRecord built from a fully-populated pipeline_result captures every one of the 7 new fields.
- Pin: missing pipeline_result fields produce safe defaults.
- ~20 LOC, 2 tests.

### 8.3 `tests/test_sql_writer.py` (extend)

- Pin: `sql_writer_node` returns a state dict containing `tool_calls_log` as a list (even when the SQL Writer made zero tool calls, the key must exist and be a list).
- Pin: across two simulated sql_writer invocations on the same state, the `tool_calls_log` list grows (cumulative, not replaced).
- ~15 LOC, 2 tests.

**Final test count: 242 → ~248** (242 baseline + 8 new pins).

Existing tests stay green (no behavioural change to the 14 agents beyond a single return-dict extension; the orchestrator's initial_state gets one new key).

---

## 9. Implementation order (preview — full sequencing comes from writing-plans)

1. `state/context.py`: add `tool_calls_log` to GraphState.
2. `core/orchestrator.py`: add `"tool_calls_log": []` to initial_state.
3. `agents/sql_writer.py`: surface `tool_calls_log` into the return dict (cumulative).
4. `tests/test_sql_writer.py`: pin the propagation. Run suite — confirm green.
5. `utils/audit_writer.py`: extend `AuditEvent` + `build_and_log` with the 13 new fields.
6. `tests/test_audit_writer.py`: 4 new pins. Run suite.
7. `utils/feedback_store.py`: extend `FeedbackRecord` + `build_feedback_record` with the 7 new fields.
8. `tests/test_feedback_store.py`: 2 new pins. Run suite.
9. Manual sanity-check: invoke `_node6_pipeline_smoke.py` once, confirm a new entry appears in `audit_log.jsonl` with all the new fields populated and non-empty for a passing run.

Each step ends with `py -3.11 -m pytest tests/ -q` passing.

---

## 10. Migration / rollback

- **No migration needed** for existing log entries: forward-only.
- **Rollback path:** `git revert` the final commit if the schema breaks something downstream. The new fields are additive — existing readers ignore unknown keys.
- **Storage:** entries grow from ~1 KB to ~10-30 KB. Worst case ~1 GB/year at 100 prompts/day. Fits 30 GB EBS comfortably.

---

## 11. Open questions

None. All ambiguities resolved during brainstorm:
- Inspection workflow: grep / jq directly (no CLI tool) — resolved.
- Raw LLM capture: deferred to Approach 3 / future — out of scope here.
- PII redaction: deferred — single-tenant EC2.
- File rotation: deferred — retrofittable.
- Backfill: deferred — forward-only.

---

## 12. Memory entries to update after applied

- New: `project-persistent-logging` — what this change shipped + the symmetric audit/feedback schema
- Update `project-known-path-removal` — append a "follow-up: persistent logging landed 2026-05-21" note linking to the new memory

---

End of design spec.
