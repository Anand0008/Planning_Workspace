# Node 9 — Post-Processor — V1→V10 Audit + Architecture Decisions

**Date:** 2026-05-20
**Scope:** `agents/post_processor.py` — the post-execution row-enrichment agent (dispute_number formatting, cents→dollars, urgency scoring, payment labels, expected fees, paid-in-full, period-over-period % change, user-defined transformations).
**Method:** V10 full read + size sweep V1→V10 + caller grep + business_rules.json inspection + dead-code grep + dependency check.
**Empirical-test disclaimer:** No quantitative accuracy claims. Per `[[project-v10-test-framework-flaws]]`, pre-V10 staging numbers are tainted. Architectural reasoning only.

---

## 1. Per-version file inventory

| Path | V1/V2 | V3/V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|---|---|---|---|---|---|---|---|
| `agents/post_processor.py` | — | 20 127 B / 485 L | 20 127 / 485 | **24 117 / 580** | 24 117 / 580 | 24 117 / 580 | 24 117 / 580 | **24 874 / 597** |

Key transitions:

1. **V1/V2**: not present (no post-execution enrichment yet).
2. **V3/V4 → V5+**: byte-identical (485 L). Agent introduced in V3/V4.
3. **V5+ → V6**: +20 % (configurable business rules, computed-column tooltips, pricing-era versioning, user-defined transformations).
4. **V6 → V9**: **byte-identical for four versions** — architecturally stable.
5. **V9 → V10**: +757 B / +17 L. Diff = `@trace_agent` decorator + tracing import. **No behavioural change vs V9.**

So V10 post-processor is essentially **V6 + V10 tracing** — same shape as Node 7's sql_validator finding.

---

## 2. What the V10 agent does

After the executor returns rows, the post-processor:

1. **Detects** which sub-processors are relevant via `_detect_needed_processors(query, sql, rows)` — inspects row shape rather than running everything blindly.
2. **Applies** the relevant processors in order. Up to 11 sub-processors:
   - `dispute_numbers` — `shortId` → `DISP-XXXXXXX`
   - `cents_to_dollars` — `*Cents` / `*_cents` column → `*_dollars` (value / 100)
   - `urgency_scoring` — due_date / eligibilityDueDate / paymentDueDate → urgency level + message + days_remaining (EST-aware)
   - `processing_time` — `createdAt` → `statusChangedAt` calendar days
   - `payment_status` — direction + type → human-readable labels from `business_rules.json`
   - `soft_delete_filter` — drops `status = 'REMOVED'` rows in dispute_line_items
   - `expected_fees` — entity/cms/total fee + pricing_era (era-aware from `business_rules.json`)
   - `payment_variance` — variance_type + amount → "Paid exact amount" / "Overpaid by $X" / "Underpaid by $X"
   - `paid_in_full` — ip_paid_amount / nip_paid_amount → flags + status strings (era-aware threshold)
   - `historical_comparison` — period-over-period % change (regex-detected period column)
   - `user_transformations` — `data/user_transformations.json` driven (days_since, flag_condition, same_org_check)
3. **Documents** all newly-added columns via `_collect_column_tooltips()` against `COMPUTED_COLUMN_DOCS` (in-code dictionary).
4. **Updates** `state['query_result']` + `row_count` + adds `computed_column_tooltips` field + agent_trace entry.

Reads: `config/business_rules.json` (pricing_versions, pricing_era_boundaries, direction_labels, payment_type_labels, terminal_statuses, urgency_thresholds).

---

## 3. Concrete issues identified in V10

### Important

**I1 — Stale "V6" module header.** Lines 1-24 still say "Post-SQL Processor Agent — V6" with V6-only history bullet. Same vintage issue Nodes 4/5/7/8 cleaned up. Should be V10 + History subsection covering V3/V4 intro → V5+ → V6 expansion → V7-9 stability → V10 tracing.

**I2 — Zero unit-test coverage** on a 597-line row-mutating agent. `tests/test_post_processor.py` does not exist. The post-processor performs **value-altering** transformations that flow directly into the user-facing response (dispute_number formatting, cents→dollars conversion, urgency labels, payment type labels, expected fee math). Bugs here produce wrong values, not just slow runs. Same pre-Node-7 sql_validator situation.

