# V10 Reports Bot — Architecture Justification

**Purpose:** for every design choice in V10, explain *why we made it* — grounded in the actual V5+→V10 history and the live codebase. Each section cites filename:line and references the prior version it replaces.

**Audience:** internal team, technical-leaning client engineers, future maintainers.

**Last updated:** 2026-05-21

---

## How V10 came to be

V10 is not a re-architecture. It is the **resolution of three regressions** that accumulated across V7 → V9, plus a 10-node audit that re-justified every component still in the pipeline.

The three regressions V10 fixes:

1. **V7's embedding swap hurt accuracy.** V6 used `all-MiniLM-L6-v2` for schema retrieval via ChromaDB. V7 replaced it with the code-aware `jinaai/jina-embeddings-v2-base-code` (7B). The intent was better code understanding. The result: **−20.6% accuracy vs V8** (cited in `local/docs/superpowers/specs/2026-05-15-v10-reports-bot-design.md` §3). V10 dropped vector retrieval entirely.

2. **V8's MCP/tool-use shift orphaned schema_context + platform_context.** When V8 replaced RAG with Gemini function calling, the agent code kept *writing* `state["schema_context"]` and `state["platform_context"]` but the SQL Writer no longer *read* them. The pipeline still functioned; the LLM just lost the rule injection it used to receive. This regression went unnoticed until the V10 Node 4 deepdive (`local/docs/superpowers/reports/2026-05-20-node4-applied.md`). V10 reconnected the pipe via XML-wrapped blocks in the SQL Writer's user message.

3. **V9's runtime verifier returned only +1.5%.** V9 added an `idre_verifier` agent that called live IDRE APIs and compared bot SQL result shape against the API response. The infrastructure overhead (12 endpoint mappings, keyword routing, retry-on-divergence) was non-trivial. V10 dropped it in favor of a **build-time test harness** with `:now`-anchored ground truth comparison.

Everything else in V10 — the 14-agent pipeline, the 7-tool MCP layer, the 8 cross-cutting rules, the 3-point permission defense, the persistent audit log — is the consolidation of what those audits proved was load-bearing.

---

## Part 1 — Cross-cutting design decisions (10)

### 1.1 Why 14 specialist agents instead of one prompt

**The current shape.** V10 runs 14 agents in a LangGraph state machine: `context_loader → ambiguity_scorer → clarification_agent → parallel(schema_mapper, platform_context) → schema_verifier → sql_writer → sql_validator → executor → post_processor → output_formatter → response_formatter` plus a debugger retry loop, a feedback injector for Flow B, and an audit_trail terminal node. (See `core/orchestrator.py:223-295`.)

**What it replaced.** V5's pipeline had **7 agents**. The V5+ → V6 jump added 8 more — ambiguity scorer, context loader, feedback injector, output formatter, platform context, post processor, schema verifier, response formatter (per `v6_reports_bot/agents/`). This was the moment the bot stopped being a "schema + SQL writer" and became a graph.

**Why we kept growing instead of consolidating.** Each agent in V10 has one input contract and one output contract on `GraphState`. When `schema_mapper` picks wrong tables, you read the trace, you see *exactly* which BM25 score it computed for which tables, and you tune `agents/schema_mapper.py` only. When the SQL writer hallucinates a column, the **schema_verifier** would have caught it upstream — or the **sql_validator** catches it post-write. Each surface area is a different job. Compressing them back into one prompt would re-create the V8 regression where the prompt became too big to debug.

**What you tune at this layer.** The graph itself is in `core/orchestrator.py`. Nodes are conditionally routed via 5 functions (`_route_after_context_loader`, `_route_after_clarification`, `_route_after_validator`, `_route_after_executor`, `_route_after_debugger`). Retry budget is 3 attempts (`MAX_RETRIES=3`).

---

### 1.2 Why lexical schema retrieval (BM25 + intent regex) — and not vector RAG

**The current shape.** `agents/schema_mapper.py` runs **pure BM25** over compiled per-table documents (name + description + columns + foreign keys + sample values from `schema_catalog.json`). Plus intent regexes that *force-include* certain tables: `org_name` → `organization` + `case_party`; payment terms → `payment` + `case_payment_allocation`; NIP/IP closures → `case_party` + `organization`. Dynamic top-K of 3/5/6/8 based on query word count and connector density.

**What it replaced.**
- **V5**: ChromaDB + `all-MiniLM-L6-v2` (collection `schema_tables_v4`).
- **V6**: Same, plus BM25 added as a fusion signal via Reciprocal Rank Fusion (hybrid retrieval).
- **V7**: Embedding swap to `jinaai/jina-embeddings-v2-base-code` (7B, code-aware) → new collection `schema_tables_v7_jina`. **−20.6% accuracy.**
- **V8**: ChromaDB + embeddings deleted entirely. SQL Writer started calling tools instead.
- **V10 Node 4**: schema_mapper rewritten to pure BM25 + intent regexes. Removed 39 net LOC of dead V6 co-occurrence code (`_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`, `COOCCURRENCE_PATH`).

**Why lexical wins for IDRE.** The IDRE schema has 44 tables, 83 FK relationships. That's small enough that BM25 over table-name + column-name + sample-values text is **deterministic, precise, and microsecond-fast**. Vector retrieval added embedding-model drift (V7's regression), GPU dependency (Jina 7B needs proper hardware), and indeterminism (two phrasings of the same question could pick different tables). For a schema this size, that's all downside.

**What you tune at this layer.** `schema_catalog.json` is rebuilt by the knowledge pipeline from Prisma + RDS samples. Intent regexes are in `schema_mapper.py`. Top-K is dynamic — see `_dynamic_top_k()`.

---

### 1.3 Why SQL Writer has tools (and how many)

