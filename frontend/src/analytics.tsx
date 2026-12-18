import { useEffect, useState, type FormEvent } from "react";
import { api } from "./jobs";
import { addDays, centralToday } from "./tracking";

interface Rate { numerator: number; denominator: number; pending: number; percent: number | null }
interface Count { label: string; count: number }
export interface Report {
  start: string; end: string;
  filters: { family: string; source: string; band: string };
  options: { family: string[]; source: string[]; band: string[] };
  applications: {
    submitted: number; not_yet_submitted: number; oldest_submission_days: number | null;
    interview_rate: Rate; response_rate: Rate; rejection_rate: Rate;
    days_to_first_response: { median: number | null; count: number; without_response: number };
    by_week: { week: string; count: number }[]; statuses: Count[]; small_sample: boolean;
  };
  postings: { seen: number; salary: Count[]; salary_unknown: number };
  time_saved: { counts: Record<Task, number>; baselines: Record<Task, number>; minutes: number };
  costs: { openai_cents: number; openai_attempts: number; openai_unreconciled: number; theirstack_credits: number; theirstack_requests: number };
}
type Task = "screen_job" | "resume" | "cover_letter" | "interview_prep";
const TASKS: Record<Task, string> = { screen_job: "Screening a posting", resume: "Tailoring a résumé", cover_letter: "Writing a cover letter", interview_prep: "Preparing for an interview" };

/** "1 of 2 (50%) · 1 pending" - the numerator and denominator are always shown, never a bare percentage. */
export function rateText(rate: Rate) {
  if (!rate.denominator) return "No submitted applications in this period";
  return `${rate.numerator} of ${rate.denominator} (${rate.percent}%)${rate.pending ? ` · ${rate.pending} pending` : ""}`;
}

export function hoursText(minutes: number) {
  return minutes < 60 ? `${minutes} minutes` : `${(minutes / 60).toFixed(minutes % 60 ? 1 : 0)} hours`;
}

/** One-series bar chart with a table view. Bars carry no legend; the axis labels name them. */
function Bars({ title, rows, unit }: { title: string; rows: Count[]; unit: string }) {
  const [table, setTable] = useState(false);
  const top = Math.max(1, ...rows.map(row => row.count));
  return <figure className="chart">
    <figcaption><h3>{title}</h3>
      <button className="text-button underlined" aria-pressed={table} onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button></figcaption>
    {table || !rows.length
      ? <table><thead><tr><th scope="col">{unit}</th><th scope="col">Count</th></tr></thead>
        <tbody>{rows.map(row => <tr key={row.label}><th scope="row">{row.label}</th><td>{row.count}</td></tr>)}
          {!rows.length && <tr><td colSpan={2}>No records in this period.</td></tr>}</tbody></table>
      : <ul className="bars">{rows.map(row => <li key={row.label} title={`${row.label}: ${row.count}`} tabIndex={0}
          aria-label={`${row.label}: ${row.count}`}>
          <span className="bar-label">{row.label}</span>
          <span className="bar-track"><span className="bar" style={{ width: `${(100 * row.count) / top}%` }} /></span>
          <span className="bar-value">{row.count}</span></li>)}</ul>}
  </figure>;
}

