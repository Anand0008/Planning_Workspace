# Node 5 — Schema Verifier Dead-Code Cleanup + Roadmap (Design E, Refresh Skipped)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove two Node-4-vintage dead-code items from `agents/schema_verifier.py` (`suggest_column` orphan + `_load_column_usage` no-op) and document Design A as the future schema_catalog unification path. **Schema-catalog refresh deliberately deferred per user direction** (will run `analyze_db.py` separately or in a future session).

**Architecture:** Per `local/docs/superpowers/reports/2026-05-20-node5-architecture-decision.md` — Design E (D now, A later) with the "D now" reduced to dead-code cleanup only.

**Tech Stack:** Python 3.11, pytest. No new dependencies. Same shell/test conventions as Node 4.

**Working dir:** `<HOME>/Downloads/v10_reports_bot/`. Run tests with `py -3.11 -m pytest tests/`. Baseline: 89/89 from Node 4.

**Commit policy:** User reviews diffs before committing — do NOT run `git commit`. Apply changes, run tests, leave working tree dirty.

**Reference docs:**
- Decision: `local/docs/superpowers/reports/2026-05-20-node5-architecture-decision.md`
- History: `local/docs/superpowers/reports/2026-05-20-node5-history-summary.md`

---

## File Structure

**Files to MODIFY:**
- `agents/schema_verifier.py` — remove `_levenshtein`, `suggest_column`, `_load_column_usage`, `_COLUMN_USAGE_PATH` constant, the `column_usage = _load_column_usage()` call in `build_verified_schema`, the "frequently used" annotation block. Update module docstring with Node 5 history.
- `data/README.md` — add Design A roadmap note to the Schema catalog dual-path section.

**Files to CREATE:**
- (none — extending existing test file)

**Files to APPEND tests to:**
- A new `tests/test_schema_verifier.py` file — no such file exists today (verified). Will hold 3 regression tests.

---

## Task 1: Remove dead code from schema_verifier.py + regression tests

**Files:**
- Create: `tests/test_schema_verifier.py`
- Modify: `agents/schema_verifier.py`

### Step 1.1: Write the failing regression tests

Create `tests/test_schema_verifier.py` with this exact content:

```python
"""Tests for agents/schema_verifier.py."""
import inspect
import os

import agents.schema_verifier as sv


def test_dead_node4_vintage_helpers_removed():
    """`suggest_column` + `_levenshtein` orphaned since Node 2/3 cleanup
    removed the `_COMMONLY_HALLUCINATED` SUGGESTION path. `_load_column_usage`
    is a permanent no-op (input file never written in any version).
    Removed in Node 5 per:
    local/docs/superpowers/reports/2026-05-20-node5-architecture-decision.md
    """
    assert not hasattr(sv, "suggest_column"), "suggest_column orphaned since Node 2/3 — must be removed"
    assert not hasattr(sv, "_levenshtein"), "_levenshtein only used by suggest_column — must be removed"
    assert not hasattr(sv, "_load_column_usage"), "_load_column_usage reads a file never written — must be removed"
    assert not hasattr(sv, "_COLUMN_USAGE_PATH"), "_COLUMN_USAGE_PATH no consumer after _load_column_usage removed"


def test_no_frequently_used_annotation():
    """The 'frequently used (Nx)' column annotation depended on
    _load_column_usage; removing it leaves the line dead in build_verified_schema.
    """
    source = inspect.getsource(sv)
    assert "frequently used" not in source, "frequently-used annotation must be removed"
    assert "column_usage" not in source.lower(), "no column_usage references should remain"


def test_existing_capabilities_preserved():
    """Sanity: live SHOW COLUMNS, SHOW INDEX, schema-diff detection,
    INDEXED annotation must remain — these are still used."""
    assert hasattr(sv, "_fetch_columns")
    assert hasattr(sv, "_fetch_indexes")
    assert hasattr(sv, "_detect_schema_diff")
    assert hasattr(sv, "build_verified_schema")
    assert hasattr(sv, "schema_verifier_node")
    source = inspect.getsource(sv)
    assert "INDEXED" in source, "INDEXED column annotation must remain"
    assert "SCHEMA CHANGES DETECTED" in source, "schema-diff detection must remain"
```

