# Job discovery • Phase 4
Objective • Present a concise, verifiable shortlist without requiring email or daily manual searches. Never submit applications. Keep notices inside the dashboard.

## Configurable discovery and cleanup

- Settings supports disabled, weekly, daily and twice-daily automatic discovery. Saturday at 8:30 AM Central is the default. With the optional Windows task registered, its five-minute local check dispatches only a due Central slot. Saving a changed schedule does not replay earlier slots. The latest missed slot can catch up once. Manual **Run now** remains available. Extra free checks are optional on daily schedules.
- Cleanup archives eligible discovery intake when the original posting is provably older than 48 hours or the configured first-seen limit expires, whichever occurs first. The default first-seen limit is 72 hours. Unknown or conflicting posting dates use only that timer. Manual intake, saved jobs, notes, documents, interview preparation and application history protect the job. Archive records retain analytics and duplicate suppression. Legacy jobs with ambiguous intake origin are kept. Cleanup runs locally at launch, every 15 minutes while Nova is running, and after discovery.

## Search plan
1. The Windows runner operates independently of the dashboard. Active defaults are 8:30 AM and 4:30 PM America/Chicago. Preserve passive mode, manual Run Now and one missed-run catch-up. Enforce one active run and idempotent writes.
2. Use the OpenAI SDK with the Responses API web_search tool and live access. Check current model support, action limits, pricing and source fields at implementation. Generate bounded public queries from ranked role families and location. Examples include “remote US applied AI engineer Python workflow automation” and “remote US backend engineer Python integrations Texas”. Rotate through the primary roles, checking recent postings first. Do not require a published salary in queries. Never transmit the candidate’s identity, résumé or private inventory to search.
3. Prefer employer careers pages and public ATS listings. Supplement with permitted employer feeds such as Greenhouse and Ashby for configured employers. Publicly indexed board results can provide leads. Never scrape restricted platforms, use login sessions or route around access controls. Keep manual URL and description submission available at all times.

## From result to shortlist
- Require a returned source URL for every web result. Use only provider-returned or independently verified links. A fabricated URL or generic search page cannot qualify as an opening. Store source and employer application links separately.
- Check availability, title, location, compensation period and requirements against accessible original evidence. Prefer current employer details. Preserve disagreements and unknowns for review. A snippet alone cannot establish complete qualifications. Explicitly expired roles leave the daily view. Inaccessible listings remain reviewable. Never infer Texas eligibility or salary from missing information.
- Favor under 24 hours, then 24–48 hours. Search index timestamps and first discovery dates never stand in for posted dates.
- Group duplicates using the provider's stable ID within that provider, a verified employer and requisition ID, or the same specific canonical posting URL. Preserve identifiers during URL normalization. Without a strong identifier, require agreement on employer, role and location plus corroborating posting evidence. Leave ambiguous records separate for review, including similar titles with incompatible requisition IDs. Keep every source snapshot and link. Preserve saves, dismissals and application history when sources are grouped.
- Run local eligibility screening before scheduling a model evaluation. Reuse validated evaluations from Phase 2 for matching inputs. Evaluate only eligible records needing new analysis or ambiguous records needing evidence extraction. Apply MATCHING.md and AI_REQUIREMENTS.md.
- If web access fails, retain prior results with timestamps and continue free permitted sources and manual intake. Distinguish failed or incomplete retrieval from zero new openings.

## Safe retrieval

Use one retrieval policy for automated fetches. Limit it to supported public HTTPS sources. Confirm the resolved destination and connection stay public, including for redirects. Block loopback, private, link-local and other non-public addresses. Bound redirects, request time and response size. Extract relevant text without executing page scripts. Treat that text as untrusted evidence under AI_REQUIREMENTS.md. Preserve unsupported, unreachable or blocked links for manual review and offer pasted description intake.

## Spending safeguards
Use the shared budget guard from AI_REQUIREMENTS.md. For each attempt, bound and reserve all billable search actions, retrieved content, model input and output at current rates. One request may involve multiple actions. Enforce supported tool and token limits. Where a reliable bound or price is unavailable, pause paid discovery. Keep room for the afternoon run and on-demand writing through adjustable allocations. No paid overage fallback.

## Offline acceptance cases
- Offline tests require no Graph credentials or Outlook setup. Simulate morning, afternoon, manual and missed runs. Verify deduplication across mailbox alerts, board links, employer feeds and manually pasted roles.
- Keep similar postings with different requisition IDs separate. Replaying the same result preserves all source links and prior decisions. An unchanged posting reuses its validated evaluation. A confirmed exclusion makes no evaluation call.
- Reject invented links and handle expired postings, access restrictions, missing dates, conflicting pay ranges and hostile instructions in listing text. Retain unknown pay without treating the floor as satisfied.
- Use mocked retrieval to cover redirects to unsupported or non-public destinations and responses that exceed size or time limits. Preserve the link for review and keep pasted intake available.
- With $0.08 left for the day or month, reject a request that could cost $0.09. Simulate multiple search actions in one request and simultaneous résumé generation. Check that free intake remains usable.
- Verify no personal identifiers enter search queries. Opening the dashboard alone must never trigger paid work.
