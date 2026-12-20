# Claude Code instructions for Nova

Nova is developed alternately with OpenAI Codex and Claude Code. The shared rules live in AGENTS.md, imported below. Claude follows them exactly as Codex does. This file only adds Claude-specific notes. If anything here seems to conflict with the shared documents, the shared documents win. Raise the conflict with the owner.

@AGENTS.md

## Start of every session
1. Read DEVELOPMENT_HANDOFF.md, then ARCHITECTURE.md (current implementation and decisions).
2. Read the planning files named in AGENTS.md that cover the task.
3. Check `git status` and inspect the code you will touch.

## Claude-specific notes
- Each confirmed job opportunity appears once across all sources and manual intake. Deduplicate before evaluation, preserve all associated user data and keep distinct openings separate. Follow the shared deduplication checks in TESTING.md.
- Nova's internal LLM features use OpenAI. Claude is only a coding assistant here. Never add Anthropic SDKs or swap Nova's provider.
- Use the existing PowerShell scripts and `.venv`. The commands are:
  - Backend tests: `.\.venv\Scripts\python.exe -m pytest -q`
  - Frontend tests and the type-checked build: `npm.cmd test` and `npm.cmd run build`, run in `frontend`.
  - Browser tests: `npm.cmd run test:browser`. It starts Nova on port 8876 with a temporary database.
- The owner may have Nova running on port 8765 with real data. Do not stop it, restore into it, or point tests at `%LOCALAPPDATA%\Nova`.
- Do not commit or push until the owner approves. Before ending work, update DEVELOPMENT_HANDOFF.md and STATUS.md so Codex can continue without this conversation.
