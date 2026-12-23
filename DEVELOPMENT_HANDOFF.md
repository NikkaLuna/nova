# Development handoff

Shared log for whichever assistant works next (OpenAI Codex via AGENTS.md, Claude Code via CLAUDE.md). Read this first, then ARCHITECTURE.md. Update it at the end of every work session. Put the newest session first and keep older entries brief.

## Permanent document gate · Read before changing documents

- The résumé must fill two Word pages with relevant, verified content. The target is 36–54 pt of total bottom whitespace on page two. The cover letter must fill one balanced page with tailored, evidence-backed prose, normally 350–450 body words. Content quality and preservation of the approved template are both mandatory.
- Use the acceptance gate in TESTING.md for any change that can affect drafting, positioning or layout. Actual Word output controls sign-off. Missing validation or a regression leaves the work incomplete. Reuse the existing bounded fitting logic. The last passing Cohere review had 46 pt on each résumé page and a 357-word letter with a 72 pt bottom gap.
- `tools/Test-WordOutput.ps1` verifies the Word page counts and visible gaps on exported review files. It passed the corrected Cohere pair and rejected the earlier 124 pt résumé gap and 235 pt letter gap. Four focused Python tests passed, including the new evidence-rich letter fixture. These checks reused existing Word files and required no generator or fitter changes.

## 2026-12-23 (midday, part 9) · Claude Code · First OneDrive copy verified live

- **Before.** The owner saved with copying on at 11:42 AM; the storage check passed with 5,367 MB free. No copy had run yet: the app folder was empty, and one backup was pending. Nova was then closed, so the 12:00 hourly run had not happened.
- **Controlled run.** `Start-ScheduledTask \Nova\Nova Backup` at 11:44 AM returned 0. The log reads `backup: up_to_date removed 0 | onedrive: complete copied 1`, which shows the automatic path works with the dashboard closed.
- **Independent checks**, run fresh and not relying on Nova's own run:
  - **From OneDrive's servers.** The item `/Apps/Nova/Nova Backups/nova-backup-20261223T150001251623Z-scheduled-f81297fe.zip` is 1,242,282 bytes, created 17:44:52Z. A fresh download returned the same size and a SHA-256 matching Nova's record.
  - **Archive contents.** It holds 21 members: the manifest plus 20 files. Each matches the manifest checksum, the manifest is identical to the local one, and there are no extra files.
  - **Restore test.** The copy was fetched and verified at schema 13, then restored into a scratch folder.
    - Counts match the manifest: 152 facts, 26 profile items, 16 settings, 83 jobs, 11 documents, 18 revisions, 1 interview workspace, 5 decisions, 1 application and 1 event.
    - `integrity_check` is ok, with 0 foreign-key errors.
    - All 19 documents match.
    - There are no credential files.
    - The scratch folder was deleted.
- **Live data.** Live integrity is ok. The live data shows 83 jobs, 152 facts and 11 documents, as in the backup. It has 20 document files against 19 in the backup; the extra file is an export written at 9:26 AM, after the backup and before this check.
- **Status recorded.** synced, no error, last success at 17:44:58Z, folder `/Apps/Nova/Nova Backups`, 1 copy, 0 pending.
- **Storage.** 5,369 MB total and 2.4 MB used. One copy is about 1.24 MB (zipped from about 4.8 MB). The maximum of 46 copies is about 57 MB at today's size, roughly 1% of the free 5 GB.
- **Next.** The next local backup and copy run tomorrow at 9:00 AM. The hourly repeats do nothing unless a copy is pending.

## 2026-12-23 (afternoon, part 8) · Claude Code · OneDrive "denied access" on Save fixed

- **Symptom.** OneDrive showed Connected, but saving with copying turned on failed with "OneDrive denied access".
- **Cause.** The storage check read the quota from `GET /me/drive?$select=quota`. Graph refuses `/me/drive` with 403 under `Files.ReadWrite.AppFolder`. A read-only probe with the owner's cached sign-in confirmed it: `/me/drive` returned 403 accessDenied, while `special/approot` returned 200 (Apps/Nova exists) and its children returned 200. `GET /drives/{driveId}?$select=quota`, using the driveId from approot's `parentReference`, returned 200 with the quota: 5,369 MB total and 5,368 MB free.
- **Not an Azure issue.** No Entra change is needed and no broader permission was added. The sign-in already carries the app-folder permission.
- **Fix.** `quota()` reads approot's driveId, then that drive's quota. `GraphDrive.send` allows exactly that one `drives/{id}?$select=quota` URL. The fake Graph in `tests/test_onedrive_backup.py` now returns 403 for `/me/drive`, as the real service does.
- **Tests.** pytest 283 passed, build passed, Edge 17 passed.
- **Next.** The owner restarts Nova on 8765 (it still runs the earlier code), saves with copying on, then asks for the controlled copy and its checks.

## 2026-12-23 (afternoon, part 7) · Claude Code · Secondary backup to the Nova OneDrive

- **Decision (owner).** The Windows OneDrive app syncs one personal account, and the owner's (which also holds this repo) is already connected. The owner chose direct upload through Graph to the Nova account's OneDrive app folder with `Files.ReadWrite.AppFolder`, a narrow exception to read-only Graph. AGENTS.md, CLAUDE.md, TESTING.md and ARCHITECTURE.md now record it.
- **Code.**
  - `backend/onedrive_backup.py`:
    - `OneDriveBackup` handles settings, status, configure (with a storage check), connect and disconnect, `sync` and `fetch`. `GraphDrive` is restricted to `/v1.0/me/drive` and OneDrive download hosts.
    - Supporting functions: `archive` (manifest files only, verified first), `extract` (safe members, verified, no overwrite), `scheduled_name` and `created_from`.
  - `OutlookAuth` takes `name` and `scopes`; the defaults are unchanged.
  - `run_lock` takes a lock name; the default is unchanged.
  - `runner backup` syncs after the local backup, logs a copy failure without changing the exit code, and stays quiet when idle. New runner commands are `onedrive-sync` and `onedrive-fetch NAME --to DIR`, which refuses the live data folder.
  - API: `GET /api/backups/onedrive`, plus `PUT settings`, `POST connect`, `disconnect` and `sync`, all behind the local-request guard.
  - Settings: a "Second copy in the Nova OneDrive" fieldset in Backups.
  - `Register-NovaTasks.ps1`: the Nova Backup daily trigger now repeats hourly.
- **Task.** Re-registered with `-BackupOnly -Approve`: daily 9:00 AM, repeating every hour (PT1H for P1D), plus sign-in. It is Ready, and Outlook and Discovery are untouched. With copies off, a repeat makes no network call and writes no log line.
- **Tests.** No regressions against the 271/21/17 baseline:
  - pytest: 283 passed (271 + 12 new in `tests/test_onedrive_backup.py`).
  - Vitest: 22 passed (21 + 1).
  - Build: passed.
  - Edge: 17 passed. The backup test now also checks the OneDrive section's off state.
- **Pending (needs the owner).** Connect OneDrive in Settings as nova.career.alerts@outlook.com and turn copying on, which runs the storage check. Then run the controlled copy and its checks: confirming the file through Graph and by download, a scratch restore of the downloaded copy, and an unchanged live checksum.

## 2026-12-23 (late morning, part 6) · Claude Code · Older test failures fixed; browser tests isolated

All four backend failures and all three browser failures are explained and fixed. No application code changed.

- **Three migration tests** (v1, v2 and v3 upgrade tests in `test_documents.py` and `test_matching_phase_two.py`): outdated test setup.
  - They seeded an old-schema database with today's `Store.decide()`, which since `d79cd42` also writes `archived_at`, a column added by a later migration.
  - The app always migrates first (`main.py` lifespan and `runner.py` call `initialize()`), so this was not an app defect.
  - `tests/test_documents.py:legacy_decision` now writes the decision the way the original schema stored it. Every assertion is unchanged.
- **`test_word_trial_keeps_trying_page_two_candidates_and_shorter_wording`**: the test's stand-in was out of date.
  - Its `fact_scores` mock was a partial table. Since `65003bd`, `draft_resume` also ranks with `fact_scores` and indexes it directly, so it hit `KeyError: 'H-4'`. It had failed since that commit, which I checked in a temporary worktree at `ac818f8` and `ac818f8~1`.
  - The real function scores every fact, so the mock now returns 0 for facts it does not list, the same value `use_space` already assumed through `score.get(id, 0)`.
  - All assertions are unchanged and pass: Z-2, Z-3 and Z-4 added, the shorter wording, 51 pt, two pages and the export.
- **Dashboard "Run now explains missing sources"**: an environment and isolation problem.
  - The Playwright server read the owner's real TheirStack key, because `theirstack.api_key()` reads the Windows user environment from the registry. The test correctly expects a fresh install to have no key.
  - `tests/browser_app.py` now removes `THEIRSTACK_API_KEY` and `OPENAI_API_KEY` and stubs `windows_user_key`. This also guarantees browser tests can never use paid credits.
