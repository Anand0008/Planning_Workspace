# V10 Node 4 — Schema Mapper + Platform Context + SQL Writer (Option E) Applied

**Date:** 2026-05-20
**Scope:** Three crux agents — `schema_mapper`, `platform_context_agent`, `sql_writer` — plus their orchestration (`core/orchestrator.py`) and data documentation (`data/README.md`). Option E (Hybrid: CAG + structured lexical retrieval + tools-for-verification) per `local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md`.
**Outcome:** 11 tasks applied across 5 modified files + 4 new files + 1 deleted file; 89/89 tests pass (65 prior + 24 new). Cross-task review approved. Diffs in working tree for user review (no commits made).
**Repos touched:** `v10_reports_bot/` only.

---

## What was wrong (the central regression)

V8 broke the V6/V7 prompt-injection architecture when adopting Gemini function-calling:
- V6/V7 sql_writer SYSTEM_PROMPT (~100 lines) had `{schema_context}` + `{platform_context}` placeholders. The schema mapper and platform context agent BUILT those strings; the sql_writer prompt INJECTED them. The LLM saw schema + business rules upfront.
- V8 cut both placeholders and replaced curated knowledge with "call get_table_schema when you need columns." SYSTEM_PROMPT shrank to ~64 lines.
- V10 inherited the V8 cut and stripped further to ~20 lines (MANDATORY PROTOCOL only).

Result: `schema_mapper` and `schema_verifier` still BUILT `state['schema_context']`; `platform_context_agent` still BUILT `state['platform_context']`. **Nothing downstream read either field.** The LLM authored SQL with no schema, no rules, no JOIN guidance — and had to discover everything via tool-calls without knowing what it didn't know.

The team's April analysis (`local/testing/sql-compare/DISCUSSION_SUMMARY.md`) had identified 8 specific cross-cutting rules whose absence caused most failures (4-due-date OR, CMS=CASE_PAYMENT, Capitol Bridge bankingSnapshot, refund accounting, etc.). The 13 hand-curated report reference cards with `critical_detail` fields were also already on disk (`knowledge/data/report_reference_cards.json`). V10's regenerated v10/ version of that file (May 15) had dropped the `critical_detail` field during pipeline degradation. The structured artifacts existed; the pipe was just disconnected at the sql_writer seam.

Separately:
- `schema_mapper.py` carried 4 V6-era dead functions (`_rrf_merge` orphaned at V8 when ChromaDB was removed; `save_cooccurrence` never had a caller in any version; `_load_cooccurrence` only called by other dead functions; `_boost_cooccurring` permanent no-op because the cooccurrence file was never written) + the `COOCCURRENCE_PATH` constant.
- `platform_context_agent.py` read 4 V7-era RAG inputs (`platform_rules.json`, `file_summaries.json`, `module_keywords.json`, `repo_map.txt`) that V10 spec §3 deleted. The agent ran harmlessly producing empty strings.
- `knowledge/knowledge_base.py` (190 lines) was only imported by `platform_context_agent.py` — orphaned the moment the latter dropped the import.
- `_parallel_schema_and_context` ThreadPool passed the SAME state dict to both agents (ARC-13 in the architecture review .docx).

---

## What was changed

### `agents/schema_mapper.py`

- Removed dead V6 code: `_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`, `COOCCURRENCE_PATH` constant + the two call sites in `get_relevant_tables` and `schema_mapper_node`.
- Removed `import math` (only used by removed code).
- Added explanatory comment above `SCHEMA_CATALOG_PATH` documenting the dual-path with `knowledge/v10/schema_catalog.json` (pointer to `data/README.md`).
- Rewrote module docstring with Node 4 history.

### `agents/platform_context_agent.py` (full body rewrite)

- Dropped all `knowledge.knowledge_base` imports + V7-era RAG scaffolding (`_get_code_intelligence_context`, `_extract_query_concepts`, `_check_data_staleness`, `_add_confidence_markers`, `_prune_context`, `_score_section_relevance`).
- New body: load `knowledge/v10/cross_cutting_rules.json` + `knowledge/data/report_reference_cards.json` (both `@lru_cache(maxsize=1)`). Keyword-match (case-insensitive substring) the query against each universal rule's `keywords` array and each report-card trigger's `keywords` array. Surface top-4 universal rules + top-2 report cards (lost-in-the-middle hygiene) into `state['platform_context']` as two formatted sections.
- `_format_card` emits a `"Reference SQL:"` line that the sql_writer SYSTEM_PROMPT now references explicitly.
- Module docstring rewritten with the Node 4 rewrite narrative and decision-doc pointer.

### `agents/sql_writer.py`

