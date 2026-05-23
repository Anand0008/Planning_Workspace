# Schema Mapper + Platform Context — V5+ → V10 Historical Audit

**Date:** 2026-05-20
**Scope:** `agents/schema_mapper.py`, `agents/platform_context_agent.py`, `knowledge/knowledge_base.py`, `utils/join_graph.py`, and every input file each version expects.
**Method:** Read all 6 versions (V5+ / V6 / V7 / V8 / V9 / V10) on disk. File sizes + MTIMEs recorded via `ls -la`. Function-call lineage confirmed via `grep` across each version's tree.

This report drives concrete V10 surgery in Node 4. Findings are evidence-backed — every claim has a file path, byte count, or grep result behind it.

---

## 1. Per-version narrative

### V5+ (`final idre reports bot/`, Apr 9-22)

- **schema_mapper.py (13 360 B):** Pure ChromaDB vector search using `sentence-transformers all-MiniLM-L6-v2` (~90 MB local model, downloaded once). Constant `TOP_K = 6`. `_get_collection()` builds a Chroma collection `schema_tables_v4` from `schema_catalog.json["tables"]`. `_detect_intent_tables()` exists (org-name / person / dispute-num / payment / NIP-IP regexes) and is applied in `schema_mapper_node`. **TABLE_DESCRIPTIONS: 31 entries.** No BM25, no RRF, no cooccurrence, no dynamic K, no query decomposition.
- **platform_context_agent.py (4 204 B):** Loads `platform_rules` via `knowledge_base.get_platform_context_for_query()` + `file_summaries` via `search_by_concepts()`. Emits a single trace entry. **No staleness check, no confidence markers, no section pruning.** Concept-extraction (`_extract_query_concepts`) already present.
- **knowledge/knowledge_base.py (7 409 B):** `lru_cache` loaders for `platform_rules.json`, `file_summaries.json`, `module_keywords.json`, `repo_map.txt`; `search_by_concepts`, `get_files_for_module`, `get_api_routes`, `get_report_files`, `get_platform_context_for_query`. All loaders return populated data because the input files exist.
- **utils/join_graph.py (4 128 B):** Bidirectional FK graph from root `schema_catalog.json`. **Byte-identical across every subsequent version.**
- **schema_catalog.json (root, 308 331 B):** Shape `{database, host, analyzed_at, table_count, tables:{}, join_graph:[]}`. 44 tables. Same file (same SHA) shipped forward verbatim through V10.
- **knowledge/data/ input files (sizes from `ls -la`):**
  - `platform_rules.json` 15 589 B ✅
  - `file_summaries.json` 851 575 B ✅
  - `module_keywords.json` 17 192 B ✅
  - `repo_map.txt` 89 819 B ✅
  - `report_reference_cards.json` — absent
- **`data/table_cooccurrence.json`** — absent.
- **Verdict:** schema_mapper fully functional (vector search live). platform_context fully functional (every input populated, lookups return data).

### V6 (`v6_reports_bot/`, Apr 24-26)

- **schema_mapper.py (17 978 B, +35 % vs V5+):** Hybrid retrieval. `_bm25_score` + `_bm25_rank` introduced. `_rrf_merge(vector_ranked, bm25_ranked)` introduced AND called from `get_relevant_tables` (vector⊕BM25 fusion). `_compute_dynamic_k` introduced (3/5/6/8 based on word count + connector density). `_load_cooccurrence` + `_boost_cooccurring` + `save_cooccurrence` + `COOCCURRENCE_PATH` introduced; `_boost_cooccurring` called once from `schema_mapper_node`. `_decompose_query` (split on AND/comma) introduced. ChromaDB still active. **TABLE_DESCRIPTIONS: 31 entries (unchanged).**
- **platform_context_agent.py (6 243 B, +49 % vs V5+):** V6 added **staleness check** (`_check_data_staleness` — flags files older than 7 days), **confidence markers** (`_add_confidence_markers` — slaps `[confidence: 0.9 — code-derived]` etc onto sections), **section pruning** (`_prune_context` + `_score_section_relevance` — keep top-3 sections by query/table overlap), and version-aware tagging. trace status now distinguishes `warn` for stale-data warnings.
- **knowledge/knowledge_base.py (7 409 B):** Byte-identical to V5+.
- **utils/join_graph.py (4 128 B):** Byte-identical to V5+.
- **schema_catalog.json (root, 308 331 B):** Byte-identical to V5+.
- **knowledge/data/:** All four RAG inputs present, sizes identical to V5+.
- **`core/orchestrator.py`:** `_parallel_schema_and_context` ThreadPoolExecutor wrapper introduced. From V6 onward schema_mapper + platform_context run concurrently.
- **`data/table_cooccurrence.json`** — absent.
- **Verdict:** schema_mapper fully functional. platform_context fully functional. RRF live (had a caller). Cooccurrence boost ran but was a **no-op from day one** because `save_cooccurrence` had no callers (`grep -rn 'save_cooccurrence('` across the V6 tree returns only the definition).

