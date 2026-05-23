# V10 Node 6.1 — SQL Writer Parser + MALFORMED_FUNCTION_CALL Applied

**Date:** 2026-05-20
**Scope:** mini-node follow-up to Node 6 — fixed smoke-test S1 (parser misread English `with` as SQL) and smoke-test S2 (`MALFORMED_FUNCTION_CALL` crashed the orchestrator), plus added a `NO_SQL_EMITTED` debugger pattern so retry guidance is specific.
**Outcome:** 3 implementation tasks (D1 + D2 + D3 from the revised plan) applied. **247/247 tests pass** (236 prior + 11 new). Diffs in working tree pending user commit.
**Repos touched:** `v10_reports_bot/` only.
**Audit doc:** `local/docs/superpowers/reports/2026-05-20-node6-1-sql-writer-parser-audit.md`.

---

## What was wrong

### S1 — `_is_sql` substring search produced false positives on plain English

`agents/sql_writer.py:159-160` (before fix):

```python
def _is_sql(s: str) -> bool:
    return bool(re.search(r"\b(SELECT|WITH|INSERT|UPDATE|DELETE)\b", s, re.IGNORECASE))
```

`re.search` scans the entire string for the keyword anywhere; `\bWITH\b` matches plain English `"with"`. Verified live reproductions:

- `"users with roles arbitrator"` → `_is_sql = True` (`with` token, not SQL)
- `"The case status update"` → `_is_sql = True` (`update` token, not SQL)
- `"I will SELECT the most recent"` → `_is_sql = True` (capitalised SELECT in prose)

Smoke prompt 3 (`list arbitrators with most active cases`) → Gemini emitted `"ASSUMPTIONS:\n- Arbitrators are users with roles..."`; the parser saw `_is_sql(after) = True` because of `with roles`, took the if-branch, returned the assumption bullets as SQL. Three retries hit the same false positive.

### S2 — `chat.send_message` raised, nothing caught it

Lines 274 + 334: `chat.send_message(...)` called without exception handling. Gemini's SDK raises `google.generativeai.types.generation_types.StopCandidateException: finish_reason: MALFORMED_FUNCTION_CALL` when its function-call shape is unparseable. Exception propagated through `_generate_sql_with_tools` → `sql_writer_node` → LangGraph → entire orchestrator invocation crashed with no recovery path.

### D3 — Debugger had no specific handling for parser-failure errors

When the parser couldn't extract SQL (S1 or S2 territory), validator emitted `"Empty SQL generated."` → debugger classified as `UNKNOWN` → retry context was `"Unclassified error: Empty SQL generated."` Not actionable; the LLM had no specific guidance.

---

## What was changed

### `agents/sql_writer.py` (+47 net)

**Phase 1 — Tiered parser (D1 / Option D).**

Replaced `_parse_llm_response`'s substring-based `_is_sql` heuristic with a tiered fallback using **prefix-anchored** checks:

- New module-level regexes:
  - `_SQL_PREFIX_RE = re.compile(r"^(?:/\*.*?\*/\s*|--[^\n]*\n\s*)*(SELECT|WITH)\b", re.DOTALL | re.IGNORECASE)` — match content that starts with SELECT/WITH after any leading SQL comments.
  - `_SQL_LINE_RE = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)` — match a line that starts with SELECT/WITH (after leading whitespace).