**I3 — `_EST_OFFSET = -5` ignores Daylight Saving Time.**

`agents/post_processor.py:35` and `agents/post_processor.py:200-201`:
```python
_EST_OFFSET = timedelta(hours=-5)
def _now_est() -> datetime:
    return datetime.utcnow() + _EST_OFFSET
```

EST is UTC−5; EDT (mid-March → early November) is UTC−4. The current code is off by 1 hour for **roughly 8 months of every year**. Impact: an event at 00:30 UTC-4 (EDT midnight) gets computed as 19:30 the previous day in the bot's fake EST, which can flip a "due tomorrow" call into "due today" or vice-versa across the day boundary. Concrete correctness bug.

`zoneinfo.ZoneInfo("America/New_York")` is the stdlib fix (Python 3.9+; we're on 3.11). It handles DST automatically.

### Minor

**M1 — `_apply_user_transformations` reads a file that doesn't exist.** `data/user_transformations.json` is referenced but absent — same dead-on-arrival pattern as Node 5's `column_usage.json` (input file never written in any version). `_load_user_transformations` returns `[]`; the whole `_apply_user_transformations` block (lines 204-264, ~60 LOC) and the `user_transformations` branch in `_detect_needed_processors` (line 504) are effectively no-ops. Dead since introduction.

**M2 — Three orphan helpers.** All defined, never called in V10:
- `_business_days_between` (lines 156-165)
- `_add_business_days` (lines 146-153)
- `_expected_fee` (lines 186-197) — has the right behaviour but `_process_expected_fees` inlines the same logic instead of calling it (lines 350-374).

Combined ~30 LOC of orphan code.

**M3 — `urgency_thresholds` config block is unused.** `business_rules.json` declares `urgency_thresholds: {overdue_days: 0, urgent_days: 1, warning_days: 3}` but `_urgency_level` (lines 168-183) hardcodes the same thresholds. Either the JSON should be wired in (so the values are tunable without code change) or removed (the JSON is misleading about what's configurable).

**M4 — Soft-delete filter has a dead `__table` heuristic + is redundant with sql_writer.** `_process_soft_delete_filter` (lines 339-347):
```python
if row.get("deletedAt") is not None and "case_note" in str(row.get("__table", "")):
    continue
```
SQLAlchemy dict rows have no `__table` key; this branch never fires. **Plus**, sql_writer's V10 SYSTEM_PROMPT (line 92) already mandates `dispute_line_items WHERE status = 'ACTIVE'` — so the upstream agent enforces what the post-processor is trying to clean up. Question: keep `_process_soft_delete_filter` as defence-in-depth, or remove?

**M5 — `_urgency_level` defaults `now=datetime.now()` (local time, not EST).** Lines 168-169:
```python
def _urgency_level(due_date, now=None):
    now = now or datetime.now()
```
The only internal caller (`_process_urgency_scoring` line 297) passes `_now_est()` explicitly, so the bug doesn't surface today. But anyone who calls `_urgency_level` directly without a `now` argument gets local-system-time semantics. Easy to mis-use. Latent gotcha.

**M6 — `_to_date` uses `val[:26]` slicing hack for fractional seconds.** Brittle but works for the SQLAlchemy MySQL DATETIME format in practice. Defer.

---

## 4. Decisions for Node 9

Each decision has 2-3 options. **Recommended choice in bold.**

### D1 — Stale "V6" header (I1)

**(a) Rewrite as V10 + History.** Same pattern as Nodes 4/5/7/8. Trivial.

### D2 — `_EST_OFFSET = -5` DST bug (I3)

| Option | Pros | Cons |
|---|---|---|
| **(a) Switch to `zoneinfo.ZoneInfo("America/New_York")` for the urgency calculation** | Correct year-round including DST transitions. stdlib (no new dep). Same one-liner footprint as the current code. | `zoneinfo` requires Python 3.9+ — we're on 3.11, so fine. Need to handle the case where the input datetime is timezone-naive (assume UTC) vs aware. |
| (b) Document the bug, defer the fix | Cheaper. | Real correctness bug 8 months/year. |
| (c) Add an `if month in (3..10)` quick hack | Cheaper than (a). | Doesn't handle the DST transition weekends correctly + accumulates code we'll just have to rip out later. |

**Recommendation: (a).** Real bug, stdlib fix, no upgrade needed.

### D3 — Dead code cleanup (M1 + M2)

| Option | Pros | Cons |
|---|---|---|
| **(a) Remove the user_transformations block + the three orphan helpers (~90 LOC)** | Same Node-5 cleanup pattern. Net file size −15 %. Removes the dead-on-arrival file dependency. | If anyone _planned_ to use `data/user_transformations.json` in the future, they'd need to re-introduce the loader. No evidence anyone has. |
| (b) Keep, document as deferred | Cheaper. | ~90 LOC of code that doesn't do anything stays in the file. |

**Recommendation: (a).** The `data/user_transformations.json` file has never existed in any version. Same dead-on-arrival pattern as `column_usage.json` (Node 5). Following Node 5 precedent.

### D4 — Test coverage (I2)

| Option | Pros | Cons |
|---|---|---|
| **(a) Write `tests/test_post_processor.py` with ~20-25 tests** | Pins the value-altering behaviour. Mirror of Nodes 7/8 pattern. | ~300 LOC test code. |
| (b) Skip | Cheaper now. | Same risk as pre-Node-7. |

**Recommendation: (a).** Mandatory for a value-altering agent. Coverage plan in Phase 4.

### D5 — Soft-delete filter (M4)

| Option | Pros | Cons |
|---|---|---|
| (a) Delete the function entirely (sql_writer handles it upstream) | Smaller code. | Loses defence-in-depth. If sql_writer's SYSTEM_PROMPT regresses or the LLM ignores rule R, the wrong rows reach the response. |
| **(b) Keep the function but remove the dead `__table` branch + add a comment explaining its role as defence-in-depth** | Belt-and-suspenders. The dead branch goes; the function clarifies its purpose. | Two checks for the same thing. |
| (c) Keep as-is | Zero work. | Dead `__table` branch confuses future readers. |

**Recommendation: (b).** Defence-in-depth is worth keeping for a value-mutating safety check. Dead `__table` branch goes.

### D6 — `urgency_thresholds` in business_rules.json unused (M3)

| Option | Pros | Cons |
|---|---|---|
| **(a) Wire the JSON values into `_urgency_level`** | Externalizes the thresholds. Non-engineers can tune them without code change. | Tiny refactor. |
| (b) Remove the unused block from JSON | Smaller config. | Loses the option to externalize. |

**Recommendation: (a).** The JSON is already the right artifact for runtime-tunable behaviour.

### D7 — `_urgency_level` default `now=None` falls back to local time (M5)

**(a) Change default to `_now_est()`.** Trivial — eliminates the latent gotcha for any future direct caller. Internal callers unaffected.

### D8 — Smoke S3 (`*_days` output-formatter mis-unit)

| Option | Pros | Cons |
|---|---|---|
| (a) Fold into Node 9 | One pass touches more. | S3 is output_formatter, not post_processor. Scope creep. |
| **(b) Defer to Node 10 (paired output + response formatter)** | Scope discipline. | S3 stays surfaced until Node 10. |

**Recommendation: (b).** Wrong file.

### D9 — M6 `_to_date` slicing hack

**Defer.** Brittle but works in practice on the SQLAlchemy MySQL DATETIME format. No observed bug.

---

## 5. Concrete Node 9 plan

### Phase 1 — Header + docstring refresh (D1) ~10 min
- Rewrite the module docstring (lines 1-24) as V10 + History subsection covering V3/V4 intro → V5+ stability → V6 expansion → V7-9 byte-identical → V10 tracing → V10 Node 9 cleanup.
- One unit test asserting the header no longer says "V6" and contains "V10" + a History block.

### Phase 2 — DST-aware EST (D2.a) ~20 min
- Replace `_EST_OFFSET = timedelta(hours=-5)` and `_now_est()` with a `zoneinfo.ZoneInfo("America/New_York")`-based implementation.
- Make `_urgency_level`'s default `now=None` fall back to `_now_est()` (D7).
- Tests: assert summer-time anchor produces a -4h offset; winter-time produces -5h; the urgency boundary at "due tomorrow" behaves correctly across the day boundary.

### Phase 3 — Dead code removal (D3 + D5.b) ~25 min
- Delete:
  - `_apply_user_transformations` + `_load_user_transformations` + `_USER_TRANSFORMS_PATH` + the `user_transformations` branch in `_detect_needed_processors`.
  - `_business_days_between`, `_add_business_days`, `_expected_fee` (all unused).
  - The dead `__table` branch in `_process_soft_delete_filter`.
- Add comment to `_process_soft_delete_filter` documenting its role as defence-in-depth + pointer to sql_writer's R-rule.
- Update `COMPUTED_COLUMN_DOCS` to drop the user-transformation column docs.
- Tests asserting the removed symbols are absent.

### Phase 4 — Externalize `urgency_thresholds` (D6) ~15 min
- Read `urgency_thresholds` from business_rules.json in `_urgency_level`.
- Cache as a module-level constant after first read.
- Test: temporarily monkey-patch the loader to return different thresholds; confirm urgency classification follows.

### Phase 5 — Test scaffolding (D4) ~45 min
`tests/test_post_processor.py` with ~22 tests:
- **Header pin** (1): Phase 1 header.
- **DST + EST** (3): summer EDT offset; winter EST offset; urgency boundary across day-flip.
- **Helpers** (4): `_to_number` (int / float / Decimal / string-with-commas / None); `_to_date` (datetime / date / ISO string / invalid).
- **Sub-processors** (10):
  - `_process_dispute_numbers`: shortId → DISP-XXXXXXX, idempotent on already-prefixed.
  - `_process_cents_to_dollars`: refundAmountCents → refund_amount_dollars (÷ 100, round to 2).
  - `_process_urgency_scoring`: classifies overdue / urgent / warning / normal.
  - `_process_processing_time`: createdAt + statusChangedAt → days, clamped to 0.
  - `_process_payment_status`: direction + type labels from business_rules.json.
  - `_process_soft_delete_filter`: removes status=REMOVED rows from dispute_line_items.
  - `_process_expected_fees`: SINGLE / BUNDLED / BATCHED fee math; pricing_era determined by createdAt.
  - `_process_payment_variance`: EXACT / OVERPAYMENT / UNDERPAYMENT descriptions.
  - `_process_paid_in_full`: era-aware threshold + status strings.
  - `_process_historical_comparison`: regex-detects period column + computes pct_change.
- **Detection** (2): `_detect_needed_processors` selects right subset for a given (query, sql, rows) shape.
- **Node-level** (2): `post_processor_node` skips on empty rows; integration with `computed_column_tooltips`.

### Phase 6 — Closeout
- `local/docs/superpowers/reports/2026-05-20-node9-applied.md` mirroring Nodes 7/8.
- New memory entry `project_node9_post_processor_cleanup.md`.
- MEMORY.md index updated.
- Full pytest — expect 165 + ~22 ≈ ~187.

---

## 6. Test count projection

Current: 165/165.
Node 9 additions: ~22 tests across the 5 phases.
Expected after Node 9: **~187 tests** all passing.

---

## 7. Effort estimate

~1.5-2.0 hours total. Heaviest single deepdive yet because:
- Test suite is the largest by count (~22 tests touching 10 sub-processors).
- DST fix needs careful before/after tests.
- Dead code removal is volumetrically large (~90 LOC).

Execution mode: **inline** (same conclusion as Nodes 6/7/8). No subagent dispatch needed — each Phase is focused.

---

## 8. What's deliberately NOT in Node 9

- **Smoke S3** (`*_days` output-formatter mis-unit) — Node 10 (output + response formatters).
- **Smoke S5** (glossary entity over-capture) — Node 2 follow-up.
- **M6 `_to_date` slicing hack** — defer; brittle but works.
- **Column-level RBAC** enforcement — still pending; separate scope.
- **Phase 5 Design A** — Prisma `@relation()` parsing + sample-values probe.

---

End of Node 9 audit + decisions.
