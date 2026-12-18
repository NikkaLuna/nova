# Nova status

Phases 1 and 2 are complete, and backup and restore has been pulled forward from Phase 6. **Phase 3 (Word documents) is implemented and committed as a recovery checkpoint, but it is not approved or complete.** One issue is unresolved: excessive white space on page two of generated résumés. DEVELOPMENT_HANDOFF.md holds the detailed session log, changed files and open issues.

Nova serves the local dashboard, sample and manual jobs, screening, save/dismiss/restore, and decision history. Nova matches manual postings automatically on inventory import and on posting creation or updates. Approval is optional for matching. Evaluations that cite unreviewed entries are provisional and rejected facts are excluded. Evaluation reuse and simulated budget protections remain in place.

Add Job and Edit posting support on-demand URL analysis with editable extracted fields and a compatibility preview. Greenhouse, Lever and Ashby use public posting APIs. Permitted pages can fall back to JobPosting metadata or readable HTML.

**Documents (Phase 3).**
- From a saved job, **Generate résumé** or **Generate cover letter** produces a finished, editable Word document in your own template, in one click and usually under a minute.
- Nova drafts from your master inventory (bullets are your exact facts unless OpenAI tailoring is on) and checks every claim against the inventory. It reports posting keywords, fits the résumé to exactly two pages in Word (one page for a letter), and saves the file with the job.
- A one-time setup confirms the template, the prefilled profile and trust in the master inventory. After that, Nova asks only about genuinely new profile details, missing essentials or unsupported claims.
- The preview offers Edit, Regenerate and Download DOCX. Evidence, keyword reports and versions sit in an expandable section, and profile and template management are in Settings.
- After Word verifies two pages, spare room is used for up to two more relevant, distinct bullets, kept only if the page count and section breaks stay clean.
- Cover letters are complete, signed letters in connected prose. OpenAI writes them when it's on; otherwise Nova writes them locally.
- Any saved document without a Word file finishes when opened. Failure reasons are shown with a retry.
- OpenAI tailoring is an optional Settings switch with local fallback.

Backups are verified, uniquely named local copies of the database and the documents folder with SHA-256 manifests. They are made from Settings, from `Backup-Nova.ps1`, or automatically before any database upgrade. Restore runs only offline with explicit approval.

## Verification (December 18, 2026)

- Windows NT 10.0.26300, Python 3.12.1, Node.js 22.11.0, Microsoft Word 16.
- `python -m pytest -q` passed 114 tests, all against temporary databases and synthetic Word files. The existing AnyIO deprecation warning appeared.
- `npm.cmd test` passed 9 tests. `npm.cmd run build` passed.
- `npm.cmd run test:browser` passed 8 Edge tests, including save → Generate → one-time setup → preview → edit → download → one-click cover letter → both downloads → finishing an unfinished résumé, with Word checks off.
- On copies of the owner's résumé, inventory and credentials, with real Word and the actual Cohere Health posting: an earlier-flow résumé finished at 2 pages in 15 s, and a signed prose cover letter was ready at 1 page in 6 s. Both downloaded. The v2→v3 upgrade was rehearsed on a copy of the latest verified backup.

## Limitations

- **Unresolved (blocks Phase 3 approval):** generated résumés can leave excessive white space on page two. The spare-room step reduced it on a test copy, but the owner has not confirmed it is fixed.

- The compatibility evaluator runs locally and has limited posting-language coverage.
- OpenAI extraction and drafting are tested with fakes only. No paid request was made.
- Without Word, page counts must be confirmed by the owner.
- Documents export as DOCX only.
- Scheduled backups, rotation and off-device copies are not built yet.
- Discovery, tracking and reporting remain future work.

## Next prompt

Resolve the excessive page-two white space on generated résumés with the owner (options are in DEVELOPMENT_HANDOFF.md, "Current state"), then ask the owner to approve Phase 3. Only after approval, use the Phase 4 prompt in [CODEX_PROMPTS.md](CODEX_PROMPTS.md) together with DISCOVERY.md.
