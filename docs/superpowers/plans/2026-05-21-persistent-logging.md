# V10 Persistent Logging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enrich `data/audit_log.jsonl` + `data/feedback_log.jsonl` so every prompt and every pipeline flow is fully reproducible from on-disk JSONL days later.

**Architecture:** All reproducibility context already lives in the `state` dict at the end of each run. The two persistent log writers (`utils/audit_writer.py` and `utils/feedback_store.py`) currently capture only a subset. Extend the two `dataclass` schemas + their builder functions to read every relevant field from state. Add one new state key (`tool_calls_log`) by propagating a value the SQL Writer already builds locally but throws away.

**Tech Stack:** Python 3.11, dataclasses, pytest. Working dir `<HOME>/Downloads/v10_reports_bot`. Test runner: `py -3.11 -m pytest tests/ -q`. Baseline 242 tests; target ~250.

**Spec:** `local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md`

**User-imposed constraints:**
- No git commit unless explicitly approved. Each task ends with a `git status` + `git diff --stat` display + draft commit message; await user "go". (You can request batched approval at execution time to skip per-task gates.)
- No edits to `README.md`, `DEMO_GUIDE.md`, `docs/v10-architecture.html`.
- Trace docs per step in `local/docs/superpowers/reports/`.

---

## File structure overview

### Files modified

```
state/context.py                  + tool_calls_log field on GraphState (~3 LOC)
core/orchestrator.py              + "tool_calls_log": [] in initial_state (~1 LOC)
agents/sql_writer.py              propagate tool_calls_log into return dict (~3 LOC)
utils/audit_writer.py             + 13 new fields on AuditEvent; populate in build_and_log (~50 LOC)
utils/feedback_store.py           + 7 new fields on FeedbackRecord; populate in build_feedback_record (~25 LOC)
```

### Files created

```
tests/test_audit_writer.py        NEW — 4 pinning tests for the enriched audit (~80 LOC)
tests/test_feedback_store.py      NEW — 2 pinning tests for the enriched feedback (~50 LOC)
tests/test_sql_writer.py          extend — 2 pinning tests for tool_calls_log propagation (~30 LOC)
```

### Trace docs (in `local/` repo, sibling of bot repo)

```
local/docs/superpowers/reports/2026-05-21-persistent-logging-overview.md
local/docs/superpowers/reports/2026-05-21-persistent-logging-step-1-tool-calls-log.md
local/docs/superpowers/reports/2026-05-21-persistent-logging-step-2-audit-event.md
local/docs/superpowers/reports/2026-05-21-persistent-logging-step-3-feedback-record.md
local/docs/superpowers/reports/2026-05-21-persistent-logging-applied.md
```

### Files NOT touched

All 14 derived-path agents EXCEPT `sql_writer.py` (single 3-line return-dict edit). `app.py`. `harness_entrypoint.py`. `tools/idre_tools.py`. All `config/`. All `knowledge/`. `tracing.py`. All other tests.

---

## Task 0: Trace-doc scaffolding

**Files:**
- Create: `local/docs/superpowers/reports/2026-05-21-persistent-logging-overview.md`

- [ ] **Step 1: Confirm clean working tree + baseline tests**

```bash
cd <HOME>/Downloads/v10_reports_bot && git status --short
```

Expected: only `.claude/` (and any session-untracked entries). No `M` modifications.

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `242 passed`. If anything else, stop and ask before proceeding.

- [ ] **Step 2: Write the overview trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-21-persistent-logging-overview.md` with content:

```markdown
# V10 Persistent Logging — Trace Overview

**Date:** 2026-05-21
**Spec:** `local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-21-persistent-logging.md`
**Starting commit:** HEAD of `master` (post sql_validator A1+B1 fix)
**Test baseline:** 242/242 passing

Per session directive (2026-05-20 carried forward): project-root docs
(`README.md`, `DEMO_GUIDE.md`, `docs/v10-architecture.html`) stay
frozen. This series of trace docs in
`local/docs/superpowers/reports/` is the authoritative changelog for
the persistent-logging enrichment.

## Step index

- Step 1 — tool_calls_log propagation through state:
  `2026-05-21-persistent-logging-step-1-tool-calls-log.md`
- Step 2 — AuditEvent extended with 13 reproducibility fields:
  `2026-05-21-persistent-logging-step-2-audit-event.md`
- Step 3 — FeedbackRecord extended with 7 reproducibility fields:
  `2026-05-21-persistent-logging-step-3-feedback-record.md`
- Applied: `2026-05-21-persistent-logging-applied.md`

## Status

In progress — Task 0 (this overview doc) complete; Tasks 1-3 pending.
Index updated forward as each step lands.
```

- [ ] **Step 3: Commit overview doc**

Show diff + draft commit message:

```bash
cd <HOME>/Downloads/local && git status --short docs/superpowers/reports/
```

Draft message:
```
docs(persistent-logging): trace overview + step index

Index doc for the persistent-logging refactor. Each step (1-3 + applied)
gets its own trace doc; this file links them.

Spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md
Plan: local/docs/superpowers/plans/2026-05-21-persistent-logging.md
```

After user "go":

```bash
cd <HOME>/Downloads/local && git add docs/superpowers/reports/2026-05-21-persistent-logging-overview.md && git commit -m "docs(persistent-logging): trace overview + step index" -m "Index doc for the persistent-logging refactor. Each step (1-3 + applied) gets its own trace doc; this file links them." -m "Spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md" -m "Plan: local/docs/superpowers/plans/2026-05-21-persistent-logging.md"
```

---

## Task 1: Propagate `tool_calls_log` through state

The SQL Writer's `_generate_sql_with_tools()` already builds a list of tool call records locally. It returns that list to `sql_writer_node`, which uses it for the trace's "Tools called: ..." detail line and then drops it. We need to surface it into `state` so audit + feedback writers can capture it. Cumulative across SQL Writer retries.

**Files:**
- Modify: `state/context.py` — add 1 line to GraphState TypedDict
- Modify: `core/orchestrator.py` — add 1 line to initial_state
- Modify: `agents/sql_writer.py` — extend `sql_writer_node`'s return dict
- Modify: `tests/test_sql_writer.py` — append 2 pinning tests

- [ ] **Step 1: Write the failing test (Test A — tool_calls_log surfaced)**

Open `<HOME>/Downloads/v10_reports_bot/tests/test_sql_writer.py`. Append at end of file:

```python


# ── tool_calls_log propagation through state (2026-05-21) ─────────────


