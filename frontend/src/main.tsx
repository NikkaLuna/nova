import { useEffect, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowUpRight, BarChart3, Bookmark, BriefcaseBusiness, CalendarDays, Circle, CircleDot,
  ClipboardList, Flag, Folder, House, Plus, Search, Settings as SettingsIcon,
} from "lucide-react";
import { AnalyticsPage } from "./analytics";
import { Backups } from "./backups";
import { Constellation, Moon, Orbit } from "./celestial";
import { DiscoverySettingsPanel, DiscoveryStatus, combinedSummary, discoveryLabel, runSummary, scheduleLabel,
  type CombinedRun, type DiscoveryOverview, type DiscoverySettings } from "./discovery";
import { DocumentsPage, ResumeSettings } from "./documents";
import { InterviewPrepPage } from "./interview-prep";
import { PositioningSettings } from "./positioning";
import { OutlookSettingsPanel } from "./outlook";
import { AddJobForm, JobDetails, Modal } from "./job-dialogs";
import { Experience, SimulatedBudget } from "./matching";
import { ApplicationsPage, AskNova, FollowUps, InterviewsPage, TrackApplication, upcomingInterviews, type TrackingOverview } from "./tracking";
import {
  api, filters, freshnessLabel, greeting, heldForLocation, loadShowExcluded, salary, saveShowExcluded, selectJobs, shortlistEligible, status, visibleJobs,
  type Dashboard, type Filter, type Job, type JobInput, type Preferences, type Sort,
} from "./jobs";
import "./styles.css";

const navigation = [
  { id: "home", label: "Home", icon: House, enabled: true },
  { id: "opportunities", label: "Opportunities", icon: Search, enabled: true },
  { id: "saved", label: "Saved", icon: Bookmark, enabled: true },
  { id: "applications", label: "Applications", icon: ClipboardList, enabled: true },
  { id: "interviews", label: "Interviews", icon: CalendarDays, enabled: true },
  { id: "documents", label: "Documents", icon: Folder, enabled: true },
  { id: "experience", label: "Professional Experience", icon: BriefcaseBusiness, enabled: true },
  { id: "analytics", label: "Analytics", icon: BarChart3, enabled: true },
  { id: "settings", label: "Settings", icon: SettingsIcon, enabled: true },
] as const;

type Page = "home" | "opportunities" | "saved" | "applications" | "interviews" | "interview-prep" | "documents" | "experience" | "analytics" | "settings";
const validPages: Page[] = ["home", "opportunities", "saved", "applications", "interviews", "interview-prep",
  "documents", "experience", "analytics", "settings"];
const currentPage = () => validPages.find(page => page === location.hash.slice(1).split("/")[0]) ?? "home";

/** "#documents/<job id>/<kind>" opens or creates a tailored document for that job. */
function documentRequest() {
  const [page, jobId, kind] = location.hash.slice(1).split("/");
  return page === "documents" && jobId && (kind === "resume" || kind === "cover_letter")
    ? { jobId: decodeURIComponent(jobId), kind } as const : undefined;
}

function Sidebar({ page, setMode, busy, discovery }: {
  page: Page; setMode: (mode: Preferences["mode"]) => void; busy: boolean;
  discovery?: DiscoveryOverview;
}) {
  return <aside className="sidebar">
    <a href="#home" className="brand" aria-label="Nova home"><Moon /><span>Nova</span></a>
    <nav aria-label="Main navigation">{navigation.map(({ id, label, icon: Icon, ...item }) =>
      "enabled" in item
        ? <a key={id} href={`#${id}`} aria-current={page === id ? "page" : undefined}><Icon />{label}</a>
        : <button key={id} disabled title="Available in a later phase"><Icon />{label}</button>)}
    </nav>
    <div className="mode">
      <div className="mode-control" role="group" aria-label="Preferred discovery mode">
        {(["active", "passive"] as const).map(mode => {
          const active = discovery?.settings.automatic.frequency === (mode === "active" ? "twice_daily" : "weekly");
          return <button key={mode} aria-pressed={active} disabled={!discovery || busy}
            title={mode === "active" ? "Twice-daily preset" : "Saturday 8:30 AM Central preset"}
            onClick={() => setMode(mode)}>{active ? <CircleDot /> : <Circle />}
            {mode === "active" ? "Active" : "Passive"}</button>;
        })}
      </div>
      <span>{discoveryLabel(discovery)}</span>
    </div>
  </aside>;
}

