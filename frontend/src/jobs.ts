import type { Summary } from "./matching";

export interface PostingDetails {
  required_years: number | null;
  preferred_years: number | null;
  required_skills: string[];
  preferred_skills: string[];
  education: string;
  travel: string;
  on_call: string;
  clearance: string;
  employment_terms: string;
  concerns: string[];
}

export interface JobInput {
  application_url?: string | null;
  posting_location?: string;
  requisition_id?: string;
  title: string;
  company: string;
  url: string | null;
  description: string;
  workplace: "remote" | "hybrid" | "onsite" | "unknown";
  texas: "allowed" | "excluded" | "unknown";
  employment: "permanent" | "contract" | "contract_to_hire" | "unknown";
  employer_maturity?: "established" | "startup" | "unknown";
  sector?: "finance" | "government" | "other" | "unknown";
  industry?: string;
  posted_at?: string | null;
  verified_at?: string | null;
  details?: PostingDetails;
  salary_min: number | null;
  salary_max: number | null;
}

export interface Job extends JobInput {
  id: string;
  synthetic: boolean;
  first_seen: string;
  posted_at: string | null;
  verified_at: string | null;
  state: "new" | "saved" | "dismissed";
  restored: boolean;
  screening: {
    status: "pass" | "review" | "exclude";
    findings: { level: "review" | "exclude"; rule: string; excerpt: string }[];
    /** Hard work-location eligibility. "verify" jobs are held, hidden by default and never scored. */
    geography?: "eligible" | "verify" | "excluded" | null;
  };
  score: number | null;
  evaluation?: Summary;
  evaluationDeferred?: string;
  freshness?: Freshness;
  application?: { id: string; stage: string; label: string; submitted_on: string | null };
  rationale: string | null;
  warning: string | null;
  history: { action: string; recorded_at: string; note: string }[];
}

/** Present only for jobs Nova discovered. "qualified" means original publication within 48 hours is proven. */
export interface Freshness {
  status: "qualified" | "unverified" | "stale";
  published_earliest: string | null;
  published_latest: string | null;
  evidence: string[];
}

export interface Preferences {
  first_name: string;
  mode: "active" | "passive";
}

export interface Dashboard {
  jobs: Job[];
  settings: Preferences & { seeded_at: string };
  evaluations: Record<string, Summary>;
  deferred_evaluations: Record<string, string>;
  freshness?: Record<string, Freshness>;
  applications?: Record<string, NonNullable<Job["application"]>>;
}

export type Filter = "all" | "fresh" | "freshness_unverified" | "recommended" | "worth_reviewing" | "stretch" | "eligible" | "review" | "incomplete" | "location" | "excluded" | "dismissed" | "sample" | "manual";
export type Sort = "match" | "recent" | "salary" | "title";

export const filters: Record<Filter, string> = {
  all: "All records", fresh: "Published in the last 48 hours", freshness_unverified: "Posting date unverified",
  recommended: "Recommended", worth_reviewing: "Worth reviewing", stretch: "Stretch", eligible: "Eligible",
  review: "Needs review", incomplete: "Incomplete", location: "Work location unverified", excluded: "Excluded",
  dismissed: "Dismissed", sample: "Sample jobs", manual: "Manual entries",
};

/** Discovered jobs reach the shortlist only with proven 48-hour freshness. Manual entries are unaffected.
 * Jobs you have already applied to stay out of fresh results. */
export function shortlistEligible(job: Job) {
  return (!job.freshness || job.freshness.status === "qualified") && !job.application?.submitted_on;
}

export function freshnessLabel(job: Job) {
  if (!job.freshness) return "";
  return { qualified: "Posted within 48 hours", unverified: "Posting date unverified", stale: "Older than 48 hours" }[job.freshness.status];
}

export function recommended(job: Job) {
  return job.screening.status === "pass" && job.state !== "dismissed" &&
    (job.evaluation ? job.evaluation.placement === "recommended" : (job.score ?? 0) >= 80);
}

export function incomplete(job: Job) {
  return job.screening.findings.some(finding => finding.rule === "Incomplete posting");
}

export function status(job: Job) {
  if (job.state === "dismissed") return "Dismissed";
  if (job.restored) return "Restored for review";
  if (job.screening.status === "exclude") return "Excluded";
  if (locationUnverified(job)) return "Location unverified";
  if (incomplete(job)) return "Incomplete";
  if (job.evaluation?.placement === "worth_reviewing") return "Worth reviewing";
  if (job.evaluation?.band === "Stretch") return "Stretch";
  if (job.screening.status === "review") return "Needs review";
  return recommended(job) ? "Recommended" : "Eligible";
}

