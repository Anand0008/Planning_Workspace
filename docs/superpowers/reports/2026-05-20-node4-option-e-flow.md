# Option E — End-to-End Flow + Worked Example

**Date:** 2026-05-20
**Purpose:** Concretize Option E. Show exactly what would happen for a single user prompt, where each architectural technique fires, and what the LLM sees at the moment it composes SQL. Companion to `2026-05-20-node4-architecture-decision.md`.

---

## 1. Direct answer: yes, CAG + structured retrieval + tools

Option E layers three complementary techniques. Each lives at a different point in the request lifecycle.

| Layer | Technique | When it fires | What it carries | Cached? |
|---|---|---|---|---|
| **L1** | **CAG** (Cache-Augmented Generation) — static rules baked into the cached system prompt | At Gemini call time, every query | ~70 lines: HARD RULES, 8 cross-cutting rules, display conventions, JOIN skeletons, OUTPUT format | Yes — via Gemini context caching |
| **L2** | **Structured per-query retrieval** (lexical, *not* vector-RAG) — keyword/intent matching against on-disk knowledge artifacts | After schema_mapper + platform_context_agent run; before sql_writer composes | `<schema>` (live tables/cols/FKs/indexes), `<rules>` (matching cross-cutting rules), `<reference_sql>` (if known report), `<glossary>` (term hits) | No — varies per query |
| **L3** | **Tools / MCP** — Gemini function-calling | During and after Gemini composes SQL | `verify_sql_executes` (mandatory EXPLAIN gate), `get_table_schema` / `get_enum_values` / `find_filter_pattern` / `lookup_business_term` (drill-down) | n/a |

**Why not embedding-RAG?** L2 is lexical: it matches IDRE-specific terms ("due dates", "Capitol Bridge", "CMS payment", "outstanding") against `applies_when` keyword fields in the knowledge artifacts. The team's `embedding_analysis.py` already showed that prompt-similarity embedding routing misroutes badly in this domain; the IDRE-specific terms are distinctive enough that keyword matching beats embedding similarity here. Vector-RAG stays a Phase 5 future option (Option D in the architecture decision doc), not a Phase 1-2 requirement.

**Why not pure CAG?** L1 alone can't carry per-query specifics (live `SHOW COLUMNS`, the specific 4 tables this query touches, the role's `permitted_tables`). L2 fills that gap. L3 verifies before we trust the output.

**Why not pure tools?** L3 alone has a structural failure: the LLM doesn't know to ask for cross-cutting rules it doesn't realize exist. L1 + L2 close that gap by surfacing the rules up front.

The three layers are complementary, not redundant.

---

## 2. Architecture map

