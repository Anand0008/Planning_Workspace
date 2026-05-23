# Node 5 — Architecture Decision: Schema Verifier Cleanup + Schema Catalog Dual-Path Resolution

**Date:** 2026-05-20
**Trigger:** Carrying forward from Node 4 — schema_catalog dual-path was explicitly deferred to Node 5. Plus same-vintage dead code in `schema_verifier.py` (`suggest_column` orphan + `column_usage.json` no-op) parallel to Node 4's schema_mapper cleanup.
**Scope:** `agents/schema_verifier.py` (dead-code + per-column-RBAC consideration), `schema_catalog.json` (root) + `knowledge/v10/schema_catalog.json` (Prisma) — pick one unification design and ship it, refresh stale data.

History audit: `local/docs/superpowers/reports/2026-05-20-node5-history-summary.md` (read that first).

**No quantitative accuracy claims in this doc.** Per `project_v10_test_framework_flaws` memory + V10 spec §1, pre-V10 test numbers are tainted. Architectural reasoning only.

---

## 1. The two problems

### Problem A — schema_verifier dead code (Node-4-vintage)

History audit §7 confirmed two latent orphans in `agents/schema_verifier.py`:
- `suggest_column(hallucinated, table)` — Levenshtein nearest-column suggester. Was called inside the `_COMMONLY_HALLUCINATED` SUGGESTION line that Node 2/3 cleanup removed. Now defined with zero callers (grep-confirmed: no hits in `agents/`, `core/`, `utils/`).
- `_load_column_usage()` + the `frequently used (Nx)` annotation in `build_verified_schema`. Reads `data/column_usage.json` — file has never existed on disk in any version; nothing writes to it. Silent no-op since V6. Same dead-on-arrival pattern as `save_cooccurrence` in schema_mapper (which Node 4 just removed).

Both are low-risk deletions, parallel to Node 4 Task 1.

### Problem B — schema_catalog dual-path

Root `schema_catalog.json` (308 KB, MySQL-derived) has FKs + sample values that 3 of 5 consumers need. V10's `knowledge/v10/schema_catalog.json` (218 KB, Prisma-derived) has the freshest 53-model list + Prisma attributes that the LLM-side `get_table_schema` tool needs. Neither file is complete; they coexist for complementary information. Plus the root file is **stale by 6+ weeks** — 9 production tables (external_dispute, cms_polling_run, etc.) aren't in it.

Three architecturally distinct unifications are possible. Each preserves all five consumers' information needs. Differences are in blast radius, who owns the canonical source, and how stale-detection works.

---

## 2. Unification designs — options laid out

### Design A — Regenerate root from Prisma + MySQL probe

**Mechanism:** Extend `local/scripts/build_knowledge/03_extract_schema.py` to ALSO produce a root-shape catalog. Parse Prisma for the table list + columns (already done) + extract `@relation(...)` into structured `foreign_keys`. One-time MySQL probe for `sample_values` per column. Write both:
- `knowledge/v10/schema_catalog.json` (Prisma shape, unchanged) — for `get_table_schema` tool
- `schema_catalog.json` at repo root (existing V8 shape, refreshed) — for schema_mapper / sql_validator / join_graph

Consumers don't change. Both files coexist but both regenerate from a single source-of-truth pipeline (Prisma + a periodic MySQL sample probe).

**Pros**
- Pre-LLM agents (`schema_mapper`, `schema_verifier`, `sql_validator`, `join_graph`) keep their current `{tables: {...}}` contract — zero refactor risk to load-bearing code.
- Both files are kept fresh by the same pipeline (`run_all.py`). No drift between them.
- Root file's `sample_values` survive — schema_mapper's BM25 doc text stays high-signal.
- Easy to validate: regenerate, diff old-vs-new root file, confirm 53 tables appear.