function JobCard({ job, open, featured = false, showStatus = false, remove }: {
  job: Job; open: () => void; featured?: boolean; showStatus?: boolean; remove?: () => void;
}) {
  const score = job.evaluation ? job.evaluation.score : job.score;
  const scoreLabel = job.evaluation ? "Evidence-based simulated evaluation" : "Synthetic fixture score";
  return <article className={`card job-card${featured ? " featured" : ""}`}>
    <div className="job-heading">
      <div>
        <h3><button id={`job-title-${job.id}`} onClick={open}>{job.title || "Untitled posting"}</button></h3>
        <p className="job-meta">{job.company || "Company unknown"} <span>•</span> <span className="capitalize">{job.workplace}</span> <span>•</span> {salary(job)}</p>
      </div>
      {score !== null && <span className="badge score" title={scoreLabel}
        aria-label={`${score}% match, ${scoreLabel.toLowerCase()}`}>{score}% match</span>}
    </div>
    {showStatus && <p className="list-status"><span>{status(job)}</span>
      {job.state === "saved" && <span> · Saved</span>}{job.application && <span> · {job.application.label}</span>} · {job.synthetic ? "Sample job" : job.freshness ? "Discovered" : "Manual entry"}
      {job.freshness && <span className={`freshness ${job.freshness.status}`}> · {freshnessLabel(job)}</span>}</p>}
    {((job.state === "saved" && !job.synthetic) || remove) && <div className="job-actions">
      {job.state === "saved" && !job.synthetic &&
        <a className="outline" href={`#interview-prep/${encodeURIComponent(job.id)}`}>Interview Prep</a>}
      {remove && <button className="outline" onClick={remove} aria-describedby={`job-title-${job.id}`}>Delete</button>}
    </div>}
    {featured && <>
      {job.rationale && <p className="rationale">{job.rationale}</p>}
      {job.warning && <p className="warning"><Flag size={24} /> {job.warning}</p>}
      <div className="job-actions">
        {job.url
          ? <a href={job.url} className="posting-link" target="_blank" rel="noopener noreferrer">Original posting <ArrowUpRight /></a>
          : <button className="text-button" onClick={open}>Posting evidence <ArrowUpRight /></button>}
        <button className="primary" onClick={open}>Inspect job</button>
      </div>
    </>}
  </article>;
}

function Home({ data, add, open, showRecommended, discovery, runNow, busy, tracking, trackingChanged }: {
  data: Dashboard; add: () => void; open: (job: Job) => void; showRecommended: () => void;
  discovery?: DiscoveryOverview; runNow: () => void; busy: boolean;
  tracking?: TrackingOverview; trackingChanged: () => Promise<void>;
}) {
  const showSampleJobs = data.jobs.some(job => job.synthetic) && !data.jobs.some(job => !job.synthetic && job.evaluation);
  const rankedJobs = visibleJobs(data.jobs, false).filter(job => job.synthetic === showSampleJobs && shortlistEligible(job));
  const shortlist = selectJobs(rankedJobs, "recommended", "", "match");
  const reviewing = selectJobs(rankedJobs, "worth_reviewing", "", "match");
  const savedCount = visibleJobs(data.jobs, loadShowExcluded()).filter(job => job.state === "saved").length;
  return <>
    <header className="hero">
      <h1>{greeting()}, {data.settings.first_name}</h1>
      <p className="hero-meta"><span>{showSampleJobs ? "Offline demo · Sample jobs" : "Personal matches"}</span><span>Remote only</span><span>$110k minimum</span></p>
      <div className="hero-actions">
        <button className="primary" onClick={add}><Plus /> Add job</button>
        <button className="primary" disabled={busy || !discovery} onClick={runNow}>{busy ? "Working…" : "Run now"}</button>
      </div>
      <DiscoveryStatus overview={discovery} />
    </header>
    <div className="tiles" aria-label="Dashboard totals">
      <button className="tile sage" onClick={showRecommended}><Orbit /><span className="tile-number"><strong>{shortlist.length}</strong>Strong matches</span></button>
      <a className="tile mauve" href="#saved"><Bookmark /><span className="tile-number"><strong>{savedCount}</strong>Saved</span></a>
      <a className="tile blue" href="#interviews"><CalendarDays /><span className="tile-number"><strong>{upcomingInterviews(tracking).length}</strong>Interviews</span></a>
    </div>
    <FollowUps overview={tracking} changed={trackingChanged} />
    <div className="dashboard-grid">
      <section aria-labelledby="shortlist">
        <div className="section-heading"><h2 id="shortlist">Today’s shortlist</h2>
          <button className="text-button underlined" onClick={showRecommended}>View all</button>
        </div>
        <div className="job-stack">
          {shortlist.slice(0, 3).map((job, index) =>
            <JobCard key={job.id} job={job} open={() => open(job)} featured={index === 0} showStatus={!job.synthetic} />)}
          {!shortlist.length && <div className="card empty">No recommended jobs in this shortlist. <a href="#opportunities">Review Opportunities</a>.</div>}
        </div>
        {!!reviewing.length && <section className="review-group">
          <h2>Worth reviewing</h2>
          <div className="job-stack">{reviewing.slice(0, 3).map(job =>
            <JobCard key={job.id} job={job} open={() => open(job)} showStatus />)}</div>
        </section>}
      </section>
      <AskNova jobs={data.jobs} open={open} />
    </div>
  </>;
}

