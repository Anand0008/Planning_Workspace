# V10 Bot Comprehensive AWS Audit — End-to-End Functional

**Date:** 2026-05-21 (UTC ~04:30)
**Trigger:** User reported "No module named 'google.generativeai'" runtime error after key+case fixes succeeded.
**Instance:** `i-069a6febf690527df` at `13.217.51.13:8501`.

## Outcome

Bot is fully functional end-to-end. Full 14-agent pipeline produces SQL, executes against RDS, and renders formatted responses. 251 tests pass locally.

## Why earlier deploys "worked" but this one didn't

Three layered bugs that all needed fixing today:

1. **Gemini secret content** — Secrets Manager value was Python-dict-repr-like (no JSON quotes) with literal placeholder `your_actual_gemini_key_here`. Fix: valid JSON with real key (separate from this report — no key values are written here).
2. **env-var case mismatch** — V10 stack.py wrote `GEMINI_API_KEY` (upper); bot reads `Gemini_API_Key` (mixed). Linux case-sensitive. Fix: bot commit `f5f5cc5`.
3. **Missing `google-generativeai` package** — V10 bootstrap shipped requirements.txt without it. bot's `agents/sql_writer.py:45` uses the deprecated SDK package (separate from the new `google-genai` that langchain-google-genai pulls in transitively). Past V5/V6/V8 local venvs had it from earlier eras, masking the gap on local runs. Fix: bot commit `1193b01`.

These three bugs explain the user's observation that v4/v5 "worked flawlessly" only locally — they never worked end-to-end on AWS deploys. The user has been running the bot locally with their own correctly-populated `.env` and a venv that had all the right packages from previous bot versions.

## Comprehensive audit performed

### 1. Imports vs requirements.txt — PASS

Imported every bot module on the EC2 venv:
```
=== SUMMARY: 0 failed of 34 ===
```
All 34 first-party modules (app, harness_entrypoint, tracing, 13 agents, 5 utils, etc.) import clean after `google-generativeai` was added.

### 2. Env vars read vs written — PASS

| Bot reads | Source | Case match? |
|---|---|---|
| `Gemini_API_Key` | app.py:244,757 | ✅ (now) |
| `APP_PASSWORD` | app.py:25 | ✅ |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSL_CA` | analyze_db, executor | ✅ |
| `DB_READ_REPLICA_HOST` | executor.py:121,290 (optional) | n/a |
| `V10_OTEL_ENABLED`, `V10_ROW_CAP`, `V10_DISABLE_ROW_CAP`, `V10_AMBIGUITY_THRESHOLD` | various (optional) | n/a |
| `OTEL_SDK_DISABLED` | inherited | ✅ |

### 3. Runtime file paths — PASS

| Bot reads | Path on EC2 | Present? |
|---|---|---|
| DB SSL CA | `<HOME>/app/global-bundle.pem` | ✅ 165408 bytes |
| Schema catalog | `<HOME>/app/schema_catalog.json` | ✅ 308331 bytes |
| Knowledge manifest | `knowledge/v10/manifest.json` | ✅ 2478 bytes |
| Enum catalog | `knowledge/v10/enum_catalog.json` | ✅ 3627 bytes |
| Cross-cutting rules | `knowledge/v10/cross_cutting_rules.json` | ✅ 11538 bytes |
| Report reference cards | `knowledge/data/report_reference_cards.json` | ✅ 27816 bytes |
| Business glossary | `config/business_glossary.json` | ✅ 47769 bytes |
| Business rules | `config/business_rules.json` | ✅ 1801 bytes |

`data/` directory exists with permissions `drwxr-xr-x ec2-user ec2-user` — writable for audit_log.jsonl, feedback_log.jsonl, error_knowledge_base.json, query_frequency.json (all lazy-created on first write).

### 4. CDK exclude list — PASS

`cdk_deploy_v10/stack.py:25-50` excludes only build/cache/dev/test artifacts. The comment `# DO NOT exclude *.pem — global-bundle.pem is the RDS SSL CA` is in place. Production runtime files (knowledge/, config/, schema_catalog.json, *.pem) all pass through.

### 5. End-to-end synthetic test — PASS