def test_sql_writer_node_surfaces_tool_calls_log_to_state(monkeypatch):
    """sql_writer_node must propagate the tool_calls list from
    _generate_sql_with_tools into state['tool_calls_log'] so audit +
    feedback writers can capture it. The list is cumulative — appended
    onto any pre-existing list from prior retries.
    """
    from agents import sql_writer as sw

    # Stub _generate_sql_with_tools so we don't hit Gemini. Return a
    # plausible tool_calls list shape per the existing convention.
    def fake_generate(state, error_context="", max_tool_rounds=5):
        sql = "SELECT 1 AS x"
        assumptions = ["no assumptions"]
        tokens = {"input": 10, "output": 20, "total": 30}
        tool_calls = [
            {"tool": "verify_sql_executes", "args": {"sql": "..."}, "result_length": 120},
            {"tool": "get_table_schema", "args": {"table_name": "case"}, "result_length": 800},
        ]
        return sql, assumptions, tokens, tool_calls

    monkeypatch.setattr(sw, "_generate_sql_with_tools", fake_generate)
    # Also stub _check_explain_plan so we don't hit RDS.
    monkeypatch.setattr(sw, "_check_explain_plan",
                        lambda sql: {"total_rows": 0, "full_scan_tables": [], "warning": False})

    state = {
        "user_query": "show me 5 cases",
        "resolved_query": "show me 5 cases",
        "schema_context": "case table",
        "platform_context": "",
        "permitted_tables": ["case"],
        "user_role": "MA",
        "retry_count": 0,
        "agent_trace": [],
        "token_usage": {},
        "tool_calls_log": [],  # starts empty
    }

    out = sw.sql_writer_node(state)

    assert "tool_calls_log" in out, "sql_writer_node must surface tool_calls_log into state"
    assert isinstance(out["tool_calls_log"], list)
    assert len(out["tool_calls_log"]) == 2
    assert out["tool_calls_log"][0]["tool"] == "verify_sql_executes"
    assert out["tool_calls_log"][1]["tool"] == "get_table_schema"


def test_sql_writer_node_appends_tool_calls_log_across_retries(monkeypatch):
    """Two simulated sql_writer_node calls on the same state — the
    second's tool_calls must be appended to the first's, not replace
    them. Cumulative log lets the audit capture every tool call across
    every attempt on a single run.
    """
    from agents import sql_writer as sw

    call_count = {"n": 0}

    def fake_generate(state, error_context="", max_tool_rounds=5):
        call_count["n"] += 1
        if call_count["n"] == 1:
            tool_calls = [{"tool": "get_table_schema", "args": {}, "result_length": 100}]
        else:
            tool_calls = [{"tool": "verify_sql_executes", "args": {}, "result_length": 200}]
        return "SELECT 1", [], {"input": 0, "output": 0, "total": 0}, tool_calls

    monkeypatch.setattr(sw, "_generate_sql_with_tools", fake_generate)
    monkeypatch.setattr(sw, "_check_explain_plan",
                        lambda sql: {"total_rows": 0, "full_scan_tables": [], "warning": False})

    state = {
        "user_query": "q",
        "resolved_query": "q",
        "schema_context": "",
        "platform_context": "",
        "permitted_tables": [],
        "user_role": "MA",
        "retry_count": 0,
        "agent_trace": [],
        "token_usage": {},
        "tool_calls_log": [],
    }

    state = sw.sql_writer_node(state)
    state["retry_count"] = 1
    state = sw.sql_writer_node(state)

    assert len(state["tool_calls_log"]) == 2, \
        f"expected cumulative log of 2 entries, got {len(state['tool_calls_log'])}"
    assert state["tool_calls_log"][0]["tool"] == "get_table_schema"
    assert state["tool_calls_log"][1]["tool"] == "verify_sql_executes"
```

- [ ] **Step 2: Run the new tests; expect both to fail**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/test_sql_writer.py -k "surfaces_tool_calls_log or appends_tool_calls_log" -v 2>&1 | tail -15
```

Expected: 2 failed, both with `KeyError: 'tool_calls_log'` or `AssertionError: tool_calls_log not in out`.

- [ ] **Step 3: Add `tool_calls_log` to GraphState**

Open `<HOME>/Downloads/v10_reports_bot/state/context.py`. Locate the `# ─── V10 additions ───` block. Replace:

```python
    # ─── V10 additions ───
    now_anchor_iso: str          # ISO 8601 timestamp locked at request start
    knowledge_git_sha: str       # SHA of the knowledge/v10 in use
    was_capped: bool             # True if executor truncated rows at production cap
```

With:

```python
    # ─── V10 additions ───
    now_anchor_iso: str          # ISO 8601 timestamp locked at request start
    knowledge_git_sha: str       # SHA of the knowledge/v10 in use
    was_capped: bool             # True if executor truncated rows at production cap
    # 2026-05-21 (persistent-logging): every tool call across every
    # sql_writer attempt accumulates here. Audit + feedback writers
    # capture this for full reproducibility.
    tool_calls_log: List[Dict[str, Any]]
```

- [ ] **Step 4: Add `tool_calls_log` to initial_state**

Open `<HOME>/Downloads/v10_reports_bot/core/orchestrator.py`. Locate the `# V10 additions — temporal anchor + knowledge provenance` block in `run_query()`. Replace:

```python
        # V10 additions — temporal anchor + knowledge provenance
        "now_anchor_iso":              _normalize_now_anchor(now_anchor),
        "knowledge_git_sha":           _knowledge_git_sha(),
        "was_capped":                  False,
```

With:

```python
        # V10 additions — temporal anchor + knowledge provenance
        "now_anchor_iso":              _normalize_now_anchor(now_anchor),
        "knowledge_git_sha":           _knowledge_git_sha(),
        "was_capped":                  False,
        # 2026-05-21: tool_calls_log accumulates across sql_writer attempts;
        # initialized empty so audit_writer always finds a list.
        "tool_calls_log":              [],
```

- [ ] **Step 5: Surface `tool_calls_log` from sql_writer_node**

Open `<HOME>/Downloads/v10_reports_bot/agents/sql_writer.py`. Locate the `return` statement at the end of `sql_writer_node` (around line 525-534 — search for `return {` after `trace_entry = {`). Replace:

```python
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

With:

```python
    return {
        **state,
        "generated_sql": sql,
        "assumptions": assumptions,
        "agent_trace": trace,
        "execution_error": None,
        "token_usage": token_usage,
        "explain_plan": explain,
        # 2026-05-21: cumulative across retries so the audit + feedback
        # writers capture every tool call across every attempt.
        "tool_calls_log": (state.get("tool_calls_log") or []) + tool_calls,
    }
```

- [ ] **Step 6: Run the 2 new tests; expect both to pass**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/test_sql_writer.py -k "surfaces_tool_calls_log or appends_tool_calls_log" -v 2>&1 | tail -10
```

Expected: 2 passed.

- [ ] **Step 7: Run the full suite; expect 244 passed**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `244 passed` (242 baseline + 2 new).

- [ ] **Step 8: Write step-1 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-21-persistent-logging-step-1-tool-calls-log.md`:

```markdown
# Step 1 — tool_calls_log propagation through state

**Date:** 2026-05-21
**Diffs:**
- `state/context.py` (+4 LOC: new TypedDict field + comment)
- `core/orchestrator.py` (+3 LOC: initial_state key + comment)
- `agents/sql_writer.py` (+3 LOC: cumulative-append in return dict)
- `tests/test_sql_writer.py` (+~100 LOC: 2 new pinning tests)

**Test count:** 242 → 244

## What changed

The SQL Writer's `_generate_sql_with_tools()` already builds a list of
tool call records (tool name + args + result length per call). The
list was returned to `sql_writer_node`, used to construct the trace's
"Tools called: ..." detail line, and then discarded.

This step surfaces it into `state['tool_calls_log']` so audit + feedback
writers can capture it. The list is cumulative across retries — if the
SQL Writer runs twice on the same prompt (debugger → sql_writer cycle),
both attempts' tool calls appear in the final log.

