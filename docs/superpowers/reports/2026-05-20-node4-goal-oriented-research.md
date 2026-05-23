# Node 4 — Goal-Oriented Research: Schema Mapper + Platform Context + SQL Writer

**Date:** 2026-05-20
**Trigger:** User feedback — "the research you did for node 4 looks at things on a superficial level and suggests remove this or change this but above is what this project is all about. any change/any step taken should be in [the direction of plain English → perfect SQL]."
**Method:** Re-read V5+ → V10 with one question driving every read: *how does each version answer "plain English → exact tables + joins + role boundaries + cross-cutting business rules → perfect SQL"?*

This supersedes the mechanical dead-code framing in `2026-future-node4-history-summary.md`. The dead-code facts in that doc are still correct, but the actionable framing here is different.

---

## 1. The mission (user's words, restated)

Given any plain-English question from a user, the pipeline must:

1. **Understand** the query (or **clarify** if ambiguous).
2. Resolve the **exact tables** the SQL needs.
3. Resolve the **exact joins** between those tables.
4. Honor the **role boundaries** (what tables/columns this user is permitted to see).
5. Inject the **platform's cross-cutting context** — the rules that aren't obvious from the schema alone. Example: a "due dates" query must OR across 4 columns (`due_date`, `eligibilityDueDate`, `paymentDueDate`, `due_date_until_decision`) because that's how IDRE actually treats them in production. Other examples: "revenue" means `payment.type = 'CASE_PAYMENT'` not `direction = 'INCOMING'`; "Capitol Bridge" is identified by a JSON field, not by payment type; refund amounts are $595 full / $297.50 split; `case_refunds.refundAmountCents` is in CENTS.
6. With all the above in hand, the SQL Writer can **compose the right SQL on the first attempt**.

The three agents under review are the crux:

- **`schema_mapper`** — answers (2), (3), and the table-side of (4). Picks tables + joins + filters by role.
- **`platform_context_agent`** — answers (5). Surfaces cross-cutting business rules that aren't deducible from the schema.
- **`sql_writer`** — answers (6). Consumes everything above and emits SQL.

`schema_verifier` and `sql_validator` are guard rails (post-mapping live-column check; pre-execution SELECT-only + permitted-table check).

---

## 2. What each version actually delivered toward the mission

| Version | Tables/joins/role chosen by | Cross-cutting rules injected by | Channel into sql_writer prompt |
|---|---|---|---|
| V5+ | ChromaDB vector search; intent regex; role filter | platform_context_agent (V5+ shape — concept lookup, file summaries, platform_rules) | **`{schema_context}` + `{platform_context}` placeholders directly in SYSTEM_PROMPT.** |
| V6 | + BM25 + RRF fusion + dynamic K + query decomposition + intent regex + role filter | + staleness check + confidence markers + top-3 section pruning + platform_rules.calculations / case_statuses / payment_rules / etc | **Same — V6 sql_writer SYSTEM_PROMPT has `{schema_context}` + `{platform_context}` placeholders.** Plus ~100 lines of hand-curated cross-cutting rules embedded directly in the system prompt (status enums, terminal status list, JOIN guidance, payment knowledge, refund amounts, paid-in-full thresholds, Capitol Bridge JSON-field rule, revenue=CASE_PAYMENT rule, team-performance role filter). |
| V7 | Same as V6 + bigger embedding model (`jinaai/jina-embeddings-v2-base-code`) + `report_reference_cards` in knowledge_base | Same as V6 | **Same — V7 sql_writer still injects both.** Same ~100-line curated prompt. |
| **V8** | BM25 + intent regex + role filter (vector removed) | platform_context still runs, but **its output is not injected** | **REGRESSED. V8 sql_writer SYSTEM_PROMPT drops the `{schema_context}` + `{platform_context}` placeholders entirely; replaces them with "call `get_table_schema` if you need columns". Curated cross-cutting rules cut from ~100 lines to ~64 lines (status enums, terminal status list, JOIN guidance, revenue rule, Capitol Bridge rule, team-performance role filter all DELETED).** Adopted Gemini function-calling with 6 tools. |
| V9 | Identical to V8 | Identical to V8 | Identical to V8 |
| V10 | Identical to V8 (+ OTel decorators) | Identical to V8 — runs harmlessly with empty inputs (knowledge/data/ was purged in spec §3) | **Further regressed. V10 sql_writer SYSTEM_PROMPT cut from ~64 lines (V8) to ~20 lines (HARD RULES + MANDATORY PROTOCOL + OUTPUT format only).** All display rules, payment knowledge, status enums, JOIN guidance gone. Replaced with 8 tools. |

