# Node 4 — Option E Implementation Plan (Schema Mapper + Platform Context + SQL Writer)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Re-wire `state['schema_context']` + `state['platform_context']` into the SQL Writer's prompt as structured XML blocks, repurpose `platform_context_agent` to surface IDRE cross-cutting rules from `knowledge/data/report_reference_cards.json` + new `knowledge/v10/cross_cutting_rules.json`, expand `sql_writer.SYSTEM_PROMPT` with V6-style cross-cutting rules + display + JOIN skeletons, and remove dead V6-era cooccurrence/RRF code from `schema_mapper`.

**Architecture:** Option E (Hybrid) per `local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md`. Three layers: L1 cached SYSTEM_PROMPT (CAG), L2 per-query XML blocks (lexical retrieval), L3 mandatory `verify_sql_executes` + drill-down tools (MCP). No vector RAG (escape hatches documented).

**Tech Stack:** Python 3.11, LangGraph, Google Gemini 2.5 Pro, pytest. No new dependencies.

**Working dir:** `<HOME>/Downloads/v10_reports_bot/`. Run tests with `py -3.11 -m pytest tests/`. Baseline: 65/65 passing.

**Commit policy:** User reviews diffs before committing — do NOT run `git commit` in any task. Apply changes, run tests, leave working tree dirty for user review.

**Reference docs (read these before starting):**
- `local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md` (the decision)
- `local/docs/superpowers/reports/2026-05-20-node4-option-e-flow.md` (data flow + worked example)
- `local/docs/superpowers/reports/2026-future-node4-history-summary.md` (V5+→V10 evidence)
- `local/testing/sql-compare/DISCUSSION_SUMMARY.md` §5 (the 8 cross-cutting rules)
- `local/docs/superpowers/specs/2026-05-15-v10-reports-bot-design.md` §1 (test-framework flaws — DO NOT cite tainted accuracy numbers)

---

## File Structure

**Files to CREATE:**
- `knowledge/v10/cross_cutting_rules.json` — 8 universal rules + 13 report-card triggers (lexical retrieval source)
- `tests/test_schema_mapper.py` — schema_mapper tests (regression + behavioral)
- `tests/test_platform_context_agent.py` — repurposed agent tests
- `tests/test_sql_writer.py` — XML block injection tests (mocked Gemini)

**Files to MODIFY:**
- `agents/schema_mapper.py` — drop `_rrf_merge`, `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`, `COOCCURRENCE_PATH`; clean docstring
- `agents/platform_context_agent.py` — full body rewrite: drop `knowledge_base` imports; load report cards + universal rules; keyword-match against query; emit structured platform_context
- `agents/sql_writer.py` — expand SYSTEM_PROMPT with 8 rules + display rules + JOIN skeletons; add `_build_user_message()` helper that prepends `<query>`/`<schema>`/`<rules>`/`<reference_sql>`/`<role>` XML blocks
- `core/orchestrator.py` — fix ARC-13 ThreadPool race with `copy.deepcopy(state)` before each agent submit; update module docstring
- `data/README.md` — add Schema catalog dual-path section; fix Node 3 stale lines

**Files to DELETE:**
- `knowledge/knowledge_base.py` — only importer was platform_context_agent (rewritten in Task 5); zero callers after Task 5

---

## Phase ordering

Phases ordered to minimize risk and keep tests passing throughout:

1. **Phase 3 first** (Task 1) — pure deletion of provably-dead code. Lowest risk. Tests verify deletion.
2. **Phase 2** (Tasks 2-6) — create new knowledge artifact + rewrite platform_context_agent + delete knowledge_base.py + fix ThreadPool race.
3. **Phase 1** (Tasks 7-9) — sql_writer SYSTEM_PROMPT expansion + XML-block injection.
4. **Phase 4** (Tasks 10-11) — docs update + harness baseline.

Each task is self-contained. Each ends with the test suite running clean (existing 65 tests + new ones added by the task).

---

## Task 1: Remove dead V6 cooccurrence + RRF from schema_mapper

**Files:**
- Test: `tests/test_schema_mapper.py` (NEW)
- Modify: `agents/schema_mapper.py:26-38, 144-220, 285, 339`

### Step 1.1: Write the failing regression test

Create `tests/test_schema_mapper.py`:

```python
"""Tests for agents/schema_mapper.py."""
import agents.schema_mapper as sm


def test_dead_v6_cooccurrence_functions_removed():
    """V6 RRF + cooccurrence functions removed in Node 4.

    History: V6 introduced these for hybrid vector+BM25 fusion.
    V8 removed ChromaDB but left these defs orphaned. table_cooccurrence.json
    was never populated in any version. See:
    local/docs/superpowers/reports/2026-future-node4-history-summary.md
    """
    assert not hasattr(sm, "_rrf_merge"), "_rrf_merge orphaned since V8 — must be removed"
    assert not hasattr(sm, "save_cooccurrence"), "save_cooccurrence never had a caller — must be removed"
    assert not hasattr(sm, "_load_cooccurrence"), "_load_cooccurrence input file never existed — must be removed"
    assert not hasattr(sm, "_boost_cooccurring"), "_boost_cooccurring is permanent no-op — must be removed"
    assert not hasattr(sm, "COOCCURRENCE_PATH"), "COOCCURRENCE_PATH constant has no consumer — must be removed"


def test_no_math_import():
    """`math` import was only used by removed code; should be gone."""
    import inspect
    source = inspect.getsource(sm)
    # `import math` is on its own line in the imports block
    assert "\nimport math\n" not in source, "math import unused after dead-code removal"
```

- [ ] **Step 1.1 done.** File created.

### Step 1.2: Run the test to verify it fails

Run from `<HOME>/Downloads/v10_reports_bot/`:

```
py -3.11 -m pytest tests/test_schema_mapper.py -v
```

Expected: FAIL on `test_dead_v6_cooccurrence_functions_removed` (all five assertions fail — the functions still exist).

- [ ] **Step 1.2 done.**

### Step 1.3: Modify `agents/schema_mapper.py` to remove the dead code

Apply these edits:

**Edit 1 — remove `COOCCURRENCE_PATH` constant (line 38):**

Find:
```python
SCHEMA_CATALOG_PATH = os.path.join(os.path.dirname(__file__), "..", "schema_catalog.json")
COOCCURRENCE_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "table_cooccurrence.json")

_catalog_docs_cache = None
```

Replace with:
```python
# MySQL-derived catalog (FKs + sample values). Paired with the
# Prisma-derived `knowledge/v10/schema_catalog.json` used by the LLM
# tools — see data/README.md for the dual-path explanation.
SCHEMA_CATALOG_PATH = os.path.join(os.path.dirname(__file__), "..", "schema_catalog.json")

_catalog_docs_cache = None
```

**Edit 2 — remove `_rrf_merge` (lines 144-152):**

Find:
```python
def _rrf_merge(vector_ranked: list[str], bm25_ranked: list[tuple[str, float]], k: int = 60) -> list[str]:
    scores: dict[str, float] = {}
    for rank, table in enumerate(vector_ranked):
        scores[table] = scores.get(table, 0) + 1.0 / (k + rank + 1)
    for rank, (table, _) in enumerate(bm25_ranked):
        scores[table] = scores.get(table, 0) + 1.0 / (k + rank + 1)
    merged = sorted(scores.items(), key=lambda x: -x[1])
    return [table for table, _ in merged]


# ── V6: Dynamic TOP_K ────────────────────────────────────────────────────────
```

Replace with:
```python
# ── V6: Dynamic TOP_K ────────────────────────────────────────────────────────
```

**Edit 3 — remove `_load_cooccurrence`, `_boost_cooccurring`, `save_cooccurrence` block (lines 177-220):**

Find the entire block starting at:
```python
# ── V6: Table co-occurrence ──────────────────────────────────────────────────

def _load_cooccurrence() -> dict[str, dict[str, int]]:
    ...
```

through the end of `save_cooccurrence(...)` function (ending at `except OSError: pass`). Delete the whole block including the section comment.

**Edit 4 — remove call site in `get_relevant_tables` (line 285):**

Find:
```python
    all_table_names = list(catalog_docs.keys())
    ranked = _boost_cooccurring(ranked[:top_k], all_table_names)
    return ranked[:top_k]
```

Replace with:
```python
    return ranked[:top_k]
```

**Edit 5 — remove call site in `schema_mapper_node` (lines 338-339):**

Find:
```python
    all_table_names = list(_get_catalog_docs().keys())
    tables = _boost_cooccurring(tables, all_table_names, max_extra=2)
    if permitted:
        tables = [t for t in tables if t in permitted]
```

Replace with:
```python
    if permitted:
        tables = [t for t in tables if t in permitted]
```

**Edit 6 — remove `import math` (line 27):**

Find:
```python
import json
import math
import os
```

Replace with:
```python
import json
import os
```

**Edit 7 — update docstring (lines 1-25):**

Find the module docstring starting `"""Schema Mapper Agent — V8` through `... co-occurrence boost.\n"""`. Replace with:

```python
"""
Schema Mapper Agent — V10 (post-Node-4)

Picks the relevant subset of tables for the user query. Pure BM25
ranking over compiled per-table documents (name + description +
columns + foreign keys + sample values), plus intent-detection
regexes that force-include certain tables (org_name → organization
+ case_party; payment terms → payment + case_payment_allocation;
NIP/IP → case_party + organization). Dynamic top-K (3/5/6/8) based
on query word count + connector density. Filters against
permitted_tables for the role.

Reads `schema_catalog.json` at the repo root (MySQL-derived: has FKs
and sample values). A second Prisma-derived catalog at
`knowledge/v10/schema_catalog.json` is read by the LLM tools
(`tools/idre_tools.py`) — it has the freshest model list but no FKs
or sample values. Dual-path is documented in `data/README.md`;
unification is deferred to Node 5.

NO vector embeddings. NO ChromaDB.

History:
- V6: BM25 baseline + ChromaDB hybrid + RRF + cooccurrence boost.
- V8: removed ChromaDB; left `_rrf_merge` orphaned and the
  cooccurrence functions inert (input file never created).
- V10 Node 4 (2026-05-20): removed `_rrf_merge`,
  `save_cooccurrence`, `_load_cooccurrence`, `_boost_cooccurring`,
  `COOCCURRENCE_PATH` (all dead for 4+ generations). See
  `local/docs/superpowers/reports/2026-future-node4-history-summary.md`.
"""
```