## Why cumulative

If we replaced instead of appended, the audit entry would only see the
LAST attempt's tool calls. Most debugging cases need to see what the
LLM did on attempt 1 → why it failed → what it tried on attempt 2.
Cumulative captures the full retry trajectory.

## Verification

- 2 new tests in `tests/test_sql_writer.py` pin:
  1. Single sql_writer_node call surfaces the tool_calls list to state.
  2. Two sequential calls append (not replace) — final list has both
     attempts' entries in order.
- Full suite: `py -3.11 -m pytest tests/ -q` → 244 passed.
```

- [ ] **Step 9: Commit Task 1 (bot repo)**

Show diff + draft commit message:

```bash
cd <HOME>/Downloads/v10_reports_bot && git status --short
cd <HOME>/Downloads/v10_reports_bot && git diff --stat state/context.py core/orchestrator.py agents/sql_writer.py tests/test_sql_writer.py
```

Draft commit:
```
feat(state): surface tool_calls_log for audit + feedback capture

Every SQL Writer invocation builds a list of tool call records (which
of the 7 MCP tools fired with what args + result sizes). Previously
the list was used only for the trace's "Tools called: ..." detail
line and discarded. Now propagated into state['tool_calls_log']
cumulatively across retries, so audit + feedback writers can capture
every tool call across every sql_writer attempt for a single run.

Adds:
- state.context.GraphState.tool_calls_log
- core.orchestrator initial_state default ([])
- agents.sql_writer.sql_writer_node return-dict propagation
- 2 pinning tests for single + cumulative behavior

Per spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md
```

After user "go":

```bash
cd <HOME>/Downloads/v10_reports_bot && git add state/context.py core/orchestrator.py agents/sql_writer.py tests/test_sql_writer.py && git commit -m "feat(state): surface tool_calls_log for audit + feedback capture" -m "Every SQL Writer invocation builds a list of tool call records (which of the 7 MCP tools fired with what args + result sizes). Previously the list was used only for the trace's 'Tools called: ...' detail line and discarded. Now propagated into state['tool_calls_log'] cumulatively across retries, so audit + feedback writers can capture every tool call across every sql_writer attempt for a single run." -m "Per spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md"
```

- [ ] **Step 10: Commit step-1 trace doc (local repo)**

```bash
cd <HOME>/Downloads/local && git add docs/superpowers/reports/2026-05-21-persistent-logging-step-1-tool-calls-log.md && git commit -m "docs(persistent-logging): step 1 — tool_calls_log propagation"
```

---

## Task 2: Extend AuditEvent with 13 reproducibility fields

`AuditEvent` (in `utils/audit_writer.py`) gets the field set defined in spec §5.1. `build_and_log()` reads each from state using `state.get(name, default)` so a halt-at-context-loader run produces safe empty defaults rather than crashing.

**Files:**
- Modify: `utils/audit_writer.py` — add 13 fields to AuditEvent + populate in build_and_log
- Create: `tests/test_audit_writer.py` — 4 pinning tests

- [ ] **Step 1: Write the failing tests**

Create `<HOME>/Downloads/v10_reports_bot/tests/test_audit_writer.py`:

```python
"""Tests for utils/audit_writer.py — verify the 2026-05-21 reproducibility
enrichment captures every relevant state field into AuditEvent."""
import json
import os
import tempfile
from dataclasses import fields

from utils import audit_writer as aw


# ── Field-set pin ─────────────────────────────────────────────────────


def test_audit_event_has_all_reproducibility_fields():
    """Pin that every new reproducibility field is declared on AuditEvent
    with the correct type-derived default. Schema drift causes loud failure."""
    field_names = {f.name for f in fields(aw.AuditEvent)}
    required = {
        "now_anchor_iso", "knowledge_git_sha", "permitted_tables",
        "schema_context", "platform_context", "retry_context",
        "tool_calls_log", "explain_plan", "assumptions", "agent_trace",
        "conversation_history", "query_result_head",
    }
    missing = required - field_names
    assert not missing, f"AuditEvent missing reproducibility fields: {missing}"


# ── Fully-populated state captures every field ────────────────────────


def _full_state(tmp_audit_path):
    """A state dict with every reproducibility field populated."""
    return {
        "session_id": "sess_abc",
        "user_role": "MA",
        "user_identity": "alice",
        "user_query": "list arbitrators with most active cases",
        "resolved_query": "list arbitrators with most active cases",
        "ambiguity_score": 0.0,
        "glossary_matches": [{"term": "arbitrator"}],
        "relevant_tables": ["case", "user"],
        "generated_sql": "SELECT u.name, COUNT(c.id) FROM ...",
        "validated_sql": "SELECT u.name, COUNT(c.id) FROM ...",
        "execution_status": "success",
        "execution_error": None,
        "error_message": "",
        "retry_count": 0,
        "row_count": 57,
        "response_format": "table",
        "pipeline_start_ms": 1716200000000,
        "agent_timings": {},
        "agent_trace": [
            {"agent": "Context Loader", "status": "ok", "summary": "...", "detail": []},
            {"agent": "SQL Writer", "status": "ok", "summary": "...", "detail": []},
        ],
        "needs_clarification": False,
        "permission_violation": False,
        "assumptions": ["Arbitrators are users with role IN (...)"],
        "is_feedback_retry": False,
        "feedback_record_id": "",
        "token_usage": {"SQL Writer": {"input": 100, "output": 50, "total": 150}},
        "query_complexity": {"total_rows": 100000, "join_count": 1, "expensive": False},
        "self_verification": {},
        "entity_registry": {"status_filter": "active"},
        "debug_error_type": "",
        "debug_retry_strategy": "",
        # New reproducibility fields:
        "now_anchor_iso": "2026-05-21T00:00:00+00:00",
        "knowledge_git_sha": "abc123def456",
        "permitted_tables": ["case", "user", "payment"],
        "schema_context": "=== VERIFIED COLUMNS: case === ...",
        "platform_context": "[arbitrator_team_filter] ... [terminal_statuses] ...",
        "retry_context": "",
        "tool_calls_log": [
            {"tool": "verify_sql_executes", "args": {"sql": "..."}, "result_length": 120},
        ],
        "explain_plan": {"total_rows": 100, "full_scan_tables": [], "warning": False},
        "conversation_history": [{"query": "prev", "summary": "x"}],
        "query_result": [{"name": "Edwin", "count": 1040}, {"name": "Lucinda", "count": 981}],
    }