- SYSTEM_PROMPT expanded from ~20 lines to ~64 lines (Layer 1 / CAG):
  - HARD RULES (5 items, including "Use ONLY tables and columns listed in <schema>")
  - **8 CROSS-CUTTING RULES** by name (R1 Outstanding, R2 Due dates, R3 CMS, R4 Payouts, R5 Case balance, R6 Recent activity, R7 Arbitrator, R8 Daily funds) — each with concrete enum lists / column names / SQL fragments.
  - DISPLAY RULES (shortId/dispute_number, DISP- prefix, soft-delete on dispute_line_items, refundAmountCents in cents).
  - JOIN SKELETONS (case ↔ user, case ↔ payment via case_payment_allocation, case ↔ organization for NIP/IP/owner, case_party partyType note).
  - MANDATORY PROTOCOL (5 steps, references `<schema>`/`<rules>`/`<reference_sql>` blocks + mandatory `verify_sql_executes` gate).
  - Preamble (10 lines) enumerates all 5 XML blocks the user message contains.
- New helper `_build_user_message(state, error_context)` (Layer 2 / structured retrieval) that prepends XML-wrapped blocks to the user message:
  - `<query>` (always)
  - `<schema>` (only if `state['schema_context']` non-empty)
  - `<rules>` (only if `state['platform_context']` non-empty)
  - `<role>` (user_role + permitted_tables)
  - `<previous_attempt_failed>` (only on retry, truncated to 600 chars)
- `_generate_sql_with_tools(query, ...)` signature changed to `_generate_sql_with_tools(state, ...)`; body now calls the helper.
- `sql_writer_node` updated to drop the dead local `query` and pass `state` directly.
- Module docstring rewritten with the L1/L2/L3 layered design + Node 4 history.

### `core/orchestrator.py`

