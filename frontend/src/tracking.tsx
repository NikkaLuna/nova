import { useEffect, useState, type FormEvent } from "react";
import { ChevronDown, Send } from "lucide-react";
import { Orbit } from "./celestial";
import { api, centralDate, type Job } from "./jobs";

export type Stage = "saved" | "resume_prepared" | "applied" | "recruiter_contacted" | "phone_screening" | "assessment" |
  "technical_interview" | "final_interview" | "offer_received" | "rejected" | "withdrawn" | "no_response" | "offer_accepted";

export interface StageEvent {
  id: number; stage: Stage; label: string; occurred_on: string; note: string; recorded_at: string; removed_at: string | null;
}
export interface Reminder {
  id: number; application_id: string; due_on: string; note: string; origin: "auto" | "manual";
  state: "open" | "done" | "dismissed"; snoozed_until: string | null; due: boolean;
}
export interface Prep {
  research: string; questions: string[]; gaps: string[]; technical: string[]; system_design: string[];
  ask: string[]; negotiation: string[]; evidence_note: string; origin: string; created_at: string;
  star: { fact_id: string; fact: string; shows: string; prompts: string[] }[];
}
export interface Application {
  id: string; job_id: string; title: string; company: string; url: string | null; stage: Stage; label: string;
  submitted_on: string | null; frozen_score: number | null; contacts: string; salary_notes: string; notes: string;
  submitted_documents: { kind: string; revision_id: number; revision: number; file: string }[];
  events: StageEvent[]; reminders: Reminder[]; prep: Prep | null; created_at: string;
}
export interface TrackingOverview {
  applications: Application[];
  follow_ups: (Reminder & { title: string; company: string; job_id: string })[];
  interviews: (StageEvent & { application_id: string; job_id: string; title: string; company: string; upcoming: boolean })[];
  stages: { id: Stage; label: string }[];
}
export interface TrackedJob { id: string; stage: string; label: string; submitted_on: string | null }
export interface Answer { answer: string; citations: { kind: "job" | "application"; id: string; label: string }[] }

export const INTERVIEW_STAGES: Stage[] = ["phone_screening", "assessment", "technical_interview", "final_interview"];

/** Today's date in Central time, as YYYY-MM-DD. */
export function centralToday(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago" }).format(now);
}

