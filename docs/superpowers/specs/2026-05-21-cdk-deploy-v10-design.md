# V10 CDK Deploy Preparation — Design Spec

**Date:** 2026-05-21
**Status:** Approved (brainstorming complete)
**Working repo:** `<HOME>/Downloads/v10_reports_bot/`
**Starting commit:** HEAD of `master` (post persistent-logging; 251/251 tests)
**Target AWS account:** `822804284820`
**Target region:** `us-east-1`
**CFN stack name:** `idre-reports-bot` (deploys OVER existing v4/v5 stack — instance replaces, IP changes)
**Secrets Manager key:** `idre/reports-bot/secrets` (unchanged)

---

## 1. Motivation

Bring the V10 CDK deploy to a working state. The current `cdk_deploy/` folder is V9-vintage (byte-identical to v4/v5 patterns) and three failures will hit on `cdk deploy`:

1. **Python 3.9 vs 3.11** — Amazon Linux 2023 default `python3` is 3.9; V10 uses PEP 604 `X | Y` union syntax (TypeError on first import).
2. **Dead deps** — `chromadb` + `sentence-transformers` in `requirements.txt` haven't been imported since V7. 2.5 GB of wasted install pulls torch + onnxruntime + arrow; threatens the user-data 1-hour timeout.
3. **Stale exclude list** — ships tests, planning docs, smoke runners, runtime JSONLs to a public-ish EC2 host.

Plus: the assessment doc's I-series and N-series findings (OTEL noise, env-var casing, .pem allowlist comment).

Also requested as a precursor: unify all Gemini model references on `gemini-3.1-pro-preview`. One outlier in `agents/sql_writer.py:322`.

## 2. Goals

