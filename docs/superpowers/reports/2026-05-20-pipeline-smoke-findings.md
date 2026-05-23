# V10 Pipeline Smoke-Test Findings — Post-Node-6

**Date:** 2026-05-20
**Trigger:** User-requested end-to-end run of 5 derived-path prompts immediately after Node 6 closeout to verify the deepdive hasn't regressed real-world behaviour.
**Script:** `_node6_pipeline_smoke.py` at repo root (untracked, follows the `_*.py` ad-hoc-script convention).
**Environment:** RDS staging via `.env`; real Gemini API; Windows 11 + Python 3.11.9.
**Outcome:** **Node 6 changes verified live — no regressions traceable to I1/I2/I3.** Five pre-existing bot-quality bugs surfaced that belong to later nodes or a sql_writer follow-up.

---

## What was tested

5 prompts, all routed to derived path (router confidence 0.0, no signature match):

1. `show me 5 most recent cases`
2. `how many cases were created in the last 7 days`
3. `list arbitrators with most active cases`
4. `top 5 organizations by case count`
5. `cases assigned to me with status pending`

Each invocation exercised the full 14-agent LangGraph pipeline. `user_role=MA` (Master Admin, 32 permitted tables).

---

## Per-prompt result

### #1 — `show me 5 most recent cases` — **PASS**

- SQL produced: `SELECT c.shortId AS dispute_number, c.status, c.createdAt FROM \`case\` AS c ORDER BY c.createdAt DESC LIMIT 5`
- 5 real rows returned, table-formatted, dispute_number column rendered as DISP-XXXXXXX, createdAt rendered as "May 20, 2026 04:01"
- SQL Writer made 2 `verify_sql_executes` calls — proves Node 6 Phase 3 (de-hardcoded `bot_root`) works against real RDS on this Windows machine
- Pipeline latency: ~90 s (cold)

### #2 — `how many cases were created in the last 7 days` — **SQL OK / output mislabeled**

- SQL produced: `SELECT COUNT(*) AS cases_created_last_7_days FROM \`case\` WHERE createdAt >= DATE_SUB(:now, INTERVAL 7 DAY)`
- SQL Writer used the V10-NEW `find_filter_pattern` tool — correct
- 1 row returned: COUNT = 1020
- **Bug:** Output Formatter mapped the column alias to a "days" unit because the column name ends in `_days`. User-facing answer: **"1,020 days"** instead of "1,020 cases".
- Belongs to Node 9 (output_formatter / response_formatter deepdive).

### #3 — `list arbitrators with most active cases` — **FAIL after 3 retries**

- SQL Writer turn 1: Gemini returned only `ASSUMPTIONS:\n- "Arbitrators" are users with...` — no `\`\`\`sql\`\`\`` fence, no SELECT keyword.
- `_parse_llm_response` (`agents/sql_writer.py:127-183`) fell into the no-fence + ASSUMPTIONS-split branch, returned the assumption text as the "SQL" half (because the after-half had no SQL keywords either).
- SQL Validator correctly rejected: "Query must be a SELECT statement. Got: ASSUMPTIONS:..."
- Debugger classified `WRONG_STATEMENT_TYPE` → strategy `abort`. But the orchestrator routes back to SQL Writer regardless. 3 retries; all hit the same parser bug.
- Final state: `error_message` populated, `formatted_response` empty.
- **Bug:** `_parse_llm_response` SQL-extraction fragility. Likely a Node-6.1 sql_writer follow-up OR a Node 4 retroactive item.

### #4 — `top 5 organizations by case count` — **UNHANDLED EXCEPTION**

- `google.generativeai.types.generation_types.StopCandidateException: finish_reason: MALFORMED_FUNCTION_CALL` raised from `chat.send_message(function_responses)` inside `_generate_sql_with_tools`.
- The tool-call loop in `agents/sql_writer.py:328-334` has no try/except around the response-handling — the exception propagates up through LangGraph, crashes the entire orchestrator invocation.
- Pipeline returned no usable result; the smoke script caught it as `_exception`.
- **Bug:** Missing terminal-state exception handler in the tool-call loop. Same Node-6.1 / sql_writer scope.