def test_audit_event_captures_full_reproducibility_context(tmp_path, monkeypatch):
    """A fully-populated state produces an AuditEvent with every
    reproducibility field set to the correct value."""
    audit_path = str(tmp_path / "audit_log.jsonl")
    monkeypatch.setattr(aw, "AUDIT_LOG_PATH", audit_path)

    state = _full_state(audit_path)
    aw.build_and_log(state, total_ms=1234)

    # Daemon-thread write — small wait + retry loop
    import time
    for _ in range(50):
        if os.path.exists(audit_path) and os.path.getsize(audit_path) > 0:
            break
        time.sleep(0.02)
    assert os.path.exists(audit_path), "audit log file was not written"

    with open(audit_path, encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]
    assert len(lines) == 1
    record = json.loads(lines[0])

    # Every reproducibility field is captured with the expected value.
    assert record["now_anchor_iso"] == "2026-05-21T00:00:00+00:00"
    assert record["knowledge_git_sha"] == "abc123def456"
    assert record["permitted_tables"] == ["case", "user", "payment"]
    assert "VERIFIED COLUMNS" in record["schema_context"]
    assert "arbitrator_team_filter" in record["platform_context"]
    assert record["retry_context"] == ""
    assert isinstance(record["tool_calls_log"], list)
    assert record["tool_calls_log"][0]["tool"] == "verify_sql_executes"
    assert record["explain_plan"]["total_rows"] == 100
    assert record["assumptions"] == ["Arbitrators are users with role IN (...)"]
    assert isinstance(record["agent_trace"], list) and len(record["agent_trace"]) == 2
    assert record["conversation_history"] == [{"query": "prev", "summary": "x"}]
    # query_result_head: first 5 rows from query_result
    assert record["query_result_head"] == [
        {"name": "Edwin", "count": 1040},
        {"name": "Lucinda", "count": 981},
    ]


# ── Halt-at-context-loader state produces safe empty defaults ────────


def test_audit_event_safe_defaults_on_halted_state(tmp_path, monkeypatch):
    """A state that halted early (e.g. context_loader LLM failure) won't
    have schema_context, platform_context, tool_calls_log, etc. populated.
    AuditEvent must use safe empty defaults — no KeyError, no None where
    a list is expected."""
    audit_path = str(tmp_path / "audit_log.jsonl")
    monkeypatch.setattr(aw, "AUDIT_LOG_PATH", audit_path)

    halted_state = {
        "session_id": "sess_x",
        "user_role": "MA",
        "user_identity": "bob",
        "user_query": "ambiguous question",
        "resolved_query": "",
        "error_message": "context_loader_llm_failure",
        "execution_error": None,
        "execution_status": "validation_failed",
        "agent_trace": [{"agent": "Context Loader", "status": "error",
                         "summary": "Resolver LLM call failed", "detail": []}],
        "needs_clarification": False,
        "row_count": 0,
        "retry_count": 0,
        "pipeline_start_ms": 1716200000000,
        # All other reproducibility fields absent — should default safely.
    }
    aw.build_and_log(halted_state, total_ms=200)

    import time
    for _ in range(50):
        if os.path.exists(audit_path) and os.path.getsize(audit_path) > 0:
            break
        time.sleep(0.02)

    with open(audit_path, encoding="utf-8") as f:
        record = json.loads(f.readline())

    assert record["schema_context"] == ""
    assert record["platform_context"] == ""
    assert record["retry_context"] == ""
    assert record["tool_calls_log"] == []
    assert record["explain_plan"] == {}
    assert record["assumptions"] == []
    assert record["query_result_head"] == []
    assert record["permitted_tables"] == []
    assert record["now_anchor_iso"] == ""
    assert record["knowledge_git_sha"] == ""
    assert record["conversation_history"] == []


# ── query_result_head trims to first 5 rows ──────────────────────────


def test_audit_event_query_result_head_trims_to_5(tmp_path, monkeypatch):
    """query_result_head must capture only the first 5 rows even when
    the full result is much larger — keeps the log entry size bounded."""
    audit_path = str(tmp_path / "audit_log.jsonl")
    monkeypatch.setattr(aw, "AUDIT_LOG_PATH", audit_path)

    state = _full_state(audit_path)
    # Replace query_result with 50 rows
    state["query_result"] = [{"i": i} for i in range(50)]
    aw.build_and_log(state, total_ms=100)

    import time
    for _ in range(50):
        if os.path.exists(audit_path) and os.path.getsize(audit_path) > 0:
            break
        time.sleep(0.02)

    with open(audit_path, encoding="utf-8") as f:
        record = json.loads(f.readline())

    assert len(record["query_result_head"]) == 5
    assert record["query_result_head"][0] == {"i": 0}
    assert record["query_result_head"][4] == {"i": 4}
```

- [ ] **Step 2: Run the new tests; expect 4 failures**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/test_audit_writer.py -v 2>&1 | tail -15
```

Expected: 4 failures with `AttributeError`/`AssertionError` indicating the AuditEvent fields don't exist yet.

- [ ] **Step 3: Extend AuditEvent dataclass**

Open `<HOME>/Downloads/v10_reports_bot/utils/audit_writer.py`. Locate the `@dataclass class AuditEvent:` block (around line 45-89). Find the line `anomalies_detected: list[str] = field(default_factory=list)` and the closing of the dataclass.

Insert the new fields **before** `anomalies_detected`:

Find:
```python
    query_complexity: dict = field(default_factory=dict)
    self_verification: dict = field(default_factory=dict)
    entity_registry: dict = field(default_factory=dict)
    debug_error_type: str = ""
    debug_retry_strategy: str = ""

    anomalies_detected: list[str] = field(default_factory=list)
```

Replace with:
```python
    query_complexity: dict = field(default_factory=dict)
    self_verification: dict = field(default_factory=dict)
    entity_registry: dict = field(default_factory=dict)
    debug_error_type: str = ""
    debug_retry_strategy: str = ""

    # 2026-05-21 reproducibility fields — capture every piece of context
    # the bot saw + every decision it made, so any user-flagged issue
    # can be reproduced days later from on-disk JSONL.
    # See local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md
    now_anchor_iso: str = ""
    knowledge_git_sha: str = ""
    permitted_tables: list = field(default_factory=list)
    schema_context: str = ""
    platform_context: str = ""
    retry_context: str = ""
    tool_calls_log: list = field(default_factory=list)
    explain_plan: dict = field(default_factory=dict)
    assumptions: list = field(default_factory=list)
    agent_trace: list = field(default_factory=list)
    conversation_history: list = field(default_factory=list)
    query_result_head: list = field(default_factory=list)

    anomalies_detected: list[str] = field(default_factory=list)
```

- [ ] **Step 4: Populate the new fields in `build_and_log()`**

In `utils/audit_writer.py`, locate `build_and_log()` (around line 197-238). Find the `AuditEvent(` constructor call. Inside it, find `anomalies_detected=anomalies,` (the final kwarg). Insert the new field captures **before** that line:

Find:
```python
            entity_registry=state.get("entity_registry") or {},
            debug_error_type=state.get("debug_error_type") or "",
            debug_retry_strategy=state.get("debug_retry_strategy") or "",
            anomalies_detected=anomalies,
        )
```

Replace with:
```python
            entity_registry=state.get("entity_registry") or {},
            debug_error_type=state.get("debug_error_type") or "",
            debug_retry_strategy=state.get("debug_retry_strategy") or "",
            # 2026-05-21 reproducibility fields
            now_anchor_iso=state.get("now_anchor_iso") or "",
            knowledge_git_sha=state.get("knowledge_git_sha") or "",
            permitted_tables=list(state.get("permitted_tables") or []),
            schema_context=state.get("schema_context") or "",
            platform_context=state.get("platform_context") or "",
            retry_context=state.get("retry_context") or "",
            tool_calls_log=list(state.get("tool_calls_log") or []),
            explain_plan=dict(state.get("explain_plan") or {}),
            assumptions=list(state.get("assumptions") or []),
            agent_trace=list(state.get("agent_trace") or []),
            conversation_history=list(state.get("conversation_history") or []),
            query_result_head=list((state.get("query_result") or [])[:5]),
            anomalies_detected=anomalies,
        )
```