```
                                  STATIC INPUTS
            (refreshed on knowledge-pipeline runs; otherwise read-only)
   ┌──────────────────────────────────────────────────────────────────────┐
   │                                                                      │
   │  schema_catalog.json (root, 308KB)    knowledge/v10/                 │
   │   ↳ MySQL-derived: tables, columns,    ├─ schema_catalog.json (Prisma│
   │     FKs, sample values                 │   - newer model list)       │
   │                                        ├─ business_logic.json (18    │
   │  knowledge/data/                       │   reports + full SQL equiv) │
   │   └─ report_reference_cards.json       ├─ enum_catalog.json          │
   │      (13 cards w/ critical_detail —    └─ cross_cutting_rules.json   │
   │       L2 reads this)                       (NEW — 8 universal rules) │
   │                                                                      │
   │  config/access_control.json (9 roles)   config/business_glossary.json│
   │                                                                      │
   └──────────────────────────────────────────────────────────────────────┘
                                       │
                                       ▼
   ┌──────────────────────────────────────────────────────────────────────┐
   │                       PIPELINE (LangGraph state machine)             │
   │                                                                      │
   │   user query                                                         │
   │       │                                                              │
   │       ▼                                                              │
   │  [1] router  ─────► known-report? → IDRE API client → END (1:1 path) │
   │       │                                                              │
   │       │ derived                                                      │
   │       ▼                                                              │
   │  [2] context_loader   (resolves "it"/"last query", loads RBAC, glossary)
   │       │                                                              │
   │       ▼                                                              │
   │  [3] ambiguity_scorer ─► [4] clarification_agent                     │
   │                                  │                                   │
   │                                  ▼ (or auto-skipped)                 │
   │  ┌───────────────────────────────────────────────────────────────┐  │
   │  │   [5]  parallel_schema_and_context  (ThreadPool, deep-copy)   │  │
   │  │   ┌─────────────────────┐    ┌────────────────────────────┐   │  │
   │  │   │ schema_mapper       │    │ platform_context_agent     │   │  │
   │  │   │  BM25 + intent regex│    │  (repurposed in Opt E)     │   │  │
   │  │   │  + glossary forced  │    │  reads report_reference_   │   │  │
   │  │   │  + role filter      │    │  cards.json:critical_detail│   │  │
   │  │   │  + join_graph FK    │    │  + cross_cutting_rules.json│   │  │
   │  │   │  + TABLE_DESCs      │    │  keyword-matches query     │   │  │
   │  │   │  → schema_context   │    │  → platform_context        │   │  │
   │  │   └─────────────────────┘    └────────────────────────────┘   │  │
   │  └───────────────────────────────────────────────────────────────┘  │
   │       │                                                              │
   │       ▼                                                              │
   │  [6] schema_verifier  (live SHOW COLUMNS + SHOW INDEX, cached;       │
   │                        ENRICHES state['schema_context'] with         │
   │                        INDEXED markers + drift detection)            │
   │       │                                                              │
   │       ▼                                                              │
   │  ┌───────────────────────────────────────────────────────────────┐  │
   │  │   [7]  sql_writer                                              │  │
   │  │   ┌──────────────────┐                                         │  │
   │  │   │  Gemini 2.5 Pro  │                                         │  │
   │  │   │   ▲              │                                         │  │
   │  │   │   │  SYSTEM_PROMPT (L1 / CAG, cached ~70 lines)            │  │
   │  │   │   │   ├─ HARD RULES                                        │  │
   │  │   │   │   ├─ 8 CROSS-CUTTING RULES                             │  │
   │  │   │   │   ├─ DISPLAY RULES                                     │  │
   │  │   │   │   ├─ JOIN SKELETONS                                    │  │
   │  │   │   │   └─ MANDATORY PROTOCOL + OUTPUT FORMAT                │  │
   │  │   │   │                                                        │  │
   │  │   │   │  USER MESSAGE (L2 / structured retrieval)              │  │
   │  │   │   │   ├─ <query>                                           │  │
   │  │   │   │   ├─ <schema>      ← state['schema_context']           │  │
   │  │   │   │   ├─ <rules>       ← state['platform_context']         │  │
   │  │   │   │   ├─ <reference_sql> (if known report match)           │  │
   │  │   │   │   ├─ <glossary>    ← state['glossary_matches']         │  │
   │  │   │   │   └─ <role>        ← state['permitted_tables']         │  │
   │  │   │   │                                                        │  │
   │  │   │   ▼  TOOLS (L3 / MCP):                                     │  │
   │  │   │      ┌──────────────────────────────────────────────┐      │  │
   │  │   │      │ MANDATORY: verify_sql_executes (EXPLAIN gate)│      │  │
   │  │   │      │ OPTIONAL:  get_table_schema (drill-down)     │      │  │
   │  │   │      │            get_enum_values                   │      │  │
   │  │   │      │            get_idre_business_logic           │      │  │
   │  │   │      │            find_filter_pattern               │      │  │
   │  │   │      │            lookup_business_term              │      │  │
   │  │   │      └──────────────────────────────────────────────┘      │  │
   │  │   │                                                            │  │
   │  │   │  emits: <SQL> + ASSUMPTIONS                                │  │
   │  │   └──────────────────────────────────────────────────────────┘  │  │
   │       │                                                              │
   │       ▼                                                              │
   │  [8] sql_validator (SELECT-only / table allow-list / column exists / │
   │                     role permission re-check)                        │
   │       │                                                              │
   │       ▼ (or → debugger retry loop, max 3)                           │
   │  [9] executor (substitutes :now, runs on RDS, 50K row cap)           │
   │       │                                                              │
   │       ▼                                                              │
   │  [10] post_processor (urgency labels, cents→dollars, dispute_number) │
   │       │                                                              │
   │       ▼                                                              │
   │  [11] output_formatter (cell-level: currency / date / locale)        │
   │       │                                                              │
   │       ▼                                                              │
   │  [12] response_formatter (chart selection + 3 parallel Gemini calls  │
   │                           for explanation/narrative/suggestions)     │
   │       │                                                              │
   │       ▼                                                              │
   │  [13] audit_trail → END                                              │
   │                                                                      │
   └──────────────────────────────────────────────────────────────────────┘
```

