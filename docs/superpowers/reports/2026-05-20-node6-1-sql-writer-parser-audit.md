# Node 6.1 — SQL Writer Parser Fragility + MALFORMED_FUNCTION_CALL — Audit + Decisions

**Date:** 2026-05-20
**Scope:** Two narrow fixes in `agents/sql_writer.py` that the post-Node-6 smoke run surfaced as `S1` and `S2`. Both block real prompts; neither was in original Node 6 scope.
**Method:** Inline reads + actual reproductions against the V10 parser.
**Status:** Mini-node follow-up — smaller surface than Nodes 4-10. Same audit-then-execute cadence in compressed form.

---

## 1. S1 — `_parse_llm_response` SQL extraction fragility

### Original framing (smoke run)

*"When Gemini emits no \`\`\`sql\`\`\` fence AND no SELECT keyword in either ASSUMPTIONS-split half, the parser returns assumption text as 'SQL'."*

### Actual root cause (refined during this audit)

The `_is_sql` heuristic inside `_parse_llm_response` (lines 159-160 of `agents/sql_writer.py`):

```python
def _is_sql(s: str) -> bool:
    return bool(re.search(r"\b(SELECT|WITH|INSERT|UPDATE|DELETE)\b", s, re.IGNORECASE))
```

`re.search` + case-insensitive **finds any occurrence anywhere in the string**, and `\bWITH\b` matches plain English `"with"`. This is **way too permissive**. Reproductions:

| Sample text | `_is_sql` returns | Should be |
|---|---|---|
| `"users with roles arbitrator"` | **True** (false +ve on `with`) | False |
| `"The case status update"` | **True** (false +ve on `update`) | False |
| `"I will SELECT the most recent"` | **True** (prose, not SQL) | False |
| `"SELECT * FROM \`case\`"` | True | True |
| `"WITH cte AS (SELECT 1)"` | True | True |

Smoke prompt 3 (`list arbitrators with most active cases`) → Gemini's response started with `"ASSUMPTIONS:\n- Arbitrators are users **with** roles..."`. The parser:
1. No fence → fall through to ASSUMPTIONS-split.
2. Match at position 0; `before = ""`, `after = "- Arbitrators are users with roles..."`.
3. `_is_sql(after)` matches `with` in `"with roles"` → returns **True**.
4. `_is_sql(before)` returns **False**.
5. Condition `_is_sql(after) and not _is_sql(before)` is **True** → take the `if` branch → `sql_part = after` (the assumption bullets).
6. The bullets get passed to the validator, which correctly rejects with `"Query must be a SELECT statement. Got: - Arbitrators..."`

The original audit framing wasn't wrong about the symptom (assumptions text reaching the validator) but the mechanism is the false-positive in `_is_sql`, not the absence of a keyword.

### Fix (D1.a recommended)

Replace `_is_sql` (which checks substring presence anywhere) with a **prefix-anchored** check: the content must START with `SELECT` or `WITH` (case-insensitive) after stripping leading SQL comments + whitespace. `INSERT/UPDATE/DELETE` aren't valid (sql_writer is SELECT-only by SYSTEM_PROMPT hard rule), so they can drop from the keyword set.

```python
_SQL_PREFIX_RE = re.compile(r"^(?:/\*.*?\*/\s*|--[^\n]*\n\s*)*(SELECT|WITH)\b", re.DOTALL | re.IGNORECASE)

def _starts_with_sql(s: str) -> bool:
    return bool(_SQL_PREFIX_RE.match(s.strip()))
```

Then in `_parse_llm_response`:
- If `_starts_with_sql(after)`, that half is the SQL.
- Otherwise if `_starts_with_sql(before)`, that half is the SQL.
- Otherwise return empty string + treat the entire raw as assumptions. Validator will reject with the standard `"Empty SQL generated."` — clearer signal for the debugger than `"Got: - Arbitrators..."`.

### Why prefix-anchored beats substring-anchored

SQL statements start with `SELECT` or `WITH` (CTE). Comments + whitespace are the only valid leading content. Prose discussing SQL ("we'll SELECT...", "users WITH roles...") never starts with the keyword as the first token. The prefix check is the right signal.

---

## 2. S2 — `MALFORMED_FUNCTION_CALL` crashes the orchestrator

### Root cause

