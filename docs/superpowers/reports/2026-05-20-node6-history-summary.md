# Node 6 — SQL Writer + Tools — V1 → V10 Historical Audit

**Date:** 2026-05-20
**Scope:** `agents/sql_writer.py`, `tools/idre_tools.py`, plus its V6/V8-era ecosystem files (`config/metric_cards.json`, `config/sql_templates.json`, `data/successful_queries.json`).
**Method:** Direct read of all 8 version trees + V10 grep. File sizes via `ls -la`. Tool inventory enumerated via `grep "^def \|TOOL_DEFINITIONS"` in idre_tools.py.
**Note:** Some sql_writer concerns already addressed in Node 4 (SYSTEM_PROMPT expansion, `_build_user_message` helper). Node 6 covers the **tools layer + sql_writer mechanics Node 4 did not touch**.

---

## 1. Per-version file inventory

| Path | V1/V2 | V3/V4 | V5+ | V6 | V7 | V8 | V9 | V10 |
|---|---|---|---|---|---|---|---|---|
| `agents/sql_writer.py` | 8 956 B | 13 340 B | 15 531 B | 16 847 B | 17 011 B | **14 428 B** | 14 581 B | **19 698 B** (post-Node-4) |
| `tools/idre_tools.py` | — | — | — | — | — | **12 676 B** (introduced) | 12 676 | 11 313 B |
| `config/metric_cards.json` | 10 693 B | 28 181 B | 28 181 | 28 181 | 28 149 | 28 149 | 28 149 | **absent** (deleted V10) |
| `config/sql_templates.json` | — | — | — | **5 938 B** (introduced) | 5 938 | 5 938 | 5 938 | **absent** (deleted V10) |
| `data/successful_queries.json` | (runtime file) | (runtime) | (runtime) | (runtime) | (runtime) | (runtime) | (runtime) | **never on disk** in V10 |

Key transitions:

1. **V1/V2 → V3/V4**: sql_writer grew 8 956 → 13 340 (+50%). metric_cards.json grew 10 693 → 28 181 (+164%). This is the "expand the metric_cards fast-path" era.
2. **V6**: sql_writer 16 847 (+1.3K vs V5+). `sql_templates.json` introduced (5 938 bytes). Per V6 docstring: "metric_cards (exact NL match) + sql_templates (regex pattern match) + LLM fallback".
3. **V8 — regime change**: sql_writer DROPPED 17 011 → 14 428 (-15%). `tools/idre_tools.py` introduced (12 676 bytes, 6 tools). Inline RAG paths replaced by Gemini function-calling.
4. **V10**: sql_writer GREW 14 428 → 19 698 (+37% vs V8). tools/idre_tools.py shrank to 11 313 bytes despite adding 2 new tools — V10 also removed `get_pricing_info` and re-wrote loaders against `knowledge/v10/` artifacts. `metric_cards.json`, `sql_templates.json`, and `data/successful_queries.json` writes all retired.

---

## 2. SQL Writer architectural eras

