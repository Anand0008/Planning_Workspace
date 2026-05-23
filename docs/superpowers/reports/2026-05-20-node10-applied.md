# V10 Node 10 — Output Formatter + Response Formatter (paired) Applied

**Date:** 2026-05-20
**Scope:** `agents/output_formatter.py` (full deepdive — V10 header refresh + smoke-S3 fix + first-time test suite) + `agents/response_formatter.py` (coverage backfill for the Gemini fanout helpers + slide_metadata + node integration).
**Outcome:** 4 implementation tasks applied. **236/236 tests pass** (194 prior + 42 new). Diffs in working tree pending user commit.
**Repos touched:** `v10_reports_bot/` only.
**Audit doc:** `local/docs/superpowers/reports/2026-05-20-node10-formatters-audit.md`.
**Paired but asymmetric:** output_formatter got the bulk (it was never touched in Nodes 1-9); response_formatter got only the coverage backfill because the chart-disable change between Nodes 8 and 9 already shipped the header refresh + 12 tests for `_select_chart` + `format_response`.

---

## What was wrong

### I1 — Output formatter stale "V6" module header

Lines 1-19 said *"Output Formatter Agent — V6"* with a single-bullet V6-only history. Same Node-7/8/9 pattern.

### I2 — Smoke S3: `*_last_N_days` columns mis-classified as `days` (user-visible bug)

A COUNT(*) aliased `cases_created_last_7_days = 1020` was being rendered as **"1,020 days"** by the formatter. Root cause:

```python
# agents/output_formatter.py:32 (tokenization splits camel + snake)
# "cases_created_last_7_days" → {"cases", "created", "last", "7", "days"}

# agents/output_formatter.py:202-205 (detection branch for int values)
if isinstance(first_val, int):
    if tokens & _DAYS_KEYWORDS:    # {"days"} ∩ {"days", "duration", ...} = {"days"}
        return "days"               # ← wrong: trailing "_7_days" is a window, not a unit
    return "count"
```

`_DAYS_KEYWORDS = {"days", "duration", "elapsed", "turnaround", "lag"}` was being matched by ANY column containing `days` as a token — including columns where `_last_N_days` is a time-window qualifier.

### I3 — Zero unit-test coverage on output_formatter

`tests/test_output_formatter.py` didn't exist. The agent performs **value-altering** transformations directly visible in the user response (currency formatting, locale-aware date rendering, count vs days unit selection, conditional cell styling for negative amounts + urgency colors + paid_in_full booleans). No regression-pin.

### R1 — Response formatter coverage gap

After the chart-disable change shipped, the 3 Gemini fanout helpers (`_generate_explanation`, `_generate_narrative`, `_generate_suggestions`), `_extract_token_usage`, `_build_slide_metadata`, and `response_formatter_node` integration were all untested. Six code paths exercised on every derived-path response had no static guarantee.

---

## What was changed

### `agents/output_formatter.py` (+44 net)

**Phase 1 — Header refresh.**
- Rewrote lines 1-19 as V10 + History subsection covering V3/V4 intro → V5+ stability → V6 expansion → V7-9 byte-identical → V10 tracing → V10 Node 10 cleanup.
- Added a USD-only comment above `_LOCALE_CONFIGS` documenting that the `currency_prefix = "$"` uniformity across US/EU/UK is intentional (IDRE settles in USD globally).

**Phase 2 — Smoke S3 fix.**
- Added `_TIME_WINDOW_SUFFIX_RE = re.compile(r"_(last|in|within|past|previous)_\d+_(day|days|week|weeks|month|months|year|years)$", re.IGNORECASE)`.
- In `_detect_col_type`, before the `tokens & _DAYS_KEYWORDS` check fires (in three places: the int-value branch, the Decimal-with-fraction branch, and the fallthrough branch), check `_TIME_WINDOW_SUFFIX_RE.search(col_name)`. If matched, treat as count (or currency for fractional Decimal, preserving the original currency vs days disambiguation).
- Side-finding from the test suite: `_fmt_currency` was emitting `"$-50.00"` for negative amounts. Standard accounting format is `"-$50.00"`. Refactored to format the absolute value first, then prepend `sign + currency_prefix`. Small additional fix that fits the Node 10 scope cleanly.