/** Excluded by screening and not restored by the owner. The record and its reasons stay stored either way. */
export function isExcluded(job: Job) {
  return job.screening.status === "exclude" && !job.restored;
}

/** Work location not yet shown to allow the owner's country and state. Never a priority match. */
export function locationUnverified(job: Job) {
  return job.screening.geography === "verify" && job.screening.status !== "exclude" && !job.restored;
}

/** Held for location verification. Saved jobs stay visible on Saved, flagged by their status. */
export function heldForLocation(job: Job) {
  return locationUnverified(job) && job.state === "new";
}

/** Excluded jobs are listed only on request: with the toggle, or by choosing the Excluded or Dismissed filter.
 * Jobs held to confirm their work location form a separate category shown only through its own filter. */
export function visibleJobs(jobs: Job[], showExcluded: boolean, filter: Filter = "all") {
  const listed = filter === "location" || filter === "dismissed" ? jobs : jobs.filter(job => !heldForLocation(job));
  return showExcluded || filter === "excluded" || filter === "dismissed" ? listed : listed.filter(job => !isExcluded(job));
}

const SHOW_EXCLUDED = "nova.showExcluded";

export function loadShowExcluded() {
  try { return localStorage.getItem(SHOW_EXCLUDED) === "true"; } catch { return false; }
}

export function saveShowExcluded(show: boolean) {
  try { localStorage.setItem(SHOW_EXCLUDED, String(show)); } catch { /* Storage is blocked: applies to this visit only. */ }
}

export function selectJobs(jobs: Job[], filter: Filter, query: string, sort: Sort) {
  const words = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  return jobs.filter(job => {
    const searchable = [job.title, job.company, job.workplace, job.description].join(" ").toLowerCase();
    if (!words.every(word => searchable.includes(word))) return false;
    switch (filter) {
      case "fresh": return job.freshness?.status === "qualified" && job.state !== "dismissed";
      case "freshness_unverified": return job.freshness?.status === "unverified" && job.state !== "dismissed";
      case "recommended": return recommended(job);
      case "worth_reviewing": return job.state !== "dismissed" && job.evaluation?.placement === "worth_reviewing";
      case "stretch": return job.state !== "dismissed" && job.evaluation?.band === "Stretch";
      case "eligible": return job.screening.status === "pass" && job.state !== "dismissed";
      case "review": return job.state !== "dismissed" && (job.restored || job.screening.status === "review");
      case "incomplete": return incomplete(job) && job.state !== "dismissed";
      case "location": return locationUnverified(job) && job.state !== "dismissed";
      case "excluded": return isExcluded(job) && job.state !== "dismissed";
      case "dismissed": return job.state === "dismissed";
      case "sample": return job.synthetic;
      case "manual": return !job.synthetic;
      default: return true;
    }
  }).sort((a, b) => {
    if (sort === "title") return a.title.localeCompare(b.title);
    if (sort === "recent") return b.first_seen.localeCompare(a.first_seen);
    if (sort === "salary") return (b.salary_max ?? b.salary_min ?? -1) - (a.salary_max ?? a.salary_min ?? -1);
    const displayScore = (job: Job) => job.evaluation ? (job.evaluation.score ?? -1) : (job.score ?? -1);
    return displayScore(b) - displayScore(a) ||
      (a.evaluation?.career_priority ?? 3) - (b.evaluation?.career_priority ?? 3) ||
      (b.evaluation?.employer_preference ?? 0) - (a.evaluation?.employer_preference ?? 0) ||
      a.id.localeCompare(b.id);
  });
}

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 });

export function salary(job: JobInput) {
  const format = (cents: number) => cents % 100_000 === 0 ? `$${cents / 100_000}k` : dollars.format(cents / 100);
  const { salary_min: low, salary_max: high } = job;
  if (low !== null && high !== null) return low === high ? format(low) : `${format(low)}–${format(high)}`;
  if (high !== null) return `Up to ${format(high)}`;
  if (low !== null) return `From ${format(low)}`;
  return "Pay unknown";
}

export function centralDate(value: string | null) {
  if (!value) return "Unknown";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(value));
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit",
    timeZone: "America/Chicago", timeZoneName: "short",
  }).format(new Date(value));
}

export function greeting(now = new Date()) {
  const hour = Number(new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/Chicago", hour: "numeric", hourCycle: "h23",
  }).format(now));
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const detail = payload.detail;
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join(" ") : detail;
    // The status lets callers tell a request for confirmation (428) from a failure.
    throw Object.assign(new Error(message || "Nova could not reach the local service."), { status: response.status });
  }
  return response.json();
}
