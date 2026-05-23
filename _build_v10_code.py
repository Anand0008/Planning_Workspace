"""Build a sanitized copy of v10_reports_bot/ → v10_code/ for the new Orchid repo.

Strict allow-list approach: copy ONLY paths in COPY_PATHS; skip everything else.
Strips PII, credentials, runtime state, dev docs, dev tools, build artifacts.

Output: C:\\Users\\anand\\Downloads\\v10_code\\ + an inventory report.
"""
from __future__ import annotations

import shutil
import sys
from fnmatch import fnmatch
from pathlib import Path

SRC = Path(r"<HOME>\Downloads\v10_reports_bot")
DST = Path(r"<HOME>\Downloads\v10_code")

# Files copied verbatim (single files at SRC root)
COPY_FILES = [
    "app.py",
    "harness_entrypoint.py",
    "tracing.py",
    "requirements.txt",
    "schema_catalog.json",
    "global-bundle.pem",
]

# Directories copied recursively (with their own exclusion sub-rules)
COPY_DIRS = [
    "agents",
    "config",
    "core",
    "db",
    "knowledge",
    "state",
    "tools",
    "utils",
    "tests",
]

# Sub-exclusions applied inside copied dirs (any path part matching → skip)
DIR_EXCLUDES = {
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
}
FILE_GLOB_EXCLUDES = [
    "*.pyc",
]

# Inside the data/ directory of the SOURCE, only README.md is whitelisted into the copy.
# Everything else under data/ is runtime state (audit log, feedback log, error KB, etc.)
# and is excluded.
DATA_KEEP = {"README.md"}


def copy_tree_filtered(src_dir: Path, dst_dir: Path) -> tuple[int, list[str]]:
    """Recursive copy. Returns (file_count, list_of_relative_paths)."""
    files_copied = []
    for src_file in src_dir.rglob("*"):
        if not src_file.is_file():
            continue
        rel = src_file.relative_to(src_dir)
        # exclude directories
        if any(part in DIR_EXCLUDES for part in rel.parts):
            continue
        # exclude file globs
        if any(fnmatch(src_file.name, g) for g in FILE_GLOB_EXCLUDES):
            continue
        target = dst_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, target)
        files_copied.append(str(rel))
    return len(files_copied), files_copied


