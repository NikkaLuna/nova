# Delivery order
Each phase ends with a working local build, tests, owner instructions and a record of unverified dependencies. Keep sample data isolated. The owner can stop after any phase.

## Permanent document requirements

All future phases and maintenance must preserve Nova's two-page, substantively filled résumé and one-page, balanced cover letter in Microsoft Word. The résumé targets a 36–54 pt total bottom gap on page two using verified, nonredundant accomplishments. The professionally written cover letter targets 350–450 supported words, guided by rendered page use. Both retain the template and evidence accuracy. Do not sign off any affected change until it passes the mandatory Word regression gate in TESTING.md. Reuse the existing fitter and keep verification bounded.

1. Offline dashboard. Build the real React/FastAPI/SQLite foundation, launcher, sample job cards, manual intake, deterministic filters, save, dismiss, restore and inspection. Use labeled fixture scores. No provider calls.
2. Evidence and matching. Add inventory review, local eligibility screening, deterministic scoring, evidence validation, evaluation reuse and a mock SDK adapter. Build the shared SQLite budget guard for every billable attempt. Live model configuration remains optional.
3. Word workflow. Implement approved fact selection, summary, bullet replacement, visual comparison, two-page checks, cover letters and versioning. Reuse the shared budget guard and evidence validation. Start with a synthetic template.
4. Discovery. Implement DISCOVERY.md with mocked search and employer feeds, safe source retrieval, conservative deduplication, scheduling, active/passive modes and Run Now. Reuse local screening, cached evaluations and the shared budget guard. Provide explicit opt-in Windows activation.
5. Tracking. Add application timeline, reminders, interview preparation and Ask Nova. Reuse the shared safeguards for any model-assisted features.
6. Reporting and release. Add analytics, verified backup and recovery, privacy checks, setup and diagnostics. Test a clean Windows install and upgrades.

Use the phase-specific regression checks in TESTING.md. Keep these safeguards in the existing Python services and SQLite database.

Before entering real data, test backup and restore. The owner can prioritize phase 6 backup work earlier. Real template validation and account setup happen separately when ready.

## Current order • updated December 18, 2026
The owner chose to pull backup and restore forward from phase 6 before phase 3, because real inventory data is already in use.

| Step | State |
|---|---|
| 1. Offline dashboard | Done |
| 2. Evidence and matching | Done |
| 6a. Backup and restore, pulled forward | Done. Verified, uniquely named manual and pre-migration backups. Offline restore with approval and a pre-restore copy. See ARCHITECTURE.md. |
| 3. Word workflow | Done and approved by the owner (Dec 18). Further page-two whitespace optimization is an optional, low-priority enhancement. Recovery checkpoint `67fd12b`; final layout `a6cba93`. Streamlined at the owner's request the same day. One-time setup (template, profile, trusted inventory); one-click Generate with automatic validation, ATS analysis, Word page fitting and export; preview with Edit, Regenerate and Download; OpenAI tailoring as a Settings opt-in with local fallback. Exports are write-once and covered by backups. See DEVELOPMENT_HANDOFF.md. |
| 4. Discovery | Implemented Dec 18, **pending owner review**. Employer feeds, opt-in paid web search, Run now, schedules with catch-up, review list, opt-in Task Scheduler, scheduled backup with 7/4/12 rotation. See DEVELOPMENT_HANDOFF.md. |
| 4B. High-freshness multi-source discovery | **4B.1 provisionally approved (Dec 18)**; the owner confirmed live TheirStack discovery works. **4B.2 stays open** as ongoing real-world measurement on the free tier, alongside later phases. 4B.3 (email alerts) is deferred until the owner approves it. No paid plan. |
| 5. Tracking | **Provisionally approved (Dec 18)** on automated tests; the owner validates it through normal use. Branch `phase-5-tracking` (`bd1081d`). It has no dependency on 4B.2: tracking, reminders, interview prep and Ask Nova use stored jobs, documents and evaluations, whatever source found them. Scope: every approved status with corrections and skipped stages; dates, posting snapshot, contacts, salary notes and frozen submitted documents; Home follow-ups (complete, snooze, dismiss); interview dates, notes and on-demand preparation; a read-only Ask Nova panel that cites records. Interview prep and Ask Nova run locally at no cost. Model-assisted versions are deferred and would reuse the budget guard. |
| 6. Reporting and release | **Provisionally approved (Dec 18)**, branch `phase-6-release` (`1d61c67`), started from `bd1081d`. Scope: an Analytics page (filters for dates, job family, source and score band; numerators, denominators, pending cases and cohort age; rejection rate; time to first human response; posted salary distribution; estimated time saved against editable baselines; actual OpenAI cost and TheirStack credits, kept separate); a privacy scan; off-device backup copies to a folder the owner chooses (verified after copying); an all-version upgrade test; updated diagnostics; release notes listing real-device checks, optional provider steps, limitations and future enhancements. No new paid services. A real clean-Windows install is an owner check. 4B.2 stays open and 4B.3 stays deferred. |

