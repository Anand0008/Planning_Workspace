# V10 CDK Deploy — Potential Issues Assessment

**Date:** 2026-05-20
**Source files inspected:** `cdk_deploy/stack.py`, `cdk_deploy/app.py`, `cdk_deploy/cdk.json`, `cdk_deploy/requirements.txt`, the repo's root `requirements.txt`, and the EC2 user-data shell script embedded in `stack.py`.
**Comparison baseline:** V9's `cdk_deploy/` — **byte-identical** to V10's (last touched 2026-04-29; V10 codebase has changed substantially since).
**Status:** Pre-deploy review. Identifies items that will likely break or degrade deployment if left as-is.

---

## 🚨 Critical (will likely break the deploy)

### C0 — `IDRE_BASE_URL` defaults to `http://127.0.0.1:3000` AND the bot tries `/api/dev/auto-login`

`agents/idre_api_client.py:9`:
```python
IDRE_BASE_URL = os.environ.get("IDRE_BASE_URL", "http://127.0.0.1:3000")
```

And `_auto_session` at line 51:
```python
r = s.get(f"{self.base_url}/api/dev/auto-login", allow_redirects=True, timeout=30)
r.raise_for_status()
```

**Two compounding problems:**

1. **`IDRE_BASE_URL` is not set anywhere in CDK** — `fetch_secrets.py` doesn't write it to `.env`, so on EC2 the bot keeps the localhost default. Every single known-path query will fail with `HTTPConnectionPool(host='127.0.0.1', port=3000)` and either fall through to derived (slower, less accurate, no authoritative IDRE data) or raise.
2. **`/api/dev/auto-login` is a DEV-ONLY endpoint.** Production IDRE will not expose it. `_auto_session()` runs unconditionally on first `IdreApiClient()` instantiation and calls `r.raise_for_status()` — so the moment any known-path query hits this code, `r.raise_for_status()` will raise on production IDRE, the harness catches and falls through to derived, and **all 12 known-path reports degrade to LLM-generated SQL through the staging DB.**

This was the exact failure mode in the smoke run: 10/12 known prompts router-classified correctly but the IDRE client hit `127.0.0.1` and bailed out to derived.

**What needs answering before deploy:**
- What's the actual IDRE staging URL the EC2 should hit?
- What's the auth mechanism for production IDRE? Cookie session? Bearer token in `Authorization` header? Per-user OAuth? The current code only knows how to handle the `/api/dev/auto-login` cookie flow.

No fix here — this needs a product decision + likely an `IdreApiClient` rewrite for production auth.

### C1 — Python 3.10+ syntax (`X | Y` union) in production code; EC2 runs Python 3.9

The user-data script (`stack.py:82`) installs Python via:
```bash
dnf install -y python3 python3-pip gcc unzip
```

On Amazon Linux 2023's stable `dnf` repo, `python3` resolves to **Python 3.9** as the default package. Newer Python is available but must be requested explicitly (`python3.11`, `python3.12`, …).

V10 production code uses **PEP 604 `X | Y` union syntax** introduced in Python 3.10:

| File | Line | Code |
|---|---|---|
| `agents/parameter_extractor.py` | 46 | `def extract_search_term(query: str) -> str \| None:` |
| `agents/router.py` | 19 | `report: str \| None = None` (dataclass field) |
| `agents/router.py` | 150 | `best: tuple[float, dict \| None] = (0.0, None)` |
| `tools/idre_tools.py` | 13-16 | 4 module-level `dict \| None` / `list \| None` annotations |

**Effect on deploy:** the first `import` of any of these modules raises `TypeError: unsupported operand type(s) for |` (in 3.9; the runtime evaluates the annotation at function-def time for the dataclass case). Systemd `streamlit.service` will fail to start; the user sees a broken EC2 instance with no UI.

**Fix:**
- **Option A (recommended):** explicitly install Python 3.11 in user-data:
  ```bash
  dnf install -y python3.11 python3.11-pip gcc unzip
  ```
  Then change every `python3` / `python3 -m venv` in the script to `python3.11`, and the venv shebang in `streamlit.service`'s `ExecStart`.
- **Option B:** rewrite the 7 union-syntax sites to `Optional[X]` / `Union[X, Y]` with `from typing import Optional, Union`. Less invasive to the CDK but spreads compatibility shims across the codebase.

Node 9 already required Python 3.9+ for `zoneinfo` (`agents/post_processor.py:63`), so we should standardize on 3.11 anyway.

### C2 — `chromadb` + `sentence-transformers` in `requirements.txt` but unused in V10

