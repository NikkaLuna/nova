# Nova status

Phases 1 and 2 are implemented, and backup and restore has been pulled forward from Phase 6. DEVELOPMENT_HANDOFF.md holds the detailed session log, changed files and open issues.

Nova serves the local dashboard, sample and manual jobs, screening, save/dismiss/restore, and decision history. Nova matches manual postings automatically on inventory import and on posting creation or updates. Approval is optional for matching. Evaluations that cite unreviewed entries are provisional and rejected facts are excluded. Evaluation reuse and simulated budget protections remain in place.

Add Job and Edit posting support on-demand URL analysis with editable extracted fields and a compatibility preview. Greenhouse, Lever and Ashby use public posting APIs. Permitted pages can fall back to JobPosting metadata or readable HTML. Duplicate URL aliases are checked before optional model calls. The preview uses local inventory and leaves saved jobs untouched until the owner saves.

Backups are verified, uniquely named local copies with SHA-256 manifests, made from Settings, from `Backup-Nova.ps1`, or automatically before any database upgrade. A failed pre-upgrade backup blocks the upgrade. Restore runs only offline with explicit approval and keeps a verified copy of the replaced data.

## Verification (December 18, 2026)

- Windows NT 10.0.26300, Python 3.12.1, Node.js 22.11.0 and npm 10.9.0.
- `python -m pytest -q` passed 86 tests, including 11 backup and restore tests against temporary databases. Starlette's test client emitted the existing AnyIO deprecation warning.
- `npm.cmd test` passed 7 frontend tests. `npm.cmd run build` passed the TypeScript and Vite production build.
- `npm.cmd run test:browser` passed 7 Edge tests with an isolated database, including creating and verifying a backup in Settings.
- `Backup-Nova.ps1` was checked manually against a scratch database: create, list, verify, approved restore, refusal while Nova is running, and cancellation.
- Earlier, live Greenhouse analysis of the Cohere Health AI Engineer II posting retrieved a $125,000–$145,000 range and a 54/100 provisional score, without saving or changing the existing record.

## Limitations

The compatibility evaluator runs locally and has limited posting-language coverage. Lever, Ashby and the optional OpenAI extraction fallback were tested with fixtures or mocks. No paid request was made. Pages with access controls or script-only content may require pasted text. Scheduled backups, rotation and off-device copies are not built yet. Backups are manual or made before upgrades, and they cover the database only. Discovery, Word workflows, tracking and reporting remain future work.

## Next prompt

After the owner reviews this work and creates a first backup of real data, use the Phase 3 prompt in [CODEX_PROMPTS.md](CODEX_PROMPTS.md) for a Word workflow with a synthetic template.