**Cons**
- Pipeline complexity grows: Prisma `@relation()` parsing isn't trivial (forward/back refs, named relations, `onDelete`/`onUpdate` modifiers). Probably 100-200 lines of new parsing logic in step 03.
- Sample-values probe needs MySQL access at knowledge-pipeline time (currently steps 03/04 don't connect to MySQL — only step 06 validation does).
- Two files on disk forever — operationally clear (both regenerated together) but visually still "dual."
- Net effort: 1-2 days for the pipeline extension + validation.

### Design B — Extend v10 file with FKs + samples, refactor consumers

**Mechanism:** Extend `03_extract_schema.py` to add `foreign_keys` and `sample_values` into the Prisma-shape output. Refactor all five pre-LLM consumers (`schema_mapper`, `sql_validator`, `join_graph` — plus the LLM tool `get_table_schema` which already reads it) to consume the v10/ file. Delete root `schema_catalog.json` and `analyze_db.py`.

**Pros**
- True single source of truth — one file, one shape, one consumer contract.
- Removes 8 KB of `analyze_db.py` + 308 KB of stale root catalog.
- Prisma-driven means the catalog tracks schema changes the moment IDRE merges them (next pipeline run).

**Cons**
- 5 files change (schema_mapper.py, sql_validator.py, join_graph.py, plus their tests, plus the pipeline). Bigger blast radius than A.
- All pre-LLM agents have to deal with Prisma column types (`String @db.VarChar(191)`) which don't trivially round-trip to MySQL types — sql_validator's cost-estimate would need a Prisma→MySQL type mapper.
- `join_graph.py` is byte-identical across 8 generations — touching it carries the highest "if it ain't broke" cost.
- Net effort: 2-3 days. More test coverage required (the refactor changes load-bearing code paths).

### Design C — Adapter layer (read v10/, shim to legacy shape)

**Mechanism:** New `utils/schema_catalog.py` module with `load_catalog()` that reads `knowledge/v10/schema_catalog.json` and adapts it on-the-fly to the legacy `{tables: {<name>: {columns, foreign_keys, sample_values}}}` shape (returning empty FK lists + empty samples for now). Refactor schema_mapper, sql_validator, join_graph to call `load_catalog()` instead of opening the JSON directly. Delete root `schema_catalog.json` and `analyze_db.py`.

**Pros**
- Single source of truth (v10 file) — root file deleted.
- One central location (`utils/schema_catalog.py`) holds all knowledge of catalog shapes — future schema changes update one file.
- The adapter is testable in isolation (give it a v10-shape JSON, assert it returns the right legacy shape).

**Cons**
- **`foreign_keys` and `sample_values` are lost.** Prisma file doesn't have FKs (only `@relation()` text in attributes). Without parsing those, `join_graph` returns empty graphs and schema_mapper's BM25 doc text loses sample_values + FK info. Major signal loss for the agents that need it most.
- Could be patched by ALSO running an FK extractor + sample probe at pipeline time (essentially: do the work Design A does, but stick the output inside the v10 file). At that point Design C ≈ Design B with an adapter.
- Adapter adds runtime overhead (transform on every load) — minor at ~50 KB.
- Net effort: 1-2 days IF we accept lossy FKs/samples; 2-3 days if we backfill them (which makes it Design B in disguise).

### Design D (minimal) — Just refresh root + clean up dead code, defer unification

**Mechanism:** Re-run `analyze_db.py` against staging to refresh root `schema_catalog.json` to the current 53-table Prisma state. Clean up the Node-4-vintage dead code in `schema_verifier.py`. Document the dual-path situation as a known acceptable cost. Don't unify.

**Pros**
- Lowest effort: ~2 hours total.
- Lowest risk: regenerating a file the existing pipeline knows how to generate.
- Fixes the most user-visible bug (queries about new tables misroute).
- Defers the unification debate until a forcing function emerges (e.g., monthly schema changes that drift become a maintenance burden).

**Cons**
- Two files forever; "stale root" risk returns the moment IDRE adds a 54th table.
- Doesn't solve the underlying maintenance problem — it kicks the can.
- `analyze_db.py` needs MySQL credentials + a successful run — not always possible in offline environments.

### Design E (compose) — Design D first, then Design A later

**Mechanism:** Apply Design D now (refresh + dead code) to unblock the immediate stale-data problem. Schedule Design A (Prisma+probe-driven root regen pipeline) as a Phase 5 follow-up when the dev cycle allows.

**Pros**
- Immediate value (stale root fixed) + roadmap clarity (Prisma-driven regen is the right long-term answer).
- Each step is small and validatable.

**Cons**
- "Schedule for later" risk — Phase 5 may slip indefinitely.
- Net effort grows to D + A over time.

---

## 3. Tradeoff matrix

| | A (regen root from Prisma+probe) | B (extend v10, refactor consumers) | C (adapter, lossy FKs/samples) | D (refresh root only, defer) | E (D now, A later) |
|---|---|---|---|---|---|
| Single source of truth | ❌ two files (same source) | ✅ one file | ✅ one file | ❌ two files | ❌ two files (long-term ✅) |
| Pre-LLM agents unchanged | ✅ | ❌ refactor | ⚠️ small refactor (adapter call) | ✅ | ✅ |
| FK graph survives | ✅ | ✅ | ❌ unless backfill | ✅ | ✅ |
| Sample values survive | ✅ | ✅ | ❌ unless backfill | ✅ | ✅ |
| New tables surface fast | ✅ (next pipeline run) | ✅ | ✅ | ❌ (manual re-run) | ⚠️ (D phase: manual; A phase: auto) |
| Effort estimate | 1-2 days | 2-3 days | 1-2 days (lossy) / 2-3 (backfill) | ~2 hours | ~2 hours now + 1-2 days later |
| Blast radius | low (pipeline only) | high (5 modules + tests) | medium (1 new module + 3 callers) | minimal | minimal now |
| Reversibility if wrong | easy (revert pipeline change) | hard (5 modules changed) | medium | trivial | trivial now, easy later |

---

## 4. The recommendation

**Adopt Design E — D now, A later.**

### Why D now
1. **Immediate user-visible fix.** Root file is 6 weeks stale; production has 9 new tables. Any query about those tables silently misroutes today. A 2-hour pipeline re-run closes the gap.
2. **Parallel-with-Node-4 cleanup pattern.** Same vintage dead code in `schema_verifier.py` (`suggest_column` orphan + `column_usage.json` no-op) is begging to be cleaned with the same TDD pattern as Node 4 Task 1.
3. **Low risk, validatable.** Re-running `analyze_db.py` is well-trodden (it generated the current root file). The dead-code removal mirrors Node 4 Task 1's structure exactly.
4. **No big architectural commitment.** D doesn't paint us into a corner — A/B/C all remain viable later. D's regenerated root is the same shape as today's, so the unification design space is unchanged after we apply D.

### Why A later (not B or C)
- **B requires touching `join_graph.py`** which has been byte-identical across 8 generations. The maintenance cost of touching truly stable code is high — there's no signal it's wrong, and the refactor benefit (single file) is modest.
- **C loses FKs + sample values** unless we backfill them, at which point C ≈ B. The "lossy adapter" path defeats the value the pre-LLM agents extract from the root file.
- **A keeps both files but unifies their source.** That is, both files are still on disk, but both come from one pipeline run (Prisma parse + MySQL probe). Operationally clean: one knob to refresh, two outputs.

### Why not just D-forever
The maintenance burden of manual re-runs is real. Every IDRE schema change requires (a) someone notices, (b) someone has MySQL credentials, (c) someone runs `analyze_db.py`, (d) someone commits the regenerated 308 KB file. Easy to forget; we forgot for 6 weeks. Design A makes regeneration part of the standard knowledge pipeline (`run_all.py`) — same place `business_logic.json` and `enum_catalog.json` already refresh from.

### What Design E means concretely

| Phase | Action |
|---|---|
| Node 5 now (this plan) | (1) Re-run `analyze_db.py` against staging, commit refreshed root `schema_catalog.json`. (2) Remove `suggest_column` + `_load_column_usage` + "frequently used" annotation from `agents/schema_verifier.py`. (3) Add regression tests for both. (4) Document Design A as the chosen future direction in `data/README.md`. |
| Phase 5 follow-up (deferred) | Extend `local/scripts/build_knowledge/03_extract_schema.py` with FK extraction from Prisma `@relation()` text + sample-values MySQL probe. Add a step that ALSO emits the root-shape catalog. Wire into `run_all.py`. Retire manual `analyze_db.py` runs. |

---

## 5. Out of scope for Node 5 (and where they go)

| Concern | Where it goes |
|---|---|
| Column-level RBAC enforcement (Code Review .docx flagged: `column_restrictions: {}` for all roles) | Future "RBAC hardening" phase — schema_verifier is the natural enforcement point because it sees live SHOW COLUMNS, but the rule source (`config/access_control.json`) and the validator gate (`sql_validator.py`) also touch it. Bigger cross-cutting change than Node 5 scope. |
| Schema-drift alerting (currently silent — emits "SCHEMA CHANGES DETECTED" in agent_trace but no notification) | OTel tracing already in place; could add a span attribute. Out of scope for Node 5. |
| `analyze_db.py` cleanup (some dead-paths probably) | Touched in Phase 5 (Design A) when we refactor the pipeline. Don't touch now. |
| The "knowledge_git_sha" provenance (v10 file has it; root doesn't) | After Design A regenerates root from Prisma, both files can share the same `idre_git_sha` field. Nice-to-have, not blocking. |

---

## 6. Top-line summary

- **Two problems:** dead code in `schema_verifier.py` (Node-4-vintage) + stale-and-dual `schema_catalog.json` (intentional split since V10, but root is 6 weeks stale).
- **Pick Design E (D now, A later):** refresh root file + clean dead code in this Node 5 plan; schedule Prisma+probe-driven pipeline regeneration as a Phase 5 follow-up that makes refreshing routine.
- **Why not B or C alone:** B touches stable code (`join_graph.py`) for modest benefit; C loses critical FK/sample data unless we backfill (at which point it's just B-with-extra-steps).
- **Effort:** ~2 hours for Node 5 (refresh + dead code + tests + docs). Phase 5 follow-up later.

End of Node 5 architecture decision.
