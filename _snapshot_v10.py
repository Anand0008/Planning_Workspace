"""One-shot snapshot script — mirrors cdk_deploy_v10/Makefile snapshot target on Windows.
Builds local/deploy/<TS>-v10-snapshot/{bot,cdk_deploy_v10,DEPLOY_NOTES.md}.
"""
from __future__ import annotations

import shutil
import sys
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path

BOT_ROOT = Path(r"<HOME>\Downloads\v10_reports_bot")
LOCAL_ROOT = Path(r"<HOME>\downloads\local")

CDK_EXCLUDES = {"__pycache__", ".venv", "cdk.out", "cdk.context.json"}
CDK_FILE_GLOBS = ["*.pyc"]

BOT_DIR_EXCLUDES = {
    "__pycache__", ".venv", "venv", ".pytest_cache",
    ".git", ".claude", "local", "tests", "cdk_deploy", "cdk_deploy_v10",
}
BOT_FILE_GLOBS = ["*.pyc", "_*.py", "*.docx", "*.zip"]
BOT_RELATIVE_FILE_EXCLUDES = {
    Path("data/audit_log.jsonl"),
    Path("data/feedback_log.jsonl"),
}


def copy_tree(src: Path, dst: Path, dir_excludes: set[str], file_globs: list[str],
              relative_file_excludes: set[Path] | None = None) -> int:
    """Copy src → dst, applying excludes. Returns file count."""
    relative_file_excludes = relative_file_excludes or set()
    count = 0
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if any(part in dir_excludes for part in rel.parts):
            continue
        if path.is_file():
            if any(fnmatch(path.name, g) for g in file_globs):
                continue
            if rel in relative_file_excludes:
                continue
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            count += 1
    return count


def main() -> int:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M")
    snap = LOCAL_ROOT / "deploy" / f"{ts}-v10-snapshot"
    snap.mkdir(parents=True, exist_ok=True)

    cdk_count = copy_tree(
        BOT_ROOT / "cdk_deploy_v10",
        snap / "cdk_deploy_v10",
        CDK_EXCLUDES, CDK_FILE_GLOBS,
    )
    bot_count = copy_tree(
        BOT_ROOT,
        snap / "bot",
        BOT_DIR_EXCLUDES, BOT_FILE_GLOBS, BOT_RELATIVE_FILE_EXCLUDES,
    )

    notes = snap / "DEPLOY_NOTES.md"
    notes.write_text(
        encoding="utf-8",
        data=f"""# V10 Deploy Snapshot

**Captured (UTC):** {ts}
**Stack:** idre-reports-bot
**Account:** 822804284820
**Region:** us-east-1

## Deploy outcome
- **PublicIp:** 13.217.51.13
- **AppUrl:** http://13.217.51.13:8501
- **InstanceId:** i-069a6febf690527df
- **SG-ID:** sg-056ee5a12606e66a4
- **VPC:** vpc-1ab31667 (default; private IP 172.31.132.23)
- **Deploy completed:** 2026-05-21 03:18:59 (CFN time)

## Post-deploy fixes applied via SSM
- Added `[Install] WantedBy=multi-user.target` to /etc/systemd/system/streamlit.service
  (UserData omitted it; without this systemd would not auto-start streamlit on reboot)

## Verification
- Streamlit /_stcore/health -> HTTP 200
- Python 3.11.15 on venv
- DB connectivity (SELECT 1) against idre_stage cluster -> OK
- All env keys present in <HOME>/app/.env

## Known concern
- GEMINI_API_KEY value starts with "your..." — looks like a placeholder, not an AIza* token.
  Bot will start but Gemini calls will fail at runtime. Investigate secret content in
  AWS Secrets Manager `idre/reports-bot/secrets`.

## Snapshot file counts
- cdk_deploy_v10/: {cdk_count} files
- bot/: {bot_count} files

## Re-deploy from snapshot
Copy ./bot/ + ./cdk_deploy_v10/ to a working dir, cd into cdk_deploy_v10/, run preflight.sh + cdk deploy.
"""
    )
    print(f"Snapshot ready at {snap}")
    print(f"cdk={cdk_count} files, bot={bot_count} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