The three layers map to specific points in the diagram:
- **L1 (CAG)** is the cached SYSTEM_PROMPT block in node [7].
- **L2 (lexical retrieval)** is the work done by nodes [5] + [6] feeding the USER MESSAGE block in [7].
- **L3 (tools)** is the inner tool-call loop attached to Gemini in [7], plus the executor in [9] as a final ground-truth check.

---

## 3. Worked example — the data flowing through

**Prompt:** *"List cases where due dates have passed, grouped by assigned arbitrator, only for active disputes"*

This prompt exercises five distinct mechanisms: 4-due-date OR rule, organization/arbitrator JOIN rule, glossary expansion ("active disputes"), terminal-status filter, and role-filter for arbitrator queries. Good single example.

**User context:** `user_role = "MA"` (Master Admin), `session_id = "s_1234"`, `now_anchor_iso = "2026-05-20T08:00:00Z"`, no conversation history.

### Step-by-step trace

#### [1] `router_node`
- Reads: `user_query`.
- Action: tests 12 signatures (`due-dates`, `case-balance`, `team-performance`, etc). The prompt is a compositional derived query, not a clean known-report match — `team-performance` and `due-dates` partially match, but the combination doesn't.
- Output: `state['router_decision'] = {"path": "derived", "reason": "no_single_signature_match"}`. Pipeline continues to derived path.

#### [2] `context_loader_node`
- Reads: `user_query`, `user_role`, `conversation_history`.
- Action: no "it/that" reference, so `resolved_query = user_query`. Loads role permissions via `utils/permissions.py`. Detects glossary term: `active disputes` → maps to glossary entry `"active dispute"` with `sql_filter = "status NOT IN (<terminal_statuses>)"`.
- Output: `state['permitted_tables'] = [<32 tables for MA>]`, `state['resolved_query'] = <same>`, `state['glossary_matches'] = [{term: "active dispute", sql_filter: "status NOT IN (...)", applies_to_tables: ["case"]}]`.

#### [3] `ambiguity_scorer_node`
- Reads: `resolved_query`.
- Action: runs flag detectors (vague_time, vague_quantity, ambiguous_metric, etc). "due dates have passed" is concrete; "active disputes" is concrete (glossary-resolved). Score ≈ 0.10, below threshold 0.30.
- Output: `state['ambiguity_score'] = 0.10`, no flags.

#### [4] `clarification_agent_node`
- Below threshold → fast-path skip, sets `state['needs_clarification'] = False`. Pipeline continues.

#### [5] `parallel_schema_and_context` (ThreadPool of two agents)

**[5a] `schema_mapper_node`** runs concurrently:
- `_compute_dynamic_k(query)` → K=6 (medium complexity, 12 words, 1 connector).
- `_bm25_rank` over `TABLE_DESCRIPTIONS` (31 entries): top hits are `case`, `arbitration_decision`, `case_action`. BM25 picks up "cases" → `case`, "arbitrator" → bonus on `case_action` because the description mentions assigned arbitrators.
- `_detect_intent_tables(query)`: `_PERSON_NAME_PATTERN` matches "arbitrator" → forces `user` into the set.
- `_decompose_query`: single query, no decomposition.
- Glossary-forced: `active dispute` applies to `case` → already in.
- After role filter (`permitted_tables` for MA includes both): final set = `["case", "user", "arbitration_decision"]`.
- `build_schema_context(["case", "user", "arbitration_decision"])`:
  - For `case`: TABLE_DESCRIPTIONS + columns from root schema_catalog + FKs + sample values.
  - For `user`: same.
  - For `arbitration_decision`: same.
  - `join_graph.get_join_context(...)`: returns `case ↔ user (direct FK on assignedToId)` and `case ↔ arbitration_decision (direct FK on caseId)`.
  - `format_glossary_context(...)`: appends "GLOSSARY: active dispute → status NOT IN (...)".
- Output: `state['relevant_tables'] = ["case", "user", "arbitration_decision"]`, `state['schema_context'] = <~1.8 KB string>`.