## Saved-job interview preparation

The saved-job workspace adds role-specific preparation, section regeneration, notes, progress, study priorities and interactive practice. Keep the existing local preparation sheet for tracked applications.

- For each role, connect verified professional accomplishments to the employer's needs, likely concerns, genuine gaps and targeted technical practice. Use architecture, enterprise applied AI, backend reliability, measurable results, technical leadership and responsible AI-assisted development where supported. Keep employment, consulting engagements and portfolio examples distinct.
- Prepare questions about role fit, differentiation, independent ownership, AI reliability and grounding, system performance, production debugging, leadership and seniority. Use STAR outlines for behavioral questions. For technical answers cover requirements, architecture, decisions, tradeoffs, failure modes, validation, outcomes and possible improvements. Supply three to five memory anchors and realistic follow-up questions to test independent understanding.
- Base negotiation prep on the posting, configurable role-specific salary targets, verified results and current compensation evidence where available. Avoid anchoring on current pay. Keep source-backed results within their measurement windows and preserve distinctions among planned, investigated, validated and completed work. Keep confidential evidence private and use the existing cache and shared budget if optional AI assistance is added.
- Personal coaching uses locally assembled, attributable evidence. Optional OpenAI technical and system-design lessons and mock feedback run only when explicitly requested. The offline mock uses self-review prompts. It makes no claim to grade correctness. There is no automatic employer research.

## Phase 4B · High-freshness multi-source discovery (owner requirement, Dec 18, 2026)
**Hard requirement:** find relevant openings within 48 hours of their original publication. Public web search alone is not assumed to give adequate coverage. The owner prefers minimal setup and upkeep, but will configure job-alert emails if that is the most reliable source.

Requirements:
1. Strict 48-hour eligibility: the qualified shortlist holds only postings with a verified original publication date no more than 48 hours old.
2. Record original publication separately from modified, reposted, indexed and first-discovered dates. Only the first one counts toward the 48 hours.
3. Postings without a verifiable publication date go in a separate list, outside the shortlist.
4. Wider direct employer ATS coverage, beyond the current six-board limit.
5. LinkedIn, Indeed and Dice discovery.
6. Evaluate job aggregation APIs for freshness, coverage, reliability and cost.
7. Evaluate daily job-alert email ingestion, and adopt it only if it gives materially better coverage.
8. Keep public web search as a supplemental source.
9. Run free sources more often where practical.
10. Preserve the existing deduplication, screening, evaluation, budget and backup protections.
11. **Minimal configuration (owner, after reviewing the Phase 4 interface).** The owner sets job search preferences once, then Nova finds, verifies, deduplicates and evaluates relevant postings from the last 48 hours automatically. The owner should never have to research employers, identify their ATS or enter board identifiers.
    - Nova finds and configures sources itself as far as is technically feasible. For example, it can learn employer boards from aggregator, alert and search results and detect the ATS from posting URLs.
    - Preferences come from the existing career profile, inventory role families and screening rules (remote US, Texas eligibility, $110k floor, employment type). The owner confirms or adjusts them once.
    - Manual employer boards move to an optional Advanced Settings section instead of being the main way discovery works.
    - Priorities: broad coverage, freshness, minimal configuration, low maintenance and cost efficiency.

