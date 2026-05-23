"""GitHub upload sanitizer + scanner.

Two operations:

  python _github_sanitizer.py sanitize <SRC> [<DST>]
      Produces a clean copy at <DST> (default: <HOME>/Downloads/_clean_uploads/<src_name>)
      Deletes obvious credential files; scrubs detected patterns inline.
      Writes <DST>/_SANITIZATION_REPORT.md.

  python _github_sanitizer.py scan <PATH> [--strict]
      Reports detected credentials/PII in every file.
      With --strict, exit 1 on any finding (use this as the pre-push gate).
      No file changes.

Governing rules: local/RULES_for_github.md.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from collections import defaultdict
from fnmatch import fnmatch
from pathlib import Path

# ---------------------------------------------------------------- file-level deletes

DELETE_EXACT_NAMES = {
    ".env",
    ".env.backup",
    ".env.bak",
    ".env.local",
    ".env.development",
    ".env.production",
    ".env.staging",
    ".env.txt",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    # IDRE bot runtime state
    "audit_log.jsonl",
    "feedback_log.jsonl",
    "error_knowledge_base.json",
    "clarification_history.json",
    "saved_queries.json",
    "query_frequency.json",
    "anomaly_window.json",
    "correction_success_log.json",
    "ambiguity_calibration.jsonl",
    "schema_snapshot.json",
    "demo_test.log",
    "cdk.context.json",        # CDK auto-discovered account/VPC/region info
}

DELETE_FILE_GLOBS = [
    ".env.*",          # any other env variants
    "*.pyc",
    "*.pyo",
    "*.log",
    "id_rsa*",
    "id_ed25519*",
    "id_ecdsa*",
    "*.ppk",
    # known internal review docs
    "*Audit_Findings*.md",
    "*Architecture_Review*.docx",
    "*Code_Review*.docx",
    "*Fresh_Review*.docx",
    "*IMPLEMENTATION_PLAN*.md",
    "demo_test.*",
]

# .env.example is preserved if it has placeholder-only values; .env.example with real
# values would still match a pattern scrub.
KEEP_NAMES = {".env.example", ".gitignore", "global-bundle.pem"}

DELETE_DIR_NAMES = {
    ".git",                # we'll re-init
    ".claude",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    # Python virtual environments — every common name
    "venv", ".venv", "env", ".env-py", "virtualenv",
    "qbt_venv",
    # Build / dist
    "dist", "build", "out", "target", "cdk.out",
    # Common cache / runtime
    "selenium_chrome_profile",
    "chroma_db", "materialized_results", "confluence_cache",
    # Python packaging artifacts
    "site-packages",
    # Next.js / JS
    ".next", ".nuxt", ".cache", ".parcel-cache", ".turbo",
}

# Files whose presence in a directory marks that directory as a venv / build artifact.
# When we see one of these, the ENTIRE containing directory is skipped.
VENV_MARKER_FILES = {
    "pyvenv.cfg",          # python -m venv
    "package-lock.json",   # NOT a venv marker by itself — see exclusion below
}
# Only pyvenv.cfg is treated as a venv marker. package-lock.json is just a node project file.
VENV_MARKERS = {"pyvenv.cfg"}

# *.pem files: only the AWS public RDS CA is allowlisted.
PEM_ALLOWLIST = {"global-bundle.pem"}

# Suspicious filename substrings (case-insensitive). Match on full path part.
SUSPICIOUS_FILENAME_PARTS = [
    "credentials",
    "secret",
    "passwd",
    "password",
    ".pem",         # caught + allowlisted above
    "private_key",
    "id_rsa",
    "_token",
]


# ---------------------------------------------------------------- content patterns

# (label, regex, replacement)
PATTERNS = [
    ("GEMINI_API_KEY", re.compile(r"AIzaSy[A-Za-z0-9_\-]{33}"), "<GEMINI_API_KEY>"),
    ("GITHUB_PAT_CLASSIC", re.compile(r"ghp_[A-Za-z0-9]{36}"), "<GITHUB_PAT>"),
    ("GITHUB_PAT_FINEGRAINED", re.compile(r"github_pat_[A-Za-z0-9_]{82,}"), "<GITHUB_PAT>"),
    ("GITHUB_OAUTH", re.compile(r"gho_[A-Za-z0-9]{36}"), "<GITHUB_OAUTH>"),
    ("GITHUB_OTHER_TOKEN", re.compile(r"gh[srua]_[A-Za-z0-9]{36}"), "<GITHUB_TOKEN>"),
    ("OPENAI_API_KEY", re.compile(r"sk-(?!ant-)[A-Za-z0-9_\-]{20,}"), "<OPENAI_API_KEY>"),
    ("ANTHROPIC_API_KEY", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"), "<ANTHROPIC_API_KEY>"),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<AWS_ACCESS_KEY>"),
    ("SLACK_TOKEN", re.compile(r"xox[abpors]-[A-Za-z0-9\-]+"), "<SLACK_TOKEN>"),
    # AWS-related infrastructure
    ("RDS_ENDPOINT", re.compile(r"[a-z0-9\-]+\.(?:cluster-)?[a-z0-9]+\.[a-z0-9\-]+\.rds\.amazonaws\.com"), "<rds-endpoint>"),
    ("AWS_ARN_ACCOUNT", re.compile(r"arn:aws:[a-z0-9\-]+:[a-z0-9\-]*:(\d{12}):"), lambda m: m.group(0).replace(m.group(1), "<aws-account-id>")),
    ("AWS_ACCOUNT_ID_KWARG", re.compile(r"""(\w*[Aa]ccount(?:[Ii]d)?\w*|aws_account_id|AwsAccount)\s*[:=]\s*["']?(?!<)(\d{12})["']?""", re.IGNORECASE), lambda m: m.group(0).replace(m.group(2), "<aws-account-id>")),
    ("AWS_ACCOUNT_ID_BARE", re.compile(r"\bs3://(\d{12})[\-_a-z0-9]+"), lambda m: m.group(0).replace(m.group(1), "<aws-account-id>")),
    # Connection strings
    ("MYSQL_URL_CRED", re.compile(r"(mysql(?:\+[a-z]+)?)://(?!<user>:<password>@)([^/:@\s]+):([^/@\s]+)@"), r"\1://<user>:<password>@"),
    ("POSTGRES_URL_CRED", re.compile(r"(postgres(?:ql)?(?:\+[a-z]+)?)://(?!<user>:<password>@)([^/:@\s]+):([^/@\s]+)@"), r"\1://<user>:<password>@"),
    ("MONGO_URL_CRED", re.compile(r"(mongodb(?:\+srv)?)://(?!<user>:<password>@)([^/:@\s]+):([^/@\s]+)@"), r"\1://<user>:<password>@"),
    # PII
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "<email>"),
    # Personal absolute paths
    ("PERSONAL_PATH_WIN", re.compile(r"[A-Za-z]:[\\/]Users[\\/][A-Za-z0-9_\-]+"), "<HOME>"),
    ("PERSONAL_PATH_NIX", re.compile(r"/home/[A-Za-z0-9_\-]+"), "<HOME>"),
    # Hardcoded password/secret assignments
    ("PASSWORD_ASSIGN", re.compile(r"""(?P<key>\w*[_\-]?(?:password|passwd|pwd))(?P<sep>\s*[:=]\s*)["'](?P<val>(?!<)[^"']{3,})["']""", re.IGNORECASE), r'\g<key>\g<sep>"<password>"'),
    ("SECRET_ASSIGN", re.compile(r"""(?P<key>\w*[_\-]?secret(?:_key)?)(?P<sep>\s*[:=]\s*)["'](?P<val>(?!<)[^"']{3,})["']""", re.IGNORECASE), r'\g<key>\g<sep>"<secret>"'),
    ("API_KEY_ASSIGN", re.compile(r"""(?P<key>\w*[_\-]?api[_\-]?key)(?P<sep>\s*[:=]\s*)["'](?P<val>(?!<)[^"']{8,})["']""", re.IGNORECASE), r'\g<key>\g<sep>"<api_key>"'),
    ("TOKEN_ASSIGN", re.compile(r"""(?P<key>\w*[_\-]?(?:auth_)?token)(?P<sep>\s*[:=]\s*)["'](?P<val>(?!<)[^"']{8,})["']""", re.IGNORECASE), r'\g<key>\g<sep>"<token>"'),
    # Env-style (no quotes). Detects e.g. DB_PASSWORD=<redacted> API_KEY=<redacted> in any text — even inside markdown code-spans
    ("ENV_STYLE_SECRET", re.compile(r"\b(?P<key>(?:[A-Za-z][A-Za-z0-9_]*_)?(?:PASSWORD|PASSWD|SECRET|API_KEY|TOKEN|PAT|PRIVATE_KEY|AUTH|Gemini_API_Key|GEMINI_API_KEY))(?P<sep>\s*=\s*)(?P<val>(?!<)[^\s<>\"'`]+)"), r'\g<key>\g<sep><redacted>'),
]