**[5b] `platform_context_node`** (repurposed per Option E) runs concurrently:
- Read `knowledge/data/report_reference_cards.json` (13 cards) and `knowledge/v10/cross_cutting_rules.json` (8 universal rules).
- For each card, compute keyword-match score against the query. Top matches:
  - `due-dates` card → `critical_detail` says "IDRE checks ALL 4 due date columns via OR conditions: due_date, due_date_until_decision, eligibilityDueDate, paymentDueDate". Match score: high ("due dates" + "passed").
  - `team-performance` card → mentions assigned arbitrators. Match score: medium.
  - `case-analytics` card → mentions active vs closed cases. Match score: low.
- For each universal rule, same keyword test:
  - `due_date_handling` → matches "due dates".
  - `team_performance_role_filter` → matches "arbitrator".
  - `terminal_statuses` → matches "active disputes" (indirect via glossary).
  - Others (CMS, Capitol Bridge, refunds, etc.) → no match, filtered out.
- Assemble `platform_context`: top 3-4 surfaced rules with their `applies_when` + `rule` + `sql_snippet`. Total ~600 tokens.
- Output: `state['platform_context'] = <~600-token string>`.

**Merge:** ThreadPool joins. Per ARC-13 fix (Option E Phase 3): deep-copy state before merge, write both agents' new keys, recompute combined `agent_trace`.

#### [6] `schema_verifier_node`
- Reads: `state['relevant_tables']` = `["case", "user", "arbitration_decision"]`.
- Action: for each table, fetches live `SHOW COLUMNS FROM <table>` + `SHOW INDEX FROM <table>` (cached per-process). Annotates each column with `INDEXED` marker. Detects drift vs `data/schema_snapshot.json`.
- For `case`: reveals all current columns including `due_date`, `due_date_until_decision`, `eligibilityDueDate`, `paymentDueDate`, `assignedToId`, `status`, `statusChangedAt`, etc. Marks `due_date`, `assignedToId`, `status`, `createdAt` as INDEXED.
- For `user`: reveals `id`, `name`, `email`, `role`. Marks `id`, `role` as INDEXED.
- Output: prepends "--- LIVE SCHEMA (verified via SHOW COLUMNS) ---" + the per-table `=== VERIFIED COLUMNS: \`case\` ===` blocks to `state['schema_context']`.

#### [7] `sql_writer_node` (THE KEY NODE — Option E's change concentrates here)

**Step 7a — Build the LLM input:**