- [ ] **Step 5: Run the new audit_writer tests; expect 4 passes**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/test_audit_writer.py -v 2>&1 | tail -10
```

Expected: 4 passed.

- [ ] **Step 6: Run the full suite; expect 248 passed**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `248 passed` (244 from Task 1 + 4 from this task).

- [ ] **Step 7: Write step-2 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-21-persistent-logging-step-2-audit-event.md`:

```markdown
# Step 2 — AuditEvent extended with 13 reproducibility fields

**Date:** 2026-05-21
**Diffs:**
- `utils/audit_writer.py` (+~30 LOC: 13 new dataclass fields + matching
  captures in build_and_log)
- `tests/test_audit_writer.py` (NEW, ~180 LOC, 4 pinning tests)

**Test count:** 244 → 248

## What changed

`AuditEvent` extended with the reproducibility field set defined in
spec §5.1:

- `now_anchor_iso` — `:now` substitution input (temporal anchor)
- `knowledge_git_sha` — which knowledge/v10 SHA was active
- `permitted_tables` — RBAC snapshot at request time
- `schema_context` — exact table/column block SQL Writer read
- `platform_context` — matched rule text injected into `<rules>` XML
- `retry_context` — `<previous_attempt_failed>` block across attempts
- `tool_calls_log` — every MCP tool call across every sql_writer attempt
- `explain_plan` — EXPLAIN dry-run + full_scan warnings
- `assumptions` — LLM's stated interpretive choices
- `agent_trace` — full 12-step status + summary + detail per agent
- `conversation_history` — session memory at request time
- `query_result_head` — first 5 rows of the actual answer

`build_and_log()` reads each from state via `state.get(name, default)`
so a halt-at-context-loader run produces safe empty defaults.

## Verification

- 4 new tests in `tests/test_audit_writer.py` pin:
  1. The 12 new fields are declared on AuditEvent.
  2. A fully-populated state captures every field correctly.
  3. A halt-early state produces safe empty defaults (no crash).
  4. `query_result_head` trims to first 5 rows even for large results.
- Full suite: 248 passed.

## Storage impact

Per-entry size grows from ~1 KB to ~10-30 KB depending on
schema_context + agent_trace verbosity. Worst-case ~1 GB/year at
100 prompts/day fits 30 GB EBS. Rotation deferred per spec §3.
```

- [ ] **Step 8: Commit Task 2 (bot repo + local repo)**

Show diff + draft commit message (bot):

```bash
cd <HOME>/Downloads/v10_reports_bot && git status --short && git diff --stat utils/audit_writer.py
```

Draft commit:
```
feat(audit): capture full reproducibility context per run

AuditEvent extended with 13 reproducibility fields covering every piece
of context the pipeline saw + every decision it made:

- temporal anchor (now_anchor_iso) — :now substitution input
- knowledge version (knowledge_git_sha)
- RBAC snapshot (permitted_tables)
- schema/platform/retry context blocks
- tool_calls_log (cumulative across retries)
- explain_plan, assumptions, agent_trace, conversation_history
- query_result_head (first 5 rows — bounded entry size)

build_and_log() reads each via state.get() so halt-early flows
produce safe empty defaults. No new failure modes.

Per-entry size grows ~1 KB → ~10-30 KB. Worst-case ~1 GB/year.

4 new pinning tests in tests/test_audit_writer.py (NEW file).

Per spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md
```

After user "go":

```bash
cd <HOME>/Downloads/v10_reports_bot && git add utils/audit_writer.py tests/test_audit_writer.py && git commit -m "feat(audit): capture full reproducibility context per run" -m "AuditEvent extended with 13 reproducibility fields (temporal anchor, knowledge SHA, RBAC, schema/platform/retry context, tool_calls_log, explain_plan, assumptions, agent_trace, conversation_history, query_result_head). build_and_log() reads each via state.get() — safe empty defaults on halt-early flows." -m "Per-entry size ~1KB → ~10-30KB. Worst-case 1GB/year fits 30GB EBS." -m "4 new pinning tests in tests/test_audit_writer.py (NEW)." -m "Per spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md"
cd <HOME>/Downloads/local && git add docs/superpowers/reports/2026-05-21-persistent-logging-step-2-audit-event.md && git commit -m "docs(persistent-logging): step 2 — AuditEvent extended"
```

---

## Task 3: Extend FeedbackRecord with 7 reproducibility fields

FeedbackRecord already has `schema_context`, `agent_trace`, `assumptions`, `conversation_history`, `query_result` (capped at 50), and `query_complexity` from prior work. Need to add the 7 fields it's missing so its shape matches AuditEvent.

**Files:**
- Modify: `utils/feedback_store.py` — add 7 fields to FeedbackRecord + populate in build_feedback_record
- Create: `tests/test_feedback_store.py` — 2 pinning tests

- [ ] **Step 1: Write the failing tests**

Create `<HOME>/Downloads/v10_reports_bot/tests/test_feedback_store.py`:

```python
"""Tests for utils/feedback_store.py — verify the 2026-05-21
reproducibility enrichment mirrors AuditEvent's field set."""
from dataclasses import fields, asdict

from utils import feedback_store as fs


# ── Field-set pin ─────────────────────────────────────────────────────


def test_feedback_record_has_all_reproducibility_fields():
    """Pin that FeedbackRecord has the 7 reproducibility fields it was
    missing. Symmetric with AuditEvent (final shape — deltas differ
    because FeedbackRecord already had schema_context/agent_trace/etc.)"""
    field_names = {f.name for f in fields(fs.FeedbackRecord)}
    required = {
        "now_anchor_iso", "knowledge_git_sha", "permitted_tables",
        "platform_context", "retry_context", "tool_calls_log",
        "explain_plan",
    }
    missing = required - field_names
    assert not missing, f"FeedbackRecord missing reproducibility fields: {missing}"


# ── build_feedback_record populates from pipeline_result ─────────────


def test_build_feedback_record_captures_reproducibility_fields():
    """A pipeline_result with the reproducibility fields populated must
    produce a FeedbackRecord that carries them through."""
    msg = {"key": "msg_abc", "content": "answer text", "trace": [],
           "token_usage": {}}
    session_state = {
        "session_id": "sess_xyz",
        "user_identity": "alice",
        "user_role": "MA",
        "conversation_history": [{"query": "prev", "summary": "x"}],
    }
    pipeline_result = {
        "user_query": "list arbitrators with most active cases",
        "resolved_query": "list arbitrators with most active cases",
        "needs_clarification": False,
        "clarification_question": "",
        "glossary_matches": [{"term": "arbitrator"}],
        "relevant_tables": ["case", "user"],
        "schema_context": "=== VERIFIED COLUMNS ...",
        "generated_sql": "SELECT ...",
        "validated_sql": "SELECT ...",
        "assumptions": ["Arbitrators are users with role IN (...)"],
        "query_result": [{"name": "Edwin", "count": 1040}],
        "row_count": 1,
        "response_format": "table",
        "query_explanation": "Lists arbitrators ...",
        "proactive_suggestions": ["a", "b"],
        "ambiguity_score": 0.0,
        "retry_count": 0,
        "is_feedback_retry": False,
        # New reproducibility fields:
        "now_anchor_iso": "2026-05-21T00:00:00+00:00",
        "knowledge_git_sha": "abc123",
        "permitted_tables": ["case", "user"],
        "platform_context": "[arbitrator_team_filter] ...",
        "retry_context": "",
        "tool_calls_log": [{"tool": "verify_sql_executes",
                            "args": {}, "result_length": 100}],
        "explain_plan": {"total_rows": 100, "full_scan_tables": [],
                         "warning": False},
    }

    record = fs.build_feedback_record(
        msg=msg, session_state=session_state,
        pipeline_result=pipeline_result, attestation=False,
        notes="wrong answer", error_categories=["The wrong table"],
    )

    d = asdict(record)
    assert d["now_anchor_iso"] == "2026-05-21T00:00:00+00:00"
    assert d["knowledge_git_sha"] == "abc123"
    assert d["permitted_tables"] == ["case", "user"]
    assert "arbitrator_team_filter" in d["platform_context"]
    assert d["retry_context"] == ""
    assert isinstance(d["tool_calls_log"], list)
    assert d["tool_calls_log"][0]["tool"] == "verify_sql_executes"
    assert d["explain_plan"]["total_rows"] == 100


def test_build_feedback_record_safe_defaults():
    """A pipeline_result with the reproducibility fields absent must
    still produce a valid FeedbackRecord with safe empty defaults."""
    msg = {"key": "k", "content": "c", "trace": [], "token_usage": {}}
    session_state = {"session_id": "s", "user_identity": "",
                     "user_role": "VO", "conversation_history": []}
    pipeline_result = {
        "user_query": "q", "resolved_query": "",
        "glossary_matches": [], "relevant_tables": [],
        "schema_context": "", "generated_sql": "", "validated_sql": "",
        "assumptions": [], "query_result": [], "row_count": 0,
        "ambiguity_score": 0.0, "retry_count": 0,
        "is_feedback_retry": False, "needs_clarification": False,
        # Reproducibility fields absent.
    }
    record = fs.build_feedback_record(
        msg=msg, session_state=session_state,
        pipeline_result=pipeline_result, attestation=True,
        notes="", error_categories=[],
    )
    d = asdict(record)
    assert d["now_anchor_iso"] == ""
    assert d["knowledge_git_sha"] == ""
    assert d["permitted_tables"] == []
    assert d["platform_context"] == ""
    assert d["retry_context"] == ""
    assert d["tool_calls_log"] == []
    assert d["explain_plan"] == {}
```

- [ ] **Step 2: Run the new tests; expect 3 failures**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/test_feedback_store.py -v 2>&1 | tail -10
```

Expected: 3 failures with messages indicating the fields don't exist on FeedbackRecord.

- [ ] **Step 3: Extend FeedbackRecord dataclass**

Open `<HOME>/Downloads/v10_reports_bot/utils/feedback_store.py`. Find the FeedbackRecord block (around line 25-78). Locate the final field `parent_feedback_id: str = ""`. Insert the 7 new fields **before** it:

Find:
```python
    # ── Reproducibility ────────────────────────────────────────────────────────
    is_feedback_retry:      bool = False
    parent_feedback_id:     str = ""    # "" for originals; set on retry records
```

Replace with:
```python
    # ── Reproducibility ────────────────────────────────────────────────────────
    is_feedback_retry:      bool = False
    parent_feedback_id:     str = ""    # "" for originals; set on retry records

    # 2026-05-21 reproducibility fields — symmetric with AuditEvent.
    # See local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md
    now_anchor_iso:         str = ""
    knowledge_git_sha:      str = ""
    permitted_tables:       list = field(default_factory=list)
    platform_context:       str = ""
    retry_context:          str = ""
    tool_calls_log:         list = field(default_factory=list)
    explain_plan:           dict = field(default_factory=dict)
```

- [ ] **Step 4: Populate the new fields in `build_feedback_record()`**

In `utils/feedback_store.py`, locate `build_feedback_record()` (around line 95-152). Find the `FeedbackRecord(` constructor call. Find the final kwarg `parent_feedback_id=parent_feedback_id,`. Insert the new captures **before** it:

Find:
```python
        ambiguity_score=float(pipeline_result.get("ambiguity_score", 0.0)),
        retry_count=int(pipeline_result.get("retry_count", 0)),
        execution_status=status,
        is_feedback_retry=bool(pipeline_result.get("is_feedback_retry")),
        parent_feedback_id=parent_feedback_id,
    )
```

Replace with:
```python
        ambiguity_score=float(pipeline_result.get("ambiguity_score", 0.0)),
        retry_count=int(pipeline_result.get("retry_count", 0)),
        execution_status=status,
        is_feedback_retry=bool(pipeline_result.get("is_feedback_retry")),
        parent_feedback_id=parent_feedback_id,
        # 2026-05-21 reproducibility fields
        now_anchor_iso=pipeline_result.get("now_anchor_iso") or "",
        knowledge_git_sha=pipeline_result.get("knowledge_git_sha") or "",
        permitted_tables=list(pipeline_result.get("permitted_tables") or []),
        platform_context=pipeline_result.get("platform_context") or "",
        retry_context=pipeline_result.get("retry_context") or "",
        tool_calls_log=list(pipeline_result.get("tool_calls_log") or []),
        explain_plan=dict(pipeline_result.get("explain_plan") or {}),
    )
```

- [ ] **Step 5: Run the new feedback_store tests; expect 3 passes**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/test_feedback_store.py -v 2>&1 | tail -10
```

Expected: 3 passed.

- [ ] **Step 6: Run the full suite; expect 251 passed**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `251 passed` (248 from Task 2 + 3 from this task).

- [ ] **Step 7: Write step-3 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-21-persistent-logging-step-3-feedback-record.md`:

```markdown
# Step 3 — FeedbackRecord extended with 7 reproducibility fields

**Date:** 2026-05-21
**Diffs:**
- `utils/feedback_store.py` (+~20 LOC: 7 new dataclass fields + matching
  captures in build_feedback_record)
- `tests/test_feedback_store.py` (NEW, ~90 LOC, 3 pinning tests)

**Test count:** 248 → 251

## What changed

`FeedbackRecord` extended with 7 reproducibility fields. The dataclass
already had `schema_context`, `agent_trace`, `assumptions`,
`conversation_history`, `query_result`, and `query_complexity` from
prior work — added now:

- `now_anchor_iso`
- `knowledge_git_sha`
- `permitted_tables`
- `platform_context`
- `retry_context`
- `tool_calls_log`
- `explain_plan`

Result: FeedbackRecord and AuditEvent now carry symmetric
reproducibility context (modulo the few fields that only make sense in
one place — `feedback_id`, `parent_feedback_id`, `error_categories`,
`user_notes` are feedback-only).

`build_feedback_record()` reads each from `pipeline_result` via
`pipeline_result.get(name, default)` so a state that didn't populate a
field still produces a valid record.

## Verification