- [ ] **Step 1.3 done.**

### Step 1.4: Run the new + existing tests

Run from `<HOME>/Downloads/v10_reports_bot/`:

```
py -3.11 -m pytest tests/ -v
```

Expected: 67 passed (65 prior + 2 new in test_schema_mapper.py).

If `test_dead_v6_cooccurrence_functions_removed` fails on any assertion, check that the specific function/constant was deleted from `agents/schema_mapper.py`.

If any prior test fails, the deletion broke a caller. Run `grep -n "_boost_cooccurring\|_rrf_merge\|save_cooccurrence\|_load_cooccurrence\|COOCCURRENCE_PATH" .` from `v10_reports_bot/` to find stragglers.

- [ ] **Step 1.4 done.**

---

## Task 2: Create `knowledge/v10/cross_cutting_rules.json`

**Files:**
- Create: `knowledge/v10/cross_cutting_rules.json`
- Test: `tests/test_platform_context_agent.py` (NEW — partial; one structural test)

### Step 2.1: Write the failing structural test

Create `tests/test_platform_context_agent.py`:

```python
"""Tests for agents/platform_context_agent.py (Option E rewrite)."""
import json
import os

KNOWLEDGE_DIR = os.path.join(os.path.dirname(__file__), "..", "knowledge", "v10")


def test_cross_cutting_rules_json_exists_with_expected_shape():
    """Universal cross-cutting rules + report-card triggers, hand-curated.

    Source: local/testing/sql-compare/DISCUSSION_SUMMARY.md §5 (8 rules)
            + 13 report cards in knowledge/data/report_reference_cards.json
    """
    path = os.path.join(KNOWLEDGE_DIR, "cross_cutting_rules.json")
    assert os.path.exists(path), "cross_cutting_rules.json must exist"
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    assert "version" in data
    assert "universal_rules" in data
    assert "report_card_triggers" in data

    # 8 cross-cutting rules from DISCUSSION_SUMMARY §5
    rules = data["universal_rules"]
    assert len(rules) >= 8, f"expected >=8 universal rules, got {len(rules)}"

    required_rule_ids = {
        "outstanding_payments", "due_date_handling", "cms_payment_type",
        "payout_entity_matching", "case_balance_formula",
        "recent_activity_window", "arbitrator_team_filter",
        "daily_funds_grouping",
    }
    rule_ids = {r["id"] for r in rules}
    missing = required_rule_ids - rule_ids
    assert not missing, f"missing rule ids: {missing}"

    for rule in rules:
        assert "id" in rule
        assert "applies_when" in rule, f"rule {rule['id']} missing applies_when"
        assert "rule" in rule, f"rule {rule['id']} missing rule body"
        assert "keywords" in rule and isinstance(rule["keywords"], list) and rule["keywords"], (
            f"rule {rule['id']} must have non-empty keywords list"
        )

    # Report-card triggers point at cards in knowledge/data/report_reference_cards.json
    triggers = data["report_card_triggers"]
    assert len(triggers) >= 10, "expected at least 10 report-card triggers"

    cards_path = os.path.join(KNOWLEDGE_DIR, "..", "data", "report_reference_cards.json")
    with open(cards_path, encoding="utf-8") as f:
        card_ids = {r["id"] for r in json.load(f)["reports"]}

    for t in triggers:
        assert "card_id" in t
        assert "keywords" in t and isinstance(t["keywords"], list) and t["keywords"]
        assert t["card_id"] in card_ids, (
            f"trigger card_id {t['card_id']} not found in report_reference_cards.json"
        )
```

- [ ] **Step 2.1 done.**

### Step 2.2: Run the test to verify it fails

```
py -3.11 -m pytest tests/test_platform_context_agent.py::test_cross_cutting_rules_json_exists_with_expected_shape -v
```

