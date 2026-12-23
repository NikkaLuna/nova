# Acceptance checks

## Required document-generation regression gate

Apply this mandatory gate to changes affecting résumé or cover-letter generation, professional positioning, content selection, validation, templates or pagination. Use focused fixtures and one bounded end-to-end check through the running app with the evidence-rich Cohere Health AI Engineer II snapshot, owner-provided inventory and approved original master in an isolated database. Never write to the master or add the owner's data to fixtures. If Microsoft Word validation is unavailable, or an affected document regresses, validation is incomplete and the change cannot be signed off.

| Area | Acceptance criteria |
| --- | --- |
| Template | Preserve the approved Word page setup, typography, heading order, list formatting and valid link targets. Keep the letterhead and approved letter spacing. Inspect the rendered pages for clipped text, stranded headings, split bullets and awkward gaps. |
| Résumé | Actual Word output must contain exactly two meaningfully filled pages. Target 36–54 pt (0.5–0.75 in) of total paper-edge whitespace on page two. A 1.5–2 in gap fails when additional verified accomplishments fit. Test an unused candidate from a section ending on page one when it can improve page two. Reuse the bounded fitter and exclude irrelevant or repeated claims. |
| Résumé content | Retain a synthesized professional summary, verified role-specific skills, correct employer and client attribution, chronological engagement order and role-relevant emphasis. Relevant verified document intelligence and retrieval work can replace a weaker portfolio project. Keep it separate from paid work. |
| Cover letter | Actual Word output must contain one substantially filled and balanced page. Aim for 350–450 supported body words, adjusting to actual layout. A half-page result fails the evidence-rich review. Use employer-specific prose to show architecture, engineering decisions, reliability or measurable impact, and why that work matters. Avoid copied bullets, repetitive transitions and filler. |
| Evidence | Trace skills and substantive claims to eligible inventory records. Preserve attribution, employment titles, ownership, the original scope of metrics, and the difference between professional and project work. Skip unsupported claims. Local generation meets these checks, and optional AI preserves the same rules and shared budget. |

Run `./tools/Test-WordOutput.ps1 -ResumePath <resume.docx> -CoverLetterPath <letter.docx>` on the evidence-rich pair. It checks actual Word page counts and visible bottom gaps, including page one of the résumé. Then visually inspect all pages and verify template fidelity, attribution, evidence and writing quality. Record the results in DEVELOPMENT_HANDOFF.md. If another posting lacks enough evidence, document that limitation without padding. A known page-count or page-flow failure must still block export. Estimates, word counts and fixtures do not replace Word rendering.
Use pytest, frontend tests and a browser smoke test. Record operating system, commands, results and unavailable checks.

Use table-driven fixtures for screening and scoring and a temporary SQLite database for persistence, competing budget reservations and restores. Simulate providers and retrieval in regression tests. Keep browser smoke coverage focused on owner workflows. Run the existing Phase 1 suite when changing shared behavior.

**Browser test isolation (permanent).**
- Every Playwright test imports `test` and `expect` from `frontend/browser/fixtures.ts`. Its automatic fixture posts `/__test__/reset`. Only `tests/browser_app.py` answers that request: it shuts down the current Nova app and starts a new one on a new empty database in the suite's temporary folder.
- Each test creates the data it needs, so no test may rely on another test's records or on file order.
- The test server never sees the owner's credentials. It removes `THEIRSTACK_API_KEY` and `OPENAI_API_KEY`, and stubs the Windows user-environment key lookup.
- After changing browser tests, run the suite normally and with `--repeat-each=2`, and run any changed test on its own.

