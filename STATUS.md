# Nova status

**Second backup copy in OneDrive (December 23, working).** The first copy was checked directly on OneDrive and restored successfully in a test folder. Nova uploads each verified daily backup to the Nova account's OneDrive (Apps → Nova → Nova Backups). It checks each copy on OneDrive's servers and keeps 30 daily, 4 weekly and 12 monthly copies. It never touches your personal OneDrive. To start, open Settings → Backups → Connect OneDrive, sign in as nova.career.alerts@outlook.com and turn copying on.

**Tests (December 23).** All suites pass: 271 backend, 21 frontend, the build, and 17 browser tests. The four older backend failures were outdated test setups. The browser failures came from tests sharing one database and from the test server seeing your real TheirStack key. Each browser test now gets its own fresh database and never sees your keys.

**Automatic Outlook discovery (verified December 23).** On. Today's 8:30 AM scheduled check ran on its own and signed in silently. It found no new emails, because the 7:36 AM manual check had already read this morning's alerts. The next check is tomorrow at 8:30 AM Central.

**Résumé bullet order (December 23).** In the résumé editor, **↑ Up** and **↓ Down** reorder bullets within each role or project, and a preview under the editor updates at once. A section you reorder keeps exactly your bullets and order through saving, reopening and the Word file. Nova's page fitting won't remove, add or move bullets there. If the résumé no longer fits two pages, it tells you instead. Add and Remove work as before. Checked in real Word on a copy of an existing résumé: still two pages with the same formatting and spacing.

**Automatic backups (December 23).** On. The `Nova Backup` task makes a verified backup daily at 9:00 AM Central, without the dashboard, while you are signed in. A missed day is backed up once at the next sign-in. It keeps 30 daily, 4 weekly and 12 monthly scheduled copies and never deletes manual or upgrade backups. A controlled backup and an isolated restore test both passed. Backups are in `%LOCALAPPDATA%\Nova\backups`.

**Alert enrichment and Quick Delete (December 23).** Outlook alert jobs are filled in automatically from the employer's public job board before location screening and scoring. LinkedIn forbids automated reading, so Nova never reads LinkedIn pages and never signs in. Four of your alert jobs were filled this way (Thatch, Unstructured, Banyan Software, Roboyo). Alert jobs with no public posting and only a "United States" label are held under Work location unverified. Opportunities cards have a Delete button with Undo; saved or worked-on jobs ask first. Deleted jobs stay recognized, so discovery never brings them back. 261 backend tests passed; the same four older tests still fail. 19 Vitest tests and the build passed. Edge 13/16, the same three older failures. Restart Nova to load this.

**Geographic eligibility (December 23).** Nova now shows a job only when its posting allows work from the United States and does not exclude Texas. Both are settings (Settings → Discovery → Where you can work). Explicit foreign restrictions such as "Poland Remote" override provider location data. "Remote" alone never counts. Jobs whose location cannot be established are held, unscored, under the Work location unverified filter. The check runs before scoring and AI evaluation for every source and manual intake. Existing records were reviewed after a verified backup: four Akamai Poland jobs left the active list, one GitLab Poland/UK job with your documents was kept and marked excluded, and one saved job (Cohere Health) awaits a location check. Restart Nova to load the change. 251 backend tests passed (37 new); the same four older tests still fail. 19 Vitest tests and the build passed. Edge 12/15, the same three as before.

**Outlook job alerts (corrected December 22, evening).** Real LinkedIn alerts are now parsed card by card: title, company, location and the canonical job link, with headings, navigation and footer text ignored. The three received alerts were reprocessed: 18 listings, 14 unique jobs, all matching the emails. The five misextracted records were removed after a verified backup. Alert listings have no description, so they appear as needing review and are not scored until a fuller copy of the posting is available. Outlook runs daily at 8:30 AM Central through the `Nova Outlook` task.