**This is the central structural regression.** V6/V7 sql_writer was a *fully briefed* SQL author — schema + platform rules + ~100 lines of curated knowledge all in the prompt. V8 traded that for "the LLM can call tools when it needs to know something" — but the LLM doesn't know what it doesn't know. Cross-cutting rules like "due date queries should OR across 4 columns" are invisible from `get_table_schema` and `get_enum_values` — the LLM has no signal to ask about them. V10 inherited the V8 cut and stripped further.

**Note on prior accuracy numbers (calibration):** Earlier versions of this doc cited V5+/V6/V8 staging accuracy numbers (19/58, 18/58, 25%) and the V10 derived-DOM "7/30" headline as empirical proof of the regression. Those numbers were measured on the pre-V10 testing framework that the V10 spec at `local/docs/superpowers/specs/2026-05-15-v10-reports-bot-design.md` §1 explicitly enumerates as flawed (heuristic SQL-keyword scoring, ~34 of 218 prompts scored, ground truth from `main` while platform was on `staging`, row-count-only "execution OK", auto-retries hiding problems, etc.); the V10 spec at line 4140 says they are "not directly comparable." The V10 derived-DOM 7/30 figure is dominated by DOM-scrape timeouts (test infra at 67K rows), not bot quality. The regression argument above stands on its structural grounds — the seam from `state['schema_context']` + `state['platform_context']` into the sql_writer prompt is empirically severed (grep-confirmed) — without leaning on those tainted scores.

### Evidence (grep-confirmed)

```
$ grep -n "schema_context\|platform_context" v6_reports_bot/agents/sql_writer.py
22: SYSTEM_PROMPT = """...
96: {schema_context}
98: {platform_context}
326: schema_context = state.get("schema_context", "")
327: platform_context = state.get("platform_context", "")
354: sql, ... = _generate_sql_with_llm(query, schema_context, error_context, platform_context)
```

```
$ grep -n "schema_context\|platform_context" v10_reports_bot/agents/sql_writer.py
# (no matches — neither placeholder, neither state read)
```

`state['schema_context']` is still BUILT by schema_mapper + enriched by schema_verifier, and `state['platform_context']` is still BUILT by platform_context_agent. In V10 both are written to state and **never read by anything downstream**. They are pure telemetry — they show up in the agent_trace but never reach the LLM.

Structurally this is what we'd expect to hurt derived-query quality: the LLM is being asked to author production-correct SQL with ~20 lines of guidance, no schema in the prompt, no business rules in the prompt, and a tool-discovery flow that doesn't surface cross-cutting concerns it doesn't know to ask about. (The actual derived-query quality figure should be measured under the byte-equal V10 harness only, separating real bot failures from test-infrastructure failures.)

---

## 3. What V10 already has right (raw material is good)

- **`knowledge/v10/business_logic.json` (119 724 B)** has 18 reports, each with its **full `sql_equivalent`** extracted from live IDRE route handlers. The 4-due-date-columns OR is literally in there for the `due-dates` report:
  ```
  COALESCE(`c`.`due_date`, `c`.`eligibilityDueDate`, `c`.`paymentDueDate`, `c`.`due_date_until_decision`) AS `primaryDueDate`
  ...
  (`c`.`due_date` IS NOT NULL OR `c`.`due_date_until_decision` IS NOT NULL OR `c`.`eligibilityDueDate` IS NOT NULL OR `c`.`paymentDueDate` IS NOT NULL)
  ```
  This is **better raw material than V6's `platform_rules.json`** ever had — V6's `calculations.urgency_scoring` only said "due_date < NOW()" (one column).
- **`config/access_control.json`** has 9 roles with permitted-table lists (table-level RBAC). `state.permitted_tables` is populated and consumed by both schema_mapper and sql_validator.
- **`knowledge/v10/schema_catalog.json` (Prisma-derived)** has the freshest 53-model list with column types + Prisma attributes; `tools/idre_tools.py:get_table_schema` reads this.
- **`knowledge/v10/enum_catalog.json`** is structured ground truth for status/type columns.
- **Root `schema_catalog.json` (MySQL-derived)** has FKs + sample values that the Prisma file lacks — schema_mapper, schema_verifier, sql_validator, join_graph all use this.
- **8 in-process tools** (`tools/idre_tools.py`) cover most lookups: business logic, table schema, enum values, glossary, filter patterns, EXPLAIN verification.
- **`schema_mapper` already does the right work for tables+joins** — BM25 + intent regex + role filter + FK join hints + glossary forced tables. The output `schema_context` is well-constructed.
- **`schema_verifier` already adds live SHOW COLUMNS + index hints + Levenshtein column suggestions.** Output enriches `state['schema_context']`.

