# SQLite design
Use stable primary keys, UTC timestamps and local display dates. Enable foreign keys. Version migrations and back up before upgrading. Store money in integer cents or finer units for API costs. Unknown is distinct from zero.

| Tables | Key relationships and fields |
|---|---|
| jobs, postings | One canonical job to many source snapshots. Company, role, location, TX eligibility, employment type, pay interval and currency, source URL, apply URL, posted and seen times, content hash. Unique provider + external ID + snapshot hash. |
| runs, run_items | Mode, start, finish, source cursor, counts, failures, linked posting and retry state. |
| evaluations, decisions | Job, snapshot, rules and profile versions, prompt and output schema versions, model, evaluation input fingerprint, validated evidence, component scores, confidence, warnings, disposition and override history. Reuse validated evidence through the existing evaluation records. |
| facts, fact_sources | Approved text, role, dates, skill, metric scope, provenance, approval state and version. Keep private raw source references separate. |
| documents, document_facts | Job, type, template hash, revisions, diff, fact versions, page check, approved time, private path and checksum. |
| applications, events, reminders | Job, submission time, submitted document version, source, frozen score, status events, first response, interview dates, notes and follow-up state. |
| settings, usage, backups | Versioned preferences and mode, unique attempt ID, reservation and reconciliation state, reserved and actual cost, count toward the evaluation cap, price version, token counts, Central day and month, backup manifest and verification. |

Implemented in schema 3 (Dec 18, 2026): `profile_items` (approved name, contact, positions, engagements, projects, credentials, skills), `templates` (hash and private path), `documents` (one per job and kind), `document_revisions` (content, origin, page check, ATS report, approval time, private path, checksum) and `document_facts` (fact versions in an approved export). Diffs are computed on display from the stored template text and revision content.

Implemented in schema 6 (Dec 18, 2026, Phase 5): `applications`, `application_events`, `reminders` and `interview_prep` cover the planned applications, events and reminders. Removed events stay in the table with `removed_at`. The submitted document revisions are frozen as JSON on the application row.

Schema 11 adds `interview_workspaces`, keyed to a saved job, with cached sections, practice status, mock attempts and private notes. This is part of normal verified SQLite backups. Per-installation interview salary preferences live in `settings`.

Schema 13 records hashed Outlook message and listing identities in `outlook_processed`. Mailbox settings and the last successful receipt checkpoint use `settings`. Outlook writes separate run triggers in the existing discovery audit. MSAL tokens are stored outside SQLite and excluded from backups.

Implemented in schema 5 (Dec 18, 2026, Phase 4B.1): original-publication bounds and evidence on `discovery_sources`, `discovery_boards` (boards found automatically) and `provider_credits` (TheirStack credits, watermark and returned IDs).

Implemented in schema 4 (Dec 18, 2026, Phase 4): `discovery_runs` (slot, trigger, status, counts, notices, search usage audit) and `discovery_sources` (run, source URL, provider, job, employer URL, availability, snapshot, notes, usage attempt). They cover the planned runs, run_items and postings audit in a smaller form: grouping stays on `jobs`, and every source snapshot is kept per run.

Implemented backups (Dec 18, 2026) use a manifest file in each backup folder rather than a table, so a restore cannot erase its own record. See ARCHITECTURE.md. A future `backups` table can log runs but must not be the only record.

Index lookup IDs, state, due dates and posting time. A save or draft never counts as a submission. Preserve the exact submitted version after later edits.

Discovery audit • Link each posting snapshot to its provider, search run, original URL, verified employer URL, published date if known, first seen, last checked, availability, evidence excerpts and source conflicts. Tie actual search actions and token spend to the shared usage ledger.