- [ ] **Step 1.1 done.**

### Step 1.2: Run the test to verify it fails

From `<HOME>/Downloads/v10_reports_bot/`:
```
py -3.11 -m pytest tests/test_schema_verifier.py -v
```

Expected: 1 test passes (`test_existing_capabilities_preserved`), 2 fail (`test_dead_node4_vintage_helpers_removed` and `test_no_frequently_used_annotation`).

- [ ] **Step 1.2 done.**

### Step 1.3: Modify `agents/schema_verifier.py` — six edits

Apply the following edits in order.

**Edit 1 — remove `_COLUMN_USAGE_PATH` constant.**

Find (around line 32):
```python
_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
_SCHEMA_SNAPSHOT_PATH = os.path.join(_DATA_DIR, "schema_snapshot.json")
_COLUMN_USAGE_PATH = os.path.join(_DATA_DIR, "column_usage.json")
```

Replace with:
```python
_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
_SCHEMA_SNAPSHOT_PATH = os.path.join(_DATA_DIR, "schema_snapshot.json")
```

**Edit 2 — remove `_levenshtein` function (entire definition).**

Find the entire `_levenshtein` function definition (around lines 38-52):
```python
def _levenshtein(s1: str, s2: str) -> int:
    if len(s1) < len(s2):
        return _levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev_row[j + 1] + 1
            deletions = curr_row[j] + 1
            substitutions = prev_row[j] + (c1 != c2)
            curr_row.append(min(insertions, deletions, substitutions))
        prev_row = curr_row
    return prev_row[-1]
```

Delete the entire block (including any blank lines surrounding it that become double-blanks).

**Edit 3 — remove `suggest_column` function (entire definition).**

Find the entire `suggest_column` function definition (around lines 55-68):
```python
def suggest_column(hallucinated: str, table: str) -> str:
    cols = _fetch_columns(table)
    if not cols:
        return ""
    best_match = ""
    best_dist = float("inf")
    for c in cols:
        dist = _levenshtein(hallucinated.lower(), c["name"].lower())
        if dist < best_dist:
            best_dist = dist
            best_match = c["name"]
    if best_dist <= 3:
        return best_match
    return ""
```

Delete the entire block.

**Edit 4 — remove `_load_column_usage` function (entire definition).**

Find the entire `_load_column_usage` function definition (around lines 112-119):
```python
def _load_column_usage() -> dict[str, dict[str, int]]:
    if not os.path.exists(_COLUMN_USAGE_PATH):
        return {}
    try:
        with open(_COLUMN_USAGE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
```

Delete the entire block.

**Edit 5 — remove `column_usage` load + "frequently used" annotation inside `build_verified_schema`.**

Find (around lines 159-160 + 172-174):
```python
    column_usage = _load_column_usage()

    for table in tables:
```

Replace with:
```python
    for table in tables:
```

Then find inside the same function (around lines 169-174):
```python
        indexes = _fetch_indexes(table)
        indexed_cols = {idx["column_name"] for idx in indexes}
        usage = column_usage.get(table, {})

        col_lines = []
        for c in cols:
            key_info = f" [{c['key']}]" if c['key'] else ""
            null_info = " NULL" if c['nullable'] else " NOT NULL"
            annotations = []
            if c["name"] in indexed_cols:
                annotations.append("INDEXED")
            use_count = usage.get(c["name"], 0)
            if use_count >= 10:
                annotations.append(f"frequently used ({use_count}x)")
            ann_str = f" ({', '.join(annotations)})" if annotations else ""
            col_lines.append(f"  - {c['name']} ({c['type']}{null_info}{key_info}){ann_str}")
```

Replace with:
```python
        indexes = _fetch_indexes(table)
        indexed_cols = {idx["column_name"] for idx in indexes}

        col_lines = []
        for c in cols:
            key_info = f" [{c['key']}]" if c['key'] else ""
            null_info = " NULL" if c['nullable'] else " NOT NULL"
            annotations = []
            if c["name"] in indexed_cols:
                annotations.append("INDEXED")
            ann_str = f" ({', '.join(annotations)})" if annotations else ""
            col_lines.append(f"  - {c['name']} ({c['type']}{null_info}{key_info}){ann_str}")
```

