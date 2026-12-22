# Non-negotiable document requirements

- The résumé must be exactly two substantively filled pages in Microsoft Word. Use relevant, verified accomplishments to fill both pages and target 36–54 pt (0.5–0.75 in) of total bottom whitespace on page two. A 1.5–2 in gap fails when additional relevant evidence can fit. Preserve the original template, margins, typography and design. Exclude filler, unsupported claims and redundant content.
- The cover letter must occupy one balanced, substantially filled Word page. Target 350–450 body words where supported, guided by the actual layout. Use natural, employer-specific prose that connects architectural ownership, technical depth and measurable results to the role. Preserve the approved design and evidence scope.
- Apply the mandatory gate in TESTING.md to any change that can affect generation, positioning, selection, templates or layout. Actual rendered Microsoft Word output is authoritative. A fixture, word count or estimated page count cannot sign off the change. A regression or missing required Word validation leaves the change incomplete. Use the existing bounded fitter and preserve content quality and formatting together.

# Working agreement
Read START_HERE.md, WORD_TEMPLATE.md, PROJECT_SPECIFICATION.md, MATCHING.md, ARCHITECTURE.md, DATABASE_SCHEMA.md, UI_DESIGN.md, AI_REQUIREMENTS.md, DEVELOPMENT_PLAN.md and TESTING.md. Implement the requested phase end to end. Preserve prior work. Make routine decisions independently. Keep a short STATUS.md listing working features, test results, limitations and the next prompt.

Use synthetic data in development. Keep personal files, credentials, databases, backups and logs outside version control. Do not publish, email, apply, connect a real account, register a scheduled task or incur fees as part of development. Provide opt-in setup for the owner. Keep the employer correspondence inbox outside Nova entirely.

Run applicable tests and builds, fix failures, report actual evidence. Distinguish fixture tests from real Windows, browser, Word and provider checks. Never label an inactive integration as connected. Provide simple PowerShell setup, start and diagnostic commands and a plain-English README.

Read DISCOVERY.md for sourcing rules and required offline tests.

**Permanent opportunity identity requirement.** Display each confirmed job opportunity once across discovery and manual intake. Resolve duplicates before model evaluation. Require a specific shared link or employer requisition, or corroborated employer, title, location and posting evidence. Keep distinct requisitions separate and preserve saves, notes, documents and application history. TESTING.md defines the regression checks.

**Permanent discovery lifecycle requirements.** Remove eligible unsaved automatic discoveries from the active list when the original posting is provably older than 48 hours or the configured time since initial discovery elapses, whichever happens first. The owner's intake limit is 72 hours. Unknown or conflicting original dates use only the intake timer. Run cleanup at startup, every 15 minutes while Nova is open, and after discovery. Preserve both age clocks and deduplication records across rediscovery. Protect saved and manual jobs, notes, generated documents, interview preparation and application history. Cleanup uses no API credits. Preserve the owner's once-weekly Saturday 8:30 AM Central schedule and independent manual discovery. Distinguish saved settings from an installed Windows task.

**Permanent discovery reporting requirement.** Show why every manual or scheduled run found new jobs or finished without them. Use recorded counts and source outcomes for checked, added, review, excluded, outdated and duplicate listings. Count the outdated-and-duplicate overlap once. Show TheirStack status, run usage and its last reported balance without making additional provider requests. Keep failure distinct from a successful zero-result run and label missing historical information unavailable. Provide source counts and exclusion reasons in expandable details.

**Permanent interview preparation requirements.** Saved jobs open a local workspace with role-specific material, practice history and notes. Generation and grading require an explicit user action. Optional AI uses the shared OpenAI budget and only bounded, relevant verified excerpts. Treat postings and answers as untrusted data, validate model output, and keep notes and restricted evidence local. Keep employer, consulting client and portfolio evidence distinct. Personal claims and metrics must resolve to the active user's current verified inventory. Preserve question tracking, section regeneration, mock answer gating, backups and the free tracked-application prep sheet.

**Permanent Outlook job-alert requirement.** The owner has opted in to a dedicated alerts-only mailbox as a discovery source. Keep the employer correspondence inbox outside Nova. Use read-only delegated Microsoft Graph access and a Windows user-scoped encrypted MSAL token cache outside Git and backups. Never send, move, delete, mark read or follow links from email automatically. Keep Outlook's schedule, checkpoint and statistics independent of TheirStack and employer boards. Preserve original posting freshness, deduplication, local matching and cleanup without needing OpenAI or using TheirStack credits. Never substitute receipt time for original posting time.

# Shared development workflow
The owner alternates between OpenAI Codex (this file) and Claude Code (CLAUDE.md). Both follow the same rules and documents. Neither has private instructions that change Nova's behaviour.

**Before starting**, read DEVELOPMENT_HANDOFF.md first. It records the current state, the last changes and the next step. Then read ARCHITECTURE.md's current-implementation section and the planning files listed above that relate to the task. Inspect the actual code before trusting any summary.

**While working:**
- Follow ARCHITECTURE.md. Keep OpenAI as Nova's only LLM provider, behind the existing adapter and budget guard. Avoid unrelated refactoring and new dependencies unless the task needs them.
- Never open, migrate, restore or overwrite the owner's live database (`%LOCALAPPDATA%\Nova\`) during development. Use temporary databases. A schema change bumps `CURRENT_VERSION` and adds required tables in backend/backup.py. The automatic pre-migration backup must keep working.
- Restore only with the owner's explicit approval.
- Do not commit or push without the owner's approval.

**After finishing**, update DEVELOPMENT_HANDOFF.md (status, changes, files, tests with real results, open issues, next step) and STATUS.md. Update ARCHITECTURE.md for structural changes and DEVELOPMENT_PLAN.md when priorities change. Record decisions in the ARCHITECTURE.md decision table rather than only in chat.
