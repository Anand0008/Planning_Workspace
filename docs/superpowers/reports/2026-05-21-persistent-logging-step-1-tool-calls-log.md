# Step 1 — tool_calls_log propagation through state

**Date:** 2026-05-21
**Diffs:** state/context.py (+7), core/orchestrator.py (+4), agents/sql_writer.py (+3), tests/test_sql_writer.py (+~70)
**Test count:** 242 → 244

The SQL Writer's `_generate_sql_with_tools()` already builds a list of tool call records (tool name + args + result length per call). The list was returned to `sql_writer_node`, used to construct the trace's "Tools called: ..." detail line, and then discarded.

This step surfaces it into `state['tool_calls_log']` so audit + feedback writers can capture it. **Cumulative across retries** — if the SQL Writer runs twice on the same prompt (debugger → sql_writer cycle), both attempts' tool calls appear in the final log.

## Verification

`py -3.11 -m pytest tests/ -q` → 244 passed.

2 new pinning tests:
1. `test_sql_writer_node_surfaces_tool_calls_log_to_state` — single invocation puts the list in state
2. `test_sql_writer_node_appends_tool_calls_log_across_retries` — two sequential invocations append (not replace)
