# Step 5 — config/route_signatures.json deleted

**Date:** 2026-05-20
**Files deleted:** 1 (114 lines of JSON)
**Test count:** 242 (unchanged)

## What was deleted

`config/route_signatures.json` — 12 trigger-phrase signatures with
priority-choice + regex parameter extractors. Only live-code consumer
was `agents/router.py:13` (deleted in Step 4).

## Signatures retired

- due-dates
- outstanding-payments
- case-balance
- unpaid-disputes
- idre-payouts
- dashboard-stats
- cms-payments
- case-analytics
- team-performance
- recent-activity
- auditing/daily-funds
- auditing/daily-transactions

If any of these reports needs derived-path SQL support, the relevant
business logic is in `knowledge/v10/business_logic.json` (Prisma source
+ JS post-processing + SQL equivalent per report). The sql_writer's
`get_idre_business_logic(report_name)` tool already exposes these.

## Remaining stale references (intentional)

`Grep` found references in 4 files; all are either frozen docs (per
session directive) or queued for rewrite:
- `README.md` — frozen
- `DEMO_GUIDE.md` — frozen
- `docs/v10-architecture.html` — frozen
- `_node6_pipeline_smoke.py` — rewritten in Step 7

## Verification

`py -3.11 -m pytest tests/ -q` → 242 passed.