```
SYSTEM_PROMPT (cached, L1):
-------------------------------------------------------------
You are a MySQL expert writing SELECT queries for IDRE.

HARD RULES
1. SELECT-only.
2. Always backtick `case` (MySQL reserved word).
3. Do NOT add LIMIT unless the user asks for a top-N.

CROSS-CUTTING RULES (always apply if the query touches the area):

[R1: Outstanding payments] — 5 statuses + NOT EXISTS pattern; see <rules> if active.
[R2: Due dates] — 4 columns OR'd; see <rules> if active.
[R3: CMS payments] — payment.type = 'CASE_PAYMENT', never CMS_INVOICE_PAYMENT.
[R4: Payouts to entities] — match on bankingSnapshot.accountHolderName OR recipientName.
[R5: Case balance] — allocated INCOMING - case_refunds; not INCOMING - OUTGOING.
[R6: Recent activity] — 7-day filter when prompt says "recent/today/this week".
[R7: Arbitrator/team queries] — filter user.role IN ('arbitrator', 'arbitrator-contractor', 'admin-support', 'eligibility-specialist'); use LEFT JOIN.
[R8: Daily funds] — net cash = incoming - outgoing payments by direction.

DISPLAY RULES
- Always SELECT `case`.shortId AS dispute_number (not id).
- Dispute_line_items: filter status = 'ACTIVE' (soft-delete).
- Use human-readable aliases.

JOIN SKELETONS
- case ↔ user: JOIN `user` ON `case`.`assignedToId` = `user`.`id`.
- case ↔ payment: JOIN case_payment_allocation cpa ON cpa.caseId = case.id; JOIN payment p ON p.id = cpa.paymentId.
- case ↔ organization (NIP): JOIN organization ON case.nonInitiatingPartyOrganizationId = organization.id.
- case ↔ organization (IP): JOIN organization ON case.initiatingPartyOrganizationId = organization.id.

MANDATORY PROTOCOL
1. Consult <schema> for column names. Use ONLY columns listed there.
2. Consult <rules> for IDRE-specific conventions; apply each that fits.
3. If <reference_sql> is present, use it as your starting point.
4. Before declaring SQL final, call verify_sql_executes. If it errors, fix and re-verify. Max 3 verification rounds.

OUTPUT
```sql
<final SQL>
```
ASSUMPTIONS:
- <one line per interpretive decision>
-------------------------------------------------------------

USER MESSAGE (L2):
<query>
List cases where due dates have passed, grouped by assigned arbitrator, only for active disputes.
</query>

<schema>
--- LIVE SCHEMA (verified via SHOW COLUMNS) ---

=== VERIFIED COLUMNS: `case` ===
  - id (varchar(36) NOT NULL [PRI]) (INDEXED)
  - shortId (varchar(64) NULL) (INDEXED)
  - status (varchar(64) NULL) (INDEXED)
  - due_date (datetime(3) NULL) (INDEXED)
  - due_date_until_decision (datetime(3) NULL)
  - eligibilityDueDate (datetime(3) NULL)
  - paymentDueDate (datetime(3) NULL)
  - assignedToId (varchar(36) NULL) (INDEXED)
  - createdAt (datetime(3) NULL) (INDEXED)
  - statusChangedAt (datetime(3) NULL)
  - initiatingPartyOrganizationId (varchar(36) NULL)
  - nonInitiatingPartyOrganizationId (varchar(36) NULL)
  - ...
  INDEXED columns: id, shortId, status, due_date, assignedToId, createdAt
  TIP: Use indexed columns in WHERE clauses.

=== VERIFIED COLUMNS: `user` ===
  - id (varchar(36) NOT NULL [PRI])
  - name (varchar(255) NULL)
  - email (varchar(255) NULL)
  - role (varchar(64) NULL) (INDEXED)
  ...

=== VERIFIED COLUMNS: `arbitration_decision` ===
  - id (varchar(36) NOT NULL [PRI])
  - caseId (varchar(36) NULL) (INDEXED)
  - awardRecipient (varchar(64) NULL)
  - decisionType (varchar(64) NULL)
  ...

=== Suggested JOIN paths between relevant tables ===
-- case ↔ user  (direct FK)
JOIN `user` ON `case`.`assignedToId` = `user`.`id`

-- case ↔ arbitration_decision  (direct FK)
JOIN `arbitration_decision` ON `arbitration_decision`.`caseId` = `case`.`id`

GLOSSARY: "active disputes" — status NOT IN ('CLOSED_DEFAULT', 'CLOSED_INITIATING_PARTY', 'CLOSED_NON_INITIATING_PARTY', 'CLOSED_ADMINISTRATIVE', 'CLOSED_SPLIT_DECISION', 'NOTICE_OF_DISMISSAL_NON_PAYMENT', 'CLOSED_DEFAULT_IP', 'CLOSED_DEFAULT_NIP', 'INELIGIBLE', 'FINAL_DETERMINATION_RENDERED')
</schema>

<rules>
[R2: due_date_handling] from due-dates report card
  When: query mentions due dates, deadlines, overdue, urgent, upcoming
  Rule: IDRE computes a case's primary due date by COALESCE across 4 columns in this order: due_date, eligibilityDueDate, paymentDueDate, due_date_until_decision. To filter cases with ANY due date passed, OR-test all 4 columns.
  SQL snippet:
    WHERE (c.due_date < NOW()
        OR c.eligibilityDueDate < NOW()
        OR c.paymentDueDate < NOW()
        OR c.due_date_until_decision < NOW())

[R7: team_performance_role_filter] from team-performance report card
  When: query asks about team or arbitrator performance, assigned-to filtering
  Rule: filter user.role IN ('arbitrator', 'arbitrator-contractor', 'admin-support', 'eligibility-specialist'). Use LEFT JOIN to include 0-case users.
</rules>

<reference_sql>
(Not surfaced — this query doesn't fully match a single known report. See <rules> for the relevant report-card extracts.)
</reference_sql>

<role>
Role MA (Master Admin) — permitted_tables (32): case, user, arbitration_decision, ... (you may use any of these).
</role>
```

**Step 7b — Gemini composes SQL, drawing on L1 + L2:**

Gemini sees:
- L1: rules R2 ("4 columns OR'd") and R7 ("filter user.role IN ...") are FLAGGED as applicable for due-date queries and arbitrator queries respectively, plus mandatory protocol.
- L2 `<schema>`: confirms all 4 due-date columns exist on `case`; confirms `assignedToId` is the FK; INDEXED markers.
- L2 `<rules>`: gives the exact SQL snippet for the OR-pattern and the role filter.
- L2 `<schema>` GLOSSARY: gives the exact terminal-status list.

