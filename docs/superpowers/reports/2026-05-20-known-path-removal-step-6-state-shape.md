# Step 6 — GraphState + initial_state simplified

**Date:** 2026-05-20
**Diff:** `state/context.py` (-3 lines field defs + docstring update),
  `core/orchestrator.py` (-2 initial_state keys)
**Test count:** 242 (unchanged)

## What was removed

From `state/context.py` GraphState TypedDict:
- `router_decision: Dict[str, Any]`
- `idre_api_response: Dict[str, Any]`

From `core/orchestrator.py` `run_query()` initial_state:
- `"router_decision": {}`
- `"idre_api_response": {}`

Docstring updated to note the 2026-05-20 known-path removal in the
field-history block.

## What was kept

`was_capped: bool` — V10 spec §6.3 executor invariant. Independent of
known path.

## Why this is safe

The two removed fields were ONLY written/read by the harness known
branch (gutted in Step 2). No agent in `core/orchestrator.py`'s
LangGraph ever read them. No test referenced them outside the
test_harness_entrypoint.py tests (deleted in Step 3).

## Remaining references

- `state/context.py` docstring — intentional historical note in the V10
  field-history block.
- `docs/v10-architecture.html` — frozen per session directive.
- `_node6_pipeline_smoke.py` — rewritten in Step 7.

No live-code references remain.

## Verification

`py -3.11 -m pytest tests/ -q` → 242 passed.