### V7 (`v7_reports_bot/`, Apr 29)

- **schema_mapper.py (18 029 B, ≈V6):** Only meaningful change: embedding model swap. `EMBEDDING_MODEL = "jinaai/jina-embeddings-v2-base-code"` with `trust_remote_code=True`. All BM25/RRF/cooccurrence/dynamic-K/decomposition logic preserved. **TABLE_DESCRIPTIONS: 31.**
- **platform_context_agent.py (6 243 B):** Byte-identical to V6.
- **knowledge/knowledge_base.py (10 772 B, +46 % vs V6):** V7 added three functions: `load_report_reference_cards`, `match_report_reference(query)` (keyword-keyed report id → reference card), `format_reference_card_context(card)`. Loads new file `report_reference_cards.json` (27 816 B, Apr 29).
- **utils/join_graph.py (4 128 B):** Byte-identical.
- **schema_catalog.json (root, 308 331 B):** Byte-identical.
- **knowledge/data/:** All four V5+ RAG inputs preserved + `report_reference_cards.json` (27 816 B) introduced.
- **`data/table_cooccurrence.json`** — absent.
- **Verdict:** schema_mapper fully functional, with the heavier `jinaai` embedding. platform_context fully functional. RRF live. Cooccurrence still a no-op. Report-reference-card lookup live in `knowledge_base.py` (added a parallel path the bot could use for known IDRE reports).

### V8 (`v8_reports_bot/`, Apr 29)

- **schema_mapper.py (16 589 B, −8 % vs V7):** **ChromaDB + sentence-transformers + EMBEDDING_MODEL + `_get_collection` all removed.** Imports of `chromadb`, `SentenceTransformerEmbeddingFunction` gone. `get_relevant_tables` rewrites to pure BM25 + intent regex + cooccurrence-boost. **`_rrf_merge` left in the source file but its only caller (the vector⊕BM25 fusion in V6/V7 `get_relevant_tables`) was deleted — `_rrf_merge` becomes ORPHAN at V8.** `_boost_cooccurring` now called from BOTH `get_relevant_tables` and `schema_mapper_node` (call count went from 6→7 across the file). **TABLE_DESCRIPTIONS: 31.**
- **platform_context_agent.py (6 243 B):** Byte-identical to V6/V7.
- **knowledge/knowledge_base.py (7 409 B):** **Reverted to the V6 shape.** V7's report-reference-card functions removed. (But the input file `report_reference_cards.json` survives in `knowledge/data/` — it just no longer has a Python loader inside `knowledge_base.py`.)
- **utils/join_graph.py (4 128 B):** Byte-identical.
- **schema_catalog.json (root, 308 331 B):** Byte-identical.
- **knowledge/data/:** Same as V7 (4 RAG inputs + report_reference_cards). All Apr 29.
- **`core/orchestrator.py`:** `_parallel_schema_and_context` preserved.
- **`data/table_cooccurrence.json`** — still absent.
- **Verdict:** schema_mapper functional (BM25 + intent), but `_rrf_merge` now ORPHAN and cooccurrence still a no-op. platform_context functional. Two dead code paths exist (`_rrf_merge` orphan + cooccurrence no-op) and persist unchanged through V9/V10.

