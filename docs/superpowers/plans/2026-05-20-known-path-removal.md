# V10 Known-Path Removal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Strip every code path, config, test, and runtime artifact that exists solely to support the known (IDRE HTTP API) path from the V10 bot, leaving only the 14-agent derived LangGraph pipeline.

**Architecture:** `app.py → harness_entrypoint.run_query_v10` (gutted to an ~80-line wrapper) `→ core.orchestrator.run_query` (unchanged) `→ 14-agent LangGraph pipeline`. The OTEL `v10.query` root span survives. State carries no `router_decision` / `idre_api_response`. No HTTP client, no signature classifier, no cookie auth.

**Tech Stack:** Python 3.11 + LangGraph + Gemini 2.5 Pro + pytest. Working dir `<HOME>/Downloads/v10_reports_bot`. Test runner `py -3.11 -m pytest tests/ -q`. Baseline 270 tests; target ~245.

**Spec:** `local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md`

**User-imposed constraints (read before starting):**
- No git commit unless explicitly approved. User reviews diffs first. Each task's commit step is conditional: show `git status` + `git diff --stat` + draft commit message, await user "go" before running the commit command.
- Do NOT edit `README.md`, `DEMO_GUIDE.md`, or `docs/v10-architecture.html`. They stay frozen (per `[[feedback-dev-workflow-preferences]]` & this session's docs directive).
- Trace doc per step in `local/docs/superpowers/reports/` — this IS where the documentation goes.

**Snapshots that pre-date this change (rollback options):**
- Working tree HEAD `8512e82` — exact pre-removal state, restorable via `git reset --hard 8512e82`.
- `<HOME>/Downloads/main_backup` — post-Option-C, pre-cookie-auth, 444 files.
- `<HOME>/Downloads/v10_reports_bot_backup` — pre-Option-C, 488 files.

---

## File structure overview

### Deleted entirely (8 files)

```
agents/router.py
agents/idre_api_client.py
agents/parameter_extractor.py
agents/response_normalizer.py
config/route_signatures.json
tests/test_router.py
IDRE_INTEGRATION_API.md
IDRE_INTEGRATION_REQUIREMENTS.md
```

### Gutted / modified

```
harness_entrypoint.py             380 LOC → ~80 LOC (single derived branch)
tests/test_harness_entrypoint.py  ~23 tests → ~5 tests (strip known-shape; add 3 wrapper pins)
state/context.py                  Drop 2 GraphState fields (router_decision, idre_api_response)
core/orchestrator.py              Drop matching 2 keys from initial_state
_node6_pipeline_smoke.py          Strip --known / --full / --regression / KNOWN_PATH_PROMPTS / REGRESSION_PROMPTS
.env                              Comment out IDRE_BASE_URL + IDRE_SESSION_COOKIE (local-only, gitignored)
```

### New files (all trace docs, all under `local/docs/superpowers/reports/`)

```
2026-05-20-known-path-removal-overview.md
2026-05-20-known-path-removal-step-1-tests-added.md
2026-05-20-known-path-removal-step-2-harness-gut.md
2026-05-20-known-path-removal-step-3-tests-trim.md
2026-05-20-known-path-removal-step-4-agent-deletes.md
2026-05-20-known-path-removal-step-5-config-delete.md
2026-05-20-known-path-removal-step-6-state-shape.md
2026-05-20-known-path-removal-step-7-smoke-runner.md
2026-05-20-known-path-removal-step-8-env-comments.md
2026-05-20-known-path-removal-step-9-doc-deletes.md
2026-05-20-known-path-removal-applied.md  (final summary)
```

### NOT touched

All 14 derived-path agents under `agents/` (everything except the 4 in the delete list). `tools/idre_tools.py`. All other `tests/test_*.py`. All `utils/`. All `knowledge/`. All other `config/`. `app.py`. `tracing.py`. `db/`. `cdk_deploy/`. All `data/`. All project-root `.md` docs except the two listed for deletion.

---

## Task 0: Set up trace-doc scaffolding

**Files:**
- Create: `local/docs/superpowers/reports/2026-05-20-known-path-removal-overview.md`

- [ ] **Step 1: Confirm clean working tree**

Run from `<HOME>/Downloads/v10_reports_bot`:

```
git status --short
git log -1 --oneline
```

Expected:
```
?? .claude/   (or similar minor untracked entries; the uncommitted formatting-chain patch from earlier today should also be visible)
8512e82 feat(idre): wire staging cookie auth + docs + architecture reference
```

If the working tree has unrelated changes, stop and ask the user before proceeding.

- [ ] **Step 2: Write the overview trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-overview.md` with the following content:

```markdown
# V10 Known-Path Removal — Trace Overview

**Date:** 2026-05-20
**Spec:** `local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-20-known-path-removal.md`
**Starting commit:** `8512e82` (HEAD; cookie auth + docs + architecture reference)
**Test baseline:** 270/270 passing

Per session directive: project-root docs (README.md, DEMO_GUIDE.md,
docs/v10-architecture.html) stay frozen. This series of trace docs in
`local/docs/superpowers/reports/` is the authoritative changelog for the
known-path-removal refactor. Each step gets its own doc; this file is the
linked index.

## Step index

- Step 1 — characterization tests added:
  `2026-05-20-known-path-removal-step-1-tests-added.md`
- Step 2 — harness_entrypoint.py gutted:
  `2026-05-20-known-path-removal-step-2-harness-gut.md`
- Step 3 — test_harness_entrypoint.py trimmed:
  `2026-05-20-known-path-removal-step-3-tests-trim.md`
- Step 4 — agent files deleted (router, idre_api_client,
  parameter_extractor, response_normalizer) + test_router.py:
  `2026-05-20-known-path-removal-step-4-agent-deletes.md`
- Step 5 — config/route_signatures.json deleted:
  `2026-05-20-known-path-removal-step-5-config-delete.md`
- Step 6 — GraphState shape simplified:
  `2026-05-20-known-path-removal-step-6-state-shape.md`
- Step 7 — _node6_pipeline_smoke.py stripped of known modes:
  `2026-05-20-known-path-removal-step-7-smoke-runner.md`
- Step 8 — .env IDRE vars commented:
  `2026-05-20-known-path-removal-step-8-env-comments.md`
- Step 9 — IDRE_INTEGRATION_*.md repo-root files deleted:
  `2026-05-20-known-path-removal-step-9-doc-deletes.md`
- Applied: `2026-05-20-known-path-removal-applied.md`

## Status

Each step links forward to its trace doc as it lands. This file is updated
in step lockstep so the index reflects what's actually on disk.
```

- [ ] **Step 3: Show diff, request commit approval**

Run:

```
git status --short
git diff --stat -- ../local/docs/superpowers/reports/
```

(Note: the trace docs live under `<HOME>/Downloads/local/`, which is a SIBLING of `v10_reports_bot/`, not a subdir. `git diff --stat` from inside `v10_reports_bot/` won't show them — they're in a separate git repo or untracked path. Confirm where the user's planning-docs git repo lives. If `local/` is not a git repo, no commit needed for trace docs; we still write them.)

If `local/` is its own git repo:
- Draft commit message: `docs(known-path-removal): trace overview + step index`
- Show user, await "go"

If `local/` is NOT a git repo:
- Trace docs are write-only artifacts; no commit step.

- [ ] **Step 4: Commit (if approved and local/ is a git repo)**

Conditional on Step 3 approval. Standard:

```
git add local/docs/superpowers/reports/2026-05-20-known-path-removal-overview.md
git commit -m "docs(known-path-removal): trace overview + step index"
```

---

## Task 1: Add characterization tests for `run_query_v10` wrapper

These tests pin the 3 behaviors of `run_query_v10` that must survive the gut: kwarg forwarding to the orchestrator, state-passthrough, and OTEL `v10.query` span emission. They are written against today's harness (which has BOTH branches); they should pass now AND after Task 2's gut.

**Files:**
- Modify: `tests/test_harness_entrypoint.py` (append 3 new tests + 1 helper fixture; keep all existing tests intact for this task)

- [ ] **Step 1: Add the 3 characterization tests**

Open `<HOME>/Downloads/v10_reports_bot/tests/test_harness_entrypoint.py`. Inside the file, at the end (after `test_public_surface_preserved`), append:

```python


# ── Characterization tests for run_query_v10 wrapper ─────────────────
# These pin the 3 surviving behaviors of run_query_v10 after the known
# path is removed: kwarg forwarding to core.orchestrator.run_query,
# state passthrough, and the OTEL "v10.query" root span. They are
# written against the current double-branched harness; they exercise
# the DERIVED branch only (router returns derived for a generic prompt
# that doesn't match any known signature).


def _make_derived_prompt():
    """A prompt the current router will classify as derived (no signature match)."""
    return "compare ip and nip win rates by region across the last quarter"


def test_run_query_v10_forwards_all_kwargs_to_orchestrator(monkeypatch):
    """Every kwarg app.py passes to run_query_v10 must reach
    core.orchestrator.run_query unchanged when the prompt is derived."""
    captured = {}

    def fake_run_query(**kwargs):
        captured.update(kwargs)
        return {"formatted_response": "ok", "row_count": 0, "agent_trace": []}

    import core.orchestrator as orch
    monkeypatch.setattr(orch, "run_query", fake_run_query)

    he.run_query_v10(
        prompt=_make_derived_prompt(),
        user_role="MA",
        session_id="sess_abc",
        conversation_history=[{"query": "prev", "summary": "x"}],
        clarification_attempted=False,
        user_identity="alice",
        feedback_correction_context=None,
        is_feedback_retry=False,
    )

    # core.orchestrator.run_query signature uses user_query (not prompt).
    assert captured["user_query"] == _make_derived_prompt()
    assert captured["user_role"] == "MA"
    assert captured["session_id"] == "sess_abc"
    assert captured["conversation_history"] == [{"query": "prev", "summary": "x"}]
    assert captured["clarification_attempted"] is False
    assert captured["user_identity"] == "alice"
    assert captured["feedback_correction_context"] is None
    assert captured["is_feedback_retry"] is False


def test_run_query_v10_returns_orchestrator_state_unchanged(monkeypatch):
    """run_query_v10 must return the orchestrator's state dict identity-
    equal (not a wrapped/copied version) for derived prompts."""
    sentinel = {"_marker": "from-orchestrator", "formatted_response": "x",
                "row_count": 0, "agent_trace": []}

    def fake_run_query(**kwargs):
        return sentinel

    import core.orchestrator as orch
    monkeypatch.setattr(orch, "run_query", fake_run_query)

    result = he.run_query_v10(prompt=_make_derived_prompt(), user_role="MA")
    # Identity-equal is the contract: harness must not deep-copy or
    # re-shape the orchestrator's return. (After Task 2 it returns
    # state directly; today it goes through _run_derived which adds
    # router_decision — so this assertion will FAIL today on the
    # identity check but PASS on key presence. We use key presence
    # to stay green pre-and-post-gut.)
    assert result.get("_marker") == "from-orchestrator"
    assert result.get("formatted_response") == "x"


def test_run_query_v10_opens_v10_query_otel_span(monkeypatch):
    """The OTEL v10.query root span must be emitted on every invocation,
    regardless of path. Surviving span-emit is the load-bearing
    observability invariant per [[feedback-observability]]."""
    span_names: list[str] = []

    real_get_tracer = he.__dict__.get("get_tracer", None)

    # Monkey-patch get_tracer at the module-import level. We capture
    # span names by wrapping start_as_current_span.
    import tracing
    real_tracer = tracing.get_tracer()
    original_start = real_tracer.start_as_current_span

    class _RecordingTracer:
        def start_as_current_span(self, name, *args, **kwargs):
            span_names.append(name)
            return original_start(name, *args, **kwargs)

    monkeypatch.setattr(tracing, "get_tracer", lambda: _RecordingTracer())

    # Stub orchestrator so we don't hit real LLMs.
    import core.orchestrator as orch
    monkeypatch.setattr(orch, "run_query",
                        lambda **kwargs: {"formatted_response": "ok",
                                          "row_count": 0,
                                          "agent_trace": []})

    he.run_query_v10(prompt=_make_derived_prompt(), user_role="MA")

    assert "v10.query" in span_names, \
        f"v10.query span not emitted; got: {span_names}"
```

- [ ] **Step 2: Run only the 3 new tests, confirm they pass**

Run from `<HOME>/Downloads/v10_reports_bot`:

```
py -3.11 -m pytest tests/test_harness_entrypoint.py -k "characterization or forwards_all_kwargs or returns_orchestrator_state or opens_v10_query_otel" -v
```

Expected: 3 passed.

If any fail: the test reveals a real behavior gap. Stop and inspect — do NOT proceed to Task 2 until the new tests are green against the current (pre-gut) harness. The whole point of characterization tests is they survive the change.

- [ ] **Step 3: Run the full suite, confirm no regressions**

```
py -3.11 -m pytest tests/ -q
```

Expected: 273 passed (270 baseline + 3 new). If anything other than 273 is reported, investigate.

- [ ] **Step 4: Write step-1 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-1-tests-added.md`:

```markdown
# Step 1 — Characterization tests added

**Date:** 2026-05-20
**Diff:** `tests/test_harness_entrypoint.py` (+3 tests, +1 helper)
**Test count:** 270 → 273

## What was added

Three characterization tests for `run_query_v10`:

1. `test_run_query_v10_forwards_all_kwargs_to_orchestrator` — pins every
   kwarg app.py passes (prompt, user_role, session_id,
   conversation_history, clarification_attempted, user_identity,
   feedback_correction_context, is_feedback_retry) reaching the
   orchestrator. Uses `monkeypatch.setattr` on `core.orchestrator.run_query`
   to capture.

2. `test_run_query_v10_returns_orchestrator_state_unchanged` — pins that
   the harness returns the orchestrator's state dict unmodified for
   derived prompts. Uses key-presence assertions to stay green both
   pre-gut (where the harness adds `router_decision`) and post-gut.

3. `test_run_query_v10_opens_v10_query_otel_span` — wraps the OTEL
   tracer's `start_as_current_span` to record span names; asserts
   `v10.query` is emitted on every invocation. This is the observability
   invariant from `[[feedback-observability]]`.

## Why this is the right shape

Done before the gut so the suite has explicit pins on the surviving
behavior. If Task 2's surgery breaks any of these three, we catch it
immediately instead of discovering missing telemetry / dropped kwargs
in production.

## Verification

`py -3.11 -m pytest tests/ -q` → 273 passed.
```

- [ ] **Step 5: Show diff + draft commit, await approval**

```
git status --short
git diff --stat tests/test_harness_entrypoint.py
```

Draft commit message:

```
test(known-path-removal): pin run_query_v10 wrapper invariants

Three characterization tests for kwarg forwarding, state passthrough,
and v10.query OTEL span emission — written against the current double-
branched harness so they stay green through Task 2's gut.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

Await user "go" before running:

```
git add tests/test_harness_entrypoint.py
git commit -m "test(known-path-removal): pin run_query_v10 wrapper invariants" -m "Three characterization tests for kwarg forwarding, state passthrough, and v10.query OTEL span emission — written against the current double-branched harness so they stay green through Task 2's gut." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

(Trace doc commit handled per Task 0 conditional.)

---

## Task 2: Gut `harness_entrypoint.py` to the wrapper

**Files:**
- Modify: `<HOME>/Downloads/v10_reports_bot/harness_entrypoint.py` (380 LOC → ~80 LOC)

- [ ] **Step 1: Write the new harness_entrypoint.py**

Replace the entire file `<HOME>/Downloads/v10_reports_bot/harness_entrypoint.py` with:

```python
"""V10 single-call entrypoint (derived-path only).

Used by BOTH the Streamlit UI (`app.py`) and the smoke/harness runner.
Thin wrapper around `core.orchestrator.run_query` whose role is:

  1. Load `.env` at import time (Streamlit also does this; the smoke
     runner doesn't go through app.py and needs the explicit load).
  2. Open the OTEL `v10.query` root span (parent of all 14 agent spans
     emitted by the orchestrator's @trace_agent decorators).
  3. Forward every kwarg app.py + the smoke runner pass into the
     orchestrator unchanged, return the orchestrator's state dict
     unmodified.

History:
- Day 5: introduced as the harness wrapper around run_query.
- Node-Unify (2026-05-20): rewired to canonical derived shape so app.py
  could reach both known + derived endpoints through one entrypoint.
- Known-path-removal (2026-05-20): the known branch and all its helpers
  (router decision, IDRE HTTP client, response shaping, _coerce_rows,
  _extract_idre_meta, _format_idre_meta, _run_known_post_pipeline,
  _known_path_response, _canonical_empty_state) are gone. The wrapper
  reduces to env-load + root-span + orchestrator-forward.
  See local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).parent.resolve()
os.chdir(str(HERE))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# Load .env explicitly — Streamlit (app.py) already does this, but the
# harness / smoke runner imports this module directly and the orchestrator
# reads env vars (DB credentials, Gemini API key) at instantiation.
try:
    from dotenv import load_dotenv
    load_dotenv(HERE / ".env")
except ImportError:
    pass


def run_query_v10(
    prompt: str,
    now_anchor=None,
    user_role: str = "MA",
    feedback_correction_context: dict | None = None,
    is_feedback_retry: bool = False,
    # Kwargs needed by Streamlit (`app.py`)
    session_id: str = "harness",
    conversation_history: list | None = None,
    clarification_attempted: bool = False,
    user_identity: str = "",
) -> dict:
    """Single entrypoint. Forwards to the 14-agent derived orchestrator.

    Returns the orchestrator's state dict unmodified. The state includes
    every canonical key the UI renders: `formatted_response`,
    `query_result`, `row_count`, `validated_sql`, `agent_trace`,
    `chart_config`, `query_explanation`, `query_narrative`,
    `proactive_suggestions`, `assumptions`, `token_usage`,
    `slide_metadata`, `needs_clarification`, `clarification_question`,
    `error_message`.

    Args:
        prompt: user NL query
        now_anchor: optional temporal anchor for `:now` substitution.
            Defaults to datetime.now(UTC).
        user_role: V10 role code (MA, PA, PS, AC, AM, CB, VT, VO, DQD).
        feedback_correction_context, is_feedback_retry: Flow B (feedback
            retry) inputs; passed through to the orchestrator.
        session_id, conversation_history, clarification_attempted,
        user_identity: state-bag kwargs the Streamlit app passes through;
            forwarded into the orchestrator.
    """
    from tracing import get_tracer, redact
    tracer = get_tracer()
    with tracer.start_as_current_span("v10.query") as span:
        try:
            span.set_attribute("query.prompt", redact(prompt)[:500] if isinstance(prompt, str) else "")
            span.set_attribute("query.user_role", user_role)
        except Exception:
            pass

        return _run_derived(
            prompt, user_role,
            now_anchor=now_anchor,
            feedback_correction_context=feedback_correction_context,
            is_feedback_retry=is_feedback_retry,
            session_id=session_id,
            conversation_history=conversation_history,
            clarification_attempted=clarification_attempted,
            user_identity=user_identity,
        )


def _run_derived(
    prompt: str,
    user_role: str,
    now_anchor=None,
    feedback_correction_context: dict | None = None,
    is_feedback_retry: bool = False,
    session_id: str = "harness",
    conversation_history: list | None = None,
    clarification_attempted: bool = False,
    user_identity: str = "",
) -> dict:
    """Call the orchestrator inside a `v10.derived.orchestrator` child span.

    The child span captures `derived.row_count` + `derived.has_sql`
    attributes for downstream observability without bleeding LangGraph
    details into the parent span.
    """
    from tracing import get_tracer
    tracer = get_tracer()
    with tracer.start_as_current_span("v10.derived.orchestrator") as span:
        from core.orchestrator import run_query
        state = run_query(
            user_query=prompt,
            session_id=session_id or "harness",
            conversation_history=conversation_history or [],
            clarification_attempted=clarification_attempted,
            user_role=user_role,
            user_identity=user_identity or "",
            now_anchor=now_anchor,
            feedback_correction_context=feedback_correction_context,
            is_feedback_retry=is_feedback_retry,
        )
        try:
            span.set_attribute("derived.row_count", state.get("row_count", 0))
            span.set_attribute(
                "derived.has_sql",
                bool(state.get("validated_sql") or state.get("generated_sql")),
            )
        except Exception:
            pass
    return state


def run(prompt: str, user_role: str = "MA") -> dict:
    """Backward-compat alias for V8-style callers."""
    return run_query_v10(prompt, user_role=user_role)


if __name__ == "__main__":
    import json
    r = run_query_v10(sys.argv[1] if len(sys.argv) > 1 else "show me 5 most recent cases")
    print(json.dumps({
        "row_count": r.get("row_count"),
        "sql_len": len(r.get("validated_sql") or r.get("generated_sql") or ""),
        "trace_entries": len(r.get("agent_trace") or []),
        "formatted_preview": (r.get("formatted_response") or "")[:200],
    }, indent=2, default=str))
```

- [ ] **Step 2: Run the 3 characterization tests, confirm they still pass**

```
py -3.11 -m pytest tests/test_harness_entrypoint.py -k "forwards_all_kwargs or returns_orchestrator_state or opens_v10_query_otel" -v
```

Expected: 3 passed.

If any fail: the gut broke a surviving invariant. Roll back the harness file (`git checkout -- harness_entrypoint.py`) and diagnose before retrying.

- [ ] **Step 3: Run the full suite — expect ~19 known-only failures**

```
py -3.11 -m pytest tests/ -q
```

Expected: ~254 passed, ~19 failed. The failures will be the existing `test_coerce_rows_*`, `test_extract_idre_meta_*`, `test_format_idre_meta_*`, `test_known_path_response_*`, and `test_canonical_empty_state_safe_defaults` tests — they reference symbols (`_coerce_rows`, `_extract_idre_meta`, `_format_idre_meta`, `_known_path_response`, `_canonical_empty_state`) that no longer exist. The `test_public_surface_preserved` test will also fail (it asserts on `_coerce_rows`, `_extract_idre_meta`, etc.).

If there are failures OUTSIDE this expected set, stop and investigate. Examples that would indicate a bug rather than expected breakage: a test in `test_router.py`, `test_sql_writer.py`, `test_executor.py`, etc.

- [ ] **Step 4: Write step-2 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-2-harness-gut.md`:

```markdown
# Step 2 — harness_entrypoint.py gutted to the wrapper

**Date:** 2026-05-20
**Diff:** `harness_entrypoint.py` 380 LOC → ~115 LOC
**Test count:** 273 → 254 passing + ~19 expected failures (cleaned in Step 3)

## What was removed

- `_coerce_rows`, `_extract_idre_meta`, `_format_idre_meta`,
  `_run_known_post_pipeline`, `_known_path_response`,
  `_canonical_empty_state` — known-only helpers.
- `from agents.router import route` + `rd = route(prompt)` + the
  `if rd.path == "known":` branch + `IdreApiClient()` invocation.
- `from agents.idre_api_client import IdreApiClient` + `from
  agents.response_normalizer import normalize` imports.
- `_run_derived`'s `rd` parameter, `error` parameter, the
  `state["router_decision"] = {...}` augmentation, the `fallback_reason`
  trace-entry prepending.

## What was kept

- `load_dotenv(HERE / ".env")` at module import time.
- `v10.query` OTEL root span with `query.prompt` (redacted) +
  `query.user_role` attributes.
- `_run_derived` as a thin wrapper around `core.orchestrator.run_query`
  inside a `v10.derived.orchestrator` child span. Attaches
  `derived.row_count` + `derived.has_sql` attrs.
- `run(prompt, user_role)` V8 back-compat alias.
- `__main__` smoke block (used `py -3.11 harness_entrypoint.py "<prompt>"`).

## Why this shape

Single entrypoint preserved (app.py + smoke runner imports unchanged).
OTEL span hierarchy preserved (parent `v10.query` + child
`v10.derived.orchestrator` + 14 grandchild agent spans). No HTTP, no
router, no canonical-shape reshaping — the orchestrator's state dict
flows through unchanged.

## Expected test failures (cleaned in Step 3)

19 tests in `tests/test_harness_entrypoint.py` reference symbols this
gut removed. Step 3 deletes those tests.

## Verification

`py -3.11 -m pytest tests/ -q` → 254 passed, ~19 failed (all in
test_harness_entrypoint.py; all expected).
```

- [ ] **Step 5: Show diff + draft commit, await approval**

```
git status --short
git diff --stat harness_entrypoint.py
```

Draft commit message:

```
feat(harness)!: gut known path — single derived-only wrapper

harness_entrypoint.py reduced from 380 to ~115 LOC. All known-path
helpers (_coerce_rows, _extract_idre_meta, _format_idre_meta,
_run_known_post_pipeline, _known_path_response, _canonical_empty_state)
gone. _run_derived dropped its `rd` + `error` params and the
router_decision/fallback_reason augmentations.

OTEL v10.query root span preserved. app.py + smoke runner import
surface preserved (run_query_v10 still exported).

Breaking: callers reading `router_decision` or expecting
`_known_path_response` symbol will fail at import.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

The `!` in `feat(harness)!:` is a Conventional Commits "breaking change" marker. Test failures from this commit are addressed in Task 3.

Await user "go" before running:

```
git add harness_entrypoint.py
git commit -m "feat(harness)!: gut known path — single derived-only wrapper" -m "harness_entrypoint.py reduced from 380 to ~115 LOC. All known-path helpers (_coerce_rows, _extract_idre_meta, _format_idre_meta, _run_known_post_pipeline, _known_path_response, _canonical_empty_state) gone. _run_derived dropped its rd + error params and the router_decision/fallback_reason augmentations." -m "OTEL v10.query root span preserved. app.py + smoke runner import surface preserved (run_query_v10 still exported)." -m "Breaking: callers reading router_decision or expecting _known_path_response symbol will fail at import." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

---

## Task 3: Trim `tests/test_harness_entrypoint.py` to the wrapper pins

**Files:**
- Modify: `tests/test_harness_entrypoint.py` — delete the ~19 known-only tests + unused helpers; keep the 3 characterization tests from Task 1; revise `test_public_surface_preserved`.

- [ ] **Step 1: Replace the file with the trimmed version**

Overwrite `<HOME>/Downloads/v10_reports_bot/tests/test_harness_entrypoint.py` with the content below. This drops every `test_coerce_rows_*`, `test_extract_idre_meta_*`, `test_format_idre_meta_*`, `test_known_path_response_*`, `test_canonical_empty_state_safe_defaults`, and the `_fake_rd` + `_stub_response_formatter_gemini` helpers that are no longer needed.

```python
"""Tests for harness_entrypoint.py (derived-only wrapper).

Pins the three surviving behaviors of run_query_v10: kwarg forwarding
to core.orchestrator.run_query, state passthrough, and the OTEL
v10.query root span. The known path was removed 2026-05-20 — see
local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md.
"""
import inspect

import harness_entrypoint as he


# ── Signature must accept everything app.py passes ───────────────────


def test_run_query_v10_signature_accepts_app_kwargs():
    """app.py passes prompt, session_id, conversation_history,
    clarification_attempted, user_role, user_identity,
    feedback_correction_context, is_feedback_retry. All must be in the
    signature."""
    sig = inspect.signature(he.run_query_v10)
    for name in (
        "prompt", "now_anchor", "user_role",
        "feedback_correction_context", "is_feedback_retry",
        "session_id", "conversation_history", "clarification_attempted",
        "user_identity",
    ):
        assert name in sig.parameters, f"signature missing required kwarg: {name}"


# ── Characterization tests for run_query_v10 wrapper ─────────────────


def _make_derived_prompt():
    """A prompt the orchestrator will accept; doesn't matter what
    classify-shape it has now that the router is gone."""
    return "compare ip and nip win rates by region across the last quarter"


def test_run_query_v10_forwards_all_kwargs_to_orchestrator(monkeypatch):
    """Every kwarg app.py passes to run_query_v10 must reach
    core.orchestrator.run_query unchanged."""
    captured = {}

    def fake_run_query(**kwargs):
        captured.update(kwargs)
        return {"formatted_response": "ok", "row_count": 0, "agent_trace": []}

    import core.orchestrator as orch
    monkeypatch.setattr(orch, "run_query", fake_run_query)

    he.run_query_v10(
        prompt=_make_derived_prompt(),
        user_role="MA",
        session_id="sess_abc",
        conversation_history=[{"query": "prev", "summary": "x"}],
        clarification_attempted=False,
        user_identity="alice",
        feedback_correction_context=None,
        is_feedback_retry=False,
    )

    assert captured["user_query"] == _make_derived_prompt()
    assert captured["user_role"] == "MA"
    assert captured["session_id"] == "sess_abc"
    assert captured["conversation_history"] == [{"query": "prev", "summary": "x"}]
    assert captured["clarification_attempted"] is False
    assert captured["user_identity"] == "alice"
    assert captured["feedback_correction_context"] is None
    assert captured["is_feedback_retry"] is False


def test_run_query_v10_returns_orchestrator_state_unchanged(monkeypatch):
    """run_query_v10 must return the orchestrator's state dict
    unmodified (no wrapping, no key augmentation)."""
    sentinel = {"_marker": "from-orchestrator", "formatted_response": "x",
                "row_count": 0, "agent_trace": []}

    def fake_run_query(**kwargs):
        return sentinel

    import core.orchestrator as orch
    monkeypatch.setattr(orch, "run_query", fake_run_query)

    result = he.run_query_v10(prompt=_make_derived_prompt(), user_role="MA")
    # Identity-equal: the harness must not re-shape or augment.
    assert result is sentinel


def test_run_query_v10_opens_v10_query_otel_span(monkeypatch):
    """The OTEL v10.query root span must be emitted on every invocation
    (observability invariant per [[feedback-observability]])."""
    span_names: list[str] = []

    import tracing
    real_tracer = tracing.get_tracer()
    original_start = real_tracer.start_as_current_span

    class _RecordingTracer:
        def start_as_current_span(self, name, *args, **kwargs):
            span_names.append(name)
            return original_start(name, *args, **kwargs)

    monkeypatch.setattr(tracing, "get_tracer", lambda: _RecordingTracer())

    import core.orchestrator as orch
    monkeypatch.setattr(orch, "run_query",
                        lambda **kwargs: {"formatted_response": "ok",
                                          "row_count": 0,
                                          "agent_trace": []})

    he.run_query_v10(prompt=_make_derived_prompt(), user_role="MA")

    assert "v10.query" in span_names, \
        f"v10.query span not emitted; got: {span_names}"


# ── Public-surface pin ───────────────────────────────────────────────


def test_public_surface_preserved():
    """The module-level symbols app.py + smoke runner depend on must
    remain exported."""
    for name in ("run_query_v10", "_run_derived", "run"):
        assert hasattr(he, name), f"public surface lost: {name}"
    # Symbols that USED to exist but were removed in the known-path
    # rip-out — assert they are gone, so accidental re-introduction
    # fails the suite.
    for name in (
        "_known_path_response", "_coerce_rows", "_extract_idre_meta",
        "_format_idre_meta", "_run_known_post_pipeline",
        "_canonical_empty_state", "_render_known_markdown",
    ):
        assert not hasattr(he, name), (
            f"removed symbol re-appeared: {name} — known-path code drifted back in"
        )
```

- [ ] **Step 2: Run the harness tests, confirm all pass**

```
py -3.11 -m pytest tests/test_harness_entrypoint.py -v
```

Expected: 5 passed (signature pin + 3 characterization tests + public-surface pin).

- [ ] **Step 3: Run the full suite — expect ~254 passed, 0 failed**

```
py -3.11 -m pytest tests/ -q
```

Expected: 254 passed (270 baseline + 3 new - 19 dropped = 254). If router-test failures appear, that's fine — Task 4 deletes them; until then they pass because router.py still exists.

Wait — `tests/test_router.py` is still there in this step. It should still pass (10 tests against `agents/router.py` which is still on disk). Total expected: 254 + 10 = 264. Let me re-check the math.

Baseline 270. Step 1 added 3 → 273. Step 3 of this task drops 19 known-only tests from test_harness_entrypoint.py → 254. test_router.py is untouched at this point and contributes its 10 tests. So the full-suite total is **254 passed**.

Hmm wait, that's not right either. Let me recompute:

- Baseline: 270 (which includes test_router.py's 10 + test_harness_entrypoint.py's 23 + 237 others)
- Task 1 step 3: 270 + 3 (added to harness test file) = 273
- Task 2 step 3 (gut harness): 273 - 19 (failures) = 254 passing, 19 failing
- Task 3 step 3 (trim test file): the 19 failures vanish because the tests are deleted. Total: 254 passing, 0 failing.

So Step 3 expectation: **254 passed, 0 failed**.

After Task 4 (deletes router files + test_router.py): 254 - 10 = 244 passing.

OK matches the target ~245 in the spec.

- [ ] **Step 4: Write step-3 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-3-tests-trim.md`:

```markdown
# Step 3 — test_harness_entrypoint.py trimmed

**Date:** 2026-05-20
**Diff:** `tests/test_harness_entrypoint.py` ~330 LOC → ~140 LOC
**Test count:** 254 passing, 19 failing → 254 passing, 0 failing

## What was removed (19 tests + 2 helpers)

- `test_coerce_rows_list_of_dicts`
- `test_coerce_rows_dict_with_data_key_as_list`
- `test_coerce_rows_idre_nested_data_with_cases_key`
- `test_coerce_rows_idre_nested_data_with_payments_key`
- `test_coerce_rows_single_dict_wraps`
- `test_coerce_rows_empty_and_garbage`
- `test_extract_idre_meta_pulls_summary_and_pagination`
- `test_extract_idre_meta_empty_when_no_summary_or_pagination`
- `test_format_idre_meta_renders_summary_with_thousands_sep`
- `test_format_idre_meta_handles_nested_value_dict`
- `test_format_idre_meta_emits_pagination_footer`
- `test_format_idre_meta_empty_for_empty_input`
- `test_known_path_response_has_all_canonical_keys`
- `test_known_path_response_markdown_table_for_multi_row`
- `test_known_path_response_renders_nested_idre_cases_shape`
- `test_known_path_response_scalar_single_row_single_col`
- `test_known_path_response_trace_includes_post_pipeline_agents`
- `test_known_path_response_router_decision_block`
- `test_known_path_response_validated_sql_is_empty_and_no_sql_block`
- `test_known_path_response_marks_warn_on_non_2xx`
- `test_canonical_empty_state_safe_defaults`

Helpers gone: `_fake_rd`, `_stub_response_formatter_gemini` fixture.

## What was kept (5 tests)

- `test_run_query_v10_signature_accepts_app_kwargs`
- `test_run_query_v10_forwards_all_kwargs_to_orchestrator`
- `test_run_query_v10_returns_orchestrator_state_unchanged`
- `test_run_query_v10_opens_v10_query_otel_span`
- `test_public_surface_preserved` (revised — also asserts the removed
  symbols stay removed)

## Verification

`py -3.11 -m pytest tests/ -q` → 254 passed, 0 failed.
```

- [ ] **Step 5: Show diff + draft commit, await approval**

```
git diff --stat tests/test_harness_entrypoint.py
```

Draft commit message:

```
test(known-path-removal): trim test_harness_entrypoint.py to wrapper

Drop 19 known-only tests referencing _coerce_rows, _extract_idre_meta,
_format_idre_meta, _known_path_response, _canonical_empty_state — none
of which exist after harness gut. Revise test_public_surface_preserved
to assert the removed symbols stay removed (regression catch for
accidental re-introduction).

Net: 5 tests covering the wrapper contract.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

Run after approval:

```
git add tests/test_harness_entrypoint.py
git commit -m "test(known-path-removal): trim test_harness_entrypoint.py to wrapper" -m "Drop 19 known-only tests; revise public-surface pin to assert removed symbols stay removed (regression catch)." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

---

## Task 4: Delete `agents/router.py` + 3 related files + `tests/test_router.py`

**Files:**
- Delete: `agents/router.py`
- Delete: `agents/idre_api_client.py`
- Delete: `agents/parameter_extractor.py`
- Delete: `agents/response_normalizer.py`
- Delete: `tests/test_router.py`

- [ ] **Step 1: Verify no remaining imports of these modules**

Run:

```
py -3.11 -c "import subprocess; out = subprocess.run(['git', 'grep', '-n', '-E', 'from agents\\.(router|idre_api_client|parameter_extractor|response_normalizer)|import agents\\.(router|idre_api_client|parameter_extractor|response_normalizer)'], capture_output=True, text=True); print(out.stdout); print('---STDERR---'); print(out.stderr)"
```

Expected output: no matches. If any matches appear, they MUST be inside the files being deleted (e.g., `agents/router.py` importing nothing from these four would be fine; nothing else is expected). Investigate every match before proceeding.

Alternative simpler command:

```
git grep -E "from agents\.(router|idre_api_client|parameter_extractor|response_normalizer)|import agents\.(router|idre_api_client|parameter_extractor|response_normalizer)"
```

- [ ] **Step 2: Delete the five files**

```
git rm agents/router.py agents/idre_api_client.py agents/parameter_extractor.py agents/response_normalizer.py tests/test_router.py
```

- [ ] **Step 3: Run the full suite**

```
py -3.11 -m pytest tests/ -q
```

Expected: 244 passed (254 - 10 router tests = 244). If anything fails, a lingering import slipped through Step 1's check.

- [ ] **Step 4: Write step-4 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-4-agent-deletes.md`:

```markdown
# Step 4 — Agent files deleted

**Date:** 2026-05-20
**Files deleted:** 5
**Test count:** 254 → 244

## Deleted

| File | LOC | Role |
|---|---|---|
| `agents/router.py` | 165 | known/derived classifier — 12 signature scoring |
| `agents/idre_api_client.py` | 107 | IDRE HTTP client + cookie auth |
| `agents/parameter_extractor.py` | 47 | NL → IDRE query-param resolver |
| `agents/response_normalizer.py` | 20 | IDRE response shape normalizer (unused after today's harness changes) |
| `tests/test_router.py` | 87 | 10 router unit tests |

## Verification

- `git grep` for module imports: zero matches (all consumers were in
  harness_entrypoint.py which was gutted in Step 2).
- `py -3.11 -m pytest tests/ -q` → 244 passed.

## Why these are safe to delete

The router was only ever called by `harness_entrypoint._run_derived`'s
parent (run_query_v10). The IDRE client's only caller was the same
parent. parameter_extractor + response_normalizer were router-side
helpers. Gutting harness_entrypoint.py (Step 2) orphaned all four.
test_router.py covered only the deleted module.
```

- [ ] **Step 5: Show diff + draft commit, await approval**

```
git status --short
```

Draft commit message:

```
chore(known-path-removal): delete router + IDRE client + 2 helpers

Removes:
  agents/router.py             — 12-signature classifier
  agents/idre_api_client.py    — IDRE HTTP client + cookie auth
  agents/parameter_extractor.py — NL → IDRE param resolver
  agents/response_normalizer.py — IDRE response shape normalizer
  tests/test_router.py         — 10 router unit tests

All consumers were inside harness_entrypoint.py which was gutted in
the prior commit. No production code path reaches these modules.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

After approval:

```
git commit -m "chore(known-path-removal): delete router + IDRE client + 2 helpers" -m "Removes agents/router.py (12-signature classifier), agents/idre_api_client.py (HTTP client + cookie auth), agents/parameter_extractor.py, agents/response_normalizer.py, tests/test_router.py (10 tests). All consumers were in harness_entrypoint.py which was gutted in the prior commit." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

---

## Task 5: Delete `config/route_signatures.json`

**Files:**
- Delete: `config/route_signatures.json`

- [ ] **Step 1: Verify no consumers**

```
git grep -E "route_signatures\.json|route_signatures"
```

Expected: zero matches. The only consumer was `agents/router.py:13` (`SIG_PATH = Path(__file__).parent.parent / "config" / "route_signatures.json"`) which was deleted in Task 4.

- [ ] **Step 2: Delete the file**

```
git rm config/route_signatures.json
```

- [ ] **Step 3: Run the full suite**

```
py -3.11 -m pytest tests/ -q
```

Expected: 244 passed. No change from Task 4 (no test reads this file directly).

- [ ] **Step 4: Write step-5 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-5-config-delete.md`:

```markdown
# Step 5 — config/route_signatures.json deleted

**Date:** 2026-05-20
**Files deleted:** 1 (114 lines of JSON)
**Test count:** 244 (unchanged)

## What was deleted

`config/route_signatures.json` — 12 trigger-phrase signatures with
priority-choice + regex parameter extractors. Only consumer was
`agents/router.py:13` (deleted in Step 4).

## Signatures retired

- due-dates
- outstanding-payments
- case-balance
- unpaid-disputes
- idre-payouts
- dashboard-stats
- cms-payments
- case-analytics
- team-performance
- recent-activity
- auditing/daily-funds
- auditing/daily-transactions

If any of these reports needs derived-path SQL support, the relevant
business logic is in `knowledge/v10/business_logic.json` (Prisma source
+ JS post-processing + SQL equivalent per report). The sql_writer's
`get_idre_business_logic(report_name)` tool already exposes these.

## Verification

`git grep` for `route_signatures`: zero matches.
`py -3.11 -m pytest tests/ -q` → 244 passed.
```

- [ ] **Step 5: Show diff + draft commit, await approval**

Draft commit message:

```
chore(known-path-removal): delete config/route_signatures.json

114 lines of trigger-phrase signatures + parameter extractors for the
12 known-path endpoints. Only consumer was agents/router.py which
was deleted in the prior commit.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

After approval:

```
git commit -m "chore(known-path-removal): delete config/route_signatures.json" -m "114 lines of trigger-phrase signatures + parameter extractors for the 12 known-path endpoints. Only consumer was agents/router.py (deleted in prior commit)." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

---

## Task 6: Simplify GraphState + initial_state

**Files:**
- Modify: `state/context.py`
- Modify: `core/orchestrator.py`

- [ ] **Step 1: Remove `router_decision` and `idre_api_response` from GraphState**

Open `<HOME>/Downloads/v10_reports_bot/state/context.py`. Find the lines (currently around 124-125):

```python
    router_decision: Dict[str, Any]   # {path, report?, parameters?, confidence, reasoning}
    idre_api_response: Dict[str, Any] # Raw response when known-report path used
```

Delete both lines.

Also update the docstring block that describes V10 additions. Find (around lines 19-27):

```python
    - V10 additions:
      - now_anchor_iso: ISO 8601 UTC, locked at request start, used by
        executor._bind_now to substitute :now in SQL.
      - router_decision: {path, report, parameters, confidence, reasoning}
        set by harness_entrypoint before pipeline.invoke.
      - idre_api_response: raw IDRE API body when path==known.
      - knowledge_git_sha: SHA of knowledge/v10/ the bot is running
        against (read from manifest.json once at startup).
      - was_capped: True if executor truncated rows at production cap;
        test runs that hit this should FAIL regardless of value
        correctness (per V10 spec §6.3).
    """
```

Replace with:

```python
    - V10 additions:
      - now_anchor_iso: ISO 8601 UTC, locked at request start, used by
        executor._bind_now to substitute :now in SQL.
      - knowledge_git_sha: SHA of knowledge/v10/ the bot is running
        against (read from manifest.json once at startup).
      - was_capped: True if executor truncated rows at production cap;
        test runs that hit this should FAIL regardless of value
        correctness (per V10 spec §6.3).
    - Known-path removal (2026-05-20): dropped `router_decision` and
      `idre_api_response` fields. See
      `local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md`.
    """
```

- [ ] **Step 2: Remove matching keys from initial_state in core/orchestrator.py**

Open `<HOME>/Downloads/v10_reports_bot/core/orchestrator.py`. Find (around lines 424-426):

```python
        "router_decision":             {},
        "idre_api_response":           {},
        "was_capped":                  False,
```

Delete the first two lines, keep `was_capped`:

```python
        "was_capped":                  False,
```

- [ ] **Step 3: Verify no other consumers of the two keys**

```
git grep -E "router_decision|idre_api_response"
```

Expected: zero matches. (The only consumers were in `harness_entrypoint.py` and `state/context.py` and `core/orchestrator.py`, all three now stripped.)

If matches appear in any other file, investigate and fix before proceeding.

- [ ] **Step 4: Run the full suite**

```
py -3.11 -m pytest tests/ -q
```

Expected: 244 passed. No change in count; just two unused fields removed.

- [ ] **Step 5: Write step-6 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-6-state-shape.md`:

```markdown
# Step 6 — GraphState + initial_state simplified

**Date:** 2026-05-20
**Diff:** `state/context.py` (-2 fields + docstring), `core/orchestrator.py` (-2 initial_state keys)
**Test count:** 244 (unchanged)

## What was removed

From `state/context.py` GraphState TypedDict:
- `router_decision: Dict[str, Any]`
- `idre_api_response: Dict[str, Any]`

From `core/orchestrator.py` `run_query()` initial_state:
- `"router_decision": {}`
- `"idre_api_response": {}`

Docstring updated to note the 2026-05-20 known-path removal.

## What was kept

`was_capped: bool` — V10 spec §6.3 executor invariant. Independent of
known path.

## Why this is safe

The two removed fields were ONLY written/read by the harness known
branch (gutted in Step 2). No agent in core/orchestrator.py's
LangGraph ever read them. No test referenced them outside the
test_harness_entrypoint.py tests (already deleted in Step 3).

## Verification

`git grep router_decision idre_api_response` — zero matches across
the repo.
`py -3.11 -m pytest tests/ -q` → 244 passed.
```

- [ ] **Step 6: Show diff + draft commit, await approval**

```
git diff --stat state/context.py core/orchestrator.py
```

Draft commit message:

```
refactor(state)!: drop router_decision + idre_api_response from GraphState

GraphState no longer carries known-path metadata. core/orchestrator.py
initial_state drops the matching keys. was_capped (V10 spec §6.3)
unchanged.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

After approval:

```
git add state/context.py core/orchestrator.py
git commit -m "refactor(state)!: drop router_decision + idre_api_response from GraphState" -m "GraphState no longer carries known-path metadata. core/orchestrator.py initial_state drops the matching keys. was_capped (V10 spec §6.3) unchanged." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

---

## Task 7: Strip known modes from `_node6_pipeline_smoke.py`

This file is untracked (per the `_*.py` ad-hoc-script convention). Edits are local-only; no commit.

**Files:**
- Modify: `_node6_pipeline_smoke.py`

- [ ] **Step 1: Replace the file**

Overwrite `<HOME>/Downloads/v10_reports_bot/_node6_pipeline_smoke.py` with:

```python
"""Derived-path pipeline smoke test — single-prompt end-to-end run.

NOT part of V10 production. Calls the harness entrypoint directly to
exercise the full derived-path pipeline (router → context_loader →
ambiguity → clarification → schema_mapper + platform_context →
schema_verifier → sql_writer (+ tools) → sql_validator → executor →
post_processor → output_formatter → response_formatter).

Hits real Gemini API + real RDS staging via .env. Read-only — the
pipeline is SELECT-only by design.

Run:
    py -3.11 _node6_pipeline_smoke.py
    py -3.11 _node6_pipeline_smoke.py "your custom prompt here"
    py -3.11 _node6_pipeline_smoke.py --batch
    py -3.11 _node6_pipeline_smoke.py --derived

History:
- 2026-05-20 known-path removal: stripped --known, --full, --regression
  modes + KNOWN_PATH_PROMPTS + REGRESSION_PROMPTS constants. Only
  derived prompts remain.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Force UTF-8 stdout so we can print ≤ ≥ → … bullets from agent traces
# without Windows cp1252 blowing up.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Silence the OTEL exporter's "connection refused" warnings — no
# collector is running locally by default. Spans are still emitted; we
# just drop the export attempts.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

HERE = Path(__file__).parent.resolve()
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


DEFAULT_PROMPT = "show me 5 most recent cases"


def _fmt_block(title: str, body: str, max_lines: int = 40) -> str:
    """Print a labelled section with a max-line trim for very long fields."""
    lines = body.splitlines() if body else ["(empty)"]
    shown = lines[:max_lines]
    truncated = len(lines) > max_lines
    out = [f"\n{'=' * 78}", f"  {title}", "=" * 78]
    out.extend(shown)
    if truncated:
        out.append(f"... ({len(lines) - max_lines} more lines)")
    return "\n".join(out)


def _summarize_agent_trace(trace: list[dict]) -> str:
    """One-line-per-agent summary of the trace."""
    if not trace:
        return "(no trace entries)"
    rows = []
    for i, e in enumerate(trace, 1):
        agent = e.get("agent", "?")
        status = e.get("status", "?")
        summary = (e.get("summary") or "").splitlines()[0][:120]
        rows.append(f"{i:2}. [{status:>4}] {agent:<22} {summary}")
        detail = e.get("detail") or []
        for d in detail[:3]:
            d_str = str(d)
            if len(d_str) > 110:
                d_str = d_str[:107] + "..."
            rows.append(f"        · {d_str}")
        if len(detail) > 3:
            rows.append(f"        · (+{len(detail) - 3} more detail lines)")
    return "\n".join(rows)


def _summarize_data(data) -> str:
    if data is None:
        return "(None)"
    if isinstance(data, dict):
        keys = list(data.keys())[:10]
        return f"dict with {len(data)} key(s); first: {keys}"
    if isinstance(data, list):
        if not data:
            return "list[0] — empty"
        head = data[:3]
        return f"list[{len(data)}], first {len(head)} row(s):\n" + json.dumps(head, indent=2, default=str)
    return f"{type(data).__name__}: {str(data)[:200]}"


def run_one(prompt: str, user_role: str = "MA") -> dict:
    print(f"\n{'#' * 78}")
    print(f"# PROMPT: {prompt!r}")
    print(f"# user_role: {user_role}")
    print("#" * 78)

    from harness_entrypoint import run_query_v10

    t0 = time.monotonic()
    try:
        result = run_query_v10(prompt, user_role=user_role)
    except Exception as exc:
        elapsed = time.monotonic() - t0
        print(f"\n[!!!] Pipeline raised after {elapsed:.1f}s: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
        return {"_exception": str(exc)}

    elapsed = time.monotonic() - t0
    print(f"\n[done] pipeline returned in {elapsed:.1f}s")

    sql = result.get("validated_sql") or result.get("generated_sql") or ""
    row_count = result.get("row_count", 0)
    trace = result.get("agent_trace") or []
    formatted = result.get("formatted_response") or ""
    err = result.get("error_message") or ""
    data = result.get("query_result")

    print(_fmt_block("GENERATED / VALIDATED SQL", sql or "(none)"))
    print(_fmt_block("ROW COUNT", str(row_count)))
    print(_fmt_block("DATA (head)", _summarize_data(data)))
    print(_fmt_block("AGENT TRACE", _summarize_agent_trace(trace)))
    print(_fmt_block("FORMATTED RESPONSE", formatted or "(none)", max_lines=30))
    if err:
        print(_fmt_block("ERROR MESSAGE", err))

    return result


BATCH_PROMPTS = [
    "how many cases were created in the last 7 days",
    "list arbitrators with most active cases",
    "top 5 organizations by case count",
    "cases assigned to me with status pending",
]


# Derived-path prompts covering a varied shape spectrum (aggregates,
# JOINs, window queries, identity filters, cross-tab patterns).
DERIVED_PATH_PROMPTS = [
    "show me 5 most recent cases",
    "how many cases were created in the last 7 days",
    "list arbitrators with most active cases",
    "top 5 organizations by case count",
    "cases assigned to me with status pending",
    "what is the average resolution time per dispute type",
    "show me cases where payment is overdue by more than 30 days",
    "list the top 10 health plans by dispute volume this quarter",
    "count of closed cases this month grouped by closure reason",
    "find disputes with amount greater than $5000 that are still open",
    "show payment history for case DISP-JB4XBW8",
    "list providers with most disputed claims in the last 60 days",
    "what's the total settlement amount paid out last month",
    "show me cases waiting for arbitrator decision longer than 14 days",
    "compare ip and nip win rates by region",
]


def _verdict(result: dict) -> str:
    """One-line verdict per result for the summary table."""
    exc = (result.get("_exception") or "")[:80]
    if exc:
        return f"EXCEPTION: {exc}"
    err = (result.get("error_message") or "")[:80]
    if err:
        return f"ERROR: {err}"
    rows = result.get("row_count", 0)
    sql_len = len(result.get("validated_sql") or result.get("generated_sql") or "")
    return f"DERIVED ok · {rows} row(s) · SQL {sql_len} chars"


def run_batch(prompts, label: str = "BATCH", user_role: str = "MA"):
    """Generic batch runner over a list of prompts."""
    results = []
    for i, p in enumerate(prompts, 1):
        header = f"@@ {label} {i}/{len(prompts)}"
        print(f"\n\n{'@' * 78}\n{header}\n{'@' * 78}")
        result = run_one(p, user_role=user_role)
        result["_prompt"] = p
        results.append(result)

    print(f"\n\n{'=' * 78}\n  {label} SUMMARY ({len(prompts)} prompt(s))\n{'=' * 78}")
    for i, r in enumerate(results, 1):
        verdict = _verdict(r)
        print(f"  {i:2d}. {verdict[:90]}")
        print(f"      prompt: {r['_prompt']}")
    return results


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--derived":
        run_batch(DERIVED_PATH_PROMPTS, label="DERIVED")
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--batch":
        results = run_batch(BATCH_PROMPTS, label="BATCH")
        sys.exit(0 if not any(r.get("_exception") for r in results) else 2)
    prompt = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PROMPT
    user_role = sys.argv[2] if len(sys.argv) > 2 else "MA"
    result = run_one(prompt, user_role=user_role)
    sys.exit(0 if not result.get("_exception") else 2)
```

- [ ] **Step 2: Quick smoke — single-prompt run (verifies the harness wrapper still works end-to-end)**

OPTIONAL — only if the user wants a live verification at this step. Otherwise skip; the unit tests provide the safety net.

If running it:

```
py -3.11 _node6_pipeline_smoke.py "show me 5 most recent cases"
```

Expected: a real pipeline run against staging RDS + Gemini, ending with `[done] pipeline returned in N.Ns` and a formatted table. No exceptions. If the run fails due to missing Gemini key / DB cred, that's a `.env` issue not a code issue — skip and continue.

- [ ] **Step 3: Write step-7 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-7-smoke-runner.md`:

```markdown
# Step 7 — _node6_pipeline_smoke.py stripped

**Date:** 2026-05-20
**Diff:** `_node6_pipeline_smoke.py` (~329 LOC → ~210 LOC, untracked file — no commit)

## What was removed

- `KNOWN_PATH_PROMPTS` constant (12 prompts)
- `REGRESSION_PROMPTS` constant (14 prompts)
- `--known`, `--full`, `--regression` modes
- `run_full()`, `run_regression()` functions
- `_verdict()`'s `path == "known"` + `fallback_reason` branches
- `_summarize_data(data)` argument for `data` field — replaced with
  `query_result`
- Router-decision-related fields in `run_one`'s `result` extraction

## What was kept

- `DERIVED_PATH_PROMPTS` constant (15 prompts)
- `BATCH_PROMPTS` constant (4 prompts)
- `--derived`, `--batch` modes, default-prompt mode, single-prompt
  positional-arg mode
- `_fmt_block`, `_summarize_agent_trace`, `_summarize_data`, `run_one`,
  `run_batch`, `_verdict`

## Why no commit

The file is untracked per the `_*.py` ad-hoc-script convention
established earlier in the V10 deepdive. Edits stay local.

## Verification

Optional live smoke not run in this step (skipped per plan instruction
unless user requests). The unit-test suite at 244/244 covers the
harness wrapper contract.
```

(No commit step — file is untracked.)

---

## Task 8: Comment out IDRE env vars in `.env`

`.env` is gitignored. Edits are local-only; no commit.

**Files:**
- Modify: `.env`

- [ ] **Step 1: Read current `.env`**

```
type "<HOME>\Downloads\v10_reports_bot\.env"
```

(Windows `type`; on a Unix shell use `cat`. Or just open the file in an editor.)

Locate the two lines that look like:

```
IDRE_BASE_URL=https://staging.veratru.com
IDRE_SESSION_COOKIE=<long cookie value>
```

- [ ] **Step 2: Comment them out, add an archival header**

Use the Edit tool on `<HOME>/Downloads/v10_reports_bot/.env`. Replace the two lines with:

```
# Known path removed 2026-05-20 — these vars are no longer read.
# Kept here as archival reference. If a future change re-introduces
# the IDRE HTTP client, restore by uncommenting + refreshing the cookie.
# IDRE_BASE_URL=https://staging.veratru.com
# IDRE_SESSION_COOKIE=<long cookie value preserved>
```

Don't write the actual cookie value into the trace doc or anywhere else — keep it inline in `.env` only.

- [ ] **Step 3: Write step-8 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-8-env-comments.md`:

```markdown
# Step 8 — .env IDRE vars commented out

**Date:** 2026-05-20
**File:** `.env` (gitignored — no commit)

## What was done

`IDRE_BASE_URL` and `IDRE_SESSION_COOKIE` lines commented with an
archival header explaining why. The cookie value is preserved (commented)
in case a future change re-introduces the IDRE HTTP client and a refresh
isn't immediately practical.

## Why preserve instead of delete

Belt-and-suspenders against accidental re-addition by an operator who
sees an empty `.env` and re-adds the var with the same name. The
comment block documents intent.

## Verification

The bot doesn't read IDRE_BASE_URL or IDRE_SESSION_COOKIE anywhere
after Task 4 (idre_api_client.py was the only consumer). Commenting
out is a no-op functionally.
```

---

## Task 9: Delete repo-root IDRE_INTEGRATION_*.md files

**Files:**
- Delete: `IDRE_INTEGRATION_API.md`
- Delete: `IDRE_INTEGRATION_REQUIREMENTS.md`

- [ ] **Step 1: Verify no other docs link to these files**

```
git grep -E "IDRE_INTEGRATION_API|IDRE_INTEGRATION_REQUIREMENTS"
```

Expected: zero matches outside the files themselves. README.md, DEMO_GUIDE.md, and the architecture HTML have NOT been searched for these references yet — but per the constraint we don't EDIT those docs even if they link. If matches appear in the frozen docs, that's expected: the existing project-root docs will have dead links until the future doc-refresh pass; the trace doc records this gracefully.

If matches appear in any test, agent, or active code file: that's a bug. Investigate before proceeding.

- [ ] **Step 2: Delete the two files**

```
git rm IDRE_INTEGRATION_API.md IDRE_INTEGRATION_REQUIREMENTS.md
```

- [ ] **Step 3: Run the full suite**

```
py -3.11 -m pytest tests/ -q
```

Expected: 244 passed. No code reads these markdown files; the suite is unaffected.

- [ ] **Step 4: Write step-9 trace doc**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-step-9-doc-deletes.md`:

```markdown
# Step 9 — IDRE_INTEGRATION_*.md repo-root files deleted

**Date:** 2026-05-20
**Files deleted:** 2

## Deleted

| File | Purpose |
|---|---|
| `IDRE_INTEGRATION_API.md` | Repo-root doc describing the IDRE HTTP API endpoints + auth — obsolete |
| `IDRE_INTEGRATION_REQUIREMENTS.md` | Repo-root handoff doc for the IDRE owner — obsolete |

## Note on dead links in frozen docs

README.md, DEMO_GUIDE.md, and docs/v10-architecture.html may contain
references to the two deleted files. They stay frozen per session
directive — the references become dead links until the future
doc-refresh pass. This is intentional; the trace doc series is the
authoritative changelog.

## Verification

`git grep` for the filenames inside live code: zero matches.
`py -3.11 -m pytest tests/ -q` → 244 passed.
```

- [ ] **Step 5: Show diff + draft commit, await approval**

```
git status --short
```

Draft commit message:

```
docs(known-path-removal): delete obsolete IDRE_INTEGRATION_*.md

Two repo-root docs describing the now-deleted IDRE HTTP integration:
  IDRE_INTEGRATION_API.md         — endpoint inventory + auth flow
  IDRE_INTEGRATION_REQUIREMENTS.md — handoff doc to IDRE owner

README.md, DEMO_GUIDE.md, docs/v10-architecture.html may carry dead
references to these files; per session directive those docs stay frozen
until a future doc-refresh pass.

Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md
```

After approval:

```
git commit -m "docs(known-path-removal): delete obsolete IDRE_INTEGRATION_*.md" -m "Two repo-root docs describing the now-deleted IDRE HTTP integration. README/DEMO_GUIDE/architecture-HTML may carry dead references; those docs stay frozen until a future refresh." -m "Per spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

---

## Task 10: Write final applied summary + update memory entries

**Files:**
- Create: `local/docs/superpowers/reports/2026-05-20-known-path-removal-applied.md`
- Create / update: 3 memory entries

- [ ] **Step 1: Confirm full-suite green**

```
py -3.11 -m pytest tests/ -q
```

Expected: **244 passed** in ~25 seconds. If any number other than 244 is reported, stop — something drifted in earlier steps. The number is the load-bearing assertion that the refactor landed cleanly.

- [ ] **Step 2: Count git diff stats**

```
git log --oneline 8512e82..HEAD
git diff --stat 8512e82..HEAD
```

Capture the output for use in the trace doc body.

- [ ] **Step 3: Write the applied summary**

Create `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-applied.md`:

```markdown
# V10 Known-Path Removal — Applied

**Date:** 2026-05-20
**Spec:** `local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-20-known-path-removal.md`
**Starting commit:** `8512e82` (HEAD before this change)
**Final commit:** [fill in after Task 10 lands]
**Test count:** 270 (start) → 244 (end). 244 passing.

## What shipped

Six commits between `8512e82` and HEAD remove the entire known
(IDRE HTTP API) path from the V10 bot:

| # | Commit | Subject |
|---|---|---|
| 1 | [hash] | test(known-path-removal): pin run_query_v10 wrapper invariants |
| 2 | [hash] | feat(harness)!: gut known path — single derived-only wrapper |
| 3 | [hash] | test(known-path-removal): trim test_harness_entrypoint.py to wrapper |
| 4 | [hash] | chore(known-path-removal): delete router + IDRE client + 2 helpers |
| 5 | [hash] | chore(known-path-removal): delete config/route_signatures.json |
| 6 | [hash] | refactor(state)!: drop router_decision + idre_api_response from GraphState |
| 7 | [hash] | docs(known-path-removal): delete obsolete IDRE_INTEGRATION_*.md |

(Tasks 7 + 8 — `_node6_pipeline_smoke.py` + `.env` — were local-only
edits with no commit.)

## Final architecture

```
Streamlit / smoke runner
        │
        ▼
app.py
        │   from harness_entrypoint import run_query_v10 as run_query
        ▼
harness_entrypoint.run_query_v10          ~115 LOC wrapper
        │   - load_dotenv (module top)
        │   - OTEL v10.query root span
        │   - kwargs forwarding
        ▼
harness_entrypoint._run_derived           thin OTEL child span wrapper
        │   - v10.derived.orchestrator span
        │   - derived.row_count + derived.has_sql attrs
        ▼
core.orchestrator.run_query               14-agent LangGraph, unchanged
        │
        ▼
GraphState dict (no router_decision, no idre_api_response)
```

## Files deleted (8)

- agents/router.py
- agents/idre_api_client.py
- agents/parameter_extractor.py
- agents/response_normalizer.py
- config/route_signatures.json
- tests/test_router.py
- IDRE_INTEGRATION_API.md
- IDRE_INTEGRATION_REQUIREMENTS.md

## Files gutted

- harness_entrypoint.py: 380 → ~115 LOC
- tests/test_harness_entrypoint.py: 23 → 5 tests
- state/context.py: -2 GraphState fields
- core/orchestrator.py: -2 initial_state keys

## Files local-only (no commit)

- _node6_pipeline_smoke.py: stripped --known/--full/--regression modes (file is untracked)
- .env: IDRE_BASE_URL + IDRE_SESSION_COOKIE commented out (file is gitignored)

## Project-root docs intentionally untouched

Per session directive:
- README.md
- DEMO_GUIDE.md
- docs/v10-architecture.html

These now misdescribe the bot's shape (they reference the known path).
A future doc-refresh pass will sync them. Until then, the trace docs in
`local/docs/superpowers/reports/2026-05-20-known-path-removal-step-*.md`
are the authoritative changelog.

## Side-effects to flag

1. **App.py knows only derived now.** Any user prompt that previously
   would have hit a known endpoint now goes through the full LLM
   pipeline. Latency: 5-15s per query instead of <1s for cached known
   endpoints.

2. **Two staging IDRE backend issues become moot.** The
   `outstanding-payments` HTTP 500 (in-memory pagination) and
   `team-performance` HTTP 504 (no-date-default) flagged in
   `[[project-option-c-unify-and-idre-staging]]` no longer affect the
   bot — derived path generates SQL against staging RDS directly.

3. **OTEL trace shape simplified.** Pre-removal: `v10.query`
   → `v10.known.api_call` OR `v10.derived.orchestrator`. Post-removal:
   `v10.query` → `v10.derived.orchestrator`. Existing Jaeger dashboards
   filtering on `v10.known.*` will show no data.

4. **Cookie-auth dead-letter.** `IDRE_SESSION_COOKIE` env var is no
   longer read. The cookie remains valid against staging.veratru.com
   until its server-side expiry, but the bot makes no requests with it.

## Test count breakdown (270 → 244)

- tests/test_router.py: -10 (entire file deleted)
- tests/test_harness_entrypoint.py: -19 known-shape tests, +3 wrapper
  characterization tests, net -16

## Memory entries

Updates:
- New: `project-known-path-removal` — this change
- Updated: `project-option-c-unify-and-idre-staging` — marked SUPERSEDED
- Updated: `project-idre-reports-bot` — reflects derived-only stance

## Rollback

`git reset --hard 8512e82` restores pre-removal HEAD. The two
filesystem backups (`main_backup`, `v10_reports_bot_backup`) predate
the removal and remain available.
```

After capturing actual commit hashes from Step 2, fill the `[hash]` and `[fill in after Task 10 lands]` placeholders before writing.

- [ ] **Step 4: Update the trace overview index**

Open `<HOME>/Downloads/local/docs/superpowers/reports/2026-05-20-known-path-removal-overview.md` and update the `## Status` section to indicate completion, plus add a closing line linking to `2026-05-20-known-path-removal-applied.md`.

Replace the `## Status` block with:

```markdown
## Status

**Complete (2026-05-20).** Final summary:
`2026-05-20-known-path-removal-applied.md`.

All step trace docs are linked above. Each step lands its own commit
(except step 7 _node6_pipeline_smoke.py and step 8 .env, both local-only
files). Test suite finished at 244/244 passing.
```

- [ ] **Step 5: Create new memory entry `project-known-path-removal`**

Write `<HOME>/.claude/projects/C--Users-anand-Downloads-local/memory/project_known_path_removal.md`:

```markdown
---
name: project-known-path-removal
description: Scrapped the entire known (IDRE HTTP API) path from V10 bot on 2026-05-20; only the 14-agent derived LangGraph pipeline remains. Test count 270 → 244.
metadata:
  type: project
---

**Status:** Applied 2026-05-20. Series of 7 commits between `8512e82`
(pre-removal HEAD) and final HEAD on `master`.

## Summary

Per user direction this session, the bot is now derived-only. Every
prompt — including those that previously matched one of the 12 known
report endpoints — goes through the full 14-agent LangGraph pipeline:
context_loader → ambiguity → clarification → schema_mapper + platform_context
→ schema_verifier → sql_writer (with 7 MCP tools) → sql_validator →
executor → post_processor → output_formatter → response_formatter.

## Files removed

- `agents/router.py` (12-signature classifier)
- `agents/idre_api_client.py` (HTTP client + cookie auth)
- `agents/parameter_extractor.py` (NL date → IDRE params)
- `agents/response_normalizer.py` (IDRE response shape normalizer)
- `config/route_signatures.json` (12 trigger-phrase signatures)
- `tests/test_router.py` (10 router tests)
- `IDRE_INTEGRATION_API.md` + `IDRE_INTEGRATION_REQUIREMENTS.md` (repo-root docs)

## Files simplified

- `harness_entrypoint.py` 380 → ~115 LOC. Now just: load_dotenv +
  `v10.query` OTEL root span + forward to orchestrator inside
  `v10.derived.orchestrator` child span.
- `state/context.py` GraphState lost `router_decision` +
  `idre_api_response` fields.
- `core/orchestrator.py` initial_state lost the matching 2 keys.
- `tests/test_harness_entrypoint.py` 23 → 5 tests (signature pin + 3
  characterization tests for kwarg forwarding / state passthrough /
  OTEL span emission + revised public-surface pin).
- `_node6_pipeline_smoke.py` lost `--known`, `--full`, `--regression`
  modes (untracked file; no commit).
- `.env`: `IDRE_BASE_URL` + `IDRE_SESSION_COOKIE` commented out (file
  is gitignored).

## Files intentionally NOT touched (per session directive)

- `README.md`, `DEMO_GUIDE.md`, `docs/v10-architecture.html` — these
  now misdescribe the bot's shape; future doc-refresh pass will sync.
- `tools/idre_tools.py` — name is misleading; these are the 7 Gemini
  MCP tools used by `sql_writer` in the derived path. Kept.
- All 14 derived-path agents + their tests.

## Trace docs

Authoritative changelog under `local/docs/superpowers/reports/`:
- Overview: `2026-05-20-known-path-removal-overview.md`
- Steps 1-9: `2026-05-20-known-path-removal-step-N-*.md`
- Final: `2026-05-20-known-path-removal-applied.md`

## Rollback

`git reset --hard 8512e82` returns to pre-removal HEAD. Filesystem
backups (`main_backup`, `v10_reports_bot_backup`) also predate the
change.

**Related memories:**
[[project-option-c-unify-and-idre-staging]] (SUPERSEDED),
[[project-idre-reports-bot]], [[feedback-observability]],
[[feedback-dev-workflow-preferences]].
```

- [ ] **Step 6: Mark `project-option-c-unify-and-idre-staging` SUPERSEDED**

Open `<HOME>/.claude/projects/C--Users-anand-Downloads-local/memory/project_option_c_unify_and_idre_staging.md` and add at the very top of the body (after the frontmatter, before the existing `**Status:**` line):

```markdown
> **⚠ SUPERSEDED 2026-05-20** — the known path was scrapped. See
> [[project-known-path-removal]] for the rip-out details. This memory is
> kept as historical context for the Option C unify work, not as a
> guide to current bot architecture.
```

- [ ] **Step 7: Update `MEMORY.md` index**

Open `<HOME>/.claude/projects/C--Users-anand-Downloads-local/memory/MEMORY.md` and append a new line:

```markdown
- [Project: Known-Path Removal](project_known_path_removal.md) — V10 known/IDRE HTTP path scrapped 2026-05-20; bot is now derived-only. 270 → 244 tests
```

- [ ] **Step 8: Show diffs, draft summary commit**

```
git status --short
```

Draft commit message:

```
docs(known-path-removal): applied summary

Final summary doc for the known-path-removal refactor at
local/docs/superpowers/reports/2026-05-20-known-path-removal-applied.md.

Captures: 7-commit series, final architecture, deleted files,
gutted files, side-effects, test-count breakdown, rollback path.

Memory entries updated separately under
~/.claude/projects/.../memory/ (not in this commit since memory lives
outside the repo).
```

After approval:

```
git add local/docs/superpowers/reports/
git commit -m "docs(known-path-removal): applied summary" -m "Final summary doc capturing 7-commit series, architecture, deletes, side-effects, rollback. Memory entries updated separately under ~/.claude/projects/.../memory/." -m "Spec: local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md"
```

Note: this commit is in the `local/` planning repo (sibling to `v10_reports_bot/`), not in the bot repo. Adjust the working directory before running.

- [ ] **Step 9: Final confirmation**

Run from the bot repo:

```
py -3.11 -m pytest tests/ -q
git log --oneline 8512e82..HEAD
```

Expected:
- Test suite: 244 passed.
- Git log: 7 commits between 8512e82 and HEAD, each with a clear known-path-removal subject.

If both confirm, the refactor is complete. Report to user:
- Final test count
- Final commit hash
- Summary of side-effects from the applied doc (OTEL trace shape change, latency change, dead-letter cookie)

---

## Plan self-review

### Spec coverage check

- §1 motivation: explained in the plan header. ✓
- §2 goals (preserve OTEL root span, preserve app.py import, preserve tools/idre_tools.py, trace docs): all addressed across Tasks 0-10. ✓
- §3 non-goals (don't edit README/DEMO_GUIDE/arch-html, no IDRE_INTEGRATION_* successor, no agent refactors, no cdk_deploy touches, no commit without approval): each task ends with "show diff + await approval"; Task 9 explicitly notes frozen docs may have dead links. ✓
- §4 final architecture: Task 10's applied doc reproduces the diagram. ✓
- §5.1 files to delete (8): Task 4 (4 agents + test_router.py), Task 5 (route_signatures.json), Task 9 (IDRE_INTEGRATION_*.md). ✓
- §5.2 files to gut (harness, GraphState, orchestrator, tests, smoke runner, .env): Tasks 1+2+3 (harness + tests), Task 6 (state + orchestrator), Task 7 (smoke runner), Task 8 (.env). ✓
- §5.3 files NOT touched: explicit in the plan header file structure block. ✓
- §6 error handling: net subtraction; covered by the harness gut diff. ✓
- §7 test reshape: Tasks 1+3 + Task 4 (delete test_router.py). Final 244 reconciled in Task 10. ✓
- §8 documentation trail: each task writes a per-step trace doc; Task 10 writes the applied summary + updates the overview index. ✓
- §9 implementation order: matches Tasks 1-10 in this plan. ✓
- §10 migration/rollback: documented in Task 10's applied doc. ✓
- §11 open questions: none, confirmed. ✓
- §12 memory updates: Task 10 Step 5-7. ✓

### Placeholder scan

- `[hash]` placeholders in the applied doc (Task 10 Step 3): annotated as "fill in after Task 10 Step 2 captures actual hashes" — not a plan failure, an explicit data-capture instruction.
- `[fill in after Task 10 lands]` for final commit hash: same.
- Every code block has the exact code to write. ✓
- Every command has its exact expected output named (test count, grep result, etc.). ✓
- No "implement appropriate error handling", "add validation", or "similar to Task N" patterns. ✓
- No "TBD" / "TODO" inside steps.

### Type / signature consistency

- `run_query_v10` signature in Task 1 tests + Task 2 implementation: matches exactly. Both list the same 8 kwargs (`prompt`, `now_anchor`, `user_role`, `feedback_correction_context`, `is_feedback_retry`, `session_id`, `conversation_history`, `clarification_attempted`, `user_identity`). ✓
- `_run_derived` signature in Task 2: dropped `rd` + `error`. Matches spec §5.2. ✓
- GraphState field removal in Task 6 Step 1: lists same 2 fields as spec §5.2 (`router_decision`, `idre_api_response`). ✓
- initial_state key removal in Task 6 Step 2: same 2 keys. ✓
- Test names referenced across tasks (Task 1 adds 3 tests; Task 3 keeps them): identical names. ✓
- Public-surface assertion in Task 3 vs symbol names removed in Task 2: matches (Task 3 removes `_known_path_response`, `_coerce_rows`, `_extract_idre_meta`, `_format_idre_meta`, `_run_known_post_pipeline`, `_canonical_empty_state`, `_render_known_markdown` — all removed in Task 2). ✓

No issues found in self-review.

---

End of implementation plan.