- **Discovery schedule test**: outdated label. `70a3acb` renamed the intake-timer control to "Maximum time an unsaved discovery stays in Nova", which matches the documented first-seen limit. The test now uses that label; the selected value and the checks are unchanged.
- **Interview test, and the shared-state dependency.**
  - All tests shared one database for the whole run. The interview test then found several "Interview Prep" links, the dashboard tests needed to run first, and the analytics test relied on the tracking test's application.
  - `tests/browser_app.py` wraps Nova in `FreshNova`. `POST /__test__/reset`, which only this test server answers, shuts the current app down through its lifespan and starts a new `create_app()` on `run-N/test.sqlite3` in the suite's temporary folder.
  - `frontend/browser/fixtures.ts` makes that reset an automatic fixture, and all specs import `test` from it.
  - The analytics test now creates its own salaried job and submitted application, and checks the Submitted tile shows exactly 1. Previously its loose locator matched four tiles on an empty database.
  - `resume-bullet-order.spec.ts` no longer depends on running after the dashboard tests.
- **Results.**

  | Suite | Before | After |
  |---|---|---|
  | pytest | 267 passed, 4 failed | 271 passed |
  | Vitest | 21 passed | 21 passed |
  | Build | passed | passed |
  | Edge | 14 passed, 3 failed | 17 passed |

  - The Edge suite also passes with `--repeat-each=2` (34 of 34), and every test passes alone in reverse file order (17 of 17).
- **Next.** No known failing tests remain.

## 2026-12-23 (morning, part 5) · Claude Code · Scheduled Outlook discovery verified (no code change)

- **Task.** `\Nova\Nova Outlook` is Ready and enabled. It wakes every 5 minutes from a daily trigger, with StartWhenAvailable and IgnoreNew. It runs as the interactive signed-in user, limited, with `pythonw -m backend.runner outlook --scheduled`. The saved schedule is daily at 08:30 Central, and the dedicated mailbox is enabled.
- **Today's 8:30 AM run.** This was the first automatic Outlook run: run 20, trigger `outlook_scheduled`, slot `outlook:2026-12-23T08:30:00-06:00`.
  - Started 14:30:03Z, finished 14:30:07Z with status `complete`. The runner log records the same.
  - Metrics: 0 emails, 0 listings, 0 duplicates, 0 added, 0 errors.
  - The window started 10 minutes before the 7:36 AM manual check's checkpoint, and that manual run had already processed this morning's alert emails. So zero is expected and is not a fault.
  - The complete status proves silent token refresh: `token()` only calls `acquire_token_silent`, and a failure would give `partial` with an auth error.
  - The checkpoint and last-success timestamps advanced.
  - Later 5-minute wake-ups return 0 as up to date and are not logged.
- **Without the dashboard.** Nova on 8765 was not running during this check. The task is a separate process, and its 9:25 wake-up still returned 0.
- **Credits.** Usage still has 56 rows, all earlier local `simulation-v1` evaluations. TheirStack still has 10 ledger rows and 290 remaining.
- **Data source.** All figures were read from the verified 9:00 AM backup, opened read-only and immutable. The live database was not opened.
- **Tests.** The focused Outlook, enrichment and geography tests passed: 77 passed. They cover catch-up once after a missed slot, already-processed emails, duplicate listings, and no TheirStack or board calls.
- **Next.** The next scheduled run is 2026-12-24 at 8:30 AM Central.

## 2026-12-23 (morning, part 4) · Claude Code · Manual résumé bullet order

- **Editor (`frontend/src/documents.tsx`).**
  - Each experience and project bullet has visible **↑ Up** and **↓ Down** buttons beside the existing Remove. The buttons are disabled at the ends of a section.
  - `moveBullet` moves the same line object and sets `group.owner_order`.
  - A live **Preview** under the editor uses `livePreview`, which swaps each section's preview bullets for the draft's current bullets by line id.
  - Add, Remove, text editing, the cover-letter editor and the saved-view preview are unchanged.
  - Drag-and-drop was not added. A textarea inside a draggable row conflicts with text selection, and the buttons cover the need.
- **Backend.**
  - `Group.owner_order` defaults to false, so generation and older documents are unaffected.
  - `fit_resume` never picks overflow removals from an arranged section. If nothing else can go, it reports overflow with a note that the owner's bullets were kept.
  - `use_space` never adds to an arranged section.
  - Any failed check of an arranged résumé adds a note telling the owner to edit those bullets.
  - `_preview` now gives bullet entries their line `id`.
  - `revise` compares against the parsed stored content, so re-saving older content without the flag adds no revision.
  - No schema change.
- **Tests (baseline taken first).** No new failures:

  | Suite | Before | After |
  |---|---|---|
  | pytest | 262 passed, 4 failed | 267 passed, the same 4 failed |
  | Vitest | 19 passed | 21 passed |
  | Build | passed | passed |
  | Edge | 13 passed, 3 failed | 14 passed, the same 3 failed |

  - New: `tests/test_bullet_order.py` (5 tests), two Vitest cases, and `frontend/browser/resume-bullet-order.spec.ts`. (Part 6 replaced the file-order workaround with a fresh database per test.)
  - Temporarily disabling either fitter guard fails 2 of the new tests.
- **Real Word.** Ran on a scratch copy of the verified 9:00 AM backup `nova-backup-20261223T150001251623Z-scheduled-f81297fe`, using the existing Thatch "Software Engineer: Backend" résumé, revision 3, without regenerating it.
  - Before: 2 pages, 48 pt bottom whitespace, 31 pt on page one.
  - Swapping bullets 1 and 3 in the Swift Transportation engagement: verified in Word, 2 pages, 48/31 pt, exported.
  - The bullets keep the new order in the DOCX.
  - Margins, page size and paragraph formats are identical (44 paragraphs).
  - Other sections, the inventory and the usage table are unchanged, and the live database checksum is unchanged.
  - The scratch copy was deleted.
- **Next.** The owner can restart Nova on 8765 to load this along with the earlier commits.

## 2026-12-23 (morning, part 3) · Claude Code · Automatic backups enabled

- **Before.** Automatic backups were off: `Nova Backup` had never been registered and no scheduled backup existed. Only manual and pre-migration backups were in the folder.
- **Changes.** `scheduled_backup()` is due when no verified scheduled backup exists since the latest 9:00 AM Central (`latest_slot`), replacing the 18:30 once-per-day check. Retention is 30 daily, 4 weekly and 12 monthly scheduled copies; only `scheduled` backups are ever rotated. `Register-NovaTasks.ps1` has `-BackupOnly`, and the backup task triggers daily at 9:00 AM and at sign-in, with StartWhenAvailable.
- **Live.** Registered with `-Action Register -BackupOnly -Approve` (Discovery and Outlook untouched): Ready, interactive and limited, signed-in user, pythonw `-m backend.runner backup`. A controlled run via `Start-ScheduledTask` at 8:44 AM returned 0 and created `nova-backup-20261223T144416793513Z-scheduled-53f21640`, verified (schema 13). Its counts match the live database for inventory, profile, settings, jobs (2 saved), documents (11, plus 19 files with checksums), revisions, interview workspaces, decisions (1 note) and applications. The backup has no token file and no token-like strings. The privacy check, run against the real TheirStack key value, passed. A restore into an isolated scratch folder via `copy_backup` and `restore_backup` matched every record count, passed integrity and foreign-key checks, and restored all 19 documents; the live database checksum was unchanged and the scratch copy was deleted. TheirStack (10 ledger rows, 290 remaining) and usage (56 rows) were unchanged.
- **Tests.** `tests/test_discovery.py`, `tests/test_backup.py` and `tests/test_release.py`: 32 passed, including the new slot and catch-up test and 30-day rotation. Full suite: 262 passed and the same 4 older failures (three upgrade tests and the Word-trial `H-4` test).
- **Location.** `%LOCALAPPDATA%\Nova\backups` (same drive). Use `Backup-Nova.ps1 -Action Copy` for an off-device copy.
- **Next.** The next scheduled backup is today at 9:00 AM. It runs because the 8:44 catch-up predates the slot, and rotation keeps the newer one for the day. After that, it runs daily at 9:00 AM, or at the next sign-in after a missed day.

## 2026-12-23 (morning, part 2) · Claude Code · Alert enrichment and Quick Delete

- **Enrichment (`backend/enrichment.py`).** Bare Outlook alert listings are filled before screening and scoring. The alert link is tried first through the existing extractor; LinkedIn's robots.txt disallows all automated retrieval (checked live), so Nova never reads LinkedIn and never signs in. Then the employer's public Greenhouse, Ashby or Lever board is tried. A probe of ten live alert companies found exact postings for Thatch, Unstructured, Banyan Software and Roboyo. Superworq and most recruiter-posted jobs have no public board, so they keep the alert's details. `OutlookDiscovery` now takes the shared `Discovery` (main.py passes it). Each run also backfills up to 15 earlier bare alert jobs, once a day each. `python -m backend.runner enrich-alerts` runs it on demand. Run details add `listings_enriched`.
- **Geography rules version 2.** A bare listing whose only evidence is a location label such as "United States" is held for verification, because it cannot show a foreign restriction or a Texas exclusion. A label in Texas, or a country in the title, still establishes eligibility. The review is one-way: an older rules version never overwrites a newer review.
- **Quick Delete.** `delete` and `undelete` decisions in `Store.decide`. Delete archives the job, so it leaves every list, is skipped by rediscovery and keeps analytics, sources, documents and applications. Saved status, notes, documents, interview workspaces or applications return HTTP 428 until `confirm: true`; the card then shows the browser's confirmation. Undo is shown for 10 seconds and restores only owner-deleted jobs. The card's button is labelled Delete and described by the job title.
- **Live changes.** A verified backup came first: `nova-backup-20261223T140931877248Z-manual-0ebca1ed`. `runner enrich-alerts` filled four jobs from public boards: Thatch (Remote US), Unstructured (Remote), Banyan Software (United States) and Roboyo. Roboyo's posting is Austin, TX (Hybrid), so it is now excluded as hybrid. It learned four boards and ran three local simulated evaluations (`simulation-v1`, not OpenAI). The v2 review held 29 jobs for verification, 23 of them already archived, and excluded 6. TheirStack's ledger was unchanged.
- **Version conflict found.** The owner restarted Nova at 8:00 AM on commit `0743bbd`. Its 15-minute cleanup re-ran version 1 over the v2 review at 8:15. The fix is in this commit, but the running process keeps the old code until restarted, so labels can flip back until then. Nothing is un-archived either way.
- **Tests.** pytest 261 passed (38 geography, 9 enrichment and delete); the same four older failures. Vitest 19 passed and the build passed. Edge 13/16 with the new `delete.spec.ts` passing. The same three older failures remain: the TheirStack key text, the renamed cleanup label, and the interview test, which fails only after other tests save jobs, producing two Interview Prep links. `tests/conftest.py` now blocks real network connections in tests.
- **Next step.** Restart Nova on this commit. Check the Work location unverified filter after the next runs.