### V9 (`v9_reports_bot/`, Apr 29)

- **schema_mapper.py (16 589 B):** Byte-equal to V8 except a one-character comment edit ("removed in V8" → "removed in V9", itself misleading since the removal was V8). The accidental rename is the only thing that changed.
- **platform_context_agent.py (6 243 B):** Byte-identical to V8.
- **knowledge/knowledge_base.py (7 409 B):** Byte-identical to V8.
- **utils/join_graph.py (4 128 B):** Byte-identical.
- **schema_catalog.json (root, 308 331 B):** Byte-identical.
- **knowledge/data/:** Identical to V8.
- **Verdict:** V9 contributed nothing material to these four files. The V9 runtime verifier (which justified the version bump) lives elsewhere.

### V10 (`v10_reports_bot/`, active)

- **schema_mapper.py (18 753 B, +13 % vs V9):** Same retrieval algorithm as V8/V9. V10 added: `@trace_agent("v10.agent.schema_mapper")` decorator; OTel custom attributes block at end of `schema_mapper_node` (Risk R2 mitigation — exposes `schema.tables_matched`, `schema.k`, `schema.scores_available`); docstring "V8" header + History subsection from the Node 2/3 cleanup pass; trace summary string corrected from "hybrid vector+BM25" to "BM25 + intent regex". **The four dead-code items (`_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`) survive verbatim.** **TABLE_DESCRIPTIONS: 31.**
- **platform_context_agent.py (7 146 B, +14 % vs V9):** Added `@trace_agent("v10.agent.platform_context")` decorator + a "**Important V10 caveat**" docstring block flagging that all its input files were retired in V10 spec §3, so the agent runs harmlessly returning empty strings. Functional code identical to V6.
- **knowledge/knowledge_base.py (7 409 B):** **Byte-identical to V6/V8/V9.** Untouched in V10.
- **utils/join_graph.py (4 128 B):** Byte-identical to every prior version. Still reads root `schema_catalog.json`.
- **schema_catalog.json (root, 308 331 B):** Same 44-table MySQL-derived file from V5+.
- **`knowledge/v10/schema_catalog.json` (217 866 B, new):** New Prisma-derived shape `{idre_git_sha, models:[{model,table_name,columns}], enums_inline, model_count:53, enum_count}`. Read by `tools/idre_tools.py` only (the in-process LLM tools). Has freshest Prisma model list (53) but no FKs and no sample values, so it cannot replace the root catalog for `schema_mapper`/`join_graph`/`sql_validator`.
- **`knowledge/v10/`:** Also contains `business_logic.json` (119 724 B), `enum_catalog.json` (3 627 B), `manifest.json` (2 478 B), `report_reference_cards.json` (3 511 B — much smaller than the 27 816 B V7 file).
- **`knowledge/data/`:** **Purged.** All four V5+ RAG inputs (`platform_rules.json`, `file_summaries.json`, `module_keywords.json`, `repo_map.txt`) deleted. Only `report_reference_cards.json` (27 816 B, Apr 29 — the original V7 file) survives.
- **`data/table_cooccurrence.json`** — still absent.
- **`core/orchestrator.py`:** Still wires `_parallel_schema_and_context` ThreadPool around `schema_mapper_node` + `platform_context_node`. Platform_context is now permanently producing empty strings, so the second half of the ThreadPool is doing no work.
- **Verdict:** schema_mapper functional but carries 4 dead code items from V6-V8. platform_context fully dead — every input file it reads is missing. `knowledge_base.py` partially dead — `get_platform_context_for_query` returns `""` immediately because `platform_rules.json` is absent; `search_by_concepts` returns `[]` because `file_summaries.json` is absent. The orchestrator's ThreadPool wrapper now runs schema_mapper + a 1 ms no-op concurrently.

---

## 2. Cross-version feature matrix

Legend: ✅ active + functional with real input · ⚠️ code present but input file missing → silent no-op · ❌ removed entirely · (blank) not applicable in that version

