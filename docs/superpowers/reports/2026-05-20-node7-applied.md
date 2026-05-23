# V10 Node 7 — SQL Validator Cleanup Applied

**Date:** 2026-05-20
**Scope:** `agents/sql_validator.py` — header refresh + drop noisy "status" semantic warning + add dual-catalog diagnosability hint + first-time test coverage on the safety-critical gate.
**Outcome:** 4 implementation tasks applied. **114/114 tests pass** (96 prior + 18 new). Diffs in working tree pending user commit.
**Repos touched:** `v10_reports_bot/` only.
**Renumber:** Was slated as "Node 10" in the original handover; user moved sql_validator ahead of Executor+Debugger so the deepdive walks the pipeline in data-flow order. Executor+Debugger becomes Node 8.
**Decision doc:** `local/docs/superpowers/reports/2026-05-20-node7-sql-validator-audit.md` (combined history audit + decisions in one tighter document per user "quickly" preference).

---

## What was wrong

Three Important + five Minor issues from the V1→V10 audit.

### I1 — Stale "V6" module header

Lines 1-23 of `sql_validator.py` still carried the V6-vintage header ("SQL Validator Agent — V6") with no V10 history subsection. Identical pattern to the headers Nodes 4/5/6 cleaned up across other agents.

### I2 — Dual-catalog mismatch

`SCHEMA_CATALOG_PATH = "../schema_catalog.json"` (root catalog, MySQL-derived, 44 tables, stale by 6+ weeks per Node 5 audit) — sql_validator reads this. The rest of the bot (`tools/idre_tools.py`, schema_mapper BM25 corpus) reads `knowledge/v10/schema_catalog.json` (Prisma-derived, 53 tables). False-positive "Unknown table(s)" rejections are latent risk for any of the 9 newer Prisma tables (external_dispute, cms_polling_run, etc.). User declined the manual catalog refresh during Node 5; Phase 5 Design A is the documented long-term unification path. Node 7 closed the **diagnosability gap** — does not fix the underlying mismatch.

### I3 — Zero test coverage on the safety gate

`tests/test_sql_validator.py` didn't exist. Every other deepdived agent had ≥3 regression tests. Sql_validator enforces SELECT-only, blocked-keyword, injection-pattern, multi-statement, table-existence, and role-permission rejections — the safety-critical gate in the pipeline. Zero static regression-pins.

### M1 — Docstring undercount

"Five checks" listed; actual code has six (statement type, blocked keywords, injection, multi-statement, table existence, role permission).

### M2 — Noisy "status" semantic warning

`_semantic_validation` fired on any query containing the word "status" if the SQL didn't reference a `status` column. High false-positive: "status" appears colloquially, in WHERE-only clauses, and in joined-table contexts the heuristic doesn't see.

---

## What was changed

### `agents/sql_validator.py`

- **Header refresh (I1, M1):** Replaced lines 1-23 with a V10 module docstring that enumerates all six blocking checks + three informational annotations and carries a History subsection (V5+ intro → V6 expansion → V7/V8/V9 byte-identical → V10 tracing decorator → V10 Node 7 cleanup).
- **Dropped noisy semantic rule (M2):** Removed the "user mentioned 'status' but SQL doesn't reference status column" check in `_semantic_validation`. Left a comment marker explaining the Node 7 decision. The other three semantic checks (top-N without LIMIT, count without COUNT()/SUM(), by-time without GROUP BY) remain — they're useful and lower-false-positive.
- **Diagnosability hint on Unknown-table reject (I2):** When `validate_sql` rejects with "Unknown table(s) referenced", the message now carries a follow-up sentence naming the catalog size, surfacing the `py -3.11 analyze_db.py` manual refresh command, and pointing at Phase 5 Design A. A future debug session sees the explanation in-band rather than having to dig through audit docs.

### `tests/test_sql_validator.py` (NEW — 18 tests, 1 file)

Pins the safety-critical behaviour for future refactors:

**Node-7-specific (Phases 1-3):**
- `test_module_header_refreshed_to_v10` — header no longer says "V6"; says V10 with History subsection; enumerates "Six blocking checks".
- `test_status_semantic_warning_dropped` — "status" mention with no `status` column in SQL produces no warning; **other** semantic checks (top-N → LIMIT) still fire.
- `test_unknown_table_reject_includes_diagnostic_hint` — Unknown-table reject message contains "stale", "analyze_db.py", and Phase 5 / Design A pointer.

**Happy path:**
- `test_simple_select_validates` — simple SELECT against `case`.
- `test_select_with_join_validates` — multi-JOIN over `case` + `case_payment_allocation` + `payment`.

