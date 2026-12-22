import { useEffect, useState, type FormEvent } from "react";
import { api, centralDate } from "./jobs";

const sections = {
  overview: "Overview", technical: "Technical Questions", system: "System Design", experience: "My Experience",
  behavioral: "Behavioral Questions", gaps: "Knowledge Gaps", salary: "Salary Negotiation",
} as const;
const modes = {
  python: "Python coding", backend: "Backend engineering", system: "System design", applied_ai: "Applied AI",
  behavioral: "Behavioral", experience: "Professional experience", mixed: "Mixed interview",
} as const;
type Section = keyof typeof sections;
type Mode = keyof typeof modes;
type Mark = { status: "unpracticed" | "practiced" | "mastered"; flagged: boolean };
type Salary = { floor: number; preferred: number; low: number; high: number; stretch: number | null };
type Question = { id: string; question: string; mode: Mode; difficulty: string; parts: Record<string, string>;
  fact_ids: string[]; anchors: string[]; spoken?: string };
type Evidence = { id: string; text: string; kind: "professional" | "portfolio" | "unclassified";
  label: string; measurement_scope: string | null };
type Feedback = { feedback: string; missing: string[]; follow_up: string; correctness?: number; completeness?: number;
  clarity?: number; depth?: number; reasoning?: number; relevance?: number };
type Attempt = { question_id: string; answer: string; feedback: Feedback; origin: "local" | "openai"; recorded_at: string };
type Workspace = {
  job_id: string; title: string; company: string; ai_available: boolean; notes: string; salary: Salary;
  sections: Partial<Record<Section, { cards: Question[]; generated_at: string; origin: "local" | "openai" }>>;
  evidence: Evidence[]; progress: Record<string, Mark>; attempts: Attempt[];
};

const initialMark: Mark = { status: "unpracticed", flagged: false };
const labels = { professional: "Professional evidence", portfolio: "Portfolio evidence", unclassified: "Verified evidence · scope unclassified" };

function EvidenceList({ question, evidence }: { question: Question; evidence: Evidence[] }) {
  const items = question.fact_ids.flatMap(id => {
    const item = evidence.find(entry => entry.id === id);
    return item ? [item] : [];
  });
  if (!question.fact_ids.length) return null;
  return <div className="prep-evidence">
    <h4>Verified inventory evidence</h4>
    {items.map(item => <div className="prep-citation" key={item.id}>
      <p className="muted">{labels[item.kind]}{item.label && ` · ${item.label}`} · {item.id}</p>
      <p>{item.text}</p>
      {item.measurement_scope && <p className="muted">{item.measurement_scope}</p>}
    </div>)}
    {items.length < question.fact_ids.length && <p className="muted">Some evidence is no longer verified. Generate this section again to update it.</p>}
  </div>;
}

function Answer({ question, evidence }: { question: Question; evidence: Evidence[] }) {
  return <>
    <dl className="prep-parts">{Object.entries(question.parts).map(([label, text]) => <div key={label}>
      <dt>{label}</dt><dd>{label === "Example" && text.includes("\n") ? <pre>{text}</pre> : text}</dd>
    </div>)}</dl>
    {question.spoken && <div className="prep-spoken"><h4>Spoken rehearsal</h4><p>{question.spoken}</p></div>}
    <EvidenceList question={question} evidence={evidence} />
    {question.anchors.length > 0 && !question.parts["Memory anchors"] && <p className="muted">Remember {question.anchors.join(" · ")}</p>}
  </>;
}

function QuestionCard({ question, data, busy, mark }: {
  question: Question; data: Workspace; busy: boolean; mark: (question: Question, mark: Mark) => void;
}) {
  const progress = data.progress[question.id] ?? initialMark;
  return <details className="prep-question card">
    <summary><span>{question.question}</span><span className="muted">{question.difficulty}
      {progress.status !== "unpracticed" && ` · ${progress.status}`}{progress.flagged && " · flagged"}</span></summary>
    <Answer question={question} evidence={data.evidence} />
    <div className="job-actions">
      <button className="outline" disabled={busy || progress.status === "practiced"}
        onClick={() => mark(question, { ...progress, status: "practiced" })}>Mark practiced</button>
      <button className="outline" disabled={busy || progress.status === "mastered"}
        onClick={() => mark(question, { ...progress, status: "mastered" })}>Mark mastered</button>
      <button className="outline" disabled={busy} aria-pressed={progress.flagged}
        onClick={() => mark(question, { ...progress, flagged: !progress.flagged })}>
        {progress.flagged ? "Remove study flag" : "Flag for study"}
      </button>
      {progress.status !== "unpracticed" && <button className="text-button" disabled={busy}
        onClick={() => mark(question, { ...progress, status: "unpracticed" })}>Reset status</button>}
    </div>
  </details>;
}

