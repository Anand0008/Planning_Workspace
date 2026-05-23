# Step 1 — Characterization tests added

**Date:** 2026-05-20
**Diff:** `tests/test_harness_entrypoint.py` (+3 tests, +1 helper)
**Test count:** 261 → 264

## What was added

Three characterization tests for `run_query_v10`:

1. `test_run_query_v10_forwards_all_kwargs_to_orchestrator` — pins every
   kwarg `app.py` passes (prompt, user_role, session_id,
   conversation_history, clarification_attempted, user_identity,
   feedback_correction_context, is_feedback_retry) reaching the
   orchestrator. Uses `monkeypatch.setattr` on `core.orchestrator.run_query`
   to capture.

2. `test_run_query_v10_returns_orchestrator_state_unchanged` — pins that
   the harness returns the orchestrator's state dict for derived
   prompts. Uses key-presence assertions to stay green both pre-gut
   (where the harness adds `router_decision`) and post-gut (where it
   returns unchanged). Stricter identity-equal pin lands in Step 3.

3. `test_run_query_v10_opens_v10_query_otel_span` — wraps the OTEL
   tracer's `start_as_current_span` to record span names; asserts
   `v10.query` is emitted on every invocation. This is the observability
   invariant from `[[feedback-observability]]`.

Helper added: `_make_derived_prompt()` — returns a prompt the router
classifies as derived (no signature match), so the test exercises the
derived branch only.

## Why this is the right shape

Done before the gut so the suite has explicit pins on the surviving
behavior. If Task 2's surgery breaks any of these three, we catch it
immediately instead of discovering missing telemetry / dropped kwargs
in production.

## Verification

`py -3.11 -m pytest tests/ -q` → 264 passed.
The 3 new tests passed individually; full suite green.