function Stat({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return <div className="stat card"><span className="muted">{label}</span><strong>{value}</strong>{detail && <span className="muted">{detail}</span>}</div>;
}

export function AnalyticsPage() {
  const [query, setQuery] = useState({ start: addDays(centralToday(), -89), end: centralToday(), family: "", source: "", band: "" });
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  useEffect(() => {
    const params = new URLSearchParams(Object.entries(query).filter(([, value]) => value));
    api<Report>(`/analytics?${params}`).then(next => { setReport(next); setError(""); })
      .catch(failure => setError(failure instanceof Error ? failure.message : "Nova could not load analytics."));
  }, [query]);
  const set = (key: keyof typeof query, value: string) => { setSaved(""); setQuery(previous => ({ ...previous, [key]: value })); };
  const saveBaselines = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = Object.fromEntries(Object.keys(TASKS).map(key => [key, Number(form.get(key))]));
    void api("/analytics/baselines", "PUT", body).then(() => { setSaved("Baselines saved."); setQuery(previous => ({ ...previous })); })
      .catch(failure => setError(failure instanceof Error ? failure.message : "Nova could not save the baselines."));
  };
  const apps = report?.applications;
  return <>
    <header className="hero page-hero"><h1>Analytics</h1>
      <p className="hero-meta"><span>Your real records only</span><span>Sample jobs excluded</span></p></header>
    <div className="filter-bar card analytics-filters">
      <label>From<input type="date" value={query.start} onChange={event => set("start", event.target.value)} /></label>
      <label>To<input type="date" value={query.end} onChange={event => set("end", event.target.value)} /></label>
      {(["family", "source", "band"] as const).map(key => <label key={key}>
        {{ family: "Job family", source: "Source", band: "Score band" }[key]}
        <select value={query[key]} onChange={event => set(key, event.target.value)}>
          <option value="">All</option>{report?.options[key].map(option => <option key={option}>{option}</option>)}
        </select></label>)}
    </div>
    {error && <div className="error" role="alert">{error}</div>}
    {!report && !error && <p className="loading" role="status">Loading analytics…</p>}
    {report && apps && <>
      <section aria-labelledby="applications-heading"><h2 id="applications-heading" className="section-title">Applications submitted {report.start} to {report.end}</h2>
        <div className="stats">
          <Stat label="Submitted" value={String(apps.submitted)} detail={`${apps.not_yet_submitted} tracked but not submitted${apps.oldest_submission_days !== null ? ` · oldest ${apps.oldest_submission_days} days ago` : ""}`} />
          <Stat label="Screening or interview" value={apps.interview_rate.percent === null ? "–" : `${apps.interview_rate.percent}%`} detail={rateText(apps.interview_rate)} />
          <Stat label="Any human response" value={apps.response_rate.percent === null ? "–" : `${apps.response_rate.percent}%`} detail={rateText(apps.response_rate)} />
          <Stat label="Rejected" value={apps.rejection_rate.percent === null ? "–" : `${apps.rejection_rate.percent}%`} detail={rateText(apps.rejection_rate)} />
          <Stat label="Days to first human response" value={apps.days_to_first_response.median === null ? "–" : `${apps.days_to_first_response.median}`}
            detail={`Median of ${apps.days_to_first_response.count} · ${apps.days_to_first_response.without_response} without a response`} />
        </div>
        {apps.small_sample && apps.submitted > 0 && <p className="muted">Fewer than 20 applications: treat these rates as early signals, not trends. A rejection on its own doesn't count as a human response.</p>}
        <div className="chart-grid">
          <Bars title="Applications per week" unit="Week starting" rows={apps.by_week.map(row => ({ label: row.week, count: row.count }))} />
          <Bars title="Current status" unit="Status" rows={apps.statuses} />
        </div>
      </section>
      <section aria-labelledby="postings-heading"><h2 id="postings-heading" className="section-title">Postings first seen in this period</h2>
        <div className="chart-grid">
          <Bars title={`Posted salary (${report.postings.seen} postings)`} unit="Annual pay, midpoint" rows={report.postings.salary} />
          <div className="stats single"><Stat label="Pay not posted" value={String(report.postings.salary_unknown)} detail="Kept separate from the ranges" /></div>
        </div>
      </section>
      <section aria-labelledby="effort-heading"><h2 id="effort-heading" className="section-title">Estimated time saved and costs</h2>
        <div className="stats">
          <Stat label="Estimated time saved" value={hoursText(report.time_saved.minutes)} detail="An estimate from your baselines below, not a measurement" />
          <Stat label="OpenAI spending" value={`$${(report.costs.openai_cents / 100).toFixed(2)}`}
            detail={`${report.costs.openai_attempts} requests${report.costs.openai_unreconciled ? ` · ${report.costs.openai_unreconciled} still reserved at the maximum` : ""}`} />
          <Stat label="TheirStack credits" value={String(report.costs.theirstack_credits)} detail={`${report.costs.theirstack_requests} searches · separate from the OpenAI budget`} />
        </div>
        <form className="card settings baselines" onSubmit={saveBaselines}>
          <h3>Manual baselines (minutes per task before Nova)</h3>
          {(Object.keys(TASKS) as Task[]).map(key => <label key={key}>{TASKS[key]} · {report.time_saved.counts[key]} in this period
            <input name={key} type="number" min={0} max={600} required defaultValue={report.time_saved.baselines[key]} key={report.time_saved.baselines[key]} /></label>)}
          <button className="outline">Save baselines</button>
          {saved && <p className="notice" role="status">{saved}</p>}
        </form>
      </section>
    </>}
  </>;
}
