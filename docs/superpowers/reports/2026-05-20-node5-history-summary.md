# Node 5 — Schema Verifier + Schema Catalog (Dual-Path) — V1 → V10 Historical Audit

**Date:** 2026-05-20
**Scope:** `agents/schema_verifier.py`, `agents/sql_validator.py` (column-existence path only), `utils/join_graph.py`, root `schema_catalog.json`, `knowledge/v10/schema_catalog.json`, `analyze_db.py` (generator of root file), `local/scripts/build_knowledge/03_extract_schema.py` (generator of v10 file).
**Method:** Direct read of all 8 version trees (reports_bot2 → update4 → V5+/final → V6 → V7 → V8 → V9 → V10). File sizes + MTIMEs via `ls -la`. Field-level usage confirmed via `grep`.
**Drives:** The schema-catalog dual-path unification decision in Node 5's architecture-options doc.

---

## 1. Per-version file inventory

| Path | V1/V2 | V3/V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|---|---|---|---|---|---|---|---|
| `agents/schema_verifier.py` | absent | absent | **3 846 B** (introduced) | 9 003 B (+135%) | 9 003 | 9 003 | 9 003 | 8 670 B (−4%) |
| `agents/sql_validator.py` | 3 705 B | 3 705 | 6 369 B (+72%) | 10 139 B (+59%) | 10 139 | 10 139 | 10 139 | 10 885 B (+7%) |
| `utils/join_graph.py` | 4 128 | 4 128 | 4 128 | 4 128 | 4 128 | 4 128 | 4 128 | 4 128 |
| `analyze_db.py` | 7 120 | 7 120 | 7 120 | 7 120 | 7 120 | 7 120 | 7 120 | 7 120 |
| `schema_catalog.json` (root) | 308 331 | 308 331 | 308 331 | 308 331 | 308 331 | 308 331 | 308 331 | 308 331 |
| `knowledge/v10/schema_catalog.json` | — | — | — | — | — | — | — | 217 866 B (introduced May 15) |
| `local/scripts/build_knowledge/03_extract_schema.py` | — | — | — | — | — | — | — | introduced May 15 |

Three observations from the table:

1. **`utils/join_graph.py` is byte-identical (4 128 bytes) across all 8 versions.** Never touched in any generation. Sole responsibility: BFS over root `schema_catalog.json`'s FK graph. Stable interface — `get_join_path(start, end)`, `get_join_context(tables)`, `get_graph_stats()`.

2. **`analyze_db.py` is byte-identical (7 120 bytes) across all 8 versions.** Generates root `schema_catalog.json` via `information_schema` + `SHOW COLUMNS` + `SHOW INDEX` + sample-values probe. Never touched.

3. **Root `schema_catalog.json` is byte-identical (308 331 bytes) across all 8 versions.** Same MD5 since V1/V2. Generated once by `analyze_db.py` on Apr 9, 2026; shipped forward verbatim ever since. Currently lists 44 tables (the staging-MySQL snapshot from that day). **Stale: Prisma now has 53 tables** (per knowledge/v10/schema_catalog.json:model_count) — 9 new tables exist in production that the root file doesn't know about (e.g., `external_dispute`, `external_dispute_line_item`, `cms_polling_run`, `cms_sync_log`, `cms_api_request_log`).

---

## 2. `schema_verifier.py` evolution (introduced V5+, peaked V6, lightly trimmed V10)

### V1/V2/V3/V4 — absent
The early pipeline had no schema verifier. SQL writer trusted the static `schema_catalog.json` and the LLM didn't see live column data.

### V5+ (introduced, 3 846 B)
Module docstring: *"Improvement 1. Runs SHOW COLUMNS FROM <table> for each table selected by Schema Mapper. Builds a verified schema block with explicit negatives ('This table does NOT have column X') to prevent the LLM from hallucinating columns. Injected into the pipeline between platform_context and sql_writer."*

Functions:
- `_fetch_columns(table)` — live `SHOW COLUMNS`, per-process cache (`_column_cache`).
- `_COMMONLY_HALLUCINATED` dict — hand-curated map of `table → [bad column names]` for the 5 most-hallucinated tables (case, payment, case_payment_allocation, case_party, user). Examples: `case.paymentType`, `case.disputeId`, `case_party.role`, `user.role`.
- `build_verified_schema(tables)` — for each table, emit `=== VERIFIED COLUMNS: \`table\` ===` block with live columns + types + key info + nullability. Then check `_COMMONLY_HALLUCINATED.get(table)`, list the negatives ("WARNING: `case` does NOT have columns: ...; DO NOT use these column names"), and prepend "--- LIVE SCHEMA (verified via SHOW COLUMNS) ---" header.
- `schema_verifier_node(state)` — wraps the builder; enriches `state['schema_context']` by prepending the verified block; emits agent_trace with negatives_count.

