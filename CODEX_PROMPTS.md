# Paste one assignment at a time
Begin with START_HERE.md. Subsequent prompts assume the previous phase passes. If interrupted, ask Codex to read STATUS.md, inspect actual files and resume the unfinished phase.

## 1 · Offline prototype
Read AGENTS.md and all planning files. Build phase 1 only. Use the reference image with Nova branding. Include synthetic edge cases from TESTING.md. Run backend, frontend and browser checks, repair failures, document one-step Windows launch and show me the three review actions. No live integrations.

## 2 · Matching
Follow AGENTS.md and implement phase 2. Build inventory approval, deterministic screening and scoring, validated evidence reuse and atomic budget enforcement for each attempt. Demonstrate the regression cases in TESTING.md with simulated model responses and keep real calls disabled.

## Resuming after another assistant
Read AGENTS.md and DEVELOPMENT_HANDOFF.md, inspect the files it lists and run the tests it names. Confirm the recorded results still hold, then continue with its next step. Update DEVELOPMENT_HANDOFF.md and STATUS.md when done.

## 2a · Backup and restore (pulled forward, done Dec 18)
Implemented ahead of Phase 3. See DEVELOPMENT_HANDOFF.md. The remaining phase 6 backup scope (scheduled runs, rotation, document checks) stays in prompts 4 and 6.

## 3 · Documents (implemented Dec 18, not yet approved; see DEVELOPMENT_HANDOFF.md)
Follow WORD_TEMPLATE.md. Implement phase 3 using a synthetic two-page Word template with mixed formatting. Demonstrate an approved export and an overflow failure. Show original versus revised content. Report any real Word checks still required.

## 4 · Discovery
Implement phase 4 from DISCOVERY.md using simulated Responses API web search results and permitted employer feed fixtures. Demonstrate daily scheduling, safe retrieval, conservative deduplication, evaluation reuse, catch-up and the shared budget under competing usage. Leave paid services and Windows tasks disabled until owner activation. No email setup.

Status (Dec 18, 2026): implemented on `phase-4-discovery`, pending owner review. See DEVELOPMENT_HANDOFF.md.

## 5 · Applications
Implement phase 5 including every approved status, dashboard reminders, interview preparation and a collapsible Ask Nova panel. Verify read-only chat and the separation between drafts and applications.

Status (Dec 18, 2026): implemented locally on `phase-5-tracking`, pending owner review. See DEVELOPMENT_HANDOFF.md.

## 6 · Release
Implement phase 6. Run the full regression suite, verified staged backup round-trip, failure cases and startup checks. Document setup and recovery in plain English. List remaining real-device tests, optional provider activation steps and any unverified limitations. Do not publish or activate services.

Status (Dec 18, 2026): implemented locally on `phase-6-release`, pending owner review. See RELEASE_NOTES.md and DEVELOPMENT_HANDOFF.md.
