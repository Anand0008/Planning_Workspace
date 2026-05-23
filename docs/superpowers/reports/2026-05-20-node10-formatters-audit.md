# Node 10 — Output Formatter + Response Formatter (paired) — Audit + Architecture Decisions

**Date:** 2026-05-20
**Scope:** `agents/output_formatter.py` (full deepdive — never touched before) + `agents/response_formatter.py` (focused coverage gaps — the chart-disable change already shipped, but the V1→V10 audit and the Gemini-fanout test coverage are still missing).
**Method:** V10 full reads of both agents inline; size sweep V1→V10; smoke-test S3 root-cause isolation.
**Empirical-test disclaimer:** No quantitative accuracy claims. Per `[[project-v10-test-framework-flaws]]`, pre-V10 staging numbers are tainted. Architectural + concrete-reproduction reasoning only.

---

## 1. Per-version file inventory

| Path | V1/V2 | V3/V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|---|---|---|---|---|---|---|---|
| `agents/output_formatter.py`   | 6 546 B / 201 L | 10 240 / 283 | 10 651 / 297 | **10 897 / 334** | 10 897 / 334 | 10 897 / 334 | 10 897 / 334 | **11 535 / 347** |
| `agents/response_formatter.py` | 12 453 / 320 | 12 453 / 320 | 12 453 / 320 | **16 425 / 434** | 16 425 / 434 | 16 425 / 434 | 16 425 / 434 | **12 517 / 321** |

Key transitions:

**Output formatter** — same shape as the other agents we've audited: V6→V9 byte-identical for four versions, V10 = V6 + `@trace_agent` decorator. **No structural cleanup ever happened** — never touched in any of Nodes 1-9.

**Response formatter** — V10 is **smaller than V9** (−24 %), uniquely. Cause: the 2026-05-20 user-driven chart-disable change between Nodes 8 and 9 collapsed the 9-shape `_select_chart` decision tree to 2 shapes (number/table) and dropped the supporting helpers. That cleanup was narrow — header was already refreshed to V10, 12 tests were added covering chart-disable + `format_response`. **What's still missing**: V1→V10 audit signal-gathering, coverage for the Gemini fanout, slide_metadata, the node-level integration.

---

## 2. Output Formatter — V10 state + smoke S3 root cause

### What it does

Cell-level value formatting. For each result-set column:

1. **Detect** the value type via `_detect_col_type(col_name, sample_vals)` — picks one of: `date`, `currency`, `percentage`, `days`, `count`, `raw`. Detection uses both column-name tokenization (camelCase + snake_case split) AND value-type sniffing.
2. **Format** each cell via the matching `_fmt_*` function (locale-aware for currency + date via `state['user_preferences']`).
3. **Compute** `cell_styles` for conditional UI formatting (red for negative currency, urgency colors for due_date buckets, green/red for paid_in_full booleans, signed pct_change).

Locale configs (`_LOCALE_CONFIGS`) for US / EU / UK — decimal sep + thousands sep + date format. Currency prefix is `$` for all three (probably intentional — IDRE is USD-only — but worth a comment).

### Smoke S3 reproduction — root cause isolated

The smoke run produced **`"1,020 days"`** as the answer to *"how many cases were created in the last 7 days"* — when 1020 was actually the count of cases.

Trace through the code with the actual column name (`cases_created_last_7_days`, an `int` value from `COUNT(*) AS cases_created_last_7_days`):

```python
# agents/output_formatter.py:32-34 — tokenization
def _tokenize(col_name):
    snake = _CAMEL_SPLIT.sub("_", col_name).lower()
    return {t for t in re.split(r"[_\-\s]+", snake) if t}
# cases_created_last_7_days → {"cases", "created", "last", "7", "days"}

# agents/output_formatter.py:51 — keyword set
_DAYS_KEYWORDS = {"days", "duration", "elapsed", "turnaround", "lag"}

# agents/output_formatter.py:202-205 — detection branch
if isinstance(first_val, int):
    if tokens & _DAYS_KEYWORDS:    # {"days"} ∩ keywords = {"days"} → truthy
        return "days"               # ← bug: returns "days" for a count
    return "count"
```

`{"days"}` ∈ keywords matches because `"days"` is a token in the column name — but in this column it's the trailing time-window qualifier of `"last_7_days"`, not the unit of the value. The value is a **count**, not a duration.

### Output formatter — Issues identified

**Important:**

- **I1 — Stale "V6" module header.** Same Node-7/8/9 pattern. Needs V10 + History.
- **I2 — Smoke S3: `cases_..._N_days` columns mis-classified as `days`.** Concrete user-visible bug. Fix needs to distinguish "the value is in units of days" (duration) from "the column name refers to a time window of N days" (count over a window).
- **I3 — Zero unit-test coverage** on a 347-line value-mutating agent. `tests/test_output_formatter.py` doesn't exist.

