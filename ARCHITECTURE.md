# One local application
React + TypeScript frontend, Python FastAPI backend, Pydantic contracts, SQLite migrations. Serve the built frontend and API together on loopback only. Share services between browser actions and a headless command run by Windows Task Scheduler. One launcher opens the browser. Store sensitive data under the user's private profile. Keep credentials in OS-protected storage. Redact logs.

This file is the shared architecture reference for every coding assistant (Codex via AGENTS.md, Claude Code via CLAUDE.md). The planning text in **Processing** and **Backup design** below is the original brief and stays authoritative. **Current implementation** records what exists today. Update it when the code changes. Product rules live in PROJECT_SPECIFICATION.md, MATCHING.md, AI_REQUIREMENTS.md, DISCOVERY.md and WORD_TEMPLATE.md. Do not restate them here.

## Processing
Collect → normalize → group duplicate sources → screen locally → reuse a validated evaluation or evaluate if needed → persist decisions and run counts. Apply the same screening service to manual and discovered jobs. See MATCHING.md for eligibility and scoring, AI_REQUIREMENTS.md for evaluation reuse and DISCOVERY.md for duplicate handling. Retry transient failures with bounded delays through the shared budget guard. Use a run lock, idempotent writes and one catch-up after sleep. Manual runs use the same path. No overnight uptime required.
Implement a shared discovery interface for Responses API web search, permitted employer feed adapters and manual intake. No Microsoft Graph connection or mailbox setup. See DISCOVERY.md for retrieval policy. Check current provider terms and SDK support at implementation.
Use OpenAI SDK directly behind a replaceable service. Keep filtering, scoring arithmetic, persistence, formatting and validation in Python. Send only necessary sanitized excerpts. Use python-docx for targeted edits and a separate renderer for pagination. Preserve master bytes.

## Backup design
Proposed daily backup at 18:30 Central. Use SQLite's backup facility for a consistent database copy. Include the associated documents, inventory, settings and history. Exclude credentials. Record the schema version, expected files and a SHA-256 checksum for each file in the manifest.

Verify the manifest and file checksums, and open the copy in staging to check database integrity, foreign keys and representative records and document links. Complete that trial restore before rotating 7 daily, 4 weekly and 12 monthly copies. Report verification failures and keep the last verified backup. Preserve current data before replacing it with a verified restore. Same-device copies cannot cover disk loss.

## Current implementation (Phases 1–2 plus backup and restore)

### Stack
Python 3.12 with FastAPI, Pydantic 2, Uvicorn and the standard-library `sqlite3` (requirements.txt). React 19 with TypeScript 5.8, built with Vite 6, plus lucide-react icons (frontend/package.json). Tests use pytest, Vitest and Playwright on installed Microsoft Edge. The OpenAI SDK is an optional install (requirements-extraction.txt). Do not add dependencies without a clear need.

### Components
| Module | Responsibility |
|---|---|
| backend/main.py | `create_app(db_path, extractor)` builds the FastAPI app, routes and loopback-only `TrustedHostMiddleware`, and serves `frontend/dist`. `/api/health` reports `phase: 2`, which Start-Nova.ps1 checks. Change both together. |
| backend/store.py | SQLite connection (`connect(write=True)` uses `BEGIN IMMEDIATE`, foreign keys on), schema setup and upgrade, jobs, decisions and settings. The default database is `%LOCALAPPDATA%\Nova\phase1-demo.sqlite3`. `NOVA_DB_PATH` overrides it. The file name is historical and holds real data. |
| backend/migrations.py | `CURRENT_VERSION` and versioned schema steps. |
| backend/backup.py | Verified backups, restore, and the CLI (`python -m backend.backup`). |
| backend/screening.py | Deterministic eligibility rules and the `JobInput` and `Screening` contracts. |
| backend/inventory.py, inventory_markdown.py | Career fact import (JSON schema 2.1 or the Markdown master inventory), review states and the facts eligible for matching. |
| backend/evidence.py, evaluation.py | Evidence plan, verification, deterministic scoring, fingerprinted evaluation reuse and deferral. `MockAdapter` is the only evaluation adapter. |
| backend/budget.py | Shared spending guard in cents: $1/day, $30/month and 200 evaluations/day, by Central calendar. |
| backend/job_urls.py, public_fetch.py, posting_extraction.py | URL identity and duplicate aliases, the safe public HTTPS fetch (public IPs only, bounded size, redirects and time), and parsers for Greenhouse, Lever and Ashby, JobPosting metadata and readable HTML. |
| backend/openai_extraction.py | Optional OpenAI extraction fallback (see below). |
| frontend/src | `main.tsx` (shell, Home, Opportunities, Saved, Settings), `job-dialogs.tsx`, `matching.tsx` (evaluation, budget, Professional Experience), `backups.tsx`, `jobs.ts` (types, helpers and the `api()` fetch wrapper). |