Acceptance criteria (owner, Dec 18, 2026). Phase 4B is complete only when discovery provides all of the following:
1. One-click discovery with no manual employer board configuration.
2. Automatic discovery and configuration of supported employer career sources wherever feasible.
3. Broad coverage across LinkedIn, Indeed, Dice and direct employer postings, through supported retrieval methods.
4. Strict 48-hour publication-age filtering. Postings with unverifiable dates are separated for review.
5. Automatic reuse of the existing career profile, target roles and screening preferences.
6. Automatic verification, deduplication, screening and evaluation.
7. Configurable discovery frequency within the existing budget protections.
8. Clear reporting of source coverage, posting freshness and discovery limitations.
9. Optional manual employer configuration under Advanced Settings.

A simpler interface that still depends on entering employers by hand does not meet these criteria. The objective is genuinely automated, high-freshness discovery with minimal ongoing effort. The owner will do a reasonable one-time authentication or job-alert setup if it materially improves freshness and coverage, but recurring manual administration is to be avoided.

**Required first step (before any implementation):** evaluate job aggregation APIs, direct ATS feeds, targeted web search and email alert ingestion. Compare them on freshness (whether each gives a verifiable original publication date), coverage of LinkedIn, Indeed, Dice and employers, terms compliance, reliability, setup and maintenance effort, and cost against the budget. Recommend an approach and get the owner's approval.

**Source evaluation (Dec 18, 2026, Claude Code). Awaiting the owner's approval; nothing is implemented.**
- **Recommended primary source:** the TheirStack jobs API.
  - Coverage: LinkedIn, Indeed and about 309k company career pages, with duplicates removed across sources.
  - Dates: `date_posted` (day precision) is kept separate from `discovered_at` and `date_reposted`. The company career-page URL (`final_url`) is included.
  - Speed: "71% of new jobs within 3 hours".
  - Cost: 1 credit per job returned, and an empty search costs nothing. Plans start at $19/month for 1,500 credits; 350 credits/month are free.
- **Built on top of it:** every Greenhouse, Lever or Ashby `final_url` automatically adds that employer's board. Nova polls those boards hourly through the existing free feeds, which give exact publication timestamps. Manual boards move to Advanced Settings.
- **Recommended supplement:** daily job-alert emails from LinkedIn, Indeed and Dice, forwarded to a dedicated alerts-only Gmail account. Nova reads it over IMAP with an app password. A Google OAuth app in Testing status gets refresh tokens that expire after 7 days, and `gmail.readonly` is a restricted scope, so OAuth would need recurring maintenance. The emails supply leads only. This is the only verified path to Dice.
- **Kept:** OpenAI web search, as a gap-filler that runs less often.
- **OpenAI Deep Research:** not a primary or supplemental source.
  - The API models `o3-deep-research` and `o4-mini-deep-research` were shut down on July 23, 2026. "Deep research" is now a general model plus the `web_search` tool in background mode, which is the mechanism Nova already uses, only with more searches. Coverage is the same search index, with no access to logged-in boards and index dates instead of publication dates.
  - Cost per twice-daily run is roughly $0.50 to $1, which would take up or exceed the whole $1/day budget.
  - ChatGPT Business scheduled tasks (10 active, hourly at most) are billed separately from the API. They deliver results only in ChatGPT, by push or by email. There is no supported way to retrieve them programmatically: the Compliance API is Enterprise-only.