V10 has substantially better artifacts than V6. The pipe is just disconnected at the sql_writer seam.

---

## 4. Where the gaps are (specific findings for this mission)

### 4a. The disconnected seam (root cause)
- `state['schema_context']` (built by schema_mapper + schema_verifier) is **not in the sql_writer prompt**.
- `state['platform_context']` (built by platform_context_agent) is **not in the sql_writer prompt**.
- `state['relevant_tables']`, `state['glossary_matches']` — same.

### 4b. Platform context inputs are pointed at retired V7 RAG files
- `knowledge_base.load_platform_rules()` reads `knowledge/data/platform_rules.json` — **deleted in V10**.
- Same for `file_summaries.json`, `module_keywords.json`, `repo_map.txt`.
- The agent's pipelining (concept extraction, section pruning, confidence markers, staleness check) is sound. **Only the inputs are pointing at the wrong place.**
- **V10's `business_logic.json` is the right input source, but it's structured by REPORT (18 reports × full SQL), not by cross-cutting RULE.**

### 4c. Cross-cutting rules are inside per-report SQL blobs, not surfaced
- The "4 due-date columns OR'd" rule is inside the `due-dates` report's `sql_equivalent`. A user asking "show me overdue cases by organization" (not a known report) gets ZERO benefit from that buried rule.
- Same pattern for: revenue = `payment.type = 'CASE_PAYMENT'`; Capitol Bridge via `bankingSnapshot` JSON; `refundAmountCents` is cents; paid-in-full thresholds (710.00 single/bundled, 910.00 batched); soft-delete via `dispute_line_items.status = 'ACTIVE'`. These rules are hand-encoded in V6's system prompt and V8 dropped most of them.

### 4d. sql_writer system prompt has been gutted version-over-version
- V6: ~100 lines of curated rules + `{schema_context}` + `{platform_context}` placeholders.
- V8: ~64 lines, no placeholders. Lost: status enums (23), terminal status list (10), team-performance role filter, case outcome rules, Capitol Bridge rule, revenue rule, half of the JOIN guidance.
- V10: ~20 lines (HARD RULES + MANDATORY PROTOCOL + OUTPUT). Lost: all display rules, all payment knowledge, all curated knowledge. Only "call tools to discover".

### 4e. Schema-mapper dead code (still true, but not load-bearing for the mission)
- `_rrf_merge` orphaned since V8, `_boost_cooccurring` is a no-op since V6 (file never populated), `save_cooccurrence` never had a caller. Their removal cleans up but **doesn't move the needle on SQL quality**.

### 4f. ThreadPool wrapper now half-empty
- `_parallel_schema_and_context` runs schema_mapper + platform_context_node concurrently. In V10 the second branch produces nothing (all its input files are gone). The wrapper's overhead is real but the impact is small — minor latency, not correctness.

### 4g. RBAC has table-level rules but no column-level rules
- `config/access_control.json` 9 roles × `permitted_tables`. No `permitted_columns`. Some roles may need column-level — e.g. arbitrators should see case status but not payment amounts. Not a regression (never existed); a gap to flag if the deepdive widens.

---

## 5. Recommendations (goal-aligned)

Ranked by impact on "plain English → perfect SQL".

### Tier 1 — Re-wire context into the sql_writer prompt (highest impact)

This is the regression fix. Without it nothing else in Node 4 changes SQL quality.

**T1.1** Restore `{schema_context}` injection in `sql_writer.SYSTEM_PROMPT`. Have `_generate_sql_with_tools` build a per-request user message that prepends:
- The schema_context string from `state['schema_context']` (already built by schema_mapper + schema_verifier with table descriptions, columns, FKs, sample values, glossary matches, live SHOW COLUMNS, indexed columns).
- Force the LLM to use only those tables (a "USE ONLY tables/columns listed above" instruction). The 8 tools remain available for drill-down — but the prompt's pre-loaded context is the canonical starting set.

**T1.2** Restore `{platform_context}` injection. After populating it correctly (see Tier 2), prepend it to the user message too.

**T1.3** Keep the 8 tools. They serve secondary roles: drill-down on unfamiliar enums, EXPLAIN verification, on-demand business-logic fetch for known reports. The Mandatory Protocol still applies — "if the query matches a known report, call `get_idre_business_logic` first" — that's the report-aligned fast path. But the LLM now starts with context, not with nothing.

### Tier 2 — Populate platform_context_agent against V10 artifacts

Don't delete the agent. Redirect its inputs and add a new artifact.

