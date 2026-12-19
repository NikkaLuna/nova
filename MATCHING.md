# Nova • Balanced matching
Current preferences apply to discovery, manual submissions and Ask Nova. The owner edits them in Settings → Discovery (backend/roles.py holds the defaults).

- **Primary:** Software Engineer, Backend Software Engineer, Python Software Engineer, Backend Engineer, Applied AI Engineer, AI Software Engineer, LLM Application Engineer, Generative AI Engineer, AI Automation Engineer, AI Integration Engineer, Software Engineer AI Platform, and AI Engineer (added so shorter titles are found). Mid-level and senior.
- **Secondary, when particularly strong:** Data Engineer, Data Platform Engineer and Cloud Engineer, especially with substantial Python, software engineering or AI integration.
- **Ranked lower:** ETL-only, SQL-heavy, reporting, BI and analytics work.

Role focus is the share of a posting's distinct work signals that are target work. It reads the title and the whole description, so a title alone never decides it. Too few signals leaves it unknown. Below 40%, a job stays out of both daily groups. The owner's own job title is never an input.

Consider comparable titles, senior and management roles by their actual duties. Prefer established employers when evidence supports that classification. Unknown company maturity is neutral. Retain startups. Deprioritize finance. Government and contractor employers are welcome subject to the same employment-type and clearance rules.

## Hard exclusions
Apply PROJECT_SPECIFICATION.md pay, location and contract rules first. Add the following exclusions. Store the exact excerpt and rule for every rejection. Allow inspection and manual restoration.

- Required minimum above six years. Treat six as the maximum listing requirement, never as the candidate’s tenure. Six-plus and ranges starting at six qualify for evaluation. Separate mandatory and preferred years. Use a valid alternative path when offered. Route uncertain alternatives for review. Never add overlapping skill durations.
- Mandatory security clearance, including a requirement to obtain, hold, maintain or be eligible for one. A normal background check alone passes this screen. Flag ambiguous vetting or optional clearance language for review. Respect explicit negation.
- Roles centered on DevOps, infrastructure administration, math-intensive ML research or modeling, front-end development, or SQL development and reporting. Judge primary responsibilities. A Python service using SQL, an LLM integration calling an existing model or occasional UI tasks can qualify.

Run deterministic eligibility rules in Python before checking for a reusable evaluation or requesting a model call. Confirmed exclusions skip paid evaluation and keep every applicable reason. If an unresolved requirement could change the outcome, request only the structured extraction needed to resolve it. Reapply the same local rules to validated excerpts. Insufficient evidence goes to review. Never exclude on a single keyword. A high score cannot override a confirmed exclusion.

## Proposed scoring for calibration
These weights and thresholds are initial implementation choices. The user chose balanced screening. Give priority to jobs where most core requirements have direct support. Explain transferable evidence separately. Mark an unmet mandatory requirement as a stretch and keep it out of top recommendations. If it is unknown, mark provisional. Missing core duties means no score. Unreviewed inventory evidence may inform provisional matches. Exclude rejected evidence. Calculate tenure as of the application date from supported dates without rounding up.

| Dimension | Weight |
|---|---:|
| Role focus | 30 |
| Technical alignment | 21 |
| Responsibilities | 18 |
| Technical ownership | 10 |
| Experience and seniority | 7 |
| Compensation | 7 |
| Advancement | 7 |

For known criteria use 1 for direct support, 0.5 for partial or transferable, 0 for an evidenced mismatch. Average within each dimension. Calculate 100 times the weighted sum divided by the known weight. Calculate eligibility, scores, bands and shortlist placement in Python. The same validated evidence, rule and preference versions, and evaluation date must produce the same result. Show evidence, unknowns, and coverage alongside the result. Never infer an unavailable salary or employer characteristics. Treat partial posting data as provisional. Break ties with career priority and employer preferences, then use the stable job ID for repeatable ordering. Separately flag on-call, workload and travel risks without guessing from silence. Suggested bands are priority at 90+, strong at 80+, review at 70+, stretch at 60+, otherwise low. The mandatory-gap rule takes precedence.

## Daily shortlist • calibration round 1
Keep balanced screening, with a more selective daily view. Apply exclusions first. Separate the numerical overlap score from the decision to spend application time. Do not fill empty slots with weak matches.

- Give full compensation credit once the target is met. No additional bonus above target. Neither a high salary nor a senior title establishes a years requirement. No upper salary cutoff.
- Keep direct matches visible. Also show a separate “Worth reviewing” group for strong alignment with the main work when the outstanding gaps involve a specific business domain or tool. State the gaps before résumé generation. Do not promote a missing mandatory skill to a match.
- Suppress from both daily groups when a stated minimum of five or six years exceeds verified relevant tenure and the posted range extends above $200,000. A 5–10 year requirement starts at five, so it remains searchable. Keep any binding experience gap out of top recommendations regardless of compensation. Distinguish preferred tenure from required tenure.
- Also suppress roles requiring independent senior ownership of a core specialty without evidence of comparable depth, even if the listing states no minimum years. Cite the actual duties and explain the gap. Incomplete information alone warrants review. Keep suppressed roles in Opportunities with a reason and manual override.
- Treat the salary-plus-tenure rule as an adjustable interpretation. Recompute when verified experience changes. Never hard-code companies. In this calibration, Cohere Health and Motus illustrate high interest, while Honeycomb illustrates an advanced specialty gap. These are preference examples, not verified qualifications.

## Mixed AI automation roles
OpenSesame is a positive calibration example. When building AI workflows and reusable automation is central, keep a strong match visible under “Worth reviewing” even with substantial supporting CI/CD, Terraform and monitoring duties. Flag infrastructure ownership, travel and a posted range crossing the $110k floor. For this example, surface up to 20 travel days per year and an in-person final interview. Never imply that the lower end is acceptable. A standalone travel or pay warning does not automatically disqualify the role. Retain exclusions for primarily DevOps or infrastructure jobs, mandatory commuting and pay ceilings below the floor. Evaluate duties, never company names.

## Acceptance examples
matching-cases.json contains synthetic variations on a compatible remote Texas permanent role paying $125k. Evaluate each variation independently. Pass means eligible for further scoring. Review means clarification needed. These examples test screening only. Use synthetic candidate profiles for score tests and verify no unsupported tenure or experience is credited.