**The current shape.** `agents/sql_writer.py` uses **Gemini function calling with 7 tools** (`tools/idre_tools.py:184-242`):

| Tool | What it does |
|---|---|
| `get_idre_business_logic` | Fetch full Prisma + JS post-processing + SQL equivalent for a known IDRE report. *"Call this FIRST if the user's question maps to any IDRE report."* |
| `get_table_schema` | Single table's columns + types |
| `get_enum_values` | Valid enum values for a status/type column (prefers `rds_sampled` over `typescript_enums`) |
| `lookup_business_term` | Glossary lookup |
| `list_available_reports` | All known IDRE reports with their endpoints |
| `find_filter_pattern` | NL date phrase → SQL date expression (e.g. "month-to-date" → SQL filter) |
| `verify_sql_executes` | EXPLAIN + LIMIT-5 dry-run on the read replica. **"Call BEFORE returning the SQL as final."** |

**What it replaced.**
- **V5–V7**: No tools. SQL Writer received the full schema + glossary + report cards stuffed into one giant SYSTEM_PROMPT, plus few-shot examples from `successful_queries.json` matched by word-overlap scoring.
- **V8**: 6 tools introduced (`get_report_reference`, `get_table_schema`, `get_enum_values`, `lookup_business_term`, `list_available_reports`, `get_pricing_info`). RAG + ChromaDB deleted. Three of these tools survived into V10 (`get_table_schema`, `get_enum_values`, `lookup_business_term`, `list_available_reports`).
- **V10**: Renamed `get_report_reference` → `get_idre_business_logic` (richer payload — Prisma + JS + SQL, not just SQL). Replaced `get_pricing_info` with `find_filter_pattern` (more general). **Added the mandatory `verify_sql_executes` EXPLAIN gate** — this is the V10-specific safety net.

**Why this design.** The IDRE schema (44 tables) + glossary (80+ terms) + 13 report cards is more than fits comfortably in a single Gemini prompt. Tool-use lets the LLM **fetch what it needs, when it needs it** — typical cost per query is now ~2k tokens of prompt vs the ~30k V7 was sending. And because the LLM has to *ask* for a column name via `get_table_schema`, it can't invent one out of the air. `verify_sql_executes` is the last line of defense: even if the LLM thinks the SQL is final, it must be EXPLAIN-validated against the live replica before being returned.

**What you tune at this layer.** Add or remove tools in `tools/idre_tools.py:184-242` (`TOOL_DEFINITIONS`). The corresponding implementations live in the same file.

---

### 1.4 Why the ambiguity gate runs *before* SQL generation

**The current shape.** `agents/ambiguity_scorer.py` runs after `context_loader` and computes a 0-1 score over **9 weighted regex flags**: `vague_time`, `unresolved_pronoun`, `broad_entity`, `ambiguous_metric`, `incomplete_range`, `ambiguous_closure_type`, `ambiguous_payment_type`, `ambiguous_party_reference`, `vague_quantity`. Default threshold is 0.30. If exceeded, `clarification_agent.py` pauses the pipeline and asks a follow-up via a Gemini call — with a **live data-preview** (e.g. "There are 67,794 total cases, of which 24,110 are active") to ground the user. Glossary matches suppress flags whose meaning is already pinned.

**What it replaced.**
- **V5**: No ambiguity gate. SQL Writer took its best guess.
- **V6**: Multi-turn clarification with data preview added; auto-answer from history (remember past clarification answers).
- **V10 Node 3**: Auto-answer logic dropped (proved broken in deepdive). Adaptive threshold dropped (inert — never actually changed behavior). Calibration log dropped (inert). Shared threshold helper extracted to `utils/ambiguity_threshold.py`. LLM-halt pattern (used by `context_loader` for resolver failure) extended to `clarification_agent` for clean error UX when Gemini fails.

**Why this design.**
- The IDRE domain has three **structural ambiguity classes** the bot can detect deterministically: `ambiguous_closure_type` (5+ `CLOSED_*` statuses), `ambiguous_payment_type` (8+ payment types: CASE_PAYMENT, CMS_INVOICE_PAYMENT, CAPITOL_BRIDGE_FEE, REFUND, etc.), and `ambiguous_party_reference` (initiating-party vs non-initiating-party). These three flags didn't exist in V5–V6 — they were added when V10's Node 3 audit traced wrong-answer-looking-right patterns back to silent payment-type guesses.
- The data preview (concrete row counts inside the clarification question) was tested against asking-without-numbers and produced cleaner user replies.
- Threshold = 0.30 was calibrated against the May 8 stakeholder screenshot prompts — the threshold at which legitimate "give me today's pending RFI count" passes but vague "show me payment info" halts.

**What you tune.** The 9-flag dictionary in `agents/ambiguity_scorer.py` (`_FLAG_BY_KEY`). Threshold via env (`V10_AMBIGUITY_THRESHOLD`) or default. Glossary suppression rules.

---

### 1.5 Why platform context is a separate agent, not in SQL Writer's prompt

**The current shape.** `agents/platform_context_agent.py` reads `knowledge/v10/cross_cutting_rules.json` (8 universal rules) + `knowledge/data/report_reference_cards.json` and surfaces:
- **Top 4 universal rules** out of 12 declared (e.g. R1 Outstanding payment definition, R2 Due-dates resolution, R3 CMS distinguishing, R4 Payouts entity rule, R5 Case-balance computation, R6 Recent-activity window, R7 Arbitrator selection, R8 Daily-funds)
- **Top 2 report reference cards** out of 13 (each card includes ground-truth Prisma + SQL for a known IDRE report)

These get injected into the SQL Writer's user message as `<rules>` XML block (alongside `<schema>` and `<role>` blocks) — *not* as part of the cached SYSTEM_PROMPT.