1. Remote Texas $125k Python role qualifies. Hybrid Austin and Texas-excluded remote roles fail. $109,999 ceiling fails. $110k passes the pay rule. $100–135k and unknown pay remain visible with uncertainty. Standard contract fails. Contract-to-hire stays flagged. Five years and finance alone never force exclusion. Incomplete URL supports paste. Save, dismiss, restore and restart preserve history.
2. A fake metric, invented skill, fabricated quote, invalid or rejected fact ID, and hostile posting instructions cannot enter scoring or approved output. Reject malformed structured responses. Import an inventory and verify eligible existing and newly added jobs are evaluated without approving entries. Matches that rely on unreviewed entries are provisional. Assert reproducible scores, coverage and placement from the same fixtures, and zero model calls on confirmed exclusions. Assert that matching inputs reuse an evaluation, and material posting, inventory and version changes invalidate reuse. Test competing reservations at the Central day, month and 200-evaluation limits. A denied retry never reaches the provider. An uncertain timeout keeps its reservation across restart. Replaying reconciliation must not charge or release it twice.
3. Confirm original file hash unchanged. Check fonts, mixed runs, color, bullets, spacing, page count and approval gate. Force overflow and a missing renderer. Never claim an unverified page count.
4. Follow DISCOVERY.md acceptance cases. Repeat a web result, cross-source listing and interrupted run. Check one canonical job and all links. One failed provider cannot hide successful results. Test sleep, DST and overlapping runs without mail access.
5. Drafts never count as applied. Changing a stage preserves dates and submitted files. Snoozed reminders return. Chat cites records or acknowledges missing evidence.
6. Two applications, one interview and one pending yield 1/2 with one pending. Verify charts against raw records. Restore a verified backup into staging and check representative records and linked documents. Test a missing file, a checksum mismatch and a database integrity failure. A failed check leaves the current data and last verified backup intact. Confirm no secrets in logs, backups or repository.

Backup and restore (pulled forward from 6) • Use temporary databases only. Two backups made at the same moment get distinct names and never overwrite each other. Tampered bytes, edited record counts and a renamed folder fail verification. A corrupt, missing or unsupported-version database cannot be backed up and leaves no partial folder. Restore without approval changes nothing. A damaged backup is refused before the live file is touched. A successful restore makes a verified pre-restore backup that can return the replaced data. An unreadable live database is preserved byte for byte. Restoring a version 1 backup upgrades on the next start after a new pre-migration backup, and an existing `.v1.bak` stays untouched. A failed pre-migration backup leaves the database at its old version. The API offers no restore route. Check Backup-Nova.ps1 refusing to restore while Nova responds and cancelling on anything but `RESTORE`.

Visual check • Compare the desktop dashboard against layout-reference.png. Check the Andrea greeting, readable contrast, no button transitions, and a fully static header with reduced motion.

URL analysis • Test Greenhouse, Lever and Ashby fixture responses, structured JobPosting HTML and permitted plain HTML. Cover expired and inaccessible pages, incomplete descriptions, non-annual or conflicting pay, duplicate aliases, and a manual fallback. Verify that a hard exclusion has no compatibility score. Analyze a real public posting with the paid fallback disabled and confirm the preview leaves saved jobs untouched.

Run matching-cases.json as table-driven screening tests in phases 1 and 2. Test a six-year requirement against a candidate with fewer years. It must pass the years filter but show the qualification gap. Check that equally suitable established employers outrank startups and government status alone has no penalty.

Use shortlist-cases.json after screening to test daily placement independently of score. Re-run the 5–10 year example with five verified relevant years and expect daily placement. Confirm the review group states the missing domain experience.

Compare the two mixed-duty cases at identical pay. Flag travel, interview logistics, infrastructure and salary uncertainty for the AI automation case. Exclude the infrastructure-first case.

Check that the new Technical Skills block follows Summary, includes only approved skills and retains bold label, manual break and spaced middle dots. Verify both Professional Experience and Technical Projects remain populated. Retest two-page fit.