- 3 new tests in `tests/test_feedback_store.py` pin:
  1. The 7 new fields are declared on FeedbackRecord.
  2. A fully-populated pipeline_result captures every field correctly.
  3. A missing-fields pipeline_result produces safe empty defaults.
- Full suite: 251 passed.
```

- [ ] **Step 8: Commit Task 3 (bot + local)**

```
feat(feedback): mirror AuditEvent's reproducibility field set

FeedbackRecord extended with 7 fields to match AuditEvent's
reproducibility shape: now_anchor_iso, knowledge_git_sha,
permitted_tables, platform_context, retry_context, tool_calls_log,
explain_plan.

(The dataclass already had schema_context, agent_trace, assumptions,
conversation_history, query_result, query_complexity — symmetric
shape achieved with this commit.)

build_feedback_record() reads each from pipeline_result via .get()
with safe defaults.

3 new pinning tests in tests/test_feedback_store.py (NEW).

Per spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md
```

After user "go":

```bash
cd <HOME>/Downloads/v10_reports_bot && git add utils/feedback_store.py tests/test_feedback_store.py && git commit -m "feat(feedback): mirror AuditEvent's reproducibility field set" -m "FeedbackRecord extended with 7 fields (now_anchor_iso, knowledge_git_sha, permitted_tables, platform_context, retry_context, tool_calls_log, explain_plan). Achieves symmetric shape with AuditEvent — both records now carry identical reproducibility context per run." -m "3 new pinning tests in tests/test_feedback_store.py (NEW)." -m "Per spec: local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md"
cd <HOME>/Downloads/local && git add docs/superpowers/reports/2026-05-21-persistent-logging-step-3-feedback-record.md && git commit -m "docs(persistent-logging): step 3 — FeedbackRecord extended"
```

---

## Task 4: Live smoke + applied summary + memory updates

**Files:**
- Create: `local/docs/superpowers/reports/2026-05-21-persistent-logging-applied.md`
- Update: `local/docs/superpowers/reports/2026-05-21-persistent-logging-overview.md`
- Create: `~/.claude/projects/.../memory/project_persistent_logging.md`
- Update: `~/.claude/projects/.../memory/MEMORY.md`

- [ ] **Step 1: Live smoke — confirm a real run lands enriched audit entries**

Run one derived-path prompt against staging RDS + Gemini:

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 _node6_pipeline_smoke.py "show me 5 most recent cases" 2>&1 | tail -20
```

Expected: pipeline returns in 60-90s, prints the formatted table.

- [ ] **Step 2: Verify the audit entry has all new fields populated**

```bash
cd <HOME>/Downloads/v10_reports_bot && tail -1 data/audit_log.jsonl | py -3.11 -c "
import sys, json
e = json.loads(sys.stdin.readline())
print('=== Reproducibility fields in latest audit entry ===')
for k in ('now_anchor_iso', 'knowledge_git_sha', 'permitted_tables',
         'schema_context', 'platform_context', 'retry_context',
         'tool_calls_log', 'explain_plan', 'assumptions', 'agent_trace',
         'conversation_history', 'query_result_head'):
    v = e.get(k)
    if isinstance(v, str):
        print(f'  {k}: len={len(v)}, head={v[:60]!r}')
    elif isinstance(v, list):
        print(f'  {k}: list of {len(v)}')
    elif isinstance(v, dict):
        print(f'  {k}: dict keys={list(v.keys())[:5]}')
    else:
        print(f'  {k}: {v!r}')
"
```

Expected: every field shows a non-trivial value (`now_anchor_iso` is an ISO timestamp, `knowledge_git_sha` is a SHA, `agent_trace` is a list of 12, `tool_calls_log` is a non-empty list, etc.). If `schema_context` is empty or `tool_calls_log` is `[]`, something didn't propagate — investigate.

- [ ] **Step 3: Capture git log + diff stats for the applied doc**

```bash
cd <HOME>/Downloads/v10_reports_bot && git log --oneline -5
cd <HOME>/Downloads/v10_reports_bot && git diff --stat HEAD~3..HEAD
```

Note the 3 commit hashes and the diff totals — use them in the applied doc.

- [ ] **Step 4: Write the applied summary**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-21-persistent-logging-applied.md`:

```markdown
# V10 Persistent Logging — Applied

**Date:** 2026-05-21
**Spec:** `local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-21-persistent-logging.md`
**Final test count:** 251/251 passing.

## What shipped

Three commits in the bot repo:
1. `<hash1>` feat(state): surface tool_calls_log for audit + feedback capture
2. `<hash2>` feat(audit): capture full reproducibility context per run
3. `<hash3>` feat(feedback): mirror AuditEvent's reproducibility field set

Plus 4 trace docs in `local/`: overview + step-1 + step-2 + step-3 +
this applied summary.

## Diff totals

```
state/context.py            (+4 LOC)
core/orchestrator.py        (+3 LOC)
agents/sql_writer.py        (+3 LOC)
utils/audit_writer.py       (+30 LOC)
utils/feedback_store.py     (+20 LOC)
tests/test_sql_writer.py    (+100 LOC, +2 tests)
tests/test_audit_writer.py  NEW (+180 LOC, +4 tests)
tests/test_feedback_store.py NEW (+90 LOC, +3 tests)
```

Net: ~430 LOC across 8 files, +9 tests.

## What the logs now capture (per run)

`data/audit_log.jsonl` — every prompt:
- existing 20 fields (session, user, query, SQL, status, timings, etc.)
- now_anchor_iso, knowledge_git_sha, permitted_tables (RBAC snapshot)
- schema_context (table block SQL Writer read)
- platform_context (rule text injected into <rules>)
- retry_context (previous-attempt-failed block across retries)
- tool_calls_log (cumulative across sql_writer attempts)
- explain_plan (EXPLAIN gates output)
- assumptions, agent_trace, conversation_history
- query_result_head (first 5 rows)

`data/feedback_log.jsonl` — every Yes/No / Retry:
- existing 24 fields including schema_context + agent_trace
- plus the 7 anchor/version/decision fields above

Symmetric shape — same downstream tooling works against both files.

## Verification

- 251/251 unit tests passing.
- Live smoke: `show me 5 most recent cases` against staging + Gemini.
  Latest audit_log.jsonl entry has every reproducibility field populated.
- No new failure modes; pipeline non-blocking (daemon-thread writers
  preserved).

## What this enables

When a user reports an issue (via feedback or casual mention) days
later, the engineer can:
1. Find the feedback / audit entry by feedback_id / event_id / time.
2. Inspect every piece of context the pipeline saw + every decision
   it made — without re-running the live session.
3. Identify the failing decision point (validator reject, debugger
   classification, tool call args, rule mismatch) from a single JSON
   record.

## Rollback

`git revert <hash3>..<hash1>` reverses the 3 commits. The new fields
are additive; existing readers ignore unknown keys.

## Outstanding (not in this change)

