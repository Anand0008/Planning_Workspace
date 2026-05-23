# Step 4 — Agent files deleted

**Date:** 2026-05-20
**Files deleted:** 5
**Test count:** 252 → 242

## Deleted

| File | LOC | Role |
|---|---|---|
| `agents/router.py` | 165 | known/derived classifier — 12 signature scoring |
| `agents/idre_api_client.py` | 107 | IDRE HTTP client + cookie auth |
| `agents/parameter_extractor.py` | 47 | NL → IDRE query-param resolver |
| `agents/response_normalizer.py` | 20 | IDRE response shape normalizer |
| `tests/test_router.py` | 87 | 10 router unit tests |

## Verification

- `Grep` for module imports across the repo: only match was inside
  `tests/test_router.py` itself (being deleted).
- `py -3.11 -m pytest tests/ -q` → 242 passed.

## Why these are safe to delete

The router was only ever called by `harness_entrypoint.run_query_v10`'s
known branch (gutted Step 2). The IDRE client's only caller was the
same parent. parameter_extractor + response_normalizer were
router-side helpers. test_router.py covered only the deleted module.
