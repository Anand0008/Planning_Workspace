# Step 3 — FeedbackRecord extended with 7 reproducibility fields

**Date:** 2026-05-21
**Diffs:** utils/feedback_store.py (+~20 LOC), tests/test_feedback_store.py NEW (+~80 LOC, 3 tests)
**Test count:** 248 → 251

FeedbackRecord gets the 7 fields it was missing (already had schema_context, agent_trace, assumptions, conversation_history, query_result, query_complexity): now_anchor_iso, knowledge_git_sha, permitted_tables, platform_context, retry_context, tool_calls_log, explain_plan. Both records now carry symmetric reproducibility context per run.

## Verification

`py -3.11 -m pytest tests/ -q` → 251 passed.

3 pinning tests: field-set declared, full-pipeline-result captured, missing-fields safe defaults.