| Feature | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| 1. ChromaDB + sentence-transformers `all-MiniLM-L6-v2` | ✅ | ✅ |  | ❌ | ❌ | ❌ |
| 2. ChromaDB + `jinaai/jina-embeddings-v2-base-code` |  |  | ✅ | ❌ | ❌ | ❌ |
| 3. BM25 ranking (`_bm25_score` / `_bm25_rank`) |  | ✅ | ✅ | ✅ | ✅ | ✅ |
| 4. RRF merge (`_rrf_merge`) defined + called |  | ✅ | ✅ | ⚠️ orphan | ⚠️ orphan | ⚠️ orphan |
| 5. Cooccurrence boost (`_boost_cooccurring`) called |  | ⚠️ | ⚠️ | ⚠️ ×2 | ⚠️ ×2 | ⚠️ ×2 |
| 6. Cooccurrence write (`save_cooccurrence`) called from anywhere |  | ❌ | ❌ | ❌ | ❌ | ❌ |
| 7. `data/table_cooccurrence.json` present on disk |  | ❌ | ❌ | ❌ | ❌ | ❌ |
| 8. Dynamic top-K (`_compute_dynamic_k`) |  | ✅ | ✅ | ✅ | ✅ | ✅ |
| 9. Intent regex (`_detect_intent_tables`) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 10. Query decomposition (`_decompose_query`) |  | ✅ | ✅ | ✅ | ✅ | ✅ |
| 11. TABLE_DESCRIPTIONS hardcoded dict | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 12. TABLE_DESCRIPTIONS entry count | 31 | 31 | 31 | 31 | 31 | 31 |
| 13. `platform_rules.json` populated + loaded | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ file gone |
| 14. `file_summaries.json` populated + loaded | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ file gone |
| 15. `module_keywords.json` populated + loaded | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ file gone |
| 16. `repo_map.txt` populated + loaded | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ file gone |
| 17. `report_reference_cards.json` populated (in `knowledge/data/`) |  |  | ✅ | ✅ | ✅ | ✅ leftover (no reader in `knowledge_base.py` since V8) |
| 18. Staleness check (`_check_data_staleness`) |  | ✅ | ✅ | ✅ | ✅ | ⚠️ inputs gone |
| 19. Confidence markers (`_add_confidence_markers`) |  | ✅ | ✅ | ✅ | ✅ | ⚠️ no input to mark |
| 20. Section pruning (`_prune_context`) |  | ✅ | ✅ | ✅ | ✅ | ⚠️ nothing to prune |
| 21. Concept extraction (`_extract_query_concepts`) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (runs but feeds no-op downstream) |
| 22. `knowledge_base.search_by_concepts` | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ returns `[]` |
| 23. `knowledge_base.load_platform_rules` | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ returns `{}` |
| 24. `knowledge_base.load_file_summaries` | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ returns `[]` |
| 25. Root `schema_catalog.json` shape `{tables:{}}` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 26. `knowledge/v10/schema_catalog.json` shape `{models:[]}` |  |  |  |  |  | ✅ |
| 27. `join_graph.py` reads root catalog | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 28. `_parallel_schema_and_context` ThreadPool wrapper |  | ✅ | ✅ | ✅ | ✅ | ⚠️ one branch is no-op |
| 29. `knowledge_base.match_report_reference` (V7-only addition) |  |  | ✅ | ❌ removed | ❌ | ❌ |
| 30. `tools/idre_tools.py` reads `knowledge/v10/schema_catalog.json` |  |  |  |  |  | ✅ |

---

## 3. TABLE_DESCRIPTIONS evolution

| Version | Entry count | Delta vs prior |
|---|:-:|---|
| V5+ | 31 | initial |
| V6  | 31 | none |
| V7  | 31 | none |
| V8  | 31 | none |
| V9  | 31 | none |
| V10 | 31 | none |

The dict has been frozen at 31 entries from day one. Same keys in the same order. No churn. **Verdict: not growth-pressured; safe to leave hardcoded.**

---

## 4. Dead code lineage