### `tests/test_output_formatter.py` (NEW — 29 tests, 1 file)

**Phase 1 pin (1):** asserts the docstring is V10 + History + names the Node 10 cleanup.

**Phase 2 regression (smoke S3) — 3 tests:**
- `cases_created_last_7_days` (1020 int) → `"count"` — the exact smoke-S3 input.
- The regex catches all 5 window words × multiple time units (`payments_in_30_days`, `users_active_within_60_days`, `orders_past_2_weeks`, `signups_previous_3_months`, `events_last_5_years`).
- 6 legitimate days columns still classify as `days` (`processing_time_days`, `days_since_created`, `lag_days`, `turnaround_days`, `duration_days`, `elapsed_days`).

**`_detect_col_type` spread (6):** date from datetime; date from ISO string; currency from unambiguous keyword; percentage from `win_rate`; raw for unknown string; bool → raw.

**Formatters (9):** US currency `$1,234.50`; `currency_no_cents` rounds to `$1,235`; EU swaps to `$1.234,50`; Decimal input; date strips leading zero; days/count thousands sep; percentage auto-scales 0-1 fractions; percentage passes through > 1 values.

**Conditional formatting (5):** negative currency → red; urgency overdue → red+bold; paid_in_full True → green; pct_change positive → green; normal values produce no style.

**`_format_rows` end-to-end (2):** per-column type detection across mixed rows + negative-amount cell style emission; None values handled.

**Node-level (2):** empty rows pass-through unchanged; happy-path enriches + writes trace + emits cell_styles.

**Capability pin (1):** 15-symbol public-surface assertion including the new `_TIME_WINDOW_SUFFIX_RE`.

### `tests/test_response_formatter.py` (+13 net tests)

**Token usage (2):**
- `_extract_token_usage` parses `input_tokens` / `output_tokens` / `total_tokens` from `usage_metadata`.
- Missing-metadata response returns `{"input": 0, "output": 0, "total": 0}`.

