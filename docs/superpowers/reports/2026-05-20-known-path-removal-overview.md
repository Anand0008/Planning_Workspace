# V10 Known-Path Removal — Trace Overview

**Date:** 2026-05-20
**Spec:** `local/docs/superpowers/specs/2026-05-20-known-path-removal-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-20-known-path-removal.md`
**Starting commit:** `3f6567f` (defensive `fix(response_formatter): skip empty SQL block` on top of `8512e82`)
**Test baseline:** 261/261 passing

Per session directive: project-root docs (`README.md`, `DEMO_GUIDE.md`,
`docs/v10-architecture.html`) stay frozen. This series of trace docs in
`local/docs/superpowers/reports/` is the authoritative changelog for
the known-path-removal refactor. Each step gets its own doc; this file
is the linked index.

## Step index

- Step 1 — characterization tests added:
  `2026-05-20-known-path-removal-step-1-tests-added.md`
- Step 2 — harness_entrypoint.py gutted:
  `2026-05-20-known-path-removal-step-2-harness-gut.md`
- Step 3 — test_harness_entrypoint.py trimmed:
  `2026-05-20-known-path-removal-step-3-tests-trim.md`
- Step 4 — agent files deleted (router, idre_api_client,
  parameter_extractor, response_normalizer) + test_router.py:
  `2026-05-20-known-path-removal-step-4-agent-deletes.md`
- Step 5 — config/route_signatures.json deleted:
  `2026-05-20-known-path-removal-step-5-config-delete.md`
- Step 6 — GraphState shape simplified:
  `2026-05-20-known-path-removal-step-6-state-shape.md`
- Step 7 — _node6_pipeline_smoke.py stripped of known modes:
  `2026-05-20-known-path-removal-step-7-smoke-runner.md`
- Step 8 — .env IDRE vars commented:
  `2026-05-20-known-path-removal-step-8-env-comments.md`
- Step 9 — IDRE_INTEGRATION_*.md repo-root files deleted:
  `2026-05-20-known-path-removal-step-9-doc-deletes.md`
- Applied: `2026-05-20-known-path-removal-applied.md`

## Pre-flight

Before the plan began, today's uncommitted formatting-chain work was
resolved:
- `agents/response_formatter.py` (3-line defensive `if sql:` guard
  around the `**SQL used:**` block) was committed as standalone
  `fix(response_formatter): skip empty SQL block` → commit `3f6567f`.
- `harness_entrypoint.py` and `tests/test_harness_entrypoint.py`
  reverted to HEAD state via `git checkout HEAD -- <file>` so the plan
  starts on a pristine baseline. Those files would have been fully
  overwritten in Tasks 2 + 3 regardless.

## Status

**Complete (2026-05-20).** Final summary:
`2026-05-20-known-path-removal-applied.md`.

All step trace docs are linked above. Each step lands its own commit
(except step 7 `_node6_pipeline_smoke.py` and step 8 `.env`, both
local-only files). Test suite finished at **242/242 passing** in the
bot repo. Net diff: 13 files changed, +138 / -1362 LOC.
