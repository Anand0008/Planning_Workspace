# V10 Option C — Unified Entrypoint (Streamlit + Harness) Applied

**Date:** 2026-05-20
**Scope:** Single canonical-shape entrypoint (`harness_entrypoint.run_query_v10`) that both Streamlit (`app.py`) and the smoke harness call. Routes once through `agents.router.route()`, returns the same dict shape regardless of known vs derived path.
**Outcome:** 4 implementation tasks + tests. **261/261 tests pass** (247 prior + 14 new). Commit `7d23bec` on `master`, pushed to `Anand0008/v10-reports-bot`.

---

## What was wrong

`app.py:465` and `app.py:820` imported from `core.orchestrator.run_query` directly — the derived-only LangGraph pipeline. The router + IDRE API client lived only in `harness_entrypoint.run_query_v10`. So all 12 known-path endpoints were dead code at the UI layer — Streamlit users could never hit them.

## What changed

### `harness_entrypoint.py` (+~230 net)
- New helpers: `_coerce_rows`, `_render_known_markdown`, `_canonical_empty_state`, `_known_path_response`.
- `run_query_v10` signature extended: now accepts `session_id`, `conversation_history`, `clarification_attempted`, `user_identity` (the kwargs `app.py` was passing).
- Known branch: calls `IdreApiClient` → on success returns `_known_path_response(...)` shape; on exception falls back via `_run_derived(error=...)`.
- Derived branch: forwards the full orchestrator state dict (was previously repacking under `data`/`sql` keys); augments with `router_decision`; fallback prepends a "Router → Derived Fallback" trace entry.

### `app.py` (2-line change)
- Both `from core.orchestrator import run_query` swapped to `from harness_entrypoint import run_query_v10 as run_query`. No render-side changes needed.

### `_node6_pipeline_smoke.py`
- `_verdict()` updated to read new canonical keys (`router_decision`, `_idre_status_code`, `_idre_latency_ms`, `validated_sql`/`generated_sql`). Old `_v10_idre_status` / `_v10_router_decision` references removed.

### `tests/test_harness_entrypoint.py` (NEW — 14 tests)
- Signature pins: `run_query_v10` accepts all app.py kwargs.
- `_coerce_rows`: list-of-dicts / `{data: list}` / single-dict / garbage.
- `_known_path_response`: all canonical keys present; markdown table for multi-row; scalar shortcut for 1×1; trace shape (Router + IDRE API Client); router_decision block; empty SQL for known path; warn-on-non-2xx.
- `_canonical_empty_state`: safe defaults (chart_config=None, needs_clarification=False, etc.).
- Public-surface pin.

## Why this is the right shape

Option C (the one chosen) kept the `core.orchestrator` LangGraph focused on SQL while moving the shape contract into `harness_entrypoint`. Alternative paths considered:
- A — routing as a LangGraph node inside `core.orchestrator`: would mix HTTP calls with SQL pipeline (awkward).
- B — `app.py` unpacks two different shapes: leaks pipeline internals into UI code.
- D — new wrapper, leave `run_query_v10` alone: API sprawl + drift risk.

Option C wins on minimal app.py churn (2 import lines), shape contract in the right place, no LangGraph touch.

## What it enables

End-to-end UI parity — Streamlit users asking known-classified questions (e.g. "give me the dashboard overview") now reach the IDRE API. Asking derived-classified questions ("compare ip and nip win rates by region") still hits the LLM pipeline. Same response render code for both.

## Side-discoveries (NOT Option C work — flagged for IDRE team)

While testing the unified entrypoint against `https://staging.veratru.com` with cookie auth:

- **`/api/reports/outstanding-payments` returns HTTP 500 in ~14s.** Handler does full `prisma.case.findMany` over ~17K eligible cases before in-memory pagination. Needs DB-level `take`/`skip`.
- **`/api/reports/team-performance` returns HTTP 504 (Cloudflare timeout) in ~30s.** When no `startDate`/`endDate` query params, handler pulls every assigned case for every arbitrator role. Browser dashboard works because UI auto-applies "this quarter" defaults.

Both are server-side IDRE issues — the bot's auth, routing, and shape unification are all correct.

## Diff inventory

```
harness_entrypoint.py    (+~230 net)
app.py                   (2 import lines swapped)
_node6_pipeline_smoke.py (~10 lines updated for new canonical keys)
tests/test_harness_entrypoint.py  NEW (~225 LOC, 14 tests)
```

Test count: **247 → 261** (all green).

## Subsequent uncommitted work (in working tree at next session)

- `agents/idre_api_client.py` — default `IDRE_BASE_URL` flipped to `https://staging.veratru.com`; `_auto_session()` rewritten with 3-tier strategy (IDRE_SESSION_COOKIE env → dev auto-login → empty session).
- `harness_entrypoint.py` — `load_dotenv()` added at module top so smoke runner picks up `.env`.
- `_node6_pipeline_smoke.py` — minor updates.

See `[[project-option-c-unify-and-idre-staging]]` memory entry for the full IDRE staging story.

---

End of Option C applied report.