**Minor:**

- **M1 — Generic-noun-as-count edge case.** Column named just `total` (or `value`, `expected`) with a numeric value gets currency detection via the `_AMBIG_CURRENCY` fallback (`output_formatter.py:227`). If the SQL alias is `total` for a COUNT result, the output gets formatted as currency (`$1,020.00` instead of `1,020`). Same shape as S3 (alias-driven misdetection) but a different keyword. Out-of-scope for the S3 fix; flag for later.
- **M2 — `_PERCENTAGE_KEYWORDS` includes `"win"`** — looks like leftover from a sports/dispute "win rate" use case. Defer.
- **M3 — All three locales (US/EU/UK) have `currency_prefix = "$"`** — almost certainly intentional (IDRE is USD-only) but should be a comment, not a silent uniformity.
- **M4 — `currency_no_cents` preference is wired but untested.** No regression-pin for the no-cents formatting path.
- **M5 — `_fmt_date` doesn't handle `Z` suffix or timezone offsets** in input strings. Brittle (same as post_processor's `_to_date` M6 — deferred there too).

---

## 3. Response Formatter — state after chart-disable + outstanding coverage gaps

### Current state (post chart-disable)

- Module docstring already says "Response Formatter Agent — V10" (rewritten during chart-disable).
- `_select_chart` already collapsed to 2 shapes (number / table).
- `format_response` (markdown rendering) tested.
- `tests/test_response_formatter.py` has 12 tests covering chart-disable + `format_response` + public-surface pin.

### What's still untested

- `_generate_explanation(sql)` — Gemini fanout call #1 (one-sentence SQL explainer).
- `_generate_narrative(intent, rows)` — Gemini fanout call #2 (2-4 sentence analytical narrative).
- `_generate_suggestions(intent, rows)` — Gemini fanout call #3 (JSON array of 3 follow-ups).
- `_extract_token_usage(response)` — token counting from Gemini response metadata.
- `_build_slide_metadata` — slide-export bundle (dormant since chart_config is now always None).
- `response_formatter_node` — end-to-end integration: ThreadPoolExecutor fanout + state updates + agent_trace + token_usage accumulation.

### Response formatter — Issues identified

**Important:**

- **R1 — Coverage gap: 6 untested code paths.** All four LLM-using helpers + slide_metadata + the node integration. The chart-disable change shipped without these — they need backfill now.

**Minor (all defer):**

- **R2 — `gemini-3.1-pro-preview` model name** (cross-agent — 4 agents use it). Out of Node 10 scope. Already flagged in `[[project-pipeline-smoke-findings]]` and `[[project-node8-executor-debugger-cleanup]]`. Needs a separate cross-agent audit.
- **R3 — Gemini fanout latency cost.** Three Gemini calls per response on `gemini-3.1-pro-preview`. Worth measuring + deciding which to keep, but not Node 10 scope.
- **R4 — `slide_metadata` is structurally dormant.** Returns `{}` for every request (since `chart_config` is now always None). Could be removed entirely or kept for a future chart-re-enable. Defer per chart-disable memory's documented intent.

---

## 4. Decisions for Node 10

Each decision has 2-3 options. **Recommended choice in bold.**

### D1 — Output formatter header (I1)

**(a) Rewrite as V10 + History.** Same Node-7/8/9 pattern.

### D2 — Smoke S3 fix (I2)

| Option | Pros | Cons |
|---|---|---|
| **(a) Reorder detection: time-window-suffix takes precedence over days-keyword.** Detect the pattern `_(last|in|within|past|previous)_\d+_(day|days|week|weeks|month|months|year|years)$` on the column name. If present, treat as count (regardless of `days` keyword being a token). Otherwise fall through to existing logic. | Precise — only affects the exact pattern that triggered S3 + similar (`payments_in_30_days`, `users_active_within_60_days`). Doesn't break legitimate days columns like `processing_time_days` / `days_since_X` / `lag_days`. Single regex + one line in `_detect_col_type`. | Adds a new helper for the regex. |
| (b) Drop `days` from `_DAYS_KEYWORDS`, require column to start with a duration-noun prefix | Simpler keyword set. | Breaks legitimate `processing_time_days`, `cases_response_time_days`, etc. — these don't start with a duration noun. |
| (c) Pull the COUNT/SUM detection from the SQL itself, override column-name detection | Most semantically correct. | Output formatter doesn't currently see the SQL — would need to plumb it through state. Larger architectural change. |

**Recommendation: (a).** Pattern-match the time-window suffix. Precise, additive, leaves the rest of the days detection working.

