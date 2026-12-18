# Nova • Product decisions
One owner in Texas. Reduce daily screening time and increase relevant interviews per hour. Open the dashboard at will. No notifications, digests, quotas, automatic applications or automatic résumé generation.

## Discovery
- Active mode twice daily. Proposed local times 08:30 and 16:30 America/Chicago. Prefer postings under 24 hours, then under 48 hours. Preserve older listings. Show first seen separately when posting date is unknown.
- Primary source is OpenAI web search via the Responses API. Supplement with permitted employer job feeds, an optional company watchlist and manual entry. Defer email integrations. See DISCOVERY.md.
- Accept pasted text or URL. Unavailable page or partial alert means request the description, preserve what is known and visibly flag missing evidence. Never silently discard.
- Passive mode has independent adjustable frequency, salary and fit thresholds. Weekly and $150k are proposed defaults. Preserve saved jobs and history across switches.

## Eligibility before ranking
Remote only, must allow Texas, no commute or relocation. Reject confirmed incompatible roles including mandatory office visits for routine work, standard contract roles and confirmed salary ceilings below $110k annually. Keep contract-to-hire with a clear label. Never turn a range overlapping $110k into a guaranteed offer. Flag missing pay, unclear location or hourly conversion for verification. Target $120k–$140k or higher.
Apply the balanced profile in MATCHING.md before scoring. Preserve the distinction between the employer timeline and time using a particular skill. Keep management eligible. Deprioritize finance and prefer minimal travel. Show workload risks alongside technical fit.
Keep excluded, dismissed and duplicate records available for inspection. Allow manual reconsideration with the original rationale intact. Previously applied jobs stay out of fresh results. Collect optional dismissal reasons and require approval before changing preferences.

## Documents and tracking
Professional Experience accepts manual entries and sanitized weekly reports. Suggest new accomplishments, link to evidence, deduplicate and require approval. Tailor only on click. Rewrite the summary, tailor the inline Technical Skills list from approved evidence, and select relevant approved bullets per position. Preserve Professional Experience and Technical Projects. Use separately approved employer, date, title and contact fields. Never infer approval from the template. Preserve fonts, colors, margins, spacing, headings and bullets. Use copies of the master. Show highlighted before/after and evidence. Fit exactly two pages by revising wording. Verify with Word where available, otherwise require explicit manual page confirmation. Never shrink the template silently. Export approved DOCX only. Cover letters separately on demand.
Track saved, résumé prepared, applied, recruiter contacted, phone screening, assessment, technical interview, final interview, offer received, rejected, withdrawn, no response and offer accepted. Allow corrections and skipped stages. Store dates, original posting snapshot, contact notes, salary discussions and linked documents. Dashboard follow-ups support completion, snooze and dismissal. Only the owner updates application outcomes.

## Reporting
Filter charts by dates, job family, source and score band. Count distinct submitted applications by submission date. Count a first screening or later interview once per application. Show numerator, denominator, pending cases and age of cohort. Keep unknowns separate. Show rejection rate, time to first human response, posted salary distribution, estimated time saved against editable manual baselines and actual API costs. Avoid causal claims from small samples. Defer aggregate skills-gap analysis and daily goals.