| Era | Versions | Architecture |
|---|---|---|
| **Inline-rules era** | V1/V2/V3/V4/V5+/V6/V7 | SYSTEM_PROMPT injects `{schema_context}` + `{platform_context}`. Inline fast paths: `_check_metric_cards` (exact NL-trigger match → cached SQL), `_check_sql_templates` (V6 regex pattern → templated SQL), `save_successful_query` (record successful query for future fast-path). All paths competed with the LLM. |
| **Function-calling era** | V8/V9 | RAG retired. SYSTEM_PROMPT cut to ~64 lines, `{schema_context}` / `{platform_context}` placeholders DROPPED. LLM uses 6 Gemini function-calling tools to gather info on-demand. metric_cards/sql_templates/save_successful_query code paths kept but inert (some constants still referenced). |
| **V10 baseline** | V10 (pre-Node-4) | SYSTEM_PROMPT stripped further to ~20 lines (MANDATORY PROTOCOL only). 8 tools (added find_filter_pattern + verify_sql_executes + get_idre_business_logic; dropped get_pricing_info). `_check_metric_cards` / `_check_sql_templates` / `save_successful_query` finally removed. Model upgraded to gemini-2.5-pro. Output parser handles ```sql fences. |
| **V10 Node 4** | V10 (post-2026-05-20) | SYSTEM_PROMPT re-expanded to ~64 lines (8 named cross-cutting rules + display + JOIN skeletons + preamble enumerating 5 XML blocks). `_build_user_message(state)` helper added — prepends `<query>`/`<schema>`/`<rules>`/`<role>`/`<previous_attempt_failed>` blocks (Layer 2). 13 new tests. **Seam between schema_mapper/platform_context_agent and sql_writer reconnected.** |

---

## 3. Tool evolution V8 → V10

### V8 (6 tools) — `tools/idre_tools.py` introduced

| # | Tool | Reads |
|---|---|---|
| 1 | `get_report_reference(report_name)` | `knowledge/data/report_reference_cards.json` (V7-era 13-card file) |
| 2 | `get_table_schema(table_name)` | Root `schema_catalog.json` (MySQL-derived `{tables: {}}`) |
| 3 | `get_enum_values(column_path)` | (V8 file, exact source not re-read this audit) |
| 4 | `lookup_business_term(term)` | `config/business_glossary.json` |
| 5 | `list_available_reports()` | report_reference_cards.json |
| 6 | `get_pricing_info()` | `_get_platform_rules()` reading retired V6 platform_rules.json |

### V10 (7 unique + 1 alias = 8 registrations) — `tools/idre_tools.py` re-wired against `knowledge/v10/`

| # | Tool | Reads | Status |
|---|---|---|---|
| 1 | `get_idre_business_logic(report_name)` | `knowledge/v10/business_logic.json` (18 reports w/ Prisma + JS + SQL) | NEW (was the `_get_report_reference` body, renamed) |
| 2 | `get_report_reference(report_name)` | (alias for #1 — same function delegated) | **Alias only — redundant in V10. Docstring says "backward compatibility within V10" but no older V10 caller exists.** |
| 3 | `get_table_schema(table_name)` | `knowledge/v10/schema_catalog.json` (Prisma-derived `{models: []}`) | Rewired (source changed) |
| 4 | `get_enum_values(column_path)` | `knowledge/v10/enum_catalog.json` (prefers rds_sampled, falls back to ts_enums) | Rewired |
| 5 | `lookup_business_term(term)` | `config/business_glossary.json:terms` (synonym match) | Unchanged interface |
| 6 | `list_available_reports()` | `knowledge/v10/business_logic.json` (id + endpoint) | Unchanged interface |
| 7 | `find_filter_pattern(intent)` | Inline `_filter_patterns()` dict (9 patterns) | NEW V10 |
| 8 | `verify_sql_executes(sql)` | Live DB (EXPLAIN + LIMIT 5 dry-run on read replica) | NEW V10 |
| — | `get_pricing_info()` | (removed in V10 — folded into lookup_business_term per docstring) | REMOVED |

---

## 4. Concrete issues identified in V10 tools + sql_writer

### Important

**I1 — `get_report_reference` alias is redundant.** `tools/idre_tools.py:94-96`:
```python
def get_report_reference(report_name: str) -> str:
    """Alias for get_idre_business_logic — retained for backward compatibility."""
    return get_idre_business_logic(report_name)
```
Both registered in `TOOL_DEFINITIONS` (line 199 + line 246) AND `TOOL_DISPATCH`. Gemini sees 8 callable tools when only 7 are distinct. The docstring's "backward compatibility within V10" is meaningless — V10 is the active version; no older V10 caller exists. (V8 had `get_report_reference` as the primary, but V8 is retired.) Net effect: LLM tool-choice cognitive load + occasional confusion when Gemini picks the alias instead of the primary.

**I2 — Protocol vs. code mismatch on verification rounds.** SYSTEM_PROMPT step 5 (`agents/sql_writer.py:97` after Node 4 edit): *"Before declaring SQL final, call verify_sql_executes(sql). If it returns an error, fix and re-verify. **Max 3 verification rounds.**"* But `_generate_sql_with_tools(..., max_tool_rounds: int = 5)` allows **5** rounds. If Gemini hits a hard error, the code lets it retry 5 times even though the prompt promised 3. Cost + latency overrun what the prompt advertised.

**I3 — `verify_sql_executes` hardcodes the bot path.** `tools/idre_tools.py:166-178`:
```python
def verify_sql_executes(sql: str) -> str:
    """Run EXPLAIN then a LIMIT-5 dry run of the SQL on the read replica."""
    import sys
    bot_root = "<HOME>/Downloads/v10_reports_bot"
    if bot_root not in sys.path:
        sys.path.insert(0, bot_root)
    cwd_was = os.getcwd()
    try:
        os.chdir(bot_root)
        from db.connector import get_engine
        eng = get_engine()
    finally:
        os.chdir(cwd_was)
