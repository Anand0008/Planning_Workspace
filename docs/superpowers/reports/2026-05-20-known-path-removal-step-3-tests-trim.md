# Step 3 — test_harness_entrypoint.py trimmed

**Date:** 2026-05-20
**Diff:** `tests/test_harness_entrypoint.py` 274 LOC → 134 LOC (-140 net)
**Test count:** 251 passing + 13 failing → 252 passing, 0 failing

## What was removed (13 tests + helpers)

- 4 `test_coerce_rows_*` tests
- 7 `test_known_path_response_*` tests
- 1 `test_canonical_empty_state_safe_defaults`
- Old `test_public_surface_preserved` (asserted on removed symbols —
  replaced with the inverted version below)

Helpers removed: `_fake_rd` factory, `from types import SimpleNamespace`
import.

## What was kept / added

- `test_run_query_v10_signature_accepts_app_kwargs` (kept from HEAD)
- `test_run_query_v10_forwards_all_kwargs_to_orchestrator` (from Step 1)
- `test_run_query_v10_returns_orchestrator_state_unchanged` — Step 1
  used key-presence; Step 3 upgraded to **identity-equal** (`result is
  sentinel`) since the harness no longer augments
- `test_run_query_v10_opens_v10_query_otel_span` (from Step 1)
- `test_public_surface_preserved` — revised:
  - Positive surface: `run_query_v10`, `_run_derived`, `run`
  - Negative surface: assert `_known_path_response`, `_coerce_rows`,
    `_extract_idre_meta`, `_format_idre_meta`,
    `_run_known_post_pipeline`, `_canonical_empty_state`,
    `_render_known_markdown` are GONE (regression catch for accidental
    re-introduction)

## Why the inverted public-surface test matters

Belt-and-suspenders against accidental re-addition of known-path code
during a future refactor. If someone copies the old harness or
re-introduces a helper with one of those names, the test fails loudly.

## Verification

`py -3.11 -m pytest tests/test_harness_entrypoint.py -v` → 5 passed.
`py -3.11 -m pytest tests/ -q` → 252 passed, 0 failed.