**What it replaced.**
- **V5–V7**: No separate platform context — rules were either implicit in the SYSTEM_PROMPT or absent.
- **V6**: Initial platform_context_agent added with version-aware context tagging + confidence scoring + automatic refresh + query-specific pruning. Read from `knowledge_base.py` (an orphan module). Loaded `platform_rules.json`, `file_summaries.json`, `module_keywords.json`, `repo_map.txt` — files that **never existed on disk** in V6, V7, V8, V9 or V10. The agent ran but always returned empty.
- **V10 Node 4**: Full rewrite. Dropped `knowledge_base.py` (190 lines deleted). Connected to the actual V10 knowledge artifacts (`cross_cutting_rules.json` + `report_reference_cards.json`). Used keyword-match (case-insensitive substring scoring) against the query to surface the most relevant rules.

**Why this design.**
- **Different change cadence.** Schema changes when the database migrates (rarely). Glossary changes when product names change (occasionally). Cross-cutting rules change when business policy evolves (quarterly). Decoupling them lets each be versioned, edited, and tested independently.
- **Cache discipline.** The SYSTEM_PROMPT is cached on the Gemini side (`enable_cache=True`). It carries always-on knowledge: HARD RULES, all 8 CROSS-CUTTING RULES *named by ID*, DISPLAY RULES, JOIN SKELETONS, MANDATORY PROTOCOL, OUTPUT FORMAT. The platform_context agent then injects the **selected subset** of rules into the user message — so the LLM sees the cache hit *and* the per-query relevance signal.
- **Auditability.** Every query's audit log entry records which rules surfaced for that query. If a wrong answer cites the wrong rule, we can attribute it.

**What you tune.** `knowledge/v10/cross_cutting_rules.json` (rules + report-card triggers). The rebuild pipeline runs at build-time with atomic swap discipline (`v10_pending/` → `v10/` on validation pass).

---

### 1.6 Why three formatting stages

**The current shape.** After execution, the result rows pass through three agents:

1. **`post_processor.py`** — applies **10 IDRE-specific computed columns** via `_detect_needed_processors(query, sql, rows)` (inspects row shape; doesn't run them all blindly):
   - `dispute_numbers` (UUID → `DISP-XXXXXXX`)
   - `cents_to_dollars`
   - `urgency_scoring` (DST-aware via `zoneinfo.ZoneInfo("America/New_York")` — fixed in V10 Node 9 from a broken `timedelta(-5)` that was wrong 8 months/year)
   - `processing_time`
   - `payment_status`
   - `soft_delete_filter`
   - `expected_fees` (pricing-era-aware)
   - `payment_variance`
   - `paid_in_full` (era-aware $710 / $910 thresholds)
   - `historical_comparison`
2. **`output_formatter.py`** — column-type formatting (currency → `$X.XX`, dates → ISO, days → `"N days"`). V10 Node 10 added the `_TIME_WINDOW_SUFFIX_RE` that intercepts `*_last_N_days` columns *before* the days-keyword detector mis-labels a count as days (fix for smoke-test S3).
3. **`response_formatter.py`** — assembles the final user-facing markdown. **Three parallel Gemini calls** via ThreadPool:
   - `query_explanation` (one-line plain-English description)
   - `query_narrative` (2-4 sentences of analytical narrative)
   - `proactive_suggestions` (JSON array of 3 follow-up questions)

**What it replaced.**
- **V5**: Single formatter; minimal styling.
- **V6**: Chart-type auto-selection added (9 chart shapes — number, table, bar, line, pie, heatmap, funnel, scatter, stacked_bar).
- **V10**: **Chart selection disabled.** Only `number` (for 1×1 scalar results) and `table` (everything else) remain. The 7 chart paths were removed because the audit found the auto-selector mis-routed often enough to be net-negative on demo trust. Gemini fanout, narrative, and proactive suggestions all preserved.

**Why three stages.** Each layer has a different change frequency and different unit of testing:
- Business rules change quarterly → tested in `tests/test_post_processor.py` (29 tests)
- Column-type formatting changes when new column suffixes appear → tested in `tests/test_output_formatter.py` (29 tests)
- Response assembly changes when UX requirements shift → tested in `tests/test_response_formatter.py`

Folding them into one would couple the test surfaces.

---

### 1.7 Why a separate SQL Validator + Debugger

**The current shape.** The SQL Writer's output is **not trusted**. `agents/sql_validator.py` runs deterministic checks (column existence against `schema_catalog.json`, role permission re-check against `permitted_tables`, syntax safety — no DDL/DML, accepts `UNION` and `WITH` CTE after Node 7's audit). On failure, control flows to `agents/debugger_agent.py` which classifies the error via **14 regex patterns**:

```
HALLUCINATED_COLUMN, HALLUCINATED_TABLE, AMBIGUOUS_COLUMN, SYNTAX_ERROR, TIMEOUT,
DIVISION_BY_ZERO, TYPE_MISMATCH, SAFETY_VIOLATION, WRONG_STATEMENT_TYPE,
LOCK_TIMEOUT, NO_SQL_EMITTED, plus UNKNOWN fallback (+ 3 V10-era additions)
```

For attempts ≥2, the debugger falls back to a Gemini call for unclassified errors. Per-attempt instruction escalation: rewrite → simplify → minimal. **Fix-success outcomes are tracked in `data/error_knowledge_base.json`** — future debugger calls on the same error_type can reference what worked before.

