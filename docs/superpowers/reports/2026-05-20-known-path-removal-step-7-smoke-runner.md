# Step 7 — _node6_pipeline_smoke.py stripped

**Date:** 2026-05-20
**Diff:** `_node6_pipeline_smoke.py` 329 LOC → 197 LOC (-132 net,
  untracked file — no commit)

## What was removed

- `KNOWN_PATH_PROMPTS` constant (12 prompts)
- `REGRESSION_PROMPTS` constant (14 mixed-path prompts)
- `--known`, `--full`, `--regression` modes
- `run_full()`, `run_regression()` functions
- `_verdict()`'s `path == "known"` + `fallback_reason` branches
- Router-decision-related fields in `run_one`'s result-summary block
  (`router_decision`, `_v10_router_decision`, `fallback_reason`,
  `data`, `_idre_status_code`, `_idre_latency_ms`)

## What was kept

- `DERIVED_PATH_PROMPTS` constant (15 prompts)
- `BATCH_PROMPTS` constant (4 prompts)
- `--derived`, `--batch` modes, default-prompt mode, single-prompt
  positional-arg mode
- `_fmt_block`, `_summarize_agent_trace`, `_summarize_data`, `run_one`,
  `run_batch`, `_verdict`
- The `OTEL_SDK_DISABLED=true` env-var setdefault (avoids OTLP retry
  noise when no local collector is running)

## Why no commit

The file is untracked per the `_*.py` ad-hoc-script convention
established earlier in the V10 deepdive. Edits stay local.

## Verification

Optional live smoke not run in this step. The unit-test suite at
242/242 covers the harness wrapper contract; a live smoke is
appropriate after Task 10 lands as a final integration check.
