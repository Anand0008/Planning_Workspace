# V10 Known-Path Removal — Applied

**Date:** 2026-05-20
**Spec:** `local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-20-known-path-removal.md`
**Starting commit (pre-everything):** `8512e82`
**Final commit:** `f59afc7`
**Test count:** 261 (start) → 242 (end). 242/242 passing.

## What shipped

Eight commits in the bot repo between `8512e82` and `f59afc7`:

| # | Commit | Subject |
|---|---|---|
| 1 | `3f6567f` | fix(response_formatter): skip empty SQL block |
| 2 | `d18f695` | test(known-path-removal): pin run_query_v10 wrapper invariants |
| 3 | `e8ed8f4` | feat(harness)!: gut known path — single derived-only wrapper |
| 4 | `d134824` | test(known-path-removal): trim test_harness_entrypoint.py to wrapper |
| 5 | `5847868` | chore(known-path-removal): delete router + IDRE client + 2 helpers |
| 6 | `dac0323` | chore(known-path-removal): delete config/route_signatures.json |
| 7 | `268e34d` | refactor(state)!: drop router_decision + idre_api_response from GraphState |
| 8 | `f59afc7` | docs(known-path-removal): delete obsolete IDRE_INTEGRATION_*.md |

Plus a parallel series of trace docs in `local/` repo (overview + 9 step
docs + this applied summary).

Tasks 7 + 8 — `_node6_pipeline_smoke.py` + `.env` — were local-only
edits with no commit (untracked / gitignored files).

## Diff totals

```
 13 files changed, 138 insertions(+), 1362 deletions(-)
```

Net: **-1,224 LOC** across the bot repo.

## Final architecture

```
Streamlit / smoke runner
        │
        ▼
app.py
        │   from harness_entrypoint import run_query_v10 as run_query
        ▼
harness_entrypoint.run_query_v10          156 LOC wrapper
        │   - load_dotenv (module top)
        │   - OTEL v10.query root span
        │   - kwargs forwarding
        ▼
harness_entrypoint._run_derived           thin OTEL child-span wrapper
        │   - v10.derived.orchestrator span
        │   - derived.row_count + derived.has_sql attrs
        ▼
core.orchestrator.run_query               14-agent LangGraph, unchanged
        │
        ▼
GraphState dict (no router_decision, no idre_api_response)
```

## Files deleted (8)

- `agents/router.py`
- `agents/idre_api_client.py`
- `agents/parameter_extractor.py`
- `agents/response_normalizer.py`
- `config/route_signatures.json`
- `tests/test_router.py`
- `IDRE_INTEGRATION_API.md`
- `IDRE_INTEGRATION_REQUIREMENTS.md`

## Files gutted

- `harness_entrypoint.py`: 389 → 156 LOC
- `tests/test_harness_entrypoint.py`: 14 + 3 added = 17 then trimmed to 5 tests
- `state/context.py`: -2 GraphState fields + docstring update
- `core/orchestrator.py`: -2 initial_state keys

## Files local-only (no commit)

- `_node6_pipeline_smoke.py`: stripped `--known`/`--full`/`--regression` modes (untracked)
- `.env`: `IDRE_BASE_URL` + `IDRE_SESSION_COOKIE` commented out (gitignored)

## Project-root docs intentionally untouched (frozen)

Per session directive:
- `README.md`
- `DEMO_GUIDE.md`
- `docs/v10-architecture.html`

These now misdescribe the bot's shape (they reference the known path).
A future doc-refresh pass will sync them. Until then, the trace docs
in `local/docs/superpowers/reports/2026-05-20-known-path-removal-*.md`
are the authoritative changelog.

## Side-effects to flag

1. **App.py knows only derived now.** Any user prompt that previously
   would have hit a known endpoint now goes through the full LLM
   pipeline. Latency: 5-15s per query instead of <1s for cached known
   endpoints.

2. **Two staging IDRE backend issues become moot.** The
   `outstanding-payments` HTTP 500 (in-memory pagination) and
   `team-performance` HTTP 504 (no-date-default) flagged in
   `[[project-option-c-unify-and-idre-staging]]` no longer affect the
   bot — derived path generates SQL against staging RDS directly.

3. **OTEL trace shape simplified.** Pre-removal: `v10.query`
   → `v10.known.api_call` OR `v10.derived.orchestrator`. Post-removal:
   `v10.query` → `v10.derived.orchestrator`. Existing Jaeger dashboards
   filtering on `v10.known.*` will show no data.

4. **Cookie-auth dead-letter.** `IDRE_SESSION_COOKIE` env var is no
   longer read. The cookie remains valid against
   `staging.veratru.com` until its server-side expiry, but the bot
   makes no requests with it.

## Test count breakdown (261 → 242)

| Source | Δ |
|---|---|
| `tests/test_router.py` | -10 (file deleted) |
| `tests/test_harness_entrypoint.py` | 14 → 5 = -9 |
| All other tests | unchanged |
| **Net** | **-19** |

(Total 270 was a transient peak during today's pre-flight session; the
261 figure is the post-Option-C, pre-known-path-removal baseline that
matters for this refactor.)

## Memory entries to update

- New: `project-known-path-removal` — this change
- Updated: `project-option-c-unify-and-idre-staging` — marked SUPERSEDED
- (No update needed to `project-idre-reports-bot` — it already describes
  derived-path-first; the removal makes that exclusive)

## Rollback

`git reset --hard 8512e82` returns the bot repo to pre-removal HEAD.
The two filesystem backups (`main_backup`, `v10_reports_bot_backup`)
predate the removal and remain available.

## Outstanding

Live integration smoke not run as part of plan execution. Recommended
next step before declaring the refactor "done in prod sense": run
`py -3.11 _node6_pipeline_smoke.py --batch` against staging RDS +
Gemini to confirm the 4-prompt batch returns rows. Unit tests
(242/242) confirm the wrapper contract; a live run confirms the
LangGraph still works end-to-end after the GraphState shape changes.
