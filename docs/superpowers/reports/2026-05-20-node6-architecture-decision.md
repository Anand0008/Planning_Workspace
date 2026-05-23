# Node 6 — Architecture Decision: SQL Writer Tools Layer Cleanup

**Date:** 2026-05-20
**Status:** **Plan-only**. Documentation written; execution deferred to fresh session (context budget at 65% with full execution requiring multiple subagent dispatches).
**Scope:** `tools/idre_tools.py` + the mechanics of `agents/sql_writer.py` Node 4 didn't touch (tool dispatch loop, EXPLAIN duplication, protocol-code mismatch).
**Prerequisite read:** `local/docs/superpowers/reports/2026-05-20-node6-history-summary.md` (especially §4 + §7).
**Empirical-test disclaimer:** No quantitative accuracy claims. Per `project_v10_test_framework_flaws` memory, pre-V10 numbers are tainted. Architectural reasoning only.

---

## 1. The scope question

Node 4 already handled the user-facing sql_writer (SYSTEM_PROMPT expansion, `_build_user_message`, integration test). Node 5 handled schema_verifier + schema_catalog roadmap. Node 6 is the **leftover sql_writer mechanics**:

- The 8-registration tool list (with 1 redundant alias)
- The tool-call loop in `_generate_sql_with_tools`
- The verification gate (`verify_sql_executes` tool + `_check_explain_plan` post-emit check)
- Stale artifact references (`generate_doc.py`)

This is more cleanup than architecture. Two genuinely-architectural questions remain:

1. **Should the tool inventory shrink to 7?** (Drop the redundant `get_report_reference` alias.)
2. **Should the verification flow consolidate?** (Currently the EXPLAIN runs twice — once in the LLM-callable tool, once post-emit.)

Everything else is one-line or local-block fixes.

---

## 2. Six decisions

Each decision has 2-3 options with pros/cons. **Recommended choice in bold.**

### D1 — `get_report_reference` alias (Important issue I1 from history audit)

**Current state:** Two registrations point at the same function. Docstring claims "backward compatibility within V10" but V10 is the active version.

| Option | Pros | Cons |
|---|---|---|
| **(a) Drop the alias** — delete `get_report_reference` function + both its `TOOL_DEFINITIONS` and `TOOL_DISPATCH` entries. | Smaller tool menu (7 vs 8) reduces Gemini's tool-choice cognitive load. Removes misleading "backward compatibility" docstring. Net cleaner. | Tiny risk: if Gemini was tuned (or there's a session cache) preferring `get_report_reference`, behavior could shift. Unlikely — both tools have nearly-identical descriptions and the primary `get_idre_business_logic` is named more descriptively. |
| (b) Keep the alias | Zero risk. | Continues to confuse the tool menu. The "backward compatibility" claim stays misleading. |

**Recommendation: (a) Drop.** Justification: simpler tool menu wins; the alias has no real consumer.

### D2 — Protocol round-count mismatch (Important I2)

**Current state:** SYSTEM_PROMPT step 5 says "Max 3 verification rounds." `_generate_sql_with_tools(..., max_tool_rounds: int = 5)` allows 5.

| Option | Pros | Cons |
|---|---|---|
| (a) Lower code limit to 3 (match prompt) | Cost + latency capped at the advertised level. | If the LLM legitimately needs 4-5 rounds to converge on a hard query, we cut it off earlier. |
| **(b) Raise prompt to "Max 5 verification rounds" + extract constant** | Code stays at the more generous limit. Prompt + code now agree. Single source of truth (a `MAX_VERIFICATION_ROUNDS = 5` constant referenced by both). | Slightly more permissive than the original "3" claim. |
| (c) Keep mismatch | Zero work. | The promise/behavior gap is a bug latent for any future debug session. |

**Recommendation: (b) Raise prompt + extract constant.** Justification: the code-side 5 is the actually-functional limit; the prompt-side 3 was a documentation slip. Extracting `MAX_VERIFICATION_ROUNDS = 5` as a module constant (substituted into the SYSTEM_PROMPT template at module load) means a future change updates both places.