`requirements.txt` lines 7-8:
```
sentence-transformers
chromadb
```

These were used in V7 (RAG era). **V10 has zero `import` of either.** Verified by grep across `agents/`, `core/`, `tools/`, `utils/`, `app.py`, `harness_entrypoint.py` — no callers.

**Effect on deploy:**
- `sentence-transformers` pulls in `torch` (~800 MB), `transformers`, `scipy`, `huggingface-hub` — total install ~2 GB.
- `chromadb` pulls in `pulsar-client`, `onnxruntime`, `pyarrow`, several more — total ~600 MB.
- First-deploy pip install on a t3.medium (~2 vCPU, 4 GB RAM) takes **15-25 minutes** for these alone, vs ~3 minutes without them.
- The 30 GB EBS volume is enough but EC2 first-boot user-data has a 1-hour timeout — we're within budget but burning it.

**Fix:** delete both lines from `requirements.txt`. (The data/chroma_db exclude rules in `stack.py:25` can stay as defence in depth.)

---

## ⚠ Important (works but degrades or wastes resources)

### I1 — Asset upload exclude list misses ~80% of non-app content

`stack.py:14-32`'s exclude list doesn't filter:
- `tests/` — 13 test files, ~3 000 LOC
- `local/` — ~60 MB of planning docs / scripts / reports (not used at runtime)
- `.claude/` — Claude Code session artifacts
- `_*.py` — ad-hoc smoke/verify scripts (`_node6_pipeline_smoke.py`, `_verify_pw_search.py`)
- `IDRE_*.docx` — review reports
- `demo_test.log`, `update_package.zip` — build artifacts
- `analyze_db.py`, `audit_report_comparison.py`, `e2e_test.py`, `generate_doc.py` — dev tools

**Effect:** the S3-asset bundle is ~3× larger than necessary, slowing S3 upload + EC2 download. Bigger problem: the planning docs and tests get deployed to a public-facing EC2 host, leaking dev artifacts.

**Fix:** add to exclude list in `stack.py`:
```python
exclude=[
    # existing entries ...
    "tests", "local", ".claude",
    "_*.py", "IDRE_*.docx", "*.zip",
    "analyze_db.py", "audit_report_comparison.py",
    "e2e_test.py", "generate_doc.py",
    "demo_test.log",
]
```

### I2 — OpenTelemetry exporter floods stderr with retries when no collector is running

V10 added OTLP HTTP tracing (Node 3 + Node 4). The default exporter endpoint is `localhost:4318`. With no collector on the EC2 host, every span emit attempts retry. We saw this in local pytest runs:
> `Transient error HTTPConnectionPool(host='localhost', port=4318): Max retries exceeded ... Failed to export span batch due to timeout`

In production this generates ~500 KB/hr of journal output per running query, fills the systemd journal, and slows the process.

**Fix:** add `OTEL_SDK_DISABLED=true` to either the `[Service]` env block in `streamlit.service` (`stack.py:165-167`) or the `.env` file written by `fetch_secrets.py` (`stack.py:117-126`). The bot still emits spans into the noop tracer — no overhead — but no network calls happen. When you actually want tracing in prod, wire an OTLP collector (Grafana Tempo, etc.) and flip the flag back.

### I3 — `global-bundle.pem` deploy dependency is implicit

`fetch_secrets.py:124` writes `DB_SSL_CA=./global-bundle.pem` to `.env`. The PEM file lives at the repo root, so it's included in the S3 asset and unpacked to `<HOME>/app/global-bundle.pem`. **Works today** because no exclude rule strips `.pem`.

If a future exclude rule adds `*.pem` (a reasonable default to avoid leaking keys), DB connection breaks on next deploy with no obvious error. Worth adding an explicit allowlist-comment near the exclude list.

**Fix:** comment in `stack.py` exclude block:
```python
# DO NOT exclude *.pem — global-bundle.pem is the RDS SSL CA bundle.
```

### I4 — `data/` runtime files: what ships vs what regenerates

V10 writes several runtime state files into `data/`:
- `data/materialized_results/<hash>.json` — executor cache (TTL 1h)
- `data/query_frequency.json` — executor hit counter
- `data/error_knowledge_base.json` — debugger KB
- `data/saved_queries.json` — user-saved queries (the V9 store)
- `data/schema_snapshot.json`, `data/README.md` — newer Node 5 artifacts

The asset upload includes `data/` minus a few sub-paths (`chroma_db`, `confluence_cache`). On first deploy these JSONs get shipped (with whatever happens to be in dev). Production should start clean:

