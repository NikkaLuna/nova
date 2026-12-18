import { useEffect, useState, type FormEvent } from "react";
import { ArrowUpRight } from "lucide-react";
import { api, centralDate } from "./jobs";

export interface Feed { provider: "Greenhouse" | "Ashby"; board: string }

export interface DiscoverySettings {
  feeds: Feed[];
  paid_search: boolean;
  keep_for_writing_cents: number;
  keep_for_afternoon_cents: number;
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
}

export interface ReviewLink { url: string; provider: string; notes: string[] }

export interface DiscoveryOverview {
  settings: DiscoverySettings;
  last_run: DiscoveryRun | null;
  review: ReviewLink[];
  search_max_cents: number;
}

export interface Source {
  url: string; provider: string; employer_url: string | null; availability: string; notes: string[]; started_at: string;
}

export function discoveryLabel(overview?: DiscoveryOverview) {
  if (!overview) return "Discovery";
  const { feeds, paid_search } = overview.settings;
  if (!feeds.length && !paid_search) return "Discovery not set up";
  return `Discovery · ${feeds.length} ${feeds.length === 1 ? "board" : "boards"}${paid_search ? " + web search" : ""}`;
}

const triggers: Record<string, string> = {
  manual: "Run now", morning: "Morning run", afternoon: "Afternoon run", weekly: "Weekly run", catch_up: "Catch-up run",
};

/** One plain sentence for the latest run, distinguishing failure from zero new openings. */
export function runSummary(run: DiscoveryRun | null | undefined): string {
  if (!run) return "Discovery has not run yet.";
  if (run.status === "disabled") return "Add an employer feed or turn on web search in Settings to start discovery.";
  if (run.status === "running" && !run.id) return "A discovery run is already in progress.";
  const when = run.finished_at ?? run.started_at;
  const label = triggers[run.trigger ?? ""] ?? "Run";
  if (run.status === "interrupted") return `${label} ${when ? centralDate(when) : ""} stopped before finishing. Earlier results are kept.`;
  if (run.status === "running") return `${label} in progress.`;
  const found = run.added ? `${run.added} new ${run.added === 1 ? "job" : "jobs"}` : "no new jobs";
  const outcome = run.status === "partial" ? "finished with problems" : "finished";
  return `${label} ${outcome} ${when ? centralDate(when) : ""} · ${run.checked ?? 0} checked · ${found}.`;
}

export function DiscoveryStatus({ overview }: { overview?: DiscoveryOverview }) {
  const run = overview?.last_run;
  return <div className="discovery-status" role="status">
    <p>{runSummary(run)}</p>
    {!!run?.notices.length && <ul className="warnings">{run.notices.map(note => <li key={note}>{note}</li>)}</ul>}
  </div>;
}

export function DiscoverySettingsPanel({ overview, changed }: { overview?: DiscoveryOverview; changed: () => Promise<void> }) {
  const [feeds, setFeeds] = useState<Feed[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => { if (overview) setFeeds(overview.settings.feeds); }, [overview]);
  if (!overview) return null;
  const settings = overview.settings;
  const maximum = (overview.search_max_cents / 100).toFixed(2);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api<DiscoverySettings>("/discovery/settings", "PUT", {
        feeds: feeds.filter(feed => feed.board.trim()).map(feed => ({ ...feed, board: feed.board.trim() })),
        paid_search: form.get("paid_search") === "on",
        keep_for_writing_cents: Number(form.get("keep_for_writing_cents")),
        keep_for_afternoon_cents: settings.keep_for_afternoon_cents,
      });
      await changed();
      setNotice("Discovery settings saved.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Nova could not save discovery settings.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="card settings discovery-settings" aria-labelledby="discovery-heading">
    <h2 id="discovery-heading">Discovery</h2>
    <p className="muted">Nova checks public employer job boards and, if you allow it, OpenAI web search. It never applies,
      signs in or sends your profile. Scheduled runs need <code>Register-NovaTasks.ps1</code>; otherwise use Run now on Home.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    <form onSubmit={event => void save(event)}>
      <fieldset>
        <legend>Employer job boards (free)</legend>
        {feeds.map((feed, index) => <div className="feed-row" key={index}>
          <label>Board type<select value={feed.provider} onChange={event => setFeeds(feeds.map((item, at) =>
            at === index ? { ...item, provider: event.target.value as Feed["provider"] } : item))}>
            <option>Greenhouse</option><option>Ashby</option>
          </select></label>
          <label>Board name<input value={feed.board} required pattern="[A-Za-z0-9_\-]{1,100}" maxLength={100}
            placeholder="e.g. acme" onChange={event => setFeeds(feeds.map((item, at) =>
              at === index ? { ...item, board: event.target.value } : item))} /></label>
          <button type="button" className="outline" onClick={() => setFeeds(feeds.filter((_, at) => at !== index))}>Remove</button>
        </div>)}
        {feeds.length < 6 && <button type="button" className="outline"
          onClick={() => setFeeds([...feeds, { provider: "Greenhouse", board: "" }])}>Add employer board</button>}
        <p className="muted">The board name is the part after the site in the employer's job link, such as
          job-boards.greenhouse.io/<strong>acme</strong> or jobs.ashbyhq.com/<strong>acme</strong>.</p>
      </fieldset>
      <fieldset>
        <legend>OpenAI web search (paid)</legend>
        <label className="checkbox"><input type="checkbox" name="paid_search" defaultChecked={settings.paid_search} />
          Search the web for new openings, at most ${maximum} per run from your $1 daily budget</label>
        <label>Keep for résumés and letters (cents)<input type="number" name="keep_for_writing_cents" min={0} max={100}
          defaultValue={settings.keep_for_writing_cents} /></label>
        <p className="muted">Needs the OpenAI SDK and <code>OPENAI_API_KEY</code>. If the budget can't cover a run,
          Nova pauses search and still checks employer boards.</p>
      </fieldset>
      <button className="primary" disabled={busy}>Save discovery settings</button>
    </form>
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
        {source.notes.length ? ` · ${source.notes.join(" ")}` : ""}</span>
    </li>)}</ul>
  </section>;
}