Gemini drafts:

```sql
SELECT
    u.id   AS arbitrator_id,
    u.name AS arbitrator_name,
    COUNT(c.id) AS overdue_active_cases
FROM `case` c
LEFT JOIN `user` u ON c.assignedToId = u.id
WHERE (
        c.due_date              < NOW()
     OR c.due_date_until_decision < NOW()
     OR c.eligibilityDueDate    < NOW()
     OR c.paymentDueDate        < NOW()
      )
  AND c.status NOT IN (
        'CLOSED_DEFAULT','CLOSED_INITIATING_PARTY','CLOSED_NON_INITIATING_PARTY',
        'CLOSED_ADMINISTRATIVE','CLOSED_SPLIT_DECISION','NOTICE_OF_DISMISSAL_NON_PAYMENT',
        'CLOSED_DEFAULT_IP','CLOSED_DEFAULT_NIP','INELIGIBLE','FINAL_DETERMINATION_RENDERED'
      )
  AND u.role IN ('arbitrator','arbitrator-contractor','admin-support','eligibility-specialist')
GROUP BY u.id, u.name
ORDER BY overdue_active_cases DESC
```

with `ASSUMPTIONS:` block listing the 3 interpretive choices.

**Step 7c — Mandatory verification (L3):**

Per MANDATORY PROTOCOL step 4, Gemini calls `verify_sql_executes(sql=...)`. Tool dispatch:
- Engine connects to read-replica.
- Runs `EXPLAIN <sql>` — checks for `ALL` access type with > 100K rows scanned.
- Runs `<sql> LIMIT 5` as a dry execution.
- Returns: `{"ok": true, "explain": {"full_scan_tables": [], "total_rows": 8423}, "preview_count": 5}`.

Gemini receives "ok" → emits this as the final SQL. (Had it errored — e.g., hallucinated column — the tool returns the DB error string; Gemini gets one retry round to fix.)

**Step 7d — sql_writer emits:**
- `state['generated_sql'] = <the SQL above>`
- `state['assumptions'] = ["due dates passed = any of 4 due-date columns < NOW()", "active disputes = status NOT IN terminal_statuses per glossary", "arbitrator role filter applied per team-performance rule"]`
- `state['explain_plan'] = {"full_scan_tables": [], "warning": false}`
- `state['token_usage'] = {input: <cached + dynamic>, output: <small>}`

#### [8] `sql_validator_node`
- Validates SELECT-only ✓; extracts referenced tables `{case, user}` — both in `permitted_tables` ✓; validates column references against catalog ✓; cost estimate from explain_plan ✓.
- Routes to `executor`.

#### [9] `executor_node`
- Substitutes `:now` if present (not in this query).
- Connects to staging RDS, executes with 50K row cap.
- Returns rows. Updates `state['query_result']`, `state['row_count']`.

#### [10–12] Post-processor → output_formatter → response_formatter
- post_processor adds derived columns (e.g., adds an `urgency_level` per row computed from how far past `NOW()` each case is).
- output_formatter applies cell formatting (no currency or dates needing locale conversion here, just integer count).
- response_formatter selects a chart type (bar chart) and fires 3 parallel Gemini calls for explanation / narrative / suggested follow-up queries.

#### [13] `audit_trail` → END
- Writes the audit_log.jsonl entry (prompt, resolved query, role, SQL, latency, tokens, retry_count).
- Pipeline returns the result envelope.

---

## 4. What's different from V10 today — side-by-side

Same prompt under V10 current vs Option E.

