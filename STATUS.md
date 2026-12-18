# Nova status

Phases 1 and 2 are implemented. Nova serves the local dashboard, sample and manual jobs, screening, save/dismiss/restore, and decision history. Nova matches manual postings automatically on inventory import and on posting creation or updates. Approval is optional for matching. Evaluations that cite unreviewed entries are provisional and rejected facts are excluded. Evaluation reuse and simulated budget protections remain in place. The SQLite upgrade preserves existing jobs, decisions and preferences and makes a verified copy first.

Add Job and Edit posting support on-demand URL analysis with editable extracted fields and a compatibility preview. Greenhouse, Lever and Ashby use public posting APIs. Permitted pages can fall back to JobPosting metadata or readable HTML. Duplicate URL aliases are checked before optional model calls. The preview uses local inventory and leaves saved jobs untouched until the owner saves.

## Verification

- Windows NT 10.0.26300, Python 3.12.1, Node.js 22.11.0 and npm 10.9.0.
- `npm.cmd run build` passed the TypeScript and Vite production build.
- `python -m pytest -q` passed 75 tests, including posting extraction, duplicate handling, public retrieval safeguards, manual fallback, local preview, optional SDK mocks, inventory and SQLite checks. Starlette’s test client emitted the existing AnyIO deprecation warning.
- `npm.cmd test` passed 6 frontend tests.
- Live Greenhouse analysis of the Cohere Health AI Engineer II posting retrieved a $125,000–$145,000 annual salary range and returned a 54/100 provisional score with 65% coverage using the saved local inventory. Texas eligibility remained unknown. The existing record was detected as a duplicate, and the preview did not save or change it.

## Limitations

The compatibility evaluator runs locally and has limited posting-language coverage. Lever, Ashby and the optional OpenAI extraction fallback were tested with fixtures or mocks. No paid request was made. Public pages with access controls or content that requires browser scripts may require pasted text. Scheduled discovery and Word workflows remain future work.

## Next prompt

When ready, use the Phase 3 prompt in [CODEX_PROMPTS.md](CODEX_PROMPTS.md) for a Word workflow with a synthetic template. The owner can prioritize backup and restore before adding private data.
