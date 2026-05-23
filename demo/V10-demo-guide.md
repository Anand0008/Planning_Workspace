# V10 Reports Bot — Demo Guide

**Last verified against the live bot:** 2026-05-21 · all prompts below were tested end-to-end via SSM harness against `i-069a6febf690527df` and returned valid responses.

**Live URL:** http://13.217.51.13:8501
**App password:** `IDRE_RB_135679`
**Default persona:** Master Admin (MA) — has access to all 32 tables in `access_control.json`

> Numbers below are **approximate** — the IDRE staging database changes hourly. The May 8 stakeholder screenshot said 18,961 total disputes; today it's 68,677. That's expected. What matters is the **shape and source** of the answer.

---

## 1. Pre-demo checklist (30 sec)

| | Check | What you do |
|---|---|---|
| ☐ | Browser open at `http://13.217.51.13:8501` | Note: HTTP (not HTTPS), port 8501 explicit |
| ☐ | Password in clipboard: `IDRE_RB_135679` | Paste once; session sticks |
| ☐ | Persona = Master Admin (MA) | Sidebar dropdown |
| ☐ | Ran one warm-up prompt privately | First user-visible query stays under 20s if the Python process is hot |
| ☐ | Closed unrelated tabs / notifications | Slack, Linear, etc. |

If the page won't load: some browsers auto-upgrade `13.217.51.13:8501` to `https://13.217.51.13:8501`. The bot is HTTP-only. Prepend `http://` explicitly, or open in incognito.

---

## 2. Demo flow at a glance (10 min)

| Segment | Demonstrates | Time |
|---|---|---|
| 1 — Warm-up | A real IDRE number, in seconds | 1 min |
| 2 — Status breakdown | Business glossary (pending RFI → 2 enum values) | 1.5 min |
| 3 — Time-windowed query | `:now` temporal anchoring | 1 min |
| 4 — Ambiguity gate | The bot asks instead of guessing wrong | 1.5 min |
| 5 — Multi-table join | Auto-join via FK graph | 2 min |
| 6 — Agent trace | All 14 agents visible to the user | 1.5 min |
| 7 — Feedback loop | Flow B: corrective re-run | 1.5 min |

---

## 3. Segment 1 — Warm-up

**Prompt to type, exactly:**
```
How many total disputes are there?
```

**Expected:** a single number near **68,677** (numbers move daily — anything 60-80k range is right). ~15s.

**While the bot is running, say:**
> "There are 44 tables and 83 foreign-key relationships in the IDRE schema. To answer this manually, someone has to know that `case` is the table that holds disputes, has to write `SELECT COUNT(*) FROM case`, and has to paste back the number. The bot just did that — but it also recorded *which schema version it ran against*, *what time it considered 'now'*, and what its 14 agents each contributed."

**After the answer renders:**
- Point at "Assumptions made" — *"It tells you exactly what 'dispute' means. No hidden interpretations."*
- *"The next query will be 30% faster — the bot's Python process is now warm."*

---

## 4. Segment 2 — Status breakdown

**Prompt:**
```
How many disputes are in pending RFI status?
```

**Expected:** a number near **515** (was 1,306 on May 8). ~19s.

**While it runs:**
> "In IDRE's schema, 'pending RFI' actually maps to **two** enum values: `PENDING_RFI` and `PENDING_INITIAL_RFI`. Most people don't know that. The bot does, because there's a `lookup_business_term` tool that consults the business glossary — which has 80+ IDRE-specific term mappings."

**After the answer:**
- *"You didn't type either of those enum names. You typed how a stakeholder would actually phrase it. That's the glossary layer doing its job."*
- *"If we expand the agent trace, you'll see the SQL Writer made 5 tool calls — `lookup_business_term('pending RFI')` was one of them."*

---

## 5. Segment 3 — Time-windowed query

**Prompt:**
```
How many disputes were filed today?
```

**Expected:** number near **244** (was 417 on May 8). ~22s.

**While it runs:**
> "When you say 'today', what does that mean? Today in EST? Today in UTC? The bot uses a single `:now` anchor — locked the moment your question arrives. Both the SQL it generates and the audit log entry record the same `now_anchor_iso`. Two of you asking 'how many disputes today' at the same minute will get the same answer."

**Optional follow-ups (if time allows):**
```
How many disputes were filed in the last 7 days?
```
```
How many disputes were filed this month?
```

These exercise the `find_filter_pattern` tool (one of the 7 in the MCP layer) — it translates "last 7 days" / "this month" / "month-to-date" into the actual SQL date expression.

---

## 6. Segment 4 — The ambiguity gate (FEATURE moment)

