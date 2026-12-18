# Development handoff

Shared log for whichever assistant works next (OpenAI Codex via AGENTS.md, Claude Code via CLAUDE.md). Read this first, then ARCHITECTURE.md. Update it at the end of every work session. Put the newest session first and keep older entries brief.

## Current state • December 18, 2026
- Phases 1 and 2 are complete. Backup and restore has been pulled forward from Phase 6 and is complete and verified with temporary databases.
- **Next step: Phase 3 (Word workflow)**, using prompt 3 in CODEX_PROMPTS.md with a synthetic template. It must add a schema migration step and register its tables in `backend/backup.py` `TABLES` (see ARCHITECTURE.md, "Database").
- All of this session's changes are **uncommitted**, waiting for the owner's review. Last commit: `b631ec9` "Nova development checkpoint before switching to Claude Code".
- The owner's live Nova was running on port 8765 during this session with the previous code. It must be restarted (Ctrl+C, then Start-Nova.ps1) to load the backup features. The live database is already schema 2, so the restart performs no migration and makes no automatic backup. **The owner should click Settings → Backups → Back up now after restarting** to create the first verified backup of real data.

## Session log

### 2026-12-18 · Claude Code · Shared workflow and backup/restore
**Completed**
- Shared documentation. ARCHITECTURE.md gained a current-implementation section (stack, components, data flow, schema, backups, OpenAI, security, decision table). The original planning text is preserved word for word. AGENTS.md keeps the original agreement and adds the shared workflow. New CLAUDE.md imports AGENTS.md and adds Claude-only notes. DEVELOPMENT_PLAN.md records the reprioritization. STATUS.md, README.md, TESTING.md, DATABASE_SCHEMA.md and CODEX_PROMPTS.md are updated.
- `backend/backup.py`:
  - **Backups:** each backup is a uniquely named folder holding the database and a manifest with SHA-256 checksums and record counts. It is built with SQLite's backup facility, fully verified in staging (integrity, foreign keys, schema version and tables, record counts, every job, screening and fact record), then published with a non-overwriting rename.
  - **Restore:** offline only. It needs explicit approval, re-verifies the backup and makes a verified pre-restore backup first. If the current database is unreadable, it keeps a byte-for-byte `nova-preserved-*` copy instead. It writes through the SQLite backup API and re-inspects the result.
  - **CLI:** `python -m backend.backup list|create|verify|restore`.
- Migration safety. `Store.initialize()` now makes a verified `pre-migration-v<N>` backup before every upgrade of existing data. A failed backup aborts the upgrade, which rolls back. This replaces `upgrade_backup()`, which always wrote the single name `<db>.v1.bak` and could overwrite it. An existing `.v1.bak` file is never touched. `CURRENT_VERSION` lives in migrations.py.
- API: `GET /api/backups`, `POST /api/backups` and `POST /api/backups/{name}/verify`. There is deliberately no restore route.
- UI: a Settings → Backups panel (Back up now, list, Verify, restore instructions).
- Scripts: new `Backup-Nova.ps1` (`-Action List|Create|Verify|Restore`, `-Name`, `-Port`, `-Approve`). Restore refuses while Nova responds on the port and otherwise requires typing `RESTORE` exactly. `Test-Nova.ps1` now reports the backup folder and latest backup.

**Files**
- New:
  - backend/backup.py
  - Backup-Nova.ps1
  - CLAUDE.md
  - DEVELOPMENT_HANDOFF.md
  - frontend/src/backups.tsx
  - frontend/src/backups.test.ts
  - tests/test_backup.py
- Modified code:
  - backend/main.py
  - backend/migrations.py (removed `upgrade_backup`, added `CURRENT_VERSION`)
  - backend/store.py
  - frontend/src/main.tsx
  - frontend/src/styles.css
  - frontend/browser/dashboard.spec.ts
  - tests/test_matching_phase_two.py (the migration test now checks the timestamped backup)
  - Test-Nova.ps1
- Modified docs:
  - AGENTS.md
  - ARCHITECTURE.md
  - CODEX_PROMPTS.md
  - DATABASE_SCHEMA.md
  - DEVELOPMENT_PLAN.md
  - README.md
  - STATUS.md
  - TESTING.md

No dependencies were added. Screening, scoring, budget and OpenAI code are unchanged.

**Tests run on Windows 11 (10.0.26300), Python 3.12.1, Node 22.11.0**

| Check | Command | Result |
|---|---|---|
| Backend | `.\.venv\Scripts\python.exe -m pytest -q` | 86 passed: the 75 earlier tests plus 11 new backup tests. One existing Starlette/AnyIO deprecation warning. |
| Frontend | `npm.cmd test` | 7 passed (6 earlier and 1 new) |
| Type check and build | `npm.cmd run build` | Passed |
| Browser | `npm.cmd run test:browser` | 7 passed on real Edge with a temporary database, including the new Settings backup flow |
| Script, manual | `Backup-Nova.ps1` with `NOVA_DB_PATH` set to a scratch database | Create, List, Verify and Restore with `-Approve` worked. Restore was refused while a Nova server answered, and a lowercase confirmation cancelled with the file hash unchanged. |

The owner's live database was never opened, backed up or restored by these checks.

**Outstanding issues**
1. OpenAI reservation settlement (`backend/openai_extraction.py`, existing and not changed here). When a response has no `usage`, or its computed cost exceeds the 3-cent reservation, `reconcile()` is skipped, so the reservation stays open indefinitely. The error is conservative (it counts as spent) but is never released. The fallback is opt-in and off by default. The fix belongs with the live-adapter work.
2. Scheduled daily backups (18:30 Central) and 7/4/12 rotation are not built. They need the Phase 4 opt-in Task Scheduler work. Until then backups are manual or pre-migration, and Nova never deletes them.
3. Backups cover only the SQLite database. Phase 3 must extend the manifest to document files and add link checks (ARCHITECTURE.md, "Backup design").
4. Restore can't tell whether Nova runs on a port other than `-Port`. The script checks only that port, and the README says to pass `-Port` when using another one.
5. Same-disk backups don't protect against disk loss. The README advises copying the backups folder elsewhere.

**Recommended next steps**
1. The owner reviews and commits this work, restarts Nova and creates the first real backup from Settings.
2. Optionally, the owner rehearses a restore on a copy, using `NOVA_DB_PATH` pointed at a copied database.
3. Start Phase 3 (Word workflow) per CODEX_PROMPTS.md prompt 3 and WORD_TEMPLATE.md.