### Data flow
Manual or URL intake → `screen()` in Python → stored job snapshot and screening → on save or inventory import, `Matching.run()` checks for exclusions and missing core duties → fingerprint cache lookup → budget reservation → adapter → `verify()` → `score_evidence()`. Previews (`/api/jobs/analyze`, `/api/jobs/preview`) score without saving. Opening the dashboard never spends money.

### Database (schema version 2, `PRAGMA user_version`)
Version 1 holds `jobs` (JSON snapshot and screening), `decisions` and `settings`. Version 2 adds `facts`, `evaluations`, `deferred_evaluations` and `usage`. DATABASE_SCHEMA.md is the target design for later phases. The tables above are what exists now.

To change the schema, bump `CURRENT_VERSION`, add the step in migrations.py and chain it in `Store.initialize()`, then add the version's required tables to `TABLES` in backup.py. `Store.initialize()` creates a verified pre-migration backup before every upgrade of existing data. If that backup fails, the upgrade transaction rolls back and nothing changes. A new database (version 0) needs no backup.

### Backups as implemented
- Location: `<database folder>\backups\`, which is outside the repository by default. `backups/` is also in .gitignore.
- Each backup is a new folder named `nova-backup-<UTC yyyymmddThhmmssffffffZ>-<reason>-<random8>` containing `nova.sqlite3` and `manifest.json`. The manifest records the format, schema version, SQLite version, file size, SHA-256 and per-table record counts. Backups are built in a `.staging-*` folder, verified, then published with a rename that fails rather than replace an existing folder. Nova never deletes backups.
- Verification checks the manifest and folder name, the file list, size and SHA-256. It then opens a staging copy (never the stored file) to run `integrity_check` and `foreign_key_check`, confirm the schema version is supported and the required tables exist, compare record counts, and parse every job snapshot, screening, inventory fact and the core settings.
- Restore is available only offline through `Backup-Nova.ps1 -Action Restore`, which refuses while Nova answers on the port and needs a typed `RESTORE` or `-Approve`, or through `python -m backend.backup restore NAME --approve`. Restore verifies the backup and creates a verified `pre-restore` backup of the current data. If the current database is unreadable, it keeps a byte-for-byte `nova-preserved-*` copy instead. It then writes through SQLite's backup facility and re-inspects the result. Restoring an older schema is allowed. The next start upgrades it after a new pre-migration backup.
- The web API offers only list, create and verify (`/api/backups`). There is no restore endpoint, by design.
- A legacy `<db>.v1.bak` copy from the earlier Phase 1→2 upgrade, if present, is left untouched. The new code never writes that name.
- Not yet built: scheduled daily backups and rotation (they need the Phase 4 Task Scheduler opt-in), document and link checks (Phase 3 adds documents), and off-device copies.

### OpenAI integration
OpenAI is Nova's only LLM provider. Keep it that way. Do not substitute another provider. Today:
- Job evaluation runs through `MockAdapter` with simulated costs (`price_version="simulation-v1"`). A live OpenAI evaluation adapter must implement the `Adapter` protocol in evaluation.py, go through `Budget.reserve` and `reconcile`, and pass `verify()` unchanged.
- `openai_extraction.py` is an opt-in fallback, enabled only with `NOVA_ENABLE_OPENAI_EXTRACTION=1` and `OPENAI_API_KEY`. It uses the Responses API `responses.parse` with a strict Pydantic output, the pinned model `gpt-5.4-mini-2026-03-17`, `store=False`, `max_retries=0` and a 3-cent reservation. It sends public posting text only, and returned quotes must appear in that text.
- Recheck model availability, pricing and SDK behaviour before enabling any live call (AI_REQUIREMENTS.md).

### Security and privacy
The server binds to 127.0.0.1 only, with trusted-host checks. No secrets are stored in the repository or the database, and the API key comes only from the launch environment. The private inventory, résumés, databases, backups and logs stay outside Git (see .gitignore). Postings are untrusted input. Model adapters have no tools. Development uses synthetic data and temporary databases (`create_app(tmp_path/...)`, Playwright's temporary `NOVA_DB_PATH`). Never point tests or experiments at the owner's live database.

### Architectural decisions
| Date | Decision |
|---|---|
| 2026-12 (Phase 1) | A single loopback FastAPI process serves the API and the built React app. Jobs are stored as JSON snapshots with the screening result. |
| 2026-12 (Phase 2) | Deterministic screening and scoring in Python. The model adapter returns only structured evidence, which is verified before scoring. Evaluations are reused by fingerprint. Spending is reserved in one SQLite write transaction. |
| 2026-12-18 | Backup and restore pulled forward from Phase 6, ahead of Phase 3, before more real data is entered. |
| 2026-12-18 | Backups use a self-describing folder and manifest instead of a `backups` table, because a record inside the database cannot describe the copy that replaces it during restore. DATABASE_SCHEMA.md's backup field remains the plan for a later run log. |
| 2026-12-18 | Restore stays offline (script or CLI with explicit approval, Nova stopped). The browser can only create and verify. |
| 2026-12-18 | Every upgrade of existing data takes a unique, verified backup first. This replaces the single overwriting `.v1.bak` copy. |