function Listings({ jobs, saved, filter, setFilter, add, open, remove }: {
  jobs: Job[]; saved: boolean; filter: Filter; setFilter: (filter: Filter) => void;
  add: () => void; open: (job: Job) => void; remove?: (job: Job) => void;
}) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<Sort>("match");
  const [showExcluded, setShowExcluded] = useState(loadShowExcluded);
  const active = saved ? "all" : filter;
  const matches = selectJobs(jobs, active, query, sort);
  const results = visibleJobs(matches, showExcluded, active);
  const held = active === "location" || active === "dismissed" ? 0 : matches.filter(heldForLocation).length;
  const hidden = matches.length - results.length - held;
  return <>
    <header className="hero page-hero"><h1>{saved ? "Saved" : "Opportunities"}</h1>
      <p className="hero-meta">{saved ? "Jobs you’ve saved for review" : "Discovered and manually added jobs"}</p>
      <button className="primary" onClick={add}><Plus /> Add job</button>
    </header>
    <div className="filter-bar card">
      <label>Search jobs<input type="search" value={query} placeholder="Title, company or keyword"
        onChange={event => setQuery(event.target.value)} /></label>
      {!saved && <label>Status filter<select value={filter} onChange={event => setFilter(event.target.value as Filter)}>
        {Object.entries(filters).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>}
      <label>Sort by<select value={sort} onChange={event => setSort(event.target.value as Sort)}>
        <option value="match">Match score</option><option value="recent">First seen</option>
        <option value="salary">Annual pay</option><option value="title">Job title</option>
      </select></label>
      <label className="checkbox"><input type="checkbox" checked={showExcluded} onChange={event => {
        setShowExcluded(event.target.checked);
        saveShowExcluded(event.target.checked);
      }} /> Show excluded jobs</label>
    </div>
    <p className="result-count" role="status">{results.length} {results.length === 1 ? "job" : "jobs"}{hidden > 0 && ` · ${hidden} excluded hidden`}{held > 0 && ` · ${held} awaiting work-location check (Status filter)`}</p>
    <div className="job-stack">
      {results.map(job => <JobCard key={job.id} job={job} open={() => open(job)} showStatus
        remove={remove && (() => remove(job))} />)}
      {!results.length && <div className="card empty">
        {hidden > 0 ? <p>Only excluded jobs match. Turn on Show excluded jobs to see them.</p>
          : held > 0 ? <p>Only jobs awaiting a work-location check match. Choose Work location unverified to see them.</p> : query || (!saved && filter !== "all")
          ? <><p>No jobs match these filters.</p><button className="outline" onClick={() => { setQuery(""); setFilter("all"); }}>Clear filters</button></>
          : <><p>{saved ? "Your saved jobs will appear here." : "No jobs have been added."}</p>
            {saved ? <a href="#opportunities">Browse Opportunities</a> : <button className="outline" onClick={add}>Add job</button>}</>}
      </div>}
    </div>
  </>;
}

function Settings({ data, change, busy, discovery, discoveryChanged, refresh }: {
  data: Dashboard; change: (settings: Preferences) => void; busy: boolean;
  discovery?: DiscoveryOverview; discoveryChanged: () => Promise<void>; refresh: () => Promise<void>;
}) {
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    change({ first_name: String(form.get("first_name")).trim(), mode: data.settings.mode });
  };
  return <>
    <header className="hero page-hero"><h1>Settings</h1><p className="hero-meta">Local preferences</p></header>
    <section className="card settings">
      <h2>Greeting</h2>
      <form onSubmit={submit}><label>First name<input name="first_name" required maxLength={50} defaultValue={data.settings.first_name} /></label>
        <button className="primary" disabled={busy}>Save preferences</button></form>
    </section>
    <section className="card settings"><h2>Status</h2>
      <dl className="facts">
        <div><dt>Discovery</dt><dd>{discoveryLabel(discovery)}</dd></div>
        <div><dt>Automatic discovery</dt><dd>{scheduleLabel(discovery)}</dd></div>
        <div><dt>Last run</dt><dd>{runSummary(discovery?.last_run)}</dd></div>
      </dl>
    </section>
    <DiscoverySettingsPanel overview={discovery} changed={discoveryChanged} />
    <OutlookSettingsPanel changed={discoveryChanged} />
    <PositioningSettings changed={refresh} />
    <ResumeSettings />
    <SimulatedBudget />
    <Backups />
  </>;
}