**Prompt, intentionally vague:**
```
Show me payment info
```

**Expected:** the bot **does not** generate SQL. Instead, it asks something like:

> "Which type of payment information would you like to see? For example, are you looking for case payments, third-party payments, Capitol Bridge fees, or refunds?"

**Say while pointing at the clarification:**
> "IDRE has 8+ distinct payment types — `CASE_PAYMENT`, `CMS_INVOICE_PAYMENT`, `CAPITOL_BRIDGE_FEE`, `REFUND`, and so on. If the bot just guessed 'all payments', the number would be silently wrong — looks plausible, completely incorrect. So the bot has an ambiguity scorer running before SQL generation that detects three IDRE-specific structural ambiguities: payment type, closure type, and party reference (initiating vs non-initiating). When the score crosses 30%, it halts and asks."

**Reply with:**
```
Case payments in the last 7 days
```

**Expected:** the bot proceeds with a real query and gives you a payment summary.

**Closing line:**
> "You never get a wrong-looking-right number. Clarification beats silent guessing."

---

## 7. Segment 5 — Multi-table join

**Prompt:**
```
Show me the top 5 organizations by case count
```

**Expected:** a 5-row markdown table with columns like `org_name | case_count`. ~40s.

**While it runs:**
> "This needs a join between the `case` table and the `organization` table. You didn't tell the bot that. The schema mapper figured it out — `organizations` triggers an intent regex that force-includes the `organization` + `case_party` tables, plus BM25 ranking pulls in `case`. The FK graph (83 edges) gives the SQL Writer the join keys."

**After the answer:**
- *"All this happens with no embeddings, no ChromaDB, no GPU. Pure BM25 over the 44-table schema catalog. Earlier versions of this bot used vector search; we found that hurt accuracy by 20% on our test harness. So V10 dropped it."*
- *"Notice the `cents_to_dollars` post-processor ran — IDRE stores some money fields as cents in the database, but the bot showed them as dollars in the response. That's one of 10 IDRE-specific post-processors."*

---

## 8. Segment 6 — The agent trace (technical-viewer moment)

**Actions:**
1. Sidebar → toggle **Developer Options**
2. Enable **Show agent trace**
3. Scroll up to the previous answer; click to expand the trace

**What's visible:** all the agents that ran, in order, each with status (`ok` / `warn` / `error`), a one-line summary, and detail bullets.

**Say while pointing at specific entries:**

- *"`Context Loader`** — picked up the org-name entity, applied the MA role, surfaced 1 glossary term"
- *"`Ambiguity Scorer`** — scored this query 0.0 (no ambiguity); skipped clarification"
- *"`Schema Mapper`** — picked 6 tables out of 32 the MA role allows. Notice 3 'Permission-blocked tables' at the bottom — those exist in the schema but my role doesn't see them"
- *"`Platform Context`** — surfaced 1 universal rule and 1 report card. The rule is one of the 8 cross-cutting IDRE rules we maintain in `cross_cutting_rules.json`"
- *"`SQL Writer`** — emitted SQL after 5 tool calls; you can see which tools it picked"
- *"`SQL Validator`** — column-checked, role-rechecked, syntax-safe, passed"
- *"`Executor`** — ran on the read-only RDS connection, came back with 5 rows"
- *"`Post-Processor`** — applied 1 of 10 processors (dispute_numbers in this case)"

**Headline:**
> "Every query is auditable end-to-end. If a number ever looks wrong, we can replay the exact pipeline that produced it — same `:now`, same knowledge version, same schema, same tool calls."

---

## 9. Segment 7 — Feedback loop (Flow B)

**Actions:**
1. Scroll to any prior answer
2. Sidebar → **Query Feedback Mode** → click **✖ No**
3. Pick a category (e.g. "Wrong filters")
4. Add a one-line note (e.g. "should only count cases from this fiscal year")
5. Click **Retry with correction**

**Expected:** the bot writes the original feedback record to `data/feedback_log.jsonl`, then re-runs the pipeline with `is_feedback_retry=True` and `feedback_correction_context` populated. The `feedback_injector` node (which only runs on Flow B) prepends the correction hint to `retry_context`. The SQL Writer sees both the original prompt and the corrected hint; generates fresh SQL.

**Say:**
> "Every feedback record holds the **same fields** as a regular audit log entry — same `now_anchor`, same `knowledge_sha`, same tool calls. So when we replay a feedback case to debug it, we're replaying the exact context. That symmetry between AuditEvent and FeedbackRecord is V10-specific; earlier versions logged minimal info."