Expected: FAIL with `AssertionError: cross_cutting_rules.json must exist` (or `FileNotFoundError` from the test itself if the path doesn't exist).

- [ ] **Step 2.2 done.**

### Step 2.3: Create `knowledge/v10/cross_cutting_rules.json`

Write this exact content to `knowledge/v10/cross_cutting_rules.json`:

```json
{
  "version": "1.0",
  "extracted_from": "DISCUSSION_SUMMARY.md §5 (8 rules learned from comparing bot SQL vs IDRE Prisma source) + report_reference_cards.json (13 card triggers)",
  "extraction_date": "2026-05-20",
  "description": "Universal cross-cutting rules that apply to any query matching their keywords, plus per-report card triggers. Loaded by platform_context_agent and surfaced into state['platform_context'] for the sql_writer prompt.",
  "universal_rules": [
    {
      "id": "outstanding_payments",
      "applies_when": "query mentions outstanding payments, unpaid disputes, what's owed, money owed, awaiting payment",
      "keywords": ["outstanding", "unpaid", "owed", "awaiting payment", "not paid", "payment pending", "pending payment"],
      "rule": "IDRE defines 'outstanding payment' as cases in one of 5 specific statuses AND a NOT EXISTS subquery confirming the relevant party has not paid. Statuses: PENDING_PAYMENTS, PENDING_SECOND_PAYMENT, PENDING_ADMINISTRATIVE_CLOSURE, INELIGIBLE, INELIGIBLE_PENDING_ADMIN_FEE. 'Paid' means EXISTS a case_payment_allocation for that partyType joined to payment with direction='INCOMING' AND status IN ('PENDING','APPROVED','COMPLETED'). Party-specific (IP vs NIP).",
      "sql_snippet": "WHERE c.status IN ('PENDING_PAYMENTS','PENDING_SECOND_PAYMENT','PENDING_ADMINISTRATIVE_CLOSURE','INELIGIBLE','INELIGIBLE_PENDING_ADMIN_FEE') AND NOT EXISTS (SELECT 1 FROM case_payment_allocation cpa JOIN payment p ON p.id = cpa.paymentId WHERE cpa.caseId = c.id AND cpa.partyType = 'INITIATING' AND p.direction = 'INCOMING' AND p.status IN ('PENDING','APPROVED','COMPLETED'))"
    },
    {
      "id": "due_date_handling",
      "applies_when": "query mentions due dates, deadlines, overdue, urgent, past due, upcoming deadlines",
      "keywords": ["due date", "due dates", "deadline", "overdue", "past due", "urgent", "upcoming due", "due soon", "expire"],
      "rule": "IDRE computes a case's primary due date by COALESCE across 4 columns in this priority: due_date, eligibilityDueDate, paymentDueDate, due_date_until_decision. To filter cases with ANY due date passed/upcoming, OR-test all 4 columns. The dueDateType label is derived from which column is non-null.",
      "sql_snippet": "WHERE (c.due_date < NOW() OR c.eligibilityDueDate < NOW() OR c.paymentDueDate < NOW() OR c.due_date_until_decision < NOW()) -- and COALESCE for primary date selection: COALESCE(c.due_date, c.eligibilityDueDate, c.paymentDueDate, c.due_date_until_decision) AS primaryDueDate"
    },
    {
      "id": "cms_payment_type",
      "applies_when": "query mentions CMS payments, CMS revenue, CMS amounts",
      "keywords": ["cms", "cms payment", "cms revenue", "centers for medicare"],
      "rule": "'CMS payments' in IDRE = payment.type = 'CASE_PAYMENT'. The bot must NEVER use 'CMS_INVOICE_PAYMENT' or 'CMS_ADMIN_FEE_TRANSFER' as a filter — those enum values do exist but they're not what users mean by 'CMS payment'. 'CMS' is the report context, not the payment type.",
      "sql_snippet": "WHERE p.type = 'CASE_PAYMENT' AND p.status = 'COMPLETED'"
    },
    {
      "id": "payout_entity_matching",
      "applies_when": "query mentions payouts to a specific entity (Capitol Bridge, Halo, VeraTru, etc.)",
      "keywords": ["payout", "payouts to", "paid to", "capitol bridge", "halo", "veratru", "vera tru", "payee"],
      "rule": "Match payee entities through the bankingSnapshot JSON field on payment, NOT through the organization table. Use LOWER(JSON_UNQUOTE(JSON_EXTRACT(p.bankingSnapshot, '$.accountHolderName'))) OR LOWER(p.recipientName). Always filter direction='OUTGOING' AND status='COMPLETED'.",
      "sql_snippet": "WHERE p.direction = 'OUTGOING' AND p.status = 'COMPLETED' AND (LOWER(JSON_UNQUOTE(JSON_EXTRACT(p.bankingSnapshot, '$.accountHolderName'))) LIKE '%capitol bridge%' OR LOWER(p.recipientName) LIKE '%capitol bridge%')"
    },
    {
      "id": "case_balance_formula",
      "applies_when": "query mentions case balance, net balance, money allocated/refunded per case",
      "keywords": ["case balance", "balance", "net balance", "case allocated", "case refunded"],
      "rule": "balance = SUM(allocatedAmount from INCOMING APPROVED/COMPLETED payments) - SUM(refundAmountCents/100 from COMPLETED case_refunds). Use case_refunds table for refunds, NOT case_payment_allocation. Do NOT subtract OUTGOING from INCOMING — refunds live in case_refunds.",
      "sql_snippet": "SELECT c.id, (COALESCE(alloc.totalAllocated, 0) - COALESCE(ref.totalRefunded, 0)) AS balance FROM `case` c LEFT JOIN (SELECT cpa.caseId, SUM(cpa.allocatedAmount) AS totalAllocated FROM case_payment_allocation cpa JOIN payment p ON p.id = cpa.paymentId WHERE p.direction='INCOMING' AND p.status IN ('APPROVED','COMPLETED') GROUP BY cpa.caseId) alloc ON alloc.caseId = c.id LEFT JOIN (SELECT cr.caseId, SUM(cr.refundAmountCents)/100.0 AS totalRefunded FROM case_refunds cr WHERE cr.status='COMPLETED' GROUP BY cr.caseId) ref ON ref.caseId = c.id"
    },
    {
      "id": "recent_activity_window",
      "applies_when": "query mentions recent, today, this week, latest, last 7 days, recent activity",
      "keywords": ["recent", "today", "this week", "latest", "last 7 days", "recent activity", "past week"],
      "rule": "Apply a 7-day recency filter for 'recent' / 'this week' / 'latest'. Use :now placeholder so executor can substitute the temporal anchor. Without this, queries return all-time data (e.g., 889K case_actions instead of last-week's 8K).",
      "sql_snippet": "WHERE createdAt >= DATE_SUB(:now, INTERVAL 7 DAY)"
    },
    {
      "id": "arbitrator_team_filter",
      "applies_when": "query asks about arbitrators, team performance, assigned-to, staff caseload",
      "keywords": ["arbitrator", "arbitrators", "team performance", "team", "caseload", "assigned to", "staff performance", "workload"],
      "rule": "When counting cases per user (arbitrator/team queries): use case.assignedToId for the JOIN (NOT closed_by_user_id which is almost always empty). Filter user.role IN ('arbitrator', 'arbitrator-contractor', 'admin-support', 'eligibility-specialist'). Use LEFT JOIN to include 0-case users when listing workload. Active arbitrators come from the user table by role, not from counting case assignments.",
      "sql_snippet": "SELECT u.id, u.name, COUNT(c.id) AS case_count FROM `user` u LEFT JOIN `case` c ON c.assignedToId = u.id WHERE u.role IN ('arbitrator','arbitrator-contractor','admin-support','eligibility-specialist') GROUP BY u.id, u.name"
    },
    {
      "id": "daily_funds_grouping",
      "applies_when": "query mentions daily funds, daily net, net cash position, incoming vs outgoing",
      "keywords": ["daily funds", "net cash", "net position", "incoming vs outgoing", "daily net", "fund flow"],
      "rule": "Net cash = SUM(amount WHERE direction='INCOMING') - SUM(amount WHERE direction='OUTGOING'), filtered to status IN ('APPROVED','COMPLETED'), grouped by direction for breakdown. NOT 'count of new cases today' — that's a different metric.",
      "sql_snippet": "SELECT p.direction, SUM(p.amount) AS total FROM payment p WHERE p.status IN ('APPROVED','COMPLETED') AND DATE(p.createdAt) = DATE(:now) GROUP BY p.direction"
    },
    {
      "id": "soft_delete_line_items",
      "applies_when": "query touches dispute_line_items",
      "keywords": ["line item", "line items", "dispute_line_items", "dispute lines"],
      "rule": "Always filter dispute_line_items WHERE status='ACTIVE'. 'REMOVED' rows are soft-deleted and must not appear.",
      "sql_snippet": "WHERE dli.status = 'ACTIVE'"
    },
    {
      "id": "terminal_statuses",
      "applies_when": "query asks about active vs closed cases",
      "keywords": ["active case", "active cases", "active dispute", "open case", "open dispute", "closed case", "terminal"],
      "rule": "Terminal statuses (case is closed): CLOSED_DEFAULT, CLOSED_INITIATING_PARTY, CLOSED_NON_INITIATING_PARTY, CLOSED_ADMINISTRATIVE, CLOSED_SPLIT_DECISION, NOTICE_OF_DISMISSAL_NON_PAYMENT, CLOSED_DEFAULT_IP, CLOSED_DEFAULT_NIP, INELIGIBLE, FINAL_DETERMINATION_RENDERED. Source: config/business_glossary.json terminal-status entry (single source of truth post-Node 3).",
      "sql_snippet": "WHERE c.status NOT IN ('CLOSED_DEFAULT','CLOSED_INITIATING_PARTY','CLOSED_NON_INITIATING_PARTY','CLOSED_ADMINISTRATIVE','CLOSED_SPLIT_DECISION','NOTICE_OF_DISMISSAL_NON_PAYMENT','CLOSED_DEFAULT_IP','CLOSED_DEFAULT_NIP','INELIGIBLE','FINAL_DETERMINATION_RENDERED')"
    },
    {
      "id": "organization_join_paths",
      "applies_when": "query mentions an organization name or filters by organization",
      "keywords": ["organization", "company", "provider", "health plan", "insurer", "by organization", "by org"],
      "rule": "JOIN organization through the appropriate FK based on context: nonInitiatingPartyOrganizationId for NIP, initiatingPartyOrganizationId for IP, ownedByOrganizationId for owner. When unclear which party, OR across all three FKs.",
      "sql_snippet": "JOIN organization nip_org ON nip_org.id = c.nonInitiatingPartyOrganizationId WHERE nip_org.name LIKE '%<name>%'"
    },
    {
      "id": "dispute_number_display",
      "applies_when": "any query listing or counting cases",
      "keywords": ["case", "cases", "dispute", "disputes", "list cases", "show cases"],
      "rule": "Always SELECT `case`.shortId AS dispute_number for user-facing displays. Never expose `case`.id (internal UUID, useless to users). When the user searches by 'DISP-XXXXXXX', strip the DISP- prefix: WHERE `case`.shortId = 'XXXXXXX'.",
      "sql_snippet": "SELECT `case`.shortId AS dispute_number, ..."
    }
  ],
  "report_card_triggers": [
    {"card_id": "due-dates", "keywords": ["due date", "due dates", "deadline", "overdue", "past due", "urgent"]},
    {"card_id": "case-analytics", "keywords": ["case analytics", "case volume", "case trend", "outcome analysis", "resolution time"]},
    {"card_id": "case-balance", "keywords": ["case balance", "balance report", "allocated", "net balance"]},
    {"card_id": "outstanding-payments", "keywords": ["outstanding payment", "unpaid", "owed", "payment due", "not paid"]},
    {"card_id": "cms-payments", "keywords": ["cms payment", "cms analytics", "cms fee", "medicare payment", "cms invoice"]},
    {"card_id": "dashboard-stats", "keywords": ["dashboard", "quick stats", "summary stats", "overview", "kpi"]},
    {"card_id": "team-performance", "keywords": ["team performance", "arbitrator performance", "caseload", "productivity", "staff performance"]},
    {"card_id": "unpaid-disputes", "keywords": ["unpaid dispute", "dispute payment status", "ip payment", "nip payment"]},
    {"card_id": "idre-payouts", "keywords": ["payout", "halo", "veratru", "capitol bridge", "internal payout", "entity payout"]},
    {"card_id": "daily-funds", "keywords": ["daily funds", "incoming funds", "outgoing funds", "daily reconciliation", "net position"]},
    {"card_id": "daily-transactions", "keywords": ["daily transaction", "transaction report", "quickbooks", "7-digit", "seven digit"]},
    {"card_id": "recent-activity", "keywords": ["recent activity", "activity feed", "latest activity", "recent changes"]},
    {"card_id": "payment-variance", "keywords": ["payment variance", "overpayment", "underpayment", "variance report"]}
  ]
}
```

- [ ] **Step 2.3 done.**

### Step 2.4: Run the test to verify it passes

```
py -3.11 -m pytest tests/test_platform_context_agent.py::test_cross_cutting_rules_json_exists_with_expected_shape -v
```

Expected: PASS.

If `trigger card_id X not found in report_reference_cards.json`, check that the `card_id` you used matches an actual `id` in `knowledge/data/report_reference_cards.json` (case-sensitive).

- [ ] **Step 2.4 done.**

---

## Task 3: Repurpose `platform_context_agent` — body rewrite

**Files:**
- Modify: `agents/platform_context_agent.py` (full body rewrite — keep file, rewrite contents)
- Test: `tests/test_platform_context_agent.py` (add tests)

### Step 3.1: Write the failing behavioral tests

Append to `tests/test_platform_context_agent.py`:

```python
import importlib

# Import freshly so we exercise the rewritten module.
import agents.platform_context_agent as pca


def _state(query: str, **kw):
    base = {
        "user_query": query,
        "resolved_query": query,
        "relevant_tables": [],
        "agent_trace": [],
    }
    base.update(kw)
    return base


def test_due_date_query_surfaces_4_column_or_rule():
    """A query about due dates must surface the due_date_handling rule
    AND the due-dates report card."""
    state = _state("List all overdue cases by assigned arbitrator")
    result = pca.platform_context_node(state)
    ctx = result["platform_context"]
    # universal rule should fire
    assert "due_date" in ctx and ("eligibilityDueDate" in ctx or "paymentDueDate" in ctx), (
        f"due_date_handling rule not surfaced; got: {ctx[:500]}"
    )
    # the team-performance / arbitrator rule should also fire
    assert "arbitrator" in ctx.lower(), "arbitrator_team_filter rule expected"


def test_unrelated_query_does_not_surface_capitol_bridge_rule():
    """A simple unrelated query must NOT surface the payout rule.

    Regression: avoid context bloat from over-eager keyword matching.
    """
    state = _state("How many total cases are there?")
    result = pca.platform_context_node(state)
    ctx = result["platform_context"].lower()
    assert "capitol bridge" not in ctx
    assert "bankingsnapshot" not in ctx
    assert "cms_invoice_payment" not in ctx


def test_case_balance_query_surfaces_case_refunds_rule():
    state = _state("What is the net balance per case for the top 10?")
    ctx = pca.platform_context_node(state)["platform_context"]
    assert "case_refunds" in ctx, f"case_balance_formula rule not surfaced; got: {ctx[:500]}"


def test_empty_context_when_no_keywords_match():
    """Truly unrelated query produces no rules — agent should emit empty
    platform_context (sql_writer will skip the <rules> XML block)."""
    state = _state("xyz random tokens nothing meaningful")
    result = pca.platform_context_node(state)
    assert result["platform_context"] == "" or "no specific" in result["platform_context"].lower()


def test_no_imports_from_retired_knowledge_base():
    """Regression: old knowledge_base imports must be gone."""
    import inspect
    importlib.reload(pca)
    source = inspect.getsource(pca)
    assert "from knowledge.knowledge_base" not in source
    assert "get_platform_context_for_query" not in source
    assert "search_by_concepts" not in source


def test_trace_entry_added():
    state = _state("List overdue cases by arbitrator")
    result = pca.platform_context_node(state)
    trace = result["agent_trace"]
    assert len(trace) >= 1
    last = trace[-1]
    assert last["agent"] == "Platform Context"
    assert last["status"] in ("ok", "warn")
    assert "summary" in last and "detail" in last
```

- [ ] **Step 3.1 done.**

### Step 3.2: Run the new tests to verify they fail

```
py -3.11 -m pytest tests/test_platform_context_agent.py -v
```

Expected: all 6 new tests FAIL (current agent reads retired V7 RAG inputs, returns empty; doesn't load report cards).

- [ ] **Step 3.2 done.**

### Step 3.3: Rewrite `agents/platform_context_agent.py`

Replace the **entire contents** of `agents/platform_context_agent.py` with:

```python
"""
Platform Context Agent — V10 (Node 4 rewrite, Option E)

Surfaces IDRE cross-cutting business rules + matched report-card
context for the sql_writer's <rules> block.

Two inputs:
  - `knowledge/v10/cross_cutting_rules.json` — 12 universal rules with
    explicit `keywords` arrays + 13 report-card triggers
    (lexical-match table)
  - `knowledge/data/report_reference_cards.json` — 13 report cards with
    `critical_detail`, `where_logic`, `bot_sql_equivalent`

Flow:
  1. Lowercase the query.
  2. For each universal rule, score = count of its keywords present
     as substrings in the query. Surface rules with score >= 1.
  3. For each report-card trigger, score = count of matching keywords.
     If score >= 1, load that card and surface its critical_detail +
     where_logic + bot_sql_equivalent.
  4. Cap at 4 universal rules + 2 report cards (lost-in-the-middle hygiene).
  5. Emit a formatted string into state['platform_context']; sql_writer
     wraps it in <rules>...</rules>.

History:
  - V6 introduction (Apr 26): concept extraction, staleness, confidence
    markers, section pruning. Read from knowledge/data/platform_rules.json.
  - V10 spec §3 (May 15): retired knowledge/data/ RAG inputs. The agent
    ran harmlessly with empty inputs.
  - V10 Node 4 (May 20): rewritten to read report_reference_cards.json
    (already on disk since V7) + new cross_cutting_rules.json. Old
    knowledge_base.py import dropped (the only importer was this
    agent — knowledge_base.py is removed in the same node).

Decision doc: local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any

from state.context import GraphState
from tracing import trace_agent


_RULES_PATH = os.path.join(
    os.path.dirname(__file__), "..", "knowledge", "v10", "cross_cutting_rules.json"
)
_CARDS_PATH = os.path.join(
    os.path.dirname(__file__), "..", "knowledge", "data", "report_reference_cards.json"
)

_MAX_UNIVERSAL_RULES = 4
_MAX_REPORT_CARDS = 2


@lru_cache(maxsize=1)
def _load_rules() -> dict[str, Any]:
    if not os.path.exists(_RULES_PATH):
        return {"universal_rules": [], "report_card_triggers": []}
    with open(_RULES_PATH, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _load_cards() -> dict[str, dict[str, Any]]:
    if not os.path.exists(_CARDS_PATH):
        return {}
    with open(_CARDS_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return {r["id"]: r for r in data.get("reports", [])}


def _score_keywords(query_lower: str, keywords: list[str]) -> int:
    return sum(1 for kw in keywords if kw.lower() in query_lower)


def _match_universal_rules(query_lower: str) -> list[dict[str, Any]]:
    rules = _load_rules().get("universal_rules", [])
    scored = []
    for r in rules:
        s = _score_keywords(query_lower, r.get("keywords", []))
        if s > 0:
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:_MAX_UNIVERSAL_RULES]]


def _match_report_cards(query_lower: str) -> list[dict[str, Any]]:
    triggers = _load_rules().get("report_card_triggers", [])
    cards_index = _load_cards()
    scored = []
    for t in triggers:
        s = _score_keywords(query_lower, t.get("keywords", []))
        if s > 0 and t["card_id"] in cards_index:
            scored.append((s, cards_index[t["card_id"]]))
    scored.sort(key=lambda x: -x[0])
    seen: set[str] = set()
    picked: list[dict[str, Any]] = []
    for _, card in scored:
        if card["id"] in seen:
            continue
        seen.add(card["id"])
        picked.append(card)
        if len(picked) >= _MAX_REPORT_CARDS:
            break
    return picked


def _format_universal(rule: dict[str, Any]) -> str:
    lines = [f"[{rule['id']}]"]
    lines.append(f"  When: {rule.get('applies_when', '')}")
    lines.append(f"  Rule: {rule.get('rule', '')}")
    snippet = rule.get("sql_snippet")
    if snippet:
        lines.append(f"  SQL snippet: {snippet}")
    return "\n".join(lines)


def _format_card(card: dict[str, Any]) -> str:
    lines = [f"[report:{card['id']}] {card.get('name', '')}"]
    tables = card.get("tables", [])
    if tables:
        lines.append(f"  Tables: {', '.join(tables)}")
    crit = card.get("critical_detail")
    if crit:
        lines.append(f"  Critical detail: {crit}")
    wlogic = card.get("where_logic")
    if wlogic:
        lines.append(f"  WHERE logic: {wlogic}")
    joins = card.get("joins")
    if joins:
        lines.append(f"  Joins: {joins}")
    sql = card.get("bot_sql_equivalent")
    if sql:
        # Truncate very long SQL to keep token budget tight.
        sql_view = sql if len(sql) <= 1200 else sql[:1200] + " /* truncated */"
        lines.append(f"  Reference SQL: {sql_view}")
    return "\n".join(lines)


@trace_agent("v10.agent.platform_context")
def platform_context_node(state: GraphState) -> GraphState:
    query = state.get("resolved_query") or state.get("user_query", "")
    query_lower = query.lower()

    universal = _match_universal_rules(query_lower)
    cards = _match_report_cards(query_lower)

    sections: list[str] = []
    if universal:
        sections.append(
            "=== IDRE CROSS-CUTTING RULES (universal) ===\n"
            + "\n\n".join(_format_universal(r) for r in universal)
        )
    if cards:
        sections.append(
            "=== IDRE REPORT-SPECIFIC RULES (matched cards) ===\n"
            + "\n\n".join(_format_card(c) for c in cards)
        )
    platform_context = "\n\n".join(sections)

    detail: list[str] = []
    if universal:
        detail.append(f"Universal rules: {', '.join(r['id'] for r in universal)}")
    if cards:
        detail.append(f"Report cards: {', '.join(c['id'] for c in cards)}")
    if not platform_context:
        summary = "No platform rules matched — using schema only"
        status = "warn"
    else:
        summary = (
            f"Surfaced {len(universal)} rule(s) + {len(cards)} report card(s)"
        )
        status = "ok"

    trace_entry = {
        "agent": "Platform Context",
        "status": status,
        "summary": summary,
        "detail": detail,
    }
    trace = state.get("agent_trace", []) + [trace_entry]

    return {
        **state,
        "platform_context": platform_context,
        "agent_trace": trace,
    }
```

- [ ] **Step 3.3 done.**

### Step 3.4: Run the new + full test suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 67 prior tests + 7 new in test_platform_context_agent.py = 74 passing (67 from Task 1 baseline + 1 structural from Task 2 step + 6 behavioral added in this step).

If `test_no_imports_from_retired_knowledge_base` fails, check the new agent body has no `from knowledge.knowledge_base ...` line.

If any prior test fails, the rewrite broke a caller. Re-check `state['platform_context']` semantics are preserved (output is still a string, still goes to state, still adds an agent_trace entry).

- [ ] **Step 3.4 done.**

---

## Task 4: Delete `knowledge/knowledge_base.py`

**Files:**
- Delete: `knowledge/knowledge_base.py`
- Test: `tests/test_platform_context_agent.py` (add regression test)

### Step 4.1: Verify no other importer

Run from `v10_reports_bot/`:

```
py -3.11 -c "import os, re; hits = []
for root, dirs, files in os.walk('.'):
    if '__pycache__' in root or '.git' in root: continue
    for f in files:
        if f.endswith('.py'):
            p = os.path.join(root, f)
            with open(p, encoding='utf-8', errors='ignore') as fh:
                if 'knowledge_base' in fh.read() and 'knowledge_base.py' not in p:
                    hits.append(p)
print('importers:', hits)"
```

Expected output: `importers: []` (after Task 3's rewrite removed the import from platform_context_agent.py).

If output is non-empty, do not proceed with deletion — investigate the remaining importer.

- [ ] **Step 4.1 done.**

### Step 4.2: Write the failing deletion regression test

Append to `tests/test_platform_context_agent.py`:

```python
def test_knowledge_base_module_deleted():
    """The V7-era knowledge_base.py is removed — its sole importer was
    platform_context_agent (rewritten in Task 3); zero callers after."""
    path = os.path.join(KNOWLEDGE_DIR, "..", "knowledge_base.py")
    assert not os.path.exists(path), "knowledge/knowledge_base.py must be removed"
```

- [ ] **Step 4.2 done.**

### Step 4.3: Run the test to verify it fails

```
py -3.11 -m pytest tests/test_platform_context_agent.py::test_knowledge_base_module_deleted -v
```

Expected: FAIL (file still exists).

- [ ] **Step 4.3 done.**

### Step 4.4: Delete the file

Run from `v10_reports_bot/`:

```
rm knowledge/knowledge_base.py
```

(On Windows PowerShell: `Remove-Item knowledge/knowledge_base.py`.)

- [ ] **Step 4.4 done.**

### Step 4.5: Run full test suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 75 passing (74 prior + 1 deletion regression).

- [ ] **Step 4.5 done.**

---

## Task 5: Fix ARC-13 ThreadPool race in `core/orchestrator.py`

**Files:**
- Modify: `core/orchestrator.py` (`_parallel_schema_and_context` function only)

### Step 5.1: Write the failing test

Append to `tests/test_platform_context_agent.py`:

```python
def test_parallel_agents_get_isolated_state_copies():
    """ARC-13 fix: schema_mapper + platform_context_node must not share
    the same state dict reference. Each sees a deep copy; merge happens
    after both complete."""
    from core.orchestrator import _parallel_schema_and_context

    # State contains a mutable list that, if shared, could race.
    seen_ids: list[int] = []

    def fake_mapper(state):
        seen_ids.append(id(state))
        return {**state, "relevant_tables": ["case"], "schema_context": "M"}

    def fake_context(state):
        seen_ids.append(id(state))
        return {**state, "platform_context": "P"}

    import core.orchestrator as orch
    orig_mapper = orch.schema_mapper_node
    orig_context = orch.platform_context_node
    orch.schema_mapper_node = fake_mapper
    orch.platform_context_node = fake_context
    try:
        state = {
            "user_query": "x", "resolved_query": "x",
            "agent_trace": [],
            "permitted_tables": [],
            "glossary_matches": [],
        }
        merged = _parallel_schema_and_context(state)
        assert merged["relevant_tables"] == ["case"]
        assert merged["schema_context"] == "M"
        assert merged["platform_context"] == "P"
        # Each agent got a distinct dict reference (deep-copy).
        assert len(seen_ids) == 2
        assert seen_ids[0] != seen_ids[1], "agents must get separate state copies"
        # Neither agent's dict id is the original state's id.
        assert id(state) not in seen_ids, "original state must not be passed by reference"
    finally:
        orch.schema_mapper_node = orig_mapper
        orch.platform_context_node = orig_context
```

- [ ] **Step 5.1 done.**

### Step 5.2: Run the test to verify it fails

```
py -3.11 -m pytest tests/test_platform_context_agent.py::test_parallel_agents_get_isolated_state_copies -v
```

Expected: FAIL — current code passes the same `state` dict to both submits, so the two `id(state)` values are equal.

- [ ] **Step 5.2 done.**

### Step 5.3: Edit `core/orchestrator.py`

Find this block at `core/orchestrator.py:186-209`:

```python
def _parallel_schema_and_context(state: GraphState) -> GraphState:
    """Run schema_mapper and platform_context concurrently since they're independent."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_mapper = pool.submit(schema_mapper_node, state)
        fut_context = pool.submit(platform_context_node, state)

        mapper_result = fut_mapper.result()
        context_result = fut_context.result()

    merged = {**state}
    merged["relevant_tables"] = mapper_result.get("relevant_tables", [])
    merged["schema_context"] = mapper_result.get("schema_context", "")
    merged["platform_context"] = context_result.get("platform_context", "")

    mapper_trace = mapper_result.get("agent_trace", [])
    context_trace = context_result.get("agent_trace", [])
    base_trace = state.get("agent_trace", [])
    new_mapper_entries = mapper_trace[len(base_trace):]
    new_context_entries = context_trace[len(base_trace):]
    merged["agent_trace"] = base_trace + new_mapper_entries + new_context_entries

    return merged
```

Replace with:

```python
def _parallel_schema_and_context(state: GraphState) -> GraphState:
    """Run schema_mapper and platform_context concurrently.

    ARC-13 fix (2026-05-20): each agent receives a deep-copied state
    dict, so mutations on shared keys cannot race. Results are merged
    into a fresh dict after both futures complete.
    """
    import copy
    from concurrent.futures import ThreadPoolExecutor

    state_for_mapper = copy.deepcopy(state)
    state_for_context = copy.deepcopy(state)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_mapper = pool.submit(schema_mapper_node, state_for_mapper)
        fut_context = pool.submit(platform_context_node, state_for_context)

        mapper_result = fut_mapper.result()
        context_result = fut_context.result()

    merged = {**state}
    merged["relevant_tables"] = mapper_result.get("relevant_tables", [])
    merged["schema_context"] = mapper_result.get("schema_context", "")
    merged["platform_context"] = context_result.get("platform_context", "")

    base_trace = state.get("agent_trace", [])
    new_mapper_entries = mapper_result.get("agent_trace", [])[len(base_trace):]
    new_context_entries = context_result.get("agent_trace", [])[len(base_trace):]
    merged["agent_trace"] = base_trace + new_mapper_entries + new_context_entries

    return merged
```

- [ ] **Step 5.3 done.**

### Step 5.4: Run the test to verify it passes

```
py -3.11 -m pytest tests/test_platform_context_agent.py::test_parallel_agents_get_isolated_state_copies -v
```

Expected: PASS.

- [ ] **Step 5.4 done.**

### Step 5.5: Run full test suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 76 passing.

- [ ] **Step 5.5 done.**

---

## Task 6: Update orchestrator docstring with Node 4 changes

**Files:**
- Modify: `core/orchestrator.py:1-23` (module docstring only)

### Step 6.1: Replace module docstring

Find at top of `core/orchestrator.py`:

```python
"""
LangGraph Orchestrator — V10

Wires 14 derived-path agent nodes + 3 utility nodes (increment_retry,
track_fix_result, audit_trail) + 1 conditional helper (max_retry_error).
schema_mapper + platform_context run concurrently via ThreadPool.
Routing is conditional after context_loader, clarification_agent,
sql_validator, executor, and debugger. Up to MAX_RETRIES=3 retries on
SQL validation or execution failure (debugger → sql_writer cycle).

Reads from query_cache before invoking the pipeline; on cache hit
returns the cached pipeline result without firing any agent.

History:
- V6: query complexity scoring, parallel schema_mapper+platform_context
  via ThreadPool, entity_registry in initial_state, debugger fix-success
  tracking.
- V10: halt route after context_loader (graceful exit on LLM resolver
  failure → audit_trail → END); now_anchor_iso + knowledge_git_sha +
  V10 envelope fields (router_decision, idre_api_response, was_capped)
  populated in initial_state; _normalize_now_anchor accepts
  datetime/NowAnchor-like/str/None.
"""
```

Replace with:

```python
"""
LangGraph Orchestrator — V10 (Node 4 hardened)

Wires 14 derived-path agent nodes + 3 utility nodes (increment_retry,
track_fix_result, audit_trail) + 1 conditional helper (max_retry_error).
schema_mapper + platform_context run concurrently via ThreadPool with
per-agent deep-copied state (ARC-13 fix). Routing is conditional after
context_loader, clarification_agent, sql_validator, executor, and
debugger. Up to MAX_RETRIES=3 retries on SQL validation or execution
failure (debugger → sql_writer cycle).

Reads from query_cache before invoking the pipeline; on cache hit
returns the cached pipeline result without firing any agent.

History:
- V6: query complexity scoring, parallel schema_mapper+platform_context
  via ThreadPool, entity_registry in initial_state, debugger fix-success
  tracking.
- V10 (May 17): halt route after context_loader; now_anchor_iso +
  knowledge_git_sha + V10 envelope fields populated in initial_state.
- V10 Node 4 (May 20): _parallel_schema_and_context deep-copies state
  per agent (ARC-13 fix) — both branches do real work now since
  platform_context_agent was repurposed to surface IDRE cross-cutting
  rules from knowledge/v10/cross_cutting_rules.json +
  knowledge/data/report_reference_cards.json. See
  local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md
"""
```

- [ ] **Step 6.1 done.**

### Step 6.2: Run full test suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 76 passing (no change — docstring edit only).

- [ ] **Step 6.2 done.**

---

## Task 7: Expand `sql_writer.SYSTEM_PROMPT` with 8 rules + display + JOIN skeletons

**Files:**
- Modify: `agents/sql_writer.py:44-63` (SYSTEM_PROMPT only)
- Test: `tests/test_sql_writer.py` (NEW)

### Step 7.1: Write the failing test

Create `tests/test_sql_writer.py`:

```python
"""Tests for agents/sql_writer.py (Option E: SYSTEM_PROMPT + XML injection)."""
import re

import agents.sql_writer as sw


def test_system_prompt_includes_all_eight_cross_cutting_rules():
    """V6-style restoration: the cached SYSTEM_PROMPT must name each
    of the 8 cross-cutting rules so the LLM can spot when to apply
    them even if Layer 2's <rules> block missed surfacing one."""
    sp = sw.SYSTEM_PROMPT
    for token in [
        "Outstanding payments",
        "Due dates",
        "CMS payments",
        "Payouts",
        "Case balance",
        "Recent activity",
        "Arbitrator",
        "Daily funds",
    ]:
        assert token in sp, f"SYSTEM_PROMPT missing reference to: {token}"


def test_system_prompt_includes_display_rules():
    sp = sw.SYSTEM_PROMPT
    assert "shortId" in sp, "shortId display rule must be in SYSTEM_PROMPT"
    assert "dispute_number" in sp, "dispute_number alias rule must be named"
    assert "dispute_line_items" in sp and "ACTIVE" in sp, (
        "soft-delete rule for dispute_line_items must be in SYSTEM_PROMPT"
    )


def test_system_prompt_includes_join_skeletons():
    sp = sw.SYSTEM_PROMPT
    assert "case_payment_allocation" in sp, "payment JOIN skeleton expected"
    assert "nonInitiatingPartyOrganizationId" in sp, "NIP JOIN skeleton expected"
    assert "initiatingPartyOrganizationId" in sp, "IP JOIN skeleton expected"
    assert "assignedToId" in sp, "user/arbitrator JOIN skeleton expected"


def test_system_prompt_keeps_mandatory_verification():
    """The MANDATORY PROTOCOL must keep verify_sql_executes."""
    assert "verify_sql_executes" in sw.SYSTEM_PROMPT


def test_system_prompt_keeps_hard_rules():
    sp = sw.SYSTEM_PROMPT
    assert re.search(r"SELECT-only", sp, re.IGNORECASE), "SELECT-only HARD RULE missing"
    assert re.search(r"backtick.*case", sp, re.IGNORECASE) or "`case`" in sp, (
        "Backtick-case HARD RULE missing"
    )


def test_system_prompt_length_within_budget():
    """Target ~70 lines; cap at 120 for token-budget hygiene."""
    line_count = len(sw.SYSTEM_PROMPT.splitlines())
    assert 50 <= line_count <= 120, f"SYSTEM_PROMPT length {line_count} outside [50, 120]"
```

- [ ] **Step 7.1 done.**

### Step 7.2: Run to verify fail

```
py -3.11 -m pytest tests/test_sql_writer.py -v
```

Expected: all 6 tests FAIL on the current ~20-line SYSTEM_PROMPT.

- [ ] **Step 7.2 done.**

### Step 7.3: Replace `SYSTEM_PROMPT` in `agents/sql_writer.py`

Find at `agents/sql_writer.py:44-63`:

```python
SYSTEM_PROMPT = """You are a MySQL expert writing SELECT queries for the IDRE healthcare dispute resolution platform.

HARD RULES
- SELECT-only. No INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE.
- Always backtick `case` (MySQL reserved word).
- Do NOT add LIMIT unless the user asks for a top-N.

MANDATORY PROTOCOL
1. If the user's intent matches a known IDRE report, call `get_idre_business_logic` first and use its `sql_equivalent` as your starting point.
2. Use `get_table_schema` to confirm column names before writing SQL.
3. Use `get_enum_values` for any status/type column you reference.
4. Use `find_filter_pattern` for date phrases ("today", "month-to-date", "last 7 days").
5. Before declaring SQL final, call `verify_sql_executes`. If it returns an error, fix and re-verify. Max 3 verification rounds.

OUTPUT
<final SQL>

ASSUMPTIONS:
- <one line per assumption>
"""
```

Replace with:

```python
SYSTEM_PROMPT = """You are a MySQL expert writing SELECT queries for the IDRE healthcare dispute resolution platform.

HARD RULES
- SELECT-only. No INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE/EXEC/CALL.
- Always backtick `case` (MySQL reserved word). Backtick other reserved words too.
- Do NOT add LIMIT unless the user asks for a top-N.
- Use ONLY tables and columns listed in the <schema> block.

CROSS-CUTTING RULES (these apply globally; <rules> block surfaces the active ones with concrete snippets)
- R1 Outstanding payments: 5 statuses (PENDING_PAYMENTS, PENDING_SECOND_PAYMENT, PENDING_ADMINISTRATIVE_CLOSURE, INELIGIBLE, INELIGIBLE_PENDING_ADMIN_FEE) + NOT EXISTS subquery for "paid" check; party-specific (IP vs NIP).
- R2 Due dates: OR across 4 columns (due_date, due_date_until_decision, eligibilityDueDate, paymentDueDate). Use COALESCE(due_date, eligibilityDueDate, paymentDueDate, due_date_until_decision) for primary date.
- R3 CMS payments: payment.type = 'CASE_PAYMENT'. NEVER use 'CMS_INVOICE_PAYMENT' or 'CMS_ADMIN_FEE_TRANSFER' as filters for "CMS payment" questions.
- R4 Payouts to entities: match on LOWER(JSON_UNQUOTE(JSON_EXTRACT(p.bankingSnapshot, '$.accountHolderName'))) OR LOWER(p.recipientName). Always filter direction='OUTGOING' AND status='COMPLETED'.
- R5 Case balance: balance = SUM(allocated INCOMING APPROVED/COMPLETED) - SUM(refunds from case_refunds COMPLETED). Use case_refunds table for refunds, NOT case_payment_allocation. Do NOT subtract OUTGOING from INCOMING.
- R6 Recent activity: apply a 7-day filter when prompt says "recent/today/this week/latest". Use the :now placeholder; executor substitutes the temporal anchor.
- R7 Arbitrator/team queries: use case.assignedToId (NOT closed_by_user_id). Filter u.role IN ('arbitrator','arbitrator-contractor','admin-support','eligibility-specialist'). Use LEFT JOIN to include 0-case users.
- R8 Daily funds / net cash: SUM(payment.amount) GROUP BY direction, filtered to status IN ('APPROVED','COMPLETED'). NOT "count of new cases today".

DISPLAY RULES
- Always SELECT `case`.shortId AS dispute_number (NEVER expose `case`.id). The UI shows "DISP-<shortId>".
- When user searches by "DISP-XXXXXXX", filter WHERE `case`.shortId = 'XXXXXXX' (strip the DISP- prefix).
- For listings, ALWAYS include: `case`.shortId AS dispute_number, `case`.status, `case`.createdAt.
- Always filter dispute_line_items WHERE status = 'ACTIVE' (soft-delete; 'REMOVED' rows must not appear).
- Use human-readable column aliases (AS dispute_number, AS org_name, AS total_amount).
- case_refunds.refundAmountCents is in CENTS — divide by 100 for dollar display.

JOIN SKELETONS
- case ↔ user (arbitrator/assignee): JOIN `user` u ON `case`.assignedToId = u.id
- case ↔ payment (with allocation): JOIN case_payment_allocation cpa ON cpa.caseId = `case`.id; JOIN payment p ON p.id = cpa.paymentId
- case ↔ organization (NIP side): JOIN organization nip_org ON nip_org.id = `case`.nonInitiatingPartyOrganizationId
- case ↔ organization (IP side): JOIN organization ip_org ON ip_org.id = `case`.initiatingPartyOrganizationId
- case ↔ organization (owner): JOIN organization own_org ON own_org.id = `case`.ownedByOrganizationId
- case_party for party contact: JOIN case_party ON `case`.initiatingPartyId = case_party.id (for IP) OR `case`.nonInitiatingPartyId = case_party.id (for NIP). NOTE: case_party.partyType values are 'PROVIDER' or 'HEALTH_PLAN' — NOT 'INITIATING'/'NON_INITIATING'.

MANDATORY PROTOCOL
1. Consult the <schema> block for column names. Use ONLY tables and columns listed there. If you need a table that isn't in <schema>, call get_table_schema(table_name).
2. Consult the <rules> block for IDRE-specific conventions; apply each that fits.
3. If <reference_sql> is present (because the query matches a known report), use it as your starting point.
4. For date phrases ("today", "month-to-date", "last 7 days") prefer the :now placeholder via find_filter_pattern.
5. Before declaring SQL final, call verify_sql_executes(sql). If it returns an error, fix and re-verify. Max 3 verification rounds.

OUTPUT FORMAT
```sql
<final SQL>
```
ASSUMPTIONS:
- <one line per interpretive decision>
"""
```

- [ ] **Step 7.3 done.**

### Step 7.4: Run the new + full suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 82 passing (76 prior + 6 new in test_sql_writer.py).

- [ ] **Step 7.4 done.**

---

## Task 8: Add `_build_user_message()` helper that prepends XML blocks

**Files:**
- Modify: `agents/sql_writer.py` (add helper + edit `_generate_sql_with_tools` + `sql_writer_node` to pass schema/platform/permitted via state)
- Test: `tests/test_sql_writer.py` (add tests)

### Step 8.1: Write the failing tests

Append to `tests/test_sql_writer.py`:

```python
def test_build_user_message_wraps_query_in_xml():
    state = {
        "user_query": "List overdue cases",
        "resolved_query": "List overdue cases",
        "schema_context": "",
        "platform_context": "",
        "glossary_matches": [],
        "permitted_tables": [],
        "user_role": "MA",
    }
    msg = sw._build_user_message(state, error_context="")
    assert "<query>" in msg and "</query>" in msg
    assert "List overdue cases" in msg


def test_build_user_message_includes_schema_block_when_present():
    state = {
        "user_query": "x",
        "resolved_query": "x",
        "schema_context": "Table: case\nColumns: id, status, due_date",
        "platform_context": "",
        "glossary_matches": [],
        "permitted_tables": [],
        "user_role": "MA",
    }
    msg = sw._build_user_message(state, error_context="")
    assert "<schema>" in msg and "</schema>" in msg
    assert "Table: case" in msg


def test_build_user_message_includes_rules_block_when_platform_context_present():
    state = {
        "user_query": "x", "resolved_query": "x",
        "schema_context": "",
        "platform_context": "=== IDRE CROSS-CUTTING RULES ===\n[due_date_handling]\n  Rule: ...",
        "glossary_matches": [], "permitted_tables": [], "user_role": "MA",
    }
    msg = sw._build_user_message(state, error_context="")
    assert "<rules>" in msg and "</rules>" in msg
    assert "due_date_handling" in msg


def test_build_user_message_omits_empty_blocks():
    """If schema_context / platform_context are empty, do NOT emit empty
    <schema></schema> blocks — they waste tokens and confuse the LLM."""
    state = {
        "user_query": "x", "resolved_query": "x",
        "schema_context": "", "platform_context": "",
        "glossary_matches": [], "permitted_tables": [], "user_role": "MA",
    }
    msg = sw._build_user_message(state, error_context="")
    assert "<schema>" not in msg, "empty schema_context must not emit a <schema> block"
    assert "<rules>" not in msg, "empty platform_context must not emit a <rules> block"


def test_build_user_message_includes_role_and_permitted_tables():
    state = {
        "user_query": "x", "resolved_query": "x",
        "schema_context": "", "platform_context": "",
        "glossary_matches": [], "permitted_tables": ["case", "payment"],
        "user_role": "PA",
    }
    msg = sw._build_user_message(state, error_context="")
    assert "<role>" in msg and "</role>" in msg
    assert "PA" in msg
    assert "case" in msg and "payment" in msg


def test_build_user_message_appends_error_context_when_retry():
    state = {
        "user_query": "x", "resolved_query": "x",
        "schema_context": "", "platform_context": "",
        "glossary_matches": [], "permitted_tables": [], "user_role": "MA",
    }
    msg = sw._build_user_message(state, error_context="Column 'foo' not found")
    assert "Previous attempt failed" in msg or "Column 'foo'" in msg


def test_sql_writer_node_passes_xml_message_to_gemini(monkeypatch):
    """Integration: sql_writer_node must hand the LLM a user message that
    contains <schema> + <rules> when state has them populated."""
    captured = {}

    class _FakeResp:
        candidates = []
        usage_metadata = None

    class _FakeChat:
        def send_message(self, message):
            captured["message"] = message
            return _FakeResp()

    class _FakeModel:
        def __init__(self, *a, **kw):
            captured["system_instruction"] = kw.get("system_instruction", "")

        def start_chat(self):
            return _FakeChat()

    import google.generativeai as genai
    monkeypatch.setattr(genai, "GenerativeModel", _FakeModel)
    monkeypatch.setattr(genai, "configure", lambda **kw: None)

    # Skip the EXPLAIN call by stubbing _check_explain_plan
    monkeypatch.setattr(sw, "_check_explain_plan", lambda sql: {"total_rows": 0, "full_scan_tables": [], "warning": False})

    state = {
        "user_query": "List overdue cases by arbitrator",
        "resolved_query": "List overdue cases by arbitrator",
        "schema_context": "Table: case\nColumns: id, status, due_date, assignedToId",
        "platform_context": "=== IDRE CROSS-CUTTING RULES ===\n[due_date_handling]\n  Rule: OR 4 cols",
        "glossary_matches": [],
        "permitted_tables": ["case", "user"],
        "user_role": "MA",
        "agent_trace": [],
        "retry_count": 0,
        "token_usage": {},
        "retry_context": "",
        "execution_error": None,
    }
    sw.sql_writer_node(state)
    msg = captured.get("message", "")
    assert "<query>" in msg and "List overdue cases by arbitrator" in msg
    assert "<schema>" in msg and "Table: case" in msg
    assert "<rules>" in msg and "due_date_handling" in msg
    assert "<role>" in msg and "MA" in msg
```

- [ ] **Step 8.1 done.**

### Step 8.2: Run the tests to verify they fail

```
py -3.11 -m pytest tests/test_sql_writer.py -v
```

Expected: 7 new tests FAIL (`_build_user_message` doesn't exist).

- [ ] **Step 8.2 done.**

### Step 8.3: Add `_build_user_message` helper + wire into `sql_writer_node`

In `agents/sql_writer.py`, add this helper **after the `_parse_llm_response` function** (around line 136):

```python
def _build_user_message(state: dict, error_context: str = "") -> str:
    """Compose the per-query user message with XML-wrapped context blocks.

    Layer 2 of Option E. Blocks emitted only when their state field is
    non-empty so we don't waste tokens on empty <schema></schema> tags.
    Layer 1 (SYSTEM_PROMPT, cached) carries the always-on rules.
    """
    query = state.get("resolved_query") or state.get("user_query", "")
    schema_context = (state.get("schema_context") or "").strip()
    platform_context = (state.get("platform_context") or "").strip()
    permitted = state.get("permitted_tables") or []
    role = state.get("user_role") or ""

    parts: list[str] = [f"<query>\n{query}\n</query>"]

    if schema_context:
        parts.append(f"<schema>\n{schema_context}\n</schema>")

    if platform_context:
        parts.append(f"<rules>\n{platform_context}\n</rules>")

    if role or permitted:
        permitted_str = (
            f"permitted_tables ({len(permitted)}): {', '.join(permitted)}"
            if permitted else "permitted_tables: (no role restriction)"
        )
        parts.append(f"<role>\nRole {role} — {permitted_str}\n</role>")

    if error_context:
        parts.append(f"<previous_attempt_failed>\n{error_context[:600]}\n</previous_attempt_failed>")

    return "\n\n".join(parts)
```

Then modify `_generate_sql_with_tools` at `agents/sql_writer.py:164-186`. Change the signature and the construction of `user_message`:

Find:
```python
def _generate_sql_with_tools(
    query: str, error_context: str = "", max_tool_rounds: int = 5
) -> tuple[str, list[str], dict, list[dict]]:
    """Generate SQL using Gemini function calling with MCP tools.

    The LLM calls tools to gather information, then generates SQL.
    Returns (sql, assumptions, token_usage, tool_calls_log).
    """
    settings = get_settings()
    genai.configure(api_key=settings.gemini_api_key)

    model = genai.GenerativeModel(
        model_name="gemini-2.5-pro",
        system_instruction=SYSTEM_PROMPT,
        tools=_build_gemini_tools(),
    )

    user_message = query
    if error_context:
        user_message += f"\n\n[Previous attempt failed: {error_context}]"

    chat = model.start_chat()
    response = chat.send_message(user_message)
```

Replace with:
```python
def _generate_sql_with_tools(
    state: dict, error_context: str = "", max_tool_rounds: int = 5
) -> tuple[str, list[str], dict, list[dict]]:
    """Generate SQL using Gemini function calling with MCP tools.

    The user message is built via `_build_user_message(state, error_context)`
    which prepends <query>/<schema>/<rules>/<role> XML blocks (Layer 2).
    The cached SYSTEM_PROMPT carries always-on rules (Layer 1).
    Returns (sql, assumptions, token_usage, tool_calls_log).
    """
    settings = get_settings()
    genai.configure(api_key=settings.gemini_api_key)

    model = genai.GenerativeModel(
        model_name="gemini-2.5-pro",
        system_instruction=SYSTEM_PROMPT,
        tools=_build_gemini_tools(),
    )

    user_message = _build_user_message(state, error_context=error_context)

    chat = model.start_chat()
    response = chat.send_message(user_message)
```

Then modify `sql_writer_node` at `agents/sql_writer.py:302-310`. Find:

```python
@trace_agent("v10.agent.sql_writer")
def sql_writer_node(state: GraphState) -> GraphState:
    query = state.get("resolved_query") or state["user_query"]
    error_context = state.get("retry_context", "") or state.get("execution_error", "") or ""
    retry_count = state.get("retry_count", 0)

    # V10: metric_cards/sql_templates fast paths removed — always use LLM + tools
    sql, assumptions, tok, tool_calls = _generate_sql_with_tools(query, error_context)
```

Replace with:

```python
@trace_agent("v10.agent.sql_writer")
def sql_writer_node(state: GraphState) -> GraphState:
    error_context = state.get("retry_context", "") or state.get("execution_error", "") or ""
    retry_count = state.get("retry_count", 0)

    # Option E Layer 2: build XML-wrapped user message from state.
    sql, assumptions, tok, tool_calls = _generate_sql_with_tools(state, error_context)
```

- [ ] **Step 8.3 done.**

### Step 8.4: Run the new + full suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 89 passing (82 prior + 7 new in test_sql_writer.py for `_build_user_message` + `sql_writer_node` integration).

If `test_sql_writer_node_passes_xml_message_to_gemini` fails on `_FakeResp.candidates`, the empty `candidates = []` list causes `_parse_llm_response` to receive `""`. That's fine — the test only asserts on `captured["message"]`, which is what we want.

- [ ] **Step 8.4 done.**

---

## Task 9: Update `sql_writer.py` module docstring

**Files:**
- Modify: `agents/sql_writer.py:1-32` (module docstring only)

### Step 9.1: Replace module docstring

Find at top of `agents/sql_writer.py`:

```python
"""
SQL Writer Agent — V10

Gemini 2.5 Pro with function-calling. Calls 8 in-process tools to
gather context, then generates the final SELECT. Max 5 tool-call
rounds per request. Output parsed for ```sql``` fences first, then
an ASSUMPTIONS block. Runs EXPLAIN against the read replica after
generation to flag full-table scans.

The 8 tools (defined in tools/idre_tools.py):
- get_idre_business_logic — Prisma + JS post-processing + SQL
  equivalent for known IDRE reports
- get_report_reference — alias for get_idre_business_logic (compat)
- get_table_schema — column types from knowledge/v10/schema_catalog.json
- get_enum_values — from knowledge/v10/enum_catalog.json
- lookup_business_term — config/business_glossary.json
- list_available_reports — report catalog
- find_filter_pattern — NL date phrase → SQL fragment with `:now`
- verify_sql_executes — EXPLAIN + LIMIT 5 dry-run on read replica

History:
- V6: knowledge injection via metric_cards / sql_templates /
  successful_queries (fast paths that competed with the LLM).
- V8: replaced RAG with Gemini function-calling; 6 tools
  (no embedding model, no ChromaDB, no vector search).
- V10: 8 tools (added find_filter_pattern, verify_sql_executes,
  get_idre_business_logic); dropped get_pricing_info (folded into
  lookup_business_term); dropped metric_cards/sql_templates/
  successful_queries paths; system prompt cut from ~65 lines to
  ~20 lines (mandatory protocol only); model upgraded to gemini-2.5-pro;
  ASSUMPTIONS-before-SQL and fenced-code-block parsing.
"""
```

Replace with:

```python
"""
SQL Writer Agent — V10 (Node 4: Option E Hybrid)

Three-layer context delivery (per
local/docs/superpowers/reports/2026-05-20-node4-architecture-decision.md):

  L1 — CAG: SYSTEM_PROMPT (cached) carries always-on knowledge:
    HARD RULES, 8 CROSS-CUTTING RULES (named by ID), DISPLAY RULES,
    JOIN SKELETONS, MANDATORY PROTOCOL, OUTPUT FORMAT.

  L2 — Structured per-query retrieval: _build_user_message(state)
    prepends XML-wrapped blocks to the user message:
      <query>          user_query / resolved_query
      <schema>         state['schema_context'] (from schema_mapper +
                       schema_verifier, RBAC-filtered)
      <rules>          state['platform_context'] (from repurposed
                       platform_context_agent — matched cross-cutting
                       rules + report cards)
      <role>           user_role + permitted_tables
      <previous_attempt_failed>  on retry only

  L3 — Tools (MCP): mandatory verify_sql_executes EXPLAIN gate;
    drill-down tools (get_table_schema, get_enum_values,
    lookup_business_term, find_filter_pattern, get_idre_business_logic,
    list_available_reports) called only when L2 doesn't cover.

History:
  - V6: knowledge injection via metric_cards / sql_templates /
    successful_queries + ~100-line SYSTEM_PROMPT with {schema_context} +
    {platform_context} placeholders.
  - V8: replaced RAG with Gemini function-calling; 6 tools; dropped
    the {schema_context} + {platform_context} placeholders. SYSTEM_PROMPT
    cut to ~64 lines.
  - V10 (May 17): 8 tools; SYSTEM_PROMPT cut further to ~20 lines.
    Schema_mapper still built state['schema_context'] but nothing
    downstream read it.
  - V10 Node 4 (May 20): re-wired the seam. SYSTEM_PROMPT expanded
    to ~70 lines (8 rules + display + JOIN). Added _build_user_message
    to emit XML blocks from state. Tools kept as verification + drill-down.
"""
```

- [ ] **Step 9.1 done.**

### Step 9.2: Run full test suite

```
py -3.11 -m pytest tests/ -v
```

Expected: 89 passing (no change — docstring edit only).

- [ ] **Step 9.2 done.**

---

## Task 10: Update `data/README.md` with dual-path note + Node 3 stale-line fixes

**Files:**
- Modify: `data/README.md`

### Step 10.1: Replace the file content

Read the current `data/README.md`. It has two outdated rows (added before Node 3 dropped those writes) and is missing the dual-schema_catalog note. Replace with:

```markdown
# data/

Runtime state files. All are gitignored — see `.gitignore` at the repo root.

## Active in V10

| File | Written by | Purpose |
|---|---|---|
| `audit_log.jsonl` | `utils/audit_writer.py` | One JSON-line per query: prompt, resolved query, role, SQL, status, latency, tokens. Async, append-only. Consumed by `utils/audit_analytics.py` for the developer sidebar panel. |
| `feedback_log.jsonl` | `utils/feedback_store.py` | One JSON-line per feedback submission (correct / incorrect / retry). Async, append-only. Consumed by `utils/feedback_analytics.py`. |
| `saved_queries.json` | `utils/query_store.py` | Cross-session "save this as X" → "run X" feature. Keyed by lowercase name. |
| `error_knowledge_base.json` | `agents/debugger_agent.py` | Per-error_type history of fixes + success flags. Capped at 20 entries per error_type. Read by future debugger calls on the same error_type. |
| `query_frequency.json` | `agents/executor.py` | SQL-hash → call count. Triggers materialization after 3+ calls on the same query (size >100 rows). |
| `anomaly_window.json` | `utils/audit_writer.py` | Sliding window for anomaly detection (failure spikes per hour, repeated-query loops, clarification loops). |
| `schema_snapshot.json` | `agents/schema_verifier.py` | Per-table column lists from the last successful `SHOW COLUMNS` call. Used for schema-drift detection. |
| `materialized_results/` | `agents/executor.py` | Cached query results (TTL 1h) for SQL hashes that have been seen ≥3 times. JSON files keyed by hash. |

## Removed in Node 3 (clarification + ambiguity deepdive)

| File | Status |
|---|---|
| `clarification_history.json` | Writes removed. The `_find_auto_answer` / `_save_clarification_answer` feature was structurally broken since V6 (entries written with empty `user_answer`); removed in Node 3 per V10 spec §8.7 #4. |
| `ambiguity_calibration.jsonl` | Writes removed. The append-only score log had no consumer at runtime — unbounded growth removed in Node 3. |

## Inactive / legacy

| File / Dir | Status | Notes |
|---|---|---|
| `chroma_db/` | **Inert leftover from V7 RAG.** | V10 spec §3 retired ChromaDB. No V10 code references it. The directory + sqlite file remain on disk because deletion is irreversible and harmless to leave. Will be removed in a future cleanup pass. Excluded from git via `.gitignore`. |
| `table_cooccurrence.json` | **Never existed on disk in any version.** | V6 introduced `_load_cooccurrence` / `save_cooccurrence` / `_boost_cooccurring` in `agents/schema_mapper.py` but `save_cooccurrence` had no caller — the file was never written. All 4 functions + the `COOCCURRENCE_PATH` constant were removed in Node 4. |

## Schema catalog dual-path (carried forward to Node 5)

The repo has TWO `schema_catalog.json` files:

| Path | Shape | Source | Consumers |
|---|---|---|---|
| `schema_catalog.json` (repo root, 308 KB) | `{database, host, table_count, tables: {<name>: {columns, foreign_keys, sample_values, ...}}}` | `analyze_db.py` — runs `SHOW COLUMNS`/`SHOW INDEX`/`information_schema` against MySQL staging | `agents/schema_mapper.py`, `agents/sql_validator.py`, `utils/join_graph.py` (anything that needs FKs or sample values) |
| `knowledge/v10/schema_catalog.json` (218 KB) | `{idre_git_sha, models: [{model, table_name, columns: [{name, type, optional, is_list, attributes}]}], enums_inline, model_count, enum_count}` | `local/scripts/build_knowledge/` pipeline — parses IDRE Prisma schema and route handlers | `tools/idre_tools.py:get_table_schema` (LLM-side tool) |

Both files coexist intentionally for now:
- Root file has the FK graph + sample values needed by pre-LLM agents.
- v10 file has the freshest Prisma model list (53 models) + Prisma attributes needed by the LLM tool calls.
- Unification is deferred to Node 5 (schema_verifier scope) — it would require either re-running `analyze_db.py` to refresh the root file or extending the v10 file with FKs + samples.

## Adding new state files

- Append the gitignore entry first.
- If the file is consumed at runtime (vs append-only telemetry), document the schema in the writing module's docstring.
- If the file accumulates without bound, set a cap or rotation policy.
```

- [ ] **Step 10.1 done.**

### Step 10.2: Run full test suite (sanity)

```
py -3.11 -m pytest tests/ -v
```

Expected: 89 passing (docs edit; no test impact).

- [ ] **Step 10.2 done.**

---

## Task 11: Final integration sanity + 89-test green sweep

**Files:** none.

### Step 11.1: Run the full suite one more time

```
py -3.11 -m pytest tests/ -v 2>&1 | tail -30
```

Expected: `89 passed in <Ns>` at the bottom. Counts:
- 65 prior (Tasks 1-3 baseline before Node 4)
- 2 Task 1 (schema_mapper dead-code regression)
- 1 Task 2 (cross_cutting_rules.json structural)
- 6 Task 3 (platform_context_agent behavioral)
- 1 Task 4 (knowledge_base.py deletion regression)
- 1 Task 5 (ThreadPool deep-copy)
- 6 Task 7 (sql_writer SYSTEM_PROMPT)
- 7 Task 8 (sql_writer _build_user_message + integration)

Total: 65 + 24 = **89 tests, all passing.**

- [ ] **Step 11.1 done.**

### Step 11.2: Diff inventory for the user's review

Run from `v10_reports_bot/`:

```
git status -s
git diff --stat
```

Expected modified files:
- `agents/schema_mapper.py` (-67 lines: dead code removed)
- `agents/platform_context_agent.py` (~+150 / -100: body rewrite)
- `agents/sql_writer.py` (~+90 / -10: SYSTEM_PROMPT expanded; helper added; signature change)
- `core/orchestrator.py` (~+10: deep-copy + docstring)
- `data/README.md` (~+30: dual-path + Node 3 stale-line fixes)

Expected new files:
- `knowledge/v10/cross_cutting_rules.json` (~9 KB)
- `tests/test_schema_mapper.py`
- `tests/test_platform_context_agent.py`
- `tests/test_sql_writer.py`

Expected deleted files:
- `knowledge/knowledge_base.py`

Confirm via `git status` before handing back to user.

- [ ] **Step 11.2 done.**

---

## Self-review checklist

1. **Spec coverage** — every Phase 1-4 commitment in the architecture decision doc is covered:
   - Phase 1 step 1 (XML blocks in user message) → Task 8
   - Phase 1 step 2 (SYSTEM_PROMPT expansion with 8 rules) → Task 7
   - Phase 1 step 3 (tools kept) → no-op (already kept; SYSTEM_PROMPT keeps verify_sql_executes mandatory)
   - Phase 2 step 1 (read report_reference_cards.json) → Task 3
   - Phase 2 step 2 (keyword matcher) → Task 3
   - Phase 2 step 3 (cross_cutting_rules.json) → Task 2
   - Phase 2 step 4 (delete knowledge_base.py) → Task 4
   - Phase 3 step 1 (drop cooccurrence + RRF) → Task 1
   - Phase 3 step 2 (keep TABLE_DESCRIPTIONS) → no-op (preserved)
   - Phase 3 step 3 (document dual-path) → Task 10
   - Phase 3 step 4 (fix ARC-13 race) → Task 5
   - Phase 3 docstrings → Tasks 1, 6, 9
   - Phase 4 (validation) → defers to a separate session after diffs are committed (see Task 11 note)

2. **Placeholder scan** — no TBD / TODO / "implement later" / "similar to" / "etc." in any task body. Every code block is complete and runnable.

3. **Type consistency** — `_build_user_message(state, error_context="")` signature consistent across Task 8 step 3 (helper definition) and Task 8 step 1 (test calls). `_generate_sql_with_tools(state, error_context, max_tool_rounds=5)` signature changed once (Task 8 step 3) and the single caller (`sql_writer_node`) updated in the same edit.

4. **Test count math** — 65 baseline → +24 new = 89. Verified above per-task.

## Phase 4 validation (deferred to a follow-up session, not in this plan)

Reason: the V10 harness sits at `local/testing/v10_harness/`. Running the derived prompts requires (a) the local IDRE platform running, (b) staging RDS reachable, (c) docker MySQL up. These are env-setup steps that the user already coordinates manually (per project_idre memory). After the diffs land here are reviewed and committed, Phase 4 = "run v10_harness against derived prompts with the new agent wiring; compare against prior known-failure categories from `test_suite_200.json`'s 8 categories." Track this as a follow-up — DO NOT block this plan's completion on it.

---

End of implementation plan.