# Email allowlist — these are not "real" emails for our purposes.
EMAIL_WHITELIST_RE = re.compile(
    r"(?:noreply@|@example\.com|@anthropic\.com|@test\.|@localhost|@github\.com)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- file decisions

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg",
    ".pdf", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt",
    ".zip", ".tar", ".gz", ".7z", ".rar", ".exe", ".dll", ".so",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".mp3", ".mp4", ".avi", ".mov", ".webm",
    ".pkl", ".db", ".sqlite", ".sqlite3",
}

# Binary files we do allow (they shouldn't have text patterns to scrub).
# These are also reviewed for filename suspicion.


def should_delete_file(rel: Path) -> tuple[bool, str]:
    """Return (delete, reason)."""
    name = rel.name
    if name in KEEP_NAMES:
        return False, ""
    if name in DELETE_EXACT_NAMES:
        return True, f"exact-name match in DELETE_EXACT_NAMES ({name})"
    for g in DELETE_FILE_GLOBS:
        if fnmatch(name, g):
            return True, f"glob match {g}"
    if name.endswith(".pem") and name not in PEM_ALLOWLIST:
        return True, "non-allowlisted .pem"
    # Suspicious filenames — log but don't auto-delete unless it's an obvious credential file
    return False, ""


def should_delete_dir(rel_parts: tuple[str, ...]) -> bool:
    return any(p in DELETE_DIR_NAMES for p in rel_parts)