Architecture intent (V5+): **pre-emptive hallucination prevention** — surface known-bad column names with explicit "DO NOT use" warnings before the LLM writes SQL.

### V6 (+5 157 B = +135 % vs V5+; 9 003 B)
Docstring: *"V6 improvements over V5+: 1. Proactive column suggestion via Levenshtein distance. 2. Schema diff detection against cached snapshot. 3. Index awareness — SHOW INDEX information for SQL Writer. 4. Column usage frequency tracking."*

Added:
- **Levenshtein column suggestion** (`_levenshtein(s1, s2)` + `suggest_column(hallucinated, table)`): if the LLM mentions a column that doesn't exist, find the closest real column (max distance 3). When `_COMMONLY_HALLUCINATED` flags a negative, the block also emits `SUGGESTION: Instead of 'foo', did you mean 'foobar'?`.
- **Schema diff detection** (`_load_schema_snapshot` / `_save_schema_snapshot` / `_detect_schema_diff(table, current_cols)`): persist live column lists to `data/schema_snapshot.json`; on next call, diff current SHOW COLUMNS against snapshot, emit `⚠ SCHEMA CHANGES DETECTED:` header listing added/removed columns. Auto-updates the snapshot on every call.
- **Index awareness** (`_fetch_indexes(table)` calling `SHOW INDEX FROM <table>`, per-process cache `_index_cache`): mark indexed columns with `(INDEXED)` annotation; emit `INDEXED columns: ...` + `TIP: Use indexed columns in WHERE clauses for better performance.` per table.
- **Column usage frequency** (`_load_column_usage()` reading `data/column_usage.json`): mark columns with `(frequently used (Nx))` if usage ≥ 10. **NOTE: nothing in V6→V10 ever writes to `column_usage.json`.** Same dead-on-arrival pattern as `data/table_cooccurrence.json` in schema_mapper (which Node 4 removed). The annotation never fires.

`_COMMONLY_HALLUCINATED` dict modestly expanded (`case_party.role` added). Otherwise identical to V5+'s curated list.

### V7, V8, V9 — byte-identical to V6 (9 003 B)
Zero changes. The agent wasn't touched as ChromaDB came + went, function-calling was introduced, or the runtime verifier was added.

### V10 (−333 B = −4 % vs V6; 8 670 B)
Docstring: *"V10 — removed the static `_COMMONLY_HALLUCINATED` dict (and its dead 'WARNING: table does NOT have columns' code path). Hallucinated columns are now caught at runtime via the `verify_sql_executes` tool — it dry-runs EXPLAIN on the read replica and the actual database error gets routed to the debugger."*

Changes:
- **`_COMMONLY_HALLUCINATED` dict + dead code path removed** (Node 2/3 cleanup pass).
- **Architecture shift:** pre-emptive negatives → reactive verification. V5+/V6 surfaced hand-curated "DO NOT use this column" warnings; V10 lets the LLM try, catches errors via `verify_sql_executes` EXPLAIN dry-run, routes to debugger.
- Levenshtein `suggest_column` retained as a public helper but **has no caller in V10** (it was only used inside the `_COMMONLY_HALLUCINATED` negative path that was removed). Verified via grep — zero call sites in agents/, core/, utils/. Latent dead code, parallel to the cooccurrence/RRF situation Node 4 cleaned in schema_mapper.
- Schema-diff detection, index awareness, column-usage annotation all retained and still functional (index awareness is the most valuable — surfaces "INDEXED columns: ..." in the schema_context that Node 4 just re-wired into the LLM prompt).

### Cross-version feature matrix (verifier)

Legend: ✅ active and functional · ⚠️ code present but input never written → silent no-op · ❌ removed · (blank) not applicable

| Feature | V1-V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Live `SHOW COLUMNS` per table | | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Per-process column cache | | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `_COMMONLY_HALLUCINATED` hand-curated negatives | | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ removed Node 2/3 |
| `suggest_column` (Levenshtein) function defined | | | ✅ | ✅ | ✅ | ✅ | ✅ (but no callers in V10) |
| `suggest_column` actually called | | | ✅ | ✅ | ✅ | ✅ | ❌ no callers since Node 2/3 |
| Schema diff vs `data/schema_snapshot.json` | | | ✅ | ✅ | ✅ | ✅ | ✅ |
| `SHOW INDEX` + `INDEXED columns:` annotation | | | ✅ | ✅ | ✅ | ✅ | ✅ |
| Column-usage frequency annotation (`data/column_usage.json`) | | | ⚠️ (file never written in any version) | ⚠️ | ⚠️ | ⚠️ | ⚠️ |
| Reactive verification via `verify_sql_executes` (sql_writer tool) | | | | | ✅ (V8 introduced MCP tool) | ✅ | ✅ |