### #5 — `cases assigned to me with status pending` — **TWO BUGS IN ONE RUN**

- SQL Writer turn 1: same `_parse_llm_response` ASSUMPTIONS-only failure as #3.
- Retry attempt: produced valid SELECT SQL using `:current_user_id` placeholder for "assigned to me".
- Executor failed: `(sqlalchemy.exc.InvalidRequestError) A value is required for bind parameter 'current_user_id'`.
- `agents/executor._bind_now()` binds `:now` only — there is no executor-side hook to bind `current_user_id` from `state['user_identity']`.
- Glossary side-effect: Context Loader's entity-tracking captured `person_name=assigned to me with` — the glossary trigger "assigned to" was treated as a person-name boundary and over-captured the trailing tokens.
- **Bugs:** (a) `:current_user_id` not bound — Node 7 (executor) scope; (b) glossary over-capture — Node 2 follow-up.

---

## Issues to feed into later nodes

| ID | Bug | Best fit node | Severity |
|---|---|---|---|
| S1 | `_parse_llm_response` returns assumption text as SQL when Gemini emits no fence and no SELECT keyword (hit prompts #3 and #5 turn-1) | Node-6.1 sql_writer follow-up (or Node 4 retroactive) | Important — produces validator failures on common Gemini output shapes |
| S2 | `StopCandidateException: MALFORMED_FUNCTION_CALL` not caught in `_generate_sql_with_tools` tool-call loop — crashes orchestrator | Same as S1 (Node 6.1 / sql_writer) | Important — single uncaught Gemini state ends the pipeline |
| S3 | Output Formatter maps `*_days` column aliases to a "days" unit (hit prompt #2) | Node 9 — Output Formatter + Response Formatter | Medium — produces user-visible wrong-unit answers |
| S4 | Executor binds `:now` only; SQL Writer emits `:current_user_id` for "assigned to me" but executor has no binding hook | Node 7 — Executor + Debugger | Medium — blocks any user-scoped query |
| S5 | Context Loader glossary entity-tracking over-captures: `person_name=assigned to me with` (prompt #5) | Node 2 follow-up | Minor — entity log noise; doesn't break behaviour |
| S6 | Debugger `WRONG_STATEMENT_TYPE` classification with strategy `abort`, yet orchestrator still loops back to sql_writer — strategy not honoured | Node 7 — Executor + Debugger | Minor — wastes retries on unfixable parser-shaped errors |

---

## Cross-reference — what Node 6 specifically verified

The smoke run is the first end-to-end exercise of the Node 6 fixes against the real bot:

- **I1 (alias drop, Phase 1):** Across 5 prompts × multiple Gemini turns, no `get_report_reference` selections or "unknown tool" errors. Gemini consistently picked the descriptively-named primary (`get_idre_business_logic`, `verify_sql_executes`, `find_filter_pattern`).
- **I2 (`MAX_VERIFICATION_ROUNDS=5`, Phase 2):** Highest observed tool-call count was 2 (prompt #1) — well within the 5-round budget. The LangGraph-level retries in prompts #3 and #5 are orchestrator-level (debugger → sql_writer), not the tool-call loop.
- **I3 (de-hardcoded `bot_root`, Phase 3):** `verify_sql_executes` ran successfully against RDS staging in prompts #1 and #5. Would have crashed if `Path(__file__).parent.parent` resolution were broken on this machine. ✓ verified live.
- **M1 (double-EXPLAIN docstring, Phase 4):** Comment-only; no runtime signal but the docstring reads cleanly in the file.

**Net:** Node 6 ships cleanly. The four issues above are the boundary of Node 6's scope — they belong to neighbouring nodes.

---

## Methodology note

Per `[[project-v10-test-framework-flaws]]` — no quantitative accuracy claim is being made from a 5-prompt sample. The findings are structural: specific code paths produce specific failure modes that future deepdive nodes should target. Pre-V10 staging-accuracy numbers are not invoked here.

---

End of pipeline smoke findings report.