def main() -> int:
    if DST.exists():
        print(f"!! Destination {DST} already exists. Aborting.")
        print("   Delete it manually first if you want to rebuild.")
        return 1

    DST.mkdir(parents=True)

    total = 0
    inventory: list[tuple[str, int]] = []
    all_paths: list[str] = []

    # Single files at root
    for fname in COPY_FILES:
        src = SRC / fname
        if not src.exists():
            print(f"!! Missing source file: {fname} — skipped")
            continue
        shutil.copy2(src, DST / fname)
        total += 1
        all_paths.append(fname)

    inventory.append(("root files", len(COPY_FILES)))

    # Recursive dirs
    for d in COPY_DIRS:
        src = SRC / d
        if not src.exists():
            print(f"!! Missing source dir: {d} — skipped")
            inventory.append((d, 0))
            continue
        count, paths = copy_tree_filtered(src, DST / d)
        total += count
        inventory.append((d, count))
        all_paths.extend(f"{d}/{p}" for p in paths)

    # Special-case: data/ — keep only the whitelisted README.md (if present)
    src_data = SRC / "data"
    if src_data.exists():
        kept = 0
        for fname in DATA_KEEP:
            sf = src_data / fname
            if sf.is_file():
                target = DST / "data" / fname
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sf, target)
                total += 1
                kept += 1
                all_paths.append(f"data/{fname}")
        inventory.append(("data (whitelist only)", kept))
    else:
        inventory.append(("data", 0))

    # Write a fresh .gitignore + .env.example
    gitignore = """# secrets and runtime state — never commit
.env
.env.*
!.env.example
*.env
data/audit_log.jsonl
data/feedback_log.jsonl
data/error_knowledge_base.json
data/query_frequency.json
data/anomaly_window.json
data/saved_queries.json
data/clarification_history.json
data/ambiguity_calibration.jsonl
data/schema_snapshot.json
data/chroma_db/
data/materialized_results/
data/correction_success_log.json

# Python
__pycache__/
*.pyc
*.pyo
.venv/
venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/

# IDE
.vscode/
.idea/
.claude/

# OS
Thumbs.db
.DS_Store

# Build artifacts
*.zip
*.docx
*.log
"""
    (DST / ".gitignore").write_text(gitignore, encoding="utf-8")
    all_paths.append(".gitignore")
    total += 1

    env_example = """# Required at runtime
Gemini_API_Key=<redacted>
APP_PASSWORD=<redacted>

# Database (read-only role)
DB_HOST=your.rds.endpoint
DB_PORT=3306
DB_NAME=your_db_name
DB_USER=your_read_only_user
DB_PASSWORD=<redacted>
DB_SSL_CA=./global-bundle.pem

# Optional
OTEL_SDK_DISABLED=true
V10_OTEL_ENABLED=0
V10_ROW_CAP=100000
V10_DISABLE_ROW_CAP=0
V10_AMBIGUITY_THRESHOLD=0.30
# DB_READ_REPLICA_HOST=your.read-replica.rds.endpoint
"""
    (DST / ".env.example").write_text(env_example, encoding="utf-8")
    all_paths.append(".env.example")
    total += 1

    readme = """# IDRE Reports Bot V10

Natural-language interface to the IDRE dispute resolution platform's case, payment, and arbitration data. Staff ask a question in plain English; a 14-agent LangGraph pipeline generates safe SQL against the IDRE database and returns a verified answer.

## Architecture in one paragraph

`harness_entrypoint.run_query_v10` → `core.orchestrator.run_query` compiles a LangGraph state machine over a typed `GraphState`. Flow: `context_loader` → (optional `feedback_injector`) → `ambiguity_scorer` → `clarification_agent` → parallel(`schema_mapper`, `platform_context`) → `schema_verifier` → `sql_writer` (Gemini 3.1 Pro Preview + 7 MCP tools, mandatory `verify_sql_executes` EXPLAIN gate) → `sql_validator` → `executor` → `post_processor` → `response_formatter` → `output_formatter` → `audit_trail`. Errors funnel through `debugger` → `increment_retry` → back to `sql_writer`, capped at `MAX_RETRIES=3`.

## Run locally

```bash
python3.11 -m venv venv
source venv/bin/activate     # or venv\\Scripts\\activate on Windows
pip install -r requirements.txt
cp .env.example .env
# fill in .env values (Gemini API key, DB credentials)
streamlit run app.py
```

Open http://127.0.0.1:8501 in a browser.

## Code layout

| Path | Purpose |
|---|---|
| `app.py` | Streamlit UI (login, persona selector, query input, feedback panel) |
| `harness_entrypoint.py` | Public entry: `run_query_v10(prompt, ...)` |
| `core/orchestrator.py` | LangGraph state machine + conditional routing |
| `agents/` | The 14 functional agents |
| `tools/idre_tools.py` | 7 MCP tools the SQL Writer calls |
| `state/context.py` | `GraphState` TypedDict + `AuditEvent` dataclass |
| `utils/` | Audit writer, feedback store, query cache, glossary matcher, etc. |
| `config/` | `business_glossary.json`, `business_rules.json`, `access_control.json` |
| `knowledge/v10/` | Build-time generated: `schema_catalog.json` (also at repo root), `enum_catalog.json`, `business_logic.json`, `cross_cutting_rules.json`, `manifest.json` |
| `knowledge/data/` | `report_reference_cards.json` (per-report ground truth) |
| `db/connector.py` | SQLAlchemy + mysql-connector connection (read-only) |
| `tracing.py` | OpenTelemetry tracer (no-op when `OTEL_SDK_DISABLED=true`) |
| `tests/` | 251 unit tests across the 14 agents + utils |

## Env vars

See `.env.example`. Required: `Gemini_API_Key`, `APP_PASSWORD`, `DB_*`. Optional V10-specific knobs prefixed with `V10_*` and `OTEL_*`.

## Tests

```bash
python -m pytest tests/ -q
```

Expect 251 passed.

## What V10 retired vs V8/V9

- V7's ChromaDB + embeddings (schema_mapper is now pure BM25 + intent regex)
- V8's orphaned `schema_context` + `platform_context` (V10 Node 4 reconnected them via XML blocks in the SQL Writer's user message)
- V9's `idre_verifier` runtime API comparison (added only +1.5% accuracy for substantial overhead; replaced by a build-time test harness)
- V9's known-path / IDRE HTTP client (single derived-only path now)
"""
    (DST / "README.md").write_text(readme, encoding="utf-8")
    all_paths.append("README.md")
    total += 1

    # Final inventory report
    print(f"\n=== v10_code copy complete: {total} files at {DST} ===\n")
    print("Per-directory file counts:")
    for label, n in inventory:
        print(f"  {label:30s} {n:>5d}")
    print(f"  {'.gitignore + .env.example + README.md':30s} {3:>5d}")
    print()
    print(f"Inventory written to: {DST / '_COPY_INVENTORY.txt'}")

    inv_lines = [f"v10_code build inventory — {total} files\n"]
    for label, n in inventory:
        inv_lines.append(f"{label:30s} {n:>5d}\n")
    inv_lines.append(f"\n--- all files copied ---\n")
    for p in sorted(all_paths):
        inv_lines.append(p + "\n")
    (DST / "_COPY_INVENTORY.txt").write_text("".join(inv_lines), encoding="utf-8")

    return 0


if __name__ == "__main__":
    sys.exit(main())
