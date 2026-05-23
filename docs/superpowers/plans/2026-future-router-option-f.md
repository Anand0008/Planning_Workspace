# Router Option F — Auto-Generated Trigger Phrases (Future Plan)

**Status:** PENDING — execute after Phase 2 (80-test) baseline reveals routing failure rate
**Companion:** `docs/superpowers/reports/2026-05-19-router-tier1-applied.md` (the Tier 1 fix that ships now)
**Trigger condition:** Phase 2 baseline shows ≥5% of derived-DOM/derived-query tests fail due to router-level misrouting (not bot SQL bugs, not IDRE render limits)

---

## Why this plan exists

Tier 1 fixed Pattern C and hardened the trigger-phrase scorer. But the trigger-phrase **lists** in `config/route_signatures.json` are still hand-maintained, with ~8 phrases per endpoint. Real users say things in more ways than 8 phrases can cover:

- "show me late filings" should match due-dates (no current trigger)
- "billing breakdown for the quarter" should match case-balance (no current trigger)
- "who's winning arbitrations lately" should match team-performance or case-analytics
- "what came in today on ACH" should match auditing/daily-funds

These are the queries that Tier 1 will route to derived (safe but slow). Option F brings them to known.

**Approach:** generate trigger phrases at build time via the existing knowledge pipeline (`scripts/build_knowledge/`), so runtime routing stays deterministic regex (sub-10ms) but coverage scales with LLM intelligence.

---

## Architectural fit

The existing `build_knowledge/` pipeline already runs Gemini at build time to convert IDRE route handlers into `business_logic.json` entries (Prisma + JS + SQL). Adding trigger-phrase generation is a slot-in step:

```
scripts/build_knowledge/
├── 01_sync_staging.py
├── 02_extract_reference_cards.py        ← already runs Gemini per endpoint
├── 03_extract_schema.py
├── 04_extract_enums.py
├── 05_extract_business_logic.py         ← already runs Gemini per endpoint
├── 06_validate_pipeline.py
├── 07_generate_trigger_phrases.py       ← NEW (this plan)
└── run_all.py
```

`07_generate_trigger_phrases.py` produces an updated `config/route_signatures.json` with expanded `trigger_phrases` and (new) `result_kind` per endpoint. Atomic-swap discipline (write to `v10_pending/`, validate, rename) matches the existing pipeline pattern.

---

## Detailed plan

### Task 1: Schema extension for `route_signatures.json`

Add two optional fields per signature:

```json
{
  "id": "due-dates",
  "trigger_phrases": [
    "due date", "overdue", "deadline", "past due", "approaching", "urgent",
    "due today", "due this week",
    // NEW (LLM-generated, 12-20 per endpoint):
    "late filing", "filings past due", "expiring soon", "missing the deadline",
    "running out of time", "imminent cases", "needs attention soon", "..."
  ],
  "required_entities": ["case"],
  "parameter_extractors": [...],
  "idre_endpoint": "/api/reports/due-dates",
  "method": "GET",
  "result_kind": "list"              // NEW — values: "list" | "scalar" | "mixed"
}
```

`result_kind` enables an enhancement to `_score()` in `agents/router.py`:

```python
if n == 1 and _is_count_intent(q):
    # Only demote if the endpoint returns a list (count query won't be satisfied)
    if sig.get("result_kind", "list") == "list":
        base = min(base, 0.4)
```

