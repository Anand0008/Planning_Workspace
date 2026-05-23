# V10 CDK Deploy — Live to AWS

**Date:** 2026-05-21 (UTC 03:18)
**Stack:** `idre-reports-bot` (replaces v4/v5 lineage)
**Account / Region:** `822804284820` / `us-east-1`
**Resume target:** `local/docs/superpowers/reports/2026-05-21-session-handover.md`

## Outcome

- **AppUrl:** http://13.217.51.13:8501
- **InstanceId:** `i-069a6febf690527df`
- **PublicIp:** `13.217.51.13` (was different IP under v9 — bookmarks invalidated)
- **New SG:** `sg-056ee5a12606e66a4`
- **VPC / Subnet:** `vpc-1ab31667` (default) / `subnet-0bd1127bce1eb5a69`
- **Private IP:** `172.31.132.23` (inside `172.31.0.0/16` — covered by existing RDS ingress rule)
- **Deploy time:** 98s end-to-end (CFN), UserData ~5-6 min including pip install

## Sequence executed

```
preflight.sh          → 251/251 tests, py3.11 syntax ok, ~2MB bundle
cdk bootstrap         → no changes (already bootstrapped)
cdk synth             → idre-reports-bot.template.json produced
cdk diff              → IAM cosmetic; SG replace; EC2 may-be-replaced
cdk deploy --require-approval never  → ✅ success
```

CFN events (annotated):

| Time | Event | Note |
|---|---|---|
| 03:17:48 | UPDATE_IN_PROGRESS — IAM Policy | s3:GetObject*/GetBucket* alphabetical reorder |
| 03:17:49 | SG replace started | description bumped to "V10" forces new physical resource |
| 03:17:59 | SG complete | new SG `sg-056ee5a12606e66a4` |
| 03:18:06 | EC2 replace started | UserData rewrite forces new instance |
| 03:18:21 | EC2 launch complete | UserData runs async |
| 03:18:24 | DELETE_IN_PROGRESS — old EC2 | |
| 03:18:57 | DELETE_COMPLETE — old EC2 | old SG deleted too |
| 03:18:59 | Stack UPDATE_COMPLETE | |

## Verification (via SSM + curl)

| Check | Result |
|---|---|
| Streamlit `/_stcore/health` | HTTP 200 |
| `systemctl is-active streamlit` | `active` |
| Python version in venv | `3.11.15` |
| `.env` contents | All 8 keys present (`GEMINI_API_KEY`, `DB_*`, `APP_PASSWORD`, `OTEL_SDK_DISABLED`) |
| DB connectivity (`SELECT 1`) | `db_ok (1,)` against `idre_stage` cluster |
| Pip install errors | None — clean install of langchain 1.3.1, langgraph 1.2.0, streamlit 1.57.0, google-genai 1.75.0 |

RDS ingress: no manual SG addition required. The new EC2's private IP `172.31.132.23` is inside the VPC CIDR `172.31.0.0/16` allowlist that already exists on RDS SG `sg-0eb758940305b2aa0`.

## Live fix applied via SSM

UserData's systemd unit file was missing the `[Install]` section, so `systemctl enable streamlit` printed a "no installation config" warning and never created the `multi-user.target.wants/streamlit.service` symlink. Streamlit started via `systemctl start` but would NOT survive an instance reboot.

Patched on the live instance:

```
printf "\n[Install]\nWantedBy=multi-user.target\n" >> /etc/systemd/system/streamlit.service
systemctl daemon-reload
systemctl enable streamlit   → 'enabled', symlink created
```

Also committed the fix to `stack.py` for future deploys: commit `2c36a74` (`fix(cdk): add [Install] WantedBy=multi-user.target to streamlit unit`).

## Secret + env-var bugs found and fixed post-deploy

Two separate bugs surfaced when the user hit the bot URL and got "Gemini API key not found":

### Bug 1 — env-var case mismatch (introduced by V10 stack.py)
The bot reads `os.getenv("Gemini_API_Key")` (mixed case, `app.py:244,757`). The V10 prep changed `fetch_secrets` to write `GEMINI_API_KEY=<redacted>` (UPPER_SNAKE_CASE), so the bot silently failed the "key not found" gate even when the value was present. Linux env vars are case-sensitive.

**Fix:** stack.py reverted to writing `Gemini_API_Key=<redacted>` and `fetch_secrets` fallback default restored to v4/v5 semantics (`data.get('gemini_api_key', secret_str)` — covers the case where the secret is a plain-text key, not JSON). Commit `f5f5cc5`.

### Bug 2 — Secrets Manager content was malformed + placeholder
The secret string in `idre/reports-bot/secrets` (last changed 2026-04-01) was not valid JSON:
- Unquoted keys, unquoted values, looked like Python-dict-repr
- The `gemini_api_key` field was a literal placeholder string (not an `AIza*` key)
- The `db_password` field WAS a real password (which is why DB connect worked all along)

This means past v4/v5 AWS deploys probably never had end-to-end Gemini working from the cloud — the user was running locally with their own `.env` containing a real key.

**Fix:** `aws secretsmanager put-secret-value` with valid JSON containing the real Gemini key (user-provided). New version: `ce0928f0-5812-48b0-bc32-48d4d7732be4` (AWSCURRENT). Live `.env` on the EC2 was patched in place (rename `GEMINI_API_KEY` → `Gemini_API_Key`; value already real after the secret update + fetch_secrets re-run). Streamlit restarted clean.

### End-to-end verification
SSM-exec'd against the venv:
```python
client = genai.Client(api_key=os.getenv("Gemini_API_Key"))
resp = client.models.generate_content(model="gemini-3.1-pro-preview", contents="Reply with exactly the single word OK")
# → "OK"
```

The bot is now fully functional. The "Gemini API key not found" gate passes, and live Gemini calls succeed.

## Snapshot captured

Location: `local/deploy/2026-05-20-2156-v10-snapshot/` + `2026-05-20-2156-v10-snapshot.zip` (702 KB).

Contents:
- `cdk_deploy_v10/` — 8 files
- `bot/` — 79 files (excludes `data/audit_log.jsonl`, `data/feedback_log.jsonl`, `tests/`, `.git`, `.claude`, `local`, venvs, caches, `_*.py`, `*.docx`, `*.zip`)
- `DEPLOY_NOTES.md` — outcome record (PublicIp, InstanceId, fixes, concern)

Helper script that built it: `local/_snapshot_v10.py` (one-shot translation of the Makefile's rsync target to Windows).

## Bot repo commits this step

- `2c36a74` fix(cdk): add [Install] WantedBy=multi-user.target to streamlit unit

## Deferred (queued earlier; not done here)

- Persistent EBS for audit/feedback logs across instance replace
- CloudWatch Logs agent (currently systemd journal only)
- HTTPS / ALB / IP allowlist / Streamlit rate limiting
- Backfill of 560 existing audit entries with new reproducibility fields
- Raw LLM response capture per agent
- Log rotation
- Cleanup of legacy `cdk_deploy/` folder

## How to verify the live bot end-to-end (human-driven)

1. Open http://13.217.51.13:8501 in a browser
2. Enter `APP_PASSWORD=<redacted>` at the gate
3. Sidebar persona: MA
4. Run a prompt, e.g. `Show me the top 10 outstanding payments`
5. Confirm a response renders (will fail at the LLM step if the Gemini key is a placeholder — that's the diagnostic)
6. SSH/SSM in and check `<HOME>/app/data/audit_log.jsonl` accrues a new entry with the 12 reproducibility fields populated