**Statement-shape rejects:**
- `test_empty_sql_rejected`
- `test_non_select_rejected` (SHOW TABLES)
- `test_ddl_rejected` (compound `SELECT ...; DROP TABLE`)
- `test_dml_rejected` (UPDATE)
- `test_multi_statement_rejected` (two SELECTs)

**Injection rejects:**
- `test_or_1_equals_1_rejected`
- `test_union_select_rejected` (one of the historical IDRE data-leak vectors)
- `test_sleep_injection_rejected`

**Role + column rejects:**
- `test_role_permission_violation_rejected` — `case` not in permitted_tables.
- `test_hallucinated_column_blocked_by_node` — node-level escalation of column-existence warning into a blocking error.

**Non-blocking annotation:**
- `test_expensive_cost_estimate_does_not_block` — multi-million-row scan flagged in trace but query passes (live EXPLAIN in Node 6 is the real performance check).

**Helper + capability pins:**
- `test_extract_table_names_handles_backticks_and_joins` — backticked tables + JOIN clause extraction.
- `test_public_surface_preserved` — pins the named callable surface for future refactors.

---

## What is now correct

1. **Header matches the rest of the V10 agents.** `git grep "Agent — V6"` no longer surfaces sql_validator alongside the other deepdived files.
2. **Six checks are documented as six checks.** Future readers + auditors don't have to count to discover the docstring undercount.
3. **The "status" semantic warning isn't lying about half its hits.** The remaining three semantic checks earn their keep on the bot quality signal.
4. **The dual-catalog gap is self-diagnosing.** When a real Prisma-only table triggers a future false-positive, the user sees the refresh path and the Phase 5 pointer in the reject message itself.
5. **The safety gate has regression tests.** Eighteen of them, covering happy + 6 reject paths + injection + role + column + cost + helper + surface.

## What is NOT done in Node 7 (deferred per audit doc)

Documented in §8 of the decision doc:

- **M3 — CTE handling** in `_extract_table_names`. Edge-case; CTE name is virtual so the immediate effect is small. Defer.
- **M4 — Naïve cost estimate.** `total_rows × join_count` ignores indexes; will fire "expensive" too often. Duplicated by Node 6's live EXPLAIN gate; consider dropping in a future cleanup pass.
- **M5 — `_ALIAS_RE` exclude list narrow** (misses UNION/LATERAL/USING/INDEX/FORCE/IGNORE). Low frequency. Defer.
- **Design A migration** of sql_validator to `knowledge/v10/schema_catalog.json` — Phase 5 scope; reshape needed in 5 reader helpers; loses `row_count_approx` field.

## Carried-over follow-ups (not Node 7's job)

- **Smoke-test S4** (`:current_user_id` bind) — Node 8 (executor).
- **Smoke-test S6** (debugger `abort` strategy not honoured by orchestrator routing) — Node 8 (debugger + orchestrator).
- **Smoke-test S1/S2** (sql_writer parser fragility + MALFORMED_FUNCTION_CALL handling) — Node 6.1 follow-up or rolled into Node 8.
- **Smoke-test S3** (`*_days` output formatter mis-unit) — Node 9 (output/response formatters).
- **Smoke-test S5** (glossary entity over-capture) — Node 2 follow-up.
- **Node 5 leftovers** — stranded `import re` + vestigial trace counters in `schema_verifier_node`.
- **Column-level RBAC** — affects sql_validator too; still pending its own scope.

---

## Diff inventory (for user review before committing)

```
agents/sql_validator.py     (+45 net: header rewrite + diagnostic hint + status-rule comment)
tests/test_sql_validator.py NEW (210 lines, 18 tests)
```

Test count: **114/114** (96 baseline from Node 6 + 18 new). Three Phase-1-3 specific tests + 15 capability/reject/surface tests.

---

## Methodology notes

Followed the same per-node pattern as Nodes 4-6 but collapsed history-summary + architecture-decision into a single audit document per user "quickly" direction. The agent's stability across V6→V9 (byte-identical for four versions) plus the small absolute size (10.9 KB / 280 LOC) made it inexpensive to write a single combined doc rather than split.

Inline execution; no subagent dispatch — each Phase was a few-line edit and the test suite was a single file. Per `[[feedback-dev-workflow-preferences]]`, dispatch overhead wasn't justified for surgical changes of this size.

Per `[[project-v10-test-framework-flaws]]`, no quantitative accuracy claims are made. The 114-tests count is structural (pytest function count), not a measure of bot quality. The smoke-run findings (S1-S6) are referenced by issue ID only — not as comparison data.

---

End of Node 7 applied report.