## 2026-12-23 · Claude Code · Hard US (Texas) geographic eligibility

- **Cause.** Screening treated an unknown Texas status as review only, and nothing read the country. TheirStack geocoded Akamai's "Software Development Engineer in Test - Poland Remote" postings as "Poland, Maine, United States", so four Poland jobs reached the dashboard and one showed a 100% provisional score.
- **Rules (`backend/geography.py`).** It reads the title, structured location and description, and returns `eligible`, `excluded` or `verify`. A place in the title, or explicit restriction wording in the description ("must be located in", "open to candidates in", "remote within", "right to work in", "Location:"), overrides location metadata. Metadata is used only when the text is silent. US states are matched before foreign names (New Mexico, Indiana). A "Poland-based team" is not a restriction. Texas exclusion covers "except" lists, "cannot hire … Texas", "residents of Texas are not eligible" and eligible-state lists without Texas. Worldwide jobs need explicit US wording; "Remote" alone is `verify`.
- **Gate.** `screen(job, place)` adds the finding and `Screening.geography`. `scoring_allowed()` blocks `Matching.run`, cached scores, `refresh` and the intake preview for `excluded` and `verify`. Discoveries excluded at intake are archived in `Store.insert`, so rediscovery is skipped as a duplicate. Every source (TheirStack, Outlook alerts, boards, web results, manual intake) goes through the same screening. Run reports add `location_unverified`; exclusions appear under the reason "Outside eligible work location" or "Texas residents excluded".
- **Settings.** `DiscoverySettings.work_country` and `work_region` (default United States and Texas), validated against `geography.COUNTRIES` and `STATES`. TheirStack's `job_country_code_or` follows the country. Settings → Discovery has a "Where you can work" section and shows the last review. Opportunities has a Work location unverified status filter; those jobs are hidden otherwise (saved ones stay on Saved, flagged).
- **Existing records.** `Store.review_geography()` runs from discovery cleanup (startup, every 15 minutes, after discovery) once per `geography.VERSION` and setting, plus any job stored without an assessment (for example by a Nova process still running older code). It rewrites only geographic findings, archives unprotected ineligible discoveries and keeps protected ones flagged. `python -m backend.runner geography` runs it on demand.
- **Live cleanup.** Backup `nova-backup-20261223T134927573051Z-manual-7d4ac42a` was created and verified (schema 13). `runner geography` at 13:54 UTC reviewed 81 jobs: 63 eligible, 12 awaiting verification (11 already archived; the active one is the saved Cohere Health AI Engineer II, whose posting names no country), 6 excluded. Four Akamai Poland jobs were archived. The GitLab "AI Model Services" job (Remote, Poland or United Kingdom) has two generated documents, so it was kept and marked excluded. GitLab India was already archived. 53 active jobs remain. Every other table, and every job column except screening and archived_at, matched the pre-review checksums; non-geographic findings and restored flags were unchanged.
- **Tests.** `tests/test_geography.py` (37 tests) covers the eight required cases, place-name context, configuration, each source, intake archiving and rediscovery, no evaluation call, the review of existing records and the API. pytest: 251 passed; the same four older failures as `de0bd8a` (three `archived_at` upgrade tests, `KeyError: 'H-4'`). Vitest 19 passed; the build passed. Edge 12/15 with the same three as before (`interview.spec.ts` passed on rerun). No document-generation code changed, so the Word gate does not apply.
- **Credits.** None used by this work. TheirStack shows 290 remaining after the owner's own Run now at 7:36 AM (run 19, 10 credits); usage has 53 rows. Both tables were unchanged by the review.
- **Restart needed.** The owner's Nova on port 8765 (PID 3020) still runs the earlier code. Restart it so its own Run now screens location at intake; until then, the 15-minute cleanup in the scheduled tasks or the next start will pick up any unassessed job.
- **Next step.** Restart Nova. After the next runs, check the Work location unverified filter for jobs that are US-eligible in fact; add their wording as a test case and widen the rules if needed. Decide whether to register Nova Backup and update the two stale browser tests.

## 2026-12-22 (evening) · Claude Code · Real LinkedIn alert parsing and combined Run now

- **Cause.** Each LinkedIn card links the same job three times (logo, title, a hidden duplicate). The parser kept only the first, textless anchor, then took the title from the nearest heading ("Your job alert has been created: …"). The generic career-path rule also accepted `/comm/jobs/alerts` ("Manage job alerts"), storing LinkedIn session tokens in the URL. The "Company · Location" line did not match the old pattern.
- **Parser (`backend/outlook_alerts.py`).** Anchors are grouped by posting identity and titled from their named link. A card ends at the next unrelated link, so footer text never becomes a description. LinkedIn and Indeed links require a job ID; navigation, alert, search, profile and help paths are rejected and counted (`links_ignored`). Private parameters are stripped before identification. Badge lines (Actively recruiting, Easy Apply, alumni) are ignored. No date, salary or remote status is inferred. Safe Links, daily alerts and plain-text forwards are covered.
- **Combined Run now (`backend/discovery_all.py`, `POST /api/discovery/run-all`).** One lock; Outlook first, then `Discovery.run`; each keeps its own run record, so schedules, checkpoints, credit limits and attribution stay separate. Failures are per source. `Discovery.run` and `OutlookDiscovery.run` accept `locked=True`. Runs record a `strong` count from saved evaluations (`Matching.recorded`, no budget). Home shows `CombinedStatus` with the requested counts and nested per-source details. `POST /api/discovery/run` and Settings' Outlook check are unchanged.
- **Repair.** `python -m backend.runner outlook --reprocess-since ISO` rereads messages in a window even if processed; listing markers still deduplicate and the checkpoint never moves back. After the verified backup `nova-backup-20261223T012408302428Z-manual-bd369896`, a one-time script removed exactly run 16's five records (3 "Manage job alerts", 2 heading titles), their five source rows and eight processed markers, and annotated run 16. All other tables matched the backup by SHA-256. Run 17 reprocessed the three emails: 18 listings, 14 added, 4 cross-email duplicates, 21 links ignored, 0 errors. All 14 jobs matched the raw email cards; no token URLs remain.
- **Fixtures.** `tests/fixtures/outlook/` has the three sanitized emails. `tests/test_outlook_linkedin.py` (21 tests) covers extraction, forwards, navigation rejection, normalization, cross-email and cross-source deduplication, reprocessing, partial failure, the shared lock and the endpoint.
- **Tests.** 214 pytest passed; four fail identically on `0d18afc` (`test_v2/v3_database_upgrades…`, `test_migration_preserves_saved_state…`, `test_word_trial_keeps_trying_page_two_candidates…` with `KeyError: 'H-4'`). 18 Vitest and the build passed. Edge 12/15: `discovery-schedule.spec.ts` uses the label renamed in `70a3acb`; `dashboard.spec.ts:289` fails after Run now because the test server reads the owner's saved TheirStack key and shows "API key found."; `interview.spec.ts` passed on rerun. No document-generation code changed, so the Word gate does not apply.
- **Live checks.** TheirStack stayed at 300 credits (8 ledger rows), usage at 45 rows. `Nova Outlook` ran the new code every five minutes with result 0. `Nova Discovery` is registered (first trigger December 26, 8:30 AM, five-minute wake-ups) and has not run yet; a read-only check found no pending catch-up slot. `Nova Backup` is not registered and no scheduled backup exists. Registering it with `Register-NovaTasks.ps1 -Action Register` also re-registers Nova Discovery, which is safe now.
- The owner's Nova on port 8765 was not running during the repair (it was not stopped by this session). Restart it before using Run now: the rebuilt dashboard calls the new endpoint.
- **Open.** Alert listings have no description, so they stay in review without a score; Nova never follows email links. When TheirStack or a board finds the same posting, it joins the alert's job. Regular daily-alert and plain-text formats are covered by fixtures derived from the real email, not by received examples yet.
- **Next step.** Restart Nova, check tomorrow's 8:30 AM Outlook run, and add a sanitized fixture if a new alert format misparses. Decide whether to register Nova Backup and update the two stale browser tests.

## 2026-12-22 · Dedicated Outlook job-alert discovery