**T2.1** Create `knowledge/v10/cross_cutting_rules.json` — a hand-curated set of business rules learned from inspecting the 18 reports in `business_logic.json` and from prior V6 platform_rules. Suggested initial shape:
```json
{
  "due_date_handling": {
    "applies_when": "query mentions due dates, deadlines, overdue, urgent, upcoming",
    "rule": "IDRE computes a case's primary due date by COALESCE across 4 columns in this order: due_date, eligibilityDueDate, paymentDueDate, due_date_until_decision. To filter cases with ANY due date, OR-test all 4 columns. The dueDateType label is derived from which column is non-null.",
    "sql_snippet": "COALESCE(`c`.`due_date`, `c`.`eligibilityDueDate`, `c`.`paymentDueDate`, `c`.`due_date_until_decision`) AS primaryDueDate"
  },
  "revenue_identification": {
    "applies_when": "query mentions revenue, income, earnings, paid in",
    "rule": "Revenue = payment.type = 'CASE_PAYMENT'. Do NOT use direction = 'INCOMING' (that includes refunds and admin fees).",
    "sql_snippet": "WHERE p.type = 'CASE_PAYMENT'"
  },
  "capitol_bridge_identification": {
    "applies_when": "query mentions Capitol Bridge",
    "rule": "Capitol Bridge transfers are identified by the bankingSnapshot JSON field on payment, NOT by payment.type. JSON_EXTRACT(bankingSnapshot, '$.recipient') = 'Capitol Bridge'.",
    "sql_snippet": "JSON_EXTRACT(p.bankingSnapshot, '$.recipient') = 'Capitol Bridge'"
  },
  "refund_amounts": {
    "applies_when": "query mentions refunds, prevailing party",
    "rule": "Refund to prevailing party: $595 full, $297.50 split. case_refunds.refundAmountCents is in CENTS (divide by 100 for dollar display)."
  },
  "paid_in_full_thresholds": {
    "applies_when": "query mentions paid in full, fee paid, party paid",
    "rule": "SINGLE/BUNDLED disputes: >= 710.00 per party. BATCHED disputes: >= 910.00 per party."
  },
  "soft_delete_line_items": {
    "applies_when": "query touches dispute_line_items",
    "rule": "Always filter dispute_line_items WHERE status = 'ACTIVE'. 'REMOVED' rows are soft-deleted and should not appear in results."
  },
  "terminal_statuses": {
    "applies_when": "query asks about open vs closed cases",
    "rule": "Terminal statuses (case is closed): CLOSED_DEFAULT, CLOSED_INITIATING_PARTY, CLOSED_NON_INITIATING_PARTY, CLOSED_ADMINISTRATIVE, CLOSED_SPLIT_DECISION, NOTICE_OF_DISMISSAL_NON_PAYMENT, CLOSED_DEFAULT_IP, CLOSED_DEFAULT_NIP, INELIGIBLE, FINAL_DETERMINATION_RENDERED.",
    "source": "config/business_glossary.json:terminal status (single source of truth as of Node 3)"
  },
  "organization_join_paths": {
    "applies_when": "query mentions an organization name",
    "rule": "Always JOIN organization through the appropriate FK based on context: nonInitiatingPartyOrganizationId for NIP, initiatingPartyOrganizationId for IP, ownedByOrganizationId for owner. When unclear, OR all three FKs."
  },
  "person_join_path": {
    "applies_when": "query mentions a person by name (arbitrator, specialist)",
    "rule": "JOIN user u ON case.assignedToId = u.id WHERE u.name LIKE '%<name>%'. Filter u.role IN ('arbitrator', 'arbitrator-contractor', 'admin-support', 'eligibility-specialist') for staff queries."
  },
  "team_performance_role_filter": {
    "applies_when": "query asks about team or arbitrator performance",
    "rule": "filter u.role IN ('arbitrator', 'arbitrator-contractor', 'admin-support', 'eligibility-specialist')"
  }
}
```

This file should be **manually curated for trustworthiness** in Node 4. A future automation pass can mine more from `business_logic.json`'s 18 reports' SQL blobs.

**T2.2** Rewrite `platform_context_agent`'s body:
- Drop the `knowledge_base.load_platform_rules` / `search_by_concepts` reads (their inputs are gone).
- Load `knowledge/v10/cross_cutting_rules.json` once at module level.
- For each rule, run its `applies_when` keyword test against the resolved query; collect matching rules.
- Inject a "=== IDRE Platform Rules Relevant to This Query ===" section into `state['platform_context']` listing matching rules' `rule` + `sql_snippet`.
- Keep the existing `_check_data_staleness` / `_add_confidence_markers` / `_prune_context` scaffolding but point them at the new file.