Ran two prompts through `harness_entrypoint.run_query_v10` directly on the EC2 (bypasses Streamlit):

**Test A — user's original question (ambiguous):**
> "What is the amount most recently paid to capitol bridge ?"

Result: bot correctly halted at agent 3 (Clarification Agent) with ambiguity score 35% (>30% threshold), `vague_time` flag, asking:
> "By 'most recently,' do you mean the single latest payment made to Capitol Bridge? Or are you looking for the total amount paid over a recent timeframe, such as the last 7 days, 30 days, or this month?"

**This is intended V10 behavior** — the ambiguity gate before SQL generation is a design feature, not a bug.

**Test B — fully-specified (clarification_attempted=True to bypass gate):**
> "Show me the 5 most recent capitol bridge fees from the last 30 days"

Result: full 14-agent pipeline executed:
- Context Loader → 2 entities, 1 glossary term
- Ambiguity Scorer → 35% (vague_time)
- Clarification Agent → bypassed (re-run flag)
- Schema Mapper → 6 tables matched
- Platform Context → 1 universal rule + idre-payouts report card
- Schema Verifier → 6 tables verified
- SQL Writer → 4 attempts (3 NO_SQL_EMITTED retries, succeeded on attempt 4 — known flakiness, retry mechanism handles it)
- SQL Validator → PASS, 3 tables referenced (payment, case_payment_allocation, case)
- Executor → 5 rows returned from RDS
- Post-Processor → 1 rule applied (dispute number formatting)
- Output Formatter → 2 columns formatted (currency, date)
- Response Formatter → markdown table + narrative + 3 suggestions + 4 assumptions

Sample row:
```
| DISP-BWBHM7F | Capitol Bridge | CLOSED_NON_INITIATING_PARTY | $495.00 | May 8...
```

## Bot commits this audit

- `f5f5cc5` fix(cdk): write .env keys with case the bot actually reads (already shipped)
- `1193b01` fix(deps): restore google-generativeai (old SDK) for sql_writer

## Live state at end of audit

- HTTP 200 at `http://13.217.51.13:8501/_stcore/health`
- `Gemini_API_Key=<redacted>` (correct case, real key)
- google-generativeai-0.8.6 installed in venv
- DB connectivity OK; Gemini connectivity OK
- Full pipeline produces real query results from RDS

## Open follow-ups (non-blocking)

1. **Migrate sql_writer to the new `google-genai` SDK.** The current `google-generativeai` package is deprecated (Google prints a FutureWarning on import). Affects `agents/sql_writer.py:45-46`. Larger refactor — defer.
2. **Streamlit CORS warning** — `--server.enableCORS=false` in stack.py conflicts with default `enableXsrfProtection=true`. Streamlit overrides to keep XSRF on. Cosmetic; remove the `--server.enableCORS=false` flag in a future deploy.
3. **SQL Writer retry flakiness** — pipeline frequently needs 2-4 SQL Writer attempts before emitting valid SQL (`NO_SQL_EMITTED` debugger pattern). Retry mechanism handles it but burns Gemini quota. Known issue tracked in `project-node6-1-sql-writer-parser-mini-fix` memory.
4. **Persistent EBS** for audit/feedback logs (lost on each instance replace) — deferred from CDK spec §3.
5. **HTTPS / ALB / IP allowlist** — deferred. Currently HTTP on `:8501`.

## Verification commands for future reference

End-to-end test via SSM (no browser needed):
```bash
aws ssm start-session --target i-069a6febf690527df --region us-east-1
cd <HOME>/app
sudo -u ec2-user ./venv/bin/python harness_entrypoint.py "Show me the 5 most recent capitol bridge fees from the last 30 days"
```

Import sanity check:
```bash
sudo -u ec2-user ./venv/bin/python -c "import app, harness_entrypoint; print('ok')"
```

DB + Gemini smoke:
```bash
sudo -u ec2-user ./venv/bin/python -c "
import os; from dotenv import load_dotenv; load_dotenv()
from google import genai
c = genai.Client(api_key=os.getenv('Gemini_API_Key'))
print(c.models.generate_content(model='gemini-3.1-pro-preview', contents='Reply OK').text)
"
```