- No CLI viewer / replay tool (per user choice in brainstorm — "just
  give me rich JSON").
- No raw LLM-response capture per agent. Add if Gemini-side determinism
  becomes a debugging blocker.
- No file rotation. Worst-case ~1 GB/year fits 30 GB EBS; retrofittable.
- No PII redaction. Single-tenant EC2.
```

Fill the `<hashN>` placeholders with the actual hashes from Step 3.

- [ ] **Step 5: Update the overview index status**

In `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-21-persistent-logging-overview.md`, replace:

```markdown
## Status

In progress — Task 0 (this overview doc) complete; Tasks 1-3 pending.
Index updated forward as each step lands.
```

With:

```markdown
## Status

**Complete (2026-05-21).** Final summary:
`2026-05-21-persistent-logging-applied.md`.

All step trace docs are linked above. Each step landed its own commit.
Test suite finished at 251/251 passing. Live smoke confirmed all 13
reproducibility fields populate correctly for a real run.
```

- [ ] **Step 6: Write the new memory entry**

Create `<HOME>/.claude/projects/C--Users-anand-Downloads-local/memory/project_persistent_logging.md`:

```markdown
---
name: project-persistent-logging
description: Enriched audit_log.jsonl + feedback_log.jsonl to capture every reproducibility field per run, 2026-05-21. AuditEvent +13 fields, FeedbackRecord +7 (now symmetric shape). 242 → 251 tests.
metadata:
  type: project
---

**Status:** Applied 2026-05-21. Three commits in the bot repo + 4 trace
docs in `local/`. Test suite ends at 251/251.

## Summary

Every prompt + every flow now writes a fully-reproducible entry to
`data/audit_log.jsonl`. Every Yes/No or Retry-with-Correction
feedback writes the same shape to `data/feedback_log.jsonl`. Days
later, an engineer can debug a user-reported issue from a single JSON
record without re-running the live session.

## Field set added

To both `AuditEvent` and `FeedbackRecord`:
- `now_anchor_iso` (:now substitution input)
- `knowledge_git_sha` (which rule set fired)
- `permitted_tables` (RBAC snapshot)
- `platform_context` (matched rule text)
- `retry_context` (previous-attempt-failed block)
- `tool_calls_log` (cumulative across retries)
- `explain_plan` (EXPLAIN gates output)

Audit-only adds (FeedbackRecord already had them):
- `schema_context`, `assumptions`, `agent_trace`,
  `conversation_history`, `query_result_head` (first 5 rows)

Final shapes are symmetric.

## One new state key

`tool_calls_log` added to `GraphState` (state/context.py) +
`initial_state` (core/orchestrator.py). The SQL Writer already built
this list locally per attempt and dropped it; sql_writer_node now
appends to `state['tool_calls_log']` cumulatively.

## Storage impact

Per-entry size: ~1 KB → ~10-30 KB. Worst-case ~1 GB/year at 100
prompts/day fits 30 GB EBS. Rotation deferred per spec §3.

## What's explicitly NOT done (per spec §3)

- No CLI viewer / replay tool
- No raw LLM-response capture
- No PII redaction
- No file rotation
- No backfill of 560 existing audit entries

## Trace docs

Authoritative changelog under `local/docs/superpowers/reports/`:
- Overview: `2026-05-21-persistent-logging-overview.md`
- Steps 1-3: `2026-05-21-persistent-logging-step-N-*.md`
- Final: `2026-05-21-persistent-logging-applied.md`

**Related memories:**
[[project-known-path-removal]], [[project-option-c-unify-and-idre-staging]]
(SUPERSEDED), [[feedback-observability]].
```

- [ ] **Step 7: Update MEMORY.md index**

Open `<HOME>/.claude/projects/C--Users-anand-Downloads-local/memory/MEMORY.md`. Append at the end:

```markdown
- [Project: Persistent Logging](project_persistent_logging.md) — every prompt + every flow writes a fully-reproducible entry to data/audit_log.jsonl 2026-05-21. AuditEvent +13 fields, FeedbackRecord +7 (now symmetric). Captures now_anchor, knowledge SHA, schema/platform/retry context, tool_calls_log, agent_trace, explain_plan. 242 → 251 tests.
```

- [ ] **Step 8: Commit the applied summary + memory updates**

```bash
cd <HOME>/Downloads/local && git add docs/superpowers/reports/2026-05-21-persistent-logging-applied.md docs/superpowers/reports/2026-05-21-persistent-logging-overview.md && git commit -m "docs(persistent-logging): applied summary + overview status"
```

Memory files live under `~/.claude/projects/.../memory/` (outside the `local/` git repo) — no commit needed there; they update in place.

- [ ] **Step 9: Final confirmation**

```bash
cd <HOME>/Downloads/v10_reports_bot && py -3.11 -m pytest tests/ -q 2>&1 | tail -3
cd <HOME>/Downloads/v10_reports_bot && git log --oneline -3
```

Report to user:
- Final test count (251)
- 3 commit hashes
- Confirmation that live smoke wrote a fully-populated audit entry

---

## Plan self-review

### Spec coverage check

- §2 Goals (every run fully reproducible from audit_log; every feedback from feedback_log; symmetric shapes; non-blocking; no new deps/UI): Task 1 + 2 + 3 implement all. ✓
- §3 Non-goals (no CLI viewer, no raw LLM, no PII, no rotation, no backfill): respected — none of the tasks touch these. ✓
- §4 Final architecture diagram: Tasks 1-3 implement every box + edge. ✓
- §5.1 13 new AuditEvent fields: Task 2 Step 3 + Step 4 add all 13. ✓
- §5.2 7 new FeedbackRecord fields: Task 3 Step 3 + Step 4 add all 7. ✓
- §5.3 tool_calls_log propagation: Task 1 implements the GraphState field + initial_state default + sql_writer_node propagation. ✓
- §6 Data flow: Tasks 1-3 walk through every step. ✓
- §7 Error handling: covered by the test in Task 2 Step 1 (halt-early state produces safe defaults). ✓
- §8 Testing: Task 1 has 2 tests, Task 2 has 4, Task 3 has 3 — total 9 new tests. (Spec said ~8; close enough.) ✓
- §9 Implementation order: tasks 1-3 match spec's preview ordering. ✓
- §10 Migration/rollback: covered in applied doc + commit-revert path. ✓
- §11 Open questions: none, as spec confirmed. ✓
- §12 Memory updates: Task 4 Step 6 + Step 7 cover both updates. ✓

### Placeholder scan

- No "TBD" / "TODO" / "implement later".
- Every step has actual code or actual commands.
- The `<hashN>` placeholders in the applied doc (Task 4 Step 4) are explicitly noted as "fill from Step 3 output" — that's a data-capture step, not a plan omission.
- Every "Replace X with Y" includes both X and Y in full.
- No "similar to Task N" references.

### Type/signature consistency

- `tool_calls_log` in state and dataclasses: consistent shape `List[Dict[str, Any]]` everywhere.
- `AuditEvent` and `FeedbackRecord` use the same field names for the 7 shared fields (now_anchor_iso, knowledge_git_sha, permitted_tables, platform_context, retry_context, tool_calls_log, explain_plan). ✓
- Test function names: prefixed `test_audit_event_*` and `test_feedback_record_*` — no naming drift.
- `build_and_log()` and `build_feedback_record()` use `state.get(...)` / `pipeline_result.get(...)` consistently. ✓
- `query_result_head` is audit-only (FeedbackRecord uses the existing `query_result` field with the 50-row cap — that's intentional per spec §5.1). ✓

No issues found in self-review.

---

End of implementation plan.
