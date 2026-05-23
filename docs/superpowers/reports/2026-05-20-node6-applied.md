# V10 Node 6 — SQL Writer Tools Layer Cleanup Applied

**Date:** 2026-05-20
**Scope:** `tools/idre_tools.py` alias + path hardcode; `agents/sql_writer.py` prompt/code round-count sync + double-EXPLAIN documentation. The 3 Important issues + 1 Minor from the Node 6 history audit.
**Outcome:** 4 implementation tasks applied. 96/96 tests pass (92 prior + 4 new regressions). Diffs in working tree, no commits.
**Repos touched:** `v10_reports_bot/` only.
**Decision doc:** `local/docs/superpowers/reports/2026-05-20-node6-architecture-decision.md` §3 (Phases 1-5).

---

## What was wrong

Three Important + one Minor carried forward from the Node 6 V1→V10 history audit. All concentrated in the tool-layer + SQL-writer mechanics that Node 4 deliberately didn't touch.

### I1 — Redundant `get_report_reference` alias

Two registrations in `TOOL_DEFINITIONS` + `TOOL_DISPATCH` pointed at the same function body. The docstring claimed "backward compatibility within V10" but V10 is the active version — there is no older V10 caller. The alias was a V8-vintage holdover (V8 had `get_report_reference` as the primary tool; V10 renamed it to `get_idre_business_logic` and kept the old name "just in case"). Gemini saw 8 callable tools when only 7 were distinct, increasing tool-choice cognitive load with no upside.

### I2 — Prompt vs code mismatch on verification rounds

`SYSTEM_PROMPT` step 5 declared *"Max 3 verification rounds"*. `_generate_sql_with_tools(..., max_tool_rounds: int = 5)` enforced 5. Two consequences: (a) the LLM's instructions disagreed with the loop's actual behaviour; (b) future cost/latency tuning would need to be done in two places. Either value alone is defensible, but the divergence is a latent bug.

### I3 — Hardcoded `bot_root` in `verify_sql_executes`

`tools/idre_tools.py:166-178` carried a literal `"<HOME>/Downloads/v10_reports_bot"` string + an `os.chdir(bot_root)` so `from db.connector import get_engine` would resolve. Two problems: cdk_deploy/EC2 production would have a different path; the cwd switch was an environmental side-effect that propagated to anything else sharing the process. The chdir wasn't even necessary — `sys.path.insert` alone is enough to resolve the import.

### M1 — Double-EXPLAIN undocumented

`verify_sql_executes` runs EXPLAIN + LIMIT 5 during composition (LLM-callable). `_check_explain_plan` runs EXPLAIN again post-emit (framework-only, surfaces `full_scan_tables` into `agent_trace`). Two consumers, two round-trips. The split is intentional (LLM tool result vs framework warning) but with no comment a future reader would assume duplication-by-mistake.

---

## What was changed

### `tools/idre_tools.py` (alias drop + path fix)

- Deleted the `get_report_reference` function body (was a 3-line delegator).
- Removed its `TOOL_DEFINITIONS` entry and its `TOOL_DISPATCH` entry.
- Renumbered the `# ─── Tool N: ...` header banners (8 → 7 in declaration order).
- Replaced the hardcoded `bot_root = "<HOME>/..."` literal with `bot_root = str(Path(__file__).parent.parent.resolve())`.
- Dropped the `os.chdir(bot_root)` / `cwd_was = os.getcwd()` / `finally: os.chdir(cwd_was)` scaffolding — `sys.path.insert(0, bot_root)` alone resolves the lazy `from db.connector import get_engine` import.
- Cleaned up the now-unused `import os` at the top of the module.

### `agents/sql_writer.py` (constant + prompt sync + comment)

- Added `MAX_VERIFICATION_ROUNDS = 5` at module top with a comment marking it as the single source of truth for the tool-call budget.
- Promoted `SYSTEM_PROMPT` from a plain `"""..."""` string to an `f"""..."""` so the `{MAX_VERIFICATION_ROUNDS}` placeholder substitutes at module-load time. Verified via grep that no other `{`/`}` appear in the prompt body that could collide with f-string interpolation.
- Changed the prompt line from `"Max 3 verification rounds"` to `"Max {MAX_VERIFICATION_ROUNDS} verification rounds"` (renders as "Max 5 verification rounds").
- Changed `_generate_sql_with_tools(..., max_tool_rounds: int = 5)` default to `max_tool_rounds: int = MAX_VERIFICATION_ROUNDS`.
- Added an explanatory docstring to `_check_explain_plan` documenting the intentional split from `verify_sql_executes` — LLM correctness gate vs framework performance warning, with a pointer back to the Node 6 architecture-decision doc (§D4.b).

### `README.md` (tool count + table row)

- "The 8 SQL Writer tools" → "The 7 SQL Writer tools".
- "registers 8 Python functions" → "registers 7 Python functions".
- Dropped the `| get_report_reference | alias for above (compat) |` row.

### `tests/test_idre_tools.py` (NEW — 3 tests, 1 file)

- `test_get_report_reference_alias_removed`: alias is absent from `TOOL_DISPATCH`, `TOOL_DEFINITIONS`, and the module itself (`hasattr` check). Defends against accidental reintroduction.
- `test_tool_inventory_has_seven_distinct_tools`: pins the 7-tool inventory by exact name set against both `TOOL_DISPATCH` and `TOOL_DEFINITIONS`.
- `test_verify_sql_executes_resolves_bot_root_from_file`: monkeypatches a fake `db.connector` module into `sys.modules`, calls `verify_sql_executes("SELECT 1")`, then asserts (a) `os.getcwd()` is unchanged before/during/after, (b) `Path(__file__).parent.parent` is on `sys.path`, (c) the result parses as JSON with an `ok` field.