### D3 — `verify_sql_executes` bot_root hardcode (Important I3)

**Current state:** `bot_root = "<HOME>/Downloads/v10_reports_bot"` in `tools/idre_tools.py:169`. Tool inserts bot_root into sys.path + chdir to make `db.connector` import resolve.

| Option | Pros | Cons |
|---|---|---|
| **(a) Use `Path(__file__).parent.parent` for sys.path insertion + drop the chdir** | Portable across environments. cdk_deploy/EC2 production works. No env-var dependency. | Minor: requires testing that `from db.connector import get_engine` still resolves without the cwd switch. (Imports work via sys.path regardless of cwd, so likely fine.) |
| (b) Env-var fallback (`os.environ.get("V10_BOT_ROOT", "C:/...")`) | Externalizes the path. | Still requires deployment to set the env var. More moving parts. |
| (c) Move db.connector import to module-top scope | Eliminates the lazy import + path hack entirely. Cleanest. | Requires that db.connector module is importable when tools/idre_tools.py is imported. Currently this isn't the case — db.connector loads .env at import time and may fail in environments where .env isn't set. |

**Recommendation: (a) Path-based.** Justification: lowest-risk fix that works in dev + CI + EC2. Option (c) is cleaner but couples module-load order to .env availability — risky for tests that don't have a live DB.

### D4 — Double EXPLAIN (Minor M1)

**Current state:** `verify_sql_executes` tool runs EXPLAIN + LIMIT 5 during Gemini composition. `_check_explain_plan` runs EXPLAIN again post-emit, looking for full-table scans with > 100K rows.

The two checks catch different signals: `verify_sql_executes` returns `ok: bool` + error message; `_check_explain_plan` returns `full_scan_tables: list` + `warning: bool` for the agent_trace.

| Option | Pros | Cons |
|---|---|---|
| (a) Merge into one EXPLAIN — `verify_sql_executes` returns both ok-status AND full_scan_tables | Halves DB round-trips per query. Single source of truth. | LLM tool result gets noisier (more fields). Requires parsing on the sql_writer_node side. |
| **(b) Document the split + keep both** | Zero behavior change. The split has a real purpose: `verify_sql_executes` is the LLM's correctness gate; `_check_explain_plan` is the framework's performance warning surfaced into agent_trace. | Continues to do duplicate work. |
| (c) Drop `_check_explain_plan` post-emit, rely solely on the tool | Simpler. | Loses the full_scan_tables warning unless we add it to the tool's return shape. |

**Recommendation: (b) Document + keep.** Justification: the split actually serves two different consumers (LLM vs framework agent_trace). EXPLAIN is cheap (< 5ms on indexed queries). The cost of duplicate execution is real but small; the cost of refactoring is non-trivial. The right move is a comment in `_check_explain_plan` explaining "intentionally separate from the LLM's verify_sql_executes — surfaces performance warning to the agent_trace, not to the LLM."

### D5 — `generate_doc.py` stale references (Minor M2)

**Current state:** 6+ references to `metric_cards.json` and `sql_templates.json` (retired V6 paths). The generated documentation artifact describes V6-era architecture.

| Option | Pros | Cons |
|---|---|---|
| (a) Update `generate_doc.py` to describe V10 (tools + Option E layers) | Generated docs match runtime. | Non-trivial — generate_doc.py is 58 KB; many references intertwined with V6-era prose. |
| **(b) Defer to a separate docs-cleanup pass** | Doesn't block Node 6 functional fixes. | Stale docs continue to confuse readers. |

**Recommendation: (b) Defer.** Justification: artifact-only concern. The runtime bot is correct. Documentation cleanup should be a focused pass (probably alongside README + DEMO_GUIDE updates), not bolted onto Node 6.

### D6 — `find_filter_pattern` inline patterns (Minor M3)

**Current state:** `_filter_patterns()` returns a hardcoded dict of 9 patterns. Docstring says "could be a separate file later."

