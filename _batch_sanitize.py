"""Batch-sanitize all approved upload candidates.

For each source folder:
- sanitize → _clean_uploads/<name>/
- strict scan → must pass
- record per-folder stats

Produces _clean_uploads/_BATCH_SUMMARY.md
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DOWNLOADS = Path(r"<HOME>\Downloads")
CLEAN = DOWNLOADS / "_clean_uploads"
SANITIZER = Path(r"<HOME>\downloads\local\_github_sanitizer.py")

UPLOADS = [
    # IDRE Reports Bot lineage (10 — v6 already done)
    ("Reports Bot", "IDRE_Reports_Bot_Prototype"),
    ("reports_bot2", "IDRE_Reports_Bot_v2"),
    ("update4_reports_bot", "IDRE_Reports_Bot_v2_update4"),
    ("final idre reports bot", "IDRE_Reports_Bot_v2_final"),
    ("v7_reports_bot", "IDRE_Reports_Bot_V7"),
    ("v8_reports_bot", "IDRE_Reports_Bot_V8"),
    ("v9_reports_bot", "IDRE_Reports_Bot_V9"),
    ("v10_reports_bot", "IDRE_Reports_Bot_V10_full"),
    ("v10_reports_bot_backup", "IDRE_Reports_Bot_V10_backup"),
    ("main_backup", "IDRE_Reports_Bot_main_backup"),

    # Artoo / Agentic SDLC (9)
    ("Artoo-main", "Artoo"),
    ("Artoo_shareable", "Artoo_shareable"),
    ("FINAL IDRE Artoo Shareable", "Artoo_IDRE_final_shareable"),
    ("IDRE Artoo", "Artoo_IDRE_workspace"),
    ("agentic_sdlc_assistant_branded", "Agentic_SDLC_Assistant_branded"),
    ("agentic_sdlc_assistant-master", "Agentic_SDLC_Assistant"),
    ("agentic_sdlc_assistant-master (1)", "Agentic_SDLC_Assistant_alt"),
    ("SDLC", "SDLC_workspace"),
    ("<email>", "Artoo_EC2_backup"),
]


def run(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def sanitize_one(src_name: str, repo_name: str) -> dict:
    src = DOWNLOADS / src_name
    dst = CLEAN / src_name
    rec = {"src_name": src_name, "repo_name": repo_name, "ok": False, "notes": []}
    if not src.is_dir():
        rec["notes"].append(f"SOURCE MISSING: {src}")
        return rec

    # Clean prior
    if dst.exists():
        import shutil
        shutil.rmtree(dst, ignore_errors=True)

    # Sanitize
    rc, out = run(["py", "-3.11", str(SANITIZER), "sanitize", str(src)])
    if rc != 0:
        rec["notes"].append(f"sanitize failed (rc={rc})")
        rec["sanitize_out"] = out[-500:]
        return rec

    # Parse the output for counts
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("Files copied:"):
            rec["copied"] = int(s.split()[-1])
        elif s.startswith("Files deleted:"):
            rec["deleted"] = int(s.split()[-1])
        elif s.startswith("Files with scrubbed patterns:"):
            rec["scrubbed"] = int(s.split()[-1])
        elif s.startswith("Suspicious-name files kept:"):
            rec["suspicious"] = int(s.split()[-1])

    # Strict scan
    rc, out = run(["py", "-3.11", str(SANITIZER), "scan", str(dst), "--strict"])
    if rc != 0:
        rec["notes"].append(f"STRICT SCAN FAILED (rc={rc})")
        rec["scan_tail"] = out[-1000:]
        return rec

    # Total findings line
    for line in out.splitlines():
        if "Total findings:" in line:
            rec["findings"] = int(line.split(":")[-1].strip())

    rec["ok"] = rec.get("findings", -1) == 0

    # Size on disk
    try:
        total_bytes = sum(f.stat().st_size for f in dst.rglob("*") if f.is_file())
        rec["size_mb"] = round(total_bytes / (1024 * 1024), 1)
    except Exception:
        rec["size_mb"] = -1

    return rec


def main() -> int:
    CLEAN.mkdir(parents=True, exist_ok=True)
    records = []
    for src_name, repo_name in UPLOADS:
        print(f"\n--- {src_name} ---")
        rec = sanitize_one(src_name, repo_name)
        records.append(rec)
        status = "PASS" if rec["ok"] else "FAIL"
        print(f"  {status}  copied={rec.get('copied','?')} deleted={rec.get('deleted','?')} scrubbed={rec.get('scrubbed','?')} findings={rec.get('findings','?')} size={rec.get('size_mb','?')}MB")
        for n in rec.get("notes", []):
            print(f"  ! {n}")

    # Write summary
    lines = [
        "# Batch Sanitization Summary",
        "",
        f"**Sanitizer:** `local/_github_sanitizer.py`",
        f"**Rule:** `local/RULES_for_github.md`",
        "",
        "| Status | Source folder | Proposed repo | Files kept | Deleted | Scrubbed | Findings | Size |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in records:
        status = "PASS" if r["ok"] else "FAIL"
        lines.append(
            f"| {status} | `{r['src_name']}` | `{r['repo_name']}` "
            f"| {r.get('copied','?')} | {r.get('deleted','?')} | {r.get('scrubbed','?')} "
            f"| {r.get('findings','?')} | {r.get('size_mb','?')} MB |"
        )

    fails = [r for r in records if not r["ok"]]
    if fails:
        lines.append("")
        lines.append("## Failures requiring review")
        lines.append("")
        for r in fails:
            lines.append(f"### `{r['src_name']}`")
            for n in r.get("notes", []):
                lines.append(f"- {n}")
            if "scan_tail" in r:
                lines.append("")
                lines.append("Scan tail:")
                lines.append("```")
                lines.append(r["scan_tail"])
                lines.append("```")

    (CLEAN / "_BATCH_SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSummary: {CLEAN / '_BATCH_SUMMARY.md'}")
    print(f"Passed: {sum(1 for r in records if r['ok'])}/{len(records)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
