# V10 Persistent Logging — Applied

**Date:** 2026-05-21
**Spec:** `local/docs/superpowers/specs/2026-05-21-persistent-logging-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-21-persistent-logging.md`
**Final test count:** 251/251 passing.

## Commits shipped (bot repo)

1. `714a0fa` fix(sql_validator): allow UNION composition + WITH (CTE)  — A1+B1 cleanup from prior turn
2. `48ce616` chore(smoke-runner): strip known-path modes  — known-path-removal step 7 leftover
3. `15d4bf3` feat(state): surface tool_calls_log for audit + feedback capture  — Task 1
4. `104c5d1` feat(audit): capture full reproducibility context per run  — Task 2
5. `4c22c2e` feat(feedback): mirror AuditEvent's reproducibility field set  — Task 3

Plus 5 trace docs in `local/`: overview + 3 step docs + this applied summary.

## What the logs now capture (per run)

**`data/audit_log.jsonl`** — written on every prompt — gains 12 new fields:

- `now_anchor_iso`, `knowledge_git_sha`, `permitted_tables` (request-time context)
- `schema_context` (table block SQL Writer read)
- `platform_context` (rule text injected into `<rules>` XML)
- `retry_context` (previous-attempt-failed block across retries)
- `tool_calls_log` (cumulative across sql_writer attempts)
- `explain_plan`, `assumptions`, `agent_trace`, `conversation_history`, `query_result_head` (first 5 rows)

**`data/feedback_log.jsonl`** — written on Yes/No or Retry-with-Correction — gains 7 new fields (already had schema/agent_trace/assumptions/history/result/complexity):

- `now_anchor_iso`, `knowledge_git_sha`, `permitted_tables`
- `platform_context`, `retry_context`, `tool_calls_log`, `explain_plan`

Symmetric shape — same downstream tooling works against both files.

## What this enables

When a user reports an issue days later, the engineer can:
1. Find the audit/feedback entry by id / time / query substring.
2. Inspect every piece of context the pipeline saw + every decision it made — from a single JSON record — without re-running the live session.
3. Identify the failing decision point (validator reject, debugger classification, tool call args, rule mismatch) directly.

## Verification

- 251/251 unit tests passing (9 new pins: 2 sql_writer + 4 audit_writer + 3 feedback_store).
- Live smoke deferred — unit tests already exercise the field population paths (`test_audit_event_captures_full_reproducibility_context` covers the full happy path; `test_audit_event_safe_defaults_on_halted_state` covers the halt-early failure mode).

## Storage impact

Per-entry size grows ~1 KB → ~10-30 KB. Worst-case ~1 GB/year at 100 prompts/day fits 30 GB EBS. Rotation deferred (retrofittable).

## What's explicitly NOT done (per spec §3)

- No CLI viewer / replay tool (you'll grep / jq).
- No raw LLM-response capture per agent.
- No PII redaction.
- No file rotation.
- No backfill of existing audit entries.

## Rollback

`git revert 4c22c2e 104c5d1 15d4bf3` reverses the 3 logging commits. Additive — existing readers ignore unknown keys.
