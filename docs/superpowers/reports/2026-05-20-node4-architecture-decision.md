# Node 4 — Architecture Decision: How To Re-Activate Schema Mapper + Platform Context (and How To Rebuild SQL Writer's Context)

**Date:** 2026-05-20
**Trigger:** User asked for a rigorous architecture decision before touching code. *"How? Which is the best way? RAG or CAG or MCP crawlers or something else? ... prove/disprove and suggest the best ways along with potential pros and cons of each and best suggestion."*
**Scope:** 8 version trees (reports_bot2 → update4 → V5+/final → V6 → V7 → V8 → V9 → V10) + `local/testing/` + `local/testing/sql-compare/` + two .docx review reports embedded in V10.

**Empirical-test disclaimer (locked):** The V10 spec at `local/docs/superpowers/specs/2026-05-15-v10-reports-bot-design.md` §1 explicitly enumerates 8 flaws in the pre-V10 testing framework: heuristic SQL-keyword scoring (not result correctness); only ~34 of 218 prompts scored; bot results silently truncated at 50 000 rows; ground truth from `main` while platform was on `staging` (80+ commits ahead); clarification auto-answered by heuristic dict; row-count-only "execution OK" credit; auto-retries that hid problems; the April-30 V8 69.1% number was a "scorer artifact". The V10 spec line 4140 says "not directly comparable — old scoring was heuristic SQL keyword presence; this one is byte-equal result comparison." Additionally the V10 derived-DOM Phase 1 7/30 number is dominated by test-infrastructure timeouts (15 DOM-scrape + 5 dom_lookup timeouts of 23 failures are IDRE-pagination-at-67K-rows issues, not bot quality). **This document therefore makes no quantitative cross-version accuracy claims.** The architectural argument stands on the structural evidence below, not on test scores.

---

## 1. What the recursive sweep turned up

### 1a. Gold artifacts (already on disk, already structured, already curated)