def is_textlike(p: Path) -> bool:
    return p.suffix.lower() not in BINARY_EXTENSIONS


# ---------------------------------------------------------------- scan

def scan_file(p: Path) -> list[tuple[int, str, str]]:
    """Return list of (line_no, label, matched_text)."""
    findings: list[tuple[int, str, str]] = []
    if not is_textlike(p):
        return findings
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return findings

    for label, pattern, _replacement in PATTERNS:
        for m in pattern.finditer(text):
            if label == "EMAIL" and EMAIL_WHITELIST_RE.search(m.group(0)):
                continue
            # Compute line number
            line_no = text.count("\n", 0, m.start()) + 1
            findings.append((line_no, label, m.group(0)[:80]))
    return findings


def scan_tree(root: Path, strict: bool = False) -> int:
    """Walk root. Return exit code (0 = clean, 1 = findings in strict mode)."""
    total = 0
    by_label: dict[str, int] = defaultdict(int)
    flagged_filenames: list[Path] = []
    deletable_present: list[tuple[Path, str]] = []

    import os
    for walk_root, dirs, files in os.walk(str(root), topdown=True):
        rel_root = Path(walk_root).relative_to(root)
        # Prune dirs the sanitizer would skip (same logic as sanitize)
        dirs[:] = [d for d in dirs if d not in DELETE_DIR_NAMES]
        # Prune venv-marker dirs
        dirs[:] = [d for d in dirs
                   if not any((Path(walk_root) / d / m).is_file() for m in VENV_MARKERS)]
        # Prune python venv root signature
        if "Scripts" in dirs and "Lib" in dirs and "Include" in dirs:
            for d in ("Scripts", "Lib", "Include"):
                dirs.remove(d)

        for fname in files:
            p = Path(walk_root) / fname
            rel = rel_root / fname
            if p.name == "_SANITIZATION_REPORT.md":
                continue

            # Check if this file would be deleted by sanitizer
            del_, reason = should_delete_file(rel)
            if del_:
                deletable_present.append((rel, reason))

            # Filename suspicion (case-insensitive substring)
            low = p.name.lower()
            for part in SUSPICIOUS_FILENAME_PARTS:
                if part in low and p.name not in PEM_ALLOWLIST:
                    flagged_filenames.append(rel)
                    break

            # Pattern scan
            findings = scan_file(p)
            if findings:
                print(f"\n  {rel}")
                for line_no, label, match_text in findings:
                    print(f"    L{line_no} [{label}] {match_text}")
                    by_label[label] += 1
                    total += 1

    print()
    print("=" * 60)
    print(f"  Scanned: {root}")
    print(f"  Total findings: {total}")
    if by_label:
        for lbl, n in sorted(by_label.items(), key=lambda x: -x[1]):
            print(f"    {lbl:30s} {n:>5d}")
    if deletable_present:
        print(f"  Files that should be deleted ({len(deletable_present)}):")
        for rel, reason in deletable_present[:20]:
            print(f"    {rel}  ({reason})")
        if len(deletable_present) > 20:
            print(f"    ... and {len(deletable_present) - 20} more")
    if flagged_filenames:
        print(f"  Suspicious filenames ({len(flagged_filenames)}):")
        for rel in flagged_filenames[:10]:
            print(f"    {rel}")
        if len(flagged_filenames) > 10:
            print(f"    ... and {len(flagged_filenames) - 10} more")
    print("=" * 60)

    if strict and (total > 0 or deletable_present or flagged_filenames):
        print("\n  STRICT MODE: ABORT. clean the tree before pushing.\n")
        return 1
    if total == 0 and not deletable_present and not flagged_filenames:
        print("\n  OK — 0 findings. Safe to push (after manual review).\n")
    return 0


