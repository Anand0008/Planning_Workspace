# RULES — Never Push To GitHub Without These Checks

**Authority:** This document is the standing rule. If it conflicts with a one-off ask, follow this. Owner: Anand.

**Permanent rule, no exceptions.** Every push to any GitHub repository (personal under `Anand0008`, work under `anandwankhade-sys`, the `OrchidSoftwareSolutions` org, or anywhere else) MUST pass these two gates:

1. **Provenance gate** — only push what we authored. Never push the customer / employer's product code.
2. **Sanitization gate** — zero PII, zero credentials, zero secrets, in any file, anywhere in the tree.

---

## Gate 1 — Provenance

### Things we authored (OK to push, after sanitization)
- **IDRE Reports Bot** — every version we built (`Reports Bot/`, `reports_bot2/`, `update4_reports_bot/`, `final idre reports bot/`, `v6_reports_bot/` → `v10_reports_bot/`, `v10_code/`, etc.). The bot is our code; the IDRE platform it queries is the company's.
- **Artoo / Agentic SDLC Assistant** — all variants (`Artoo-main/`, `Artoo_shareable/`, `FINAL IDRE Artoo Shareable/`, `IDRE Artoo/`, `agentic_sdlc_assistant_*`, `SDLC/`, `ec2-user@.../` deploy backup).
- **JMS bot / Orchid intake bot** — the chatbot/agent code WE wrote on top of Orchid's platform. NOT the platform itself.
- **Planning / docs / scripts we wrote** — `local/docs/`, `local/demo/`, helper scripts (`_*.py`), test harnesses, architecture diagrams, demo guides.

### Things we DID NOT author (NEVER push to our GitHub)
- **Orchid Software Solutions product code** — `orchid-master/` and `JMS/orchid/`, `JMS/latest intake bot code/`, `JMS/latest1/`, `JMS/latest2/`, `JMS/adityas-code/`. These are the company's product source. Pushing to a personal repo is exfiltration regardless of visibility.
- **IDRE platform / Telomere infrastructure code** — if it ever lands in Downloads (`idre-main*`, `idreAutomationSuite-main/`, `idre-kt-*`), it's not ours.
- **Any third-party repo we cloned for reference** — even with attribution, don't mirror it on our account.

**Gray-area rule:** If in doubt about who wrote something, ask the owner (Anand) before pushing. Default to "don't push."

---

## Gate 2 — Sanitization

Every file in every directory must be scanned before push. **No exceptions, no shortcuts, no "this one is fine."**

### Files that get DELETED outright (never copied)

| Pattern | Why |
|---|---|
| `.env`, `.env.*` (NOT `.env.example` if values are placeholders) | Credentials |
| `.git/` of the source folder | Old commits may include credential states |
| `.claude/` | Local Claude Code session state |
| `__pycache__/`, `*.pyc`, `.pytest_cache/` | Build artifacts |
| **`venv/`, `.venv/`, `env/`, `virtualenv/`, `qbt_venv/` — any python virtual environment** | Local deps. NEVER push. Hundreds of MB of third-party packages, can also include cached pip credentials. |
| Any directory containing `pyvenv.cfg` (regardless of its name) | That's a venv root — auto-prune |
| Any directory containing `Scripts/` + `Lib/` + `Include/` siblings | Python venv root signature on Windows — auto-prune |
| `node_modules/`, `.next/`, `.nuxt/`, `.cache/`, `.parcel-cache/`, `.turbo/` | JS / framework caches |
| `site-packages/` (wherever it appears) | Third-party python packages |
| `dist/`, `build/`, `out/`, `target/`, `cdk.out/` | Build artifacts; may have asset bundles with secrets |
| `*.log`, `*.jsonl` | Runtime logs almost always contain real prompts/user identities |
| `data/audit_log*`, `data/feedback_log*`, `data/error_knowledge_base*`, `data/clarification_history*`, `data/saved_queries*`, `data/query_frequency*`, `data/anomaly_window*`, `data/correction_success_log*`, `data/ambiguity_calibration*`, `data/schema_snapshot*` | Runtime state with real user data |
| `data/chroma_db/`, `data/materialized_results/`, `data/confluence_cache/` | Caches with real data |
| `id_rsa*`, `id_ed25519*`, `*.pem` (except RDS public CAs like `global-bundle.pem`) | SSH/TLS private keys |
| `*credentials*`, `*secrets*` files (filename-level) | Self-explanatory |
| `.npmrc`, `.pypirc`, `.gitconfig`, `.netrc` | Often have auth tokens |
| `*.docx`, `*.pdf` review docs (Architecture_Review, Code_Review, Audit, Implementation_Plan) | Internal-only artifacts |
| `*.zip`, `*.tar.gz`, `*.7z` of source | Likely include excluded paths inside |
| `.DS_Store`, `Thumbs.db`, `desktop.ini` | OS noise |
| `*_backup*`, `*_old*`, `*-backup*` files | Old states with possibly-not-sanitized content |