- **Live activation (Claude Code, 12:28–12:40 PM Central).** The owner completed sign-in; Settings shows "Connected · cached Windows session". A verified manual backup (`nova-backup-20261222T183218962110Z-manual-0043a5fe`) preceded the checks. A separate process acquired a silent token from the DPAPI cache, and `python -m backend.runner outlook-test` passed. One controlled Outlook-only run (`runner outlook`, run 14) completed with 0 listings. Run 13, started from the dashboard at 12:28, had checked two emails and identified no alerts.
- **No genuine job alerts have arrived yet.** That is an empty mailbox, not an extraction failure. The three messages received were a Microsoft account-protection notice, an Azure welcome email and a Gmail forwarding confirmation, which the owner had moved to Deleted Items; Nova only reads. A read-only parser check classified all three as non-job (0 listings each). Real alert extraction remains to be validated when the first alert arrives. The Gmail forwarding request needs the owner's confirmation in Gmail, since Nova never follows email links.
- Settings had automatic Outlook discovery enabled, daily at 8:30 AM Central. `Register-NovaTasks.ps1 -Action Register -OutlookOnly -Approve` registered `\Nova\Nova Outlook` (pythonw `-m backend.runner outlook --scheduled`, five-minute local wake-up, interactive and limited, signed-in user). The 12:35 wake-up returned 0 without a mailbox run. Nova's next planned Outlook check is December 23 at 8:30 AM Central. `Nova Discovery` is also registered; `Nova Backup` is not.
- Credits: the OpenAI usage ledger stayed at 40 rows, and TheirStack stayed at 6 ledger rows with 310 remaining. The job count (41, 18 active) was unchanged. No code changed in this session.
- **Next step:** after the first genuine alerts arrive, review the next Outlook run summary and the added jobs for correct title, company, location, link and posting-date handling. Fix the parser against that real format if needed.

- Outlook uses Microsoft Graph GET and delegated Mail.Read for the dedicated Inbox. MSAL's Windows-user DPAPI cache supports silent refresh outside backups. Deterministic HTML and text intake uses the shared local screening, matching, deduplication and cleanup. Outlook never fetches posting links or calls other discovery sources.
- Schema 13 stores hashed processed message and listing IDs and an independent successful receipt checkpoint. The optional Nova Outlook Windows task checks the Central schedule and resumes missed mail without opening the dashboard. Its default is daily at 8:30 AM Central.
- Sixty focused backend tests, the production build, the Edge Outlook Settings flow and a two-process dummy DPAPI round trip passed. Nova started on schema 13 after verifying the automatic upgrade backup. The dedicated address is prefilled, the session is disconnected, and no Outlook run took place. Real consent, one genuine mailbox check and a silent headless check remain pending owner registration and sign-in.

## 2026-12-22 · Earlier unsaved discovery expiration

- Cleanup uses the same original-date proof as the dashboard. It archives eligible jobs once that proof places the posting beyond 48 hours or the configured first-seen timer elapses. Startup, the 15-minute sweep and post-discovery use the same local cleanup.
- Schema 12 recovers legacy discovery provenance only for nonoverlapping runs where every record matches a verified source URL in the creation window and the total equals the recorded additions. The normal verified upgrade backup runs before this reconciliation.
- Verified the live upgrade after an explicit pre-cleanup backup. It archived 23 eligible stale jobs, reducing the active count from 39 to 16. All six remaining stale jobs had generated documents. Saved jobs, documents, applications, inventory, positioning, settings and credit records were unchanged. All 23 archived records retained their source audit. No discovery was started.
- Fifty-three focused backend tests and the production build passed.

## 2026-12-22 · Saved-job interview preparation

- Schema 11 adds a backed-up workspace per job. Saved opportunities open the workspace without starting generation. Local preparation uses verified inventory, positioning, the stored posting and cached compatibility assessment. Notes, practice marks and mock attempts persist. Existing tracked-application preparation remains available.
- Optional OpenAI technical and system-design material and mock feedback reserve against the existing shared budget, take no automatic web actions and require explicit requests. The offline mock provides self-review prompts.
- A local run against a backup copy of the genuine saved Cohere Health AI Engineer II posting generated seven sections and 36 prompts with ten verified citations. It kept consulting clients distinct from Tekletics and separated portfolio evidence. Thirty focused backend tests, the production build and the Edge saved-job and mock interview flow passed. No live database mutation or provider call was used for development validation.

## 2026-12-22 · Explain discovery outcomes

- Schema 10 stores per-run outcomes and provider status in `discovery_runs.summary`. The dashboard uses the existing discovery response and provider ledger. Both the Windows runner and manual discovery use the same reporting path.
- Historical source rows can recover the 10:38 AM split of 11 outdated, two duplicate and four both, with no new jobs. Legacy runs may lack a recorded TheirStack skip reason. New runs persist the reason explicitly.
- Forty-eight focused backend tests passed on temporary databases. The change uses no additional provider calls or credits. A normal restart loads the new dashboard and applies the verified schema upgrade.

## 2026-12-22 · Restore TheirStack credential access

- The key remained in the owner's Windows user environment. The running Nova process inherited an environment without it. The shared TheirStack client now reads the current user's saved value directly and uses the process environment as a fallback. The live dashboard and the scheduled runner's client both resolved the key without an inherited copy.
- The free provider balance check succeeded. One live manual run checked 25 candidates and added eight records. It used 10 TheirStack credits, leaving 310. The registered Saturday schedule, posting window, filters and scoring were untouched. The next scheduled run is still pending.
- Seventeen focused backend tests passed with the owner credential isolated from tests. README.md gives one-time Windows user setup without placing the key in shell history.

## 2026-12-22 · Remove legacy sample jobs

- Schema 9 removes confirmed synthetic jobs after the existing verified pre-upgrade backup. New databases start empty. Pytest and Edge use isolated sample fixtures.
- The live upgrade removed 20 samples. The verified backup matched all 31 visible genuine jobs, including two saved jobs and their decision history, plus the document records, application history, inventory, positioning and discovery settings. The weekly schedule and last discovery run were unchanged.
- The production frontend build, 22 focused backend tests and the isolated Edge dashboard smoke test passed.

## 2026-12-19 · Configurable discovery and cleanup

- The Windows runner reads a per-installation Central-time schedule. Saturday at 8:30 AM is the default. Settings shows the next planned slot and lets the owner change the frequency, days and times. Schema 7 adds discovery provenance and archive state, preserves the verified upgrade backup, and keeps analytics and deduplication records. Cleanup is local, runs at startup and every 15 minutes, and defaults to 72 hours. Protected and uncertain legacy records stay visible.
- Focused schedule, duplicate dispatch, cleanup, analytics and backup upgrade tests passed against temporary databases. The owner's database, provider accounts and registered Windows tasks were untouched.

## Current state • December 18, 2026
- Phases 1–3 are complete and approved. The Phase 3 recovery checkpoint is `67fd12b` (branch `phase-3-checkpoint`) and the approved layout is `a6cba93` (branch `phase-3-resume-optimization`). Preserve the permanent document gate above across later phases and handoffs.
- **Phase 4 discovery** (branch `phase-4-discovery`, last commit `c8d7f96`) is pending the owner's functional review. **Phase 4B.1 is provisionally approved**: live TheirStack discovery works with the owner's key. **4B.2 stays open** for real-world measurement. **4B.3 is deferred** until the owner approves it.
- **The core roadmap is complete, and Nova is in stabilization and real-world evaluation (Dec 18).** Do no new development, refactoring or testing unless the owner asks for a targeted fix. Phase 6 is provisionally approved. Outstanding manual checks are in RELEASE_NOTES.md.
- **Phase 5 tracking is provisionally approved** (branch `phase-5-tracking`, `bd1081d`); the owner validates it through normal use. **Phase 6 is implemented on branch `phase-6-release` and pending owner review.** It makes no schema change. Health reports `phase: 6`, which Start-Nova.ps1 checks. The schema is **version 6**. On the next start the owner's Nova makes a verified `pre-migration-v5` backup, then adds the four tracking tables. Start-Nova.ps1 now expects health `phase: 5`, so stop the old session with Ctrl+C before starting.
- No paid plan and no recurring charge without approval. All planned phases are now built; further work comes from RELEASE_NOTES.md enhancements or owner requests.
- Paid web search and Windows tasks are off until the owner turns them on (Settings → Discovery, and `Register-NovaTasks.ps1 -Action Register`).

## Session log

### 2026-12-20 · Codex · Discovery lifecycle verification

- Live settings showed 72-hour expiration and once-weekly Saturday 8:30 AM Central discovery. The Windows `Nova Discovery` task was absent, so automatic discovery has a saved schedule but has not been activated in Task Scheduler. Four lifecycle tests passed, including rediscovery just before expiry and the startup sweep. No application logic or live settings changed.

### 2026-12-20 · Codex · Opportunity identity repair

- Separate aggregator URLs could bypass URL-only identity for copies of the same requisition. Deduplication now also checks verified application URLs and requisitions or an exact substantive posting with matching employer, normalized title and geographic scope. Conflicting employer identifiers and genuinely distinct jobs remain separate.
- Schema 8 runs a backup-protected consolidation of existing confirmed duplicates. The canonical job retains source links and notes. Associated documents and applications remain accessible, including independently kept histories when both former rows had records of the same type. No document generation or layout behavior changed.
- 43 focused tests and the frontend production build passed. The owner-authorized normal restart applied the migration. The live Affirm opportunity count went from three to one, with all three source links intact. The pre-migration backup verified and the live document IDs, application IDs and settings matched before and after. No discovery was run for verification.

### 2026-12-19 · Codex · Bounded document regression correction