- **Rejected as the primary source:**
  - Fantastic.jobs: no Indeed or Dice.
  - JSearch (Google for Jobs): dates are relative ("3 days ago") and filters are coarse.
  - Official LinkedIn, Indeed and Dice APIs: partner-only, or no job-search API exists.
  - Scraping and logged-in sessions remain prohibited.

**Owner decisions (Dec 18, 2026):**
- The hybrid architecture is conditionally approved, staged as 4B.1 (build), then 4B.2 (measure), then 4B.3 (supplement only if needed).
- TheirStack runs on the free 350 credits only. A $19/month plan is conditionally approved for a 2–3 month trial when the active search starts (about 7 months away), and never without explicit approval. TheirStack credits are budgeted separately from OpenAI.
- The alerts-only mailbox is authorized but deferred. Its authentication options must be evaluated accurately before an app password is chosen.
- Deep Research is not used. OpenAI web search stays optional.

Outstanding decisions (owner), as originally listed:
- **LinkedIn, Indeed and Dice access.** DISCOVERY.md forbids scraping restricted platforms and using login sessions. Choose how to reach these sites: through their alert emails, a licensed aggregator API that carries their listings, or index-only leads verified against the employer.
- **Job-alert email.** AGENTS.md and DISCOVERY.md keep email out of Nova ("no Graph or Outlook setup", "keep the employer correspondence inbox outside Nova"). Alert ingestion therefore needs an explicit exception. One option is a dedicated alerts-only mailbox, read-only and separate from employer correspondence, reached either by forwarding or by a narrowly scoped connection. The owner needs to choose the mailbox and the access method.
- **Aggregator APIs.** Choose candidates and a spending limit. Any recurring fee needs owner approval; today's budget is $1 a day and $30 a month for OpenAI only.
- **Wider employer coverage.** Requirement 11 settles the direction: boards are found automatically. Still open: how many boards Nova may track before it starts dropping low-yield ones, and whether to seed the list with a curated starter set.
- **Free-source frequency.** Choose a cadence. Hourly during working hours is one option; each source's rate limits and terms also apply.
- **Undated postings.** Decide whether they appear in a separate "date unknown" list or stay hidden.
- **Preference setup.** Choose the defaults Nova derives from your profile and screening rules for you to confirm: role families, keywords, location, pay floor and exclusions.
- **Freshness evidence.** Decide what counts as a verified publication date. For example: ATS `first_published` or `publishedAt` counts, JSON-LD `datePosted` counts only when it agrees with the employer, and a search index date never counts.

## Stabilization and real-world evaluation (from Dec 18, 2026)
**The core roadmap (Phases 1–6) is complete.** Phases 5 and 6 are provisionally approved on automated tests. The owner validates Nova through normal use over the coming months.

During this period:
- **No new development, refactoring or testing** unless the owner asks for a targeted fix or enhancement.
- **4B.2 stays open:** measure discovery on the TheirStack free tier.
- **Deferred:** 4B.3 (email alerts) and every optional enhancement in RELEASE_NOTES.md.
- **No paid subscriptions**, and nothing is pushed without approval.
- **All branches and recovery checkpoints are preserved:** `phase-3-checkpoint` (`67fd12b`), `phase-3-resume-optimization` (`a6cba93`), `phase-4-discovery` (`c8d7f96`), `phase-5-tracking` (`bd1081d`) and `phase-6-release` (latest).

Outstanding manual validation is listed in RELEASE_NOTES.md under "Checks only you can do":
- a clean install
- upgrading the real data
- a restore rehearsal into a separate database
- an off-device backup copy
- Word page checks
- optional scheduled tasks
- 4B.2 measurement
- day-to-day use of Phase 4 discovery, Phase 5 tracking and Phase 6 analytics

For a fix request, start from `phase-6-release`, follow AGENTS.md, keep the change focused and run the tests for the area changed.

Each phase that changes the schema must add a migration step and the backup table list described in ARCHITECTURE.md. DEVELOPMENT_HANDOFF.md records progress within the current step.
