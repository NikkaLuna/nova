import { useEffect, useState, type FormEvent } from "react";
import { ArrowUpRight } from "lucide-react";
import { api, centralDate } from "./jobs";

export interface Feed { provider: "Greenhouse" | "Ashby" | "Lever"; board: string }

/** Role preferences, edited one per line. The first two lists are always shown; the rest are fine-tuning. */
export const roleLists = [
  ["roles", "Target roles", "Most TheirStack credits go to these."],
  ["secondary_roles", "Secondary roles", "About one credit in five, and only for jobs that also describe software or AI work."],
  ["search_terms", "Must mention one of", "TheirStack returns only jobs whose description has at least one of these."],
  ["avoid_titles", "Skip titles containing", "Not searched for, so they cost no credits. Jobs you add yourself are kept."],
  ["priority_work", "Work to rank higher", "Counted in the job description, whatever the title says."],
  ["lower_work", "Work to rank lower", "Lowers the score when it makes up most of the job. Never hides a job."],
] as const;
export type RoleList = typeof roleLists[number][0];

export function listOf(text: string) {
  return text.split("\n").map(item => item.trim()).filter(Boolean);
}

export interface DiscoverySettings extends Record<RoleList, string[]> {
  automatic: { frequency: "disabled" | "weekly" | "daily" | "twice_daily"; weekdays: number[]; times: string[] };
  expire_unsaved_days: 0 | 1 | 3 | 7 | 14 | 30;
  preferences_confirmed_at: string | null;
  theirstack: boolean;
  theirstack_schedule: "twice_daily" | "daily" | "manual";
  monthly_credit_cap: number;
  credits_per_run: number;
  free_check_hours: 0 | 1 | 2 | 4;
  auto_boards: boolean;
  feeds: Feed[];
  paid_search: boolean;
  keep_for_writing_cents: number;
  keep_for_afternoon_cents: number;
  work_country?: string;
  work_region?: string;
}

export interface DiscoveryRun {
  id?: number;
  status: string;
  trigger?: string;
  started_at?: string;
  finished_at?: string | null;
  added?: number;
  checked?: number;
  notices: string[];
  details?: RunDetails | null;
}

interface Dispositions {
  review: number | null;
  excluded: number | null;
  outdated: number | null;
  duplicates: number | null;
  outdated_duplicates: number | null;
}

interface RunDetails extends Dispositions {
  sources: (Dispositions & { name: string; checked: number | null; added: number | null })[];
  reasons: Record<string, number> | null;
  errors: string[];
  outlook?: OutlookMetrics | null;
  strong?: number | null;
  location_unverified?: number | null;
  theirstack: {
    status: "successful" | "cooldown" | "disabled" | "budget_limit" | "error" | "not_searched" | "unavailable";
    credits_used: number | null;
    credits_remaining: number | null;
    returned: number | null;
    last_balance_at?: string | null;
  };
}

interface OutlookMetrics {
  emails_checked: number; alerts_identified: number; listings_extracted: number; links_ignored?: number;
  duplicates_skipped: number; outdated_skipped: number; jobs_needing_review: number;
  emails_already_processed: number; errors: number;
}

/** Home's Run now: Outlook job alerts, then TheirStack and employer boards, reported together. */
export interface CombinedRun extends Partial<Dispositions> {
  status: "complete" | "partial" | "failed" | "disabled" | "running";
  started_at?: string;
  finished_at?: string;
  new_jobs?: number;
  strong?: number | null;
  location_unverified?: number | null;
  outlook?: OutlookMetrics | null;
  theirstack?: RunDetails["theirstack"] | null;
  sources?: Record<string, { state: "ran" | "skipped" | "failed"; label: string; reason?: string; status?: string;
    run?: DiscoveryRun | null }>;
  errors?: Record<string, string[]>;
  notices?: string[];
}

export interface ReviewLink { url: string; provider: string; notes: string[] }

