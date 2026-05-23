# Step 9 — IDRE_INTEGRATION_*.md repo-root files deleted

**Date:** 2026-05-20
**Files deleted:** 2
**Test count:** 242 (unchanged)

## Deleted

| File | Purpose |
|---|---|
| `IDRE_INTEGRATION_API.md` | Repo-root doc describing the IDRE HTTP API endpoints + auth |
| `IDRE_INTEGRATION_REQUIREMENTS.md` | Repo-root handoff doc for the IDRE owner |

## Note on dead links in frozen docs

`Grep` for the filenames across the repo: zero matches — no live-code
references and no project-root markdown links to these files. The
frozen docs (README, DEMO_GUIDE, architecture-HTML) don't reference
them by name; they describe known-path concepts in general terms that
become stale but don't break with these deletes.

## Verification

`git grep` for `IDRE_INTEGRATION_API` / `IDRE_INTEGRATION_REQUIREMENTS`:
zero matches.
`py -3.11 -m pytest tests/ -q` → 242 passed.