> "The corrected answer is ALSO logged, with a cross-reference to the original. Over weeks, this builds a corpus of corrections. The bot doesn't get smarter on its own — but the team can read the corrections and see where the prompt-tuning or glossary updates need to happen."

---

## 10. Recovery tips

| Situation | What to say / do |
|---|---|
| Bot asks an unexpected clarification | Read it, type a single-word answer (e.g. "case payments", "last 7 days") — it'll proceed. Frame it: *"this is the ambiguity gate at work"* |
| First query taking >25s | *"The bot's Python process is warming up — subsequent queries will be faster. The orchestrator initializes 14 agents on first call."* |
| Agent trace shows SQL Writer retried 2-3 times | *"That's the `verify_sql_executes` tool — the SQL Writer runs EXPLAIN against the read replica before declaring its SQL final. If EXPLAIN flags an issue, it tries again. Three internal retries cost ~10 extra seconds but guarantee the SQL actually works."* |
| Empty result (no rows match) | *"The bot succeeded; the filter was just too narrow. Let's broaden it"* — then re-prompt |
| Connection drops mid-demo | Refresh the page. Session history is preserved; the answer panel may need a re-run |
| Browser opens HTTPS by mistake | Prepend `http://` explicitly; some browsers auto-upgrade |

---

## 11. Q&A prep

| Likely question | Crisp answer |
|---|---|
| **How accurate is it?** | Every SQL is column-checked + role-checked + syntax-checked + EXPLAIN-checked before exec. Plus, each Gemini call sees the actual 8 IDRE cross-cutting rules + report cards relevant to the query. We can replay any answer from the audit log with full reproducibility — including the exact `:now` and `knowledge_sha`. |
| **What about security?** | Read-only RDS user. Role-based table filtering is a 3-point defense: context_loader → schema_mapper (the LLM never sees forbidden tables) → sql_validator (re-check at write time). 9 roles defined: MA, PA, PS, AC, AM, CB, VT, VO, DQD. |
| **Where does the data live?** | Inside your AWS account (`822804284820`), `us-east-1`. Same VPC as the IDRE staging RDS cluster. The Gemini LLM only ever sees schema names + glossary terms + the user's question + rule snippets — never raw rows. |
| **How fast is it?** | First query: ~15-20s (warming up). Subsequent: ~10-30s depending on complexity. Multi-table joins are slowest. Production row cap is 100,000 rows; queries exceeding it return capped + flagged. |
| **What if it gives a wrong answer?** | Click ✖, pick a category, add a note. The bot re-runs with your correction via the Flow B feedback path. Both runs (original + corrected) are logged with cross-references. Over time these corrections inform glossary/rule updates. |
| **Can I see the SQL?** | Yes — expand the agent trace. The validated SQL is shown verbatim, along with the EXPLAIN plan. |
| **What does it cost per query?** | A few cents in Gemini calls. The MCP tool layer keeps prompts small (~2k tokens typical) vs the ~30k tokens earlier versions sent. |
| **What if it picks the wrong tables?** | That's what the feedback loop is for. Schema mapper picks tables via BM25 + intent regex; if it picks wrong, mark the result as bad with category "Wrong tables" and the next iteration of the bot's glossary or intent regexes will incorporate that. |
| **What's not in there yet?** | Persistent audit logs across EC2 instance restarts (lost on each deploy until persistent EBS), HTTPS termination, and the IDRE-API-comparison verifier that V9 had (we dropped it — only delivered +1.5% accuracy for significant overhead). |
| **Can we add more personas / roles?** | Yes — roles are config (`access_control.json`), not code. Adding "Compliance Officer" is a JSON edit + a Schema Mapper re-test, not a code release. |
| **Why did you drop V7's embeddings?** | They hurt accuracy by 20.6% on our test harness. The IDRE schema (44 tables) is small enough that pure BM25 over table+column+sample-values text wins on every dimension: determinism, latency, no GPU dependency, easier to debug. |
| **Why did you drop V9's verifier?** | It compared bot SQL output to live IDRE API responses, which sounded good but only delivered +1.5% accuracy vs V8. V10 moved that validation to build-time via a `:now`-anchored test harness — cheaper, faster, and doesn't depend on IDRE's API being up. |

---

## Quick reference card (print and tape to your monitor)

```
S1 Warmup       "How many total disputes are there?"
S2 Status       "How many disputes are in pending RFI status?"
S3 Time         "How many disputes were filed today?"
S4 Vague        "Show me payment info"
        Reply:  "Case payments in the last 7 days"
S5 Multi-join   "Show me the top 5 organizations by case count"
S6 Trace        Sidebar → Developer Options → Show agent trace
S7 Feedback     Click ✖ → category → Retry with correction
```

End of guide.
