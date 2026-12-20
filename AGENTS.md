# Working agreement
Read START_HERE.md, WORD_TEMPLATE.md, PROJECT_SPECIFICATION.md, MATCHING.md, ARCHITECTURE.md, DATABASE_SCHEMA.md, UI_DESIGN.md, AI_REQUIREMENTS.md, DEVELOPMENT_PLAN.md and TESTING.md. Implement the requested phase end to end. Preserve prior work. Make routine decisions independently. Keep a short STATUS.md listing working features, test results, limitations and the next prompt.

Use synthetic data in development. Keep personal files, credentials, databases, backups and logs outside version control. Do not publish, email, apply, connect a real account, register a scheduled task or incur fees as part of development. Provide opt-in setup for the owner. Keep the employer correspondence inbox outside Nova entirely.

Run applicable tests and builds, fix failures, report actual evidence. Distinguish fixture tests from real Windows, browser, Word and provider checks. Never label an inactive integration as connected. Provide simple PowerShell setup, start and diagnostic commands and a plain-English README.

Read DISCOVERY.md for sourcing rules and required offline tests.

Changes to document generation must pass the document regression gate in TESTING.md. Report any unavailable Word validation or unmet acceptance target.

**Permanent opportunity identity requirement.** Display each confirmed job opportunity once across discovery and manual intake. Resolve duplicates before model evaluation. Require a specific shared link or employer requisition, or corroborated employer, title, location and posting evidence. Keep distinct requisitions separate and preserve saves, notes, documents and application history. TESTING.md defines the regression checks.

# Shared development workflow
The owner alternates between OpenAI Codex (this file) and Claude Code (CLAUDE.md). Both follow the same rules and documents. Neither has private instructions that change Nova's behaviour.

**Before starting**, read DEVELOPMENT_HANDOFF.md first. It records the current state, the last changes and the next step. Then read ARCHITECTURE.md's current-implementation section and the planning files listed above that relate to the task. Inspect the actual code before trusting any summary.

**While working:**
- Follow ARCHITECTURE.md. Keep OpenAI as Nova's only LLM provider, behind the existing adapter and budget guard. Avoid unrelated refactoring and new dependencies unless the task needs them.
- Never open, migrate, restore or overwrite the owner's live database (`%LOCALAPPDATA%\Nova\`) during development. Use temporary databases. A schema change bumps `CURRENT_VERSION` and adds required tables in backend/backup.py. The automatic pre-migration backup must keep working.
- Restore only with the owner's explicit approval.
- Do not commit or push without the owner's approval.

**After finishing**, update DEVELOPMENT_HANDOFF.md (status, changes, files, tests with real results, open issues, next step) and STATUS.md. Update ARCHITECTURE.md for structural changes and DEVELOPMENT_PLAN.md when priorities change. Record decisions in the ARCHITECTURE.md decision table rather than only in chat.