- Restored spare verified engagement candidates and let the existing bounded fitter try a group ending on a full first page when page two is still sparse. Relevant verified document intelligence and retrieval work can replace a lower-priority project using the existing Word project and bullet styles. Added specific architecture, operational reliability and portfolio evidence to the local letter, and aligned the optional AI draft with the same length target.
- One Cohere review run used the real inventory, original master and temporary Nova API. Word verified two résumé pages with 46 pt bottom whitespace on both, 19 skills and 24 bullets. The 357-word, one-page letter has 72 pt at the bottom. One cover-only export retry corrected a wording check; the résumé was generated once. Both exports were visually reviewed. No paid API calls or owner database edits were made.
- Ten focused tests passed. TESTING.md and AGENTS.md now require the document-generation acceptance gate for future changes.

### 2026-12-19 · Codex · Cohere editorial refinement

- Refined the local document draft and existing optional model instructions after the owner's editorial review. The résumé synthesizes the profile from cited achievements, verifies each inventory-derived skill, and uses role relevance and an optional per-installation engagement order for client sections. The local letter ties architectural decisions, reliability work, scoped outcomes and complementary data experience to the target role.
- The owner's optional chronology setting is supplied in a private positioning JSON. Word layouts, pagination logic and the interview implementation were left unchanged. Six focused positioning tests passed.
- Regenerated the real Cohere posting through the running app with a temporary database and the verified original master. Visually reviewed both résumé pages and the one-page letter in Microsoft Word. The résumé has 19 supported skills and 11 Swift and six Quantix bullets, in that order. Its revised content leaves 124 pt at the bottom of page two. No layout optimization or paid provider calls were part of this pass.

### 2026-12-19 · Codex · Cohere positioning review

- Reviewed Nova's Cohere Health AI Engineer II output against the real inventory and original Word master through the running application with a temporary database. The first pass gave too little weight to comparable model grounding and cost-control work when the posting and inventory used different language. The local letter could also present an unmapped portfolio project as another employment role.
- Added focused evidence matching for grounding, model costs and production validation. The cover letter keeps a measured outcome in the leading professional story where supported and labels portfolio examples explicitly. The eight focused positioning and cover-letter regression tests passed. Interview enhancements remain deferred in DEVELOPMENT_PLAN.md.
- Downloaded both final DOCX files through the live local API. Microsoft Word verified the résumé at two pages and the cover letter at one. Reviewed all three rendered pages, checked the original résumé page setup and style definitions, and checked the approved 12-point letter body and letter margins. Both exports distinguish employment from consulting and cite inventory-backed accomplishments with the original metric scope. An isolated installation started with positioning disabled and saved its own profile. The owner's regular database was untouched and no paid provider was used.

### 2026-12-19 · Codex · Professional positioning

- Added an opt-in positioning profile in SQLite Settings, with job-specific emphasis and base-salary targets. A private import file was prepared for the owner outside the repository. No inventory records, saved documents, role filters or live database were changed.
- The profile reuses cached evaluations and recognizes explicit, verified professional ownership while leaving tenure and hard exclusions intact. Document generation prioritizes posting-relevant ownership, technical depth, impact and leadership. A local résumé summary uses selected professional evidence, and a local cover letter leads with a relevant professional example. Optional AI receives the same priorities and falls back when it omits the lead evidence or proposes unsupported claims.
- Settings import was verified in Edge against a temporary database. Focused document and matching tests use fixtures and a fake provider. No paid provider, live inventory or Word layout retest was used. The owner can import the profile once and regenerate existing drafts when wanted.
- The owner directed that expanded interview preparation be deferred. The development plan records the requirements, and the existing local prep implementation remains as it was before positioning.

### 2026-12-18 · Claude Code · Hide excluded jobs (owner request)
Display-only change: `isExcluded()` and `visibleJobs()` in `jobs.ts`, with the **Show excluded jobs** toggle in `main.tsx`. The preference is in browser storage (`nova.showExcluded`), so it is not part of Nova backups. Home's shortlist never shows excluded jobs. No backend change. 16 Vitest, the build and 11 Edge tests passed.

### 2026-12-18 · Claude Code · Software engineering focus (owner request)
The owner approved the cover-letter formatting for now and asked Nova to target software engineering roles that match the Swift Transportation consulting work, with data roles second.

**Changed**
- `roles.py` (new): the editable preferences, title tiers, role focus and the upgrade of earlier settings.
- `theirstack.py`, `discovery.py`: searches filter by title, required description terms and skipped titles. One credit in five goes to secondary roles. Employer boards follow the same lists.
- `evidence.py`, `evaluation.py`: the `Role focus` dimension, new topics (LLM, OpenAI, structured extraction, error handling, microservices) with aliases, and a local rescore at startup.
- `tailoring.py`, `openai_drafting.py`: letters for roles unrelated to the official title no longer open with that title. It is never reworded.
- `discovery.tsx`: role lists and a "Fine-tune search and ranking" section.
- Two browser tests had outdated expectations, one left over from the consulting-attribution fix.
- Location, pay, freshness, credit and budget limits, the inventory and the schema are unchanged.

**Open**
- The new TheirStack filters follow its documentation but have not run live. Check the first run's results and notices.
- The inventory has no dates or ownership-type entries, so jobs that require years or ownership still stay out of Recommended. That rule is older and was not changed.

### 2026-12-18 · Claude Code · Final cover-letter typography (targeted fix)
The owner asked for 12 pt text, 1.2–1.25 line spacing, 10–12 pt between paragraphs and a closer signature, with no content or generation change.

**Changed:** `LETTER_LAYOUTS` and `LETTER_SIGN_OFF` in `word_template.py`; the fill target in `documents.py`, which also no longer suggests adding facts to fill a short letter; `CoverContent.layout` in `tailoring.py` has no upper limit, so letters saved with older step numbers still open.

**Validation:** 156 pytest. The Cognizant letter was regenerated in a scratch copy (since deleted) and checked once visually: identical text, one page, no clipping.

**Known result:** that 302-word letter ends about 1.8 inches above the page bottom, not the 0.75–1 inch aimed for. The type and spacing are at the owner's maximum. Do not keep tuning pagination unless the owner asks.

**Owner step:** restart Nova and click Regenerate on the Cognizant letter. Exported files are never changed.

### 2026-12-18 · Claude Code · Cover-letter formatting (targeted fix)
The owner approved the letter content and asked for formatting only. `LETTER_LAYOUTS` steps now include the font size, letters set their own margins, and the target is 85–90% of one page. The GitLab letter was regenerated in a scratch copy (since deleted): identical text, 87% full. The owner regenerates existing letters in Nova.

**Analytics date bug, found here and fixed in a separate commit with the owner's approval:** `analytics.py` compared UTC timestamps with Central dates. `central_day()` now converts them, with a fixed-time regression test.

### 2026-12-18 · Claude Code · Cover-letter attribution, length and layout (targeted fix)
**Cause:** the profile already stored Swift Transportation and Quantix as client engagements, but the local drafter wrote "At {client}, I…", and the OpenAI request labelled every organization `employer_or_client`. Two tests expected that wording.

**Changed**
- `tailoring.py`: consultant wording, the `misattributions()` check in `blocking_issues()` (letters, résumé summary and bullets), a fuller letter structure, and correct casing for terms such as SQL and Azure.
- `openai_drafting.py`: each organization carries its relationship; 300–400 words; misattributed lines are rejected.
- `word_template.py` and `documents.py`: six spacing steps, chosen by Word measurement.
- No schema, template, inventory or profile change.

**Validation:** 155 pytest. The UnitedHealth Group letter was regenerated from a verified backup in a scratch folder (since deleted), not in the live database. Result: 309 words, one page, 78% full.

**Owner step:** restart Nova and click Regenerate on the UnitedHealth Group letter. The existing Cognizant letter has the same wording problem and will be flagged too. Exported files are never changed.

**Open:** a live OpenAI-written letter has not been tested.

### 2026-12-18 · Claude Code · Roadmap complete, stabilization begins
The owner provisionally approved Phase 6 and closed the core roadmap. DEVELOPMENT_PLAN.md, STATUS.md and RELEASE_NOTES.md now describe the stabilization period, the preserved checkpoints and the outstanding manual checks. This was a documentation-only commit on `phase-6-release`, with no code changes and no tests run.

### 2026-12-18 · Claude Code · Phase 6 reporting and release
The owner provisionally approved Phase 5, kept 4B.2 open and 4B.3 deferred, and asked for Phase 6.

**Concerns raised:** no blockers. Two items need the owner: a real clean-machine install, and a destination for off-device copies. Both are in the RELEASE_NOTES.md checklist.

**Completed**
- `backend/analytics.py` with `GET /api/analytics` and `PUT /api/analytics/baselines`, and the Analytics page (`frontend/src/analytics.tsx`). It has stat tiles with counts and pending cases, plus single-hue bar charts, each with a table view.
- `backend/privacy.py` (`python -m backend.privacy`, also run by Test-Nova.ps1).
- `copy_backup()` with the `copy` CLI command and `Backup-Nova.ps1 -Action Copy -Destination`.
- Test-Nova.ps1 now reports the TheirStack key status.
- Health reports phase 6.
- Docs: README (Analytics, backup copies, privacy check), RELEASE_NOTES.md (new), ARCHITECTURE (components and 2 decisions), TESTING, DEVELOPMENT_PLAN, CODEX_PROMPTS.
- Commits on `phase-6-release`: `4d8c596` (code), then this commit (docs). No earlier branch was changed.

