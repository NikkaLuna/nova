# Delivery order
Each phase ends with a working local build, tests, owner instructions and a record of unverified dependencies. Keep sample data isolated. The owner can stop after any phase.

1. Offline dashboard. Build the real React/FastAPI/SQLite foundation, launcher, sample job cards, manual intake, deterministic filters, save, dismiss, restore and inspection. Use labeled fixture scores. No provider calls.
2. Evidence and matching. Add inventory review, local eligibility screening, deterministic scoring, evidence validation, evaluation reuse and a mock SDK adapter. Build the shared SQLite budget guard for every billable attempt. Live model configuration remains optional.
3. Word workflow. Implement approved fact selection, summary, bullet replacement, visual comparison, two-page checks, cover letters and versioning. Reuse the shared budget guard and evidence validation. Start with a synthetic template.
4. Discovery. Implement DISCOVERY.md with mocked search and employer feeds, safe source retrieval, conservative deduplication, scheduling, active/passive modes and Run Now. Reuse local screening, cached evaluations and the shared budget guard. Provide explicit opt-in Windows activation.
5. Tracking. Add application timeline, reminders, interview preparation and Ask Nova. Reuse the shared safeguards for any model-assisted features.
6. Reporting and release. Add analytics, verified backup and recovery, privacy checks, setup and diagnostics. Test a clean Windows install and upgrades.

Use the phase-specific regression checks in TESTING.md. Keep these safeguards in the existing Python services and SQLite database.

Before entering real data, test backup and restore. The owner can prioritize phase 6 backup work earlier. Real template validation and account setup happen separately when ready.

## Current order • updated December 18, 2026
The owner chose to pull backup and restore forward from phase 6 before phase 3, because real inventory data is already in use.

| Step | State |
|---|---|
| 1. Offline dashboard | Done |
| 2. Evidence and matching | Done |
| 6a. Backup and restore, pulled forward | Done. Verified, uniquely named manual and pre-migration backups. Offline restore with approval and a pre-restore copy. See ARCHITECTURE.md. |
| 3. Word workflow | Done and approved by the owner (Dec 18). Further page-two whitespace optimization is an optional, low-priority enhancement. Recovery checkpoint `67fd12b`; final layout `a6cba93`. Streamlined at the owner's request the same day. One-time setup (template, profile, trusted inventory); one-click Generate with automatic validation, ATS analysis, Word page fitting and export; preview with Edit, Regenerate and Download; OpenAI tailoring as a Settings opt-in with local fallback. Exports are write-once and covered by backups. See DEVELOPMENT_HANDOFF.md. |
| 4. Discovery | Implemented Dec 18, **pending owner review**. Employer feeds, opt-in paid web search, Run now, schedules with catch-up, review list, opt-in Task Scheduler, scheduled backup with 7/4/12 rotation. See DEVELOPMENT_HANDOFF.md. |
| 5. Tracking | Planned |
| 6. Reporting and release | Planned. Remaining backup scope: clean-install and upgrade tests, off-device copies. |

Each phase that changes the schema must add a migration step and the backup table list described in ARCHITECTURE.md. DEVELOPMENT_HANDOFF.md records progress within the current step.