- `_parallel_schema_and_context` now `copy.deepcopy(state)` once per agent before submitting to the ThreadPool — both agents receive independent state dicts (ARC-13 fix).
- Trace-merge logic preserved (slices each future's `agent_trace` after `len(base_trace)` to avoid double-counting prior entries).
- Module docstring updated to note the ARC-13 fix + the repurposed platform_context_agent.

### `knowledge/v10/cross_cutting_rules.json` (NEW)

Hand-curated source of truth for the lexical retrieval layer:
- **12 universal_rules** with `id` / `applies_when` / `keywords` (case-insensitive substring matcher) / `rule` / `sql_snippet`. The 8 required IDs (outstanding_payments, due_date_handling, cms_payment_type, payout_entity_matching, case_balance_formula, recent_activity_window, arbitrator_team_filter, daily_funds_grouping) plus 4 structural (soft_delete_line_items, terminal_statuses, organization_join_paths, dispute_number_display).
- **13 report_card_triggers** with `card_id` (pointing at the corresponding entry in `knowledge/data/report_reference_cards.json`) + `keywords`.
- Top-level `description` field documents the matching algorithm (`kw.lower() in query_lower`) so future maintainers don't change the matcher without revisiting keyword granularity.

### `knowledge/knowledge_base.py` (DELETED)

V7-era loaders for retired RAG inputs. Sole importer was `platform_context_agent.py`; that import was dropped in the Task 3 rewrite. Zero callers → file removed.

### `data/README.md`

- Removed stale "Active" entries for `clarification_history.json` and `ambiguity_calibration.jsonl` (writes removed in Node 3).
- Added "Removed in Node 3" section noting both files + the reason.
- Added `table_cooccurrence.json` entry under "Inactive / legacy" — never existed on disk in any version; supporting code removed in Node 4.
- Added "Schema catalog dual-path (carried forward to Node 5)" section documenting both `schema_catalog.json` files (root MySQL-derived vs `knowledge/v10/` Prisma-derived) — shapes, sources, consumers, and the deferred unification decision.

### Tests (3 new files, 24 new tests)

- `tests/test_schema_mapper.py` (2 tests): `test_dead_v6_cooccurrence_functions_removed` + `test_no_math_import` — regression pins on the dead-code removal.
- `tests/test_platform_context_agent.py` (9 tests): 1 structural test (cross_cutting_rules.json shape + card_id alignment) + 6 behavioral tests (due-date query surfaces the OR rule, unrelated query doesn't bleed Capitol Bridge, case-balance query surfaces case_refunds, empty match path, no V6 imports, trace entry presence) + 1 deletion regression (knowledge_base.py gone) + 1 ThreadPool-isolation test (deep-copy verified).
- `tests/test_sql_writer.py` (13 tests): 6 SYSTEM_PROMPT shape tests (8 rules present, display rules, JOIN skeletons, mandatory verify, hard rules, length 50–120 lines) + 6 `_build_user_message` shape tests (query wrapping, schema block emission, rules block emission, empty-block omission, role/permitted_tables, error context append) + 1 integration test (mocked Gemini captures the user message, asserts XML blocks reach the LLM).

---

## What is now correct (key invariants worth pinning)

1. **The seam is reconnected (grep-confirmed).** `state['schema_context']` and `state['platform_context']` reach Gemini wrapped in `<schema>` and `<rules>` XML blocks. The V8→V10 regression where the LLM saw none of the upstream context is reversed.
2. **The 8 cross-cutting rules are visible in the prompt by name (Layer 1 / CAG) AND surfaced with concrete snippets when relevant (Layer 2 / retrieval).** A query about "overdue cases" sees both R2 named in SYSTEM_PROMPT AND the `due_date_handling` rule with the OR-4-columns SQL snippet in `<rules>`.
3. **Reference SQL for known reports surfaces inside `<rules>`** via `_format_card` emitting a `"Reference SQL:"` line. SYSTEM_PROMPT step 3 of the MANDATORY PROTOCOL tells the LLM to use it as a starting point. This is the single block that V6 had as `{platform_context}` and V8/V10 had as a tool-call-only `get_idre_business_logic` — now first-class context.
4. **ThreadPool is race-free.** Each parallel agent gets its own deep-copied state; merge happens in the controller after both complete.
5. **No dead V6/V7 code in the three crux agents** (regression-pinned via tests).
6. **No live references to retired `knowledge/data/` RAG inputs** (`platform_rules.json`, `file_summaries.json`, `module_keywords.json`, `repo_map.txt`) anywhere in the bot.

---

## What is deferred (deliberately, not forgotten)

1. **Schema catalog dual-path unification → Node 5.** Both `schema_catalog.json` files coexist; root is MySQL-derived (has FKs + samples, needed by pre-LLM agents), v10/ is Prisma-derived (has freshest model list + Prisma attributes, needed by LLM tools). Three candidate designs sketched in `data/README.md` + Node 4 closing notes: (a) regenerate root from Prisma + MySQL probe, (b) extend v10 with FKs + samples + refactor consumers, (c) adapter layer on top of v10 keeping legacy interface. Node 5's `schema_verifier` deepdive is the natural home for this decision.
2. **Column-level RBAC.** `config/access_control.json` has `column_restrictions: {}` for every role — table-level only. The Code Review Report flagged this as a gap (LLM could leak password hashes from `user` table if it hallucinates a column reference). Phase 5 candidate; out of Node 4 scope.
3. **Phase 4 validation.** No accuracy comparison run against the V10 harness. Reason: requires local IDRE + docker MySQL up + manual env-setup the user coordinates. After diffs are committed, future session can run `test_suite_200.json` derived prompts under the byte-equal V10 harness (NO heuristic SQL-keyword scoring per V10 spec §1 — using tainted comparisons would re-introduce the exact testing flaw the spec retired). Categorize failures by the 8 named failure categories already in `test_suite_200.json`.
4. **Empirical Option E impact assessment.** Tied to Phase 4. The architecture-decision doc made no quantitative accuracy claims — argument was structural (the seam is severed; reconnecting it can't hurt). Measuring whether reconnecting actually moves the needle is a separate exercise.
5. **`platform_context_agent` keyword-matcher upgrade.** Current matcher is case-insensitive substring (`kw.lower() in query_lower`). Two escape hatches if it plateaus per the architecture decision doc §4e: (a) synonym hints in TABLE_DESCRIPTIONS / cross_cutting_rules `keywords` arrays, (b) in-memory embedding sidecar (~21 vectors, no ChromaDB) for the rule corpus. Defer until measured failures justify.
6. **Cap-respecting test for `platform_context_agent`.** Reviewer flagged no test exercises the 4-universal + 2-card cap. Easy follow-up; not blocking.

---

## Diff inventory (for user review before committing)

**Modified (5 files):**
- `agents/schema_mapper.py` — dead-code removal + docstring rewrite (~-39 net lines)
- `agents/platform_context_agent.py` — full body rewrite (V6 → V10 Option E)
- `agents/sql_writer.py` — SYSTEM_PROMPT expansion + `_build_user_message` helper + module docstring (~+156 net lines)
- `core/orchestrator.py` — `copy.deepcopy(state)` in `_parallel_schema_and_context` + docstring
- `data/README.md` — dual-path section + Node 3 stale-line fixes + cooccurrence legacy entry

**New (4 files):**
- `knowledge/v10/cross_cutting_rules.json` (12 universal + 13 triggers, ~11.5 KB)
- `tests/test_schema_mapper.py` (2 tests)
- `tests/test_platform_context_agent.py` (9 tests)
- `tests/test_sql_writer.py` (13 tests)

**Deleted (1 file):**
- `knowledge/knowledge_base.py` (190 lines)

**Net working-tree state:** 89/89 tests passing, no commits made. HEAD still `a561e1f`.

---

## Verification

```
$ cd v10_reports_bot/
$ py -3.11 -m pytest tests/
============================= 89 passed in 18.15s =============================
```

Per-file breakdown: ambiguity_scorer 11, clarification_agent 8, context_loader 16, feedback_injector 5, glossary_matcher 7, platform_context_agent 9, router 10, schema_mapper 2, sql_writer 13, tracing 8 = 89.

---

## References

- Decision: `local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md`
- Flow + worked example: `local/docs/superpowers/reports/2026-05-20-node4-option-e-flow.md`
- Goal-oriented research: `local/docs/superpowers/reports/2026-05-20-node4-goal-oriented-research.md`
- Implementation plan: `local/docs/superpowers/plans/2026-05-20-node4-option-e-implementation.md`
- V5+ → V10 history audit: `local/docs/superpowers/reports/2026-future-node4-history-summary.md`
- Team's April analysis (recovered, source of the 8 rules): `local/testing/sql-compare/DISCUSSION_SUMMARY.md`

End of Node 4 applied report.