**What it replaced.**
- **V5–V6**: Validator existed; debugger was simpler (3-4 patterns).
- **V8**: Debugger patterns expanded to 13 with retry escalation.
- **V10 Node 6.1**: Added the 14th pattern, `NO_SQL_EMITTED`, which catches the case where Gemini's tool-use loop ran but emitted no `<sql>` block. Previously this was classified as `UNKNOWN` and got generic retry guidance. Now the debugger gives specific guidance: *"Wrap your final SQL in ` ```sql ... ``` ` code fences. The SELECT statement must appear explicitly in your output."*
- **V10 Node 8**: Renamed `_bind_now` → `_bind_runtime_params(sql, state)` covering both `:now` AND `:current_user_id`, with a `^[A-Za-z0-9_\-]+$` safety regex on the bound identity value.

**Why deterministic validation + LLM-assisted retry.** The LLM is *not authoritative*. Column existence is a fact, not a judgment. Permission boundaries are policy, not preference. These checks run in microseconds; the LLM call to write SQL takes ~5 seconds. Catching errors with cheap deterministic rules + retrying with expensive LLM is the right cost shape.

**What you tune.** Validation rules in `agents/sql_validator.py`. Error patterns in `agents/debugger_agent.py`. Max retry count via `MAX_RETRIES=3` in `core/orchestrator.py`.

---

### 1.8 Why persistent audit logs capture 13 fields

