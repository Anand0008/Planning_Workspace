# V10 CDK Deploy Preparation — Applied

**Date:** 2026-05-21
**Spec:** `local/docs/superpowers/specs/2026-05-21-cdk-deploy-v10-design.md`
**Plan:** `local/docs/superpowers/plans/2026-05-21-cdk-deploy-v10.md`
**Test count:** 251/251 (no test additions; baseline preserved).
**Status:** Ready for `make deploy` from `cdk_deploy_v10/`.

## What shipped

Three commits in the bot repo:
1. `1e27e38` refactor(sql_writer): unify Gemini model on gemini-3.1-pro-preview
2. `941e5a6` chore(deps): drop chromadb + sentence-transformers
3. (cdk folder commit) feat(cdk): add cdk_deploy_v10 for V10 deploy

Plus this trace doc.

## What's in cdk_deploy_v10/

- `app.py` — `cdk.App()` + `ReportsBotStack(account=<aws-account-id>, region=us-east-1, stack name=idre-reports-bot)`
- `stack.py` — V10-fixed: python3.11 install, refined excludes, no chromadb mkdir, `OTEL_SDK_DISABLED=true`, UPPER_SNAKE_CASE env keys
- `cdk.json` — minimal config; no cached VPC context
- `requirements.txt` — CDK Python deps (aws-cdk-lib + constructs)
- `.gitignore`, `README.md`, `Makefile`, `preflight.sh`

## Preflight result (run locally)

```
ok All .py files parse under Python 3.11
ok Tests passed (251/251)
ok requirements.txt resolves cleanly
Estimated asset bundle: ~2 MB
ok preflight passed -- ready to deploy
```

## Deploy command sequence

```bash
cd cdk_deploy_v10
bash preflight.sh
make bootstrap
make synth
make diff
make deploy
```

## Deferred (per spec §3)

- Persistent EBS for audit/feedback logs across instance replace
- CloudWatch Logs agent
- HTTPS / ALB / IP allowlist / rate limiting
- Snapshot folder (B) — built post-deploy via `make snapshot`

## Existing `cdk_deploy/` folder

Untouched. Kept as v9-era reference. A future cleanup pass can retire it.
