# Node 4 — Historical Deepdive Plan (Schema Mapper + Platform Context)

**Status:** Plan only — execute in fresh session
**Methodology:** New V5+ → V10 historical investigation pattern (see `local/docs/superpowers/reports/2026-05-20-deepdive-handover.md` §2)

---

## Goal

Decide what to do with schema_mapper.py + platform_context_agent.py + knowledge_base.py + the dual schema_catalog.json paths — with full historical context from V5+ → V6 → V7 → V8 → V9 → V10 informing the decision.

## Pre-work — historical investigation (BEFORE any V10 diffs)

### Phase 1 — Spawn an Explore subagent

Spawn a subagent with this exact prompt:

```
You are auditing the evolution of the schema_mapper + platform_context
agents across 5 generations of the IDRE reports bot.

Read these files in each version (one file from each path if it exists):

Per-version paths to read:
- <HOME>/Downloads/final idre reports bot/agents/schema_mapper.py
- <HOME>/Downloads/v6_reports_bot/agents/schema_mapper.py
- <HOME>/Downloads/v7_reports_bot/agents/schema_mapper.py
- <HOME>/Downloads/v8_reports_bot/agents/schema_mapper.py
- <HOME>/Downloads/v9_reports_bot/agents/schema_mapper.py
- <HOME>/Downloads/v10_reports_bot/agents/schema_mapper.py

Same for: platform_context_agent.py, knowledge/knowledge_base.py,
utils/join_graph.py, schema_catalog.json (root), and any
knowledge/data/ contents in each version.

For each version, report:
1. What the file did (1-3 sentence summary)
2. What functions existed; which were called vs orphaned
3. What input files it expected; which actually existed on disk
   (use `ls` to check)
4. Whether the agent was functional or already partially dead

Then a CROSS-VERSION TABLE showing for each major feature:
- "vector embeddings"
- "BM25 ranking"
- "cooccurrence boost"
- "RRF merge"
- "platform_rules.json input"
- "file_summaries.json input"
- "TABLE_DESCRIPTIONS hardcoded list"
- "schema_catalog.json path (root vs knowledge/v10/)"

For each feature, mark V5+/V6/V7/V8/V9/V10 with:
- ✅ "Active + functional"
- ⚠️ "Code present, input file missing → silent no-op"
- ❌ "Removed entirely"

Then a final RECOMMENDATIONS section answering:
- For each piece of V10 dead code, which version introduced it and which
  version broke it?
- Is `platform_context_agent` retire-worthy or repurpose-worthy?
- Is `knowledge_base.py` retire-worthy or repurpose-worthy?
- Should `_rrf_merge` / `save_cooccurrence` / `_boost_cooccurring`
  be removed, given their full history?
- Should the dual schema_catalog.json paths be unified, and if so,
  to which shape?

Write to: <HOME>/Downloads/local/docs/superpowers/reports/
2026-future-node4-history-summary.md

Cap at 2500 words. Don't paste raw code; abstract to behavior + decisions.

When done, reply with one line: "WROTE: <path>"
```

### Phase 2 — Read the subagent's report

Reads the generated `2026-future-node4-history-summary.md`. Now has full V5+ → V10 context.

### Phase 3 — Apply V10 cleanup informed by history

Concrete diffs proposed in the Node-4 audit (from the deferred session) — but reconsidered in light of the history report:

**Likely-to-confirm decisions:**
- Drop `_rrf_merge` if confirmed never-called since V8 (likely outcome)
- Drop `save_cooccurrence` + `_load_cooccurrence` + `_boost_cooccurring` if confirmed never functional in V10
- Remove `platform_context_agent` from pipeline if confirmed dead since V8 RAG removal
- Delete or repurpose `knowledge_base.py` based on whether V10's `business_logic.json` could feed it

**Need-history-to-decide:**
- Whether to unify schema_catalog paths now, or hold pending the next knowledge-pipeline run
- Whether `TABLE_DESCRIPTIONS` was always hardcoded or has structured history that justifies keeping inline

## Specific V10 issues to address in Node 4 (carried over from deferred audit)

| # | Issue | Severity |
|---|---|---|
| 1 | Dual `schema_catalog.json` paths with different shapes — pre-LLM agents read root V8-era file, LLM-side tool reads knowledge/v10/ V10 file | 🔴 |
| 2 | `data/table_cooccurrence.json` doesn't exist; `save_cooccurrence` never called; `_boost_cooccurring` permanent no-op | 🔴 |
| 3 | `_rrf_merge` in schema_mapper.py:144 — no callers (vestigial V6 vector+BM25 merge) | 🔴 |
| 4 | `platform_context_agent.py` loads V7 RAG inputs that V10 retired — runs concurrently in ThreadPool for nothing | 🔴 |
| 5 | `TABLE_DESCRIPTIONS` dict hand-maintained 29 tables in schema_mapper.py source | 🟠 |
| 6 | `knowledge_base.py` loaders all return empty (V7 RAG inputs gone) | 🟠 |
| 7 | `join_graph.py` uses same wrong root schema_catalog path | 🟠 |
| 8 | `get_relevant_tables` doesn't return scores (Risk R2 from OTel handoff) | 🟡 |
| 9 | `_boost_cooccurring` called twice per query (in `get_relevant_tables` and in node) | 🟡 |

## Proposed diffs (from deferred Node 4 audit — to reconsider in fresh session)

| Diff | Description |
|---|---|
| 1 | New `utils/schema_catalog.py` with `load_catalog()` reading `knowledge/v10/schema_catalog.json` + `_adapt_v10_to_legacy()` shim returning the legacy `{tables: {}}` shape. Update schema_mapper / sql_validator / join_graph to import from this single source. |
| 2 | Delete `_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`, `COOCCURRENCE_PATH` from schema_mapper. |
| 3 | Remove `platform_context_agent` from orchestrator; replace `_parallel_schema_and_context` with direct `schema_mapper_node` call. |
| 4 | Decide on `knowledge_base.py`: delete file, or repurpose against `knowledge/v10/business_logic.json`. |
| 5 | Expose BM25 scores in `get_relevant_tables` return type + OTel span attribute. |
| 6 | New tests: `tests/test_schema_catalog.py` (V10→legacy adapter), `tests/test_schema_mapper.py` (BM25 + intent regex + dynamic K). |

## Definition of done for Node 4

- Historical V5+ → V10 report written
- Schema_catalog path unification decided (apply or defer with documented reason)
- Dead code removed (cooccurrence, RRF) — confirmed truly dead via history
- platform_context removed OR repurposed (decision documented)
- knowledge_base.py removed OR repurposed (decision documented)
- ≥6 new unit tests
- All existing tests still pass (currently 65/65)
- Per-node report at `local/docs/superpowers/reports/<DATE>-node4-schema-mapper-applied.md`
- Memory entry at `project_node4_schema_mapper.md`
- MEMORY.md index updated

## Estimated effort in fresh session

- Phase 1 subagent: 15 min wall time, ~150K tokens in subagent's context
- Phase 2 user-decision: 5 min
- Phase 3 V10 diffs + tests + doc: 60-90 min
- Total: ~2 hours, comfortable on a fresh context budget