| | V10 today | Option E |
|---|---|---|
| `state['schema_context']` built? | Yes (schema_mapper + schema_verifier) | Yes (unchanged) |
| `state['platform_context']` built? | Yes, but returns "" (inputs gone) | Yes, with 2-4 cross-cutting rules |
| `schema_context` reaches sql_writer prompt? | **No** | **Yes** (in `<schema>` block) |
| `platform_context` reaches sql_writer prompt? | **No** | **Yes** (in `<rules>` block) |
| SYSTEM_PROMPT length | ~20 lines | ~70 lines (CAG with 8 rules + display + JOIN) |
| Does the LLM see the 4-due-date rule? | Only if it knows to call `get_idre_business_logic` AND the prompt happens to match the due-dates card | **Yes**, surfaced upfront in `<rules>` |
| Does the LLM see the arbitrator role filter rule? | Only if it knows to call `lookup_business_term` | **Yes**, surfaced upfront in `<rules>` |
| Mandatory EXPLAIN before emit? | Yes (V10's MANDATORY PROTOCOL step 5) | Yes (kept) |
| Number of tool round-trips for this query | ~3-5 (tool-discovery) | 0-1 (just `verify_sql_executes`) |

---

## 5. Where each layer prevents what failure mode

| Failure mode | V10 today | Option E mitigates via |
|---|---|---|
| LLM checks only 1 of 4 due-date columns | Highly likely (no signal in prompt) | L2 `<rules>` block has R2 with exact SQL snippet; L1 SYSTEM_PROMPT names R2 by header |
| LLM invents `CMS_INVOICE_PAYMENT` | Possible (only `get_enum_values` would prevent, if called) | L1 R3 names the rule; if query mentions "CMS", L2 surfaces the report card with `CASE_PAYMENT` snippet |
| LLM uses `closed_by_user_id` instead of `assignedToId` | Possible (only `get_table_schema` would prevent) | L2 `<schema>` lists actual columns; `closed_by_user_id` not in the list |
| LLM joins through wrong organization FK | Possible | L1 JOIN SKELETONS section + L2 `<schema>` join hints both surface the FK paths |
| LLM hallucinates a column | Possible (only EXPLAIN catches it) | L2 `<schema>` lists actual columns; EXPLAIN gate (L3) catches anything missed |
| LLM forgets RBAC | Possible | schema_mapper pre-filters tables; `<role>` block names allowed set; sql_validator final check |
| LLM forgets the "active disputes" glossary | Possible | `<schema>` GLOSSARY block surfaces the terminal-status list literally |
| LLM gets wrong refund accounting | Possible | L1 R5 names the rule; L2 surfaces the case-balance card if relevant |
| LLM forgets time-window filter | Possible | L1 R6 names the rule; L2 surfaces if "recent/today/week" is in the query |
| Bot still fails for novel queries | n/a | All cards + universal rules still surface based on keyword matches; tools available as backup; final EXPLAIN gate |

---

## 6. A simpler example for contrast — a known-report match

**Prompt:** *"Show me the due dates report"*

#### [1] Router
- Signature for `due-dates` matches.
- `state['router_decision'] = {"path": "known", "report_id": "due-dates"}`.
- Pipeline branches to **IDRE API client path**.

#### IDRE API client
- Calls `GET /api/reports/due-dates` against the local IDRE platform.
- Parses response, sets `state['idre_api_response']`.
- Sets `state['formatted_response']` from the API result.
- Routes directly to `audit_trail` → END.

Known-report path bypasses sql_writer entirely. Option E's L1/L2/L3 don't fire here — they're for the derived path. The router cleanly separates the two.

---

## 7. Token-budget worksheet for the worked example

Approximate token counts for the derived-path Gemini call:

| Component | Tokens | Cached? |
|---|---|---|
| L1 SYSTEM_PROMPT | ~1 800 | Yes (~10% of fresh rate on subsequent calls) |
| L2 `<query>` | ~30 | No |
| L2 `<schema>` (3 tables, verified columns, FK paths, glossary) | ~1 500 | No |
| L2 `<rules>` (2 rules with snippets) | ~400 | No |
| L2 `<reference_sql>` (empty / note) | ~30 | No |
| L2 `<role>` | ~120 | No |
| Total input | ~3 900 | of which 1 800 cached |
| Output (SQL + assumptions) | ~250 | n/a |

Gemini 2.5 Pro has a 2M token context. 3.9K is 0.2% of capacity. The lost-in-the-middle regime starts around 30-60K. We're well clear.

Per-query cost roughly halves once L1 is cached (Gemini context-cache pricing).

---

## 8. State-mutation map (what each agent writes to `GraphState`)

For traceability — each agent writes a known subset of state keys. The race that ARC-13 flagged is between [5a] and [5b] writing into a shared dict; Option E Phase 3 fixes this by deep-copying state before the ThreadPool, having each agent return its delta, and merging into a fresh dict after both complete.

| Agent | Writes |
|---|---|
| [1] router | `router_decision`, `idre_api_response` (known path) |
| [2] context_loader | `resolved_query`, `permitted_tables`, `glossary_matches`, `entity_registry`, `now_anchor_iso` |
| [3] ambiguity_scorer | `ambiguity_score`, `ambiguity_flags` |
| [4] clarification_agent | `needs_clarification`, `clarification_question` |
| [5a] schema_mapper | `relevant_tables`, `schema_context` |
| [5b] platform_context_agent (repurposed) | `platform_context` |
| [6] schema_verifier | enriches `schema_context` in place |
| [7] sql_writer | `generated_sql`, `assumptions`, `token_usage`, `explain_plan`, `tool_calls_log` |
| [8] sql_validator | sets/clears `error_message`; clears `validated_sql` |
| [9] executor | `query_result`, `row_count`, `execution_error`, `was_capped` |
| [10] post_processor | augments `query_result` with computed columns; `computed_column_tooltips` |
| [11] output_formatter | `cell_styles`, formatted display values |
| [12] response_formatter | `formatted_response`, `chart_config`, `query_explanation`, `query_narrative`, `proactive_suggestions` |
| [13] audit_trail | writes to `data/audit_log.jsonl`; doesn't change state |

---

## 9. The visual headline

```
                ┌─────────────────────────────────────────────┐
                │                                             │
   USER PROMPT ─┼──► ROUTER ──► KNOWN PATH ──► IDRE API ──┐   │
                │      │                                  │   │
                │      └──► DERIVED PATH                  │   │
                │             │                           │   │
                │     ┌───────┴───────┐                   │   │
                │     │ context_loader│                   │   │
                │     │ ambiguity     │                   │   │
                │     │ clarification │                   │   │
                │     └───────┬───────┘                   │   │
                │             │                           │   │
                │             ▼                           │   │
                │   ┌─────────────────────┐               │   │
                │   │ schema_mapper       │  builds       │   │
                │   │ + schema_verifier   │  <schema>     │   │
                │   │ (BM25 + intent +    │               │   │
                │   │  live SHOW COLUMNS) │               │   │
                │   └─────────────────────┘               │   │
                │                                         │   │
                │   ┌─────────────────────┐               │   │
                │   │ platform_context    │  builds       │   │
                │   │ (lexical match over │  <rules>      │   │
                │   │  report cards +     │               │   │
                │   │  universal rules)   │               │   │
                │   └─────────┬───────────┘               │   │
                │             │                           │   │
                │             ▼                           │   │
                │   ┌──────────────────────────────┐      │   │
                │   │ sql_writer  (Gemini 2.5 Pro) │      │   │
                │   │                              │      │   │
                │   │  ╔══════════════════════════╗│      │   │
                │   │  ║  L1: CACHED SYSTEM_PROMPT║│ CAG  │   │
                │   │  ║  (8 rules + display +    ║│      │   │
                │   │  ║   JOIN skeletons +       ║│      │   │
                │   │  ║   MANDATORY PROTOCOL)    ║│      │   │
                │   │  ╚══════════════════════════╝│      │   │
                │   │  ┌──────────────────────────┐│      │   │
                │   │  │ L2: USER MESSAGE         ││Retrv │   │
                │   │  │  <query>                 ││      │   │
                │   │  │  <schema>                ││      │   │
                │   │  │  <rules>                 ││      │   │
                │   │  │  <reference_sql>         ││      │   │
                │   │  │  <glossary>              ││      │   │
                │   │  │  <role>                  ││      │   │
                │   │  └──────────────────────────┘│      │   │
                │   │              │               │      │   │
                │   │              ▼               │      │   │
                │   │  ┌──────────────────────────┐│      │   │
                │   │  │ L3: MANDATORY            ││ MCP  │   │
                │   │  │  verify_sql_executes     ││ tools│   │
                │   │  │ + drill-down tools opt'l ││      │   │
                │   │  └──────────────────────────┘│      │   │
                │   └──────────────┬───────────────┘      │   │
                │                  │ SQL + ASSUMPTIONS    │   │
                │                  ▼                      │   │
                │   sql_validator → executor →            │   │
                │   post_processor → output_formatter →   │   │
                │   response_formatter → audit_trail ─────┤   │
                │                                         │   │
                └──────────────── RESULT TO USER ─────────┘   │
                                                              │
                                       ◄──────────────────────┘
```

---

End of flow + visualization doc.
