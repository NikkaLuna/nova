import { useEffect, useState, type FormEvent } from "react";
import { api, centralDate } from "./jobs";

export interface Summary {
  score: number | null;
  coverage: number;
  band: string;
  placement: "recommended" | "worth_reviewing" | "opportunities_only";
  provisional: boolean;
  career_priority: number;
  employer_preference: number;
}

export interface Evaluation extends Summary {
  reason: string;
  components: { dimension: string; fit: number | null }[];
  criteria: { topic: string; excerpt: string; fact_ids: string[]; level: string; required: boolean; dimension: string }[];
  concerns: { label: string; excerpt: string }[];
  facts: Record<string, string>;
  portfolio_fact_ids?: string[];
  unreviewed_fact_ids?: string[];
  gaps: string[];
  confidence: "limited" | "moderate";
  recorded_at: string;
  as_of: string;
}

interface Balance {
  day_remaining_cents: number;
  month_remaining_cents: number;
  evaluations_remaining: number;
}

const asDollars = (cents: number) => `$${(cents / 100).toFixed(2)}`;

export function SimulatedBudget() {
  const [balance, setBalance] = useState<Balance>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<Balance>("/budget").then(result => { if (active) setBalance(result); })
      .catch(() => { if (active) setError("Simulated budget is temporarily unavailable."); });
    return () => { active = false; };
  }, []);
  return <section className="card settings">
    <h2>Simulated evaluation budget</h2>
    <p className="muted">Local simulation. Actual charges are $0.</p>
    {error && <p role="alert">{error}</p>}
    {balance && <dl className="facts">
      <div><dt>Daily remaining</dt><dd>{asDollars(balance.day_remaining_cents)} of $1.00</dd></div>
      <div><dt>Monthly remaining</dt><dd>{asDollars(balance.month_remaining_cents)} of $30.00</dd></div>
      <div><dt>Evaluations left today</dt><dd>{balance.evaluations_remaining} of 200</dd></div>
    </dl>}
  </section>;
}

export function MatchingPanel({ jobId, blocked, changed, deferred, synthetic }: {
  jobId: string; blocked: boolean; changed: () => Promise<void>; deferred?: string; synthetic: boolean;
}) {
  const [result, setResult] = useState<Evaluation | null>(null);
  const [balance, setBalance] = useState<Balance>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const url = `/jobs/${jobId}/evaluation`;

  useEffect(() => {
    let active = true;
    Promise.all([api<Evaluation | null>(url), api<Balance>("/budget")])
      .then(([evaluation, budget]) => {
        if (active) { setResult(evaluation); setBalance(budget); }
      })
      .catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [url]);

  async function run() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await api<{ evaluation: Evaluation; reused: boolean }>(url, "POST");
      setResult(response.evaluation);
      setNotice(response.reused ? "Reused the existing evaluation." : "Evaluation saved.");
      await changed();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The evaluation could not run.");
    } finally {
      try { setBalance(await api<Balance>("/budget")); }
      catch { setBalance(undefined); }
      setBusy(false);
    }
  }

  return <section className="match-panel" aria-labelledby="evidence-evaluation">
    <h3 id="evidence-evaluation">Evidence-based evaluation</h3>
    {blocked ? <p className="muted">Resolve the screening exclusion or complete the posting before evaluation.</p> : <>
      <p className="muted">{synthetic
        ? "Uses the sample inventory. You can evaluate without approving sample entries."
        : "Uses your inventory automatically when you add or update a posting."} Evaluation runs locally and costs $0.</p>
      {balance && <p className="muted">Simulated balance {asDollars(balance.day_remaining_cents)} today · {asDollars(balance.month_remaining_cents)} this month · {balance.evaluations_remaining} evaluations today</p>}
      <button className="outline" onClick={() => void run()} disabled={busy}>{busy ? "Evaluating…" : "Evaluate match"}</button>
    </>}
    {error && <p className="error" role="alert">{error}</p>}
    {!error && deferred && <p className="notice">{deferred}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {result && <>
      <p><strong>{result.score === null ? "Unscored" : `${result.score}% fit · ${result.band}`}</strong>
        {" · "}{result.coverage}% evidence coverage{result.provisional && " · Provisional"}</p>
      <p>{result.reason}</p>
      {!!result.unreviewed_fact_ids?.length && <p className="muted">This match uses unreviewed inventory evidence.</p>}
      <p className="muted">Confidence {result.confidence} · Evidence evaluated {centralDate(result.recorded_at)}</p>
      <dl className="facts">{result.components.map(component => <div key={component.dimension}>
        <dt>{component.dimension}</dt><dd>{component.fit === null ? "Unknown" : `${component.fit}%`}</dd>
      </div>)}</dl>
      {result.gaps.length > 0 && <div><strong>Mandatory gaps or unknowns</strong><ul className="finding-list">
        {result.gaps.map(gap => <li key={gap}>{gap}</li>)}
      </ul></div>}
      {result.concerns.length > 0 && <div><strong>Conditions to review</strong><ul className="finding-list">
        {result.concerns.map(concern => <li key={concern.label + concern.excerpt}>
          {concern.label}<blockquote>{concern.excerpt}</blockquote>
        </li>)}
      </ul></div>}
      {!!result.criteria.length && <details><summary>Posting excerpts and inventory evidence</summary>
        <ul className="finding-list">{result.criteria.map((criterion, index) => <li key={index}>
          <strong>{criterion.topic} · {criterion.dimension} · {criterion.level}
            {criterion.required ? " · Required" : ""}</strong>
          <blockquote>{criterion.excerpt}</blockquote>
          {criterion.fact_ids.map(id => <p key={id}>{result.facts[id]} <small>({id}
            {result.portfolio_fact_ids?.includes(id) ? " · Portfolio" : " · Experience inventory"}
            {result.unreviewed_fact_ids?.includes(id) ? " · Unreviewed" : ""})</small></p>)}
        </li>)}</ul>
      </details>}
    </>}
  </section>;
}

