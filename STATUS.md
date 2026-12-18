# Nova status

Phases 1–3 are complete. The owner visually approved the regenerated Cohere Health résumé. Backup and restore was pulled forward from Phase 6. DEVELOPMENT_HANDOFF.md records the Phase 3 verification.

Nova serves the local dashboard, sample and manual jobs, screening, save/dismiss/restore, and decision history. Nova matches manual postings automatically on inventory import and on posting creation or updates. Approval is optional for matching. Evaluations that cite unreviewed entries are provisional and rejected facts are excluded. Evaluation reuse and simulated budget protections remain in place.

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

Backups are verified, uniquely named local copies of the database and the documents folder with SHA-256 manifests. They are made from Settings, from `Backup-Nova.ps1`, or automatically before any database upgrade. Restore runs only offline with explicit approval.

## Verification (December 18, 2026)

- Windows NT 10.0.26300, Python 3.12.1, Node.js 22.11.0, Microsoft Word 16.
- `python -m pytest -q` passed 119 tests against temporary databases and synthetic Word files. The existing AnyIO deprecation warning appeared.
- `npm.cmd test` passed 9 tests. `npm.cmd run build` passed.
- `npm.cmd run test:browser` passed 8 Edge tests, including save → Generate → one-time setup → preview → edit → download → one-click cover letter → both downloads → finishing an unfinished résumé, with Word checks off.
- The running résumé-generation API used an isolated database, the actual Cohere Health posting, the original 45-paragraph master and the same 24 evidence bullets and seven skills in both versions. Word measured 104 pt of total bottom whitespace on page two at the checkpoint and 38 pt after optimization. Page one measured 45 pt in both. Both pages of the new export were visually checked using the PDF rendered by Word.
- Word also verified exactly two pages for Python Backend Engineer, Data Platform Engineer and Enterprise Integration Engineer test postings. Some of those documents retained 71 pt at the bottom of page two after the bounded search.

## Limitations

- Space may remain when the remaining relevant evidence cannot fit without a broken page or a third page, or when the measurement limit is reached.

- The compatibility evaluator runs locally and has limited posting-language coverage.
- OpenAI extraction and drafting are tested with fakes only. No paid request was made.
- Without Word, page counts must be confirmed by the owner.
- Documents export as DOCX only.
- Scheduled backups, rotation and off-device copies are not built yet.
- Discovery, tracking and reporting remain future work.

## Next prompt

Implement Phase 4 using [CODEX_PROMPTS.md](CODEX_PROMPTS.md) and [DISCOVERY.md](DISCOVERY.md).