**Gemini fanout helpers — monkeypatched LLM (7):**
- `_generate_explanation` returns text + token usage from a stubbed LLM.
- `_generate_explanation` swallows LLM exceptions and returns `("", {})` (don't crash the response).
- `_generate_narrative` returns text for multi-row results.
- `_generate_narrative` skips the LLM call entirely for < 2 rows (asserted via call-counter).
- `_generate_suggestions` parses a JSON array.
- `_generate_suggestions` strips markdown json fences (\`\`\`json wrapper).
- `_generate_suggestions` returns `[]` on unparseable response.

**`_build_slide_metadata` (2):**
- Returns `{}` when `chart_config is None` (the dormant-since-chart-disable path).
- Populates the expected dict when chart_config is present (for the hypothetical future chart re-enable).

**Node-level integration (2):**
- `response_formatter_node` runs the 3-Gemini fanout in parallel and accumulates token_usage under the `"Response Formatter"` bucket; trace entry shape preserved.
- Empty result path still renders `formatted_response` + emits a trace entry without invoking Gemini.

Public-surface pin updated to include `_extract_token_usage`.

---

## What is now correct

1. **Smoke S3 is closed.** `cases_created_last_7_days = 1020` now renders as `"1,020"`, not `"1,020 days"`. The fix surgically targets the trailing time-window qualifier without breaking legitimate `_days` columns like `processing_time_days`.
2. **Negative currency renders standardly.** `-$50.00` instead of `$-50.00`.
3. **Both formatter agents have first-time regression coverage.** Future refactors of the chart-disable, the cell-formatters, the Gemini fanout, or the slide_metadata will fail loudly.
4. **The agent doctstring is consistent with the V10 deepdive pattern** (Nodes 4/5/7/8/9 already converged on this format).

## What is NOT done in Node 10 (deferred per audit doc §8)

- **`gemini-3.1-pro-preview` model name** in 4 LLM-using agents — cross-agent audit (R2).
- **Gemini fanout latency cost-benefit** — separate scope; would touch 3 LLM calls per response (R3).
- **`slide_metadata` removal** — chart-disable memo flagged this as a deliberate "keep dormant for chart re-enable" decision (R4).
- **M1 generic-noun-as-count edge case** — column named just `total` (with numeric int value) classifies as count, but a numeric Decimal `total` falls through to currency. Same shape as S3 but different keyword. No observed bug; flag for later.
- **M2 `"win"` percentage keyword** — looks like leftover from a sports use-case; not problematic; defer.
- **M4 `currency_no_cents` non-locale test combinations** — covered for US locale only; EU/UK no-cents could be added later if needed.
- **M5 `_fmt_date` Z-suffix / timezone-offset handling** — brittle but no observed bug.

## Carried-over follow-ups (not Node 10's job)

- **Smoke S1/S2** (sql_writer parser fragility + MALFORMED_FUNCTION_CALL) → Node 6.1 follow-up.
- **Smoke S5** (glossary entity over-capture) → Node 2 follow-up.
- **Node 5 leftovers** — stranded `import re` + vestigial trace counters in `schema_verifier_node`.
- **Node 7 follow-ups** — M3 CTE handling, M4 cost-estimate revamp, M5 alias-exclude list.
- **Phase 4 V10-harness validation** under byte-equal harness.
- **Column-level RBAC enforcement**.
- **Phase 5 Design A**.

---

## Diff inventory (for user review before committing)

```
agents/output_formatter.py        (+44 net: V10 header + time-window regex + negative currency fix)
tests/test_output_formatter.py    NEW (~245 LOC, 29 tests)
tests/test_response_formatter.py  (+~180 LOC, +13 tests)
```

Test count: **236/236** (194 baseline from Node 9 + 29 output_formatter + 13 new response_formatter = 42 net new). 42 of 42 Node 10 tests pass.

---

## Methodology notes

Same Node-7/8/9 pattern: combined history audit + decisions in one document; inline execution; no subagent dispatch. The Phase 4 monkeypatching for Gemini-fanout coverage was the most novel part — `langchain_google_genai.ChatGoogleGenerativeAI` was stubbed with a tiny factory that returns a `SimpleNamespace` with the expected `.content` + `.usage_metadata` shape, letting us exercise the success path, the exception path, and the JSON-parse-failure path without any network.

The negative-currency fix was a side-finding from writing the tests — exactly the pattern test-driven development is supposed to surface. The audit didn't flag it because the audit didn't trace through `_fmt_currency` with a negative input; the test did.

Per `[[project-v10-test-framework-flaws]]`, the test count is a structural measure — not a bot-quality measure.

---

## Roadmap status (post-Node-10)

All 14 derived-path agents have now been deepdived:

| # | Agent | Node |
|---|---|---|
| 1 | context_loader | Node 2 |
| 2 | feedback_injector | Node 2 (paired) |
| 3 | ambiguity_scorer | Node 3 |
| 4 | clarification_agent | Node 3 (paired) |
| 5 | schema_mapper | Node 4 |
| 6 | platform_context_agent | Node 4 (paired) |
| 7 | schema_verifier | Node 5 |
| 8 | sql_writer | Node 4 (main) + Node 6 (tools) |
| 9 | sql_validator | Node 7 |
| 10 | executor | Node 8 |
| 11 | debugger | Node 8 (paired) |
| 12 | post_processor | Node 9 |
| 13 | output_formatter | Node 10 |
| 14 | response_formatter | Node 10 (paired, asymmetric) |

Plus Tier-1 router (Node 1, done).

**Remaining work**:
- **Node 6.1 (optional)** — sql_writer parser fragility (smoke S1) + MALFORMED_FUNCTION_CALL handling (smoke S2).
- **Cross-cutting items**: `gemini-3.1-pro-preview` cross-agent audit, Phase 4 V10-harness validation, column-level RBAC, Phase 5 Design A.
- **Micro follow-ups**: Node 2 glossary entity over-capture (smoke S5), Node 5 stranded `import re` + vestigial trace counters, Node 7 alias-exclude/CTE/cost-estimate.

---

End of Node 10 applied report.