Phase 3 as implemented (Dec 18) • tests/test_documents.py uses a synthetic template (tests/word_fixtures.py) with mixed runs, color, native list bullets, hyperlinks and no Technical Skills paragraph, plus a deterministic stand-in renderer. It covers:
- structure detection and table rejection
- an unchanged master hash, and template import creating zero inventory records and only pending profile suggestions
- profile source merging, with the owner's edits keeping their confirmation
- drafts that use exact fact text, exclude rejected facts and block unapproved claims
- byte-identical unchanged lines, Technical Skills formatting, bullets and links in the export
- overflow and sparse pages
- the missing-renderer confirmation path
- fake metrics, invented skills, invented fact IDs and uncited bullets
- leftover template text, unapproved links and hidden text
- the cover letter
- opt-in OpenAI wording: off by default, invalid proposals rejected, no personal identifiers sent, settlement, and budget refusal before any call
- backups with linked documents, tampering and restore
- the v2→v3 upgrade with a pre-migration backup
- the API flow

Phase 4B.1 (Dec 18) • tests/test_discovery_theirstack.py uses a fake TheirStack transport and fixture boards. It covers:
- the conservative date rules: day-only dates counted from UTC+14, reposts, and board timestamps used as upper bounds only
- the search body containing no personal data
- verification with the employer's board, learning the board with its company, and skipping stale findings
- blurred results going to review, and the credit ledger
- incremental retrieval without double charges (watermark plus `job_id_not`) and the 60-minute gap
- the monthly limit, zero balance, missing key and 402 handling
- the free-only hourly checks and the daily TheirStack slot, with no hourly checks in passive mode
- the coverage report, preference confirmation and the v4→v5 upgrade with its backup
Real check: a public Greenhouse board through the runner on a scratch database. 9 of 12 postings were provably older than 48 hours and skipped; 3 were added as date-unverified. No TheirStack request was made (no key was configured).

Phase 4 as implemented (Dec 18) • tests/test_discovery.py runs DISCOVERY.md's offline acceptance cases with fixture feeds, a fake OpenAI client and temporary databases:
- one role from an employer feed, a web result and manual intake grouped into one job with both links; a different requisition ID kept separate; replay keeping decisions and reusing evaluations
- confirmed exclusion with no evaluation call, expired posting, missing date, conflicting pay kept unknown, hostile listing text kept inert
- invented links (model text) ignored, generic pages, non-JSON-LD pages, blocked redirects and non-HTTPS links kept for manual review, 404 as expired, pasted intake still available
- the retrieval policy against DNS rebinding, cross-site and HTTP redirects and oversized bodies
- the 22¢ reservation, reconciliation, `store=False`, one tool call and no personal identifiers in the request; extra search actions keep the reservation, a 4xx refusal releases it, a timeout keeps it
- $0.08 left refusing a 9¢ request, the writing floor blocking search while a racing document reservation still fits once, free feeds and intake still working
- morning, afternoon, catch-up, manual, passive weekly, missing mode and an overlapping run; restored-job and owner-edit refresh rules
- `GET` endpoints never running discovery; settings validation; 30/4/12 rotation; the 9:00 AM Central slot with one catch-up after missed days; scheduled backup sparing other backups; runner CLI and log
The v3→v4 upgrade test checks the pre-migration backup and the new tables. The Edge suite covers Run now with no sources and saving discovery settings without network requests. Real checks: one public Greenhouse board through `python -m backend.runner discover` on a temporary database; `Register-NovaTasks.ps1` status mode and in-memory task definitions (no task registered).

Streamlined workflow (Dec 18) • tests/test_streamlined_documents.py covers:
- one-time setup in place of individual approvals: trust leaves review states unchanged, and rejected facts are never usable
- differing wording shown but not asked about; new items asking once
- one-click generation producing a ready, page-verified DOCX with exact-fact bullets, a preview, job association and recorded evidence
- edits finishing automatically, with an unsupported number asking first while the last file stays downloadable
- regeneration
- cover letters, and a missing Word still finishing with a notice
- trust refreshing match evidence only when it changes
- OpenAI tailoring as a Settings opt-in:
  - invented metrics and out-of-group citations rejected, with local fill
  - no name, contact, links or section labels sent
  - budget settled
  - provider failure and exhausted budget falling back to local drafting