# ---------------------------------------------------------------- sanitize

def scrub_text(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Apply pattern replacements. Return (new_text, list_of_changes)."""
    changes: list[tuple[str, str]] = []
    new_text = text
    for label, pattern, replacement in PATTERNS:
        def _repl(m, lbl=label, rep=replacement):
            if lbl == "EMAIL" and EMAIL_WHITELIST_RE.search(m.group(0)):
                return m.group(0)
            changes.append((lbl, m.group(0)[:80]))
            if callable(rep):
                return rep(m)
            return m.expand(rep) if "\\" in rep or "\\g" in rep else rep
        new_text = pattern.sub(_repl, new_text)
    return new_text, changes


def sanitize_tree(src: Path, dst: Path) -> int:
    if dst.exists():
        print(f"!! Destination {dst} already exists. Refusing to overwrite.")
        print("   Delete it manually first, or pass a different DST.")
        return 1
    dst.mkdir(parents=True)

    deleted_dirs: list[tuple[str, str]] = []     # (path, reason)
    deleted_files: list[tuple[str, str]] = []    # (path, reason)
    scrubbed_files: list[tuple[str, list[tuple[str, str]]]] = []
    copied = 0
    flagged_kept: list[str] = []

    import os
    src_str = str(src)
    for root, dirs, files in os.walk(src_str, topdown=True):
        rel_root = Path(root).relative_to(src)

        # PRUNE STAGE — modify `dirs` in place so os.walk doesn't descend
        # Check 1: dir names in DELETE_DIR_NAMES
        pruned_by_name = [d for d in dirs if d in DELETE_DIR_NAMES]
        for d in pruned_by_name:
            deleted_dirs.append((str(rel_root / d), f"dir name in DELETE_DIR_NAMES ({d})"))
            dirs.remove(d)

        # Check 2: dirs that contain venv markers (pyvenv.cfg) — prune them
        venv_dirs = []
        for d in list(dirs):
            sub = Path(root) / d
            try:
                # quick existence check — don't iterdir if not needed
                for marker in VENV_MARKERS:
                    if (sub / marker).is_file():
                        venv_dirs.append(d)
                        deleted_dirs.append((str(rel_root / d), f"contains venv marker ({marker})"))
                        break
            except (PermissionError, OSError):
                pass
        for d in venv_dirs:
            dirs.remove(d)

        # Also prune `Scripts` / `Lib` next to each other (windows venv signature)
        # when both are at the SAME level — strong venv signal
        if "Scripts" in dirs and "Lib" in dirs and "Include" in dirs:
            # this is a python venv root signature
            for d in ("Scripts", "Lib", "Include"):
                deleted_dirs.append((str(rel_root / d), "python venv root signature (Scripts+Lib+Include)"))
                dirs.remove(d)

        # PROCESS FILES
        for fname in files:
            rel = rel_root / fname
            src_path = Path(root) / fname

            del_, reason = should_delete_file(rel)
            if del_:
                deleted_files.append((str(rel), reason))
                continue

            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)

            if is_textlike(src_path):
                try:
                    text = src_path.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    shutil.copy2(src_path, target)
                    copied += 1
                    continue
                new_text, changes = scrub_text(text)
                if changes:
                    scrubbed_files.append((str(rel), changes))
                target.write_text(new_text, encoding="utf-8")
            else:
                shutil.copy2(src_path, target)

            copied += 1

            # Flag suspicious filenames
            low = fname.lower()
            for part in SUSPICIOUS_FILENAME_PARTS:
                if part in low and fname not in PEM_ALLOWLIST:
                    flagged_kept.append(str(rel))
                    break

    deleted = deleted_files + deleted_dirs

    # Write report
    report = ["# Sanitization Report\n"]
    report.append(f"\n**Source:** `{src}`\n**Destination:** `{dst}`\n")
    report.append(f"\n## Summary\n\n- {copied} files copied\n- {len(deleted)} files deleted\n- {len(scrubbed_files)} files had patterns scrubbed\n- {len(flagged_kept)} files kept with suspicious names (manual review recommended)\n")

    if deleted:
        report.append("\n## Deleted files\n\n")
        for path, reason in sorted(deleted):
            report.append(f"- `{path}` — {reason}\n")

    if scrubbed_files:
        report.append("\n## Scrubbed inline\n\n")
        for path, changes in scrubbed_files:
            report.append(f"\n### `{path}`\n\n")
            for lbl, matched in changes:
                report.append(f"- [{lbl}] `{matched}`\n")

    if flagged_kept:
        report.append("\n## Suspicious filenames KEPT (review manually)\n\n")
        for path in flagged_kept:
            report.append(f"- `{path}`\n")

    report.append("\n## Next step\n\n```bash\npython _github_sanitizer.py scan ")
    report.append(f"\"{dst}\" --strict\n```\n\nMust return `OK — 0 findings` before any push.\n")

    (dst / "_SANITIZATION_REPORT.md").write_text("".join(report), encoding="utf-8")

    print(f"\n  Sanitized {src} -> {dst}")
    print(f"  Files copied: {copied}")
    print(f"  Files deleted: {len(deleted)}")
    print(f"  Files with scrubbed patterns: {len(scrubbed_files)}")
    print(f"  Suspicious-name files kept: {len(flagged_kept)}")
    print(f"\n  Report: {dst / '_SANITIZATION_REPORT.md'}")
    print(f"\n  Now run: python _github_sanitizer.py scan \"{dst}\" --strict")
    return 0


# ---------------------------------------------------------------- CLI

DEFAULT_CLEAN_ROOT = Path(r"<HOME>\Downloads\_clean_uploads")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sanitize")
    s.add_argument("src", type=Path)
    s.add_argument("dst", type=Path, nargs="?", default=None)

    p = sub.add_parser("scan")
    p.add_argument("path", type=Path)
    p.add_argument("--strict", action="store_true")

    args = ap.parse_args()

    if args.cmd == "sanitize":
        src = args.src.resolve()
        if not src.is_dir():
            print(f"!! Source is not a directory: {src}")
            return 1
        dst = args.dst.resolve() if args.dst else DEFAULT_CLEAN_ROOT / src.name
        return sanitize_tree(src, dst)

    if args.cmd == "scan":
        root = args.path.resolve()
        if not root.is_dir():
            print(f"!! Path is not a directory: {root}")
            return 1
        return scan_tree(root, strict=args.strict)

    return 1


if __name__ == "__main__":
    sys.exit(main())
