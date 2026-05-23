# Node 7 — SQL Validator — V1→V10 Audit + Architecture Decisions

**Date:** 2026-05-20
**Scope:** `agents/sql_validator.py` — the deterministic safety gate between SQL Writer and Executor. Renumbered: previously slated as "Node 10"; user moved it ahead so the deepdive walks the pipeline in data-flow order. Executor + Debugger becomes Node 8.
**Method:** Read V5+ → V10 file headers + size sweep, V10 full read, caller grep, dual-catalog cross-check against Node 5's findings.
**Empirical-test disclaimer:** No quantitative accuracy claims. Per `[[project-v10-test-framework-flaws]]`, pre-V10 staging numbers are tainted. Architectural reasoning only.

---

## 1. Per-version file inventory

| Path | V1/V2 | V3/V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|---|---|---|---|---|---|---|---|
| `agents/sql_validator.py` | 3 705 B / 99 L | 3 705 / 99 | 6 369 / 173 | **10 139 / 264** | 10 139 / 264 | 10 139 / 264 | 10 139 / 264 | **10 885 / 280** |

Key transitions:

1. **V1/V2 → V5+**: 3 705 → 6 369 bytes (+72 %). V5+ docstring shows the agent gained "column references against the schema catalog (Improvement 2)" — column-existence validation was V5+ NEW.
2. **V5+ → V6**: 6 369 → 10 139 bytes (+59 %). V6 docstring lists four improvements: cost estimation, semantic validation, enhanced injection detection, type compatibility for LIKE-on-numeric. This is the bulk of the agent's current behaviour.
3. **V6 → V9**: byte-identical (10 139 B across V6/V7/V8/V9). Four versions of stability — meaningful signal that V6 was the architecturally-stable shape.
4. **V9 → V10**: 10 139 → 10 885 bytes (+746 B). Diff is the `@trace_agent("v10.agent.sql_validator")` decorator + `from tracing import trace_agent` import + minor formatting. **No behavioural change between V9 and V10.**

---

## 2. What the V10 agent actually does

Pre-Executor safety gate. Returns `(validated_sql, error_message)` via a node-level dispatch. Six discrete checks (despite the module docstring saying "Five"):

1. **Statement type** — `^\s*SELECT\b` must match (`validate_sql:189`).
2. **Blocked keywords** — `INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|TRUNCATE|EXEC|EXECUTE|CALL|GRANT|REVOKE|LOAD|OUTFILE|DUMPFILE` (`BLOCKED_KEYWORDS:33-36`).
3. **Injection patterns** — 11 regex (OR-1=1, UNION SELECT, URL-encoded variants, CHAR()/CHR(), SLEEP/BENCHMARK timing functions) (`_INJECTION_PATTERNS:38-50`).
4. **Multi-statement reject** — count of `;` after `rstrip(";")` (`validate_sql:199`).
5. **Table existence** — every `FROM`/`JOIN` table must be in root `schema_catalog.json:tables` (`validate_sql:201-205`).
6. **Role permission** — every referenced table must be in `state['permitted_tables']` (`validate_sql:206-209`).