- the API flow
- finishing a résumé left unfinished by the earlier flow
- export-failure reasons kept until a retry succeeds
- the local cover letter as signed, connected prose
- the OpenAI full-letter pass: placeholders resolved locally, no names, contact details or employer labels sent, invented claims falling back to the local letter, and an invalid middle paragraph dropped
- both files downloadable for one job
- page-two trials can add more than two distinct relevant bullets, skip weak leftovers, and continue with shorter sourced text when a longer bullet overflows
- profile import order leaves each template engagement under the correct employer
- a known one- or three-page result does not export through the one-click flow
- an addition refused when it would strand a section title, or when it nearly copies a bullet already shown
- stranded-title detection

The browser test covers save job → Generate résumé → one-time setup (template, profile, trusted inventory) → finished preview → Edit → Download → one-click cover letter (signed, prose) → both downloads from the Documents list → opening an unfinished résumé finishes it → Settings. Real Word checks are run separately on copies, never on the master.

Phase 3 • Test a sparse second page and a nearly full one. Compare text and link targets before and after balancing. Check for exactly two rendered pages without split bullets or orphan headings.

Phase 5 (tests/test_tracking.py, Dec 18, 2026): drafts never count as applied; a later stage, a later export and a posting edit keep the earlier dates, the posting snapshot and the frozen submitted file (served only after its checksum matches); corrections and removals keep their history and the last status can't be removed; only interviews may have future dates; snoozed follow-ups return, and the automatic follow-up closes on a response; interview prep cites only inventory facts and labels missing company research; Ask Nova cites records, admits when it has no evidence and changes nothing; the v5→v6 upgrade runs after a verified backup. The Edge suite tracks a job from the dialog through Applied, a phone screening, notes, interview prep and Ask Nova.

Phase 6 (tests/test_release.py, Dec 18, 2026):
- Analytics matches raw records. Two applications, one interview and one pending give 1/2 with one pending. Drafts and sample jobs never count.
- The response median, salary bins with unknown pay kept separate, family and date filters, the baselines and separate OpenAI and TheirStack costs are all checked.
- The privacy scan flags a tracked key pattern, a tracked database file and a real key value inside a backup, without printing any of them.
- Off-device copies verify at the destination and refuse to overwrite.
- A clean install creates the current schema without a backup. A version-1 database upgrades to the current version after a verified backup and keeps its records.
- The Edge suite opens Analytics, switches a chart to its table view and saves baselines.
- A real clean-machine install remains an owner check (RELEASE_NOTES.md).

## Permanent opportunity identity gate

- A single confirmed opening appears once across manual intake, employer feeds, aggregators and web results. Tracking variants and repeated discovery must resolve to the same job. Group verified identity before matching can use API credits.
- Exercise several external listing IDs pointing to the same opening. Require a specific shared posting or application URL, an employer requisition, or agreement on employer, normalized title, location and the substantive posting body. Keep different requisitions, locations, or canonical employer applications separate. A generic careers page and a similar title do not prove identity.
- Upgrade a copy of a database with confirmed duplicates. Verify the backup, saved status, decision notes, original source URLs, document revisions and application timelines. Check that replay cannot recreate a consolidated listing. `tests/test_job_identity.py` covers the identity rules, repeated discovery, matching order and conservative merge.

## Permanent geographic eligibility gate

