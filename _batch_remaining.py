"""Sanitize the folders that the prior batch could not finish or failed with venv contamination.
Uses the venv-pruning-aware sanitizer."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

DOWNLOADS = Path(r"<HOME>\Downloads")
CLEAN = DOWNLOADS / "_clean_uploads"
SANITIZER = Path(r"<HOME>\downloads\local\_github_sanitizer.py")

REMAINING = [
    "Artoo-main",
    "IDRE Artoo",
    "agentic_sdlc_assistant-master",
    "agentic_sdlc_assistant(1)",   # the (1) has NO space per filesystem
    "SDLC",
]
# The actual filename for the "(1)" folder is `agentic_sdlc_assistant-master(1)`
REMAINING = [
    "Artoo-main",
    "IDRE Artoo",
    "agentic_sdlc_assistant-master",
    "agentic_sdlc_assistant-master(1)",
    "SDLC",
]


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def safe_print(s):
    try:
        print(s)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((s + "\n").encode("utf-8", errors="replace"))


def main():
    for src_name in REMAINING:
        src = DOWNLOADS / src_name
        dst = CLEAN / src_name
        safe_print(f"\n=== {src_name} ===")
        if not src.is_dir():
            safe_print("  SOURCE MISSING")
            continue
        if dst.exists():
            import shutil
            shutil.rmtree(dst, ignore_errors=True)

        t0 = time.time()
        rc, out = run(["py", "-3.11", str(SANITIZER), "sanitize", str(src)])
        dur = time.time() - t0
        if rc != 0:
            safe_print(f"  SANITIZE FAIL rc={rc} in {dur:.1f}s")
            safe_print(out[-500:])
            continue
        for line in out.splitlines():
            s = line.strip()
            if s.startswith(("Files copied:", "Files deleted:", "Files with", "Suspicious-name")):
                safe_print(f"  {s}")
        safe_print(f"  Sanitize time: {dur:.1f}s")

        t0 = time.time()
        rc, out = run(["py", "-3.11", str(SANITIZER), "scan", str(dst), "--strict"])
        dur = time.time() - t0
        if rc != 0:
            safe_print(f"  STRICT SCAN FAIL rc={rc} in {dur:.1f}s")
            safe_print(out[-1000:])
            continue
        for line in out.splitlines():
            if "Total findings:" in line:
                safe_print(f"  {line.strip()}")
        safe_print(f"  Strict scan time: {dur:.1f}s")

    return 0


if __name__ == "__main__":
    sys.exit(main())