This recovers known-path routing for count queries that map to scalar-returning endpoints (dashboard-stats, due-dates/summary, case-analytics' keyMetrics block).

### Task 2: Write `scripts/build_knowledge/07_generate_trigger_phrases.py`

For each IDRE endpoint discovered by `02_extract_reference_cards.py`:

1. Read the existing `business_logic.json[id].notes` + `report_reference_cards.json[id]` description
2. Determine `result_kind`:
   - Inspect the route's response shape (look for `cases:[...]`, `rows:[...]`, `payments:[...]` → "list"; flat keyed object → "scalar"; both → "mixed")
3. Call Gemini once per endpoint with this prompt structure:
   ```
   IDRE endpoint: /api/reports/<id>
   Returns: <result_kind summary>
   Purpose: <one-sentence purpose from business_logic.json>
   Existing trigger phrases: [<current list>]

   Generate 12-20 additional natural-language trigger phrases users
   would say to request this report. Include:
   - Common synonyms ("late" for "overdue", "tardy" for "approaching")
   - Domain-specific phrases ("billing breakdown", "fund position")
   - Time variants ("today's X", "this week's X", "recent X")
   - Verb variants ("show me X", "give me X", "list X", "fetch X")
   
   Exclude:
   - Phrases that are too generic ("status", "report" alone)
   - Phrases that would match multiple endpoints ambiguously
   - Phrases that don't match a known IDRE workflow

   Return: JSON array of strings, no other text.
   ```
4. Merge generated phrases with existing manual phrases (dedupe, lowercase)
5. Write updated `route_signatures.json` to `v10_pending/`
6. Run `python run_all.py --validate-routing` (next task) before atomic-swap

### Task 3: Routing validation in `06_validate_pipeline.py`

Add a routing-validation step:

1. Load a 50-prompt validation set (sourced from Phase 1 + Phase 2 baseline test prompts)
2. For each prompt, run `from agents.router import route; rd = route(prompt)`
3. Compare against expected routing labels (`known/<endpoint>` or `derived`)
4. Fail the pipeline if accuracy < 95% (configurable)

Validation set lives in `scripts/build_knowledge/routing_validation_set.jsonl`:

```jsonl
{"prompt": "how many cases are overdue?", "expected_path": "derived"}
{"prompt": "show me cases due today", "expected_path": "known", "expected_report": "due-dates"}
{"prompt": "late filings this week", "expected_path": "known", "expected_report": "due-dates"}
{"prompt": "billing breakdown for the quarter", "expected_path": "known", "expected_report": "case-balance"}
... (50 entries)
```

This catches regressions where LLM-generated phrases over-shadow each other (e.g., "summary" matching both dashboard-stats and case-analytics).

### Task 4: Update router scoring to use `result_kind`

In `agents/router.py:_score()`, change the count-intent demote block:

```python
# OLD (Tier 1)
if n == 1 and _is_count_intent(q):
    base = min(base, 0.4)

# NEW (Option F)
if n == 1 and _is_count_intent(q):
    # Only demote if the endpoint returns a list — scalar endpoints
    # (dashboard-stats, due-dates/summary, etc.) satisfy count queries.
    if sig.get("result_kind", "list") == "list":
        base = min(base, 0.4)
```

Add tests in `tests/test_router.py` for the new behavior:
- "how many disputes total?" with `dashboard-stats.result_kind="scalar"` → known
- "how many cases are overdue?" with `due-dates.result_kind="list"` → derived

### Task 5: Re-run full Phase 2 baseline + Phase 1 to confirm no regressions

```bash
# From local/
py311 -m pytest testing/v10_harness/tests/test_baseline_derived_dom.py -v
py311 -m pytest testing/v10_harness/tests/test_baseline_known.py -v
py311 -m pytest testing/v10_harness/tests/test_baseline_derived_ui.py -v
```

Target: same or better pass rate vs. Tier 1 baseline.

### Task 6: Tag + document

```bash
git tag router-option-f-applied
git push origin main --tags
```

Write `docs/superpowers/reports/<DATE>-router-option-f-applied.md` documenting actual Phase 2 numbers before/after.

---

## Estimated effort

| Task | Time |
|---|---|
| 1. Schema extension | 15 min |
| 2. `07_generate_trigger_phrases.py` | 45 min |
| 3. Routing validation in `06_validate_pipeline.py` | 30 min |
| 4. `_score` update for `result_kind` | 10 min |
| 5. Full baseline re-run + iterate | 1-2 hours |
| 6. Docs + tag | 15 min |
| **Total** | **3-4 hours** |

LLM cost: ~12 endpoints × 1 Gemini call × ~$0.001 = ~$0.012 per pipeline run. Negligible.

---

## Decision criteria — when to execute

Execute this plan when ONE of these is true:

- ✅ Phase 2 (80-test) baseline ships and shows ≥5% router-level miscall rate
- ✅ Real-user traffic shows queries failing because of phrase-list gaps (not bot bugs)
- ✅ IDRE adds new endpoints that need phrase coverage (adds work for hand-maintained lists)
- ✅ The team wants to commit to adding 50+ more endpoints (scale problem becomes real)

Do NOT execute if:

- ❌ Phase 2 routing accuracy is ≥95% with Tier 1 alone
- ❌ The team is debating Option C (pure LLM router) — different architecture, different work
- ❌ Time-to-Phase-3-baseline matters more than synonym coverage

---

## Open questions to resolve before execution

1. **Should `07_generate_trigger_phrases.py` be idempotent?** (Re-running shouldn't shuffle the JSON order, otherwise diffs become noisy.) Recommendation: yes, sort phrases alphabetically within each signature.

2. **What happens to hand-curated phrases when LLM disagrees?** Recommendation: hand-curated phrases always win on conflict; LLM-generated additions are append-only.

3. **Validation set size — 50 prompts enough?** Recommendation: yes for Phase 2; bump to 200 once real-user traffic exists.

4. **Should we expose `result_kind` to the LLM prompt for trigger generation?** (Help it produce list-vs-count phrasings appropriately.) Recommendation: yes.

---

## Related work

- **Tier 1 (already shipped):** `docs/superpowers/reports/2026-05-19-router-tier1-applied.md`
- **Original architecture review (Q5):** `docs/superpowers/reports/2026-05-19-handoff-architecture-review.md` section 5
- **Knowledge pipeline:** `scripts/build_knowledge/` (this plan extends it)
- **Phase 2 plan:** TBD — derived-DOM Phase 1 already shipped; Phase 2 expansion is a separate spec