**Fix:** add to exclude list:
```python
"data/materialized_results", "data/query_frequency.json",
"data/error_knowledge_base.json", "data/saved_queries.json",
```
Or simpler: exclude `data/*.json` and `data/materialized_results`, then re-include just `data/README.md` and `data/schema_snapshot.json` (the read-only artifacts).

### I5 — `knowledge/v10/*.json` artifacts are untracked in git

```
?? knowledge/v10/cross_cutting_rules.json
?? knowledge/v10/enum_catalog.json
?? knowledge/v10/report_reference_cards.json
?? knowledge/v10/schema_catalog.json
```

The CDK asset upload reads from disk, so these will deploy fine **today** — but if anyone deploys from a fresh clone (CI/CD), git won't have them and the bot will crash on first query (`tools/idre_tools.py` opens `knowledge/v10/business_logic.json` etc.).

**Fix:** `git add knowledge/v10/*.json` and commit before any deploy. Or move the build-step into the EC2 user-data (run `local/scripts/build_knowledge/run_all.py` on boot) — that's the Phase 5 Design A direction, not Node 6.1 scope.

---

## ℹ Informational (minor / future polish)

### N1 — `fetch_secrets.py` env-var naming inconsistency

The secret-fetching script writes `Gemini_API_Key` (PascalCase-snakeish), `DB_HOST` (uppercase), `APP_PASSWORD` (uppercase). Pydantic's `case_sensitive: False` in `config/settings.py` makes this work, but the mixed casing is brittle. Future maintainers (or migration to non-pydantic config) will trip on it.

**Fix:** rewrite all keys as `UPPER_SNAKE_CASE` — `GEMINI_API_KEY`, `DB_HOST`, `APP_PASSWORD`. Functionally a no-op today.

### N2 — V10-specific env vars not surfaced in `fetch_secrets.py`

V10 introduced several env-controlled knobs:
- `V10_ROW_CAP` — executor row cap override (default 100 000)
- `V10_DISABLE_ROW_CAP` — test escape hatch
- `V10_AMBIGUITY_THRESHOLD` — ambiguity-scorer override
- `DB_READ_REPLICA_HOST` — executor read-replica routing
- `V10_BOT_ROOT` — (not yet used by anything; Node 6 considered then rejected this for `verify_sql_executes`)

None of these need to be set in production (all have safe defaults), but a deploy-time comment in the user-data script naming them helps ops.

### N2a — AWS account ID `822804284820` is HARDCODED — only works in that account

Three places:
- `cdk_deploy/app.py:6` — `env=cdk.Environment(account="<aws-account-id>", region="us-east-1")`
- `cdk_deploy/stack.py:46` — Secrets Manager ARN baked in: `arn:aws:secretsmanager:us-east-1:<aws-account-id>:secret:idre/reports-bot/secrets*`
- `cdk_deploy/cdk.context.json` — cached `vpc-1ab31667` lookup keyed against account 822804284820

**If the company AWS account is different**, deployment will:
- `cdk synth/deploy` will refuse to switch accounts without a `--profile` override AND a re-bootstrap.
- The IAM role's `secretsmanager:GetSecretValue` policy points at an ARN that doesn't exist in the target account → secret fetch fails on EC2 boot → systemd starts streamlit with no `.env` → bot fails to load settings.
- `vpc-from-lookup(is_default=true)` will succeed against the new account, but the **cached** VPC ID in `cdk.context.json` overrides the lookup → CDK uses `vpc-1ab31667` which doesn't exist → CloudFormation fails.

**Discovery only — no fix.** Before deploying to company AWS:
- Confirm company account ID; replace `"822804284820"` in `app.py` + `stack.py`.
- Confirm a secret named `idre/reports-bot/secrets` exists in the target account with at least the keys `gemini_api_key`, `db_password`, `app_password`.
- **Delete `cdk_deploy/cdk.context.json` so CDK re-runs the VPC lookup against the new account** (otherwise the cached vpc-1ab31667 wins).
- Confirm a default VPC exists in the target account in `us-east-1` (CDK relies on `is_default=true`).

### N2b — IAM role only grants Secrets Manager + SSM; no RDS / IDRE-API permissions

`stack.py:36-48` creates an EC2 role with:
- `AmazonSSMManagedInstanceCore` (SSM session manager access)
- `secretsmanager:GetSecretValue` on the bot's secret

**Missing for V10 production behaviour:**
- No `rds:*` permissions — but the bot connects via TCP to the RDS endpoint using DB credentials from the secret, so this is fine **provided** the RDS security group allows ingress from the EC2 security group.
- No outbound network restrictions defined on the security group (`allow_all_outbound=True` at line 53) — that's the right default.