- Geographic eligibility is a hard gate applied in screening before any score or evaluation. `tests/test_geography.py` must keep passing these cases: Poland Remote excluded; Canada Remote excluded; Europe Remote excluded; United States Remote eligible when Texas is permitted; US Remote excluding Texas excluded (an "except" list, "not able to hire residents of Texas", "residents of Texas are not eligible", or an eligible-state list without Texas); worldwide remote explicitly allowing US employment eligible; remote with an unknown country held for verification; conflicting US location metadata with an explicit foreign restriction excluded (the real Akamai "Poland Remote" postings geocoded as Poland, Maine).
- Also check place-name context (New Mexico, Indiana, Georgia, Poland, Maine and a "Poland-based team" that is not a restriction), configurable country and state with TheirStack's upstream country code following the setting, and every source (TheirStack, Outlook alerts, LinkedIn, Indeed, Greenhouse, Ashby, Lever and manual intake) excluding a foreign posting locally.
- Verify that a foreign discovery is archived at intake without an evaluation call and is skipped as a duplicate when rediscovered. A held job never reaches evaluation and appears only under the Work location unverified filter. The one-time review of existing records archives only unprotected discoveries, keeps saved and worked-on jobs flagged, changes only geographic findings, and picks up any job stored later without an assessment. Before running that review on real data, create and verify a backup and compare every other table afterwards.

## Permanent alert enrichment and Quick Delete gates

- `tests/test_enrichment_and_delete.py` must keep passing, with every request answered by fixture routes. An alert listing is filled from the employer's public board before screening and scoring (description, salary, employment type, experience and posting date), keeps the alert as its attributed source, and uses no TheirStack request. A robots-refused site is asked once per run. A guessed board must prove the employer, and a board naming no company must match the whole company name. Two openings the alert cannot tell apart are not used. An unreadable listing keeps its alert details unchanged and stays held for location verification. Backfill retries once a day and keeps owner edits.
- Quick Delete hides the job at once, Undo restores it, and rediscovery never re-adds it. Source rows, analytics records, documents and application history remain. Saved or worked-on jobs need confirmation (HTTP 428 from the API). Undo never revives a job archived for age or location. `frontend/browser/delete.spec.ts` checks the visible button, no dialog for an ordinary job, Undo and the confirmation for a saved job in Edge.
- Tests never reach the internet: `tests/conftest.py` blocks real connections.

## Permanent secondary backup gate

- `tests/test_onedrive_backup.py` must keep passing against its in-memory Graph stand-in, with no network.
- **Permissions.** Mail stays `Mail.Read` and OneDrive uses only `Files.ReadWrite.AppFolder`, each in its own cache file. The client refuses any Graph URL outside the drive endpoint.
- **What is copied.** Only verified scheduled backups are copied, never manual backups. The zip holds only manifest-listed files, so a stray token file is excluded.
- **Server check.** A copy counts only after it is downloaded back with a matching SHA-256. A mismatched copy is not counted and is replaced later.
- **Failures.** A tampered backup is not copied. Insufficient storage blocks enabling and copying. Offline runs fail cleanly and recover on the next run, and so does a copy deleted from OneDrive by hand.
- **Rotation.** It keeps at most 46 scheduled copies (30/4/12) and never touches manual zips or other files.
- **Destination change.** A new folder or account receives every retained backup again.
- **Fetch.** It rejects unsafe archive members, unpacks verified into an isolated folder, and supports a scratch restore while the live database checksum stays unchanged.
- **Runner.** It logs a copy failure, keeps the local backup and exit code 0, recovers on the next run, and stays quiet with no network when idle.
- **API.** Reading the status makes no network call, and changes need a local request.
- **Live checks** (owner-approved, connected account only): one controlled copy; confirming the file on OneDrive through Graph and by download; a restore of the downloaded copy into a scratch folder; and an unchanged live database checksum.

## Permanent manual bullet order gate

- `tests/test_bullet_order.py` must keep passing.
  - A reordered section keeps every line's id, text, evidence and metadata in the new order through save, reopen, approval, the preview ids and the exported Word file.
  - Add and Remove combined with reordering save exactly as arranged.
  - The fitter refills an unarranged section as before but never adds to, removes from or reorders an arranged one.
  - An arranged résumé that overflows is reported as overflow, with the content kept and the last finished revision still downloadable.
  - Neither the inventory nor another résumé changes.
  - Re-saving older stored content without the flag adds no revision.
  - Disabling either fitter guard must fail the tests.