type State = "pending" | "approved" | "rejected";

interface Fact {
  synthetic: boolean;
  status: State;
  version: number;
  source: {
    id: string;
    text: string;
    source_evidence: string;
    skills: string[];
    kind: string;
    project_id: string | null;
    measurement_scope: string | null;
    start_date: string | null;
    end_date: string | null;
    ongoing: boolean;
    approval_state: State;
    original_review_state?: string;
    withheld_from_matching?: boolean;
  };
}

export function Experience({ changed }: { changed: () => Promise<void> }) {
  const [facts, setFacts] = useState<Fact[]>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [source, setSource] = useState<"sample" | "personal">("sample");
  const [adding, setAdding] = useState(false);
  const [importing, setImporting] = useState(false);
  const load = () => api<Fact[]>("/inventory").then(setFacts);

  useEffect(() => {
    let active = true;
    api<Fact[]>("/inventory").then(result => { if (active) setFacts(result); })
      .catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, []);

  function switchScope(next: "sample" | "personal") {
    if (next === source) return;
    setSource(next);
    setNotice("");
    setError("");
    setAdding(false);
    setImporting(false);
  }

  async function update(action: () => Promise<string>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setNotice(await action());
      await load();
      await changed();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Nova could not update the inventory.");
    } finally {
      setBusy(false);
    }
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (key: string) => String(form.get(key) ?? "").trim();
    await update(async () => {
      await api("/inventory", "POST", {
        text: field("text"), source_evidence: field("source_evidence"), kind: field("kind"),
        skills: field("skills").split(",").map(skill => skill.trim()).filter(Boolean),
        project_id: field("project_id") || null, measurement_scope: field("measurement_scope") || null,
        start_date: field("start_date") || null, end_date: field("end_date") || null,
        ongoing: form.has("ongoing"),
      });
      setAdding(false);
      return "Fact added for review.";
    });
  }

  async function importFacts(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("inventory_file");
    await update(async () => {
      if (!(file instanceof File) || !file.size) throw new Error("Choose a Markdown or JSON inventory file.");
      if (file.size > 2_000_000) throw new Error("Use an inventory file under 2 MB.");
      const content = await file.text();
      let parsed: unknown;
      if (/\.(md|markdown)$/i.test(file.name)) {
        parsed = { markdown: content };
      } else {
        try { parsed = JSON.parse(content); }
        catch { throw new Error("Choose the Nova inventory Markdown file or a valid JSON inventory."); }
      }
      const result = await api<{ added: number; evaluated: number }>("/inventory/import", "POST", parsed);
      setImporting(false);
      const entries = result.added === 1 ? "entry" : "entries";
      const jobs = result.evaluated === 1 ? "job" : "jobs";
      return `Imported ${result.added} new ${entries}. Matches available for ${result.evaluated} ${jobs}.`;
    });
  }

  const visible = facts?.filter(fact => fact.synthetic === (source === "sample"));
  return <>
    <header className="hero page-hero"><h1>Professional Experience</h1>
      <p className="hero-meta">Review the evidence Nova uses to explain matches.</p>
    </header>
    <section className="card inventory-toolbar">
      <div className="detail-actions" role="group" aria-label="Inventory scope">
        <button className="outline" aria-pressed={source === "sample"} disabled={busy} onClick={() => switchScope("sample")}>Sample inventory</button>
        <button className="outline" aria-pressed={source === "personal"} disabled={busy} onClick={() => switchScope("personal")}>Personal inventory</button>
      </div>
      {source === "sample" ? <button className="primary" disabled={busy} onClick={() => void update(async () => {
        const result = await api<{ added: number }>("/inventory/demo", "POST");
        return result.added ? "Sample facts added for review." : "Sample facts are already loaded.";
      })}>Load sample inventory</button> : <div className="detail-actions">
        <button className="primary" disabled={busy} onClick={() => { setImporting(!importing); setAdding(false); }}>Import inventory</button>
        <button className="outline" disabled={busy} onClick={() => { setAdding(!adding); setImporting(false); }}>Add fact</button>
      </div>}
    </section>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {source === "personal" && adding && <form className="card inventory-form" onSubmit={event => void add(event)}>
      <label>Fact<textarea name="text" required maxLength={4000} /></label>
      <label>Source evidence<textarea name="source_evidence" required maxLength={8000} /></label>
      <div className="form-grid">
        <label>Skills (comma-separated)<input name="skills" /></label>
        <label>Evidence type<select name="kind" defaultValue="responsibility">
          <option value="skill">Skill</option><option value="responsibility">Responsibility</option>
          <option value="ownership">Technical ownership</option><option value="tenure">Relevant tenure</option>
          <option value="advancement">Advancement</option>
        </select></label>
        <label>Project ID<input name="project_id" maxLength={160} /></label>
        <label>Measurement scope<input name="measurement_scope" maxLength={1000} /></label>
        <label>Start date<input name="start_date" type="date" /></label>
        <label>End date<input name="end_date" type="date" /></label>
      </div>
      <label className="checkbox"><input type="checkbox" name="ongoing" /> Ongoing experience</label>
      <button className="primary" disabled={busy}>Add for review</button>
    </form>}
    {source === "personal" && importing && <form className="card inventory-form" onSubmit={event => void importFacts(event)}>
      <p>Choose your Nova master inventory in Markdown or schema 2.1 JSON. Nova uses the inventory to match saved and new postings automatically.</p>
      <label>Inventory file<input type="file" name="inventory_file" accept=".md,.markdown,.json,text/markdown,application/json" required /></label>
      <button className="primary" disabled={busy}>Import and match</button>
    </form>}
    {!facts && !error && <p role="status">Loading inventory…</p>}
    {visible && !visible.length && <p className="card empty">
      {source === "sample" ? "Load the sample inventory to try matching a sample job."
        : "No personal experience has been imported here yet. Use Import inventory to bring in your existing career inventory all at once."}
    </p>}
    <div className="job-stack">{visible?.map(fact => {
      const entry = fact.source;
      const review = (status: State) => update(async () => {
        await api(`/inventory/${source}/${encodeURIComponent(entry.id)}`, "PUT", { status, version: fact.version });
        return "Review saved.";
      });
      return <article className="card inventory-fact" key={entry.id}>
        <div className="job-heading"><h3>{entry.text}</h3>
          <span className="badge capitalize">{entry.withheld_from_matching ? "Withheld" : fact.status}</span></div>
        <p className="muted capitalize">{entry.kind} · {entry.skills.join(", ") || "No skill tags"}</p>
        <blockquote>{entry.source_evidence}</blockquote>
        {entry.project_id && <p>Project {entry.project_id}</p>}
        {entry.measurement_scope && <p>Measurement scope {entry.measurement_scope}</p>}
        {entry.start_date && <p>{entry.start_date} to {entry.end_date || (entry.ongoing ? "ongoing" : "unknown")}</p>}
        {entry.withheld_from_matching ? <p className="muted">Kept for reference and excluded from matching.</p> : <div className="detail-actions">
          {fact.status !== "approved" && <button className="outline" disabled={busy} onClick={() => void review("approved")}>Approve</button>}
          {fact.status !== "rejected" && <button className="outline" disabled={busy} onClick={() => void review("rejected")}>Reject</button>}
          {fact.status !== "pending" && <button className="outline" disabled={busy} onClick={() => void review("pending")}>Return to pending</button>}
        </div>}
      </article>;
    })}</div>
  </>;
}