**Tests:** 152 pytest (4 new), 15 Vitest, build, 11/11 Edge, and the 3 edited scripts parse with 0 errors in PS 5.1. The Analytics screenshot was reviewed and two text fixes made.

**Note:** the first manual run of `python -m backend.privacy` read (read-only) the owner's default data folder (`%LOCALAPPDATA%\Nova` log and backup files) and found nothing. Nothing was opened as a database or changed. Tests use temporary folders only.

**Open issues:** see RELEASE_NOTES.md "Known limitations" and "Possible future enhancements".

### 2026-12-18 · Claude Code · Phase 5 tracking
The owner provisionally approved 4B.1 (live TheirStack works), kept 4B.2 open and authorized Phase 5 if it didn't depend on 4B.2.

**Dependency check:** none. Tracking, reminders, interview prep and Ask Nova use stored jobs, documents, evaluations and facts, whatever source found the job. The only touchpoint is that submitted jobs now stay out of the Home shortlist, which works the same for every source.

**Completed**
- Schema v6, `backend/tracking.py`, `backend/assistant.py`, and the routes listed in ARCHITECTURE.md ("Tracking as implemented", plus 2 decision rows).
- UI (`frontend/src/tracking.tsx`): Track application in the job dialog; Applications page (timeline with Correct and Remove, add status, follow-ups, contacts and notes, submitted documents); Interviews page with Prepare; Home follow-ups and the interview count; a working read-only Ask Nova panel.
- Fix: links from the job dialog to Applications or Interviews now close the dialog.
- Recovery commit `19df37d` (backend), then this commit, both on `phase-5-tracking`. The earlier branches are unchanged.

**Tests:** 148 pytest (6 new), 13 Vitest, build, 10/10 Edge. No paid calls, and the owner's data was untouched.

**Open issues and options**
- Ask Nova is rule-based, with a fixed set of intents.
- Interview prep has no company research.
- An opt-in OpenAI version of either would need the budget guard and evidence validation (cited fact IDs, no new numbers), as `openai_drafting.py` does.
- Offering "Résumé prepared" automatically after an export is not done; the owner sets each status.

**Owner steps:** stop Nova (Ctrl+C) and start it again. It backs up and upgrades to v6. Open a job, use Track application, then try Applications, Interviews and Ask Nova.

### 2026-12-18 · Claude Code · Phase 4B.1 TheirStack primary discovery
The owner conditionally approved the hybrid architecture in stages, using TheirStack's free tier only, with email deferred and Deep Research excluded.

**Provider checks (official docs, Dec 18)**
- **TheirStack.** Bearer key. 1 credit per returned job; empty results and the balance endpoint are free. Free plan: 350 credits a month, at most 25 per request, 10 requests a minute.
  - Fields: `date_posted` is a date with no documented timezone. `discovered_at`, `date_reposted`, `reposted` and `final_url` are separate. `job_id_not` and `discovered_at_gte` are the documented way to avoid paying twice.
  - **Terms:** free-plan data is for "evaluating the Services". The B2B-oriented terms neither list nor forbid personal use.
- **Employer boards.** None documents an original publication date. Greenhouse `first_published` has no definition, Ashby `publishedAt` is "last published", and Lever's postings have no date.

**Completed** (see ARCHITECTURE.md "Discovery as implemented", plus 3 decision rows)
- `backend/theirstack.py` and `backend/freshness.py`.
- `Discovery` changes: the TheirStack step with its credit ledger and incremental retrieval; automatic boards, including Lever lists; free-only checks every N hours; the stale rule; and `freshness()` and `report()`.
- Schema v5 with a verified pre-migration backup.
- API: `POST /api/discovery/preferences`, `GET /api/discovery/report`, and `freshness` in the dashboard.
- UI: one-time setup (roles, TheirStack key instructions, schedule and limits, free checks, optional web search, manual boards under Advanced), the coverage report, freshness labels and filters, and a shortlist limited to qualified jobs.
- `Register-NovaTasks.ps1` adds an hourly trigger (7 AM–10 PM); Python decides what is due.
- Recovery commit `939027a` (backend), then this commit.

**Tests:** 142 pytest, 11 Vitest, build, 9/9 Edge. One real Greenhouse board via the runner on a scratch database (9 of 12 skipped as provably older than 48 hours). No TheirStack call and no paid call. The owner's data was untouched.

**Open issues**
- The freshness rule counts day-only dates from UTC+14, so postings dated the previous day usually show as unverified. 4B.2 should measure this. If TheirStack confirms the `date_posted` timezone, `EARLIEST_ZONE` in freshness.py is the only change needed.
- Free-plan blurring (`has_blurred_data`) has not been observed live. Such jobs go to review.
- After 4B.2, ongoing use needs the paid plan or TheirStack's confirmation, per its terms.

**Owner steps:** create a free TheirStack account, set `THEIRSTACK_API_KEY` (README), restart Nova, confirm roles, tick Use TheirStack, then Run now. After a few days or weeks, review the Settings report and decide on 4B.3.

### 2026-12-18 · Claude Code · Phase 4 discovery completed (takeover from Codex)
Codex was interrupted with uncommitted work: schema v4, budget floors, the discovery-mode extractor, `backend/discovery.py` and `backend/discovery_web.py`, with no tests, routes or UI. All of it was kept and finished.