export interface Credits {
  used_this_month: number;
  monthly_cap: number;
  projected_month: number;
  provider_remaining: number | null;
  last_checked: string | null;
}

export interface DiscoveryOverview {
  settings: DiscoverySettings;
  last_run: DiscoveryRun | null;
  outlook_run?: DiscoveryRun | null;
  combined_run?: CombinedRun | null;
  work_locations?: { countries: string[]; states: string[] };
  geography_review?: { reviewed_at: string; reviewed: number; eligible: number; verify: number; excluded: number;
    archived: number; kept_protected: number } | null;
  review: ReviewLink[];
  search_max_cents: number;
  theirstack_key?: boolean;
  auto_boards?: number;
  credits?: Credits;
  next_run_at: string | null;
}

const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const frequencies = { disabled: "Disabled", weekly: "Once weekly", daily: "Once daily", twice_daily: "Twice daily" };
const scheduleClock = new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", weekday: "long", month: "short",
  day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
const timeLabel = (value: string) => new Intl.DateTimeFormat("en-US", { timeZone: "UTC", hour: "numeric", minute: "2-digit" })
  .format(new Date(`2000-01-01T${value}:00Z`));

export function scheduleLabel(overview?: DiscoveryOverview) {
  const schedule = overview?.settings.automatic;
  if (!schedule) return "Loading schedule…";
  if (schedule.frequency === "disabled") return "Disabled";
  const days = schedule.weekdays.length === 7 ? "every day" : schedule.weekdays.map(day => weekdays[day]).join(", ");
  return `${frequencies[schedule.frequency]} · ${days} · ${schedule.times.map(timeLabel).join(" and ")} Central`;
}

function ScheduleSettings({ overview, busy, save }: { overview: DiscoveryOverview; busy: boolean;
  save: (update: Pick<DiscoverySettings, "automatic" | "expire_unsaved_days">) => void }) {
  const { automatic, expire_unsaved_days } = overview.settings;
  const [frequency, setFrequency] = useState(automatic.frequency);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const days = form.getAll("schedule_day").map(Number);
    const times = frequency === "disabled" ? automatic.times : [String(form.get("first_time"))];
    if (frequency === "twice_daily") times.push(String(form.get("second_time")));
    save({ automatic: { frequency, weekdays: frequency === "disabled" ? automatic.weekdays : days, times },
      expire_unsaved_days: Number(form.get("expire_unsaved_days")) as DiscoverySettings["expire_unsaved_days"] });
  };
  return <form onSubmit={submit}>
    <fieldset>
      <legend>Schedule and unsaved job cleanup</legend>
      <p>{scheduleLabel(overview)}. {overview.next_run_at ? `Next scheduled discovery ${scheduleClock.format(new Date(overview.next_run_at))}.` : "Run now remains available."}</p>
      <label>Automatic discovery<select value={frequency} onChange={event => setFrequency(event.target.value as typeof frequency)}>
        {Object.entries(frequencies).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {frequency === "weekly" && <label>Day<select name="schedule_day" defaultValue={automatic.weekdays[0] ?? 5}>
        {weekdays.map((day, index) => <option key={day} value={index}>{day}</option>)}
      </select></label>}
      {(frequency === "daily" || frequency === "twice_daily") && <fieldset><legend>Discovery days</legend>
        {weekdays.map((day, index) => <label className="checkbox" key={day}><input type="checkbox" name="schedule_day" value={index}
          defaultChecked={automatic.frequency === "weekly" || automatic.weekdays.includes(index)} /> {day}</label>)}
      </fieldset>}
      {frequency !== "disabled" && <label>{frequency === "twice_daily" ? "First time (Central)" : "Time (Central)"}
        <input type="time" name="first_time" required defaultValue={automatic.times[0] ?? "08:30"} /></label>}
      {frequency === "twice_daily" && <label>Second time (Central)<input type="time" name="second_time" required
        defaultValue={automatic.times[1] ?? "16:30"} /></label>}
      <label>Maximum time an unsaved discovery stays in Nova<select name="expire_unsaved_days" defaultValue={expire_unsaved_days}>
        {[1, 3, 7, 14, 30, 0].map(days => <option key={days} value={days}>{days === 0 ? "No time-in-Nova limit" : `${days} ${days === 1 ? "day" : "days"}`}</option>)}
      </select></label>
      <p className="muted">Nova removes eligible discoveries sooner if their original posting is known to be older than 48 hours.
        Manual jobs, saved jobs, notes, documents, and application or interview history are protected.
        Automatic discovery requires the optional Windows task.</p>
      <button className="primary" disabled={busy}>Save schedule and cleanup</button>
    </fieldset>
  </form>;
}

