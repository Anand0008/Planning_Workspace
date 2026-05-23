# V10 Known-Path Removal — Design Spec

**Date:** 2026-05-20
**Status:** Approved (brainstorming complete, awaiting implementation plan)
**Working repo:** `<HOME>/Downloads/v10_reports_bot/`
**Starting commit:** HEAD `8512e82` (cookie auth + arch reference) + 1 uncommitted patch (today's known-path formatting chain plumb)
**Test baseline:** 270/270 passing
**Target test count after removal:** ~245 (drop ~25 known-only tests, add ~3 wrapper pins)

---

## 1. Motivation

V10 currently ships two execution paths:

1. **Known path** — Router classifies the prompt against 12 hand-tuned signatures in `config/route_signatures.json`. On match, `agents.idre_api_client.IdreApiClient` calls a Next.js IDRE report endpoint (`/api/reports/<name>`) and renders the result. Authentication is a browser-session cookie pasted into `.env` as `IDRE_SESSION_COOKIE`.
2. **Derived path** — 14-agent LangGraph pipeline composes SQL via Gemini + 7 MCP tools, validates it, executes against the staging RDS, post-processes rows, and renders.

Option C (commit `7d23bec`) merged the two paths behind a single entrypoint `harness_entrypoint.run_query_v10` so Streamlit + the harness see the same response shape regardless of which path fired.

Today's working-tree patch plumbed the known path through the same `post_processor → output_formatter → response_formatter` chain the derived path uses, so DISP-numbers, currency, dates, narrative + suggestions render identically on both.

**Requirement change (2026-05-20):** scrap the known path entirely. Keep only the derived (14-agent LangGraph) path.

Rationale (per user direction, this session): the derived path is the strategic answer. Two staging-IDRE endpoints already surface backend bugs (`outstanding-payments` HTTP 500 on in-memory pagination, `team-performance` HTTP 504 on no-date-default), and any future shape change on the IDRE Next.js routes drifts the bot. A SELECT-pipeline against the database is the load-bearing surface; the API-shim layer is overhead.

---

## 2. Goals

- Delete every code path, config, test, and runtime artifact that exists solely to support the known path.
- Preserve the OTEL `v10.query` root span (per `[[feedback-observability]]` — 100% micro-level traceability remains).
- Preserve Streamlit's import surface (`from harness_entrypoint import run_query_v10 as run_query`) so `app.py` is unchanged.
- Preserve `tools/idre_tools.py` and `tests/test_idre_tools.py` — those are the 7 Gemini MCP tools used by `sql_writer` in the **derived** path. Name is misleading; they stay.
- Trace every step in `local/docs/superpowers/reports/` so a future operator can retrace.

## 3. Non-goals

- Edit `README.md`, `DEMO_GUIDE.md`, or `docs/v10-architecture.html`. These three docs become factually wrong about the bot's shape and stay frozen until a separate doc-refresh pass.
- Replace the deleted `IDRE_INTEGRATION_API.md` + `IDRE_INTEGRATION_REQUIREMENTS.md` with a new doc. They go to /dev/null; no successor.
- Refactor or improve any of the 14 derived agents. The deepdive landed in commits `f51bc74` / `b8611f0`; this spec preserves that state.
- Touch the cdk_deploy/ folder. It already had findings in `2026-05-20-v10-cdk-deploy-assessment.md`; this spec doesn't address them.
- Make any commit without user review. The user reviews diffs before approving commits (per `[[feedback-dev-workflow-preferences]]`).

---

## 4. Final architecture

```
Streamlit UI / smoke runner
        │
        ▼
app.py
        │   from harness_entrypoint import run_query_v10 as run_query
        ▼
harness_entrypoint.run_query_v10          ~80 LOC wrapper
        │   - load_dotenv (module import-time)
        │   - OTEL "v10.query" root span
        │   - now_anchor normalization
        │   - kwargs forwarding
        ▼
core.orchestrator.run_query                14-agent LangGraph, unchanged
        │
        ▼
GraphState dict (canonical derived shape)
```

One execution path. No routing decision. State carries no `router_decision`, `idre_api_response`, or IDRE-anything.

The 14 derived agents and the LangGraph wiring in `core/orchestrator.py` are unchanged beyond removing 2 dead `initial_state` keys.

---

## 5. Removal inventory

### 5.1 Files to delete entirely

| File | Reason |
|---|---|
| `agents/router.py` | The known/derived classifier — no decision to make |
| `agents/idre_api_client.py` | IDRE HTTP client + cookie auth + `_auto_session` 3-tier strategy |
| `agents/parameter_extractor.py` | NL date → IDRE query-param resolver; only consumer is `router.py` |
| `agents/response_normalizer.py` | IDRE response shape normalizer; was unused after today's harness changes |
| `config/route_signatures.json` | 12 known-path classifier signatures |
| `tests/test_router.py` | 10 router unit tests |
| `IDRE_INTEGRATION_API.md` | Repo-root IDRE doc — obsolete |
| `IDRE_INTEGRATION_REQUIREMENTS.md` | Repo-root IDRE handoff doc — obsolete |

### 5.2 Files to gut

#### `harness_entrypoint.py` (~380 LOC → ~80 LOC)

**Remove:**
- `_coerce_rows`, `_extract_idre_meta`, `_format_idre_meta`, `_run_known_post_pipeline`, `_known_path_response`, `_canonical_empty_state` (only consumer was `_known_path_response`)
- `_render_known_markdown` (already removed in today's patch but listed for clarity)
- All `if rd.path == "known":` branch logic inside `run_query_v10`
- The `rd = route(prompt)` call and the `rd`-attribute span writes (`router.report`, `router.confidence`, `query.path`)
- `from agents.router import route` import (router file is gone)
- `from agents.idre_api_client import IdreApiClient` import
- `from agents.response_normalizer import normalize` import

**Reshape `_run_derived`:**

Before:
```python
def _run_derived(prompt, rd, user_role, error=None,
                 now_anchor=None, feedback_correction_context=None,
                 is_feedback_retry=False, session_id="harness",
                 conversation_history=None, clarification_attempted=False,
                 user_identity="") -> dict:
```

After:
```python
def _run_derived(prompt, user_role,
                 now_anchor=None, feedback_correction_context=None,
                 is_feedback_retry=False, session_id="harness",
                 conversation_history=None, clarification_attempted=False,
                 user_identity="") -> dict:
```

Drops `rd` (no router decision) and `error` (no known→derived fallback). Inside the body, also drop: the `state["router_decision"] = {...}` augmentation, the `if error:` block that prepends the fallback trace entry and sets `state["fallback_reason"]`. Keep: the `v10.derived.orchestrator` child span and the `derived.row_count` + `derived.has_sql` span attrs (useful child-span telemetry — child of `v10.query`).

**Keep:**
- Module-top `load_dotenv(HERE / ".env")`
- `run_query_v10(prompt, *, now_anchor, user_role, feedback_correction_context, is_feedback_retry, session_id, conversation_history, clarification_attempted, user_identity)` signature
- `v10.query` OTEL root span
- Two span attributes set at root: `query.prompt` (redacted, ≤500 chars) + `query.user_role`
- `now_anchor` normalization (delegated to orchestrator today; verify and keep where appropriate)
- Single call: `core.orchestrator.run_query(...)` forwarding every kwarg, return its result dict unmodified
- `run(prompt, user_role)` back-compat alias
- `__main__` block — single-prompt smoke run

**Net:** the function reduces to: open root span → call orchestrator → return.

#### `state/context.py` GraphState

**Remove these TypedDict fields:**
- `router_decision: Dict[str, Any]`
- `idre_api_response: Dict[str, Any]`

**Keep `was_capped: bool`** — V10 spec §6.3 requirement on the executor. Independent of known path.

#### `core/orchestrator.py`

**Remove these keys from `initial_state` in `run_query()`:**
- `"router_decision": {}`
- `"idre_api_response": {}`

No other change.

#### `_node6_pipeline_smoke.py`

**Remove:**
- `KNOWN_PATH_PROMPTS` constant (12 prompts)
- `REGRESSION_PROMPTS` constant (14 prompts mixing known + derived)
- `--known`, `--full`, `--regression` modes
- `run_full()`, `run_regression()` functions
- Inside `_verdict()`: the `path == "known"` and `fallback_reason` branches

**Keep:**
- `DERIVED_PATH_PROMPTS` constant (15 prompts)
- `BATCH_PROMPTS` constant (4 prompts)
- `--derived`, `--batch` modes, single-prompt mode, default-prompt mode
- `run_one`, `run_batch`, `_verdict` (simplified)

The file remains untracked (per the `_*.py` ad-hoc-script convention).

#### `.env`

**Action:** comment out the two IDRE env vars, don't delete them.

Before:
```
IDRE_BASE_URL=https://staging.veratru.com
IDRE_SESSION_COOKIE=<value>
```
After:
```
# Known path removed 2026-05-20 — these vars are no longer read.
# Kept here as archival reference. If a future change re-introduces
# the IDRE HTTP client, restore by uncommenting + refreshing the cookie.
# IDRE_BASE_URL=https://staging.veratru.com
# IDRE_SESSION_COOKIE=<value>
```

#### `tests/test_harness_entrypoint.py`

**Remove these tests (~19 of 23):**
- `test_coerce_rows_*` (5 tests)
- `test_extract_idre_meta_*` (2 tests)
- `test_format_idre_meta_*` (4 tests)
- `test_known_path_response_*` (7 tests)
- `test_canonical_empty_state_safe_defaults` (1 test — helper is gone)

**Keep:**
- `test_run_query_v10_signature_accepts_app_kwargs`
- `test_public_surface_preserved` (revise to the new surface: `run_query_v10`, `run`, `_run_derived` — the underscore helpers are gone)

**Add (~3 new tests):**
- `test_run_query_v10_forwards_all_kwargs_to_orchestrator` — monkey-patch `core.orchestrator.run_query` with a recorder; assert every passed kwarg shows up
- `test_run_query_v10_returns_orchestrator_state_unchanged` — monkey-patched orchestrator returns a sentinel dict; assert it comes back identity-equal
- `test_run_query_v10_opens_v10_query_otel_span` — monkey-patch the tracer to record span names; assert `v10.query` is emitted

### 5.3 Files NOT touched

- `tools/idre_tools.py` + `tests/test_idre_tools.py` — Gemini MCP tools used by `sql_writer` in the derived path. Misleading name; functionally derived-side infrastructure.
- All 14 derived-path agent files (`agents/{context_loader, feedback_injector, ambiguity_scorer, clarification_agent, schema_mapper, platform_context_agent, schema_verifier, sql_writer, sql_validator, executor, debugger_agent, post_processor, output_formatter, response_formatter}.py`)
- `agents/__init__.py`
- `config/access_control.json`, `config/business_glossary.json`, `config/business_rules.json`, `config/settings.py`
- `knowledge/v10/*.json`, `knowledge/data/*.json`
- `core/__init__.py`
- `db/connector.py`, `db/__init__.py`
- `state/__init__.py`
- `utils/*.py` (all 11 utility modules)
- `tracing.py` (the `v10.known.api_call` span call site lives inside `harness_entrypoint.py` which is gutted; `tracing.py` itself has no known-path code)
- `app.py` (the existing `from harness_entrypoint import run_query_v10 as run_query` import remains correct)
- All other test files (12 of 13)
- `cdk_deploy/`
- `data/`, `knowledge/`, all JSON data
- `analyze_db.py`, `audit_report_comparison.py`, `e2e_test.py`, `generate_doc.py`, `_verify_pw_search.py`
- `README.md`, `DEMO_GUIDE.md`, `docs/v10-architecture.html`, all top-level `.docx` review files

---

## 6. Error handling

Net subtraction. Specifically:

- The known→derived fallback trace entry (`"agent": "Router → Derived Fallback"`) disappears. Nothing to fall back from.
- The `try/except` around `IdreApiClient().call(...)` in `run_query_v10` disappears with the known branch.
- Orchestrator's existing error handling (`_max_retry_error`, `_route_after_context_loader` halt route, `_route_after_clarification` halt route, `_route_after_validator` / `_route_after_executor` / `_route_after_debugger` routing) is **untouched** — all derived-path concerns.

No new failure modes introduced.

---

## 7. Test reshape summary

| Before | After | Δ |
|---|---|---|
| 270 passing | ~245 passing | -25 |

Breakdown:
- `tests/test_router.py` — delete entire file (–10)
- `tests/test_harness_entrypoint.py` — strip ~19, add 3 (–16)
- All other 12 test files — unchanged

After the change, the suite still covers every derived-path agent + the harness wrapper. The router-removal eliminates dead-code coverage; the harness changes preserve the wrapper contract pin.

---

## 8. Documentation trail (per user direction this session)

**Constraint:** existing project-root docs (`README.md`, `DEMO_GUIDE.md`, `docs/v10-architecture.html`, `IDRE_INTEGRATION_*.md` while they still exist before deletion) **are not edited as part of this change**.

**Replacement:** trace docs in `local/docs/superpowers/reports/`. One per implementation step + one overview.

Planned files:
- `local/docs/superpowers/reports/2026-05-20-known-path-removal-overview.md` — master tracking doc; links every step report below.
- `2026-05-20-known-path-removal-step-1-tests-rewrite.md` — write the new harness wrapper tests first (TDD).
- `2026-05-20-known-path-removal-step-2-harness-gut.md` — strip `harness_entrypoint.py` to the ~80-line wrapper.
- `2026-05-20-known-path-removal-step-3-agent-deletes.md` — delete `router.py`, `idre_api_client.py`, `parameter_extractor.py`, `response_normalizer.py`.
- `2026-05-20-known-path-removal-step-4-state-shape.md` — drop the 2 GraphState fields + 2 initial_state keys.
- `2026-05-20-known-path-removal-step-5-config-test-doc-deletes.md` — delete `route_signatures.json`, `test_router.py`, `IDRE_INTEGRATION_*.md`.
- `2026-05-20-known-path-removal-step-6-smoke-runner.md` — strip known modes from `_node6_pipeline_smoke.py`.
- `2026-05-20-known-path-removal-step-7-env-comments.md` — comment `IDRE_*` lines in `.env`.
- `2026-05-20-known-path-removal-applied.md` — final summary, test count, diff inventory, commit hash.

A future doc-refresh pass uses these trace files to update README / DEMO_GUIDE / architecture-HTML.

---

## 9. Implementation order (preview — full sequencing comes from writing-plans)

1. **Characterization tests:** write the 3 new harness wrapper tests (kwarg forwarding, state passthrough, OTEL `v10.query` span emission). These are *characterization* tests — they pin the surviving behavior of `run_query_v10`'s derived branch and should pass against today's harness too (the derived branch already does all three). They stay green throughout the change.
2. Gut `harness_entrypoint.py` to the ~80-line wrapper. Run tests — the 3 new wrapper tests + the 2 kept old ones (signature pin, public-surface pin) pass; the ~19 known-only tests fail (they reference symbols that no longer exist).
3. Delete the ~19 known-only tests from `tests/test_harness_entrypoint.py`. Suite passes.
4. Delete `tests/test_router.py`.
5. Delete `agents/router.py`, `agents/idre_api_client.py`, `agents/parameter_extractor.py`, `agents/response_normalizer.py`.
6. Delete `config/route_signatures.json`.
7. Drop `router_decision` + `idre_api_response` from `state/context.py` GraphState.
8. Drop `router_decision` + `idre_api_response` keys from `core/orchestrator.py` initial_state.
9. Strip known modes from `_node6_pipeline_smoke.py`.
10. Comment out IDRE env vars in `.env`.
11. Delete `IDRE_INTEGRATION_API.md` + `IDRE_INTEGRATION_REQUIREMENTS.md`.
12. Run full suite — expect ~245 passing.
13. Write `2026-05-20-known-path-removal-applied.md` summary.

Each step ends with `py -3.11 -m pytest tests/ -q` passing. No step pushes to remote.

---

## 10. Migration / rollback

**Rollback path:** `git reset --hard 8512e82` returns to the pre-removal state. Today's uncommitted formatting-chain patch is in `main_backup` if needed (though the patch added known-path-only code which is being removed anyway).

**Backups for reference:**
- `<HOME>/Downloads/main_backup` — post-Option-C, pre-cookie-auth, 444 files
- `<HOME>/Downloads/v10_reports_bot_backup` — pre-Option-C, 488 files (includes pytest cache)

Both predate this change. Either can fully restore the known-path code if requirements flip back.

---

## 11. Open questions

None. All clarifications resolved during brainstorming:
- Starting point: HEAD (resolved Q1)
- Entrypoint shape: harness_entrypoint stays as ~80-line wrapper (resolved Q2)
- Deletion inventory: per §5 (resolved Q3)
- Doc strategy: trace docs in `local/docs/superpowers/reports/`, don't edit project-root docs (resolved Q3 follow-up)

---

## 12. Memory entries to update after applied

- New: `project-known-path-removal` — captures scope + final architecture + which agents/files survived
- Update `project-option-c-unify-and-idre-staging` — append a "**SUPERSEDED 2026-05-20**" note pointing at this spec
- Update `project-idre-reports-bot` — reflect derived-only stance

---

End of design spec.
