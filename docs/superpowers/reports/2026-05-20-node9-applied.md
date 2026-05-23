# V10 Node 9 — Post-Processor Cleanup Applied

**Date:** 2026-05-20
**Scope:** `agents/post_processor.py` — V10 header refresh, DST-aware America/New_York timezone, dead-code removal (user_transformations + three orphan helpers + dead `__table` branch), externalized urgency_thresholds, first-time test coverage.
**Outcome:** 5 implementation tasks (3 Important + 4 Minor) applied. **194/194 tests pass** (165 prior + 29 new). Diffs in working tree pending user commit.
**Repos touched:** `v10_reports_bot/` only.
**Audit doc:** `local/docs/superpowers/reports/2026-05-20-node9-post-processor-audit.md`.

---

## What was wrong

### I1 — Stale "V6" module header

Lines 1-24 said *"Post-SQL Processor Agent — V6"* with a single-bullet V6-only history. Same Node-7/8 pattern.

### I2 — Zero unit-test coverage on a 597-line value-mutating agent

`tests/test_post_processor.py` didn't exist. The post-processor performs **value-altering** transformations (dispute_number formatting, cents→dollars math, urgency labels, payment-type labels, era-aware fee math, paid-in-full thresholds, % change calc). Bugs here produce wrong values in the user-facing response — not just slow runs. No regression-pin.

### I3 — `_EST_OFFSET = -5` ignored Daylight Saving Time

```python
_EST_OFFSET = timedelta(hours=-5)
def _now_est() -> datetime:
    return datetime.utcnow() + _EST_OFFSET
```

EST is UTC−5 only Nov-Mar; mid-March through early-November is EDT (UTC−4). The previous code was off by 1 hour for **~8 months/year**. Impact: an event at 23:30 EDT (the prior day) gets computed as 22:30 EST, which can flip a *"due tomorrow"* call into *"due today"* across day boundaries — concrete correctness bug for any dispute close to a deadline.

### M1 — `_apply_user_transformations` reads a file that doesn't exist

`data/user_transformations.json` was never present in any version (V3/V4 through V10). The `_apply_user_transformations` block (~60 LOC) ran on every request, parsed a never-existed config, applied nothing. Same dead-on-arrival pattern as Node 5's `column_usage.json`.

### M2 — Three orphan helpers

All defined, never called in V10:
- `_business_days_between` (lines 156-165)
- `_add_business_days` (lines 146-153)
- `_expected_fee` (lines 186-197) — `_process_expected_fees` inlines the same logic instead.

### M3 — `urgency_thresholds` config block in business_rules.json was unused

The JSON declared `urgency_thresholds: {urgent_days: 1, warning_days: 3}` since V6, but `_urgency_level` hardcoded the same values. JSON was misleading about tunability.

### M4 — Soft-delete filter had a dead `__table` branch

```python
if row.get("deletedAt") is not None and "case_note" in str(row.get("__table", "")):
```
SQLAlchemy dict rows have no `__table` key — structurally unreachable. Plus the whole function was now defence-in-depth with sql_writer's V10 SYSTEM_PROMPT enforcing `dispute_line_items WHERE status = 'ACTIVE'` upstream.

### M5 — `_urgency_level(now=None)` fell back to local system time

The only internal caller passes `_now_est()` explicitly, so the bug didn't surface today — but anyone who calls `_urgency_level` directly without a `now` argument got local-system-time semantics. Latent gotcha.

---

## What was changed

### `agents/post_processor.py` (−65 net lines; dead code removed exceeds new docstring)

**Phase 1 — Header refresh.** Rewrote lines 1-24 as V10 + History subsection covering V3/V4 intro → V5+ stability → V6 expansion → V7-9 byte-identical → V10 tracing → V10 Node 9 cleanup.

