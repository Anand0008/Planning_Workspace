# Step 2 — harness_entrypoint.py gutted to the wrapper

**Date:** 2026-05-20
**Diff:** `harness_entrypoint.py` 389 LOC → 156 LOC (-233 net)
**Test count:** 264 → 251 passing + 13 expected failures (cleaned in Step 3)

## What was removed

- `_coerce_rows`, `_render_known_markdown`, `_canonical_empty_state`,
  `_known_path_response` — known-only helpers and rendering.
- `from agents.router import route` + `rd = route(prompt)` + the
  `if rd.path == "known":` branch + `IdreApiClient()` invocation.
- `from agents.idre_api_client import IdreApiClient` + `from
  agents.response_normalizer import normalize` imports.
- `from datetime import datetime, timezone` import (unused after the
  helpers went).
- `import time` (only consumer was `_canonical_empty_state`).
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

13 tests in `tests/test_harness_entrypoint.py` reference symbols this
gut removed:
- 4 `test_coerce_rows_*` tests
- 7 `test_known_path_response_*` tests
- 1 `test_canonical_empty_state_safe_defaults`
- 1 `test_public_surface_preserved` (asserts presence of the removed
  symbols)

Step 3 deletes those tests and replaces with a wrapper-focused suite.

## Verification

`py -3.11 -m pytest tests/ -q` → 251 passed, 13 failed (all expected
in `test_harness_entrypoint.py`; no failures outside).

The 3 characterization tests added in Step 1 survived the gut:
`test_run_query_v10_forwards_all_kwargs_to_orchestrator`,
`test_run_query_v10_returns_orchestrator_state_unchanged`,
`test_run_query_v10_opens_v10_query_otel_span` — all pass.