---

## 3. `sql_validator.py` evolution (the column-existence path is the schema-catalog consumer)

| Version | Size | What changed |
|---|---|---|
| V1/V2/V3/V4 | 3 705 B | Compact SQL validator. SELECT-only check + permitted_tables enforcement. No column-existence check yet. |
| V5+ | 6 369 B (+72 %) | Added column-existence check — for each `table.column` reference in the SQL, look it up in `catalog["tables"][table].columns`. Warn on misses. |
| V6 | 10 139 B (+59 %) | Added role-permission enforcement (reject unauthorized tables) + cost-estimate heuristic. |
| V7/V8/V9 | 10 139 B | Byte-identical to V6. |
| V10 | 10 885 B (+7 %) | Minor updates from Node 2/3 cleanup — docstring + helper tweaks. Core column-validation logic unchanged. |

Field usage of root `schema_catalog.json` in V10 (grep-confirmed):
- `catalog["tables"]` — top-level dict, table names as keys
- `catalog["tables"][name]["columns"]` — list of `{name, type, ...}`; sql_validator pulls `c["name"]` (set membership) and `c["type"]` (cost-estimate typing)

No reference to `foreign_keys` or `sample_values` in sql_validator. Just columns.

---

## 4. `utils/join_graph.py` (stable across all 8 versions)

Field usage of root `schema_catalog.json`:
- `catalog["tables"]` — top-level dict
- `catalog["tables"][name]["foreign_keys"]` — list of `{column, references_table, references_column}`
- Builds bidirectional graph: for each FK, adds forward edge `table.local_col → ref_table.ref_col` AND reverse edge `ref_table.ref_col → table.local_col`.

Exposes `get_join_path(a, b)` (BFS shortest path) + `get_join_context(tables)` (per-pair JOIN suggestions, max 2 hops) + `get_graph_stats()`.

No reference to `columns`, `sample_values`, or any other field. Purely FK-driven.

---

## 5. `agents/schema_mapper.py` consumer of root catalog (Node 4 baseline)

After Node 4's cleanup, schema_mapper reads root `schema_catalog.json` for:
- `catalog["tables"]` — top-level dict iteration
- `catalog["tables"][name]["columns"]` — for BM25 doc text (col name + type)
- `catalog["tables"][name]["foreign_keys"]` — for BM25 doc text (FK relationships)
- `catalog["tables"][name]["sample_values"]` — for BM25 doc text (up to 4 cols × 3 values each)

The `sample_values` field is unique to root — neither the V10 Prisma file nor any other source has it. It's important for BM25 ranking because user queries often mention actual values (e.g., "UHC cases", "Capitol Bridge payouts") that match sample data.

---

## 6. The dual-path: when + why it emerged

### Until V9: single source
All consumers (schema_mapper, schema_verifier, sql_validator, join_graph) read root `schema_catalog.json`. One file, one shape, one generator (`analyze_db.py` running against MySQL staging). Stale after Apr 9 but stable.

### V10 (May 15): second file introduced
The new `local/scripts/build_knowledge/` pipeline added `03_extract_schema.py` which parses IDRE's Prisma schema (`local/idre/prisma/schema.prisma`) and emits `knowledge/v10/schema_catalog.json` with a different shape:

```json
{
  "idre_git_sha": "2232169ef8dc",
  "models": [
    {"model": "Case", "table_name": "case", "columns": [{"name": "id", "type": "String", "optional": false, "is_list": false, "attributes": "@id @default(cuid())"}, ...]},
    ...
  ],
  "enums_inline": [...],
  "model_count": 53,
  "enum_count": ...
}
```

Sole consumer: `tools/idre_tools.py:get_table_schema(table_name)` — the in-process LLM tool that sql_writer calls via Gemini function-calling. Returns the matching model as JSON or "Table not found. Available: ..." with the table-name list.

### Why both files exist (information they uniquely carry)