**Discovery only:** verify that the company-account RDS instance has the EC2 security group (or its CIDR) in its allowed ingress rules. If not, every DB call from the bot will time out.

### N2c — `requirements.txt`'s `--extra-index-url` flag becomes pointless if `sentence-transformers` is removed

`stack.py:139-140`:
```
pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

This index is for fetching the CPU-only torch wheel, which `sentence-transformers` pulls in. If C2's fix is applied (drop chromadb + sentence-transformers), the flag is harmless dead-weight. If C2 is NOT applied, the flag is mandatory — otherwise pip downloads CUDA torch wheels (~2.5 GB) that won't even run on a non-GPU EC2.

**Discovery only:** keep this flag if chromadb stays; remove if it goes.

### N2d — Streamlit's `streamlit.service` venv path will break if Python version is renamed

`stack.py:158`:
```
ExecStart=<HOME>/app/venv/bin/python -m streamlit run app.py
```

The venv is created at line 137 via `python3 -m venv`. If C1's fix swaps to `python3.11`, this line also needs to change to `python3.11 -m venv <HOME>/app/venv`. The `<HOME>/app/venv/bin/python` path stays — `venv` creates that symlink regardless of source — but the venv must be created with the right Python.

**Discovery only:** coupled with C1.

### N2e — Streamlit UI (`app.py`) BYPASSES the router — known path is dead code at the UI layer

`app.py:465` and `app.py:820` both do:
```python
from core.orchestrator import run_query
result = run_query(prompt, ...)
```

`core.orchestrator.run_query` is the **derived-only** LangGraph pipeline. It does NOT call `agents.router.route(...)`. The router + known-path API call live in `harness_entrypoint.run_query_v10`, which the Streamlit app never invokes.

**Effect on deployment:** even after C0 (IDRE_BASE_URL + production auth) is solved, the EC2 Streamlit instance will still only ever exercise the 14-agent derived pipeline. All 12 known-path reports — `due-dates`, `outstanding-payments`, `case-balance`, etc. — are unreachable from the user-facing UI. They route correctly only when called via the harness entrypoint (which is what the smoke runner uses, and presumably what byte-equal-harness tests use).

**Discovery only:** the fix is roughly:
```python
# In app.py, replace:
from core.orchestrator import run_query
# with:
from harness_entrypoint import run_query_v10 as run_query
```
But the response shape differs between the two paths — the harness returns `{"data": ..., "router_decision": ..., "_v10_idre_status": ...}` for known and `{"data": ..., "sql": ..., "row_count": ..., "agent_trace": ...}` for derived. The app's current rendering code unpacks the derived shape; switching to `run_query_v10` requires the rendering to handle both shapes. Not a 1-line change in practice.

### N3 — Streamlit security posture

`stack.py:54`: `sg.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(8501), "Streamlit")` opens port 8501 to the world. V10 has the `APP_PASSWORD` gate but no rate-limiting, no HTTPS, no IP allow-list. Pre-existing in V9; not new in V10.

**Fix:** future hardening — put an ALB + ACM cert in front (HTTPS), restrict ingress to corporate IP ranges, or move behind an API Gateway with Cognito auth. Out of Node-6.1 scope but worth flagging.

### N4 — V9 vs V10 `cdk_deploy` byte-identical = config drift hidden

The CDK has not been updated since V9 (Apr 29). All V10-era changes — knowledge artifacts, OTEL deps, retired chromadb, Python version expectations — have accumulated unaddressed in deploy config.

**Fix:** treat the CDK as part of the V10 deepdive backlog. After C1-C2 + I1-I5 are in, bump `cdk.context.json` and re-test on a throwaway stack.

### N5 — EBS volume size + instance type — likely OK but tight

`stack.py:60`: `t3.medium` (2 vCPU, 4 GB RAM) with 30 GB EBS. With C2's chromadb removal, install size drops to ~3 GB and runtime memory stays comfortable. Without the chromadb removal: 4 GB RAM is tight when sentence-transformers tries to load embedding models, but since we don't actually load them, no real issue. **Recommend t3.medium stays.**

### N6 — `app.py` is a Streamlit frontend — wires into V10 entry?

Spot-check: `app.py:513` reads `result.get("formatted_response")` and `app.py:524-527` reads `query_explanation` / `proactive_suggestions` / `chart_config` — these are the response_formatter outputs we audited in Node 10. App.py expects V10 state shape. Looks compatible at a glance; full audit is out of Node-6.1 scope but worth queueing.

---

## Prioritized findings list (DISCOVERY ONLY — no fixes applied)

The list is ordered by deploy-blocking severity. Each item is a finding, not a change.

**Blockers that need product / ops decisions BEFORE fixes can even be designed:**

- **C0** — `IDRE_BASE_URL` defaults to `127.0.0.1:3000`, no env var written by CDK. `IdreApiClient._auto_session()` hits `/api/dev/auto-login` (dev-only endpoint) on every instantiation. Production needs: (a) the actual IDRE staging URL, and (b) a real auth mechanism since dev auto-login won't exist. **All 12 known-path reports will degrade to derived until this is answered.**
- **N2a** — Account ID `822804284820` hardcoded in 3 places + `cdk.context.json` caches a VPC ID from that account. Deploying to company AWS requires: confirm new account ID; replace literal; verify the `idre/reports-bot/secrets` secret exists in that account with required keys; delete `cdk_deploy/cdk.context.json` to force VPC re-lookup; confirm a default VPC exists in the target account.

**Will break startup on a clean EC2:**

- **C1** — `dnf install python3` resolves to Python 3.9 on AL2023 stable; V10 production code uses `X | Y` syntax (PEP 604, requires 3.10+) in `parameter_extractor.py`, `router.py`, `tools/idre_tools.py` (7 sites). First import raises `TypeError`. Need explicit `python3.11`.
- **C2** — `requirements.txt` includes `chromadb` + `sentence-transformers` which V10 doesn't use. Adds ~2.5 GB of unused torch + onnxruntime + arrow to the install. Adds ~15-25 min to first-boot user-data and risks exceeding the 1-hour timeout if the network is slow.

**Likely degradation but not blocking:**

- **I1** — Asset upload exclude list misses `tests/`, `local/`, `.claude/`, `_*.py`, `IDRE_*.docx`, `analyze_db.py`, `audit_report_comparison.py`, `e2e_test.py`, `generate_doc.py`, `*.zip`. Bloats S3 bundle ~3× + leaks planning docs to a publicly-accessible host.
- **I2** — OTLP exporter targets `localhost:4318` by default; with no collector running on EC2, every span attempt floods stderr → systemd journal. Set `OTEL_SDK_DISABLED=true` until a collector is wired.
- **I4** — `data/*.json` runtime files (query_frequency, materialized_results, error_knowledge_base, saved_queries) ship with whatever dev had on disk. Should be excluded so production starts clean.
- **I5** — `knowledge/v10/{schema_catalog,enum_catalog,report_reference_cards}.json` are untracked in git for ~5 days (since commit `4bf3f8b` introduced their consumer but the dev forgot `git add`). `cross_cutting_rules.json` is Node 4 work pending review. **The CDK asset upload reads from disk so the current dev machine deploys fine, but a fresh-clone deploy (CI/CD or new dev machine) will crash on first query.** Already detailed in the forensic write-up earlier in this conversation.

**Coupled / defensive:**

- **N2b** — IAM role lacks RDS network permissions (not needed — TCP from SG to SG is the channel). **Verify** company-account RDS allows ingress from the bot's EC2 security group.
- **N2c** — `--extra-index-url https://download.pytorch.org/whl/cpu` is mandatory IF chromadb stays (CPU torch wheels), harmless if it goes. Coupled to C2.
- **N2d** — `streamlit.service` ExecStart uses `<HOME>/app/venv/bin/python`. Path works regardless of the source Python, but the venv must be created with python3.11 if C1 is applied. Coupled to C1.
- **I3** — `global-bundle.pem` is implicitly required by DB connector. Worth a "don't exclude `*.pem`" comment in the asset exclude list as defence-in-depth.

**Future polish (not deploy-blocking):**

- **N1** — `Gemini_API_Key` mixed-case key in `fetch_secrets.py`; works via pydantic case-insensitive but brittle.
- **N3** — Streamlit on 8501 open to `0.0.0.0/0` with app-password gate only. Pre-existing in V9. Future: ALB + ACM + IP allowlist.
- **N4** — V9/V10 cdk_deploy is byte-identical = 4 weeks of V10 changes accumulated in deploy config.
- **N5** — `t3.medium` + 30 GB EBS is reasonable (more so if C2 goes through).
- **N6** — `app.py` is V10-shape compatible at a glance; full audit deferred.

---

## Per the current user instruction: NO FIXES APPLIED in this assessment

This document is discovery-only as requested. The deployment-blocking items C0, N2a, C1, C2 + the important degradations I1, I2, I4, I5 all need conscious decisions + edits before a deploy to company AWS will succeed. None of those edits have been made.

---

End of V10 CDK deploy assessment.