- New helpers `_starts_with_sql(s)` and `_extract_from_line_anchored(s)`.
- Dropped INSERT/UPDATE/DELETE from the keyword set (sql_writer is SELECT-only by HARD RULES — those keywords would have been rejected anyway).
- `_parse_llm_response` now follows the explicit tier sequence:
  1. **Tier 1 (fenced):** ```` ```sql ... ``` ```` whose content starts with SELECT/WITH wins.
  2. **Tier 2 (prefix-anchored):** ASSUMPTIONS-split halves; whichever half starts with SELECT/WITH wins. After-half gets preference (Gemini's canonical "ASSUMPTIONS first, SQL second" shape).
  3. **Tier 3 (line-anchored):** Neither half starts with SQL — scan each half for a LINE starting with SELECT/WITH; return everything from that line onward.
  4. **Tier 4 (give up):** Return empty SQL. Validator rejects → debugger NO_SQL_EMITTED pattern fires.

**Phase 2 — MALFORMED_FUNCTION_CALL catch (D2 / Option F).**

- Added `from google.generativeai.types.generation_types import StopCandidateException`.
- Wrapped both `chat.send_message(...)` calls in `try / except (StopCandidateException, Exception) as exc`.
- On catch: append `{"tool": "_gemini_error_marker", "stage": ..., "error": ..., "result_length": 0}` to `tool_calls_log`, return `("", [], total_tokens, tool_calls_log)` from the initial send path or break out of the tool-call loop on the in-loop send path.
- Pipeline never crashes — validator rejects empty SQL with `"Empty SQL generated."`, debugger classifies as `NO_SQL_EMITTED`, normal retry plumbing runs.

### `agents/debugger_agent.py` (+18 net)

**Phase 3 — NO_SQL_EMITTED pattern (D3 / Option H).**

- Added a new entry to `_PATTERNS`:
  ```python
  (re.compile(r"Empty SQL generated", re.IGNORECASE),
   "NO_SQL_EMITTED",
   "Your previous response did not contain a SQL statement. Wrap your final SQL in
    ```sql ... ``` code fences. The SELECT statement must appear explicitly in your
    output — do not respond with only assumptions or commentary. If your previous
    attempt used a tool that caused an error, you may skip the tool this round and
    produce the SQL directly.")
  ```
- Added `"NO_SQL_EMITTED": "rewrite"` to `_RETRY_STRATEGIES`.
- Module docstring updated: "13 regex patterns" → "14 regex patterns" + new V10 Node 6.1 history bullet.

### `tests/test_sql_writer.py` (+~190 LOC, +10 tests)

8 parser tests:
- 3 false-positive regression tests (the smoke-S1 shapes — `with`, `update`, `SELECT in prose` — all return empty).
- 5 happy paths (fenced SQL, prefix SELECT, prefix WITH/CTE, line-anchored SELECT after prose, give-up for non-SQL prose).

2 exception-recovery tests with monkeypatched Gemini:
- Initial `chat.send_message` raises → returns empty SQL + `_gemini_error_marker` in log.
- In-loop `chat.send_message` raises (after a valid first-turn tool call) → returns empty SQL + marker logged.

### `tests/test_debugger.py` (+~15 LOC, +1 test, 1 pin updated)

- New: `test_classify_no_sql_emitted_uses_rewrite_strategy_and_specific_instruction` — confirms the pattern matches `"Empty SQL generated."` → `error_type="NO_SQL_EMITTED"`, `strategy="rewrite"`, instruction names code fences + the don't-respond-with-only-assumptions guidance.
- Updated: `_PATTERNS` length pin from 13 → 14.

---

## What is now correct

1. **The parser no longer mistakes English `with`, `update`, or capitalised `SELECT` in prose for SQL.** Smoke prompt 3's failure mode is closed.
2. **`MALFORMED_FUNCTION_CALL` no longer crashes the pipeline.** Smoke prompt 4's exception path now flows through the standard validator → debugger → retry plumbing.
3. **The LLM gets specific retry guidance.** Instead of `"Unclassified error: Empty SQL generated."` the retry context now says: *"Your previous response did not contain a SQL statement. Wrap your final SQL in ```sql ... ``` code fences. The SELECT statement must appear explicitly in your output — do not respond with only assumptions or commentary. If your previous attempt used a tool that caused an error, you may skip the tool this round and produce the SQL directly."* Much more actionable.
4. **Three new test invariants** pin the behaviour against future regressions.

## What is NOT done in Node 6.1 (deferred)

- **In-session recovery for MALFORMED_FUNCTION_CALL** (Option G — retry the same chat with a clarifying message). Adds complexity + risk of infinite loop. The current approach (catch + abort → orchestrator retries) is simpler and works.
- **Using a real SQL parser library** (Option E — `sqlparse`). Heuristic prefix-anchored check is sufficient + avoids the dependency.
- **Strict fence-only mode** (Option A). Would reject legitimate-but-unfenced Gemini outputs; the tiered fallback handles those.

## Carried-over follow-ups (not Node 6.1's job)

- **Smoke S5** (glossary entity over-capture) — Node 2 follow-up.
- **`gemini-3.1-pro-preview` model name** in 4 LLM-using agents — cross-agent audit.
- **Phase 4 V10-harness validation**.
- **Column-level RBAC**, **Phase 5 Design A**.

---

## Diff inventory (for user review before committing)

```
agents/sql_writer.py        (+47 net: tiered parser + StopCandidateException try/except)
agents/debugger_agent.py    (+18 net: NO_SQL_EMITTED pattern + strategy + docstring)
tests/test_sql_writer.py    (+~190 LOC, +10 tests)
tests/test_debugger.py      (+~15 LOC, +1 test, +1 pin update)
```

Test count: **247/247** (236 baseline from Node 10 + 11 new — 10 sql_writer + 1 debugger).

---

## Methodology notes

True TDD this round — wrote the 10 parser + exception tests FIRST, confirmed 9 of 10 failed (1 already-correct case from V10 baseline), then implemented Phase 1 + Phase 2 to make them pass. Phase 3 followed the same red-then-green discipline for the debugger pattern.

The audit + decisions doc was useful precisely because it surfaced the **wrong root-cause hypothesis** in the original smoke-test S1 framing. The smoke memo said *"no SQL keyword in either ASSUMPTIONS-split half"* — but the actual bug was the opposite (the keyword regex matched **too liberally** on plain English). Tracing the parser end-to-end with actual smoke inputs surfaced that, and the recommended fix shifted from "be more permissive when neither half has SQL" to "be more strict about what counts as SQL".

Per `[[project-v10-test-framework-flaws]]`, no quantitative accuracy claims are made. The test count is structural.

---

End of Node 6.1 applied report.