`agents/sql_writer.py:274` and `:334` both call `chat.send_message(...)` without exception handling. When Gemini emits a malformed `FunctionCall` shape (typically the arguments dict has a value the SDK can't parse), the SDK raises:

```python
google.generativeai.types.generation_types.StopCandidateException: finish_reason: MALFORMED_FUNCTION_CALL
```

This propagates out of `_generate_sql_with_tools`, out of `sql_writer_node`, out of `@trace_agent`, out of the LangGraph `tick`/`run_with_retry` machinery, and crashes the whole `run_query` invocation. Smoke prompt 4 (`top 5 organizations by case count`) hit this — the entire pipeline returned `{"_exception": ...}` instead of any valid result, and the debugger never got to classify it.

### Fix (D2 recommended)

Wrap both `chat.send_message` calls in `try/except StopCandidateException` (plus a general `Exception` net to defend against other Gemini SDK surprises). On catch: append a marker entry to `tool_calls_log`, break out of the tool-call loop, return whatever SQL has been accumulated so far (usually `""`). The validator then rejects empty SQL with its standard message → debugger classifies → retry path runs normally. Pipeline never crashes.

Also worth: have the debugger's `_PATTERNS` include `MALFORMED_FUNCTION_CALL` so the retry instruction is specific ("the prior call had a malformed tool argument — re-try with simpler tool args or skip the tool call"). Stretch, not strictly required.

---

## 3. Decisions

| # | Issue | Recommendation |
|---|---|---|
| **D1** | S1 — `_is_sql` false positives on plain English `with`/`select`/`update` | **(a)** Replace with prefix-anchored `_starts_with_sql` checking the content STARTS with `SELECT`/`WITH` (after comments). Drop `INSERT/UPDATE/DELETE` from the keyword set (they're forbidden by sql_writer's HARD RULES anyway). If neither half starts with SQL, return empty string — let the validator reject with `"Empty SQL generated."` for a clean signal. |
| **D2** | S2 — `MALFORMED_FUNCTION_CALL` crashes the pipeline | **(a)** Wrap both `chat.send_message` calls in `try / except StopCandidateException as exc / except Exception as exc`. On catch: append marker to `tool_calls_log`, break loop, return `("", assumptions, total_tokens, tool_calls_log)`. Validator handles empty SQL via its normal path. |
| **D3** | Add a `MALFORMED_FUNCTION_CALL` pattern to the debugger so retry guidance is specific | **(b) Defer.** The existing "Empty SQL" → UNKNOWN debugger classification works; adding a specific pattern is incremental polish, not blocking. |
| **D4** | Tests for both fixes | **(a)** Add ~10 tests to `tests/test_sql_writer.py`: 5 parser regression cases (the scenarios A-F I just reproduced plus the legitimate "starts with SELECT" + "starts with WITH" happy paths) + 2 MALFORMED_FUNCTION_CALL exception-recovery tests (initial send raises; mid-loop send raises). |

---

## 4. Plan

### Phase 1 — Fix `_parse_llm_response` (D1.a) ~25 min

- Add `_SQL_PREFIX_RE` and `_starts_with_sql(s)` helper at module scope.
- Replace the local `_is_sql` inside `_parse_llm_response` with calls to `_starts_with_sql`.
- Logic update:
  - If `_starts_with_sql(after) and not _starts_with_sql(before)` → SQL is `after`.
  - Else if `_starts_with_sql(before) and not _starts_with_sql(after)` → SQL is `before`.
  - Else if BOTH start with SQL → prefer `after` (Gemini's standard output puts assumptions before SQL).
  - Else → return `("", parse_assumptions(raw))`.

### Phase 2 — Fix MALFORMED_FUNCTION_CALL (D2.a) ~15 min

- Import `StopCandidateException` near the top of `agents/sql_writer.py`.
- Wrap `chat.send_message(user_message)` at line 274 in try/except.
- Wrap `chat.send_message(function_responses)` at line 334 in try/except.
- On catch: append `{"tool": "_gemini_error_marker", "error": str(exc)[:200]}` to `tool_calls_log`, set `response = None`, break the loop.

### Phase 3 — Tests (D4.a) ~30 min

- Add ~10 tests to `tests/test_sql_writer.py`.

### Phase 4 — Closeout

- `local/docs/superpowers/reports/2026-05-20-node6-1-applied.md` (compact — mini-node).
- Update `MEMORY.md` entry for Node 6 to note 6.1 follow-up applied.
- Full pytest — expect 236 + ~10 ≈ ~246.

---

## 5. Test count projection

Current: 236/236.
Node 6.1 additions: ~10 tests.
Expected: **~246 tests** all passing.

---

## 6. Effort estimate

~1 hour total. Smaller than every prior node — narrow scope, well-understood bugs, small fixes.

Inline execution; no subagent dispatch.

---

## 7. What's deliberately NOT in Node 6.1

- D3 (debugger pattern for MALFORMED_FUNCTION_CALL) — incremental polish, defer.
- Anything outside `agents/sql_writer.py`.

---

End of Node 6.1 audit + decisions.