```
The hardcoded Windows path won't work in cdk_deploy/EC2 production. The cwd-switch is a hack to make `db.connector` import resolve. Refactor: use a module-relative path (`Path(__file__).parent.parent`) for sys.path insertion, and import db.connector via fully-qualified module name without changing cwd.

### Minor

**M1 — Double EXPLAIN per query.** Gemini calls `verify_sql_executes(sql)` during composition (one EXPLAIN + LIMIT 5). Then `sql_writer_node._check_explain_plan(sql)` runs another EXPLAIN after Gemini emits the final SQL, looking specifically for full-table scans with > 100K rows. Two DB round-trips for the same statement. The second one catches different signal (`full_scan_tables` warning) but the EXPLAIN execution is duplicated. Either merge into one tool that returns both shape + scan-warning, or document explicitly why two passes exist.

**M2 — `generate_doc.py` out-of-sync with V10 architecture.** `grep` finds 6+ stale references to `metric_cards.json` and `sql_templates.json` in `generate_doc.py` (lines 376, 399, 429, 451, 568, 693, 722, 728, 834). The doc generator describes a V6-era architecture that V10 no longer has. The bot still works; only the generated documentation artifact is wrong. Out of scope for runtime correctness but worth a docs-cleanup pass.

**M3 — `find_filter_pattern` patterns inline.** `_filter_patterns()` returns 9 hardcoded patterns. Docstring says "could be a separate file later." Mature enough to externalize but no functional issue.

**M4 — `verify_sql_executes` truncates SQL to 300 chars in returned JSON.** Line 179: `out: dict[str, Any] = {"sql": sql[:300], "ok": False}`. If a longer SQL hits an error, Gemini only sees the truncated form in the tool result. The error text itself is truncated to 500 chars. Acceptable budget but could mislead retries on long CTEs.

---

## 5. Pre-Node-4 already-addressed (Node 4 final state)

These items WERE Node 4 work; flagging here so Node 6 doesn't redo them:

- SYSTEM_PROMPT preamble enumerates all 5 XML blocks ✅ (Node 4 + Node 4 fix iteration)
- `<schema>` + `<rules>` + `<query>` + `<role>` + `<previous_attempt_failed>` reach Gemini via `_build_user_message` ✅
- 8 cross-cutting rules named in SYSTEM_PROMPT ✅
- Module docstring matches L1/L2/L3 design ✅
- 13 new tests covering content + integration ✅

---

## 6. Surprises / what's worth flagging beyond the 6 issues

- **V8 had a `get_pricing_info()` tool**; V10 folded it into `lookup_business_term`. The IDRE pricing structure ($595 full refund, $297.50 split, 710/910 paid-in-full thresholds) was previously a dedicated tool. Now it lives as glossary entries. Worth confirming the glossary entries actually carry that information (looks like they do — but Node 6 didn't directly verify).
- **V8 sql_writer had `_check_metric_cards` / `_check_sql_templates` / `save_successful_query` paths** that competed with the LLM. V10 removed them entirely. The architecture intent: trust the LLM (with proper tools); don't try to intercept with pre-LLM heuristics.
- **`successful_queries.json` was a learning-loop input**: V6/V7 wrote successful (NL-query, SQL) pairs to this file so future similar queries could fast-path. V10 retired the file. The cache today lives at runtime via `utils/query_cache.py` (different mechanism — see orchestrator's pre-pipeline cache check).
- **Node 4's Code-Quality reviewer flagged `<reference_sql>` as a tag mentioned in SYSTEM_PROMPT but never emitted by `_build_user_message`.** That was fixed mid-Node-4 by rewriting the preamble + MANDATORY PROTOCOL step 3 to reference the "Reference SQL:" LINE inside `<rules>` (emitted by platform_context_agent's `_format_card`). No residual mismatch.

---

## 7. Decisions for Node 6 architecture-options doc

| Decision | Options |
|---|---|
| Drop `get_report_reference` alias? | (a) Yes — delete the function + both registrations. Simpler tool menu. (b) Keep — minor cost, no immediate harm. |
| Protocol round count alignment? | (a) Set `max_tool_rounds=3` to match prompt. (b) Update prompt to "Max 5 rounds." (c) Make it a constant referenced from both places. |
| `verify_sql_executes` bot_root hardcode? | (a) Replace with `Path(__file__).parent.parent`. (b) Replace with env var fallback. (c) Move db.connector import resolution upstream. |
| Double EXPLAIN? | (a) Merge into one tool returning shape + scan-warning. (b) Document the split + keep both. (c) Drop `_check_explain_plan` post-emit, trust tool's EXPLAIN. |
| `generate_doc.py` stale refs? | (a) Update to V10 architecture. (b) Defer — artifact-only. |
| `find_filter_pattern` inline patterns? | (a) Externalize to JSON. (b) Defer. |

---

End of Node 6 history audit.
