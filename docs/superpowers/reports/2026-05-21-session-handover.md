# V10 Session Handover — End of 2026-05-21

**Purpose:** Hand this session off cleanly for the next one. Captures exact state, what's done, what remains.

---

## Repos + branches

| | Path | HEAD | Notes |
|---|---|---|---|
| Bot | `<HOME>/Downloads/v10_reports_bot` | `a9b60ca` on `master` | Tests 251/251 |
| Planning | `<HOME>/Downloads/local` | `80cdb8a` on `main` | Spec + plan + trace docs |
| Memory | `~/.claude/projects/C--Users-anand-Downloads-local/memory/` | n/a (no repo) | Indexed via MEMORY.md |

Working tree on both repos is clean.

---

## What this session shipped (9 bot commits + 11 local commits)

### Bot repo (`a9b60ca..71c0db5`... wait, in chronological order):

1. `3f6567f` fix(response_formatter): skip empty SQL block
2. `d18f695` test(known-path-removal): pin run_query_v10 wrapper invariants
3. `e8ed8f4` feat(harness)!: gut known path — single derived-only wrapper
4. `d134824` test(known-path-removal): trim test_harness_entrypoint.py to wrapper
5. `5847868` chore(known-path-removal): delete router + IDRE client + 2 helpers
6. `dac0323` chore(known-path-removal): delete config/route_signatures.json
7. `268e34d` refactor(state)!: drop router_decision + idre_api_response from GraphState
8. `f59afc7` docs(known-path-removal): delete obsolete IDRE_INTEGRATION_*.md
9. `714a0fa` fix(sql_validator): allow UNION composition + WITH (CTE)
10. `48ce616` chore(smoke-runner): strip known-path modes
11. `15d4bf3` feat(state): surface tool_calls_log for audit + feedback capture
12. `104c5d1` feat(audit): capture full reproducibility context per run
13. `4c22c2e` feat(feedback): mirror AuditEvent's reproducibility field set
14. `1e27e38` refactor(sql_writer): unify Gemini model on gemini-3.1-pro-preview
15. `941e5a6` chore(deps): drop chromadb + sentence-transformers
16. `a9b60ca` feat(cdk): add cdk_deploy_v10 for V10 deploy

### Workstreams completed

- **Known-path removal** — bot is derived-only. Spec/plan/applied + 9 step trace docs.
- **SQL validator A1+B1 fix** — UNION composition + CTE accepted.
- **Persistent logging** — audit + feedback now capture every reproducibility field.
- **Gemini model unification** — all 7 LLM call sites use `gemini-3.1-pro-preview`.
- **CDK deploy V10 prep** — `cdk_deploy_v10/` folder ready; preflight green; deploy not yet executed.

### Memory entries added this session

- `project-known-path-removal`
- `project-persistent-logging`
- `project-cdk-deploy-v10-prep`

Plus `project-option-c-unify-and-idre-staging` marked SUPERSEDED. `MEMORY.md` index reflects all.

---

## Outstanding — what the next session picks up

### 1. Execute the AWS deploy

From `<HOME>/Downloads/v10_reports_bot/cdk_deploy_v10/`:

```bash
bash preflight.sh        # already verified green locally — re-run to confirm pre-deploy state
make bootstrap           # one-time per account/region; idempotent
make synth               # shows what'll be deployed
make diff                # diff against currently-deployed idre-reports-bot stack
make deploy              # cdk deploy --require-approval never
```

**Account:** `822804284820` · **Region:** `us-east-1` · **Stack:** `idre-reports-bot` (replaces v4/v5)
**Secrets Manager key:** `idre/reports-bot/secrets` (already exists from v4/v5)

Pre-deploy human-side checks (per `cdk_deploy_v10/README.md`):
1. `aws sts get-caller-identity` returns account `822804284820`
2. `cdk --version` works
3. RDS security group ingress allows the NEW EC2 SG (CDK creates a new SG per stack — may need manual add post-deploy if DB connection fails)

### 2. Post-deploy verification

- `curl http://${PublicIp}:8501/_stcore/health` → expect `"ok"`
- `make logs` → prints SSM Session Manager + `journalctl -u streamlit -f` command
- Sanity-check: visit the URL, complete APP_PASSWORD gate, run 1-2 prompts, confirm `audit_log.jsonl` accrues entries with the 12 new reproducibility fields populated

### 3. Capture snapshot

```bash
cd cdk_deploy_v10
make snapshot   # creates local/deploy/<TS>-v10-snapshot/ with frozen bot + cdk + DEPLOY_NOTES.md
```

Fill `DEPLOY_NOTES.md` manually with the actual PublicIp / InstanceId / deploy timestamp. Then:

```bash
cd ../../local/deploy
7z a -r <TS>-v10-snapshot.zip <TS>-v10-snapshot/
```

### 4. Optional — run the 10-15 prompt live smoke

The prompt list is in this session's earlier turn (5-prompt smoke result + the 15-prompt batch I prepared). Run via the live UI at `http://${PublicIp}:8501`, sidebar persona = MA.

### 5. Deferred (out of scope for this session, queued in spec §3)

- Persistent EBS for audit/feedback logs across instance replace (currently lost on each deploy)
- CloudWatch Logs agent (currently systemd journal only)
- HTTPS / ALB / IP allowlist / Streamlit rate limiting
- Backfill of 560 existing audit entries with the new reproducibility fields (currently forward-only)
- Raw LLM response capture per agent
- Log rotation (currently single growing JSONL files)
- Cleanup of the old `cdk_deploy/` folder (kept as v9-era reference)

---

## How to resume cleanly

Open a fresh Claude session in `<HOME>/Downloads/local/` and paste:

```
Continuing V10 session. Read in order:

1. local/docs/superpowers/reports/2026-05-21-session-handover.md (this file)
2. local/docs/superpowers/reports/2026-05-21-cdk-deploy-v10-applied.md
3. local/docs/superpowers/reports/2026-05-21-persistent-logging-applied.md
4. local/docs/superpowers/reports/2026-05-20-known-path-removal-applied.md

Memory entries auto-load. Key ones:
project-cdk-deploy-v10-prep, project-persistent-logging,
project-known-path-removal, feedback-dev-workflow-preferences,
feedback-observability.

Confirm state:
   cd <HOME>/Downloads/v10_reports_bot
   git log -1 --oneline   # expect: a9b60ca feat(cdk): add cdk_deploy_v10
   py -3.11 -m pytest tests/ -q   # expect: 251 passed
```

Then pick up at the deploy step.

End of handover.
