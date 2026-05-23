# Step 2 — AuditEvent extended with 12 reproducibility fields

**Date:** 2026-05-21
**Diffs:** utils/audit_writer.py (+~30 LOC), tests/test_audit_writer.py NEW (+~120 LOC, 4 tests)
**Test count:** 244 → 248

AuditEvent gets: now_anchor_iso, knowledge_git_sha, permitted_tables, schema_context, platform_context, retry_context, tool_calls_log, explain_plan, assumptions, agent_trace, conversation_history, query_result_head (first 5 rows). build_and_log reads each via state.get() with safe defaults — halt-early flows produce empty fields, not crashes.

## Verification

`py -3.11 -m pytest tests/ -q` → 248 passed.

4 pinning tests: field-set declared, full-state captured, halt-state safe defaults, query_result_head trims to 5.