export interface SourceReport {
  source: string; found: number; jobs: number; qualified: number; unverified: number; stale: number;
  unavailable: number; max_latency_hours_median: number | null;
}

export interface Report {
  since: string; sources: SourceReport[]; boards: { auto: number; manual: number }; credits: Credits; limitations: string[];
}

export interface Source {
  url: string; provider: string; employer_url: string | null; availability: string; notes: string[];
  date_evidence?: string[]; started_at: string;
}

export function discoveryLabel(overview?: DiscoveryOverview) {
  if (!overview) return "Discovery";
  const { feeds, paid_search, theirstack } = overview.settings;
  const boards = feeds.length + (overview.auto_boards ?? 0);
  if (!theirstack && !boards && !paid_search) return "Discovery not set up";
  const parts = [theirstack ? "TheirStack" : "", boards ? `${boards} ${boards === 1 ? "board" : "boards"}` : "",
    paid_search ? "web search" : ""].filter(Boolean);
  return `Discovery · ${parts.join(" + ")}`;
}

const triggers: Record<string, string> = {
  manual: "Run now", morning: "Morning run", afternoon: "Afternoon run", weekly: "Weekly run", catch_up: "Catch-up run",
  hourly: "Free check", outlook_manual: "Outlook check", outlook_scheduled: "Scheduled Outlook check",
};

const theirstackStatuses: Record<RunDetails["theirstack"]["status"], string> = {
  successful: "TheirStack succeeded", cooldown: "TheirStack on cooldown", disabled: "TheirStack disabled for this run",
  budget_limit: "TheirStack budget limit reached", error: "TheirStack error", not_searched: "TheirStack not searched",
  unavailable: "TheirStack status unavailable",
};

const dispositionLabels = [
  ["review", "need review"], ["excluded", "excluded"], ["outdated", "outdated"],
  ["duplicates", "duplicates"], ["outdated_duplicates", "outdated and duplicate"],
] as const;

function dispositionParts(details: Dispositions) {
  return dispositionLabels.flatMap(([key, label]) => details[key] ? [`${details[key]} ${label}`] : []);
}

/** One plain sentence for the latest run, distinguishing failure from zero new openings. */
export function runSummary(run: DiscoveryRun | null | undefined): string {
  if (!run) return "Discovery has not run yet.";
  if (run.status === "disabled") return "Set up discovery in Settings to start finding jobs.";
  if (run.status === "running" && !run.id) return "A discovery run is already in progress.";
  const when = run.finished_at ?? run.started_at;
  const label = triggers[run.trigger ?? ""] ?? "Run";
  if (run.status === "interrupted") return `${label} ${when ? centralDate(when) : ""} stopped before finishing. Earlier results are kept.`;
  if (run.status === "running") return `${label} in progress.`;
  const found = run.added === undefined ? "new job count unavailable"
    : `${run.added} new ${run.added === 1 ? "job" : "jobs"}`;
  const details = run.details;
  const outcome = run.status === "partial" || details?.errors.length ? "finished with problems" : "finished";
  const parts = [`${label} ${outcome}${when ? ` ${centralDate(when)}` : ""}`,
    run.checked === undefined ? "checked count unavailable" : `${run.checked} checked`, found];
  if (details) {
    parts.push(...dispositionParts(details));
    if (details.outlook) {
      const mail = details.outlook;
      parts.push(`${mail.emails_checked} emails checked`, `${mail.alerts_identified} job alerts identified`,
        `${mail.listings_extracted} listings extracted`);
      if (mail.jobs_needing_review) parts.push(`${mail.jobs_needing_review} Outlook jobs need review`);
      if (mail.errors) parts.push(`${mail.errors} mailbox ${mail.errors === 1 ? "error" : "errors"}`);
      return parts.join(" · ") + ".";
    }
    parts.push(theirstackStatuses[details.theirstack.status]);
    const { credits_used, credits_remaining } = details.theirstack;
    parts.push(credits_used === null ? "credits used unavailable" : `${credits_used} credits used`);
    if (credits_remaining !== null) parts.push(`${credits_remaining} credits remaining (last reported)`);
  }
  return parts.join(" · ") + ".";
}