| Item | Introduced | Caller removed (orphaned) | Why not cleaned up |
|---|---|---|---|
| `_rrf_merge` | V6 (vector⊕BM25 fusion in `get_relevant_tables`) | **V8** (ChromaDB removal deleted the fusion site; the merge function itself stayed) | Sloppy cleanup at V8 — the embedding pipeline was ripped out but its helper RRF function was overlooked. Not invoked anywhere across the V8/V9/V10 trees (grep confirms 1 occurrence = the definition). |
| `save_cooccurrence` | V6 | **Never had a caller** | Co-occurrence-learning was a V6 design intention that was never wired into the success path (e.g. post-execution). The function exists across V6→V10 but `grep -rn 'save_cooccurrence('` in every version's tree returns only the definition. |
| `_load_cooccurrence` | V6 | Still called by `_boost_cooccurring` and `save_cooccurrence` — internally referenced, but the cooccurrence file it loads has never existed on disk in any version, so it always returns `{}`. | Technically not orphan (has 2 callers in V10), but its only output is the empty dict — pure dead path. |
| `_boost_cooccurring` | V6 (1 call in `schema_mapper_node`) | Still called twice in V8→V10 (`get_relevant_tables` + `schema_mapper_node`), but **`_load_cooccurrence` always returns `{}`** so `if not cooc: return tables` fires on every call — pure pass-through. | The boost path looked alive (had callers), but the cooccurrence file was never populated because `save_cooccurrence` was never called. Inert in V6, inert in V10. |
| `COOCCURRENCE_PATH` constant | V6 | Only referenced by the four cooccurrence functions above. | Goes away with them. |
| `_check_data_staleness` | V6 in platform_context_agent | Still called in V10's `platform_context_node` | V10 `knowledge/data/` directory exists but contains only `report_reference_cards.json` (Apr 29). The function returns `[]` warnings — no actual staleness alarm fires. |
| `_add_confidence_markers` | V6 | Still called | The function maps section headers (`=== ...`) to confidence labels, but with empty inputs there are no sections to mark — does nothing. |
| `_prune_context` | V6 | Still called | Same — operates on empty context, does nothing. |
| `_score_section_relevance` | V6 (helper for `_prune_context`) | Still called by `_prune_context` | Internal-only, dies with `_prune_context`. |
| `_get_code_intelligence_context` | V5+ | Still called | Depends on `search_by_concepts` which returns `[]` since `file_summaries.json` is gone — no-op. |
| `search_by_concepts` | V5+ | Still called from `_get_code_intelligence_context` | Depends on `load_file_summaries()` which returns `[]` — no-op. |
| `get_files_for_module` | V5+ | **No caller in any version** (grep across V5+/V6/V7/V8/V9/V10 turns up zero call sites outside `knowledge_base.py`) | Untouched helper, never wired in. |
| `get_api_routes` | V5+ | **No caller in any version** | Same. |
| `get_report_files` | V5+ | **No caller in any version** | Same. |

### 4a. Surprises