### `tests/test_sql_writer.py` (+1 test)

- `test_max_verification_rounds_constant_drives_prompt_and_code`: asserts `MAX_VERIFICATION_ROUNDS` exists, the SYSTEM_PROMPT prose contains the substituted value verbatim, the stale `"Max 3 verification rounds"` wording is gone, and `_generate_sql_with_tools`' `max_tool_rounds` default equals the constant (via `inspect.signature`).

---

## What is now correct

1. **One canonical tool inventory.** 7 distinct functions, 7 `TOOL_DEFINITIONS` entries, 7 `TOOL_DISPATCH` entries. Future readers won't wonder why an alias exists.
2. **Single source of truth for the verification-round budget.** Any future change to `MAX_VERIFICATION_ROUNDS` propagates to both the LLM-visible instruction and the loop ceiling. Pinned by `inspect.signature` test.
3. **`verify_sql_executes` is environment-portable.** Works from any cwd. Resolves `bot_root` from `__file__`. No cwd side-effect. Will work on cdk_deploy/EC2 once the env has the right `db.connector` module available — no path-string change required.
4. **The double-EXPLAIN split is explained.** A reader hitting `_check_explain_plan` now sees the comment pointing at the architecture-decision doc + the LLM-gate vs framework-warning rationale.

## What is NOT done in Node 6 (deferred per Node 6 decision doc)

Documented as out-of-scope decisions in the architecture-decision doc:

- **M2 — `generate_doc.py` stale references** (6+ refs to retired V6 `metric_cards.json` / `sql_templates.json`). Doc-artifact-only; runtime bot is correct. Deferred to a focused docs-cleanup pass that also touches README + DEMO_GUIDE.
- **M3 — `find_filter_pattern` inline patterns.** 9 hardcoded entries with a docstring suggesting externalization. No functional pressure yet; deferred until a forcing function (per-user overrides, > 20 patterns, etc.) emerges.
- **M4 — `verify_sql_executes` 300/500-char truncations.** Acceptable budget for current SQL sizes; may mislead retries on long CTEs but no current observed bug.
- **D4.a / D4.c — EXPLAIN-merge or EXPLAIN-drop refactors.** Decision doc kept the split; option (b) chosen.

## Carried-over follow-ups (not Node 6's job)

- Node 5 leftovers: stranded `import re` + vestigial trace counters in `schema_verifier_node`. Same flag as in Node 5 applied report.
- Node 4 Phase 4: V10-harness validation against derived prompts under the byte-equal harness.
- Column-level RBAC enforcement (Code Review .docx).
- Phase 5 Design A — Prisma `@relation()` parsing + sample-values probe in `local/scripts/build_knowledge/`.

## Post-Node-6 smoke-test follow-ups (NEW 2026-05-20)

A 5-prompt end-to-end smoke run immediately after this Node 6 closeout verified all three Node 6 fixes live against RDS staging and surfaced 6 pre-existing bot-quality bugs (S1-S6) that belong to neighbouring nodes. **Not Node 6 regressions** — the Node 6 fixes are exercised correctly throughout. See `2026-05-20-pipeline-smoke-findings.md` for the full table and per-prompt traces. Targets: Node 6.1 sql_writer follow-up (S1 parser fragility, S2 MALFORMED_FUNCTION_CALL crash), Node 7 (S4 `:current_user_id` bind, S6 debugger `abort` strategy), Node 9 (S3 `*_days` mis-unit), Node 2 (S5 glossary over-capture).

---

## Diff inventory (for user review before committing)

```
README.md            (-2 lines: "8 tools" → "7 tools" + alias row dropped)
tools/idre_tools.py  (-19 net lines: alias + chdir scaffolding + os import removed)
agents/sql_writer.py (+24 net lines: constant + f-string + docstring on _check_explain_plan)
tests/test_idre_tools.py  NEW (124 lines, 3 tests)
tests/test_sql_writer.py  (+33 lines, 1 test)
```

Test count: **96/96** (92 baseline + 4 new). One Phase 1 alias-removal test, two Phase 1 inventory tests, one Phase 2 prompt/code-sync test, one Phase 3 path-resolution test = 5 net new test functions across the two files. (Within the 95-97 target window from the architecture-decision doc.)

---

## Methodology notes

Followed the same per-node pattern as Nodes 4 + 5: history audit → architecture-decision doc (in the prior session) → fresh session → inline execution because scope was small (each Phase = a few-line edit) → per-phase regression test → suite-wide pytest after each Phase + at the end → closeout artifacts. The architecture-decision doc was concrete enough that a separate implementation-plan file wasn't necessary.

Per `[[feedback-dev-workflow-preferences]]`, inline edits were chosen over subagent dispatches because the change scope (≈ 80 lines across 5 files) didn't justify the dispatch overhead. The decision-doc had already done the heavy planning lift.

Per `[[project-v10-test-framework-flaws]]`, this report makes no quantitative accuracy claims. Test count is structural — number of pytest functions and their pass/fail status — not a measure of bot quality.

---

End of Node 6 applied report.