**Run now.** Home's Run now checks Outlook job alerts, then TheirStack and employer boards, and shows one summary (succeeded, partially succeeded or failed) with expandable counts, errors and per-source details. Settings keeps **Check job alerts now**. Scheduled runs stay independent.

**Tests (Dec 22, evening).** 214 backend tests passed (21 new in tests/test_outlook_linkedin.py). Four older tests fail on the previous commit too: three old-schema upgrade tests and one document-fitter test (`KeyError: 'H-4'`). 18 Vitest tests and the build passed. Edge: 12 of 15 passed. Two older browser tests are out of date (a renamed cleanup label, and setup text hidden because the test server finds the owner's saved TheirStack key); one interview test was flaky and passed on rerun. No TheirStack credits or OpenAI budget were used.

Phases 1–3 are complete and approved. Phase 4 (discovery) is pending the owner's functional review. **Phase 4B.1 is provisionally approved; 4B.2 measurement continues.** **The core roadmap (Phases 1–6) is complete. Phases 5 and 6 are provisionally approved, and Nova is in stabilization and real-world evaluation.** RELEASE_NOTES.md lists owner checks, optional services, limitations and future enhancements. The owner visually approved the regenerated Cohere Health résumé. Backup and restore was pulled forward from Phase 6. DEVELOPMENT_HANDOFF.md records the Phase 3 verification.

Nova serves the local dashboard, discovered and manual jobs, screening, save/dismiss/restore, and decision history. New installations start with no jobs. Schema 9 removes confirmed legacy sample jobs after a verified backup. Nova matches manual postings automatically on inventory import and on posting creation or updates. Approval is optional for matching. Evaluations that cite unreviewed entries are provisional and rejected facts are excluded. Evaluation reuse and simulated budget protections remain in place.

**Professional positioning.** Settings accepts an optional local profile for focus areas and salary targets. When enabled, Nova prioritizes verified professional accomplishments in résumé bullets, builds the summary from job-relevant evidence, and leads the cover letter with a relevant professional example. The saved-job interview workspace uses the same positioning and verified evidence. See README.md for the one-time import.

**Interview Prep.** Saved jobs have role-specific sections, progress, private notes, salary preferences and mock practice. Optional OpenAI coaching is explicit and uses the existing budget. The local path was verified on an isolated Cohere Health backup copy.

The writing refinement synthesizes a professional summary, selects skills with verified professional evidence, and reallocates backend and AI résumé bullets toward the most relevant engagement. An optional newest-first engagement order is stored in the local positioning profile. The local letter can connect architecture, reliability and measured outcomes in distinct paragraphs.

Verified December 19 through the live local application with a temporary database, the real Cohere Health posting and inventory, and the original Word master. The résumé measured two pages and the cover letter one in Microsoft Word. The positioning and letter regression checks passed.

The bounded follow-up restored the résumé's page-two bottom gap from 124 pt to 46 pt and included the verified document intelligence project. The Cohere cover letter is 357 words on one page with a 72 pt bottom gap. The permanent gate in TESTING.md requires Word rendering for sign-off. The Word output checker passed the corrected pair and rejected both earlier sparse documents.

Add Job and Edit posting support on-demand URL analysis with editable extracted fields and a compatibility preview. Greenhouse, Lever and Ashby use public posting APIs. Permitted pages can fall back to JobPosting metadata or readable HTML.

**Documents (Phase 3).**
- From a saved job, **Generate résumé** or **Generate cover letter** produces a finished, editable Word document in your own template, in one click and usually under a minute.
- Nova drafts from your master inventory (bullets are your exact facts unless OpenAI tailoring is on) and checks every claim against the inventory. It reports posting keywords, fits the résumé to exactly two pages in Word (one page for a letter), and saves the file with the job.
- A one-time setup confirms the template, the prefilled profile and trust in the master inventory. After that, Nova asks only about genuinely new profile details, missing essentials or unsupported claims.
- The preview offers Edit, Regenerate and Download DOCX. Evidence, keyword reports and versions sit in an expandable section, and profile and template management are in Settings.
- Word checks the visible bottom gap and page breaks. Nova tries approved spacing, then relevant page-two additions and shorter supported formulations within a bounded number of measurements. A known page-count or page-flow failure blocks résumé export.
- Cover letters are complete, signed letters in connected prose. OpenAI writes them when it's on; otherwise Nova writes them locally.
- Any saved document without a Word file finishes when opened. Failure reasons are shown with a retry.
- OpenAI tailoring is an optional Settings switch with local fallback.

**Phase 6 (pending review).**
- **Analytics:** filters for dates, job family, source and score band. Every rate shows its counts and pending cases. Also days to first human response, posted salary with unknown pay kept separate, estimated time saved from editable baselines, and OpenAI cost and TheirStack credits shown separately.
- **Privacy check:** a read-only scan, also run by Test-Nova.ps1.
- **Backup copies:** `Backup-Nova.ps1 -Action Copy` copies a backup to another drive and verifies it there.
- **Upgrades:** tested from every earlier schema version.

**Phase 5 (provisionally approved).**
- **Applications.** Track any real job: 13 statuses, corrections that keep history, skipped stages, contacts, salary notes, and the posting and submitted documents frozen at submission.
- **Follow-ups on Home.** Done, snooze or dismiss. One is added automatically 7 days after Applied.
- **Interviews.** Dates come from the application timelines, with a free local prep sheet on demand.
- **Ask Nova.** A read-only panel that answers from your records and cites them.
- **No cost.** No new paid calls.

**Phase 4B.1 (provisionally approved).** One-time setup in Settings → Discovery:
- Confirm the target roles.
- Add a free TheirStack API key, which covers LinkedIn, Indeed and company career sites.
- Choose the schedule and credit limits. Defaults: daily, 10 per check, 350 a month.

After that:
- Nova verifies each job with the employer's own board when it can.
- It learns employer boards by itself and checks them free between runs.
- Postings provably older than 48 hours are skipped.
- **Today's shortlist** holds only discovered jobs proven to be within 48 hours; the rest are listed as "Posting date unverified".
- Settings shows coverage, freshness, delay and credit use.
- The live TheirStack key was verified on December 22. The Windows dashboard and scheduled runner share the persisted user credential lookup. One live check added eight records and left 310 provider credits.
- The dashboard reports per-run outcomes, duplicate overlap, provider status and recorded credits. Expand Discovery details for source counts and exclusion reasons. Existing records supply supported historical counts. The summary makes no provider requests.

**Discovery (Phase 4, pending review).**
- **Run now** on Home checks the employer job boards listed in Settings → Discovery (Greenhouse and Ashby, free) and, only if turned on, one OpenAI web search (at most 22¢ per run, off by default). New jobs are screened and scored like manual ones, freshest first. Home shows what the last run checked and found, and whether it failed, finished with problems or found nothing new.
- Only links the search tool actually returned are used. Each one must lead to a verifiable individual posting. Anything else is listed under "Links to check yourself" with the reason, and pasted intake always works.
- The same role found through a board link, an employer feed and manual entry becomes one job with all its links. Different requisition IDs stay separate. Saves, dismissals and history are never changed by a run.
- Scheduling is opt-in through `Register-NovaTasks.ps1`: discovery at 8:30 AM and 4:30 PM Central in Active mode (Mondays at 8:30 in Passive mode), with one catch-up after sleep, and a verified 6:30 PM backup keeping 7 daily, 4 weekly and 12 monthly scheduled copies.

Backups are verified, uniquely named local copies of the database and the documents folder with SHA-256 manifests. They are made from Settings, from `Backup-Nova.ps1`, automatically before any database upgrade, or daily once scheduling is registered. Restore runs only offline with explicit approval.

## Verification (December 18, 2026)

Phase 6 (latest):
- `python -m pytest -q` passed 152 tests, including 4 new in tests/test_release.py.
- `npm.cmd test` passed 15 tests. `npm.cmd run build` passed. `npm.cmd run test:browser` passed 11 Edge tests, including Analytics.
- PowerShell 5.1 parses Test-Nova.ps1, Backup-Nova.ps1 and Start-Nova.ps1 with 0 errors.
- Privacy check on this repository: no findings.

Phase 5:
- `python -m pytest -q` passed 148 tests, including 6 new in tests/test_tracking.py.
- `npm.cmd test` passed 13 tests. `npm.cmd run build` passed. `npm.cmd run test:browser` passed 10 Edge tests, including the new tracking flow.

Phase 4B.1 (latest):
- `python -m pytest -q` passed 142 tests, including 7 new in tests/test_discovery_theirstack.py.
- `npm.cmd test` passed 11 tests. `npm.cmd run build` passed. `npm.cmd run test:browser` passed 9 Edge tests.
- Real check: a public Greenhouse board through the runner on a scratch database. 9 of 12 postings were provably older than 48 hours and skipped; 3 were added as date-unverified.
- The hourly Task Scheduler trigger was built in memory only; no task was registered.

Phase 4 (latest):
- `python -m pytest -q` passed 135 tests: 16 new (15 in tests/test_discovery.py plus the v3→v4 upgrade), with the health and v2 upgrade checks updated. The existing AnyIO deprecation warning appeared.
- `npm.cmd test` passed 11 tests. `npm.cmd run build` passed. `npm.cmd run test:browser` passed 9 Edge tests, including Run now with no sources and saving discovery settings with no outside requests.
- Real check: one public Greenhouse employer board through `python -m backend.runner discover` on a temporary database. 12 postings were checked and added, and a second run added 0. Texas eligibility stayed unknown where the posting didn't say.
- `Register-NovaTasks.ps1` status mode ran, and the task definitions were built in memory. **No task was registered.** No paid request was made. Pricing was checked against OpenAI's published pricing and model pages.

Phase 3:

- Windows NT 10.0.26300, Python 3.12.1, Node.js 22.11.0, Microsoft Word 16.
- `python -m pytest -q` passed 119 tests against temporary databases and synthetic Word files. The existing AnyIO deprecation warning appeared.
- `npm.cmd test` passed 9 tests. `npm.cmd run build` passed.
- `npm.cmd run test:browser` passed 8 Edge tests, including save → Generate → one-time setup → preview → edit → download → one-click cover letter → both downloads → finishing an unfinished résumé, with Word checks off.
- The running résumé-generation API used an isolated database, the actual Cohere Health posting, the original 45-paragraph master and the same 24 evidence bullets and seven skills in both versions. Word measured 104 pt of total bottom whitespace on page two at the checkpoint and 38 pt after optimization. Page one measured 45 pt in both. Both pages of the new export were visually checked using the PDF rendered by Word.
- Word also verified exactly two pages for Python Backend Engineer, Data Platform Engineer and Enterprise Integration Engineer test postings. Some of those documents retained 71 pt at the bottom of page two after the bounded search.

Cover-letter fix (stabilization, Dec 18):
- `python -m pytest -q` passed 155 tests (3 new in tests/test_cover_letters.py).
- The UnitedHealth Group letter, regenerated in an isolated copy of a verified backup and measured in real Word: 309 words, one page, 78% full, clients named as consulting engagements.
- Not run: the Edge suite (no frontend change) and a live OpenAI letter.

Excluded jobs hidden by default (Dec 18, night):
- Opportunities, Saved and Home leave out excluded jobs. **Show excluded jobs** in the listings brings them back, and the choice is remembered in the browser. The Excluded filter always shows them, and restored jobs stay visible.
- Display only: records, reasons, deduplication, analytics and screening are unchanged. 16 Vitest, the build and 11 Edge tests passed. Backend tests were not rerun because no backend file changed.

Software engineering focus (Dec 18, night):
- Search, scoring and recommendations target software, backend and AI engineering first. Data roles are secondary, and ETL, SQL, reporting and BI work ranks lower. Edit the lists in Settings → Discovery.
- 160 pytest (4 new in tests/test_roles.py), 15 Vitest, the build and 11 Edge tests passed. No TheirStack or OpenAI call was made.
- In an isolated copy of a verified backup, the five software and AI jobs score 75–100 and the six data and BI jobs 27–72.
- Not tested: the new TheirStack filters against the live service.

Final cover-letter typography (Dec 18, night):
- `python -m pytest -q` passed 156 tests, run in three parallel groups. No frontend change, so the frontend and Edge tests were not rerun.
- The Cognizant letter, regenerated in an isolated copy of a verified backup and checked in real Word: same text (302 words), 12 pt, 1.25 line spacing, 12 pt between paragraphs, one page. It ends about 1.8 inches above the page bottom, short of the 0.75–1 inch aim, because every spacing setting is already at its requested maximum.

Cover-letter formatting (Dec 18, evening; superseded by the entry above):
- The GitLab letter, regenerated in an isolated copy of a verified backup and measured in real Word: same text, 12 pt, 1.15 line spacing, one page, 87% full.
- Analytics now converts UTC timestamps to Central days, so evening records count on the right day.
- Backend tests: 156 passed, after that fix.

## Limitations
- Locally drafted letters reuse inventory wording, so they can echo résumé bullets. Opt-in OpenAI drafting is instructed to synthesize instead.

- Space may remain when the remaining relevant evidence cannot fit without a broken page or a third page, or when the measurement limit is reached.

- The compatibility evaluator runs locally and has limited posting-language coverage.
- OpenAI extraction and drafting are tested with fakes only. No paid request was made.
- Without Word, page counts must be confirmed by the owner.
- Documents export as DOCX only.
- Off-device backup copies are not built yet.
- TheirStack is tested only with a fake transport, and the first real request will use the owner's free credits. Its posting dates are day-only with an undocumented timezone, so some genuinely fresh postings from the previous day appear as unverified. Free-plan data is licensed for evaluation only.
- Employer boards can't prove freshness, because none documents an original publication date.
- Email alerts (4B.3) and Dice coverage are not built.
- Interview prep and Ask Nova are local and rule-based. Ask Nova understands a fixed set of question types, and interview prep does no company research. Model-assisted versions are not built.
- Follow-ups appear only in the dashboard; there are no notifications, by design.
- Paid web search is tested only with a fake client. The first real search should be watched in Settings → Budget.
- Passive mode's separate salary and fit thresholds are not built yet; passive changes only the schedule.
- Records without a strong identifier (board posting ID or a specific URL) are never merged automatically.
- A job already in Nova is not removed from view when a later run finds its posting expired. The source row records "expired".
- Scheduled tasks run only while the owner is signed in.
- Tracking and reporting remain future work.

## Next prompt

None scheduled. Nova is in stabilization: the owner validates it through normal use (RELEASE_NOTES.md checklist) and will ask for targeted fixes or enhancements. 4B.2 stays open. 4B.3, optional enhancements and paid plans stay deferred until the owner approves them.

**Discovery schedule and cleanup.** The default is Saturday at 8:30 AM Central. Settings can disable automatic discovery or change its days, times and frequency. Eligible unsaved discoveries are archived when the original posting is provably older than 48 hours or the configured intake limit expires, three days by default. Cleanup runs on launch, every 15 minutes and after discovery. Legacy rows with uncertain intake remain protected.

**Single opportunity per opening.** Schema 8 consolidates confirmed duplicates before matching and retains source links and user history. The live Affirm example went from three entries to one with all links preserved. The backup verified, and 43 focused tests and the frontend build passed.

Verified on December 20 that live unsaved expiration is set to 72 hours and the saved discovery schedule is once weekly, Saturday at 8:30 AM Central. Four lifecycle tests passed, including replay without resetting the timer. No Windows discovery task was registered at verification.