- Single one-line model unification: `gemini-2.5-pro` → `gemini-3.1-pro-preview` in `agents/sql_writer.py`.
- New folder `cdk_deploy_v10/` in the bot repo, side-by-side with existing `cdk_deploy/` (don't delete old; keep as reference).
- Cleaned `requirements.txt` (drop `chromadb` + `sentence-transformers`).
- User-data installs Python 3.11 explicitly; drops `--extra-index-url` pytorch pin.
- OTEL exporter disabled by default (`OTEL_SDK_DISABLED=true` in systemd Environment).
- Refined asset exclude list (tests/, local/, .claude/, _*.py, *.docx, data/*.jsonl, etc.).
- Pre-deploy verification script (`preflight.sh`) catches Python 3.11 syntax errors + runs the test suite + dry-runs `pip install` + estimates asset size before triggering `cdk deploy`.
- `Makefile` wrapper (`make bootstrap | synth | diff | deploy | logs | destroy | snapshot`).
- `README.md` with copy-paste deploy command sequence + manual preflight checklist (RDS SG ingress, AWS CLI configured, CDK bootstrapped).

## 3. Non-goals

- No edits to existing `cdk_deploy/` folder (frozen reference).
- No edits to project-root docs (`README.md`, `DEMO_GUIDE.md`, `docs/v10-architecture.html`).
- No persistent-EBS-volume work (audit/feedback logs lost on instance replace — acceptable for fresh v10 deploy; defer for post-deploy iteration).
- No CloudWatch Logs agent (systemd journal stays local; SSH + `journalctl -u streamlit -f` is enough).
- No security-hardening pass (HTTPS, ALB, IP allowlist, rate-limit — pre-existing concerns, deferred).
- No snapshot folder (B) build — that gets created AFTER successful deploy via `make snapshot`. Spec covers the Makefile target; not the deploy artifact.
- No cdk_deploy/ folder DELETE — keep as historical reference. A separate cleanup pass can retire it.
- No test addition for the model-name unification (it's a string-replace; existing tests use monkeypatch-stubbed LLMs so they don't care which model name is in production).

## 4. Final architecture

```
v10_reports_bot/
├── agents/
│   └── sql_writer.py            ← 1-line model name change
├── requirements.txt              ← drop chromadb + sentence-transformers
├── cdk_deploy/                   ← UNTOUCHED (v9-era; keep as reference)
└── cdk_deploy_v10/               ← NEW — working CDK folder
    ├── app.py                    # cdk.App() + stack instantiation
    ├── stack.py                  # ReportsBotStack with v10 fixes
    ├── cdk.json                  # CDK app config (no cached context)
    ├── requirements.txt          # CDK Python deps
    ├── .gitignore                # cdk.out/, __pycache__/, cdk.context.json
    ├── README.md                 # Deploy command sequence + prereqs
    ├── Makefile                  # bootstrap, synth, deploy, logs, snapshot
    └── preflight.sh              # Pre-deploy syntax/test/install check
```

Deploy flow (operator runs from `cdk_deploy_v10/`):

```
1. bash preflight.sh                  # validates Python 3.11 compatibility, runs 251 tests, dry-runs pip
2. make bootstrap                     # cdk bootstrap (one-time per account/region)
3. make synth                         # cdk synth — show what'll be deployed
4. make diff                          # diff against currently-deployed stack
5. make deploy                        # cdk deploy — replaces existing idre-reports-bot stack
6. make logs                          # SSH to new instance + tail journalctl
```

## 5. File-by-file changes

### 5.1 `agents/sql_writer.py` (1 line)

Line 322:
```python
model_name="gemini-2.5-pro",
```
→
```python
model_name="gemini-3.1-pro-preview",
```

Other 6 Gemini call sites already use the target model name (`agents/{debugger,clarification,context_loader,response_formatter}.py`). No additional edits.

### 5.2 `requirements.txt` (2 lines removed)

Drop:
```
chromadb
sentence-transformers
```

Keep everything else as-is.

### 5.3 `cdk_deploy_v10/stack.py` (NEW — based on `cdk_deploy/stack.py` with v10 fixes)

Same overall structure as `cdk_deploy/stack.py`: imports, `ReportsBotStack` class, S3 asset, IAM role, VPC, SG, EC2 instance, user-data, outputs. The deltas:

**Asset exclude list:**
```python
exclude=[
    # Secrets / local dev state
    ".env", ".env.*",
    # CDK
    "cdk_deploy", "cdk_deploy_v10", "cdk.out",
    # Version control + IDE
    ".git", ".gitignore", ".claude",
    # Caches + virtualenvs
    "__pycache__", "*.pyc", "venv", ".venv", ".pytest_cache",
    # Tests not needed at runtime
    "tests",
    # Planning / dev artifacts
    "local", "_*.py", "*.docx", "*.zip",
    "analyze_db.py", "audit_report_comparison.py", "e2e_test.py",
    "generate_doc.py", "_verify_pw_search.py",
    # Runtime-generated (rebuilt or excluded)
    "*.log", "*.jsonl",
    "data/materialized_results", "data/query_frequency.json",
    "data/error_knowledge_base.json", "data/saved_queries.json",
    "data/audit_log.jsonl", "data/feedback_log.jsonl",
    "data/anomaly_window.json", "data/correction_success_log.json",
    "data/confluence_cache",
    # Windows artifacts
    "Thumbs.db", "desktop.ini",
    # DO NOT exclude *.pem — global-bundle.pem is the RDS SSL CA
],
```

**User-data script** — same structure as v4/v5 with these deltas:
- `dnf install -y python3.11 python3.11-pip gcc unzip` (not `python3`)
- Every `python3` → `python3.11`, every `python3 -m venv` → `python3.11 -m venv`
- Drop `--extra-index-url https://download.pytorch.org/whl/cpu` (no pytorch)
- Drop `mkdir -p <HOME>/app/data/chroma_db` and `data/confluence_cache` (neither used)
- fetch_secrets writes env var keys in UPPER_SNAKE_CASE: `GEMINI_API_KEY`, `DB_HOST`, etc. (pydantic case-insensitive — works either way; cleaner this way)
- Systemd `[Service]` block adds: `Environment=OTEL_SDK_DISABLED=true` (silences exporter retry noise)

**IAM / VPC / SG / instance / outputs:** unchanged from v4/v5 (proven working).

### 5.4 `cdk_deploy_v10/app.py` (NEW — 6 lines)

```python
#!/usr/bin/env python
import aws_cdk as cdk
from stack import ReportsBotStack

app = cdk.App()
ReportsBotStack(app, "idre-reports-bot", env=cdk.Environment(account="<aws-account-id>", region="us-east-1"))
app.synth()
```

### 5.5 `cdk_deploy_v10/cdk.json` (NEW)

```json
{
  "app": "python app.py",
  "context": {
    "@aws-cdk/aws-iam:minimizePolicies": true
  }
}
```

No cached VPC context — let CDK re-resolve on first synth.

### 5.6 `cdk_deploy_v10/requirements.txt` (NEW — CDK Python deps)

```
aws-cdk-lib>=2.150.0
constructs>=10.0.0
```

### 5.7 `cdk_deploy_v10/.gitignore` (NEW)

```
cdk.out/
__pycache__/
*.pyc
cdk.context.json
.venv/
```

### 5.8 `cdk_deploy_v10/README.md` (NEW)

Concise operator handoff:
- Prereqs checklist (AWS CLI configured with credentials for account 822804284820, CDK CLI installed, `cdk bootstrap` already done in target account/region, RDS SG ingress allows EC2 SG)
- Deploy command sequence (`bash preflight.sh` → `make synth` → `make diff` → `make deploy`)
- Post-deploy verification (`curl http://${PublicIp}:8501/_stcore/health`, SSH + journalctl)
- Rollback: `cdk destroy` removes the stack; old data on the replaced instance is gone.

### 5.9 `cdk_deploy_v10/Makefile` (NEW)

Targets:
- `bootstrap` — `cdk bootstrap aws://822804284820/us-east-1`
- `synth` — `cdk synth`
- `diff` — `cdk diff`
- `deploy` — `cdk deploy --require-approval never`
- `destroy` — `cdk destroy --force`
- `logs` — Use AWS SSM Session Manager to connect to the instance and tail `journalctl -u streamlit -f`
- `snapshot` — Create `local/deploy/<timestamp>-v10-snapshot/` with frozen bot + cdk_deploy_v10 + DEPLOY_NOTES.md template. Operator fills DEPLOY_NOTES manually post-deploy with the actual IP/StackId/timestamp.

### 5.10 `cdk_deploy_v10/preflight.sh` (NEW)

Pre-deploy gate. Fails loudly if any check fails:
- Confirm `py -3.11 --version` returns 3.11.x
- Run `py -3.11 -m py_compile` over every `.py` file in `agents/`, `core/`, `state/`, `utils/`, `tools/`, `harness_entrypoint.py`, `app.py` — catches syntax errors the EC2 install will hit
- Run `py -3.11 -m pytest tests/ -q` — must show 251 passing
- Run `py -3.11 -m pip install --dry-run -r ../requirements.txt` — confirms requirements resolve cleanly
- Estimate asset bundle size (`du -sh ..` minus excludes) and warn if >50 MB
- Print green "✓ preflight passed — ready to deploy" or red "✗ FAILED" with details

---

## 6. Error handling

- `preflight.sh` exit-non-zero halts before any AWS call.
- Stack rollback: CloudFormation auto-rolls back on deploy failure. `cdk destroy` for manual takedown.
- EC2 user-data failure: SSH (via SSM Session Manager) into instance, inspect `/var/log/idre-setup.log`. Systemd `streamlit.service` won't start if `pip install` failed.
- Secrets Manager fetch failure: user-data exits non-zero, instance comes up without `.env`, Streamlit refuses to start (existing APP_PASSWORD guard).

## 7. Testing

The model-name change has no test (string replacement; LLM-using tests stub the model via monkeypatch).

CDK code is infrastructure; "test" is `cdk synth` succeeding without error. No pytest tests added.

`preflight.sh` IS the deploy-time test. Runs the 251-test suite + syntax + install dry-run.

## 8. Implementation order (preview — full sequencing comes from writing-plans)

1. Bot repo: flip `agents/sql_writer.py:322` model name; commit.
2. Bot repo: drop `chromadb` + `sentence-transformers` from `requirements.txt`; commit.
3. Bot repo: create `cdk_deploy_v10/` folder + 8 files (`app.py`, `stack.py`, `cdk.json`, `requirements.txt`, `.gitignore`, `README.md`, `Makefile`, `preflight.sh`); commit.
4. Run `bash cdk_deploy_v10/preflight.sh` locally — confirm all checks pass.
5. Optional: run `cdk synth` from `cdk_deploy_v10/` (needs CDK CLI installed; reports if synth is clean).
6. Trace docs in `local/docs/superpowers/reports/`.
7. Memory entry update.

Step 5 (`cdk synth`) is optional in the inline-execution plan because it requires CDK CLI which may not be on the machine. The plan will note it as a manual followup.

## 9. Migration / rollback

- Rollback the V10 prep: `git revert` the 3 commits (model-flip, requirements clean, cdk_deploy_v10 add).
- Rollback the AWS deploy: `cdk destroy` from `cdk_deploy_v10/`. Existing v4/v5 stack with name `idre-reports-bot` gets replaced — old stack is gone after deploy regardless.
- Filesystem rollback: `git checkout 4c22c2e -- .` returns to pre-this-change HEAD.

## 10. Open questions

None — confirmed:
- AWS account: <aws-account-id> ✓
- Stack name: `idre-reports-bot` (deploy over) ✓
- Model name: `gemini-3.1-pro-preview` (6 of 7 sites already there; 1 outlier to flip)

---

## 11. Memory entries to update after applied

- New: `project-cdk-deploy-v10-prep` — what shipped, deploy command sequence, deferred items.
- Update `feedback-dev-workflow-preferences` (if needed) with any new preferences surfaced during deploy.

---

End of design spec.