function App() {
  const [page, setPage] = useState<Page>(currentPage);
  const [hash, setHash] = useState(location.hash);
  const [data, setData] = useState<Dashboard>();
  const [discovery, setDiscovery] = useState<DiscoveryOverview>();
  const [tracking, setTracking] = useState<TrackingOverview>();
  const [filter, setFilter] = useState<Filter>("all");
  const [selection, setSelection] = useState<string>();
  const [form, setForm] = useState<"add" | "edit">();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [deleted, setDeleted] = useState<Job>();
  const selected = data?.jobs.find(job => job.id === selection);

  async function refresh() {
    const next = await api<Dashboard>("/dashboard");
    setData({ ...next, jobs: next.jobs.map(job => ({
      ...job, evaluation: next.evaluations[job.id], evaluationDeferred: next.deferred_evaluations[job.id],
      freshness: next.freshness?.[job.id], application: next.applications?.[job.id],
    })) });
    void api<TrackingOverview>("/applications").then(setTracking).catch(() => setTracking(undefined));
  }

  // Reading discovery state never starts a run. Only Run now and the scheduled runner do.
  const refreshDiscovery = async () => setDiscovery(await api<DiscoveryOverview>("/discovery"));

  async function load() {
    setError("");
    setLoading(true);
    void refreshDiscovery().catch(() => setDiscovery(undefined));
    try {
      await refresh();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Nova could not load.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
    const onHash = () => {
      setPage(currentPage());
      setHash(location.hash);
      setNotice("");
      // Links in a job dialog to Documents or Applications close it; other navigation keeps the dialog as before.
      if (["documents", "applications", "interviews", "interview-prep"].includes(currentPage())) { setSelection(undefined); setForm(undefined); }
    };
    addEventListener("hashchange", onHash);
    const timer = window.setInterval(() => { void refresh().catch(() => undefined); }, 15 * 60 * 1000);
    return () => { removeEventListener("hashchange", onHash); window.clearInterval(timer); };
  }, []);

  async function mutate(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Nova could not save this change.");
    } finally {
      setBusy(false);
    }
  }

  const replaceJob = (job: Job) => setData(previous => previous && ({
    ...previous,
    jobs: [job, ...previous.jobs.filter(existing => existing.id !== job.id)],
  }));
  const open = (job: Job) => { setError(""); setSelection(job.id); };
  // Quick Delete archives the job: it leaves every list at once, stays recognized by later discovery runs and
  // keeps its documents and history. A job with saved status or your work asks first. Undo is offered briefly.
  const remove = (job: Job) => mutate(async () => {
    const send = (confirm: boolean) => api<Job>(`/jobs/${job.id}/decisions`, "POST", { action: "delete", confirm });
    try {
      await send(false);
    } catch (failure) {
      if ((failure as { status?: number }).status !== 428) throw failure;
      if (!window.confirm(`Delete “${job.title || "Untitled posting"}”? ${(failure as Error).message}`)) return;
      await send(true);
    }
    setData(previous => previous && { ...previous, jobs: previous.jobs.filter(existing => existing.id !== job.id) });
    setDeleted(job);
  });
  const undoDelete = (job: Job) => mutate(async () => {
    setDeleted(undefined);
    await api<Job>(`/jobs/${job.id}/decisions`, "POST", { action: "undelete" });
    await refresh();
    setNotice("Job restored.");
  });
  useEffect(() => {
    if (!deleted) return;
    const timer = window.setTimeout(() => setDeleted(undefined), 10_000);
    return () => window.clearTimeout(timer);
  }, [deleted]);
  const add = () => { setError(""); setForm("add"); };
  const close = () => {
    if (!busy) { setSelection(undefined); setForm(undefined); setError(""); }
  };
  const showRecommended = () => { setFilter("recommended"); location.hash = "opportunities"; };
  const preferences = (next: Preferences) => mutate(async () => {
    const updated = await api<Preferences>("/preferences", "PUT", next);
    setData(previous => previous && { ...previous, settings: { ...previous.settings, ...updated } });
    setNotice("Preference saved.");
  });
  // Run now checks every ready source: Outlook job alerts, then TheirStack and employer boards.
  const runNow = () => mutate(async () => {
    const run = await api<CombinedRun>("/discovery/run-all", "POST");
    await Promise.all([refresh(), refreshDiscovery()]);
    if (run.status === "running" || run.status === "disabled") setNotice(combinedSummary(run));
  });
  const schedulePreset = (mode: Preferences["mode"]) => mutate(async () => {
    if (!discovery) return;
    const automatic: DiscoverySettings["automatic"] = mode === "active"
      ? { frequency: "twice_daily", weekdays: [0, 1, 2, 3, 4, 5, 6], times: ["08:30", "16:30"] }
      : { frequency: "weekly", weekdays: [5], times: ["08:30"] };
    await api<DiscoverySettings>("/discovery/settings", "PUT", { ...discovery.settings, automatic });
    await refreshDiscovery();
    setNotice("Discovery schedule saved.");
  });
  const saveForm = (input: JobInput) => mutate(async () => {
    const editing = form === "edit" && selected;
    const job = await api<Job>(editing ? `/jobs/${selected.id}` : "/jobs", editing ? "PUT" : "POST", input);
    replaceJob(job);
    await refresh();
    setForm(undefined);
    setSelection(job.id);
    if (!editing) { setFilter("all"); location.hash = "opportunities"; }
    setNotice(editing ? "Posting updated." : "Job added.");
  });

  return <div className="app">
    <Sidebar page={page} busy={busy} discovery={discovery} setMode={mode => void schedulePreset(mode)} />
    <main id="main">
      <Constellation />
      <div className="main-content">
        {!selected && !form && error && <div className="error" role="alert">{error}
          {!data && <button className="outline" onClick={() => void load()}>Retry</button>}</div>}
        {notice && !selected && !form && <p className="notice" role="status">{notice}</p>}
        {deleted && !selected && !form && <p className="notice" role="status">Deleted “{deleted.title || "Untitled posting"}”.{" "}
          <button className="text-button underlined" disabled={busy} onClick={() => void undoDelete(deleted)}>Undo</button></p>}
        {loading && !data && <p className="loading" role="status">Loading Nova…</p>}
        {data && page === "home" && <Home data={data} add={add} open={open} showRecommended={showRecommended}
          discovery={discovery} runNow={() => void runNow()} busy={busy} tracking={tracking} trackingChanged={refresh} />}
        {data && page === "applications" && <ApplicationsPage changed={refresh} />}
        {data && page === "interviews" && <InterviewsPage />}
        {data && page === "interview-prep" && <InterviewPrepPage key={hash}
          jobId={hash.slice(1).split("/")[1] || ""} />}
        {data && page === "analytics" && <AnalyticsPage />}
        {data && (page === "opportunities" || page === "saved") && <Listings key={page}
          jobs={page === "saved" ? data.jobs.filter(job => job.state === "saved") : data.jobs}
          saved={page === "saved"} filter={filter} setFilter={setFilter} add={add} open={open}
          remove={page === "opportunities" ? job => void remove(job) : undefined} />}
        {data && page === "settings" && <Settings data={data} change={next => void preferences(next)} busy={busy}
          discovery={discovery} discoveryChanged={async () => { await Promise.all([refreshDiscovery(), refresh()]); }} refresh={refresh} />}
        {data && page === "experience" && <Experience changed={refresh} />}
        {data && page === "documents" && <DocumentsPage key={hash} jobs={data.jobs} request={documentRequest()} />}
      </div>
    </main>
    {(form || selected) && <Modal title={form === "add" ? "Add job" : form === "edit" ? "Edit posting" : selected?.title || "Untitled posting"} close={close}>
      {error && <p className="error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {form ? <AddJobForm key={form} existing={form === "edit" ? selected : undefined} busy={busy} submit={input => void saveForm(input)} />
        : selected && <JobDetails key={selected.id + selected.state + String(selected.restored)} job={selected} busy={busy} refresh={refresh}
          edit={() => { setNotice(""); setError(""); setForm("edit"); }}
          decide={(action, note = "") => void mutate(async () => {
            replaceJob(await api<Job>(`/jobs/${selected.id}/decisions`, "POST", { action, note }));
            await refresh();
            setNotice(action === "save" ? "Job saved." : action === "dismiss" ? "Job dismissed." : "Job restored for review.");
          })} />}
      {!form && selected && <TrackApplication key={selected.id} job={selected} tracked={selected.application} changed={refresh} />}
      {!form && selected?.state === "saved" && !selected.synthetic && <div className="job-actions">
        <a className="outline" href={`#interview-prep/${encodeURIComponent(selected.id)}`}>Interview Prep</a>
      </div>}
    </Modal>}
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