function SalaryForm({ values, busy, save }: { values: Salary; busy: boolean; save: (value: Salary) => void }) {
  const fields = { floor: "Minimum base", preferred: "Target base", low: "Preferred range start", high: "Preferred range end",
    stretch: "Stretch target" } as const;
  return <details className="prep-preferences">
    <summary>Edit salary preferences</summary>
    <form onSubmit={event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      save({ floor: Number(form.get("floor")), preferred: Number(form.get("preferred")), low: Number(form.get("low")),
        high: Number(form.get("high")), stretch: form.get("stretch") ? Number(form.get("stretch")) : null });
    }}>
      <div className="prep-salary-fields">{Object.entries(fields).map(([key, label]) => <label key={key}>{label}
        <input type="number" name={key} min={1000} max={1000000} step={1} required={key !== "stretch"}
          defaultValue={values[key as keyof Salary] ?? ""} />
      </label>)}</div>
      <button className="outline" disabled={busy}>Save salary preferences</button>
    </form>
  </details>;
}

function MockInterview({ data, questions, busy, useAI, send }: {
  data: Workspace; questions: Question[]; busy: boolean; useAI: boolean;
  send: (question: Question, answer: string, useAI: boolean) => Promise<boolean>;
}) {
  const [mode, setMode] = useState<Mode>("mixed");
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [revealed, setRevealed] = useState(false);
  const eligible = questions.filter(question => mode === "mixed" || question.mode === mode);
  const question = eligible[index % Math.max(eligible.length, 1)];
  const attempts = data.attempts.filter(entry => entry.question_id === question?.id);
  const latest = attempts.at(-1);
  function reset(next = 0) { setIndex(next); setAnswer(""); setRevealed(false); }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (question && answer.trim() && await send(question, answer, useAI)) setRevealed(true);
  }

  return <section className="card prep-section" id="prep-mock">
    <h2>Mock Interview</h2>
    <label>Practice mode<select value={mode} disabled={busy} onChange={event => { setMode(event.target.value as Mode); reset(); }}>
      {Object.entries(modes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    {question ? <div className="prep-mock">
      <p className="muted">Question {index % eligible.length + 1} of {eligible.length} · {question.difficulty}</p>
      <h3>{question.question}</h3>
      {!revealed ? <form onSubmit={event => void submit(event)}>
        <label>Your answer<textarea value={answer} required maxLength={5000} onChange={event => setAnswer(event.target.value)} /></label>
        <button className="primary" disabled={busy || !answer.trim()}>{useAI ? "Submit for AI feedback" : "Submit and self-review"}</button>
      </form> : <>
        {latest && <div className="prep-feedback">
          <h4>{latest.origin === "openai" ? "AI feedback" : "Self-review prompts"}</h4>
          <p>{latest.feedback.feedback}</p>
          {latest.origin === "openai" && <p className="muted">{(["correctness", "completeness", "clarity", "depth", "reasoning", "relevance"] as const)
            .map(key => `${key} ${latest.feedback[key]}/4`).join(" · ")}</p>}
          {latest.feedback.missing.length > 0 && <p>Review {latest.feedback.missing.join(" · ")}</p>}
          <p>Follow-up · {latest.feedback.follow_up}</p>
        </div>}
        <details className="prep-suggested"><summary>Suggested answer and study notes</summary>
          <Answer question={question} evidence={data.evidence} />
        </details>
      </>}
      <div className="job-actions">
        {revealed && <button className="outline" disabled={busy} onClick={() => reset(index)}>Retry question</button>}
        {eligible.length > 1 && <button className="outline" disabled={busy} onClick={() => reset(index + 1)}>Next question</button>}
      </div>
      {attempts.length > 0 && <details>
        <summary>Practice history · {attempts.length} {attempts.length === 1 ? "attempt" : "attempts"}</summary>
        <ol className="prep-history">{attempts.map((item, i) => <li key={i}>
          <p className="muted">{centralDate(item.recorded_at)} · {item.origin === "openai" ? "AI feedback" : "Self-review"}</p>
          <p>{item.answer}</p>
          {item.origin === "openai" && <p className="muted">Correctness {item.feedback.correctness}/4 ·
            Completeness {item.feedback.completeness}/4 · Reasoning {item.feedback.reasoning}/4</p>}
          {revealed && <p>{item.feedback.feedback}</p>}
        </li>)}</ol>
      </details>}
    </div> : <p className="muted">Generate interview preparation or select a mode with available questions.</p>}
  </section>;
}

export function InterviewPrepPage({ jobId }: { jobId: string }) {
  const [data, setData] = useState<Workspace>();
  const [notes, setNotes] = useState("");
  const [useAI, setUseAI] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const path = `/jobs/${encodeURIComponent(jobId)}/interview`;
  useEffect(() => {
    let active = true;
    api<Workspace>(path).then(value => {
      if (active) { setData(value); setNotes(value.notes); }
    }).catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [path]);

  async function action(route: string, method: string, body: unknown, message: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setData(await api<Workspace>(path + route, method, body));
      setNotice(message);
      return true;
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The interview workspace could not be updated.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  const generate = (section?: Section, regenerate = false) => action("/generate", "POST",
    { section: section ?? null, regenerate, use_ai: useAI }, section ? `${sections[section]} ready.` : "Interview preparation ready.");
  const all = Object.values(data?.sections ?? {}).flatMap(section => section.cards);
  const questions = all.filter(question => !data?.sections.salary?.cards.includes(question));
  const mastered = questions.filter(question => data?.progress[question.id]?.status === "mastered").length;
  const practiced = questions.filter(question => data?.progress[question.id] && data.progress[question.id].status !== "unpracticed").length;
  const flagged = questions.filter(question => data?.progress[question.id]?.flagged).length;
  const go = (key: string) => document.getElementById(`prep-${key}`)?.scrollIntoView({ block: "start" });

  return <div className="prep-workspace">
    <header className="hero page-hero">
      <a className="text-button" href="#saved">Back to Saved</a>
      <h1>Interview Prep</h1>
      {data && <p className="hero-meta">{data.title || "Saved posting"}{data.company && ` · ${data.company}`}</p>}
    </header>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {!data && !error && <p role="status">Loading interview preparation…</p>}
    {data && <>
      <section className="card prep-toolbar" aria-label="Interview preparation progress">
        <div className="job-actions">
          <button className="primary" disabled={busy} onClick={() => void generate()}>
            {busy ? "Working…" : "Generate Interview Preparation"}
          </button>
          <label className="checkbox"><input type="checkbox" checked={useAI} disabled={busy || !data.ai_available}
            onChange={event => setUseAI(event.target.checked)} /> Use OpenAI for technical coaching and mock feedback</label>
        </div>
        {!data.ai_available && <p className="muted">Local preparation is available. Configure OpenAI to enable optional coaching.</p>}
        {useAI && <p className="muted">AI coaching uses the shared budget and sends only the relevant posting and verified excerpts.
          AI mock feedback also sends the answer you submit.</p>}
        {!!questions.length && <div className="prep-progress">
          <progress value={practiced} max={questions.length} aria-label="Questions practiced" />
          <span>{practiced}/{questions.length} practiced · {mastered} mastered · {flagged} flagged</span>
        </div>}
      </section>
      <nav className="prep-navigation" aria-label="Interview preparation sections">
        {Object.entries(sections).map(([key, label]) => <button type="button" className="outline" key={key}
          onClick={() => go(key)}>{label}</button>)}
        <button type="button" className="outline" onClick={() => go("mock")}>Mock Interview</button>
        <button type="button" className="outline" onClick={() => go("notes")}>My Notes</button>
      </nav>
      {(Object.keys(sections) as Section[]).map(key => {
        const section = data.sections[key];
        return <details className="card prep-section" id={`prep-${key}`} key={key} open={key === "overview"}>
          <summary><span>{sections[key]}</span>{section && <span className="muted">
            {section.cards.length} · {section.origin === "openai" ? "AI coaching" : "Local"}</span>}</summary>
          <div className="job-actions"><button className="outline" disabled={busy} onClick={() => void generate(key, !!section)}>
            {section ? "Regenerate section" : "Generate section"}
          </button></div>
          {key === "salary" && <SalaryForm key={JSON.stringify(data.salary)} values={data.salary} busy={busy}
            save={value => void action("/salary", "PUT", value, "Salary preferences saved. Regenerate this section to use them.")} />}
          {key === "gaps" && section && <p className="muted">
            Start with the first two critical or important gaps without direct evidence. Use the learning objective to check readiness.
          </p>}
          {section?.cards.map(question => <QuestionCard key={question.id} question={question} data={data} busy={busy}
            mark={(item, value) => void action(`/questions/${item.id}`, "PUT", value, "Practice progress saved.")} />)}
        </details>;
      })}
      <MockInterview data={data} questions={questions} busy={busy} useAI={useAI}
        send={(question, answer, ai) => action("/attempts", "POST", { question_id: question.id, answer, use_ai: ai }, "Attempt saved.")} />
      <section className="card prep-section" id="prep-notes">
        <h2>My Notes</h2>
        <form onSubmit={event => { event.preventDefault(); void action("/notes", "PUT", { notes }, "Notes saved locally."); }}>
          <label>Private preparation notes<textarea value={notes} maxLength={24000} onChange={event => setNotes(event.target.value)} /></label>
          <button className="outline" disabled={busy || notes === data.notes}>Save notes</button>
        </form>
      </section>
    </>}
  </div>;
}