Plus three info-only annotations (don't block; surface into `agent_trace`):

- **Column existence** — `validate_columns(sql, tables)` matches `table.column` references against the catalog's column lists; hallucinated columns become a blocking error (`sql_validator_node:222-234`).
- **Cost estimation** — `total_rows × max(1, join_count)`, flagged "expensive" if > 1 000 000 (`_estimate_cost:123-135`).
- **Semantic warnings** — heuristic checks for "top N without LIMIT", "count without COUNT()", "by month/week without GROUP BY", and "user said 'status' but SQL doesn't reference status" (`_semantic_validation:138-158`).
- **Type compatibility** — warns on `LIKE` against int/decimal/float/double/bigint columns (`_check_type_compatibility:168-182`).

Called by `core/orchestrator.py:233` (graph node) + `e2e_test.py:92` (test harness `validate_sql` direct invocation). No other callers.

---

## 3. Concrete issues identified in V10

### Important

**I1 — Stale V6 module header.** Lines 1-23 still say "SQL Validator Agent — V6" with V6-improvement bullets. Same pattern as the headers Nodes 4/5 cleaned up. Should be V10 + History subsection covering V5+ intro / V6 expansion / V10 tracing decorator.

**I2 — Dual-catalog mismatch (Design A debt).** `SCHEMA_CATALOG_PATH = "../schema_catalog.json"` (line 30) — sql_validator reads the **root** catalog (MySQL-derived, 44 tables, stale by 6+ weeks per Node 5 audit). The rest of the bot (tools/idre_tools.py `get_table_schema`, schema_mapper bm25 corpus) reads `knowledge/v10/schema_catalog.json` (Prisma-derived, 53 tables, no FK/sample-values data). Net effect: sql_validator can emit false-positive **"Unknown table(s) referenced"** rejections for any of the 9 newer Prisma tables (e.g. `external_dispute`, `cms_polling_run` per the Node 5 hot-list). User chose to defer the catalog refresh during Node 5; Phase 5 Design A is the documented long-term fix. **For Node 7 we just need to document the gap inside the agent so a future debugger trace finds the explanation.**

**I3 — No test coverage.** `tests/test_sql_validator.py` does not exist. Sql_validator is the safety-critical gate (SELECT-only enforcement, injection rejection, role-permission enforcement) — yet has 0 unit tests. Every other deepdived agent has ≥3 regression tests. Smoke run confirmed the happy path works live but no static regression-pin exists for the reject paths.

### Minor

**M1 — "Five checks" docstring undercount.** Module docstring says "Five checks" (line 4) but `validate_sql` performs six (statement type, blocked keywords, injection, multi-statement, table existence, role permission). Cosmetic but signals stale docs.

**M2 — Noisy "status" semantic warning** (`_semantic_validation:154-156`). Triggers on any user query containing the word "status" if the SQL doesn't reference a `status` column. Very high false-positive rate: a query like "what's the status of dispute X" might legitimately not have `status` in the SELECT clause (just in WHERE), and many queries say "status" colloquially. Lower the bar or drop the rule.

**M3 — `_extract_table_names` misses CTEs.** Regex `\b(?:FROM|JOIN)\s+(\w+)` doesn't handle `WITH x AS (SELECT ...) SELECT ...` — a `WITH` clause's CTE name would never appear in the `FROM`/`JOIN` match, and inside the CTE body the `FROM` table would be caught (good). But if Gemini emits CTE-heavy SQL, the validator still works correctly — CTE names are virtual, not table names. The deeper issue: the `_extract_column_refs` may flag `cte_alias.col` as `cte_alias` being an unknown table. Low-frequency. Defer.

**M4 — `_estimate_cost` is naïve.** `total_rows × max(1, join_count)` ignores indexes entirely; will fire "expensive" on virtually every query against the `case` table (250K+ rows) joined to anything. The flag becomes noise, eroding signal. The actual cost gate lives in `verify_sql_executes` + `_check_explain_plan` (Node 6 scope) — sql_validator's cost estimate is informational. Defer; consider dropping in a future cleanup.

**M5 — `_ALIAS_RE` exclude list narrow.** Excludes `ON/WHERE/SET/AND/OR/LEFT/RIGHT/INNER/OUTER/CROSS` from being treated as an alias. Doesn't exclude `UNION/LATERAL/USING/INDEX/FORCE/IGNORE`. Edge-case; alias misidentification produces incorrect column warnings. Defer.

---

## 4. Decisions for Node 7

Each decision has 2-3 options. **Recommended choice in bold.**

### D1 — Stale header (I1)

| Option | Pros | Cons |
|---|---|---|
| **(a) Rewrite as V10 + History** (mirror Nodes 4/5/6) | Consistent with the deepdive pattern. Future reader sees the V5+ → V6 → V10 lineage. | None significant. |
| (b) Leave it | Zero work. | Inconsistent with neighbouring agents. |

**Recommendation: (a).**

### D2 — Dual-catalog mismatch (I2)

| Option | Pros | Cons |
|---|---|---|
| (a) Switch sql_validator to read `knowledge/v10/schema_catalog.json` (Prisma-derived) | Picks up the 9 newer tables. Aligns with rest of bot. | Schema shape differs: root catalog has `tables: {name: {columns: [...], row_count_approx: N}}`; v10 catalog has `models: [{table_name, fields: [...]}]`. Reshape needed in 5 reader helpers. Loses `row_count_approx` (used by `_estimate_cost`) — Prisma catalog has no row counts. |
| (b) Refresh the root catalog via manual `analyze_db.py` run | Smallest code change. Aligned with Node 5's "manual fix path" — user already declined this during Node 5. | User explicitly deferred this. Per `[[project-node5-schema-verifier-cleanup]]`. |
| **(c) Document the gap inside `sql_validator.py` + tighten the unknown-table reject message to surface the Phase-5 fix path** | Zero behavioural change. A future false-positive "Unknown table" emits a clear pointer ("Catalog last regenerated NN days ago — known gap: Prisma-side tables added since may be missing. Run `py -3.11 analyze_db.py` to refresh, or wait for Phase 5 Design A."). User can still trigger the manual refresh when they want. | Doesn't fix the false-positive risk; it just makes diagnosis fast. |

**Recommendation: (c).** Justification: Design A is already documented as Phase 5; (a) is a multi-agent change (would need to update `_estimate_cost`'s row-count dependency too); (b) was already declined by the user during Node 5. (c) closes the diagnosability gap with zero behaviour-change risk.

### D3 — Test coverage (I3)

| Option | Pros | Cons |
|---|---|---|
| **(a) Write a focused `tests/test_sql_validator.py` covering happy path + 6 reject paths + column-validation positive/negative + the helper functions** | Pin the safety-critical behaviour. Future refactors fail loudly if injection-detection regresses. | ~120-150 LOC test file. |
| (b) Add 1-2 smoke tests only | Cheap. | Doesn't defend the safety gate adequately. |

**Recommendation: (a).** ~8-12 tests total.

### D4 — Noisy "status" semantic warning (M2)

| Option | Pros | Cons |
|---|---|---|
| **(a) Drop the rule** | Removes a known noise source. | We lose the (already-marginal) signal about "missing context columns". |
| (b) Tighten — only fire when the query's intent is "show me the status of X" (regex like `\b(what'?s? (the )?status|status of)`) | Keeps the signal narrow. | Hard to write a regex that's both precise and recall-decent. |

**Recommendation: (a).** The remaining three semantic checks (top-N w/o LIMIT, count w/o COUNT/SUM, "by time" w/o GROUP BY) are still useful. The status one is dead weight.

### D5 — "Five checks" docstring undercount (M1)

Update to "Six checks" + enumerate. Trivial — no decision needed.

### D6 — Cost-estimate noise (M4) + CTE handling (M3) + alias-exclude list (M5)

| Option | Pros | Cons |
|---|---|---|
| **(a) Defer all three** | Keeps Node 7 tight. Each item is low-frequency or duplicated by Node 6's EXPLAIN-based cost gate. | Continued noise on cost-estimate; CTE/alias edge cases stay. |
| (b) Touch them in Node 7 | Cleanup completeness. | Triples the scope; user said "quickly". |

**Recommendation: (a).** Document the three as known follow-ups in the closeout.

---

## 5. Concrete Node 7 plan

Given decisions D1.a + D2.c + D3.a + D4.a + D5:

### Phase 1 — Header + docstring refresh (~10 min)

- Rewrite the module docstring (lines 1-23) as V10 + History subsection.
- Update the "Five checks" → "Six checks" enumeration in the docstring (M1).
- One unit test asserting the docstring no longer starts with "SQL Validator Agent — V6".

### Phase 2 — Drop the "status" semantic warning (~5 min)

- Delete lines 154-156 of `_semantic_validation`.
- One unit test confirming a query like "status of disputes" doesn't emit a semantic warning when SQL has no `status` column reference.

### Phase 3 — Diagnosability nudge for the dual-catalog gap (~15 min)

- Inside `validate_sql`, when the `Unknown table(s) referenced` reject fires, append a one-line hint: *"(catalog has N tables; if you expected a newer Prisma table, root catalog may be stale — see local/docs/superpowers/reports/2026-05-20-node5-architecture-decision.md for refresh path.)"*
- One unit test mocking `_get_known_tables` and confirming the hint appears in the rejected message.

### Phase 4 — Test scaffolding (~30 min)

`tests/test_sql_validator.py` with ~10 tests:
- Happy path: simple `SELECT * FROM case` validates.
- Reject: empty / non-SELECT / DDL / DML / multi-statement / injection (1 representative pattern from each of OR-1=1, UNION SELECT, SLEEP).
- Reject: unknown table.
- Reject: role-permission violation (permitted_tables list doesn't contain referenced table).
- Hallucinated column reject.
- Cost-estimate "expensive" flag fires (without blocking).
- `_extract_table_names` handles backticks + JOIN + FROM.

### Phase 5 — Closeout

- `local/docs/superpowers/reports/2026-05-20-node7-applied.md` mirroring Nodes 5/6.
- Memory: new `project-node7-sql-validator-cleanup.md` entry.
- `MEMORY.md` index updated.
- Re-run full pytest — expect 96 + ~10 = ~106 tests.

---

## 6. Test count projection

Current: 96/96 (Node 6 close).

Node 7 additions:
- Phase 1: 1 test (header refresh) → +1
- Phase 2: 1 test (status warning gone) → +1
- Phase 3: 1 test (diagnosability hint) → +1
- Phase 4: 7-8 tests (the core suite) → +7 to +8

Expected after Node 7: **~106 tests** all passing.

---

## 7. Effort estimate

~1.0-1.2 hours total. Cheaper than Node 6 because:
- No architectural change (D2 declined the structural fix in favour of diagnosability).
- No subagent dispatch needed (each Phase is a small edit).
- Test scaffolding is the bulk of the work but is straightforward.

---

## 8. What's deliberately NOT in Node 7

- **Design A migration** of sql_validator to `knowledge/v10/schema_catalog.json` — Phase 5 scope.
- **CTE / alias-exclude / cost-estimate revamp** (M3/M4/M5) — defer.
- **Smoke-test S6** (debugger `abort` strategy not honoured by orchestrator) — Node 8 (orchestrator routing + debugger).
- **Smoke-test S4** (`:current_user_id` bind) — Node 8 (executor).
- **Column-level RBAC** — still pending; affects sql_validator but needs its own scope.

---

End of Node 7 audit + decisions.