| Option | Pros | Cons |
|---|---|---|
| (a) Externalize to `knowledge/v10/filter_patterns.json` | Adds-without-redeploy capability. Joins the pipeline-managed artifact pattern. | New file to manage; 9 entries is small enough that inline-edits are fast. |
| **(b) Defer** | Zero work. The 9 patterns are stable and cover common cases. | If patterns proliferate, inline maintenance burden grows. |

**Recommendation: (b) Defer.** Justification: 9 patterns aren't pressure to externalize. Wait until there's an actual need (e.g., per-user pattern overrides) before adding the file-management layer.

---

## 3. Concrete Node 6 plan (for fresh session)

Given the 6 decisions above, the Node 6 implementation plan should cover **Important issues only + the documented decisions**:

### Phase 1 — Tool inventory cleanup (~30 min in fresh session)

**Task 1.** Drop the `get_report_reference` alias (D1.a):
- Delete `get_report_reference` function in `tools/idre_tools.py:94-96`
- Delete its `TOOL_DEFINITIONS` entry (lines 245-251) and its `TOOL_DISPATCH` entry (within the dict around line 256-258)
- Update `agents/sql_writer.py` module docstring to remove "get_report_reference (alias)" from the tool list
- Regression test: assert `get_report_reference` is no longer in `TOOL_DISPATCH`

### Phase 2 — Protocol/code alignment (~15 min)

**Task 2.** Extract `MAX_VERIFICATION_ROUNDS = 5` constant (D2.b):
- Add `MAX_VERIFICATION_ROUNDS = 5` at module top of `agents/sql_writer.py`
- Substitute it into SYSTEM_PROMPT template (use a `.format()` placeholder for the prompt's max-rounds line)
- Change `_generate_sql_with_tools(..., max_tool_rounds: int = 5)` default to `max_tool_rounds: int = MAX_VERIFICATION_ROUNDS`
- Regression test: assert SYSTEM_PROMPT contains "Max 5 verification rounds" (or whatever the substituted value resolves to)

### Phase 3 — Path-hardcode fix (~20 min)

**Task 3.** Replace hardcoded bot_root in `verify_sql_executes` (D3.a):
- Replace lines 168-178 with a `Path(__file__).parent.parent`-based resolution. Drop the os.chdir.
- Confirm `from db.connector import get_engine` still resolves (it should — sys.path insertion alone handles imports without cwd switch).
- Regression test: mock `db.connector.get_engine` and confirm `verify_sql_executes` calls succeed without the cwd switch.

### Phase 4 — EXPLAIN-duplication documentation (~10 min)

**Task 4.** Add explanatory comment + minor docstring to `_check_explain_plan` (D4.b):
- One paragraph explaining the intentional split from `verify_sql_executes`.
- No code change.

### Phase 5 — Closeout

**Task 5.** Per-node report + memory + MEMORY.md update (parallel to Node 4 + Node 5 closeouts).

**Deferred (Minor, documented for future):**
- D5 generate_doc.py update — separate docs-cleanup pass
- D6 find_filter_pattern externalization — wait for forcing function
- Node 5 follow-ups: stranded `import re` + vestigial trace counters in schema_verifier_node

---

## 4. Test count projection

Current: 92/92 (Node 5 close).

Node 6 additions:
- Task 1: 1 regression test (alias gone) → +1
- Task 2: 1-2 tests (constant exists + prompt aligned) → +1 to +2
- Task 3: 1-2 tests (path-based resolution + cwd not changed) → +1 to +2
- Task 4: 0 tests (comment only)

Expected after Node 6: **95-97 tests** all passing.

---

## 5. Effort estimate

Total Node 6: ~1.5 hours in a fresh session (~3 implementer dispatches + 2-3 reviewer dispatches).

Cheaper than Nodes 4/5 because the scope is narrower (tool layer mechanics, not the full agent).

---

## 6. What's deliberately NOT in Node 6

- Anything Node 4 covered (SYSTEM_PROMPT, `_build_user_message`)
- Anything Node 5 covered (schema_verifier, schema_catalog dual-path)
- Phase 4 V10-harness validation
- Column-level RBAC (still flagged from Code Review .docx)
- Phase 5 Design A (Prisma+probe-driven root catalog regen)

---

End of Node 6 architecture decision.