const combinedOutcomes = { complete: "succeeded", partial: "partially succeeded", failed: "failed" } as const;
const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** One sentence for Run now across every source. Success, partial success and failure are worded distinctly. */
export function combinedSummary(run: CombinedRun): string {
  if (run.status === "running") return "A discovery run is already in progress. Try again when it finishes.";
  if (run.status === "disabled") return "Set up discovery in Settings to start finding jobs: connect Outlook job alerts or turn on TheirStack.";
  const when = run.finished_at ? ` ${centralDate(run.finished_at)}` : "";
  const parts = [`Run now ${combinedOutcomes[run.status]}${when}`, plural(run.new_jobs ?? 0, "new job", "new jobs")];
  if (run.strong) parts.push(plural(run.strong, "strong match", "strong matches"));
  parts.push(...dispositionParts({ review: run.review ?? null, excluded: run.excluded ?? null, outdated: run.outdated ?? null,
    duplicates: run.duplicates ?? null, outdated_duplicates: run.outdated_duplicates ?? null }));
  const failed = Object.keys(run.errors ?? {});
  if (failed.length) parts.push(`problems with ${failed.join(" and ")}`);
  return parts.join(" · ") + ".";
}

/** Counts for the expandable Run now details. A missing figure is labeled unavailable, never shown as zero. */
export function combinedLines(run: CombinedRun): string[] {
  const count = (value: number | null | undefined, label: string) => `${label}: ${value ?? "unavailable"}`;
  const lines: string[] = [];
  const mailbox = run.sources?.outlook;
  if (run.outlook) {
    lines.push(count(run.outlook.emails_checked, "Outlook emails checked"), count(run.outlook.alerts_identified, "Job alerts identified"),
      count(run.outlook.listings_extracted, "Valid listings extracted"), count(run.outlook.links_ignored, "Invalid email links ignored"));
  } else if (mailbox) {
    lines.push(`Outlook: ${mailbox.state === "skipped" ? `not checked. ${mailbox.reason ?? ""}`.trim() : "failed"}`);
  }
  const stack = run.sources?.discovery;
  if (run.theirstack) {
    lines.push(`TheirStack listings retrieved: ${run.theirstack.returned ?? 0} · ${theirstackStatuses[run.theirstack.status]}` +
      (run.theirstack.credits_used === null ? " · credits used unavailable" : ` · ${run.theirstack.credits_used} credits used`));
  } else if (stack) {
    lines.push(`TheirStack and employer boards: ${stack.state === "skipped" ? `not checked. ${stack.reason ?? ""}`.trim() : "failed"}`);
  }
  lines.push(count(run.new_jobs, "Unique new jobs"), count(run.duplicates, "Duplicates skipped"),
    count(run.outdated, "Outdated listings skipped"));
  if (run.outdated_duplicates) lines.push(count(run.outdated_duplicates, "Outdated and duplicate (counted once)"));
  lines.push(count(run.excluded, "Excluded jobs"), count(run.review, "Jobs needing review"), count(run.strong, "Strong matches"));
  if (run.location_unverified) lines.push(count(run.location_unverified, "Held to confirm work location"));
  return lines;
}