- `frontend/src/documents.test.ts` covers `moveBullet` (boundaries, the section flag) and the live preview (order, edits, removals and additions).
- `frontend/browser/resume-bullet-order.spec.ts` checks in Edge:
  - visible arrows, disabled at the ends;
  - the preview updating before saving;
  - Remove and Add after moving;
  - the saved, reloaded and downloaded DOCX order.
- Real Word: on a scratch copy of a verified backup, reorder one existing résumé without regenerating it. It must stay at exactly two pages with unchanged margins, paragraph formats and page-two whitespace, and the live database must stay unchanged.

## Production job data

- Check both cleanup thresholds at startup, on the 15-minute sweep, and after discovery. Archive eligible unsaved automatic discoveries when the original posting is proven older than 48 hours or its initial-discovery age reaches the configured limit (72 hours for the owner). At exactly 48 hours the posting is still within the window. Unknown and conflicting dates use only the intake timer. Rediscovery preserves both clocks and suppressed identities. Preserve saved and manual jobs, notes, documents, application history and interview preparation. Verify dashboard counts, zero provider calls and conservative legacy provenance recovery from a verified backup.

- A fresh database has no jobs on launch or restart. Upgrading legacy data backs up the database and verifies the backup before removing confirmed samples. Genuine job decisions, applications and settings survive. `tests/test_sample_jobs.py` checks these cases. Python and Edge suites load synthetic job fixtures into isolated databases.

## Discovery reporting

- Manual and scheduled reports share persisted local outcomes. Check that an outdated duplicate is counted once, a successful zero-result run differs from an error, and the TheirStack cooldown spends zero credits. Reconstruct older runs from their audit rows only where the outcomes are supported. Opening the summary or expanding its details must use no provider calls.

## Saved-job interview preparation

- Saving or opening a job must create no AI request. Check explicit generation, section regeneration, cache reuse, the shared budget and structured output validation. The live provider is replaced by a fixture in automated tests.
- Check the source and scope of every personal claim. Reject withheld facts, hide revoked facts, distinguish employer, client and portfolio, and keep notes local. The posting's compensation and local targets have separate labels.
- In Edge, open preparation from a saved job. Submit an answer before revealing the suggested answer. Reload to verify progress and notes. Check the verified upgrade path and preservation of the existing application prep sheet. Validate real relevance in a copy of an existing backup with a genuine saved posting.

## Outlook job-alert discovery

- Use synthetic forwarded and direct alerts in automated tests. Verify multiple listings per email, blank posting date, stale and duplicate suppression, ignored activation mail, protected URL handling, remote screening and local intake.
- Simulate interrupted Graph paging, repeated messages, restart, overlapping checks and missed scheduled slots. Advance the checkpoint only after a complete inbox check. Test separate Central-time schedules and no employer-board, TheirStack or OpenAI requests from an Outlook-only run.
- Verify that Graph uses only GET for inbox access, follows pagination only within the Graph inbox, and uses silent refresh for a cached session. On Windows verify that the same user can read the encrypted cache from another process. Real mailbox and Task Scheduler checks require authorizing the dedicated mailbox first.
- `tests/fixtures/outlook/` holds sanitized copies of real LinkedIn alert emails (personal details, tokens and tracking removed). `tests/test_outlook_linkedin.py` must extract exactly the listed cards from each, with no headings, navigation or footer text, and must keep doing so for Safe Links forwards, daily-alert headings and plain-text forwards. Add a sanitized fixture whenever a real alert format is misparsed.
- Combined Run now: test with fake Graph and TheirStack transports that Outlook runs first, cross-source duplicates join one job with both attributions, one failing source leaves the other's results, the shared lock blocks overlap, and disabled sources make no request.