**Phase 2 — DST-aware EST.**
- Replaced `_EST_OFFSET = timedelta(hours=-5)` with `_EASTERN_TZ = ZoneInfo("America/New_York")` (stdlib, Python 3.9+).
- `_now_est()` now returns `datetime.now(_EASTERN_TZ).replace(tzinfo=None)` — DST-aware, naive (matches `_to_date()` outputs so naive arithmetic doesn't raise `TypeError`).
- `_urgency_level(due_date, now=None)` default now falls back to `_now_est()` instead of `datetime.now()` (M5 fix). Direct callers can no longer accidentally get local-time semantics.

**Phase 3 — Dead code removal.**
- **`_apply_user_transformations`** + **`_load_user_transformations`** + **`_USER_TRANSFORMS_PATH`** + the unconditional `processors.append("user_transformations")` in `_detect_needed_processors` + the `proc == "user_transformations"` branch in `post_processor_node`. Total ~60 LOC of dead code.
- **`_business_days_between`** + **`_add_business_days`** + **`_expected_fee`** orphan helpers (~30 LOC).
- **Dead `__table` branch** in `_process_soft_delete_filter`. Replaced with a defence-in-depth docstring explaining the function's role + pointer to sql_writer's R-rule.
- **Unused imports**: `timedelta` + `timezone` from datetime (no callers remained after orphan removal).

**Phase 4 — Externalized urgency_thresholds.** Added `_get_urgency_thresholds()` helper that reads `urgent_days` + `warning_days` from `business_rules.json` (falls back to the original hardcoded 1 + 3 if the config block is missing). `_urgency_level` now reads thresholds via this helper rather than using inline literals. Non-engineers can tune the boundary now.

### `tests/test_post_processor.py` (NEW — 29 tests, 1 file)

Coverage:

**Header pin (1):** asserts the docstring says V10 + has History + spans V3/V4 through V10.

**DST + EST (3):**
- `_now_est()` returns naive datetime (compatibility with `_to_date()` outputs).
- `_urgency_level` default falls back to `_now_est()`, not local `datetime.now()` (monkeypatched verification).
- Summer (July) anchor produces UTC-4 offset; winter (January) produces UTC-5 — proves the `zoneinfo` import handles DST.

**Dead-code removal (4):**
- `_apply_user_transformations` + `_load_user_transformations` + `_USER_TRANSFORMS_PATH` absent.
- `_business_days_between` + `_add_business_days` + `_expected_fee` absent.
- `_process_soft_delete_filter` source no longer contains `row.get("__table"` / `row.get('__table'` (single + double-quoted variants).
- Soft-delete filter still removes `status="REMOVED"` rows from dispute_line_items (defence-in-depth preserved).

**Externalized thresholds (2):**
- `_get_urgency_thresholds()` returns a dict with `urgent_days` + `warning_days` as ints.
- Monkeypatched `_load_business_rules` with `urgent_days=5` flips a 4-day-out date from `warning` to `urgent` — proves runtime tunability.

**Helpers (2):** `_to_number` (int / float / Decimal / comma-separated string / invalid → None / None → None) + `_to_date` (ISO string / date object / invalid → None / None → None).

**Sub-processors (10 tests across 10 sub-processors):**
- `dispute_numbers` from shortId; idempotent on already-prefixed.
- `cents_to_dollars` for camelCase (`refundAmountCents`) + snake_case (`fee_cents`); None values skipped.
- `urgency_scoring` classifies overdue / urgent / warning / normal at deterministic anchor.
- `processing_time` calendar days; clamps negative (statusChangedAt before createdAt) to 0.
- `payment_status` direction + type labels from `business_rules.json`; unmapped values pass through.
- `expected_fees` SINGLE = $710; BATCHED with 30 line items = $910 base + $150 surcharge = $1060.
- `payment_variance` EXACT / OVERPAYMENT / UNDERPAYMENT descriptions.
- `paid_in_full` flags + both_paid_in_full at era-aware threshold.
- `historical_comparison` first row has no pct_change; subsequent rows show +/- percentages.

**Detection (2):** `_detect_needed_processors` picks shape-relevant subset; `user_transformations` no longer surfaces.

**Node-level (2):** empty rows → skipped trace entry; enrich-and-document populates `computed_column_tooltips`.

**Capability pin (1):** 19-symbol public-surface assertion.

---

## What is now correct

1. **Urgency scoring matches wall-clock time year-round.** A dispute due tomorrow at 11pm EDT is classified consistently with one due tomorrow at 11pm EST. No more 1-hour mis-shift March-November.
2. **The post-processor doesn't run a no-op every request.** `user_transformations` was running unconditionally, reading a file that's never been present, doing nothing. Now removed.
3. **Three dead helpers gone** (`_business_days_between`, `_add_business_days`, `_expected_fee`). Future readers don't have to guess if they're used somewhere.
4. **Dead `__table` heuristic removed.** Soft-delete filter is now clearly defence-in-depth with a docstring explaining the purpose.
5. **`_urgency_level` default is EST.** No longer a latent gotcha for direct callers.
6. **`urgency_thresholds` are tunable via config.** Operations can adjust the boundaries without code change.
7. **29 regression tests pin all 10 sub-processors + the helpers + the node-level wiring.** Future refactors fail loudly.

## What is NOT done in Node 9 (deferred per audit doc §8)

- **Smoke S3** (`*_days` output-formatter mis-unit) — Node 10 (output + response formatters). Wrong file.
- **M6 `_to_date` `val[:26]` slicing hack** — brittle but works in practice; defer.
- **Column-level RBAC** — affects sql_validator + schema_mapper + schema_verifier; separate scope.
- **Phase 5 Design A** — Prisma `@relation()` parsing + sample-values probe.

## Carried-over follow-ups (not Node 9's job)

- **Smoke S5** (glossary entity over-capture) — Node 2 follow-up.
- **S1/S2** (sql_writer parser fragility + MALFORMED_FUNCTION_CALL) — Node 6.1 follow-up.
- **Node 5 leftovers** — stranded `import re` + vestigial trace counters in `schema_verifier_node`.
- **Node 7 follow-ups** — M3 CTE handling, M4 cost-estimate revamp, M5 alias-exclude list.
- **`gemini-3.1-pro-preview` model name** in 4 LLM-using agents — cross-agent audit.
- **Phase 4 V10-harness validation** under byte-equal harness.

---

## Diff inventory (for user review before committing)

```
agents/post_processor.py        (-65 net: dead code removed > new docstring/history added)
tests/test_post_processor.py    NEW (~360 LOC, 29 tests)
```

Test count: **194/194** (165 baseline from Node 8 + chart-disable + 29 new). 29 of 29 Node 9 tests pass.

---

## Methodology notes

Same Node-7/8 pattern: combined history audit + decisions in one document, no separate implementation plan file. Each Phase a small focused edit; inline execution; no subagent dispatch (per `[[feedback-dev-workflow-preferences]]`).

The audit's most useful finding was the DST bug (I3) — the kind of latent correctness issue that's invisible until someone notices urgency labels are 1 hour off in summer. `zoneinfo.ZoneInfo("America/New_York")` is the right stdlib fix; the pre-existing `timedelta(hours=-5)` was a V6 shortcut that aged badly.

Per `[[project-v10-test-framework-flaws]]`, the test count is a structural measure (pytest function count + pass/fail) — not a bot-quality measure.

---

End of Node 9 applied report.