**T2.3** `knowledge/knowledge_base.py` can then be **deleted** — its sole importer was platform_context_agent and platform_context_agent no longer needs it. The four V5+-era helpers (`get_files_for_module`, `get_api_routes`, `get_report_files`, `search_by_concepts`) had never had callers anyway.

**T2.4** Leave `knowledge/data/` on disk as-is (only `report_reference_cards.json` survives there and it's harmless).

### Tier 3 — Re-expand the sql_writer system prompt

**T3.1** Restore the curated knowledge V8 dropped. Specifically add back into SYSTEM_PROMPT (or place in a SCHEMA-ADJACENT KNOWLEDGE block prepended to each request):
- Display rules (shortId not id; dispute_number format; JOIN organization paths).
- Person-by-name JOIN pattern.
- Soft-delete filter on dispute_line_items.
- Backticking `case` rule (already there).
- Backticking guidance for other reserved words if any.

T3.1 deliberately overlaps Tier 2 in spirit but lives in the prompt template (not in the per-query dynamic context). The split: T2 is *query-specific* rule injection; T3 is *always-on* author guidance.

### Tier 4 — schema_mapper code hygiene (low impact on mission, still worth doing)

**T4.1** Remove `_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`, `COOCCURRENCE_PATH` constant from `schema_mapper.py`. They are dead by every measure (no callers in any version, never-populated input file). This is the only Tier-4 item that's truly mechanical.

**T4.2** Leave `TABLE_DESCRIPTIONS` hardcoded — stable at 31 entries across 6 generations.

**T4.3** Keep the dual schema_catalog paths (root MySQL + knowledge/v10/ Prisma). They serve different consumers. Document the split in `data/README.md`. Unification is a Node 5 (schema_verifier) decision.

**T4.4** After Tier 2 lands (platform_context_agent rewritten with real inputs), the `_parallel_schema_and_context` ThreadPool wrapper becomes useful again — both branches now produce real signal. **Keep the wrapper.** (Earlier "delete it" recommendation was conditional on retiring the agent entirely; with the agent repurposed, it earns its place.)

### Tier 5 — Validation

**T5.1** After Tier 1+2+3 ship, re-run the derived-DOM Phase 1 prompt set (30 prompts) and compare the new pass count to the current 7/30 baseline. The cross-cutting rules' real value shows up in derived queries the LLM would otherwise get subtly wrong (4-due-date OR, revenue rule, Capitol Bridge JSON path).

**T5.2** Add ≥4 new unit tests in `tests/test_sql_writer.py` to assert:
- Schema context is included in the user message sent to Gemini (mock the Gemini client).
- Platform context is included.
- The mandatory-protocol tool order is still honored.
- Cross-cutting rules whose `applies_when` matches the query are surfaced.

### Tier 6 — Out of scope for Node 4 (flag for future)

- Column-level RBAC in `access_control.json` — currently table-level only.
- Automated extraction of more cross-cutting rules from `business_logic.json`'s SQL blobs (the 18 reports almost certainly contain another dozen rules worth mining).
- Schema catalog unification — Node 5.
- Schema_mapper's BM25 scores not exposed in `get_relevant_tables` return type — Risk R2 from OTel handoff. Partial mitigation already in place (`schema.scores_available` flag).

---

## 6. Summary

**My prior Node 4 framing was incomplete.** I focused on dead-code removal (a real but small fix) and recommended retiring platform_context_agent (a real bug — but the right fix is *repurposing*, not retirement).

**The architectural regression that matters:** V8 cut the `{schema_context}` + `{platform_context}` injections from the sql_writer system prompt when it switched to function-calling, and V10 stripped the prompt further. Today the LLM authors SQL with ~20 lines of generic guidance and no upfront schema or business-rule context — it has to discover everything via tool calls, but it doesn't know what it doesn't know.

**The fix in three moves:**
1. Re-wire `state['schema_context']` and `state['platform_context']` into the sql_writer's user message. (Tier 1)
2. Repurpose `platform_context_agent` to read a new hand-curated `knowledge/v10/cross_cutting_rules.json` extracted from inspecting the 18 reports' SQL blobs. (Tier 2)
3. Restore a fraction of V6's curated system-prompt knowledge that V8 cut. (Tier 3)

Schema_mapper dead-code removal stays as Tier 4 — small but worth doing. Schema_catalog unification stays deferred.

**Expected outcome:** derived-DOM Phase 1 pass rate should rise materially. The cross-cutting rules close the exact gap between "the LLM can find tables" and "the LLM writes correct SQL using IDRE's specific conventions".

End of revised research.
