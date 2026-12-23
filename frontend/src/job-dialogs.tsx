import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowUpRight, Search, X } from "lucide-react";
import { api, centralDate, freshnessLabel, salary, status, type Job, type JobInput } from "./jobs";
import { JobSources } from "./discovery";
import { MatchingPanel, type Evaluation } from "./matching";

export function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    const trigger = document.activeElement;
    dialog?.showModal();
    return () => {
      dialog?.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    };
  }, []);
  return <dialog ref={ref} aria-labelledby="dialog-title" onCancel={event => { event.preventDefault(); close(); }}>
    <header className="dialog-header">
      <h2 id="dialog-title">{title}</h2>
      <button className="icon-button" aria-label="Close dialog" onClick={close}><X /></button>
    </header>
    {children}
  </dialog>;
}

export function JobForm({ job, submit, busy, startingUrl, preview, onEdit, editing }: {
  job?: JobInput; submit: (input: JobInput) => void; busy: boolean; startingUrl?: string;
  preview?: (input: JobInput) => void; onEdit?: () => void; editing?: boolean;
}) {
  const formRef = useRef<HTMLFormElement>(null);
  const read = (node: HTMLFormElement): JobInput => {
    const form = new FormData(node);
    const field = (key: string) => String(form.get(key) ?? "").trim();
    const cents = (key: string) => field(key) ? Math.round(Number(field(key)) * 100) : null;
    const number = (key: string) => field(key) ? Number(field(key)) : null;
    const tags = (key: string, separator: string) => field(key).split(separator).map(value => value.trim()).filter(Boolean);
    const fromSamePosting = field("url") === job?.url && field("company") === job?.company;
    return {
      title: field("title"), company: field("company"), url: field("url") || null,
      application_url: fromSamePosting ? job?.application_url : undefined,
      requisition_id: fromSamePosting ? job?.requisition_id : undefined,
      posting_location: fromSamePosting && field("workplace") === job?.workplace ? job?.posting_location : undefined,
      description: field("description"), workplace: field("workplace") as JobInput["workplace"],
      texas: field("texas") as JobInput["texas"], employment: field("employment") as JobInput["employment"],
      employer_maturity: field("employer_maturity") as JobInput["employer_maturity"],
      sector: field("sector") as JobInput["sector"],
      industry: field("industry"), posted_at: field("posted_at") || null,
      verified_at: field("url") === job?.url && field("description") === job?.description ? job?.verified_at : null,
      salary_min: cents("salary_min"), salary_max: cents("salary_max"),
      details: {
        required_years: number("required_years"), preferred_years: number("preferred_years"),
        required_skills: tags("required_skills", ","), preferred_skills: tags("preferred_skills", ","),
        education: field("education"), travel: field("travel"), on_call: field("on_call"),
        clearance: field("clearance"), employment_terms: field("employment_terms"), concerns: tags("concerns", "\n"),
      },
    };
  };
  const details = job?.details;
  return <form className="job-form" ref={formRef} onChange={onEdit} onSubmit={(event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submit(read(event.currentTarget));
  }}>
    <div className="form-grid">
      <label>Job title<input name="title" defaultValue={job?.title} maxLength={160} placeholder="Unknown" /></label>
      <label>Company<input name="company" defaultValue={job?.company} maxLength={160} placeholder="Unknown" /></label>
    </div>
    <div className="form-grid">
      <label>Employer maturity<select name="employer_maturity" defaultValue={job?.employer_maturity ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="established">Established</option>
        <option value="startup">Startup</option>
      </select></label>
      <label>Employer sector<select name="sector" defaultValue={job?.sector ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="finance">Finance</option>
        <option value="government">Government</option><option value="other">Other</option>
      </select></label>
    </div>
    <div className="form-grid">
      <label>Industry<input name="industry" defaultValue={job?.industry} maxLength={160} placeholder="Unknown" /></label>
      <label>Posting date<input name="posted_at" type="date" defaultValue={job?.posted_at ?? ""} /></label>
    </div>
    <label>Posting URL<input name="url" type="url" defaultValue={job?.url ?? startingUrl ?? ""} placeholder="https://…" /></label>
    <label>Posting description<textarea name="description" rows={5} defaultValue={job?.description} maxLength={30000} /></label>
    <div className="form-grid three">
      <label>Workplace<select name="workplace" defaultValue={job?.workplace ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="remote">Remote</option>
        <option value="hybrid">Hybrid</option><option value="onsite">On-site</option>
      </select></label>
      <label>Texas eligibility<select name="texas" defaultValue={job?.texas ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="allowed">Allowed</option>
        <option value="excluded">Excluded</option>
      </select></label>
      <label>Employment<select name="employment" defaultValue={job?.employment ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="permanent">Permanent</option>
        <option value="contract">Contract</option><option value="contract_to_hire">Contract-to-hire</option>
      </select></label>
    </div>
    <div className="form-grid">
      <label>Annual salary minimum (USD)<input name="salary_min" type="number" min="0" max="10000000"
        step="0.01" defaultValue={job?.salary_min == null ? "" : job.salary_min / 100} /></label>
      <label>Annual salary ceiling (USD)<input name="salary_max" type="number" min="0" max="10000000"
        step="0.01" defaultValue={job?.salary_max == null ? "" : job.salary_max / 100} /></label>
    </div>
    <details className="posting-details" open={preview ? true : undefined}>
      <summary>Requirements and workplace details</summary>
      <div className="form-grid">
        <label>Required years<input name="required_years" type="number" min="0" max="100"
          placeholder="Unknown" defaultValue={details?.required_years ?? ""} /></label>
        <label>Preferred years<input name="preferred_years" type="number" min="0" max="100"
          placeholder="Unknown" defaultValue={details?.preferred_years ?? ""} /></label>
        <label>Required technical skills<input name="required_skills" placeholder="Unknown"
          defaultValue={details?.required_skills.join(", ")} /></label>
        <label>Preferred technical skills<input name="preferred_skills" placeholder="Unknown"
          defaultValue={details?.preferred_skills.join(", ")} /></label>
        <label>Education requirements<textarea name="education" rows={2} maxLength={3000} placeholder="Unknown"
          defaultValue={details?.education} /></label>
        <label>Travel requirements<textarea name="travel" rows={2} maxLength={3000} placeholder="Unknown"
          defaultValue={details?.travel} /></label>
        <label>On-call expectations<textarea name="on_call" rows={2} maxLength={3000} placeholder="Unknown"
          defaultValue={details?.on_call} /></label>
        <label>Security clearance<textarea name="clearance" rows={2} maxLength={3000} placeholder="Unknown"
          defaultValue={details?.clearance} /></label>
      </div>
      <label>Workplace concerns (one per line)<textarea name="concerns" rows={2} placeholder="Unknown"
        defaultValue={details?.concerns.join("\n")} /></label>
      <label>Employment terms in source<input name="employment_terms" maxLength={300} placeholder="Unknown"
        defaultValue={details?.employment_terms} /></label>
    </details>
    <div className="detail-actions">
      {preview && <button type="button" className="outline" disabled={busy} onClick={() => {
        if (formRef.current?.reportValidity()) preview(read(formRef.current));
      }}>Update compatibility</button>}
      <button className="primary" disabled={busy}>{busy ? "Please wait…" : editing ? "Update posting" : "Add to Opportunities"}</button>
    </div>
  </form>;
}

interface Analysis {
  job: Job;
  evaluation: Evaluation | null;
  provider: string;
  warnings: string[];
}

export function AddJobForm({ submit, busy, existing }: {
  submit: (input: JobInput) => void; busy: boolean; existing?: Job;
}) {
  const [url, setUrl] = useState(existing?.url ?? "");
  const [analysis, setAnalysis] = useState<Analysis>();
  const [extracted, setExtracted] = useState<JobInput | undefined>(existing);
  const [loading, setLoading] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);

  async function analyze(input?: JobInput) {
    setLoading(true);
    setError("");
    try {
      const result = await api<Analysis>(input ? "/jobs/preview" : "/jobs/analyze", "POST",
        input ?? { url, job_id: existing?.id });
      setAnalysis(previous => input && previous ? { ...result, provider: previous.provider, warnings: previous.warnings } : result);
      if (!input) {
        // The API draft uses the inspection shape. Pass only form values so saving creates a new job.
        const { id, ...draft } = result.job;
        setExtracted(draft);
        setRevision(value => value + 1);
      }
      setDirty(false);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The posting could not be analyzed.");
    } finally {
      setLoading(false);
    }
  }

  return <div className="add-intake">
    <form className="job-form" onSubmit={event => { event.preventDefault(); void analyze(); }}>
      <label>Job posting URL<input type="url" required value={url} placeholder="https://…"
        onChange={event => {
          setUrl(event.target.value);
          setAnalysis(undefined);
          if (!existing) setExtracted(undefined);
          setError("");
        }} disabled={loading || busy} /></label>
      <button className="primary" disabled={loading || busy}><Search />{loading ? "Analyzing…" : "Analyze job"}</button>
    </form>
    {loading && <p role="status">Analyzing posting and checking your inventory…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {analysis && <AnalysisPreview analysis={analysis} dirty={dirty} />}
    {extracted
      ? <JobForm key={revision} job={extracted} busy={busy || loading} submit={submit} editing={Boolean(existing)}
        onEdit={() => setDirty(true)} preview={body => void analyze(body)} />
      : <details className="posting-details">
        <summary>Enter manually</summary>
        <JobForm key={url} startingUrl={url} busy={busy || loading} submit={submit}
          onEdit={() => setDirty(true)} preview={body => void analyze(body)} />
      </details>}
  </div>;
}

function AnalysisPreview({ analysis, dirty }: { analysis: Analysis; dirty: boolean }) {
  const { evaluation, job } = analysis;
  const skillList = (level: string) => [...new Set(evaluation?.criteria.filter(item =>
    item.dimension === "Technical alignment" && item.level === level).map(item => item.topic))].join(", ");
  const salaryFit = evaluation?.components.find(item => item.dimension === "Compensation")?.fit;
  const tenure = evaluation?.criteria.filter(item => item.dimension === "Experience and seniority") ?? [];
  const priority = job.screening.status === "exclude" ? "Excluded" : evaluation?.placement === "recommended"
    ? evaluation.band : evaluation?.placement === "worth_reviewing" ? "Worth reviewing" : "Review needed";
  const cited = new Set(evaluation?.portfolio_fact_ids ?? []);
  return <section className="match-panel" aria-label="Compatibility preview">
    <h3>Compatibility preview</h3>
    {analysis.provider && <p className="muted">Source {analysis.provider}</p>}
    {analysis.warnings.map(message => <p key={message} className="warning">{message}</p>)}
    {dirty ? <p className="muted">Fields changed. Update compatibility to review the revised match.</p> : <>
      <p><strong>{evaluation?.score != null ? `${evaluation.score}/100 · ${priority}` : `Unscored · ${priority}`}</strong>
        {evaluation && ` · ${evaluation.coverage}% evidence coverage${evaluation.provisional ? " · Provisional" : ""}`}</p>
      <p>{evaluation?.reason || (job.screening.status === "exclude"
        ? "This posting conflicts with your eligibility rules." : job.screening.geography === "verify"
        ? "Nova scores this job only after the posting shows it can be worked from your location. Use Edit posting to add it."
        : "A score needs a complete posting and available inventory evidence.")}</p>
      <dl className="facts">
        <div><dt>Matching skills</dt><dd>{skillList("direct") || "None evidenced"}</dd></div>
        <div><dt>Missing skills</dt><dd>{skillList("gap") || "No confirmed skill gaps"}</dd></div>
        <div><dt>Transferable experience</dt><dd>{[...new Set(evaluation?.criteria.filter(item =>
          item.level === "transferable").map(item => item.topic))].join(", ") || "None evidenced"}</dd></div>
        <div><dt>Experience level</dt><dd>{tenure.map(item => `${item.topic} · ${item.level}`).join(", ") || "Unknown"}</dd></div>
        <div><dt>Annual salary</dt><dd>{salary(job)}{salaryFit != null && ` · ${salaryFit}% fit`}</dd></div>
        <div><dt>Recommendation</dt><dd>{priority}</dd></div>
      </dl>
      {!!job.screening.findings.length && <ul className="finding-list">{job.screening.findings.map((item, index) =>
        <li key={index}><strong>{item.level === "exclude" ? "Hard exclusion" : "Needs review"} · {item.rule}</strong>
          <blockquote>{item.excerpt}</blockquote></li>)}</ul>}
      {!!job.details?.concerns.length && <details><summary>Potential workplace concerns</summary><ul className="finding-list">
        {job.details.concerns.map((value, index) => <li key={index}>{value}</li>)}
      </ul></details>}
      {evaluation && Object.keys(evaluation.facts).length > 0 && <details>
        <summary>Experience and portfolio evidence</summary>
        {[false, true].map(portfolio => {
          const evidence = Object.entries(evaluation.facts).filter(([id]) => cited.has(id) === portfolio);
          return evidence.length ? <div key={String(portfolio)}><strong>{portfolio ? "Portfolio" : "Experience inventory"}</strong>
            <ul>{evidence.map(([id, fact]) => <li key={id}>{fact}</li>)}</ul></div> : null;
        })}
      </details>}
    </>}
  </section>;
}

const actions: Record<string, string> = { save: "Saved", dismiss: "Dismissed", restore: "Restored for review", updated: "Posting updated" };

export function JobDetails({ job, decide, edit, busy, refresh }: {
  job: Job; decide: (action: "save" | "dismiss" | "restore", note?: string) => void;
  edit: () => void; busy: boolean; refresh: () => Promise<void>;
}) {
  const [dismiss, setDismiss] = useState(false);
  const canRestore = job.state === "dismissed" || (job.screening.status === "exclude" && !job.restored);
  return <div className="job-details">
    <p className="detail-subtitle">{job.company || "Company unknown"} · {job.synthetic ? "Synthetic fixture" : job.freshness ? "Discovered" : "Manual entry"} · {status(job)}
      {job.freshness && <> · {freshnessLabel(job)}</>}</p>
    <div className="detail-actions">
      {canRestore && <button className="primary" disabled={busy} onClick={() => decide("restore")}>Restore for review</button>}
      {job.state === "saved" && <span className="badge">Saved</span>}
      {job.state === "new" && !canRestore && <button className="primary" disabled={busy} onClick={() => decide("save")}>Save job</button>}
      {job.state !== "dismissed" && <button className="outline" disabled={busy} onClick={() => setDismiss(!dismiss)}>Dismiss job</button>}
      {!job.synthetic && <button className="outline" disabled={busy} onClick={edit}>Edit posting</button>}
      {!job.synthetic && job.state !== "dismissed" && (job.screening.status !== "exclude" || job.restored) && <>
        <a className={job.state === "saved" ? "primary" : "outline"} href={`#documents/${encodeURIComponent(job.id)}/resume`}>Generate résumé</a>
        <a className="outline" href={`#documents/${encodeURIComponent(job.id)}/cover_letter`}>Generate cover letter</a>
      </>}
    </div>
    {dismiss && job.state !== "dismissed" && <form className="dismiss-form" onSubmit={event => {
      event.preventDefault();
      decide("dismiss", String(new FormData(event.currentTarget).get("reason") ?? ""));
    }}>
      <label>Dismissal reason (optional)<input name="reason" maxLength={500} /></label>
      <button className="outline" disabled={busy}>Confirm dismissal</button>
    </form>}
    <dl className="facts">
      <div><dt>Workplace</dt><dd className="capitalize">{job.workplace}</dd></div>
      <div><dt>Texas eligibility</dt><dd className="capitalize">{job.texas}</dd></div>
      <div><dt>Employment</dt><dd className="capitalize">{job.employment.replaceAll("_", " ")}</dd></div>
      <div><dt>Annual pay</dt><dd>{salary(job)}</dd></div>
      <div><dt>Posted</dt><dd>{centralDate(job.posted_at)}</dd></div>
      <div><dt>First seen</dt><dd>{centralDate(job.first_seen)}</dd></div>
      <div><dt>Verification</dt><dd>{job.verified_at ? centralDate(job.verified_at) : "Unverified (offline)"}</dd></div>
      <div><dt>Match score</dt><dd>{job.score === null ? "Unscored" : `${job.score}% · synthetic fixture score`}</dd></div>
    </dl>
    {job.url && <a href={job.url} target="_blank" rel="noopener noreferrer" className="posting-link">Original posting <ArrowUpRight size={17} /></a>}
    <section>
      <h3>Screening evidence</h3>
      {job.screening.status === "pass" && <p>Clears the Phase 1 screening rules on the available evidence.</p>}
      {job.rationale && <p>{job.rationale}</p>}
      {job.warning && <p className="warning">{job.warning}</p>}
      {job.screening.findings.length > 0 && <ul className="finding-list">
        {job.screening.findings.map((finding, index) => <li key={index}>
          <strong>{finding.level === "exclude" ? "Exclusion" : "Review"} · {finding.rule}</strong>
          <blockquote>{finding.excerpt}</blockquote>
        </li>)}
      </ul>}
    </section>
    <section><h3>Posting description</h3>
      <p className="description">{job.description || "Description missing. Open Edit posting and paste the original text."}</p>
    </section>
    {!job.synthetic && <JobSources jobId={job.id} />}
    <MatchingPanel jobId={job.id} changed={refresh} deferred={job.evaluationDeferred} synthetic={job.synthetic}
      blocked={job.screening.status === "exclude" || !job.description || !job.title || !job.company} />
    <section><h3>Decision history</h3>
      {job.history.length ? <ol className="history">{job.history.map((event, index) => <li key={index}>
        {actions[event.action] ?? event.action} · <time dateTime={event.recorded_at}>{centralDate(event.recorded_at)}</time>
        {event.note && <p>{event.note}</p>}
      </li>)}</ol> : <p className="muted">No decisions recorded.</p>}
    </section>
  </div>;
}
