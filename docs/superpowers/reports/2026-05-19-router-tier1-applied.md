# V10 Router — Tier 1 Fix Applied

**Date:** 2026-05-19
**Scope:** Node 1 of the V10 per-node deepdive
**Outcome:** Pattern C regression fixed; 10 new unit tests; zero existing-test regressions
**Repos touched:** `v10_reports_bot/` only (no `local/` source changes)

---

## What changed

### `agents/router.py`

Rewrote `_score()` and added `_is_count_intent()` + `_COUNT_INTENT_RE` constants. Reasoning string clarified to include the best non-matching signature for diagnostics.

### `harness_entrypoint.py`

Deleted the dead `rd.path == "clarify"` branch in `run_query_v10()`. Replaced with an explanatory comment pointing to where clarification is actually handled (inside the LangGraph's `clarification_agent_node` after derived routing).

### `tests/test_router.py` (new)

10 unit tests locking the new behavior:
- `_is_count_intent` positive + negative cases
- Pattern C regression (`how many cases are currently overdue?` → derived)
- Single-word trigger + count-intent demote (urgent, deadline variants)
- Multi-word triggers still hit known (`show me cases due today`)
- Multi-trigger match (two phrases firing → known)
- Backward compat for dashboard-stats, outstanding-payments
- No-trigger query routes to derived
- Word-boundary prevents substring false positives

---

## Why these changes

### Pattern C — single-trigger force-route to known

The old `_score`:

```python
matched = sum(1 for t in triggers if t in q)
base = matched / len(triggers) if triggers else 0.0
if matched >= 1:
    base = max(base, 0.85 + 0.05 * min(matched - 1, 3))
```

The `max(base, 0.85 + ...)` line meant **a single trigger phrase match floors the confidence at 0.85**, which is exactly the known-path threshold. This caused:

- Query: `"how many cases are currently overdue?"`
- Trigger `"overdue"` matches due-dates → score = 0.85 → routes to **known**
- IDRE due-dates endpoint returns a paginated list (50 cases), not a count
- Validator's canonical_sql expected 63,353; bot's reduced output was 50 → FAIL

Same hazard for `"halo"` (idre-payouts), `"summary"` (dashboard-stats), `"urgent"` (due-dates), `"medicare"` (cms-payments).

### Failure-mode asymmetry

The fix biases toward derived when in doubt, because:

- Wrong-routed to **known** → known returns list, runner reduces to wrong count, test fails (Pattern C)
- Wrong-routed to **derived** → bot generates SQL, executes correctly, test passes (just slower)

Routing conservatively never produces a wrong answer — only a slower one.

### New scoring rules

```python
n = len(matched_triggers)
if n >= 2:
    base = 0.85 + 0.05 * min(n - 2, 3) + 0.02 * matched_entities
else:
    has_multiword = " " in matched_triggers[0]
    base = (0.85 if has_multiword else 0.5) + 0.02 * matched_entities

if n == 1 and _is_count_intent(q):
    base = min(base, 0.4)
```

Translation:
- **Two trigger phrases firing → confident known** (≥ 0.85)
- **One multi-word trigger phrase → confident known** ("due today", "case balance", "outstanding payment")
- **One single-word trigger → derived** (unless multi-word peers join it)
- **Count-intent + single trigger → derived** (Pattern C guard)

Also word-boundary aware (`\bX\b`), unlike the prior raw substring match.

---

## Tests

```bash
cd <HOME>\Downloads\v10_reports_bot
py311 -m pytest tests/ -v
```

Result: 18/18 pass (10 new router + 8 existing tracing).

---

## What was deliberately deferred

### LLM fallback for the gray zone (spec §4 stage 2)

Original spec said: "if stage-1 confidence < 0.85, single Gemini call with the 12 signatures as function declarations to pick or refuse." Not built. Reason: stage-1 with the new scoring may already be sufficient — we won't know until Phase 2 (80 tests) shows the failure rate.

If Phase 2 routing failures are <5%, leave stage-2 unwired. If 10-20%, wire it. If >20%, redesign at Option F level.

### Per-endpoint `result_kind`

A few IDRE endpoints (dashboard-stats, due-dates/summary, case-analytics' keyMetrics) DO return scalar bundles. The current count-intent demote treats all known endpoints as list-returning, so "how many disputes" → derived even though dashboard-stats has `totalCases` baked in.

Cost of this: those count queries take an extra ~3-5s on the derived path. Benefit: zero risk of Pattern C regression. Acceptable for now.

If Phase 2 shows >10% of count queries that could have been known going to derived, add a `"result_kind": "scalar"` field per signature in `route_signatures.json` and skip count-intent demote for scalar-returning endpoints. ~15 min of work.

### Option F — auto-generated trigger phrases

The next architectural step for the router. See `docs/superpowers/plans/2026-future-router-option-f.md` (companion to this doc) for the design.

---

## Files modified

| File | Change |
|---|---|
| `v10_reports_bot/agents/router.py` | Rewrote `_score`; added `_is_count_intent` + `_COUNT_INTENT_RE`; clarified reasoning string |
| `v10_reports_bot/harness_entrypoint.py` | Deleted dead `clarify` branch; added explanatory comment |
| `v10_reports_bot/tests/test_router.py` | NEW — 10 unit tests |

## Suggested commit message

```
feat(router): tighten _score to fix Pattern C + add unit tests

- Single-trigger force-route to known removed (was: score floored to 0.85
  on any single match). Now: single word trigger caps at 0.5; multi-word
  caps at 0.85; multi-trigger needed for 0.85+.
- Word-boundary aware matching prevents substring false positives.
- Count-intent guard (_is_count_intent) demotes "how many X" queries
  with a single trigger to 0.4 (derived path).
- Diagnostic reasoning string now includes best signature + score.
- Deleted dead "clarify" branch in harness_entrypoint.

Fixes the DD_overdue_count Pattern C from Phase 1 baseline. 10 new
unit tests added (tests/test_router.py); 18/18 tests passing.

Refs: docs/superpowers/reports/2026-05-19-router-tier1-applied.md
```