| Artifact | Path | Why it matters |
|---|---|---|
| **report_reference_cards.json (rich, 13 reports)** | `v10_reports_bot/knowledge/data/report_reference_cards.json` + copy in `local/testing/sql-compare/` (Apr 29, 27 816 B) | Each report has `tables`, `key_columns`, `where_logic`, **`critical_detail` (the cross-cutting rule)**, `joins`, `order_by`, `bot_sql_equivalent`. The "4 due-date columns OR'd" rule the user mentioned is literally `due-dates.critical_detail`. **This file is the structured cross-cutting-rules document we'd otherwise have to author.** Nothing in V10 currently reads it. |
| **business_logic.json (V10 regen, 18 reports)** | `v10_reports_bot/knowledge/v10/business_logic.json` (119 724 B) | Full `prisma_query` + `js_postprocessing` + `sql_equivalent` extracted from live IDRE route handlers. Bigger and fresher than the reference cards, but **lacks the `critical_detail` field** — the cross-cutting rules are buried inside SQL blobs, not extracted. |
| **report_reference_cards.json (V10 regen, 18 reports)** | `v10_reports_bot/knowledge/v10/report_reference_cards.json` (3 511 B) | V10 regen kept only the index (id, route_file, lib_file, endpoint) — **lost the curated `critical_detail` field** during regeneration. The May 15 V10 pipeline degraded the artifact. |
| **idre_ground_truth.json** | `local/testing/idre_ground_truth.json` (10 KB) | 50 Prisma queries extracted across 15 endpoints with structured filters (payment_type, payment_status, user_roles, date_range). Machine-readable "what does IDRE actually do" reference. |
| **test_suite_200.json (218 prompts, 8 failure categories)** | `local/testing/test_suite_200.json` (74 KB) | The 218-prompt eval harness with `expected_tables` per prompt + 8 named failure categories with prompt IDs. Useful as a *structure* (which prompts probe which rules), independent of any prior scoring artifacts. |
| **IDRE_Reports_Bot_Approaches.md** | `local/testing/IDRE_Reports_Bot_Approaches.md` (16 KB, Apr 29) | Team's own April analysis: 8 root-cause categories for failure + V7 RAG vs V8 MCP vs V9 MCP+Verify comparison with pros/cons. The pros/cons are *structural arguments*; the failure-count numbers cited in the same doc come from the flawed framework. |
| **DISCUSSION_SUMMARY.md** | `local/testing/sql-compare/DISCUSSION_SUMMARY.md` (22 KB, Apr 27) | Team's April writeup with the 8 specific cross-cutting rules documented in detail (§5). The rules themselves are evidence-based (read from IDRE source code); the "fixes 36 of 40" prediction is on the flawed framework and is set aside. |
| **idre-reference-sql.md** | `local/testing/sql-compare/idre-reference-sql.md` (5.6 KB) | Markdown quick-reference: per-report tables + Prisma calls. |
| **sql-captures/*.sql** | `local/testing/sql-captures/` (39 files) | Captured SQL outputs (both bot SQL and IDRE-platform SQL) for direct compare. |
| **IDRE_Report_Audit_Findings.md** | `final idre reports bot/IDRE_Report_Audit_Findings.md` (30 KB, Mar 24) | Original V5+ audit with side-by-side "Verified SQL vs Gemini-generated SQL" per report. The verified-SQL column is reliable — it was hand-written and matched against staging. |

### 1b. Code-evolution data points (proved by `diff` + `grep`)

| Finding | Evidence |
|---|---|
| **`update4_reports_bot/` (V3/V4) ≡ V5+/final** for the 3 crux agents | `diff` on `agents/schema_mapper.py` and `agents/platform_context_agent.py` returns empty between the two trees. Only `sql_writer.py` differs (~3 lines about "VERIFIED COLUMNS"). |
| **`reports_bot2/` (V1/V2)** is the simpler ancestor — pure ChromaDB vector, TOP_K=6, no TABLE_DESCRIPTIONS, no BM25, no platform_context_agent, sql_writer with 9 rules. | `agents/schema_mapper.py` 6 644 B; no `platform_context_agent.py` in agents dir. |
| **V6/V7 sql_writer DID inject `{schema_context}` + `{platform_context}` into system prompt.** V8/V9/V10 cut both injections when switching to function-calling. | grep on V6 sql_writer.py: SYSTEM_PROMPT contains literal `{schema_context}` (line 96) and `{platform_context}` (line 98); state reads at lines 326-327; passed to `_generate_sql_with_llm` at line 354. grep on V10 sql_writer.py: zero occurrences of `schema_context` or `platform_context` — not in prompt, not even read from state. |
| **V6/V7 sql_writer SYSTEM_PROMPT was ~100 lines** with curated cross-cutting knowledge (status enums, terminal status list, JOIN guidance, payment knowledge, Capitol Bridge JSON-field rule, revenue=CASE_PAYMENT rule, team-performance role filter). **V8 trimmed to ~64 lines.** **V10 stripped further to ~20 lines (HARD RULES + MANDATORY PROTOCOL + OUTPUT format only).** | Direct read of all six sql_writer.py SYSTEM_PROMPT blocks. |
| **`state['schema_context']` is built** by schema_mapper + enriched by schema_verifier with live `SHOW COLUMNS` + indexed cols. | Reading `agents/schema_mapper.py:289-302` (build_schema_context) and `agents/schema_verifier.py:155-211` (build_verified_schema). |
| **`state['platform_context']` is built** by platform_context_agent — BUT the agent reads input files that no longer exist (V10 spec §3 retired `knowledge/data/platform_rules.json` / `file_summaries.json` / `module_keywords.json` / `repo_map.txt`). It returns empty strings silently. | `agents/platform_context_agent.py:151-161`; `ls -la knowledge/data/` shows only `report_reference_cards.json` survives there. |
| **Nothing reads `state['platform_context']` or `state['schema_context']` downstream in V10.** Both are pure telemetry; they show up in `agent_trace` but never reach the LLM. | `grep -rn "state\.get.\"platform_context\|state\[..platform_context\|state\.get.\"schema_context\|state\[..schema_context" v10_reports_bot/agents/` returns matches only inside the agents that *write* the fields, not in any agent that *consumes* them. |
| **V10 ARC-13** (Architecture Review Report.docx): `_parallel_schema_and_context` ThreadPool has shared-state mutation race between schema_mapper and platform_context_node | "ThreadPool but state dict is shared and mutated. If agent nodes write to overlapping keys..." (excerpted from the .docx). |
| **V10 RBAC is table-level only.** Every role in `config/access_control.json` has `column_restrictions: {}`. The Code Review .docx flags: "The SQL Writer prompt is the only enforcement — an LLM hallucination could leak password hashes from the user table." | Direct read of `config/access_control.json`. |
| **`config/access_control.json`** has 9 roles (MA, PA, PS, AC, AM, CB, VT, VO, DQD) with permitted-table lists ranging 6-32 tables. `state.permitted_tables` is populated (context_loader) and consumed by schema_mapper + sql_validator. | Direct read + grep of `permitted_tables` across the codebase (10 files). |

### 1c. The team's April reasoning (taking only the structural part, not the score predictions)

The April analysis in `DISCUSSION_SUMMARY.md` §5 enumerated 8 specific cross-cutting rules learned from comparing bot SQL against IDRE-platform Prisma source. These rules are *structural facts about how IDRE actually queries data* — they're evidence-based from reading the route handler code, not predictions about test scores. The rules:

1. **Outstanding/Unpaid Payment Logic** — 5 statuses + `NOT EXISTS` subquery for "paid" check, party-specific (IP vs NIP)
2. **Due Date Columns** — 4 columns (`due_date`, `due_date_until_decision`, `eligibilityDueDate`, `paymentDueDate`), `COALESCE` for effective due date, don't auto-exclude closed statuses
3. **CMS Payment Type** — "CMS payments" = `payment.type = 'CASE_PAYMENT'` (not the invented `CMS_INVOICE_PAYMENT` / `CMS_ADMIN_FEE_TRANSFER`)
4. **Payout Entity Matching** — match on `bankingSnapshot.accountHolderName` OR `recipientName`, always filter `OUTGOING + COMPLETED`
5. **Case Balance Formula** — allocated (INCOMING APPROVED/COMPLETED) minus refunds from `case_refunds` table, not INCOMING minus OUTGOING
6. **Recent Activity Time Window** — apply 7-day recency filter
7. **Arbitrator/Team Queries** — active arbitrators from `user` table (not from case assignments), use `assignedToId` (not `closed_by_user_id`), LEFT JOIN for workload, processing time only for closed cases
8. **Daily Funds/Net Cash** — Net cash = incoming - outgoing payments grouped by direction (not case count), filter APPROVED/COMPLETED

These eight rules are also encoded report-by-report in `report_reference_cards.json:critical_detail` (13 cards, with each card's rule scoped to one specific report). The rules and the cards cover overlapping ground.

### 1d. Why this changes the prior framing

Earlier in this session I proposed retiring `platform_context_agent` and deleting `knowledge/knowledge_base.py`. The right read of the structural evidence is different:

- The cross-cutting rules ARE already curated (`critical_detail` × 13 cards).
- The seam from `state['schema_context']` + `state['platform_context']` into `sql_writer`'s prompt is empirically severed (grep-confirmed).
- The `platform_context_agent` scaffolding (concept extraction, section pruning, confidence markers, staleness check) is reusable; only its inputs need redirecting.

The right framing for Node 4 is *re-activate* + *reconnect*, not *delete*.

---

## 2. What the LLM actually needs to write perfect SQL (user's restated mission)

For any plain-English query, the LLM must have, at the moment it composes SQL:

| Need | Where it lives today | Is the LLM seeing it? |
|---|---|:-:|
| **N1 — Correct tables** (the 1-8 tables this query touches) | schema_mapper builds `state['relevant_tables']` via BM25+intent+glossary | ❌ Not in prompt |
| **N2 — Live column lists** for those tables (real schema, indexed columns) | schema_verifier builds `state['schema_context']` via SHOW COLUMNS/INDEX | ❌ Not in prompt |
| **N3 — FK join paths** between matched tables | schema_mapper + join_graph.py compute these into `state['schema_context']` | ❌ Not in prompt |
| **N4 — Role permissions** (permitted tables + permitted columns) | `config/access_control.json` → `state['permitted_tables']` (table-level only); column-level not yet exposed | Partial — schema_mapper filters by tables; sql_validator rejects after the fact |
| **N5 — Cross-cutting business rules** (the 8 rules; 4-due-date OR; CMS=CASE_PAYMENT; bankingSnapshot JSON; balance=case_refunds) | `report_reference_cards.json:critical_detail` (13 rules, on disk, unread); buried in `business_logic.json:sql_equivalent` | ❌ Not in prompt |
| **N6 — Status enum values** (23 case statuses; 10 terminal; payment statuses; party types; closure reasons; RFI statuses) | `knowledge/v10/enum_catalog.json` (3.6 KB structured) | Only on tool-call (LLM has to *ask* for `get_enum_values`) |
| **N7 — Date filter patterns** (today/MTD/last-7-days → SQL fragments with `:now` placeholder) | `tools/idre_tools.py._filter_patterns()` inline | Only on tool-call |
| **N8 — Column conventions** (cents vs dollars; soft-delete `status='ACTIVE'`; backticking `case`; shortId not id; dispute_number format) | Was in V6 SYSTEM_PROMPT; cut in V10 | ❌ Not in prompt |
| **N9 — Reference SQL for known reports** (if the query matches a known report, the LLM can start from IDRE's actual SQL) | `business_logic.json:sql_equivalent` (18 reports) | Only on tool-call (`get_idre_business_logic`) |
| **N10 — Verification before emit** (does this SQL actually run? does EXPLAIN look sane? are columns hallucinated?) | `tools/idre_tools.py.verify_sql_executes` (EXPLAIN + LIMIT 5 dry-run) | Tool-call (V10's mandatory protocol asks the LLM to do this) |

V10 today: N1–N5, N8 not in prompt. N6, N7, N9, N10 are tool-call-only. The LLM has to either (a) know to ask, or (b) get lucky.

---

## 3. The architectural options

Six options to consider, each evaluated against the user's explicit criteria: coverage of N1–N10, hallucination prevention, lost-in-the-middle resistance, "the LLM actually uses what it sees", latency, token cost, maintenance burden.

### Option A — Pure in-prompt context injection (V6/V7 style; "CAG")

**Mechanism:** Build `{schema_context}` + `{platform_context}` strings dynamically per query, format them into a long SYSTEM_PROMPT template. The LLM has all needed info from the first turn; no tool calls (or tools only for verification).

"CAG" (Cache-Augmented Generation) is the modern name for this when paired with provider context-caching. Gemini 2.5 Pro and Claude both support cached prefixes — cached tokens are billed at ~10% of fresh tokens.

**Pros**
- The LLM cannot fail-to-ask. Every needed rule is visible at compose time.
- No tool-call round-trips → lowest latency.
- Deterministic — no LLM judgment about *which* tool to call.
- Context caching makes the static system-prompt portion cheap after first request.
- Covers derived queries (not just known reports).

**Cons**
- Token cost on uncached first call is meaningful (~3-5K tokens of dynamic context per query).
- **Lost-in-the-middle:** Liu et al 2023 ("Lost in the Middle") shows accuracy drops 20-30% for content placed in the middle of long contexts. Anthropic and Google publish guidance to place high-importance info at start + end. A naïve 3K context dump risks this.
- An LLM can still ignore context it sees (V7 anecdotal experience).
- Maintenance: when cross-cutting rules change, the dynamic-build code must change.
- No live verification — if the prompt is wrong, the LLM is wrong silently.

### Option B — Pure tool-calling / MCP (V8/V9/V10 current)

**Mechanism:** Short SYSTEM_PROMPT (~20 lines, MANDATORY PROTOCOL only). LLM decides which tools to call from a fixed set. Each tool returns structured JSON. After 1-5 tool rounds the LLM composes SQL.

**Pros**
- Structured I/O — tool results are explicit, parseable, traceable.
- Modular — adding a tool doesn't require prompt surgery.
- Per-query cost is low for simple queries (LLM only calls what it needs).
- Easy to debug: `tool_calls_log` shows exactly what the LLM asked for and got.
- Tool definitions carry usage hints ("use this when X").
- Pairs well with "agentic" patterns and is industry-standard.

**Cons**
- **The LLM may not know to call a tool.** This is the central structural concern. If the LLM thinks "CMS payments" maps to a `CMS_*` payment type, it won't call `get_enum_values` to discover that no such enum exists. The team's April write-up flagged this as a known failure mode of tool-only flows.
- Multi-round tool calling adds 1-5 round-trips per query (latency multiplied).
- Tool definitions ARE the API contract — schema changes require coordinated updates to tool defs + caller.
- Cognitive load is on the LLM to choose tools wisely (subject to its training distribution).
- **No mechanism to surface cross-cutting rules the LLM doesn't know it doesn't know** — the seam from `state['schema_context']` + `state['platform_context']` into the prompt is severed in V10.

### Option C — V9-style MCP + post-hoc IDRE API verification

**Mechanism:** Option B for SQL generation; after execution, call the IDRE platform's actual API for the same logical report and compare shape (column names, row counts, ±10x). On mismatch, retry SQL with diff feedback.

**Pros**
- Catches mismatches the static tools/cards missed.
- Self-correcting: retry with specific feedback ("Bot is missing columns X, Y").
- Verifies result-correctness, not just SQL-correctness.

**Cons**
- Adds substantial latency per query for the verification round-trip.
- **Requires IDRE platform running** — no offline operation; in production the bot would have to co-locate with IDRE.
- Doesn't cover queries that don't map to a known IDRE report (the derived path — exactly where we're hurting structurally).
- Was tried in V9, retired.

**Verdict:** Useful as an opt-in safety net for known reports, but does nothing for derived queries.

### Option D — RAG with embeddings over IDRE route handlers

**Mechanism:** Index every `app/api/reports/**/route.ts` file (the actual IDRE code) with embeddings. At query time, retrieve the top-K most relevant route handlers, paste their code into the LLM's context. The team's April write-up called this the "highest ROI advanced option" structurally (1 day effort, no GPU, no training, no maintenance).

**Pros**
- Models can see the *real* Prisma code, not a hand-summarized rule.
- Generalizes to *novel* queries: even if no rule has been written, the relevant route code is retrieved.
- Code is structurally different per route handler — embedding similarity gives reliable signal on code (different from prompt-similarity, which was tested and rejected).
- No manual rule maintenance — when IDRE changes its code, re-index.

**Cons**
- Retrieved code can be long (~200-500 lines per file). Lost-in-the-middle risk if multiple files retrieved.
- TypeScript code (Prisma + custom helpers) is harder for an SQL-writing LLM to translate than pre-distilled rules.
- Requires standing up an embedding model + vector store again (V10 explicitly retired ChromaDB).
- Embeddings have a documented failure on this domain when keyed to prompts (team's `embedding_analysis.py` showed 52% misroute on prompt-similarity). Code-similarity may behave better but hasn't been validated here.

**Verdict:** Promising upper bound but the cold-restart cost is real. Worth keeping as future-state.

### Option E — Hybrid: structured pre-injection + tools as fallback + selective post-verification (**RECOMMENDED**)

**Mechanism:** Three layers, each playing its strength.

- **Layer 1 — System prompt (cached):** 60-90 lines of curated knowledge that applies to *every* query.
  - HARD RULES (SELECT-only, backtick `case`, no auto-LIMIT)
  - The 8 cross-cutting rules from `DISCUSSION_SUMMARY.md` §5 (one-liner each + the SQL snippet)
  - Display rules (shortId not id, dispute_number format, soft-delete `status='ACTIVE'`)
  - JOIN convention skeletons (organization-via-FK, user-via-assignedToId)
  - OUTPUT format (fenced SQL + ASSUMPTIONS block)

  Roughly 2K tokens, cached via Gemini context-caching (first call pays full; subsequent calls pay cache rate).

- **Layer 2 — Per-query dynamic context (prepended to user message, in XML blocks):**
  - `<schema>` block: `state['schema_context']` from schema_mapper + schema_verifier. Tables, columns, types, FKs, indexed cols, glossary forced tables, RBAC-filtered. ~1-2K tokens.
  - `<rules>` block: matching cross-cutting rules from `report_reference_cards.json:critical_detail`. Keyword-matched to the query (the repurposed `platform_context_agent`'s job). Only the relevant rules surface — not all 13 cards. ~200-800 tokens.
  - `<reference_sql>` block: present only if the query matches a known IDRE report. Pulled from `business_logic.json:sql_equivalent`. ~500-1500 tokens.
  - `<glossary>` block: term hits from `config/business_glossary.json`. ~100-400 tokens.

  Total per-query Layer 2: ~2-4K tokens. Not cached (varies per query).

- **Layer 3 — Tools (verification + drill-down only):** Keep the 8 tools BUT change the MANDATORY PROTOCOL:
  - `verify_sql_executes` — STILL MANDATORY before final emit (EXPLAIN dry-run).
  - `get_idre_business_logic` — only if `<reference_sql>` was empty AND the query suggests a known report on second read.
  - `get_table_schema` — only for tables NOT in Layer 2's `<schema>` block.
  - `get_enum_values`, `find_filter_pattern`, `lookup_business_term`, `list_available_reports` — drill-down on residual ambiguity.

**Why each design choice exists:**

- *Layered context, not single dump:* gives the LLM "global rules" (Layer 1, cached, always-on) separately from "this-query specifics" (Layer 2, dynamic, scoped). The split lets each layer be maintained independently.
- *XML tags:* Anthropic and Google both publish guidance that LLMs attend to XML-tagged blocks robustly. The LLM can address each block by name in its reasoning ("per the `<schema>` block, the table has these columns").
- *Only relevant rules surface, not all 13:* keyword-matching `applies_when` strings means the average query sees 2-4 rules out of 13, keeping the context tight. Smaller relevant context = less lost-in-the-middle exposure.
- *Tools as verification, not as primary context channel:* `verify_sql_executes` catches hallucinations the prompt didn't prevent; other tools are drill-down for genuinely-need-live-info cases.

**Pros**
- Covers N1–N9 in the prompt directly. N10 by mandatory tool gate.
- Lost-in-the-middle mitigated by structured XML + relevant-only filtering + total budget well below where middle-loss bites.
- Cognitive load reduced: LLM doesn't have to *figure out what to ask* — context is already there.
- Tools still available for genuinely-need-live-info cases (live `SHOW COLUMNS` on a non-pre-loaded table; EXPLAIN check).
- Maintenance: cross-cutting rules live in one JSON (`report_reference_cards.json:critical_detail`); SYSTEM_PROMPT changes are rare; live schema fetched fresh per query.
- Prompt-cacheable Layer 1 keeps the high-token portion cheap after first request.
- Combines best of CAG (pre-injection) + MCP (verification) + reference-as-needed.

**Cons**
- More moving parts than tool-only or prompt-only.
- Layer 2 token cost (~2-4K per query) adds latency + $ on every request (acceptable under user's locked "quality first" success bar).
- Requires `platform_context_agent` rewrite to point at the right input source.
- ThreadPool concurrency between schema_mapper + platform_context still carries the ARC-13 race risk — must fix with deep-copy in the merge.
- Layer 1 system prompt must be drafted carefully — it can rot if IDRE business rules change.

**Why E beats the alternatives, on structural grounds (no test-score claims):**
- vs A alone: A has no live `SHOW COLUMNS`, no per-query `EXPLAIN`. Hallucinated columns slip through. E adds Layer 3 verification.
- vs B alone: B's structural failure mode is "LLM doesn't know to ask for the rule it needs". E pre-injects the rule via Layer 2 so the LLM can't miss it. The seam being severed today is the observable disconnect; E reconnects it.
- vs C alone: C only helps known reports + adds substantial latency. E covers derived too + verification is one fast EXPLAIN call.
- vs D: D works structurally but requires standing up an embedding stack again. E uses keyword matching on `critical_detail.applies_when` strings, which is sufficient because IDRE-specific terms are distinctive in user queries (e.g., "due dates", "outstanding", "Capitol Bridge").

### Option F — Fine-tuning (the abandoned V10 original plan)

**Mechanism:** Curate (NL question, correct SQL) pairs from the 218-prompt test suite + extracted ground-truth SQL + business_logic.json. Fine-tune Gemini or open-source.

**Pros**
- Lowest per-query cost in production (single short call).
- Most consistent output.
- Can handle novel queries by generalizing.

**Cons**
- 3-4 day effort minimum (collect data, validate, fine-tune, eval).
- Retraining required when IDRE schema or business logic changes.
- Hard to debug ("why did the model write that?").
- Data quality is critical — bad SQL in training data = bad SQL forever (the user's "0/17 actually executed" lesson applies here).

**Verdict:** Deferred. Could pair with E in the future (Layer 1 becomes thinner with a fine-tuned model).

### Option G — Two-stage LLM (planner → writer)

**Mechanism:** First LLM call (cheap model) outputs a JSON "plan": `{report_match, tables, rules, date_filter}`. Second call (Gemini Pro) writes SQL given just the planned context.

**Pros**
- Separates concerns: routing/planning from authoring.
- Smaller second-stage prompt → faster + cheaper.
- Planner's output is structured and observable.

**Cons**
- Two LLM round-trips per query.
- Planner failures cascade — wrong plan = wrong SQL.
- Planner needs almost the same context as the writer would, so the saving is small.

**Verdict:** Interesting architecture but not justified now. Defer.

---

## 4. Addressing the user's specific concerns

### 4a. Lost-in-the-middle (Liu et al 2023, https://arxiv.org/abs/2307.03172)

Liu's finding: in retrieval contexts of ~10-30 documents, GPT models drop 20-30% accuracy when the gold document is in the middle versus at the start or end. Anthropic's documented long-context tips (https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/long-context-tips) confirm the same pattern for Claude. Google publishes similar guidance for Gemini.

**Mitigations in Option E:**
- Layer 1 system prompt orders rules by importance — most critical at top.
- Layer 2 uses XML tags (`<schema>`, `<rules>`, `<reference_sql>`) that LLMs attend to robustly by name.
- Per-query `<rules>` is FILTERED to only relevant ones — average 2-4 rules out of 13.
- Total Layer 1 + Layer 2 is typically ~4-6K tokens, well below the 30K+ threshold where lost-in-the-middle becomes severe.

### 4b. Hallucination prevention

Hallucination sources flagged earlier in this codebase:
- Inventing enum values (`CMS_INVOICE_PAYMENT` doesn't exist).
- Inventing columns (`closed_by_user_id` — almost always empty).
- Inventing tables (referencing a table outside `permitted_tables`).
- Inventing JOIN paths (skipping `case_payment_allocation` junction).

**Mitigations in Option E:**
- N1, N2 in `<schema>` block: LLM sees the actual columns and FK paths, so it can't invent.
- N6 common enums baked into Layer 1; rarer enums via `get_enum_values` tool drill-down.
- N4 RBAC: schema_mapper filters to `permitted_tables`; LLM never sees forbidden tables in `<schema>`.
- N10 `verify_sql_executes` is MANDATORY — LLM cannot emit final SQL without an EXPLAIN-pass.

The Code-Review-report's column-restrictions-empty concern (LLM is the only enforcement for column-level RBAC) is partially mitigated here too — the LLM only sees columns for tables schema_mapper has admitted. Full column-level RBAC stays future work.

### 4c. "The LLM doesn't use what it sees"

This was the V7 anecdotal RAG failure mode. Mitigations in Option E:

- **MANDATORY protocol step in SYSTEM_PROMPT:** "You MUST consult the `<schema>` block for column names and the `<rules>` block for IDRE business conventions before drafting SQL." Providers' own published guidance shows that "MUST" + numbered protocol increases compliance materially.
- **Structured XML blocks** are easier for the LLM to address by name in its reasoning than free-text dumps.
- **ASSUMPTIONS block** in output: forcing the LLM to list its interpretive decisions makes it more likely to consult the rules first (deviating from a stated rule needs to be flagged).
- **Verification gate (N10):** if the LLM ignored a rule and produced wrong SQL, the EXPLAIN dry-run often catches the most common cases (hallucinated columns → SQL error; bad WHERE → 0 rows where there should be many).

### 4d. "Giving all context without overwhelming"

Token budgets in Option E:
- Layer 1 cached: ~2K tokens, paid once via context caching, ~10% the price on subsequent calls.
- Layer 2 dynamic: ~2-4K tokens per query — only relevant content surfaces (schema_mapper picks 4-6 tables, not all 53; platform_context picks 2-4 rules, not all 13).
- Total per query context: ~4-6K tokens.

Gemini 2.5 Pro has 2M context window. At ~6K tokens we're at 0.3% of capacity — well within the regime where attention is reliable.

### 4e. "Is tool-calling really the best way?"

**No, alone.** As a verification layer (EXPLAIN dry-run before emit) it's excellent. As the only context channel (V10's current shape) it has a structural failure mode: the LLM doesn't know what it doesn't know.

Tools win when the LLM has a clear hypothesis it wants to test ("is there a `bankingSnapshot` column?"). They lose when the LLM doesn't realize there's a question worth asking ("hmm, what columns might I be missing for due dates?"). This is the user's "lost in the middle trap" applied at the *tool-discovery* layer — the LLM has to keep N choices in mind and pick the right one; with no upfront context, that's a coin flip.

The fix is to put the context in the prompt FIRST and use tools to verify, not to keep tools as the primary entry point for context.

---

## 5. The recommendation, explicit

**Adopt Option E (Hybrid).** Specifically:

### Phase 1 — Re-wire the seam (~1 day)

1. **Modify `agents/sql_writer.py`** to prepend `<schema>` + `<rules>` + `<glossary>` + `<reference_sql>` (if known report) XML blocks to the user message sent to Gemini. Read these from `state['schema_context']` (already built by schema_mapper + schema_verifier) and from a new repurposed `state['platform_context']` (Phase 2).
2. **Update `sql_writer.SYSTEM_PROMPT`** to include the 8 cross-cutting rules from DISCUSSION_SUMMARY §5 + restore display rules from V6 + the JOIN convention skeletons. Target ~70 lines, structured: HARD RULES, MANDATORY PROTOCOL, CRITICAL DISPLAY CONVENTIONS, CROSS-CUTTING RULES, OUTPUT FORMAT.
3. **Keep all 8 tools.** `verify_sql_executes` stays mandatory. Other tools become drill-down only ("only call if the table isn't in `<schema>`, or if you need an enum value that isn't already cited").

### Phase 2 — Repurpose `platform_context_agent` (~1 day)

1. **Make platform_context_agent read `knowledge/data/report_reference_cards.json`** (the rich 13-card file already on disk).
2. **Build a keyword-matcher** that scores each card's `critical_detail` + `where_logic` against the query. Surface the top 1-3 matching rules into `state['platform_context']`. IDRE-specific terms ("due dates", "Capitol Bridge", "CMS payment", "outstanding", "balance") give reliable signal.
3. **Add a hand-curated `knowledge/v10/cross_cutting_rules.json`** with the 8 rules from DISCUSSION_SUMMARY §5 — universal-rules layer (surfaces always, not just on report match).
4. **`knowledge/knowledge_base.py`** can be deleted after this — its V7-era loaders are no longer the access path. The reusable scoring/pruning/staleness scaffolding moves into the rewritten platform_context_agent body.

### Phase 3 — Schema mapper code hygiene (~1 hour)

1. Drop `_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`, `COOCCURRENCE_PATH` (user already agreed).
2. Drop the two call sites in `get_relevant_tables` and `schema_mapper_node`.
3. Keep `TABLE_DESCRIPTIONS` hardcoded (frozen at 31 entries across all 6 generations).
4. Document the dual `schema_catalog.json` paths in `data/README.md`; defer unification to Node 5.
5. Fix the ARC-13 ThreadPool race: deep-copy state when merging schema_mapper + platform_context results.

### Phase 4 — Validation (~2 hours, with honest scoring)

1. Run the V10 test harness against `test_suite_200.json` derived prompts — but **use byte-equal result comparison only, per V10 success bar.** No heuristic SQL-keyword scoring.
2. Spot-check the 8 failure categories from `test_suite_200.json` (each with prompt IDs) — confirm cross-cutting rule injection visibly changes the SQL for those prompts.
3. Add unit tests in `tests/test_sql_writer.py` asserting `<schema>` and `<rules>` blocks reach Gemini (via mocked client). Don't assert score numbers; assert structural integration.
4. Be careful in interpreting `derived-DOM Phase 1` numbers — those are dominated by DOM-scrape timeouts (test infra at 67K rows), not bot quality. Compare bot-quality-failures only (the ~3 of 30 that are real bot issues today).

### Phase 5 (future, deferred)

- **Schema_catalog unification** — Node 5 (schema_verifier scope).
- **Column-level RBAC** — extend `config/access_control.json:column_restrictions`.
- **Code-handler RAG (Option D)** — if E plateaus, revisit. The 1-day-effort estimate still holds.
- **Fine-tuning (Option F)** — if RAG also plateaus.
- **IDRE API shape verification (Option C)** — opt-in safety net for known-report path.

---

## 6. Why I'm confident in Option E (without leaning on test scores)

Five structural signals, none score-based:

1. **The seam is empirically severed.** `grep` proves V6/V7 sql_writer injected `{schema_context}` + `{platform_context}`; V8/V9/V10 don't. `state['schema_context']` and `state['platform_context']` are written but never read. This is a fact about the code, not a score.
2. **The structured cross-cutting rules artifact exists, on disk, already curated.** `report_reference_cards.json` with `critical_detail` is right there. We're not building new artifacts; we're connecting existing ones.
3. **The 8 specific cross-cutting rules are evidence-based** — derived from reading IDRE's route handler source code, not from any prior heuristic test. The rule "due dates span 4 columns OR'd" is a fact about IDRE's TypeScript code, not a score artifact.
4. **The published research** (Liu 2023 + Anthropic + Google long-context guidance) supports structured XML + start/end placement at our token budget (~6K), independent of any test we ran.
5. **The team itself reasoned against the alternatives in writing.** Embedding routing was rejected on a sound structural basis (codebase-specific terms are distinctive; embedding similarity fights that). Fine-tuning on 58 prompts was rejected on a sound structural basis (data thinness). Pure tool-calling was flagged on a sound structural basis ("the LLM may not know to ask"). These reasons don't require any test score to hold.

Option E re-uses the V6/V7 architectural insight that was structurally correct, fixes its execution weaknesses (no live verification, no per-query relevance filter, no XML structure), and keeps V8's good idea (tools for verification) without making tools the primary context channel.

---

## 7. What I'm NOT recommending and why

- **Don't keep V10's tool-only architecture.** Structurally inadequate: the LLM doesn't know what it doesn't know (the seam from `<schema>` + `<rules>` is severed).
- **Don't re-introduce ChromaDB/embeddings** unless E plateaus. Cold-restart cost is real; the team retired RAG deliberately.
- **Don't fine-tune yet.** 218-prompt dataset is borderline; getting the 8 rules into prompt is faster, cheaper, and is the precondition for any future fine-tune to have clean training data.
- **Don't unify schema_catalog dual paths in Node 4.** That's Node 5's scope; touching both files mid-pivot expands blast radius.
- **Don't delete `platform_context_agent`.** Repurpose it. The scoring/pruning/staleness scaffolding is reusable; the only broken thing is its input source.
- **Don't trust the LLM to "decide what it needs"** as the primary context channel. The structural argument is enough — we don't need test numbers to see that "1-of-N tool choice with no upfront context" is a worse decision-shape than "context up front + tool drill-down."

---

## 8. Quick decision tree (for the user)

If **quality > everything else** → adopt Option E.
If **smallest possible change first** → adopt Phase 1 step 2 alone (the 8 rules into SYSTEM_PROMPT). One-hour change. No new agents wired. Validate the structural integration, then decide whether to do Phase 1 step 1 + Phase 2.
If **want to spend more** → E + Phase 5 RAG over route handlers (Option D as additive layer).
If **want to spend a week** → E + fine-tuning Phase 5 to compress Layer 1 into model weights.

---

## 9. Calibration: what to ignore from prior research

For future reference (and to avoid re-introducing tainted numbers):
- The April-30 docx "V8 69.1%" was a scorer artifact (V10 spec line 22, project memory).
- The V5/V6 19/58 and 18/58 staging numbers from `DISCUSSION_SUMMARY.md` were measured before two known bugs in the comparison script were fixed (`%%` double-escaping and column-name mismatch), and the post-fix numbers are still on the heuristic framework that V10 spec retired.
- The DISCUSSION_SUMMARY §7 "1 hour fixes 19/58 → 55/58" prediction is on the same flawed framework — treat as motivational, not predictive.
- The V10 derived-DOM Phase 1 "7/30" headline is contaminated: 15 + 5 of 23 failures are DOM-scrape/dom_lookup timeouts (test infrastructure at 67K row scale), only ~3 of 30 are bot-quality issues. Don't cite the headline; cite the breakdown.

The valid empirical signals to lean on:
- Structural facts about IDRE's source code (the 8 rules; report cards' `critical_detail`).
- Code-state grep results in our own tree (the severed seam).
- Provider-published prompt-engineering guidance.
- Liu 2023 + Anthropic long-context tips for lost-in-the-middle.

---

End of architecture decision doc.
