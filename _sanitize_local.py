"""Special-case sanitize for local/ (the planning workspace).

The local/ folder contains:
- our docs + planning + demo deliverables (UPLOAD)
- a clone of the IDRE Next.js platform under local/idre/ (NEVER UPLOAD — company code)
- a snapshot of the v10 bot under local/deploy/<date>/bot/ (NEVER UPLOAD — already its own repo)
- a snapshot of cdk_deploy_v10 (NEVER UPLOAD — infra; not authored by us alone)
- a copy of "final idre reports bot" under local/testing/ (NEVER UPLOAD — already its own repo)
- _clean_uploads/ if we run from inside (NEVER UPLOAD — sanitizer output)
- .git/ history (handled by sanitizer; we re-init fresh)

Approach:
1. Build a filtered intermediate copy at _clean_uploads/_local_pre/ that excludes
   the company / bot-code / output subtrees.
2. Run the regular sanitizer on the intermediate copy to scrub PII/credentials.
3. Strict scan the final clean copy.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path(r"<HOME>\downloads\local")
CLEAN_ROOT = Path(r"<HOME>\Downloads\_clean_uploads")
PRE = CLEAN_ROOT / "_local_pre"
FINAL_DST_NAME = "local_planning_workspace"
FINAL = CLEAN_ROOT / FINAL_DST_NAME
SANITIZER = Path(r"<HOME>\downloads\local\_github_sanitizer.py")

# Excluded subtrees (relative to SRC) — these are company code or already-uploaded code
EXCLUDE_REL_SUBTREES = [
    Path("idre"),                                        # IDRE Next.js company code
    Path("deploy"),                                      # bot snapshots
    Path("testing") / "final idre reports bot",          # bot snapshot
    Path("_clean_uploads"),                              # sanitizer outputs
    Path(".git"),
    Path(".claude"),
    Path(".pytest_cache"),
    Path("__pycache__"),
    Path("scripts") / "build_knowledge",                 # may have build artifacts
    # Big binary/data directories from testing/ that aren't planning content
    Path("testing") / "v10_harness" / "reports",
    Path("testing") / "ultimate_v2",
    Path("testing") / "ultimate_comparison",
    Path("testing") / "sql-compare" / "chrome-cdp-profile",
    Path("testing") / "sql-compare" / "sql-captures",
    Path("testing") / "sql-compare" / "__pycache__",
]

# Per-file exclusions (relative paths)
EXCLUDE_REL_FILES = [
    # We want to keep RULES_for_github.md but exclude these helpers
    # (the scripts that were authored to manipulate local content; keep _github_sanitizer.py + RULES)
]


def is_excluded(rel: Path) -> bool:
    for ex in EXCLUDE_REL_SUBTREES:
        try:
            rel.relative_to(ex)
            return True
        except ValueError:
            pass
        if rel == ex:
            return True
    if rel in EXCLUDE_REL_FILES:
        return True
    return False


def run(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    # Clean prior
    if PRE.exists():
        shutil.rmtree(PRE, ignore_errors=True)
    if FINAL.exists():
        shutil.rmtree(FINAL, ignore_errors=True)
    PRE.mkdir(parents=True)

    print(f"Stage 1 — filtered copy: {SRC} -> {PRE}")
    copied = 0
    skipped_dirs = 0
    skipped_files = 0
    for p in SRC.rglob("*"):
        if not p.is_file():
            continue
        try:
            rel = p.relative_to(SRC)
        except ValueError:
            continue
        if is_excluded(rel):
            skipped_files += 1
            continue
        # Skip if any parent path part is excluded
        skip = False
        for ex in EXCLUDE_REL_SUBTREES:
            try:
                rel.relative_to(ex)
                skip = True
                break
            except ValueError:
                continue
        if skip:
            skipped_files += 1
            continue
        target = PRE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        copied += 1

    print(f"  Copied: {copied}  Skipped (excluded subtree files): {skipped_files}")

    print(f"\nStage 2 — sanitize: {PRE} -> {FINAL}")
    rc, out = run(["py", "-3.11", str(SANITIZER), "sanitize", str(PRE), str(FINAL)])
    print(out.strip())
    if rc != 0:
        print("!! sanitize failed")
        return rc

    print(f"\nStage 3 — strict scan: {FINAL}")
    rc, out = run(["py", "-3.11", str(SANITIZER), "scan", str(FINAL), "--strict"])
    print(out.strip())
    if rc != 0:
        print("!! strict scan failed")
        return rc

    # Cleanup intermediate
    shutil.rmtree(PRE, ignore_errors=True)
    print(f"\n  local/ sanitized cleanly -> {FINAL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