- **`save_cooccurrence` was never alive.** The first subagent's report assumed it was called in V6 and became orphan in V8. Wrong — `grep -rn 'save_cooccurrence('` in the V6 tree returns ONLY the function definition (`schema_mapper.py:219`). There is no caller in V6 or anywhere after. The function has been definition-only for its entire 4-generation lifetime. The "cooccurrence learning" feature shipped in V6 was inert at birth.
- **`_rrf_merge` lost its caller at V8 (not V6 as one might guess).** It was correctly used in V6/V7 hybrid fusion. The V8 ChromaDB removal deleted the fusion code path but left the helper function.
- **`get_files_for_module`, `get_api_routes`, `get_report_files`** have never had callers in any version — three V5+ helpers added speculatively in `knowledge_base.py` but never used.
- **V9 schema_mapper is byte-equal to V8 except a 4-character comment edit.** V9's contribution to these four files is essentially nil; the version bump was for the (failed) runtime verifier elsewhere.
- **`knowledge_base.py` was bigger in V7 than V8.** V7 added `load_report_reference_cards`, `match_report_reference`, `format_reference_card_context` (10 772 B). V8 reverted to V6 shape (7 409 B) — V8 cleaned up the V7 RAG-card path. V10 inherits the V8/V6 shape unchanged.
- **The "ThreadPool parallel schema_and_context" sells parallelism, but in V10 one of the two branches is permanently empty.** The wrapper still spawns 2 workers per query — incurs thread-creation cost for zero benefit.

---

## 5. Recommendations (opinionated, no contradictions)

| # | Item | Verdict | Rationale (one sentence) |
|---|---|:-:|---|
| 1 | `_rrf_merge` | **REMOVE** | Orphaned since V8; the V10 trace summary already advertises "BM25 + intent regex" with no claim of hybrid fusion. |
| 2 | `save_cooccurrence` | **REMOVE** | Never had a caller in 4 generations — dead at birth. |
| 3 | `_load_cooccurrence` | **REMOVE** | Sole purpose was loading a file that has never existed on disk. |
| 4 | `_boost_cooccurring` | **REMOVE** | Has callers but they always pass-through because `_load_cooccurrence` returns `{}`; deleting it + its two call sites removes pure no-op overhead and the misleading trace detail. |
| 5 | `COOCCURRENCE_PATH` constant | **REMOVE** | Has no other consumer once the four cooccurrence functions are gone. |
| 6 | `platform_context_agent.py` (whole file) | **REMOVE** | Every input file it depends on was deliberately retired in V10 spec §3; the agent runs as an expensive empty-string producer; nothing downstream reads `state['platform_context']` (confirmed by grep). |
| 7 | `knowledge/knowledge_base.py` (whole file) | **REMOVE** | Only importer is `platform_context_agent.py`; once that file goes, this one has zero callers. |
| 8 | `knowledge/data/` directory | **KEEP** (no action) | Contains only `report_reference_cards.json` (V7-era 27 816 B file) which nothing in V10 reads through Python; harmless to leave on disk; deferred deletion costs nothing and keeps git diff small. |
| 9 | Dual `schema_catalog.json` paths (root + `knowledge/v10/`) | **DEFER** | The two files serve different purposes (root has FKs+samples for `schema_mapper`/`join_graph`/`sql_validator`; `knowledge/v10/` has freshest Prisma model list for `tools/idre_tools.py`). Unifying requires a schema-pipeline overhaul that belongs in Node 5 (`schema_verifier`). For Node 4: document the dual-path in `data/README.md` + add a clarifying comment to each constant. |
| 10 | `TABLE_DESCRIPTIONS` hardcoded dict | **KEEP** | Frozen at 31 entries across 6 generations; no growth pressure; inline is the cheapest form. |
| 11 | `_parallel_schema_and_context` ThreadPool wrapper | **REMOVE** | After `platform_context_agent` retires, the second branch is gone; replace with a direct call to `schema_mapper_node`; saves one ThreadPool spin-up per query. |
| 12 | `platform_context: str` field in `GraphState` | **KEEP** (one-line comment update) | Removing it would touch `state/context.py` + `core/orchestrator.py` `initial_state` + any cached envelopes in `data/saved_queries.json`. Cost > benefit. Leave it; mark the field deprecated; orchestrator's `initial_state` already defaults it to `""`. |

### 5a. Top-line summary

- **V10 dead-code surface (this audit):** 4 cooccurrence/RRF functions + 1 constant in `schema_mapper.py` (~70 LOC), 1 ThreadPool wrapper in `core/orchestrator.py` (~24 LOC), 1 file `agents/platform_context_agent.py` (199 LOC), 1 file `knowledge/knowledge_base.py` (190 LOC). Total surgical surface ≈ 500 LOC removed.
- **`platform_context_agent` retire-worthy?** **Yes** — every input file it depends on was retired in V10 spec §3; downstream consumers don't read its output (grepped).
- **`knowledge_base.py` retire-worthy?** **Yes** — sole importer is `platform_context_agent`; once that goes, this file has zero callers in the V10 tree.
- **Schema catalog dual-path safe to leave alone?** **Yes for Node 4**; the two files serve different consumers and unification requires schema-pipeline work that's Node 5's scope.

---

End of audit.