**The current shape.** Every query writes a JSON record to `data/audit_log.jsonl` with this structure (defined in `state/context.py` as the `AuditEvent` dataclass, extended in V10's persistent-logging work commits `15d4bf3`, `104c5d1`, `4c22c2e`):

```
session_id, user_query, user_role, user_identity,
now_anchor_iso,                    # locked at request start
knowledge_git_sha,                 # which knowledge/v10/ build was active
schema_context, platform_context,  # what the LLM was given
retry_context, retry_count,        # if a retry happened
agent_trace,                       # 14 entries — one per agent
tool_calls_log,                    # every Gemini function call across all attempts
validated_sql, generated_sql,
explain_plan,                      # MySQL's execution plan
row_count, was_capped,             # cap status
error_class, validation_errors,
explanation, assumptions,
narrative, suggestions,            # the three response_formatter parallel calls
ambiguity_score, ambiguity_flags,
rule_names                         # which cross-cutting rules surfaced
```

`utils/feedback_store.py`'s `FeedbackRecord` is **symmetric** with `AuditEvent` — same field set. So when a user clicks "Bad result", the feedback log holds the full reproducibility context, not just the prompt + correction.

**What it replaced.**
- **V5**: No audit log.
- **V6–V9**: Audit log existed but was sparse — prompt + SQL + result + timestamp.
- **V10 (persistent-logging work, 2026-05-21)**: 13 new fields added to AuditEvent, 7 new to FeedbackRecord (now symmetric). New `tool_calls_log` propagated from SQL Writer's local state through the GraphState into the audit record. Test count went 242 → 251 with the schema additions.

**Why this many fields.** A wrong answer six months from now must be replayable today. That requires:
- What "now" meant (`now_anchor_iso`)
- Which knowledge was active (`knowledge_git_sha`)
- What the LLM saw (`schema_context`, `platform_context`)
- What it asked for (`tool_calls_log`)
- What it produced (`generated_sql` + each retry's evolution)
- What ran (`validated_sql`, `explain_plan`)
- What came back (`row_count`, `was_capped`)
- What it told the user (`explanation`, `narrative`, `suggestions`, `assumptions`)
- Why it halted, if it did (`error_class`, `validation_errors`)

Skip any one and you can't reproduce the bug. The cost is ~5KB per audit record — small.

**What you tune.** The `AuditEvent` dataclass in `state/context.py`. `utils/audit_writer.py` writes records; daemon-thread writers keep it non-blocking.

---

### 1.9 Why role-based table filtering runs at schema_mapper, not at SQL Validator

**The current shape.** `agents/context_loader.py` resolves the user's role (MA, PA, PS, AC, AM, CB, VT, VO, DQD — 9 roles total) against `config/access_control.json` into `state["permitted_tables"]`. The Schema Mapper filters its 44-table corpus by this list **before BM25 ranking**. The LLM never sees forbidden tables.

The SQL Validator does a **defense-in-depth re-check** after SQL generation — but the LLM is already constrained.

**What it replaced.** This pattern existed in V5 but was looser — V5's schema_mapper would surface forbidden tables and the validator was the only gate. V10's `IMPLEMENTATION_PLAN.md` calls this the "3-point permission defense": context_loader → schema_mapper → sql_validator.

**Why three points.**
- **At context_loader**: cheapest (just dict lookup), runs first.
- **At schema_mapper**: prevents the LLM from ever being prompted with forbidden tables — eliminates the temptation to generate SQL that *almost* touches them.
- **At sql_validator**: catches the edge case where the LLM somehow references a forbidden table (e.g. via a `lookup_business_term` tool call that leaks one). Belt-and-suspenders.

This is fail-closed by default. If `access_control.json` is missing or malformed, the bot returns no tables and the user sees a clear error rather than getting permissive access.

**What you tune.** `config/access_control.json` — 9 roles, ~32 tables in the MA allowlist.

---

### 1.10 Why `:now` is a single parameter (and how `:current_user_id` joined it)

**The current shape.** `state["now_anchor_iso"]` is set once at the start of each query (in `harness_entrypoint.run_query_v10`). Every SQL query that needs the current time uses a `:now` placeholder. The Executor substitutes the value at runtime via `_bind_runtime_params(sql, state)` (renamed from `_bind_now` during V10 Node 8). The same function also binds `:current_user_id` from `state["user_identity"]`, with a `^[A-Za-z0-9_\-]+$` safety regex to prevent injection through the bound value.

**What it replaced.**
- **V5–V9**: SQL could reference `NOW()` or `CURRENT_TIMESTAMP` directly. Two queries asked seconds apart would get different "now" — fine for production but **broken for the test harness** (V10's `:now`-anchored test ground truth wouldn't be comparable).
- **V10 spec (2026-05-15)**: Mandated `:now` anchoring with a single `now_anchor_iso` per query. Both bot and ground-truth ran with the same locked instant.
- **V10 smoke S4**: Surfaced that `:current_user_id` was unbound — the SQL Writer would emit it (per the SYSTEM_PROMPT instructions) but the executor had no binding for it. Node 8 fix: extend `_bind_now` to `_bind_runtime_params`.

**Why this design.**
- **Reproducibility.** Audit log replay needs deterministic time. `now_anchor_iso` is recorded in every audit entry.
- **Comparability.** Two stakeholders asking the same question in quick succession get the **same answer** — the cache is keyed off `(query, now_anchor)` and replays cleanly.
- **Testability.** Tests pass a fixed `now_anchor` and get deterministic SQL output.

**What you tune.** The default anchor (`datetime.now(UTC)`) at `harness_entrypoint.py:run_query_v10` line ~119. Tests override via the `now_anchor` kwarg.

---

## Part 2 — Per-agent justification (14 agents, in flow order)

Each agent has: **what it does** · **state it reads/writes** · **how it got to be this way** · **what you tune**.

### Agent 1 — Context Loader (`agents/context_loader.py`)

**What it does (plain words).** First node in the pipeline. Resolves the user's role to a list of permitted tables. Extracts named entities from the question (time_range, status_filter, org_name, person_name, dispute_type, payment_type) using regex + the enum_catalog. Resolves anaphora ("show me their statuses", "what about for batched cases?") — tries the entity registry first, then a Gemini call if needed. On LLM failure, halts the pipeline cleanly with a user-facing message.

**Reads/writes.** Reads `user_query`, `conversation_history`, `user_role`, `entity_registry`, `session_id`. Writes `resolved_query`, `permitted_tables`, `glossary_matches`, `entity_registry` (updated), and on halt: `error_message` + `formatted_response`.

**How it got to be this way.** V6 added entity tracking + multi-turn coreference resolution as part of the V5+ → V6 multi-agent expansion. V10 (Node 2 deepdive, `2026-05-19-node2-context-loader-applied.md`) added explicit halt-on-LLM-failure path so users see a clean error rather than a stack trace. The status regex is compiled at runtime from `enum_catalog.json` — eliminates hand-maintained drift between code and live DB enums.

**What you tune.** Entity-detection regexes. Glossary fuzzy-matcher threshold. Conversation history window. Anaphora detection patterns (`_REFERENCE_PATTERN`).

---

### Agent 2 — Ambiguity Scorer (`agents/ambiguity_scorer.py`)

**What it does.** Reads the resolved query and emits a 0-1 score plus a list of raised flags. 9 weighted regex flags total. Sum of weights = score.

**Reads/writes.** Reads `resolved_query`, `glossary_matches`, `conversation_history`, `user_preferences`. Writes `ambiguity_score`, `ambiguity_flags`, appends to `agent_trace`.

**How it got to be this way.** V5 didn't have it. V6 added it. V10 Node 3 deepdive cleaned out broken auto-answer logic, inert calibration log, inert adaptive threshold. Added the three domain-specific flags (`ambiguous_closure_type`, `ambiguous_payment_type`, `ambiguous_party_reference`) which are IDRE-specific and didn't exist pre-V10.

**What you tune.** The 9-flag dictionary (`_FLAG_BY_KEY`). Per-flag weights. Threshold via `V10_AMBIGUITY_THRESHOLD` env or default 0.30.

---

### Agent 3 — Clarification Agent (`agents/clarification_agent.py`)

**What it does.** If the score exceeds threshold, this agent uses a small Gemini call (temperature 0.0 for determinism) to write a clarifying question — phrased in the user's vocabulary, offering concrete options. **Includes a live data preview** when relevant: "There are 67,794 total cases, of which 24,110 are active". Halts the pipeline until the user replies.

**Reads/writes.** Reads `resolved_query`, `ambiguity_score`, `ambiguity_flags`, `conversation_history`, `glossary_matches`. Writes `needs_clarification`, `clarification_question`, on halt: `error_message` + `formatted_response`.

**How it got to be this way.** V6 introduced multi-turn clarification with data preview. V10 Node 3 paired with the Ambiguity Scorer audit — dropped the V6-era auto-answer (the bot would "remember" past clarification answers, which often guessed wrong), shared the threshold helper, extended the clean-halt-on-LLM-failure pattern.

**What you tune.** The clarification prompt template. The set of flags that trigger data preview. The Gemini model (currently `gemini-3.1-pro-preview`).

---

### Agent 4 — Schema Mapper (`agents/schema_mapper.py`)

**What it does.** Picks 3-8 relevant tables out of 44, filtered by the user's permitted_tables. Pure BM25 over `schema_catalog.json` (name + description + columns + FKs + sample values). Plus intent regexes that force-include obvious tables. Dynamic top-K based on query complexity.

**Reads/writes.** Reads `resolved_query`, `permitted_tables`, `glossary_matches`, `ambiguity_flags`. Writes `relevant_tables`, `schema_context`, appends to `agent_trace`.

**How it got to be this way.** V5 had ChromaDB + MiniLM embeddings. V6 added BM25 fusion with RRF. V7 swapped to Jina 7B embeddings (−20.6% accuracy regression). V8 deleted embeddings entirely. V10 Node 4 rewrote as pure BM25 + intent regex + FK graph traversal — removed 39 net LOC of dead V6 co-occurrence code.

**What you tune.** Intent regex list. BM25 weights. Top-K thresholds (currently 3/5/6/8 based on query word count + connector density). Permission allowlist via `access_control.json`.

---

### Agent 5 — Platform Context (`agents/platform_context_agent.py`)

**What it does.** Loads `knowledge/v10/cross_cutting_rules.json` + `knowledge/data/report_reference_cards.json`. Keyword-matches against the query. Surfaces top 4 universal rules + top 2 report cards into the SQL Writer's user message as `<rules>` XML.

**Reads/writes.** Reads `resolved_query`, `relevant_tables`, `user_role`, `glossary_matches`. Writes `platform_context`, appends to `agent_trace`.

**How it got to be this way.** V6 introduced this agent but it was wired to non-existent files (`platform_rules.json`, `file_summaries.json`, `module_keywords.json`, `repo_map.txt`) — silently returned empty for V6, V7, V8, V9. V10 Node 4 was the central regression fix: deleted `knowledge_base.py` (190 lines, orphan importer), connected to real V10 artifacts (8 cross-cutting rules: R1 Outstanding, R2 Due-dates, R3 CMS, R4 Payouts, R5 Case-balance, R6 Recent-activity, R7 Arbitrator, R8 Daily-funds), built the `<rules>` XML block injection into the SQL Writer's user message.

**What you tune.** `knowledge/v10/cross_cutting_rules.json` (rules) and `knowledge/data/report_reference_cards.json` (cards). Rebuild via the knowledge pipeline (atomic swap: `v10_pending/` → `v10/`).

---

### Agent 6 — Schema Verifier (`agents/schema_verifier.py`)

**What it does.** Before SQL Writer runs, confirms the columns Schema Mapper picked actually exist in the live schema. Pulls in index information so the LLM can write efficient joins.

**Reads/writes.** Reads `relevant_tables`, `schema_context`. Writes `schema_context` (enriched with index info), appends to `agent_trace`.

**How it got to be this way.** Added in V6 as part of the multi-agent expansion. V10 Node 5 cleanup: removed `suggest_column` + `_levenshtein` (orphaned when V8 removed `_COMMONLY_HALLUCINATED`); removed `_load_column_usage` + `_COLUMN_USAGE_PATH` (file never existed on disk in V1–V10).

**What you tune.** Catalog refresh frequency (currently manual via the knowledge pipeline). Whether to halt on missing columns vs warn and proceed.

---

### Agent 7 — SQL Writer (`agents/sql_writer.py`)

**What it does.** The heart of the bot. Receives the resolved query + schema context + platform context. Runs a Gemini function-calling loop where the LLM can call any of the 7 tools (see §1.3). Uses the **3-layer context delivery** introduced in V10 Node 4:
- **L1 CAG**: SYSTEM_PROMPT (cached) carries HARD RULES + 8 cross-cutting rules named by ID + DISPLAY RULES + JOIN SKELETONS + MANDATORY PROTOCOL + OUTPUT FORMAT (52 lines)
- **L2 structured**: `_build_user_message(state)` prepends XML blocks: `<query>`, `<schema>`, `<rules>`, `<role>`, `<previous_attempt_failed>` (when retrying)
- **L3 tools (MCP)**: mandatory `verify_sql_executes` EXPLAIN gate before final emission; drill-down tools called only when L2 doesn't cover

Max 5 verification rounds per attempt (`MAX_VERIFICATION_ROUNDS=5`, extracted to a module-level constant in V10 Node 6 — was previously hardcoded in two places).

**Reads/writes.** Reads `user_query`, `resolved_query`, `relevant_tables`, `schema_context`, `platform_context`, `user_role`, `retry_context`, `tool_calls_log`. Writes `generated_sql`, appends to `tool_calls_log` and `agent_trace`.

**How it got to be this way.**
- V5–V7: Prompt-stuffing with full schema + glossary + few-shot examples
- V8: Function calling, 6 tools. ChromaDB removed. **But schema_context + platform_context state keys were orphaned — written by upstream agents, never read here.**
- V9: Same as V8 + `idre_verifier` retry context plumbing.
- V10 Node 4: **Reconnected the orphaned context.** Rewrote SYSTEM_PROMPT (20 → 64 lines). Added `_build_user_message` to wrap blocks in XML. Added `find_filter_pattern` and `verify_sql_executes` tools.
- V10 Node 6: Extracted `MAX_VERIFICATION_ROUNDS=5` as single source of truth. Dropped `get_report_reference` alias. De-hardcoded `verify_sql_executes` `bot_root` (Path-based, no chdir).
- V10 Node 6.1: Fixed smoke S1 — `_parse_llm_response`'s `_is_sql` was matching plain English words ("with", "update", "SELECT") as SQL keywords. Replaced with tiered prefix-anchored fallback (fenced → starts-with-SELECT/WITH → line-anchored → empty). Fixed smoke S2 — `MALFORMED_FUNCTION_CALL` from the Gemini SDK was crashing the orchestrator; wrapped both `chat.send_message` calls in `StopCandidateException` try/except.
- V10 (CDK deploy): Unified all 7 Gemini call sites on `gemini-3.1-pro-preview`.

**What you tune.** `SYSTEM_PROMPT` (large, in `sql_writer.py`). `TOOL_DEFINITIONS` in `tools/idre_tools.py`. `MAX_VERIFICATION_ROUNDS`. The Gemini model.

---

### Agent 8 — SQL Validator (`agents/sql_validator.py`)

**What it does.** Runs deterministic safety checks on the SQL: column existence (via `schema_catalog.json`), role permission re-check, syntax safety (no DDL/DML, no `DROP`/`INSERT`/`UPDATE`/`DELETE`), structural rules (accepts `UNION`, `WITH` CTE after V10 commit `714a0fa`).

**Reads/writes.** Reads `generated_sql`, `relevant_tables`, `permitted_tables`, `user_role`. Writes `validated_sql` or `error_message`, appends to `agent_trace`.

**How it got to be this way.** V5 had a simpler version. V10 Node 7 audit: refreshed V6 header to V10, dropped the noisy "user-said-status" semantic warning, added a diagnostic hint on Unknown-table reject pointing at the Phase-5 Design A refresh path, wrote the first sql_validator test suite (18 tests).

**What you tune.** List of allowed SQL constructs. Strictness of column/table matching.

---

### Agent 9 — Executor (`agents/executor.py`)

**What it does.** Binds `:now` and `:current_user_id` via `_bind_runtime_params(sql, state)`. Routes analytical queries (those with `GROUP BY` / `ORDER BY`) to the read replica if `DB_READ_REPLICA_HOST` is set. Caps results at 100,000 rows by default (env `V10_ROW_CAP`); bypassed when `V10_DISABLE_ROW_CAP=1` (test harness). Materializes result sets in `data/materialized_results/<sha>.json` when the same SQL hash has been seen ≥3 times (TTL 1h).

**Reads/writes.** Reads `validated_sql`, `now_anchor_iso`, `user_identity`, `user_role`. Writes `query_result`, `row_count`, `was_capped`, `execution_error`, appends to `agent_trace`.

**How it got to be this way.**
- V5–V9: 50K silent cap, no `:now` binding, no `:current_user_id`, no replica routing.
- V10 spec: 100K cap (vs 50K silent); test execution uncapped.
- V10 Node 8: Renamed `_bind_now` → `_bind_runtime_params(sql, state)` to cover `:now` + `:current_user_id` together with safety regex. Fixed smoke S4 (current_user_id was unbound, causing SQL exec to fail).

**What you tune.** Row cap (`V10_ROW_CAP` env var). Read replica routing logic for analytical queries. Statement timeout. Materialization TTL (currently 3600s).

---

### Agent 10 — Debugger (`agents/debugger_agent.py`)

**What it does.** Classifies SQL validator/executor errors into 14 patterns. For attempts ≥2, falls back to a Gemini call for unclassified errors. Per-attempt instruction escalation: rewrite → simplify → minimal. Tracks fix-success outcomes in `data/error_knowledge_base.json`. Sets `debug_retry_strategy` (`'rewrite'` or `'abort'`) and `debug_error_type` in GraphState.

**Reads/writes.** Reads `error_message`, `execution_error`, `generated_sql`, `retry_count`, `retry_context`, `relevant_tables`. Writes `retry_context`, `debug_error_type`, `debug_retry_strategy`.

**How it got to be this way.**
- V5–V7: 3-4 error patterns.
- V8: 13 patterns + retry escalation.
- V10 Node 6.1: Added pattern 14 (`NO_SQL_EMITTED`) — the validator's "Empty SQL generated" reject now gets actionable retry guidance instead of `UNKNOWN`.
- V10 Node 8: Fixed smoke S6 abort-strategy state-schema gap — declared `debug_retry_strategy` + `debug_error_type` in GraphState because LangGraph's state-merge was dropping them. Stripped retired `metric_cards` reference from the third-escalation prompt.

**What you tune.** Pattern definitions in `debugger_agent.py`. Escalation strategies. `MAX_RETRIES` in the orchestrator (currently 3).

---

### Agent 11 — Post-Processor (`agents/post_processor.py`)

**What it does.** Applies IDRE-specific business rules to result rows. 10 sub-processors, dispatched via `_detect_needed_processors(query, sql, rows)`.

**Reads/writes.** Reads `query_result`, `generated_sql`, `user_query`, `now_anchor_iso`. Writes `query_result` (mutated rows + computed columns), `computed_column_tooltips`, appends to `agent_trace`.

**How it got to be this way.**
- V6 introduction.
- V10 Node 9: **Fixed a DST correctness bug** by switching `_EST_OFFSET=timedelta(-5)` to `zoneinfo.ZoneInfo("America/New_York")`. The old code was wrong 8 months/year and could mis-shift urgency labels across day boundaries (e.g. an item due tomorrow at 11pm EST during daylight savings was misclassified as due today).
- V10 Node 9: Removed `_apply_user_transformations` dead-on-arrival path (file never existed), 3 orphan helpers, dead `__table` branch. Externalized `urgency_thresholds` to `business_rules.json`.

**What you tune.** `config/business_rules.json` (urgency thresholds, pricing eras, fee calculations).

---

### Agent 12 — Output Formatter (`agents/output_formatter.py`)

**What it does.** Column-type formatting independent of business rules. Currency → `$X.XX`, dates → ISO, days → `"N days"`, booleans → `Yes`/`No`. Intercepts `*_last_N_days` suffix before days-keyword detector mislabels a count.

**Reads/writes.** Reads `query_result`, `column_metadata`. Writes `cell_styles`, `query_result` (formatted values), appends to `agent_trace`.

**How it got to be this way.**
- V6 introduction.
- V10 Node 10: Fixed smoke S3 — `*_last_N_days` columns mis-classified as days (e.g. "1,020 days" for a COUNT result) via new `_TIME_WINDOW_SUFFIX_RE` that intercepts the time-window suffix before days-keyword detection. Side-fix: negative currency format `$-50.00` → `-$50.00`.

**What you tune.** Column-type heuristics (suffix patterns, type sniffing).

---

### Agent 13 — Response Formatter (`agents/response_formatter.py`)

**What it does.** Assembles the final user-facing response. Two response shapes only in V10: `number` (for 1×1 scalar) or `table` (everything else). Runs three parallel Gemini calls via ThreadPool:
- `query_explanation` — one-line description
- `query_narrative` — 2-4 sentences of analytical narrative
- `proactive_suggestions` — JSON array of 3 follow-up questions

Plus assumption block + slide metadata for export.

**Reads/writes.** Reads `query_result`, `validated_sql`, `resolved_query`, `row_count`, `relevant_tables`. Writes `response_format`, `chart_config` (always None in V10), `query_explanation`, `query_narrative`, `proactive_suggestions`, `slide_metadata`, appends to `agent_trace`.

**How it got to be this way.**
- V6: 9-shape chart auto-selector.
- V10 (Response Formatter charts disabled, 2026-05-20): collapsed 9 shapes to 2 (`number`, `table`). The 7 chart paths were removed because the auto-selector mis-routed often enough to be net-negative. Gemini fanout + format_response markdown rendering preserved.

**What you tune.** Shape-selection rules. Narrative prompt template. Number of proactive suggestions.

---

### Agent 14 — Feedback Injector (`agents/feedback_injector.py`) — Flow B only

**What it does.** When a user marks a result "bad" and submits a correction, this agent prepends the correction hint to `retry_context` and re-runs the pipeline. Bypasses query cache.

**Reads/writes.** Reads `feedback_correction_context`, `is_feedback_retry`. Writes `retry_context`.

**How it got to be this way.** V6 introduction. V10 persistent-logging (`4c22c2e`): the `FeedbackRecord` is now symmetric with `AuditEvent` — same field set on both, so corrections carry full reproducibility context forward.

**What you tune.** Allowed error categories. Correction hint template.

---

## Part 3 — How the flow holds together

### The GraphState object (`state/context.py`)

A `TypedDict` with ~50 keys. Every agent reads and writes specific keys. The V10 persistent-logging work added: `now_anchor_iso`, `knowledge_git_sha`, `was_capped`, `tool_calls_log`, plus the symmetric `AuditEvent`/`FeedbackRecord` dataclasses.

### The graph (`core/orchestrator.py:223-295`)

```
context_loader
  ├── [is_feedback_retry] → feedback_injector → ambiguity_scorer
  └── [else]             → ambiguity_scorer
        ↓
clarification_agent
  ├── [needs_clarification] → END
  └── [else]                → parallel(schema_mapper, platform_context)
        ↓
schema_verifier → sql_writer → sql_validator
  ├── [valid + executor ok]              → post_processor → output_formatter → response_formatter → audit_trail → END
  ├── [validation error AND retry < 3]   → debugger → increment_retry → sql_writer (loop)
  ├── [execution error AND retry < 3]    → debugger → increment_retry → sql_writer (loop)
  └── [retry ≥ 3 OR strategy='abort']    → max_retry_error → audit_trail → END
```

Parallel agents (`schema_mapper`, `platform_context`) run via ThreadPool. V10 Node 4 added `copy.deepcopy(state)` per agent to fix ARC-13 (a race condition where parallel agents could observe partial writes from each other).

### Cache + retry semantics

- **Query cache** (Flow A): identical `(prompt, now_anchor)` within session returns cached result with `_from_cache=True` and prepended "Cache" trace entry. Flow B bypasses cache.
- **SQL Writer**: up to `MAX_VERIFICATION_ROUNDS=5` tool calls per invocation.
- **Debugger escalation**: L1 (suggest fix) → L2 (rewrite context) → L3 (minimal). Strategy can be `'rewrite'` or `'abort'`. `MAX_RETRIES=3` outer.

### Fail-open vs fail-closed

| Layer | Failure | Behavior |
|---|---|---|
| `knowledge/v10/cross_cutting_rules.json` missing | Platform Context returns empty | Fail open |
| `knowledge/data/report_reference_cards.json` missing | Platform Context returns empty | Fail open |
| Schema column not found in catalog | sql_validator rejects | Fail closed → retry |
| Role not in `access_control.json` | context_loader returns empty `permitted_tables` | Fail closed → user sees error |
| Database unreachable | Executor raises | Fail closed → user sees error |
| `Gemini_API_Key` empty | app.py halts at gate | Fail closed → user sees error |

### Two flows

| | Flow A (fresh query) | Flow B (feedback retry) |
|---|---|---|
| Entry | `run_query_v10(prompt, ...)` | `run_query_v10(prompt, is_feedback_retry=True, feedback_correction_context={...})` |
| First node | `context_loader` → `ambiguity_scorer` | `context_loader` → `feedback_injector` → `ambiguity_scorer` |
| Cache | Hit if available | Bypassed |
| Audit log | One entry | Original + retry both logged with cross-references |

Flow B reuses Flow A's machinery with one extra agent injection — that's why "give feedback and re-run" gets the same safety nets, the same role filtering, the same SQL validation as a fresh query.

---

## Extension cheat sheet

| You want to... | Edit this file | Mechanism |
|---|---|---|
| Add a business term | `config/business_glossary.json` | Context Loader auto-detects via glossary_matcher |
| Add an IDRE report | `knowledge/data/report_reference_cards.json` + keyword triggers in `cross_cutting_rules.json` | Platform Context surfaces it on keyword match |
| Add a role | `config/access_control.json` | Context Loader picks it up; Schema Mapper filters by it |
| Add an SQL Writer tool | `tools/idre_tools.py` (`TOOL_DEFINITIONS` + impl) | LLM can call it via function-calling |
| Add an ambiguity flag | `agents/ambiguity_scorer.py` (`_FLAG_BY_KEY`) | Auto-incorporated into score |
| Add a debugger pattern | `agents/debugger_agent.py` (pattern list) | Auto-incorporated into retry classification |
| Add a cross-cutting rule | `knowledge/v10/cross_cutting_rules.json` | Atomic swap via knowledge pipeline (`v10_pending/` → `v10/`) |
| Add an audit field | `state/context.py` (`AuditEvent` dataclass) | `utils/audit_writer.py` picks it up automatically |

---

**End of justification doc.**