### Patterns that must NOT appear in any kept file

| Detector | Replacement |
|---|---|
| `AIzaSy[a-zA-Z0-9_-]{33}` (Gemini key) | `<GEMINI_API_KEY>` |
| `ghp_[a-zA-Z0-9]{36}` (GitHub classic PAT) | `<GITHUB_PAT>` |
| `github_pat_[a-zA-Z0-9_]{82,}` (GitHub fine-grained PAT) | `<GITHUB_PAT>` |
| `gho_[a-zA-Z0-9]{36}` (GitHub OAuth token) | `<GITHUB_OAUTH>` |
| `ghs_[a-zA-Z0-9]{36}` / `ghr_*` / `ghu_*` | `<GITHUB_TOKEN>` |
| `sk-[a-zA-Z0-9]{20,}` (OpenAI key) | `<OPENAI_API_KEY>` |
| `sk-ant-[a-zA-Z0-9_-]{20,}` (Anthropic key) | `<ANTHROPIC_API_KEY>` |
| `AKIA[0-9A-Z]{16}` (AWS access key) | `<AWS_ACCESS_KEY>` |
| `xox[abp]-[a-zA-Z0-9-]+` (Slack token) | `<SLACK_TOKEN>` |
| `[\w.+-]+@[\w-]+\.[\w.-]+` (email — except `noreply@*`, `example.com`, `<email>`-like placeholders) | `<email>` |
| `\b\d{3}[-.]?\d{3}[-.]?\d{4}\b` (US phone — except inside obvious test fixtures) | `<phone>` |
| `[a-z0-9-]+\.rds\.amazonaws\.com` (RDS endpoint) | `<rds-endpoint>` |
| 12-digit AWS account IDs in context (e.g. inside `aws://`, `arn:`, `account=`) | `<aws-account-id>` |
| `mysql://<user>:<password>@`, `postgres://<user>:<password>@`, `mongodb://<user>:<password>@` (connection strings with creds) | scheme + `<user>:<password>@<host>` |
| `password\s*=\s*["'](?!<).+["']` outside `.env.example` | `password = "<password>"` |
| `secret\s*=\s*["'](?!<).+["']` | `secret = "<secret>"` |
| `api_key\s*=\s*["'](?!<).+["']` | `api_key = "<api_key>"` |
| `token\s*=\s*["'](?!<).+["']` | `token = "<token>"` |
| Personal absolute paths (`C:\\Users\\anand`, `<HOME>`, `/Users/anand`) | `<HOME>` |
| Known user identities (Anand Wankhade, anandwankhade-sys, etc.) when embedded as data in audit-log-shaped JSON | `<user>` |

### How to apply

1. **Run `local/_github_sanitizer.py` against each source folder.** It produces a clean copy at `<HOME>\Downloads\_clean_uploads\<project_name>\` and writes a `_SANITIZATION_REPORT.md` next to it.
2. **Read the report.** It lists every file deleted (and why) plus every pattern scrubbed (line by line). If the report shows zero findings AND zero deletions of code files, the copy is ready.
3. **Re-run the scanner in `--strict` mode against the clean copy.** Must report `OK — 0 findings`. If anything is flagged, the sanitizer missed it; do not push.
4. **Only then `git init` + initial commit + push** the clean copy.

### Pre-push final checks (always)

- `find <clean_copy> -name ".env"` returns nothing (except `.env.example`)
- `find <clean_copy> -name "*.jsonl"` returns nothing
- `grep -r "AIza" <clean_copy>` returns nothing
- `grep -r "ghp_\|github_pat_\|gho_" <clean_copy>` returns nothing
- `grep -r "@gmail.com\|@anthropic.com" <clean_copy>` returns nothing (real emails)
- `grep -r ".rds.amazonaws.com" <clean_copy>` returns nothing

If ANY of these checks find anything, abort the push and re-sanitize.

---

## What to do if a push has already leaked

1. Make the repo **private** immediately (`gh repo edit <repo> --visibility private`)
2. **Rotate the credential** that leaked (cannot un-publish history; assume the secret is compromised)
3. Delete the repo OR rewrite history (`git filter-repo` / BFG) and force-push
4. Document the incident in `local/RULES_for_github.md` under a "past incidents" section

GitHub indexes pushes within seconds. Public exposure of a secret = treat it as immediately compromised.

---

## Quick reference — the "I'm about to push" checklist

```
[ ] I authored this code (or am explicitly allowed to redistribute it)
[ ] I ran _github_sanitizer.py against the source folder
[ ] The sanitization report shows no remaining findings
[ ] I re-ran the scanner against the clean copy and got "OK — 0 findings"
[ ] I confirmed there is no .env, .jsonl, .log, or audit data in the clean copy
[ ] I confirmed the AWS account ID, RDS endpoints, and personal email are not in any file
[ ] I am pushing the clean copy, not the source folder
```
