# Claude Code instructions for Nova

Nova is developed alternately with OpenAI Codex and Claude Code. The shared rules live in AGENTS.md, imported below. Claude follows them exactly as Codex does. This file only adds Claude-specific notes. If anything here seems to conflict with the shared documents, the shared documents win. Raise the conflict with the owner.

@AGENTS.md

## Mandatory document release gate

The document requirements in AGENTS.md and TESTING.md apply to every change that can affect Nova's drafts. The résumé must fill two pages with verified, relevant content and target 36–54 pt of total page-two bottom whitespace. The cover letter must substantially fill one balanced page, typically with 350–450 supported words. Preserve the approved template and professional writing. Use actual Microsoft Word rendering and the existing bounded fitter. If either document regresses or required Word validation is missing, the change is incomplete.

## Start of every session
1. Read DEVELOPMENT_HANDOFF.md, then ARCHITECTURE.md (current implementation and decisions).
2. Read the planning files named in AGENTS.md that cover the task.
3. Check `git status` and inspect the code you will touch.

## Claude-specific notes
- Preserve the dedicated Outlook alerts-only exception in AGENTS.md. Keep mail access read-only (delegated Mail.Read in its own encrypted cache). The only Graph write is the OneDrive backup copy's `Files.ReadWrite.AppFolder`, in a separate cache (see the secondary backup requirement). Use encrypted local token storage, preserve independent schedules and checkpoint replay, and keep email receipt dates separate from posting dates. Keep employer correspondence out of Nova.
- Preserve the permanent geographic eligibility requirement in AGENTS.md. `backend/geography.py` is a hard gate inside screening, before scoring and evaluation, for every source and manual intake. Explicit foreign restrictions override location metadata, "Remote" alone proves nothing, and unproven jobs stay hidden and unscored for location verification. Keep the work country and state configurable and run `tests/test_geography.py`.
- Preserve alert enrichment (`backend/enrichment.py`) and Quick Delete as AGENTS.md describes. Enrichment runs before screening, reads only robots-permitted pages and public employer boards, and never invents details. Delete reuses archival with a `delete` decision, asks first for jobs with owner work, and offers Undo. Run `tests/test_enrichment_and_delete.py` and `frontend/browser/delete.spec.ts`.
- Preserve manual bullet order as AGENTS.md describes. Keep Add, Remove and editing unchanged. Moving a bullet sets the section's `owner_order`, and `fit_resume`/`use_space` must never add, remove or reorder bullets in such a section. Report a failed page check instead. Run `tests/test_bullet_order.py`, the `documents.test.ts` order tests and `frontend/browser/resume-bullet-order.spec.ts`. Validate one existing résumé in real Word on a scratch copy of a backup.
- Preserve the permanent interview preparation requirements in AGENTS.md. Saved-job preparation is explicit, cached and locally persistent. Keep employer, client and portfolio evidence separate, keep answers hidden until a mock attempt is submitted, and preserve the shared OpenAI budget and existing free preparation sheet.
- Preserve the permanent discovery reporting requirement in AGENTS.md. Manual and scheduled summaries must show recorded outcomes, a separate outdated-and-duplicate count, provider status and credits, and expandable source and exclusion details. Report errors and unavailable historical data explicitly. The summary makes no extra provider calls.
- Preserve the secondary OneDrive backup as AGENTS.md describes (`backend/onedrive_backup.py`). It copies only verified scheduled backups, checks the bytes on OneDrive, rotates only its own scheduled zips, retries hourly without network when idle, and never affects the local backup. Run `tests/test_onedrive_backup.py`. Live checks use the owner's connected account only with approval, and restore tests go to scratch folders.
- Each confirmed job opportunity appears once across all sources and manual intake. Deduplicate before evaluation, preserve all associated user data and keep distinct openings separate. Follow the shared deduplication checks in TESTING.md.
- Preserve unsaved discovery cleanup when either the original posting is provably older than 48 hours or the configured intake timer reaches its limit, currently 72 hours for the owner. Unknown and conflicting posting dates use only the intake timer. Run cleanup locally at startup, every 15 minutes and after discovery. Protect saved and manual jobs, notes, documents, interview preparation and application history. Preserve deduplication, the owner's weekly Saturday 8:30 AM Central schedule and independent Run now.
- Nova's internal LLM features use OpenAI. Claude is only a coding assistant here. Never add Anthropic SDKs or swap Nova's provider.
- Use the existing PowerShell scripts and `.venv`. The commands are:
  - Backend tests: `.\.venv\Scripts\python.exe -m pytest -q`
  - Frontend tests and the type-checked build: `npm.cmd test` and `npm.cmd run build`, run in `frontend`.
  - Browser tests: `npm.cmd run test:browser`. It starts Nova on port 8876 with a temporary database, and every test gets a fresh database through `frontend/browser/fixtures.ts`, so tests must import from there and create their own data.
- The owner may have Nova running on port 8765 with real data. Do not stop it, restore into it, or point tests at `%LOCALAPPDATA%\Nova`.
- Do not commit or push until the owner approves. Before ending work, update DEVELOPMENT_HANDOFF.md and STATUS.md so Codex can continue without this conversation.