**Edit 6 — update the module docstring (lines 1-21).**

Find the existing module docstring:
```python
"""
Schema Verifier Agent — V10

After schema_mapper picks the candidate tables, this agent fetches
their live column lists + index info via SHOW COLUMNS / SHOW INDEX
against MySQL (cached per-process). Annotates each column with
INDEXED / frequency-of-use markers so the SQL Writer can prefer
indexed columns in WHERE clauses. Suggests Levenshtein-nearest
column names when needed. Detects schema drift against a cached
snapshot (data/schema_snapshot.json) and surfaces additions/removals
in the trace.

History:
- V6: Levenshtein column suggestions, schema diff detection, index
  awareness, column usage frequency tracking.
- V10: removed the static `_COMMONLY_HALLUCINATED` dict (and its
  dead "WARNING: table does NOT have columns" code path).
  Hallucinated columns are now caught at runtime via the
  `verify_sql_executes` tool — it dry-runs EXPLAIN on the read
  replica and the actual database error gets surfaced to the debugger.
"""
```

Replace with:
```python
"""
Schema Verifier Agent — V10 (post-Node-5)

After schema_mapper picks the candidate tables, this agent fetches
their live column lists + index info via SHOW COLUMNS / SHOW INDEX
against MySQL (cached per-process). Annotates each column with
INDEXED markers so the SQL Writer can prefer indexed columns in
WHERE clauses. Detects schema drift against a cached snapshot
(data/schema_snapshot.json) and surfaces additions/removals in the
trace.

History:
- V5+: introduced. Live SHOW COLUMNS + hand-curated
  `_COMMONLY_HALLUCINATED` dict of bad column names with explicit
  "does NOT have" warnings.
- V6: added Levenshtein column suggestions, schema diff detection,
  index awareness, column usage frequency tracking. The
  column-usage tracking was dead-on-arrival — input file
  `data/column_usage.json` was never written by any version.
- V8: `verify_sql_executes` tool introduced. The LLM now catches
  hallucinated columns reactively via EXPLAIN dry-run; the
  pre-emptive `_COMMONLY_HALLUCINATED` warnings became redundant.
- V10 Node 2/3: removed the `_COMMONLY_HALLUCINATED` dict + its
  warning code path. `suggest_column` (the Levenshtein helper)
  became orphaned at that point — defined but no callers.
- V10 Node 5 (2026-05-20): removed `_levenshtein`, `suggest_column`
  (orphaned since Node 2/3), `_load_column_usage`,
  `_COLUMN_USAGE_PATH`, and the "frequently used" column annotation
  (`data/column_usage.json` was never written by any version). See
  `local/docs/superpowers/reports/2026-05-20-node5-history-summary.md`.
"""
```

- [ ] **Step 1.3 done.**

### Step 1.4: Run the new + existing tests

```
py -3.11 -m pytest tests/ -v 2>&1 | tail -15
```

Expected: 92 passing (89 prior + 3 new in test_schema_verifier.py).

If any prior test fails, the deletion broke a caller. Grep for stragglers:
```
grep -rn "suggest_column\|_levenshtein\|_load_column_usage\|_COLUMN_USAGE_PATH\|column_usage\|frequently used" agents/ core/ utils/ tests/ 2>/dev/null | grep -v "test_schema_verifier.py\|schema_verifier.py:" | head -10
```

- [ ] **Step 1.4 done.**

---

## Task 2: Document Design A roadmap in `data/README.md`

**Files:**
- Modify: `data/README.md`

### Step 2.1: Append Design A roadmap to the Schema catalog dual-path section

Find the section in `data/README.md` that starts with `## Schema catalog dual-path (carried forward to Node 5)` and ends with the paragraph about "Unification is deferred to Node 5 (schema_verifier scope)...".

Replace that final paragraph (which currently says "Unification is deferred to Node 5") with this expanded text:

```markdown
Both files coexist intentionally for now:
- Root file has the FK graph + sample values needed by pre-LLM agents.
- v10 file has the freshest Prisma model list (53 models) + Prisma attributes needed by the LLM tool calls.

### Unification roadmap (Design A, deferred to Phase 5)

Node 5 (2026-05-20) evaluated 5 unification designs (see `local/docs/superpowers/reports/2026-05-20-node5-architecture-decision.md`) and selected **Design E**: dead-code cleanup now + Design A as the future direction.

**Design A — Regenerate root from Prisma + MySQL probe (target for Phase 5):**
- Extend `local/scripts/build_knowledge/03_extract_schema.py` to also parse Prisma `@relation()` text into structured `foreign_keys` records.
- Add a one-time MySQL probe step to populate `sample_values` per column (currently only `analyze_db.py` does this, manually).
- Wire the regenerated root file into `run_all.py` so it refreshes alongside `business_logic.json` and `enum_catalog.json` on every pipeline run.
- After this lands, manual `analyze_db.py` runs can be retired.

**Why this design (vs B / C):**
- Design B (extend v10 file, refactor 5 consumers) touches `utils/join_graph.py`, byte-identical across 8 generations — high cost for stable code.
- Design C (adapter layer) loses FK + sample-values data unless we backfill them, at which point it's just Design B with extra steps.
- Design A keeps both files but unifies their source (one pipeline run produces both shapes).

**Current Phase 5 prerequisites:**
- IDRE Prisma schema must be readable at `local/idre/prisma/schema.prisma` (already the case).
- MySQL staging must be reachable for the sample-values probe (already the case via `db/connector.py`).
- No new dependencies.

**Refresh-without-pipeline:** Until Phase 5 lands, root file can be manually refreshed by running `py -3.11 analyze_db.py` from `v10_reports_bot/`. The current root file dates from Apr 9, 2026 (308 KB, 44 tables); Prisma now has 53 tables, so 9 production tables aren't currently in the BM25 corpus or join graph. Re-running `analyze_db.py` would close that gap.
```

- [ ] **Step 2.1 done.**

### Step 2.2: Run tests (sanity)

```
py -3.11 -m pytest tests/ 2>&1 | tail -5
```

Expected: 92 passing (no change — docs-only edit).

- [ ] **Step 2.2 done.**

---

## Task 3: Final sanity sweep

**Files:** none.

### Step 3.1: Final test pass + diff inventory

```
py -3.11 -m pytest tests/ -v 2>&1 | tail -15
git status -s
git log -1 --oneline
```

Expected:
- 92 passed in <N>s (89 prior + 3 new in test_schema_verifier.py)
- `git status -s` shows modified `agents/schema_verifier.py` and `data/README.md`, plus untracked `tests/test_schema_verifier.py`
- `git log -1 --oneline` still `a561e1f`

### Step 3.2: Stragglers grep

```
cd <HOME>/Downloads/v10_reports_bot
grep -rn "suggest_column\|_levenshtein\|_load_column_usage\|_COLUMN_USAGE_PATH\|column_usage\|frequently used" --include="*.py" agents/ core/ utils/ 2>&1 | grep -v ".pyc" | head -10
```

Acceptable matches:
- `agents/schema_verifier.py` History docstring (mentioning the removed names in the History section is intentional)
- `.claude/settings.local.json` (Bash permission allowlist; not code)

Any other match in `agents/`, `core/`, `utils/` is a problem — flag it.

- [ ] **Step 3.1 done.**
- [ ] **Step 3.2 done.**

---

## Self-review checklist

1. **Spec coverage** — Decision doc §4 says: (1) Re-run analyze_db.py [SKIPPED per user direction], (2) Remove dead code [Task 1], (3) Add regression tests [Task 1], (4) Document Design A roadmap [Task 2]. (1) is skipped per user; (2)+(3)+(4) covered.

2. **Placeholder scan** — every step has actual code/commands. No TBD, TODO, etc.

3. **Type consistency** — no function signatures changed in this plan.

4. **Test count math** — 89 baseline (Node 4 close) → +3 new (test_schema_verifier.py) = 92.

5. **Compared to Node 4 plan size** — much smaller. 3 tasks vs 11. Same TDD pattern as Node 4 Task 1.

End of implementation plan.