| Information | Root file (MySQL-derived) | v10 file (Prisma-derived) |
|---|:-:|:-:|
| Table list | 44 (stale Apr 9 snapshot) | 53 (fresh Prisma — adds 9 new tables) |
| MySQL column types (`varchar(191)`, `datetime(3)`) | ✅ | ❌ (Prisma types like `String @db.VarChar(191)`) |
| Foreign keys (structured) | ✅ | ❌ (only as `@relation(...)` text in `attributes` field) |
| Sample values per column | ✅ | ❌ |
| Prisma attributes (`@id`, `@default(cuid())`, `@unique`) | ❌ | ✅ |
| IDRE git SHA the schema came from | ❌ | ✅ |
| Optional / is_list flags | ❌ | ✅ |

Each file has data the other doesn't. They're not redundant; they're complementary in the worst way — both incomplete.

### Consumer split

| Consumer | Reads | Could read v10 file instead? |
|---|---|---|
| `agents/schema_mapper.py` | root: tables, columns, FKs, sample_values | No — needs FKs + samples |
| `agents/schema_verifier.py` | nothing on disk (live `SHOW COLUMNS`) | n/a (always fresh) |
| `agents/sql_validator.py` | root: tables, columns (name + type) | Yes — only needs column names + types |
| `utils/join_graph.py` | root: tables, foreign_keys | No — needs structured FKs |
| `tools/idre_tools.py:get_table_schema` | v10: models | No — needs Prisma attributes |

Three of five consumers strictly need root-file information (FKs + samples). One (sql_validator) could use either. One (get_table_schema) strictly needs v10-file information (Prisma attributes for LLM-side schema reasoning).

---

## 7. Dead code surface (parallel to Node 4)

Same pattern as Node 4's cooccurrence/RRF: helper functions defined but no live callers.

| Item | Where | Status |
|---|---|---|
| `suggest_column(hallucinated, table)` | `agents/schema_verifier.py` (V10) | Defined, no callers. Was the helper for the `_COMMONLY_HALLUCINATED` SUGGESTION line that Node 2/3 deleted. Same vintage as the Node 4 deletions. |
| `_load_column_usage()` + the `frequently used (Nx)` annotation | `agents/schema_verifier.py` (V10) | Code present, input file `data/column_usage.json` never written by any version. Silent no-op since V6. Same pattern as `_load_cooccurrence` was. |

Neither blocks Node 5's primary scope, but both should be cleaned up in the Node 5 verifier deepdive — they're the same vintage as the Node 4 removals.

---

## 8. Surprises

- **`suggest_column` has been orphaned since Node 2/3 (not Node 4).** I assumed Node 2/3's "cleanup pass" only touched docstrings/labels. Actually it removed the entire `_COMMONLY_HALLUCINATED` flow, which made `suggest_column` orphan. Same vintage as the cooccurrence dead code Node 4 just removed.
- **Column-usage tracking has been dead-on-arrival since V6.** Same pattern as `save_cooccurrence` — defined but no producer. `data/column_usage.json` has never existed on disk in any version.
- **Root `schema_catalog.json` hasn't been regenerated in 6+ weeks.** Same 308 331 bytes since Apr 9. Production Prisma is now 9 tables ahead. Any query about `external_dispute` or `cms_polling_run` will misroute via schema_mapper because those tables aren't even in the BM25 corpus.
- **`analyze_db.py` works** — `--help` runs cleanly, MySQL connection works (proven by Day 9 baseline). The reason root file is stale isn't broken tooling; it's nobody re-ran it after `cms_polling_run` etc. were added to Prisma.
- **The V10 knowledge pipeline has no FK extraction step.** `03_extract_schema.py` parses Prisma `model` blocks for fields + attributes but doesn't structure relations into a `foreign_keys` list. Building a "regen root from Prisma" path would require extending this pipeline.

---

## 9. What Node 5 needs to decide

1. **Unify or formalize?** Three designs already sketched (Section §10 of the eventual architecture-options doc): regenerate root from Prisma, extend v10 file with FKs+samples, adapter layer on top of v10. Picking the right one depends on whether we want to retire the root file or keep it.
2. **Refresh root catalog?** Cheapest single fix — re-run `analyze_db.py` against staging to get the 9 missing tables. Doesn't unify but fixes the most visible bug (queries about new tables misroute).
3. **Clean up Node-4-vintage dead code in schema_verifier?** Same pattern as Node 4's schema_mapper. Drop `suggest_column` + the `_load_column_usage` / "frequently used" annotation. Low risk, parallel to Node 4 Task 1.
4. **Column-level RBAC** — flagged in Node 4's deferred list and in the Code Review .docx. Verifier is the natural enforcement point if we go that direction.
5. **Schema drift detection** — currently writes `data/schema_snapshot.json` on every call. Worth keeping (catches IDRE schema changes silently introduced upstream). No work needed; just confirm it's documented in `data/README.md` (it is — Node 4 added the row).

End of Node 5 history audit.