### D3 — Output formatter test coverage (I3)

**(a) Add `tests/test_output_formatter.py` with ~22-25 tests** covering: header refresh, type detection (9-10 tests across date/currency/percentage/days/count/raw + S3 regression + M1 edge case awareness), each `_fmt_*` formatter (4 tests including `currency_no_cents` and locale variants), conditional formatting (`_compute_conditional_format`), `_format_rows` end-to-end, `output_formatter_node` (empty + happy path), public-surface pin.

### D4 — Response formatter coverage backfill (R1)

**(a) Extend `tests/test_response_formatter.py` with ~10 new tests** covering the Gemini fanout helpers (with monkeypatched LLM mocks — they exist as plumbing to be exercised without real API calls), `_build_slide_metadata` (returns `{}` when chart_config is None, structured dict otherwise), `_extract_token_usage` (parses usage_metadata + handles missing fields), `response_formatter_node` integration (token_usage accumulation, trace entry shape, ThreadPool fanout doesn't crash on errors).

### D5 — Output formatter minor (M1, M2, M3, M4, M5) + Response formatter minor (R2, R3, R4)

**Defer all.** M3 gets a comment (one-line) noting USD-only intent.

### D6 — Smoke S1/S2 / Smoke S5 / Node-2/5/7 follow-ups

Defer — none are formatter scope.

---

## 5. Concrete Node 10 plan

### Phase 1 — Output formatter header (D1) ~10 min
- Rewrite the module docstring as V10 + History subsection (V3/V4 intro → V5+ stability → V6 expansion → V7-9 byte-identical → V10 tracing → V10 Node 10 cleanup).
- M3 one-liner: comment on `_LOCALE_CONFIGS` documenting USD-only currency prefix.

### Phase 2 — Smoke S3 fix (D2.a) ~20 min
- Add `_TIME_WINDOW_SUFFIX_RE = re.compile(r"_(last|in|within|past|previous)_\d+_(day|days|week|weeks|month|months|year|years)$", re.IGNORECASE)`.
- In `_detect_col_type`, before the `tokens & _DAYS_KEYWORDS` check on int values, check `_TIME_WINDOW_SUFFIX_RE.search(col_name)`. If matched, skip days detection (return `"count"`).
- Test: `cases_created_last_7_days` → `"count"`; `payments_in_30_days` → `"count"`; `processing_time_days` → `"days"` (unchanged); `days_since_X` → `"days"` (unchanged); `lag_days` → `"days"` (unchanged).

### Phase 3 — Output formatter test scaffolding (D3) ~50 min
- Create `tests/test_output_formatter.py` with ~22 tests across the categories above.

### Phase 4 — Response formatter coverage backfill (D4) ~30 min
- Extend `tests/test_response_formatter.py` with ~10 new tests using `monkeypatch` against `ChatGoogleGenerativeAI.invoke`.

### Phase 5 — Closeout
- `local/docs/superpowers/reports/2026-05-20-node10-applied.md`.
- New memory entry `project_node10_formatters_cleanup.md`.
- MEMORY.md index updated.
- Full pytest — expect 194 + ~32 ≈ ~226.

---

## 6. Test count projection

Current: 194/194.
Node 10 additions: ~22 output_formatter + ~10 response_formatter = ~32.
Expected after Node 10: **~226 tests** all passing.

---

## 7. Effort estimate

~1.5-1.8 hours total. Per Node 7/8/9 pattern, inline execution; no subagent dispatch.

The Gemini-fanout test backfill (Phase 4) is the most fiddly part — needs monkeypatching `langchain_google_genai.ChatGoogleGenerativeAI`, simulating both a successful response and an exception (to verify the try/except returns `("", {})` cleanly). All four functions can be tested without network.

---

## 8. What's deliberately NOT in Node 10

- **`gemini-3.1-pro-preview` model name** in 4 LLM-using agents — cross-agent audit (R2).
- **Gemini fanout latency cost-benefit** — separate decision, not Node 10 scope (R3).
- **`slide_metadata` removal** — chart-disable memo flagged this as a deliberate "keep dormant for chart re-enable" decision (R4).
- **M1 generic-noun-as-count edge case** — same shape as S3 but different keyword; can fold into a follow-up if it surfaces in a future smoke run.
- **M2 `"win"` percentage keyword, M4 `currency_no_cents` test, M5 `_fmt_date` Z-suffix** — defer.
- **Smoke S1/S2** (sql_writer parser) — Node 6.1 follow-up.
- **Smoke S5** (glossary entity over-capture) — Node 2 follow-up.
- **Phase 5 Design A / Column-level RBAC / V10-harness validation** — separate scopes.

---

End of Node 10 audit + decisions.