export function CombinedStatus({ run }: { run: CombinedRun }) {
  const sources = Object.values(run.sources ?? {});
  return <div className="discovery-status">
    <p role="status">{combinedSummary(run)}</p>
    {sources.length > 0 && <details className="discovery-details">
      <summary>Run now details</summary>
      <ul>{combinedLines(run).map(line => <li key={line}>{line}</li>)}</ul>
      {Object.entries(run.errors ?? {}).map(([source, notes]) => <div key={source}>
        <p>{source}: errors and warnings</p>
        <ul className="warnings">{notes.map(note => <li key={note}>{note}</li>)}</ul>
      </div>)}
      {sources.filter(source => source.run).map(source => <div key={source.label}>
        <p><strong>{source.label}</strong></p>
        <RunStatus run={source.run} />
      </div>)}
    </details>}
  </div>;
}

export function creditLine(credits?: Credits) {
  if (!credits) return "";
  const remaining = credits.provider_remaining === null ? "" : ` · ${credits.provider_remaining} left on the account`;
  return `${credits.used_this_month} of ${credits.monthly_cap} credits used this month${remaining}` +
    (credits.projected_month ? ` · about ${credits.projected_month} at this pace` : "");
}

export function DiscoveryStatus({ overview }: { overview?: DiscoveryOverview }) {
  // The latest Run now is reported as one result until a scheduled or source-only check replaces it.
  if (overview?.combined_run) return <CombinedStatus run={overview.combined_run} />;
  return <>
    <RunStatus run={overview?.last_run} />
    {overview?.outlook_run && <RunStatus run={overview.outlook_run} />}
  </>;
}

export function RunStatus({ run }: { run?: DiscoveryRun | null }) {
  const details = run?.details;
  const notices = [...new Set([...(run?.notices ?? []), ...(details?.errors ?? [])])];
  return <div className="discovery-status">
    <p role="status">{runSummary(run)}</p>
    {(details || notices.length > 0) && <details className="discovery-details">
      <summary>{details?.outlook ? "Outlook discovery details" : "Discovery details"}</summary>
      {!!details?.sources.length && <ul>{details.sources.map(source => <li key={source.name}>
        <strong>{source.name}</strong> · {source.checked === null ? "checked count unavailable" : `${source.checked} checked`}
        {source.added !== null && ` · ${source.added} new`}
        {dispositionParts(source).map(part => ` · ${part}`).join("")}
        {dispositionLabels.some(([key]) => source[key] === null) && " · Some outcomes unavailable"}
      </li>)}</ul>}
      {details?.outlook && <p>
        {details.outlook.duplicates_skipped} duplicate listings skipped · {details.outlook.outdated_skipped} other outdated listings skipped
        {details.outlook.links_ignored !== undefined && ` · ${details.outlook.links_ignored} invalid email links ignored`}
        {details.outlook.emails_already_processed > 0 && ` · ${details.outlook.emails_already_processed} emails already processed`}
      </p>}
      {details?.theirstack.returned != null && <p>TheirStack returned {details.theirstack.returned} listings before local checks.</p>}
      {details?.theirstack.status === "not_searched" && <p>This run did not record why TheirStack was skipped.
        {details.theirstack.last_balance_at && ` Last reported balance ${centralDate(details.theirstack.last_balance_at)}.`}</p>}
      {details?.reasons === null && <p>Some outcomes and exclusion reasons are unavailable for this older run.</p>}
      {details?.reasons && Object.keys(details.reasons).length > 0 && <>
        <p>Exclusion reasons</p>
        <ul>{Object.entries(details.reasons).map(([reason, count]) => <li key={reason}>{count} · {reason}</li>)}</ul>
      </>}
      {notices.length > 0 && <ul className="warnings">{notices.map(note => <li key={note}>{note}</li>)}</ul>}
    </details>}
  </div>;
}