export function addDays(day: string, days: number) {
  const date = new Date(`${day}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function upcomingInterviews(overview?: TrackingOverview) {
  return overview?.interviews.filter(event => event.upcoming) ?? [];
}

function useTracking() {
  const [overview, setOverview] = useState<TrackingOverview>();
  const [error, setError] = useState("");
  const load = async () => {
    try { setOverview(await api<TrackingOverview>("/applications")); setError(""); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Nova could not load applications."); }
  };
  useEffect(() => { void load(); }, []);
  return { overview, error, setError, load };
}

async function attempt(action: () => Promise<unknown>, done: () => Promise<void>, fail: (message: string) => void) {
  try { await action(); await done(); }
  catch (failure) { fail(failure instanceof Error ? failure.message : "Nova could not save this change."); }
}

function StageForm({ stages, submit, label = "Add status", initial = "applied" }: {
  stages: TrackingOverview["stages"]; submit: (stage: Stage, day: string, note: string) => void; label?: string; initial?: Stage;
}) {
  return <form className="stage-form" onSubmit={(event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    submit(form.get("stage") as Stage, String(form.get("day")), String(form.get("note") ?? "").trim());
  }}>
    <label>Status<select name="stage" defaultValue={initial}>
      {stages.map(stage => <option key={stage.id} value={stage.id}>{stage.label}</option>)}</select></label>
    <label>Date<input name="day" type="date" required defaultValue={centralToday()} /></label>
    <label>Note<input name="note" maxLength={2000} placeholder="Optional" /></label>
    <button className="primary">{label}</button>
  </form>;
}

const STAGE_LABELS: TrackingOverview["stages"] = [
  ["saved", "Saved"], ["resume_prepared", "Résumé prepared"], ["applied", "Applied"],
  ["recruiter_contacted", "Recruiter contacted"], ["phone_screening", "Phone screening"], ["assessment", "Assessment"],
  ["technical_interview", "Technical interview"], ["final_interview", "Final interview"],
  ["offer_received", "Offer received"], ["rejected", "Rejected"], ["withdrawn", "Withdrawn"],
  ["no_response", "No response"], ["offer_accepted", "Offer accepted"],
].map(([id, label]) => ({ id: id as Stage, label }));

/** Shown in the job dialog. Tracking starts only when the owner chooses a status. */
export function TrackApplication({ job, tracked, changed }: { job: Job; tracked?: TrackedJob; changed: () => Promise<void> }) {
  const [error, setError] = useState("");
  if (job.synthetic) return null;
  if (tracked) return <section className="track-panel"><h3>Application</h3>
    <p>{tracked.label}{tracked.submitted_on ? ` · submitted ${centralDate(tracked.submitted_on)}` : " · not submitted yet"}
      {" "}<a href="#applications">Open in Applications</a></p></section>;
  return <section className="track-panel"><h3>Track application</h3>
    <p className="muted">Saving or preparing a résumé never counts as applying. Choose Applied only after you submit.</p>
    {error && <p className="error" role="alert">{error}</p>}
    <StageForm stages={STAGE_LABELS} initial="saved" label="Start tracking" submit={(stage, day, note) => void attempt(
      () => api(`/jobs/${job.id}/application`, "POST", { stage, occurred_on: day, note }), changed, setError)} />
  </section>;
}

function ReminderRow({ reminder, title, changed, fail }: {
  reminder: Reminder; title?: string; changed: () => Promise<void>; fail: (message: string) => void;
}) {
  const act = (action: string, until?: string) => void attempt(
    () => api(`/reminders/${reminder.id}`, "POST", { action, until }), changed, fail);
  return <li className="reminder">
    <div><strong>{reminder.note}</strong>{title && <span> · {title}</span>}
      <span className="muted"> · due {centralDate(reminder.due_on)}
        {reminder.snoozed_until && reminder.state === "open" ? ` · snoozed until ${centralDate(reminder.snoozed_until)}` : ""}
        {reminder.state !== "open" ? ` · ${reminder.state}` : ""}</span></div>
    <div className="detail-actions">
      {reminder.state === "open"
        ? <><button className="outline" onClick={() => act("done")}>Done</button>
          <button className="outline" onClick={() => act("snooze", addDays(centralToday(), 3))}>Snooze 3 days</button>
          <button className="text-button" onClick={() => act("dismiss")}>Dismiss</button></>
        : <button className="text-button" onClick={() => act("reopen")}>Reopen</button>}
    </div>
  </li>;
}

/** Home: follow-ups that are due today or overdue. */
export function FollowUps({ overview, changed }: { overview?: TrackingOverview; changed: () => Promise<void> }) {
  const [error, setError] = useState("");
  const due = overview?.follow_ups ?? [];
  if (!due.length && !error) return null;
  return <section className="card follow-ups" aria-labelledby="follow-ups"><h2 id="follow-ups">Follow-ups</h2>
    {error && <p className="error" role="alert">{error}</p>}
    <ul className="reminder-list">{due.map(item => <ReminderRow key={item.id} reminder={item}
      title={`${item.title} at ${item.company}`} changed={changed} fail={setError} />)}</ul>
  </section>;
}

function EventRow({ application, event, changed, fail }: {
  application: Application; event: StageEvent; changed: () => Promise<void>; fail: (message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const base = `/applications/${application.id}/events/${event.id}`;
  if (event.removed_at) return <li className="removed"><s>{event.label} · {centralDate(event.occurred_on)}</s>
    <span className="muted"> · removed as a correction</span></li>;
  return <li>
    {editing
      ? <form className="stage-form" onSubmit={(form: FormEvent<HTMLFormElement>) => {
        form.preventDefault();
        const data = new FormData(form.currentTarget);
        void attempt(() => api(base, "PUT", { occurred_on: String(data.get("day")), note: String(data.get("note")).trim() }),
          async () => { setEditing(false); await changed(); }, fail);
      }}>
        <strong>{event.label}</strong>
        <label>Date<input name="day" type="date" required defaultValue={event.occurred_on} /></label>
        <label>Note<input name="note" maxLength={2000} defaultValue={event.note} /></label>
        <button className="primary">Save correction</button>
        <button type="button" className="text-button" onClick={() => setEditing(false)}>Cancel</button>
      </form>
      : <><strong>{event.label}</strong> · {centralDate(event.occurred_on)}{event.note && <span> · {event.note}</span>}
        <span className="detail-actions inline">
          <button className="text-button" onClick={() => setEditing(true)}>Correct</button>
          <button className="text-button" onClick={() => void attempt(() => api(base, "DELETE"), changed, fail)}>Remove</button>
        </span></>}
  </li>;
}

function ApplicationCard({ application, stages, changed }: {
  application: Application; stages: TrackingOverview["stages"]; changed: () => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const base = `/applications/${application.id}`;
  const fail = (message: string) => { setSaved(""); setError(message); };
  const done = async () => { setError(""); await changed(); };
  return <details className="card application">
    <summary>
      <span><strong>{application.title}</strong> · {application.company}</span>
      <span className="stage-chip">{application.label}</span>
      <span className="muted">{application.submitted_on ? `Submitted ${centralDate(application.submitted_on)}` : "Not submitted"}</span>
      <ChevronDown size={18} />
    </summary>
    <div className="application-body">
      {error && <p className="error" role="alert">{error}</p>}
      {saved && <p className="notice" role="status">{saved}</p>}
      <section><h3>Timeline</h3>
        <ol className="timeline">{application.events.map(event =>
          <EventRow key={event.id} application={application} event={event} changed={done} fail={fail} />)}</ol>
        <StageForm stages={stages} initial={application.submitted_on ? "recruiter_contacted" : "applied"}
          submit={(stage, day, note) => void attempt(() => api(`${base}/events`, "POST", { stage, occurred_on: day, note }), done, fail)} />
      </section>
      <section><h3>Follow-ups</h3>
        {application.reminders.length
          ? <ul className="reminder-list">{application.reminders.map(reminder =>
            <ReminderRow key={reminder.id} reminder={reminder} changed={done} fail={fail} />)}</ul>
          : <p className="muted">No follow-ups yet.</p>}
        <form className="stage-form" onSubmit={(event: FormEvent<HTMLFormElement>) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const target = event.currentTarget;
          void attempt(() => api(`${base}/reminders`, "POST", { due_on: String(form.get("due")), note: String(form.get("note")).trim() }),
            async () => { target.reset(); await done(); }, fail);
        }}>
          <label>Follow-up<input name="note" required maxLength={300} placeholder="Email the recruiter" /></label>
          <label>Due<input name="due" type="date" required defaultValue={addDays(centralToday(), 7)} /></label>
          <button className="outline">Add follow-up</button>
        </form>
      </section>
      <section><h3>Contacts and notes</h3>
        <form className="details-form" onSubmit={(event: FormEvent<HTMLFormElement>) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          void attempt(() => api(base, "PUT", {
            contacts: String(form.get("contacts")), salary_notes: String(form.get("salary_notes")), notes: String(form.get("notes")),
          }), async () => { await done(); setSaved("Notes saved."); }, fail);
        }}>
          <label>Contacts<textarea name="contacts" rows={2} maxLength={4000} defaultValue={application.contacts} /></label>
          <label>Salary discussions<textarea name="salary_notes" rows={2} maxLength={4000} defaultValue={application.salary_notes} /></label>
          <label>Notes<textarea name="notes" rows={3} maxLength={8000} defaultValue={application.notes} /></label>
          <button className="outline">Save notes</button>
        </form>
      </section>
      <section><h3>Submitted documents</h3>
        {application.submitted_documents.length
          ? <ul className="document-list">{application.submitted_documents.map(doc => <li key={doc.revision_id}>
            <span>{doc.kind === "resume" ? "Résumé" : "Cover letter"} · revision {doc.revision}</span>
            <a href={`/api${base}/documents/${doc.revision_id}`}>Download submitted file</a></li>)}</ul>
          : <p className="muted">{application.submitted_on ? "No exported documents existed when you applied."
            : "Nova keeps the exported résumé and cover letter that exist when you mark this Applied."}</p>}
        {application.url && <p><a href={application.url} target="_blank" rel="noopener noreferrer">Original posting</a>
          {application.frozen_score !== null && <span className="muted"> · {application.frozen_score}% match when tracked</span>}</p>}
      </section>
    </div>
  </details>;
}

export function ApplicationsPage({ changed }: { changed: () => Promise<void> }) {
  const { overview, error, load } = useTracking();
  const refresh = async () => { await load(); await changed(); };
  return <>
    <header className="hero page-hero"><h1>Applications</h1>
      <p className="hero-meta"><span>Only you change a status</span><span>Drafts never count as applied</span></p></header>
    {error && <div className="error" role="alert">{error}</div>}
    {!overview && !error && <p className="loading" role="status">Loading applications…</p>}
    {overview && <FollowUps overview={overview} changed={refresh} />}
    {overview && <div className="job-stack">
      {overview.applications.map(application => <ApplicationCard key={application.id} application={application}
        stages={overview.stages} changed={refresh} />)}
      {!overview.applications.length && <div className="card empty"><p>No applications yet.</p>
        <p className="muted">Open a job in <a href="#opportunities">Opportunities</a> or <a href="#saved">Saved</a> and choose Start tracking.</p></div>}
    </div>}
  </>;
}

function PrepSheet({ prep }: { prep: Prep }) {
  const list = (title: string, items: string[]) => items.length ? <section><h4>{title}</h4>
    <ul>{items.map(item => <li key={item}>{item}</li>)}</ul></section> : null;
  return <div className="prep">
    <p className="warning-text">{prep.research}</p>
    {list("Likely questions", prep.questions)}
    <section><h4>STAR stories from your inventory</h4><p className="muted">{prep.evidence_note}</p>
      <ul>{prep.star.map(item => <li key={item.fact_id}><strong>{item.fact}</strong>
        <span className="muted"> · shows {item.shows}</span>
        <ul>{item.prompts.map(prompt => <li key={prompt}>{prompt}</li>)}</ul></li>)}</ul></section>
    {list("Gaps to prepare for honestly", prep.gaps)}
    {list("Python and DSA practice", prep.technical)}
    {list("System design", prep.system_design)}
    {list("Questions to ask", prep.ask)}
    {list("Negotiation", prep.negotiation)}
    <p className="muted">Prepared locally {centralDate(prep.created_at)}. No API cost.</p>
  </div>;
}

export function InterviewsPage() {
  const { overview, error, setError, load } = useTracking();
  const [busy, setBusy] = useState("");
  const byId = new Map(overview?.applications.map(app => [app.id, app]));
  const prepare = (id: string) => { setBusy(id); void attempt(() => api(`/applications/${id}/prep`, "POST"), load, setError).finally(() => setBusy("")); };
  const groups = [["Upcoming", overview?.interviews.filter(item => item.upcoming) ?? []],
    ["Past", overview?.interviews.filter(item => !item.upcoming).reverse() ?? []]] as const;
  return <>
    <header className="hero page-hero"><h1>Interviews</h1>
      <p className="hero-meta"><span>Dates come from your application timelines</span><span>Preparation on demand</span></p></header>
    {error && <div className="error" role="alert">{error}</div>}
    {!overview && !error && <p className="loading" role="status">Loading interviews…</p>}
    {overview && !overview.interviews.length && <div className="card empty"><p>No interviews recorded.</p>
      <p className="muted">Add a phone screening, assessment or interview to an application's timeline in <a href="#applications">Applications</a>. Future dates are allowed.</p></div>}
    {groups.map(([title, items]) => !!items.length && <section key={title} className="review-group"><h2>{title}</h2>
      <div className="job-stack">{items.map(item => {
        const app = byId.get(item.application_id);
        return <article key={item.id} className="card interview">
          <h3>{item.label} · {centralDate(item.occurred_on)}</h3>
          <p>{item.title} at {item.company}{item.note && <span className="muted"> · {item.note}</span>}</p>
          {app?.prep ? <details><summary>Preparation sheet</summary><PrepSheet prep={app.prep} /></details> : null}
          <button className="outline" disabled={busy === item.application_id} onClick={() => prepare(item.application_id)}>
            {busy === item.application_id ? "Preparing…" : app?.prep ? "Prepare again" : "Prepare"}</button>
        </article>;
      })}</div></section>)}
  </>;
}

const SUGGESTIONS = ["Which job should I look at first?", "Compare the top two", "Show me the gaps", "How are my applications going?"];

export function AskNova({ jobs, open }: { jobs: Job[]; open: (job: Job) => void }) {
  const [log, setLog] = useState<{ question: string; reply?: Answer; error?: string }[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const ask = async (question: string) => {
    if (!question.trim() || busy) return;
    setBusy(true);
    setText("");
    try { const reply = await api<Answer>("/ask", "POST", { question }); setLog(items => [...items, { question, reply }].slice(-6)); }
    catch (failure) { setLog(items => [...items, { question, error: failure instanceof Error ? failure.message : "Nova could not answer." }]); }
    finally { setBusy(false); }
  };
  return <details className="ask card" open>
    <summary><Orbit /><h2>Ask Nova</h2><span className="preview-label">Read-only</span><ChevronDown size={19} /></summary>
    <div className="ask-inner">
      {!log.length && <p className="muted">I answer from your saved records and link to them. I can't change anything.</p>}
      <div className="ask-log" aria-live="polite">{log.map((item, index) => <div key={index} className="ask-turn">
        <div className="bubble question">{item.question}</div>
        <div className="bubble answer">{item.error ?? item.reply?.answer}
          {!!item.reply?.citations.length && <ul className="citations" aria-label="Records used">{item.reply.citations.map(cite => {
            const job = cite.kind === "job" ? jobs.find(entry => entry.id === cite.id) : undefined;
            return <li key={cite.kind + cite.id}>{job ? <button className="text-button underlined" onClick={() => open(job)}>{cite.label}</button>
              : <a href="#applications">{cite.label}</a>}</li>;
          })}</ul>}</div>
      </div>)}</div>
      <div className="suggestions" aria-label="Suggested questions">
        {SUGGESTIONS.map(item => <button key={item} className="outline" disabled={busy} onClick={() => void ask(item)}>{item}</button>)}
      </div>
      <form className="ask-input" onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); void ask(text); }}>
        <label className="sr-only" htmlFor="ask-text">Ask Nova</label>
        <input id="ask-text" value={text} maxLength={500} placeholder="Ask Nova…" onChange={event => setText(event.target.value)} />
        <button className="send" aria-label="Send question" disabled={busy || !text.trim()}><Send /></button>
      </form>
    </div>
  </details>;
}

export { useTracking };