**Fixes to Codex's work**
- **Missing mode.** A scheduled run crashed if the `mode` setting was absent. It now counts as passive. Passive now means a weekly run (Monday 8:30 Central, the specification's default) instead of never.
- **Pricing.** Checked against OpenAI's pricing and gpt-5.4-mini model pages: $0.75 and $4.50 per 1M tokens, web search $10 per 1k calls with content at model rates, 272k maximum input, `max_tool_calls` covers built-in tools. The bound was based on the 400k context; it now uses the 272k input limit, so the worst case dropped from 32¢ to 22¢ (`PRICE_VERSION` updated). A 4xx refusal now releases the reservation to 0. Timeouts and missing usage still keep it.
- **Restored flag.** An automatic refresh used to silently clear an owner's restore when the screening changed. Refresh now happens only when content actually changed. If the job was restored and the new copy would change its screening, the reviewed copy is kept and a note goes on the source. `restored` is never altered by discovery.

**Added**
- Routes: `GET /api/discovery` (read only, never runs), `PUT /api/discovery/settings`, `POST /api/discovery/run`, `GET /api/jobs/{id}/sources`. Health is `phase: 4`.
- `backend/runner.py` (`discover [--scheduled]`, `backup`, `--db`): refuses to create a database, and appends status lines with no job text to `nova-runner.log` beside the database.
- `Register-NovaTasks.ps1` (Status by default; Register needs a typed `REGISTER` or `-Approve`; Unregister). Tasks go in `\Nova\` as the signed-in user, with StartWhenAvailable and no stored password.
- `scheduled_backup()` with 7/4/12 rotation in backup.py. Only `scheduled` backups are ever deleted, and only after the new one verifies.
- Frontend `discovery.tsx`: Home run summary and enabled **Run now**, Settings → Discovery (boards, paid search opt-in, writing allocation, links to check yourself), "Where Nova found this" in job details, sidebar label, and a "Scheduled daily backup" label.
- Test-Nova.ps1 shows task state, the last runner line, key presence and the discovery state.
- Docs: ARCHITECTURE (components, Discovery as implemented, schema v4, backups, six decision rows), DATABASE_SCHEMA, README (new section), TESTING, DEVELOPMENT_PLAN, STATUS, this file.

**Tests (real results)**
- pytest: 135 passed (15 new in tests/test_discovery.py plus the v3→v4 upgrade; the v2 upgrade and health tests were updated for v4).
- Vitest: 11 passed. Build passed. Playwright on Edge: 9/9, including the new Run now and settings test, which checks for no outside requests.
- Real: a public Greenhouse board (`gitlab`) through the runner on a scratch database. 12 checked and 12 added; a replay added 0. `Register-NovaTasks.ps1` Status ran and the definitions were built in memory; nothing was registered. No paid call was made. The owner's database and port 8765 were not touched.

**Open issues**
- Paid search is fake-tested only. `tool_choice={"type": "web_search"}` and the `sources` include are from OpenAI's guide but unexercised live. If OpenAI rejects them, the 4xx path releases the reservation and the run reports it.
- Passive salary and fit thresholds are not built. Jobs already in Nova are not hidden when a later run finds them expired (the source row says "expired").
- Feed titles are filtered by a simple keyword pattern, so some non-engineering AI roles (such as product manager) can appear. Screening and scoring still apply.

**Owner steps** (manual)
1. Stop the running Nova (Ctrl+C) and start it again with `Start-Nova.ps1`. It makes a verified backup, then upgrades the database to v4. The frontend in this working tree is already built; run `Setup-Nova.ps1` only if Start-Nova says to.
2. Settings → Discovery: add one or two employer boards you care about, save, and click **Run now** on Home. Check Opportunities and "Links to check yourself".
3. Optional: turn on OpenAI web search (needs `requirements-extraction.txt` and `OPENAI_API_KEY` for your Windows user), run once and check Settings → Budget.
4. Optional: `.\Register-NovaTasks.ps1 -Action Register` to schedule discovery and the daily backup. `-Action Status` to check, `-Action Unregister` to remove.
5. Approve Phase 4, or list changes, before Phase 5.

### 2026-12-18 · Codex · Word layout and résumé optimization

- Word now measures the bottom of the last visible body line and distinguishes the gap to the paper edge from space above the bottom margin. Paragraph start and end pages detect stranded titles and split bullets. The checkpoint's Cohere formatting-reference copy had 68 pt total whitespace and 32 pt above the margin. An exploratory baseline using the original master without the additional skills section had 152 pt total and one split bullet.
- Template-backed engagements stay under their employer even when inventory prefill changes profile sort order. The checkpoint could otherwise produce a one-page résumé missing both engagements in a fresh setup.
- The fitter tries the approved page-two spacing when the gap is large and measures relevant, distinct additions starting on page two. Once page two meets the target, a useful page-one addition can fit without undoing it. The search continues past the old two-bullet cap, can try shorter sourced wording, and keeps the original relevance floor. Known page-count and page-flow defects block export, including a failed recheck after known overflow.
- Implementation spans `backend/tailoring.py`, `backend/word_template.py`, `backend/word_pages.py`, `backend/documents.py`, `tools/Measure-WordDocument.ps1` and the Documents check display. No schema, dependency, matching, budget, or provider changes.
- Verification: 119 pytest, 9 Vitest, production build and 8 Edge smoke tests passed. A running Uvicorn app with private temporary data generated the actual Cohere posting from the owner's copied inventory and original 45-paragraph master. Word verified exactly two pages with 24 evidence bullets, seven inventory-supported skills and bottom gaps of 45 and 38 pt. Both pages were inspected using the PDF rendered by Word. Three additional test postings (Python Backend Engineer, Data Platform Engineer and Enterprise Integration Engineer) also produced two pages in Word. Some retained 71 pt on page two after the bounded search. No paid calls were made.

### 2026-12-18 · Claude Code · Use spare room on page two (owner request)
The owner saw spare room below Education on the Cohere Health résumé. Fitting stopped as soon as Word verified two pages; it only added content when the résumé came out at one page.

**Completed**
- **`tailoring.use_space()`**, run after two pages are verified and before the spacing pass. It is described in ARCHITECTURE.md step 4: up to two relevant, distinct inventory bullets, each kept only if Word still counts two pages and no title is newly stranded. Groups that can't take another bullet are set aside so others can be tried, with at most four extra measurements. Notes record every addition and refusal.
- **`stranded_titles()`** detects a heading or role/project title at the bottom of a page with its content on the next.
- **Near-copies:** `draft_resume()` now skips facts that share 80% or more of their words with a bullet already chosen. A test found the draft could otherwise repeat near-identical inventory entries.
- **Word safety:** `tools/Measure-WordDocument.ps1` quits Word only if that instance has no other documents open, so a Word window the owner is using is never closed.
- **Docs:** ARCHITECTURE (step 4 and a decision row), TESTING, STATUS, and this file.

**Tests (real results)**
- pytest: 114 passed. Vitest: 9 passed. Build passed. Playwright: 8/8.
- **Real Word on copies of the owner's template and inventory with the actual Cohere Health posting**, using Word's own layout data (no PDF renderer is installed):
  - Before: page one ends just before the second engagement; 68 pt (about 5 lines) empty below Education.
  - After: one applied-AI bullet was added to the first engagement (page one) and one relevant bullet to the second engagement (page two). A second applied-AI bullet was refused because it would have made a third page.
  - Still 2 pages verified; page two still starts at the second engagement's title; 32 pt (about 2 lines) remain, too little for another bullet.
- Generation now takes about 45 s instead of about 17 s, because of the extra Word measurements.
- Only the owner's own Word windows remained open afterwards.

**Open issues**
- The added bullets are chosen by local ranking, so the owner should glance at them. OpenAI tailoring, once turned on, chooses the main bullets, and spare-room additions are still chosen locally.

### 2026-12-18 · Claude Code · Live-test fixes: cover letter quality and résumé download
The owner tested the live workflow and reported two problems. The local cover letter read like disconnected résumé bullets and appeared to end at "Sincerely," with no name. The Cohere Health résumé had no Download DOCX button.

**Root causes (traced through the running app's read-only API, then reproduced on copies)**
- **Résumé:** the document was created at 12:32 in the earlier step-by-step flow (drafted and page-checked, never approved), so it had no Word file. The streamlined screen displayed existing documents without finishing them, so there was no download and no explanation. Replaying its export with the same template, profile and content passed every check.
- **Lost reasons:** export failures were also shown once and not stored.
- **Letter:** the local draft pasted the top three facts as separate paragraphs. Ranking used only the fixed technology vocabulary, so applied-AI facts worded as "LLM" or "email automation" scored zero for an AI Engineer posting. The DOCX was signed; the on-screen preview omitted the signature.

**Completed**
- **Finishing documents:**
  - `Documents.finish()` and `POST /api/documents/{id}/finish`; the screen auto-finishes a document that has no Word file.
  - Export failures are stored in `page_check.export_error` and listed as "The Word file was not saved: …" with a **Try again** button.
  - The Documents list shows **Download DOCX** (labelled per kind) or **Finish and download**.
- **Ranking:** `lexical_scores()`/`fact_scores()` add posting-stressed word overlap with an AI-term expansion. This is used for résumé bullet ranking, fitting and letters.
- **Local letter:** `draft_cover_letter()` builds a company greeting, an opening with supported posting requirements, the two best-fitting roles (with a title-match bonus) written as first-person prose (`first_person()`, `section_roles()`), a closing and a signature. Confirmed profile labels are allowed in letter validation.
- **OpenAI letter:** `OpenAIDrafting.write_letter()` is the full-letter pass described in ARCHITECTURE.md (placeholders for employer and client names, per-paragraph validation, local fallback). `generate()` sets the origin from the lines actually used.
- **Preview:** ends with "Sincerely," and the name.
- **Docs:** ARCHITECTURE (flow steps 3 and 6, ranking, 2 decision rows), README, TESTING, STATUS, and this file.

**Tests (real results)**
- pytest: 112 passed. Vitest: 9 passed. Build passed. Playwright: 8/8, including both downloads for one job and an unfinished résumé finishing when opened.
- **Real Word, on copies of the owner's template, inventory and credentials with the actual Cohere Health posting:**
  - An earlier-flow résumé (drafted and checked, never exported) finished in 15 s at 2 pages.
  - The cover letter was ready in 6 s at 1 page, opening with the role, leading with the owner's most relevant applied-AI role and its AI automation platform work, and signed with the owner's name.
  - Both DOCX files downloaded. No Word process was left running.

**Open issues**
- The local letter is serviceable but formulaic, and word-overlap ranking can still be fooled by homonyms (for example "models"). The OpenAI letter is the quality path and is tested only with fakes; no live request has been made.
- The owner's live résumé finishes automatically the next time it is opened after restarting Nova with this code.

### 2026-12-18 · Claude Code · Phase 3 streamlined workflow (owner request)
The owner found the first Phase 3 workflow too cumbersome: individual fact, field and bullet approvals, and manual check and approve steps. They asked for: find → score → save → Generate → review and download, with the same safeguards.

**Completed**
- **Trusted inventory** (`inventory.py`):
  - Setting `inventory_trusted_at`; `Fact.trusted`, `usable()`, `withheld()`.
  - Trusted pending personal facts count as reviewed for documents and for match evidence (`evidence.py`).
  - The evaluation fingerprint adds a marker only for trusted facts, so existing scores stay valid until trust is turned on, and changing trust re-evaluates saved jobs.
  - Individual review states are never rewritten; rejected and withheld facts never count.
- **Profile** (`profile.py`):
  - `Profile.confirm()` approves every pending item that is used (excluded items stay pending).
  - The owner's edit keeps an item approved (it was previously reset to pending).
  - `used()` and `INCLUDABLE` helpers.
- **Documents** (`documents.py`):
  - `setup()` reports readiness, steps, missing essentials, single-valued conflicts, alternate wording, a profile summary, inventory counts, drafting status and Word availability.
  - `confirm_setup()` handles the template, profile and trust together; `update_settings()` handles the OpenAI and trust switches.
  - `generate()` drafts from usable facts, uses OpenAI `tailor()`/`draft()` when enabled (local fallback on any failure or budget limit), then `finalize()`. `finalize()` fits in Word in place, records ATS, and exports automatically unless a factual blocker remains.
  - `edit()` and `regenerate()`.
  - `DocumentView` gained `status`, `download_revision`, `labels`, `preview` and `job`.
  - `approve()` shares `_write_export()` with the automatic path.
  - The manual create/check/approve/draft API is kept.
- **OpenAI** (`openai_drafting.py`):
  - Turned on from Settings (or the old env var), and it also needs the key and package. `drafting_status()` reports chosen, key and package.
  - New `tailor()`: the model chooses and words bullets from anonymised per-group pools of locally ranked facts. Lines are validated; cross-group citations and reused facts are rejected; shortfalls are filled with exact-fact bullets.
  - Prompts now explicitly preserve seniority and accomplishments.
  - A shared `_call()` handles reservation and settlement.
- **Tailoring** (`tailoring.py`): blockers point to one action ("Confirm your résumé profile", "trust your master inventory"), and fitting removes the owner's own lines last. Word-unavailable notes no longer mention approval.
- **API** (`main.py`):
  - `GET/POST /api/documents/setup`, `PUT /api/documents/settings`, `POST /api/profile/confirm`
  - `POST /api/jobs/{id}/documents/{kind}/generate`, `PUT /api/documents/{id}/edit`, `POST /api/documents/{id}/regenerate`
  - `GET /api/documents?job_id=`
- **UI** (`documents.tsx` rewritten; `main.tsx`, `job-dialogs.tsx`, `styles.css`):
  - The job dialog has **Generate résumé** and **Generate cover letter**.
  - The document screen shows a status badge, a one-line status, Download DOCX, Edit and Regenerate, clarifications only when needed, a paper-style preview, and a collapsed "Evidence and checks" section (notes, page check, ATS, per-line evidence, versions).
  - The first-run setup panel takes one confirmation.
  - Documents lists generated documents and saved jobs.
  - Settings has a "Résumés and cover letters" section (OpenAI switch, trust switch, status, profile editor, template manager).
  - Fixed a routing bug: moving between two document addresses while on Documents now re-renders.
- **Docs:** ARCHITECTURE (data flow, components, OpenAI, 6 decision rows, 2 superseded), README (new Generate section), TESTING, UI_DESIGN, DEVELOPMENT_PLAN, STATUS.

**Files**
- New: tests/test_streamlined_documents.py
- Modified:
  - backend/inventory.py, evidence.py, evaluation.py, profile.py, tailoring.py, openai_drafting.py, documents.py, main.py
  - frontend/src/documents.tsx, documents.test.ts, main.tsx, job-dialogs.tsx, styles.css
  - frontend/browser/dashboard.spec.ts
  - tests/test_documents.py (edits keep confirmation; new blocker wording)
  - the docs above

**Tests (real results)**
- pytest: 107 passed, including 7 streamlined tests, with the existing AnyIO warning.
- Vitest: 9 passed. Build passed.
- Playwright: 8/8 in Edge with Word off. All earlier flows pass unchanged, and the new end-to-end flow passes.

**Real-device check.** This ran on copies of the owner's Cohere Health résumé, master inventory and credential files in a temporary folder, with real Word.
- Before setup: no missing essentials, no conflicts, 5 details with alternate wording, 26 profile items and 128 usable facts behind one confirmation.
- After confirming: the résumé was **ready in 17 s**, verified at 2 pages (fill 0.886), with 7 of 8 posting keywords and no issues.
- The cover letter was ready in 6 s and verified at 1 page.
- No Word process was left running. The live database was untouched.

**Open issues**
- No live OpenAI request was made; tailoring is tested with fakes only.
- Trust covers the whole personal inventory, because facts don't record their source file. Per-file trust would need a source field on import.
- The page count is a notice rather than a blocker when Word is unavailable.
- Carried over: the extraction reservation issue, and DOCX-only output.

**Next step:** resolve the remaining page-two white space (see Current state), then ask the owner to approve Phase 3.

### 2026-12-18 · Claude Code · Phase 3 Word workflow
**Owner decisions:**
- Drafting is local and evidence-based by default, with opt-in OpenAI wording.
- Profile details are prefilled from existing files (templates, master inventory, credential JSON) for review. The owner enters only what is missing or ambiguous, and can both import and edit in the app.

**Completed**
- **Schema v3** (`install_phase_three`): `profile_items`, `templates`, `documents`, `document_revisions`, `document_facts`. Registered in `backup.py` `TABLES[3]`.
- **Backups, format 2:**
  - The `<db>-documents` folder (template copies and exports) is copied into every backup with per-file SHA-256.
  - Verification checks every file, the exact file set, and that every template and export the database links to is present with a matching checksum.
  - Restore swaps the documents folder as well. Format-1 backups still verify and restore.
- **`profile.py`:**
  - Profile items in 9 kinds, each pending, approved or rejected. Editing resets an item to pending and bumps its version.
  - Importers: template paragraphs, master-inventory Markdown (Employment and Education), Nova profile JSON, and Open Badges JSON.
  - Matching entities merge, keeping alternate wording as sources. Template wording wins as primary.
  - Engagements and projects map to inventory sections by distinctive words.
  - Items that are not in the template default to `include: false`.
- **`word_template.py`:**
  - Structure analysis by paragraph role. Tables are refused; text boxes, images and header or footer text produce warnings.
  - Rendering clones template paragraph XML: unchanged lines are copied exactly, and edited lines reuse the prototype's lead and body runs, links and contact segments.
  - Inserts Technical Skills to the WORD_TEMPLATE.md spec.
  - The approved page-two spacing pass.
  - `check_export` blocks leftover template text, hidden text, text boxes, comments, tracked changes, placeholders and unapproved or mismatched links.
- **`tailoring.py`:**
  - Deterministic drafting: bullets are exact fact text, ranked by posting keywords.
  - `validate_line`: cited facts must exist; numbers and technologies must appear in the cited evidence or in approved skills.
  - Blocking issues; two-page fitting by bullet selection only (minimums: 2 per engagement or position, 1 per project); the ATS report; the cover letter (1 page).
- **`word_pages.py` and `tools/Measure-WordDocument.ps1`:** real page counts from a hidden Word instance through PowerShell COM. It closes only its own instance, and `NOVA_WORD_CHECK=0` disables it. Without Word, the page status is `unverified` and approval requires the owner's explicit confirmation.
- **`openai_drafting.py`:**
  - Opt-in with `NOVA_ENABLE_OPENAI_DRAFTING=1` plus a key.
  - Sends only the posting and cited fact text.
  - Reserves a cost bound through the shared budget. A failed call keeps the reservation; a completed call is reconciled.
  - Every proposal is validated, and rejected ones keep the local wording.
- **`documents.py` and API:**
  - Endpoints: `/api/profile` (list, add, import, edit, review), `/api/templates` (import, confirm), `/api/drafting`, `/api/documents`, `/api/jobs/{id}/documents`, `/api/documents/{id}` (get, revise, draft, check, approve, download).
  - Templates are stored write-once by SHA-256.
  - Exports are write-once `.docx` files with their checksum stored and verified on download.
  - Sample jobs cannot be tailored.
  - Inventory Markdown import now also merges profile suggestions.
- **UI:**
  - A Documents page with tabs: Tailored documents, Résumé profile, Template.
  - The review shows template text beside the proposal with a word diff, the cited fact and inline **Approve fact**, line edits, candidate bullets, page and ATS results, the optional OpenAI button, approve and download, and revision history.
  - Job dialogs gained Tailor résumé and Cover letter links.
- **Scripts and docs:**
  - Start-Nova.ps1 checks for phase 3. Test-Nova.ps1 reports the documents folder, Word availability and drafting status.
  - `.gitignore` now excludes `*.docx`, `*.dotx`, `*.pdf` and `*-documents/`.
  - Updated: README, ARCHITECTURE (components, flow, schema, backups, OpenAI, 6 decision rows), TESTING, DATABASE_SCHEMA, DEVELOPMENT_PLAN, WORD_TEMPLATE (implementation notes), CODEX_PROMPTS.

**Files**
- New:
  - backend/profile.py
  - backend/word_template.py
  - backend/word_pages.py
  - backend/tailoring.py
  - backend/openai_drafting.py
  - backend/documents.py
  - tools/Measure-WordDocument.ps1
  - frontend/src/documents.tsx
  - frontend/src/documents.test.ts
  - tests/word_fixtures.py
  - tests/test_documents.py
- Modified:
  - requirements.txt (python-docx 1.1.2)
  - backend/migrations.py
  - backend/store.py
  - backend/backup.py
  - backend/main.py
  - frontend/src/main.tsx
  - frontend/src/job-dialogs.tsx
  - frontend/src/styles.css
  - frontend/playwright.config.ts
  - frontend/browser/dashboard.spec.ts
  - Start-Nova.ps1
  - Test-Nova.ps1
  - .gitignore
  - tests/test_api.py, test_backup.py, test_matching_phase_two.py, test_inventory_markdown.py (phase 3, schema 3, the `profile_suggestions` key)
  - the docs above

**Tests (real results)**
- pytest: 100 passed, including 14 Phase 3 tests, with the existing AnyIO warning.
- Vitest: 8 passed. The build passed.
- Playwright: 8 passed in Edge with Word checks off, including the full tailor → approve → export → download flow.

**Real-device checks.** These ran on copies in a temporary folder; the owner's files and live database were untouched.
- Analysis of the owner's résumé files:
  - The Desktop résumé (no bullets) is refused, as WORD_TEMPLATE.md expects for the skills example.
  - The Cohere Health and 1-27-26 résumés analyze cleanly.
- Real Word measured the Cohere résumé at 2 pages, with page two starting at the second engagement.
- An end-to-end run with the real template and inventory copies:
  - The check took about 16 s and verified 2 pages.
  - The export passed every check.
  - A PDF visual inspection showed bullets, rules, mixed bold and italic, and links preserved.
  - The cover letter verified at 1 page.
- The v2→v3 migration rehearsal on a backup copy preserved all record counts and produced a verified pre-migration backup.
- No Word process was left running.

**Open issues**
- No live OpenAI drafting request was made; that path is tested with fakes only.
- The owner's 45-paragraph master named in WORD_TEMPLATE.md was not found under that name. The owner picks the template file.
- Prefill surfaced discrepancies for the owner to resolve in the profile, each shown as a separate pending item:
  - the Spark badge name
  - the FAST certification
  - the Amazon position
- Carried over: the `openai_extraction.py` reservation is left open after a successful call that returns no usage data (drafting handles this case correctly).
- PDF export is not implemented (DOCX only).

**Next step:** after the owner restarts Nova and reviews the Phase 3 changes, start Phase 4 (Discovery).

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