function CoverageReport() {
  const [report, setReport] = useState<Report>();
  useEffect(() => { api<Report>("/discovery/report").then(setReport).catch(() => setReport(undefined)); }, []);
  if (!report) return null;
  return <div className="coverage">
    {report.sources.length ? <table>
      <thead><tr><th>Source</th><th>Found</th><th>≤ 48 h</th><th>Date unverified</th><th>Older</th><th>Median delay</th></tr></thead>
      <tbody>{report.sources.map(item => <tr key={item.source}>
        <td>{item.source}</td><td>{item.found}</td><td>{item.qualified}</td><td>{item.unverified}</td><td>{item.stale}</td>
        <td>{item.max_latency_hours_median === null ? "—" : `up to ${item.max_latency_hours_median} h`}</td>
      </tr>)}</tbody>
    </table> : <p className="muted">No discovery results in the last 30 days.</p>}
    <p className="muted">{report.boards.auto} employer boards found automatically · {report.boards.manual} added by hand.
      {" "}{creditLine(report.credits)}</p>
    <ul className="muted">{report.limitations.map(item => <li key={item}>{item}</li>)}</ul>
  </div>;
}

export function DiscoverySettingsPanel({ overview, changed }: { overview?: DiscoveryOverview; changed: () => Promise<void> }) {
  const [feeds, setFeeds] = useState<Feed[]>([]);
  const [lists, setLists] = useState<Partial<Record<RoleList, string>>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!overview) return;
    setFeeds(overview.settings.feeds);
    setLists(Object.fromEntries(roleLists.map(([key]) => [key, overview.settings[key].join("\n")])));
  }, [overview]);
  if (!overview) return null;
  const settings = overview.settings;
  const maximum = (overview.search_max_cents / 100).toFixed(2);

  async function act(work: () => Promise<string>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const message = await work();
      await changed();
      setNotice(message);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Nova could not save discovery settings.");
    } finally {
      setBusy(false);
    }
  }

  const preferences = () => Object.fromEntries(roleLists.map(([key]) => [key, listOf(lists[key] ?? "")]));
  const listField = ([key, label, help]: typeof roleLists[number]) => <label key={key}>{label}
    <textarea aria-label={label} rows={Math.min(12, Math.max(4, settings[key].length))} value={lists[key] ?? ""}
      onChange={event => setLists({ ...lists, [key]: event.target.value })} />
    <span className="muted">{help}</span></label>;
  const confirm = () => act(async () => {
    await api<DiscoverySettings>("/discovery/preferences", "POST", preferences());
    return "Search preferences confirmed.";
  });

  const save = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void act(async () => {
      await api<DiscoverySettings>("/discovery/settings", "PUT", {
        ...settings,
        ...preferences(),
        theirstack: form.get("theirstack") === "on",
        theirstack_schedule: form.get("theirstack_schedule"),
        monthly_credit_cap: Number(form.get("monthly_credit_cap")),
        credits_per_run: Number(form.get("credits_per_run")),
        free_check_hours: Number(form.get("free_check_hours")),
        auto_boards: form.get("auto_boards") === "on",
        feeds: feeds.filter(feed => feed.board.trim()).map(feed => ({ ...feed, board: feed.board.trim() })),
        paid_search: form.get("paid_search") === "on",
        keep_for_writing_cents: Number(form.get("keep_for_writing_cents")),
        ...(overview.work_locations ? {
          work_country: String(form.get("work_country")),
          work_region: form.get("work_country") === "United States" ? String(form.get("work_region") ?? "") : "",
        } : {}),
      });
      return "Discovery settings saved.";
    });
  };

  return <section className="card settings discovery-settings" aria-labelledby="discovery-heading">
    <h2 id="discovery-heading">Discovery</h2>
    <p className="muted">Nova finds remote US jobs posted in the last 48 hours, checks them with the employer where it can,
      removes duplicates, screens and scores them. It never applies, signs in or sends your profile.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    <ScheduleSettings key={JSON.stringify([settings.automatic, settings.expire_unsaved_days])} overview={overview} busy={busy}
      save={update => void act(async () => {
        await api<DiscoverySettings>("/discovery/settings", "PUT", { ...settings, ...update });
        return "Schedule and cleanup saved.";
      })} />

    <h3>1 · Your search</h3>
    <p className="muted">Nova uses your screening rules: remote in the US, open to Texas, at least $110k, permanent or
      contract-to-hire. Enter one role or term per line. Changes rescore your saved jobs right away.</p>
    {roleLists.slice(0, 2).map(listField)}
    <details className="advanced">
      <summary>Fine-tune search and ranking</summary>
      {roleLists.slice(2).map(listField)}
    </details>
    <p><button className="outline" disabled={busy} onClick={() => void confirm()}>
      {settings.preferences_confirmed_at ? "Update search preferences" : "Confirm search preferences"}</button>
      {settings.preferences_confirmed_at && <span className="muted"> Confirmed {centralDate(settings.preferences_confirmed_at)}</span>}</p>

    <form onSubmit={save}>
      {overview.work_locations && <fieldset>
        <legend>Where you can work</legend>
        <p className="muted">A hard requirement for every source. Nova shows a job only when its posting allows work from this
          country and does not exclude this state. A job whose location is unclear is held, unscored, under the
          Work location unverified filter. The word “Remote” alone never counts.</p>
        <label>Country<select name="work_country" defaultValue={settings.work_country ?? "United States"}>
          {overview.work_locations.countries.map(name => <option key={name}>{name}</option>)}
        </select></label>
        <label>State (United States only)<select name="work_region" defaultValue={settings.work_region ?? "Texas"}>
          <option value="">Any state</option>
          {overview.work_locations.states.map(name => <option key={name}>{name}</option>)}
        </select></label>
        {overview.geography_review && <p className="muted">Last location review: {overview.geography_review.reviewed} jobs ·
          {" "}{overview.geography_review.excluded} outside your location ({overview.geography_review.archived} removed from the
          active list, {overview.geography_review.kept_protected} kept because you saved or worked on them) ·
          {" "}{overview.geography_review.verify} awaiting a location check.</p>}
      </fieldset>}
      <fieldset>
        <legend>2 · Main source: TheirStack</legend>
        <p className="muted">Covers LinkedIn, Indeed and company career sites. The free plan includes 350 jobs a month.
          {overview.theirstack_key ? " API key found." : <> One-time setup: create a free account at theirstack.com, copy the
            API key, then run <code>[Environment]::SetEnvironmentVariable('THEIRSTACK_API_KEY', '&lt;key&gt;', 'User')</code> in
            PowerShell and restart Nova.</>}</p>
        <label className="checkbox"><input type="checkbox" name="theirstack" defaultChecked={settings.theirstack} />
          Use TheirStack</label>
        <label>When to check<select name="theirstack_schedule" defaultValue={settings.theirstack_schedule}>
          <option value="daily">First scheduled run of each day and Run now</option>
          <option value="twice_daily">Every scheduled run and Run now</option>
          <option value="manual">Only when I click Run now</option>
        </select></label>
        <label>Monthly credit limit<input type="number" name="monthly_credit_cap" min={0} max={1000000}
          defaultValue={settings.monthly_credit_cap} /></label>
        <label>Most jobs per check<input type="number" name="credits_per_run" min={1} max={500}
          defaultValue={settings.credits_per_run} /></label>
        <p className="muted">{creditLine(overview.credits)}. One credit is one job. Nova never buys credits; on a paid plan,
          raise these two numbers (free plan: 25 jobs per check at most).</p>
      </fieldset>
      <fieldset>
        <legend>3 · Free checks</legend>
        <label className="checkbox"><input type="checkbox" name="auto_boards" defaultChecked={settings.auto_boards} />
          Follow employer job boards automatically ({overview.auto_boards ?? 0} found so far)</label>
        <label>Extra free checks on daily schedules<select name="free_check_hours" defaultValue={settings.free_check_hours}>
          <option value={0}>No</option><option value={1}>Every hour</option><option value={2}>Every 2 hours</option>
          <option value={4}>Every 4 hours</option>
        </select></label>
      </fieldset>
      <fieldset>
        <legend>Optional: OpenAI web search (paid)</legend>
        <label className="checkbox"><input type="checkbox" name="paid_search" defaultChecked={settings.paid_search} />
          Also search the web, at most ${maximum} per run from your $1 daily OpenAI budget</label>
        <label>Keep for résumés and letters (cents)<input type="number" name="keep_for_writing_cents" min={0} max={100}
          defaultValue={settings.keep_for_writing_cents} /></label>
      </fieldset>
      <details className="advanced">
        <summary>Advanced: add employer boards by hand</summary>
        {feeds.map((feed, index) => <div className="feed-row" key={index}>
          <label>Board type<select value={feed.provider} onChange={event => setFeeds(feeds.map((item, at) =>
            at === index ? { ...item, provider: event.target.value as Feed["provider"] } : item))}>
            <option>Greenhouse</option><option>Ashby</option><option>Lever</option>
          </select></label>
          <label>Board name<input value={feed.board} required pattern="[A-Za-z0-9_.\-]{1,100}" maxLength={100}
            placeholder="e.g. acme" onChange={event => setFeeds(feeds.map((item, at) =>
              at === index ? { ...item, board: event.target.value } : item))} /></label>
          <button type="button" className="outline" onClick={() => setFeeds(feeds.filter((_, at) => at !== index))}>Remove</button>
        </div>)}
        {feeds.length < 50 && <button type="button" className="outline"
          onClick={() => setFeeds([...feeds, { provider: "Greenhouse", board: "" }])}>Add employer board</button>}
        <p className="muted">Not needed normally: Nova adds the boards of employers it finds. The board name is the part after
          the site in a job link, such as job-boards.greenhouse.io/<strong>acme</strong>.</p>
      </details>
      <button className="primary" disabled={busy}>Save discovery settings</button>
    </form>

    <h3>Coverage and freshness (last 30 days)</h3>
    <CoverageReport key={overview.last_run?.id ?? 0} />
    <h3>Links to check yourself</h3>
    {overview.review.length ? <ul className="review-links">{overview.review.map(item => <li key={item.provider + item.url}>
      <a href={item.url} target="_blank" rel="noopener noreferrer">{item.url} <ArrowUpRight size={15} /></a>
      <span className="muted">{item.notes.join(" ")} Use Add job to paste the posting text.</span>
    </li>)}</ul> : <p className="muted">No unverified links.</p>}
  </section>;
}

export function JobSources({ jobId }: { jobId: string }) {
  const [sources, setSources] = useState<Source[]>([]);
  useEffect(() => { api<Source[]>(`/jobs/${encodeURIComponent(jobId)}/sources`).then(setSources).catch(() => setSources([])); }, [jobId]);
  if (!sources.length) return null;
  return <section><h3>Where Nova found this</h3>
    <ul className="review-links">{sources.map(source => <li key={source.provider + source.url}>
      <a href={source.url} target="_blank" rel="noopener noreferrer">{source.provider} <ArrowUpRight size={15} /></a>
      <span className="muted">Checked {centralDate(source.started_at)}{source.availability !== "verified" ? ` · ${source.availability}` : ""}
        {source.notes.length ? ` · ${source.notes.join(" ")}` : ""}
        {source.date_evidence?.length ? ` · Date evidence: ${source.date_evidence.join(" ")}` : ""}</span>
    </li>)}</ul>
  </section>;
}
