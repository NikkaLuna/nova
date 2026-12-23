import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { api, centralDate, type Job } from "./jobs";

type State = "pending" | "approved" | "rejected";
type Kind = "resume" | "cover_letter";
interface Link { text: string; url: string | null }
interface ItemValue {
  text: string; segments: Link[]; links: Link[]; sections: string[]; include: boolean;
  employer: string; title: string; dates: string; location: string; client: string;
}
export interface ProfileItem {
  id: string; kind: string; value: ItemValue; status: State; version: number; sort: number;
  sources: { source: string; text?: string; detail?: string }[];
}
interface Slot { index: number; role: string; section: string; text: string }
interface Template {
  id: string; filename: string; sha256: string; confirmed: boolean; imported_at: string;
  structure: { slots: Slot[]; problems: string[]; warnings: string[] };
}
interface Line { id: string; text: string; fact_ids: string[]; lead_in: string; rationale: string; origin: string }
interface Group { item_id: string; bullets: Line[]; candidates: string[]; owner_order?: boolean }
interface PreviewLine { role: string; text: string; id?: string }
interface PageCheck {
  status: string; pages: number | null; target: number; renderer: string; checked_at: string; notes: string[];
  bottom_whitespace_pt?: number | null; remaining_body_pt?: number | null;
  first_page_whitespace_pt?: number | null;
}
interface FactView { text: string; status: State; trusted: boolean; version: number; section: string; evidence: string }
export interface DocumentView {
  id: string; job_id: string; kind: Kind; revision: number; origin: string;
  content: {
    kind: Kind; summary?: Line; skills?: string[]; groups?: Group[]; items?: string[];
    notes?: string[]; paragraphs?: Line[]; greeting?: string; closing?: string;
  };
  page_check: PageCheck | null;
  ats: { keywords: string[]; covered: string[]; supported_not_shown: string[]; not_evidenced: string[]; warnings: string[] } | null;
  approved_at: string | null; exported: boolean; issues: string[];
  facts: Record<string, FactView>; originals: Record<string, string>;
  revisions: { revision: number; origin: string; created_at: string; approved_at: string | null; exported: boolean }[];
  status: "ready" | "needs_attention" | "draft"; download_revision: number | null;
  labels: Record<string, string>; preview: PreviewLine[]; job: { title: string; company: string };
}
interface DocumentSummary {
  id: string; job_id: string; kind: Kind; revision: number; exported: number; download_revision: number | null;
  title: string; company: string;
}
interface Drafting { enabled: boolean; chosen: boolean; key: boolean; package: boolean; reason: string; model: string }
export interface Setup {
  ready: boolean; steps: { template: boolean; profile: boolean; inventory: boolean };
  missing: string[]; conflicts: { kind: string; options: { id: string; text: string; version: number; sources: string[] }[] }[];
  alternates: { id: string; kind: string; text: string; others: string[] }[];
  template: Template | null; profile: Record<string, string[]>; profile_pending: number; profile_confirmed_at: string | null;
  excluded: number; inventory: { facts: number; usable: number; trusted_at: string | null; sections: number };
  drafting: Drafting; word: boolean;
}

const kindLabels: Record<string, string> = {
  name: "Name", contact: "Contact line", summary: "Summary", skill: "Skills", position: "Positions",
  engagement: "Client engagements", project: "Projects", certification: "Certifications", education: "Education",
};
const documentLabel = (kind: Kind) => kind === "resume" ? "Résumé" : "Cover letter";
const sectioned = new Set(["position", "engagement", "project"]);
const includable = new Set(["position", "engagement", "project", "certification", "education"]);
const pageIssue = (issue: string) => issue === "Run the page check before approving." || issue.startsWith("The page check found");

/** Word-level difference between the template's text and the proposal, for highlighting. */
export function diffWords(before: string, after: string): { text: string; type: "same" | "add" | "del" }[] {
  const a = before.split(/\s+/).filter(Boolean);
  const b = after.split(/\s+/).filter(Boolean);
  const table = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--)
    table[i][j] = a[i] === b[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
  const parts: { text: string; type: "same" | "add" | "del" }[] = [];
  const push = (text: string, type: "same" | "add" | "del") => {
    const last = parts[parts.length - 1];
    if (last && last.type === type) last.text += " " + text; else parts.push({ text, type });
  };
  let i = 0, j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) { push(a[i], "same"); i++; j++; }
    else if (table[i + 1][j] >= table[i][j + 1]) { push(a[i], "del"); i++; }
    else { push(b[j], "add"); j++; }
  }
  while (i < a.length) push(a[i++], "del");
  while (j < b.length) push(b[j++], "add");
  return parts;
}

/** One-line summary of a document's checks, e.g. "2 pages verified in Word · 7 of 8 posting keywords shown". */
export function statusLine(view: Pick<DocumentView, "page_check" | "ats" | "origin">): string[] {
  const parts: string[] = [];
  const check = view.page_check;
  if (check?.status === "verified") parts.push(`${check.pages} page${check.pages === 1 ? "" : "s"} verified in Word`);
  else if (check?.status === "unverified") parts.push("Page count not verified (Word unavailable)");
  else if (check) parts.push(`${check.pages ?? "?"} pages · target ${check.target}`);
  if (view.ats && view.ats.keywords.length) parts.push(`${view.ats.covered.length} of ${view.ats.keywords.length} posting keywords shown`);
  parts.push(view.origin === "openai" ? "Tailored with OpenAI" : view.origin === "owner" ? "Includes your edits" : "Drafted locally");
  return parts;
}

function Diff({ before, after }: { before: string; after: string }) {
  if (!before) return <p>{after}</p>;
  return <p className="diff">{diffWords(before, after).map((part, index) => part.type === "same"
    ? <span key={index}>{part.text} </span>
    : part.type === "add" ? <ins key={index}>{part.text} </ins> : <del key={index}>{part.text} </del>)}</p>;
}

async function fileBase64(file: File) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let index = 0; index < bytes.length; index += 0x8000) binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000));
  return btoa(binary);
}

function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  async function run(action: () => Promise<string | void>) {
    setBusy(true); setError(""); setNotice("");
    try { const message = await action(); if (message) setNotice(message); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Nova could not complete this action."); }
    finally { setBusy(false); }
  }
  const messages = <>{error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}</>;
  return { busy, run, messages, error };
}

async function importTemplate(file: File) {
  return api<{ template: Template; profile: { added: number } }>("/templates", "POST",
    { filename: file.name, content_base64: await fileBase64(file) });
}

// Settings: template management --------------------------------------------------------------------

function TemplatePanel() {
  const [templates, setTemplates] = useState<Template[]>();
  const { busy, run, messages } = useAction();
  const load = () => api<Template[]>("/templates").then(setTemplates);
  useEffect(() => { void run(load); }, []);
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("template_file");
    await run(async () => {
      if (!(file instanceof File) || !file.size) throw new Error("Choose your résumé template (.docx).");
      const result = await importTemplate(file);
      await load();
      return `Template stored as a private copy. ${result.profile.added} new profile details were found.`;
    });
  }
  return <div className="advanced-body">
    <p className="muted">Nova keeps a byte-identical private copy and never edits your original.</p>
    {messages}
    <form className="detail-actions" onSubmit={event => void upload(event)}>
      <label>Template (.docx)<input type="file" name="template_file" accept=".docx" required /></label>
      <button className="outline" disabled={busy}>Import template</button>
    </form>
    {templates?.map(template => <article key={template.id} className="template-entry">
      <h4>{template.filename} {template.confirmed && <span className="badge">In use</span>}</h4>
      <p className="muted">Imported {centralDate(template.imported_at)} · SHA-256 {template.sha256.slice(0, 12)}…</p>
      {template.structure.problems.map(problem => <p key={problem} className="error">{problem}</p>)}
      {template.structure.warnings.map(warning => <p key={warning} className="muted">ATS note · {warning}</p>)}
      <details><summary>Detected structure ({template.structure.slots.length} paragraphs)</summary>
        <table className="slot-table"><thead><tr><th>#</th><th>Role</th><th>Text</th></tr></thead><tbody>
          {template.structure.slots.filter(slot => slot.role !== "spacer").map(slot =>
            <tr key={slot.index}><td>{slot.index}</td><td className="capitalize">{slot.role}</td><td>{slot.text.slice(0, 110)}</td></tr>)}
        </tbody></table>
      </details>
      {!template.confirmed && !template.structure.problems.length && <button className="outline" disabled={busy}
        onClick={() => void run(async () => { await api(`/templates/${template.id}/confirm`, "PUT"); await load(); return "This template is now in use."; })}>
        Use this template</button>}
    </article>)}
  </div>;
}

// Settings: profile editing --------------------------------------------------------------------------

function ProfileEntry({ item, sections, busy, act }: {
  item: ProfileItem; sections: string[]; busy: boolean; act: (action: () => Promise<unknown>, message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const save = (value: ItemValue) => act(() => api(`/profile/${item.id}`, "PUT", { value, version: item.version }), "Saved.");
  const alternatives = item.sources.filter(source => source.text && source.text !== item.value.text || source.detail);
  return <article className="profile-item">
    <div className="job-heading"><p>{item.value.text}</p>
      {item.status !== "approved" && <span className="badge capitalize">{item.status === "pending" ? "new" : "removed"}</span>}</div>
    <p className="muted">From {[...new Set(item.sources.map(source => source.source))].join(", ")}
      {includable.has(item.kind) && <> · {item.value.include ? "Included" : "Not included"}</>}</p>
    {alternatives.length > 0 && <ul className="alternatives">{alternatives.map((source, index) =>
      <li key={index}>{source.source} says: {source.text}{source.detail && <em> · {source.detail}</em>}</li>)}</ul>}
    {sectioned.has(item.kind) && <p className="muted">Bullets come from: {item.value.sections.join("; ") || "no inventory section mapped"}</p>}
    {editing ? <form className="inventory-form" onSubmit={event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      save({ ...item.value, text: String(form.get("text") ?? "").trim(), include: includable.has(item.kind) ? form.has("include") : item.value.include,
        sections: sectioned.has(item.kind) ? form.getAll("sections").map(String) : item.value.sections });
      setEditing(false);
    }}>
      <label>Text<textarea name="text" defaultValue={item.value.text} required maxLength={2000} /></label>
      {includable.has(item.kind) && <label className="checkbox"><input type="checkbox" name="include" defaultChecked={item.value.include} /> Include in résumés</label>}
      {sectioned.has(item.kind) && <fieldset><legend>Inventory sections that supply bullets</legend>
        {sections.map(section => <label key={section} className="checkbox"><input type="checkbox" name="sections" value={section}
          defaultChecked={item.value.sections.includes(section)} /> {section}</label>)}</fieldset>}
      <div className="detail-actions"><button className="primary" disabled={busy}>Save</button>
        <button type="button" className="outline" onClick={() => setEditing(false)}>Cancel</button></div>
    </form> : <div className="detail-actions">
      <button className="text-button" disabled={busy} onClick={() => setEditing(true)}>Edit</button>
      {item.status !== "rejected"
        ? <button className="text-button" disabled={busy} onClick={() => act(() => api(`/profile/${item.id}/review`, "PUT", { status: "rejected", version: item.version }), "Removed from your profile.")}>Remove</button>
        : <button className="text-button" disabled={busy} onClick={() => act(() => api(`/profile/${item.id}/review`, "PUT", { status: "approved", version: item.version }), "Restored.")}>Restore</button>}
    </div>}
  </article>;
}

function ProfilePanel({ changed }: { changed?: () => void }) {
  const [data, setData] = useState<{ items: ProfileItem[]; sections: string[] }>();
  const { busy, run, messages } = useAction();
  const load = () => api<{ items: ProfileItem[]; sections: string[] }>("/profile").then(setData);
  useEffect(() => { void run(load); }, []);
  const act = (action: () => Promise<unknown>, message: string) => void run(async () => { await action(); await load(); changed?.(); return message; });
  async function importFile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const files = new FormData(event.currentTarget).getAll("profile_file").filter((file): file is File => file instanceof File && file.size > 0);
    await run(async () => {
      if (!files.length) throw new Error("Choose an inventory Markdown, profile JSON or credential JSON file.");
      let added = 0, merged = 0;
      for (const file of files) {
        const result = await api<{ added: number; updated: number }>("/profile/import", "POST", { filename: file.name, text: await file.text() });
        added += result.added; merged += result.updated;
      }
      await load(); changed?.();
      return `${added} new details and ${merged} matched to existing ones.`;
    });
  }
  const groups = Object.keys(kindLabels).map(kind => [kind, data?.items.filter(item => item.kind === kind) ?? []] as const);
  return <div className="advanced-body">
    {messages}
    <form className="detail-actions" onSubmit={event => void importFile(event)}>
      <label>Add from files<input type="file" name="profile_file" multiple accept=".md,.markdown,.json" /></label>
      <button className="outline" disabled={busy}>Import</button>
    </form>
    {groups.map(([kind, items]) => items.length > 0 && <section key={kind} className="profile-group">
      <h4>{kindLabels[kind]}</h4>
      {kind === "skill" ? <div className="skill-chips">{items.map(item => <span key={item.id} className={`chip ${item.status}`}>
        {item.value.text}
        <button className="text-button" aria-label={item.status === "rejected" ? `Restore ${item.value.text}` : `Remove ${item.value.text}`} disabled={busy}
          onClick={() => act(() => api(`/profile/${item.id}/review`, "PUT", { status: item.status === "rejected" ? "approved" : "rejected", version: item.version }),
            item.status === "rejected" ? "Skill restored." : "Skill removed.")}>{item.status === "rejected" ? "↺" : "✕"}</button>
      </span>)}</div> : items.map(item => <ProfileEntry key={item.id + item.version} item={item} sections={data?.sections ?? []} busy={busy} act={act} />)}
    </section>)}
    {data && !data.items.length && <p>No profile yet. Import your résumé template first.</p>}
  </div>;
}

// One-time setup ------------------------------------------------------------------------------------

function ProfileSummary({ setup }: { setup: Setup }) {
  const p = setup.profile;
  const experience = [...(p.position ?? []), ...(p.engagement ?? [])];
  return <dl className="facts profile-summary">
    <div><dt>Name</dt><dd>{p.name?.[0] ?? "Missing"}</dd></div>
    <div><dt>Contact</dt><dd>{p.contact?.[0] ?? "Missing"}</dd></div>
    <div><dt>Experience</dt><dd>{experience.length ? experience.map(entry => <span key={entry} className="block">{entry}</span>) : "Missing"}</dd></div>
    <div><dt>Skills</dt><dd>{p.skill?.length ?? 0}</dd></div>
    <div><dt>Projects</dt><dd>{p.project?.length ?? 0}</dd></div>
    <div><dt>Credentials and education</dt><dd>{(p.certification?.length ?? 0) + (p.education?.length ?? 0)}</dd></div>
  </dl>;
}

function SetupPanel({ setup, reload, onReady, kind }: { setup: Setup; reload: () => Promise<void>; onReady: () => void; kind?: Kind }) {
  const [trust, setTrust] = useState(true);
  const { busy, run, messages } = useAction();
  const template = setup.template;
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) await run(async () => { await importTemplate(file); await reload(); });
  }
  const needsTrust = !setup.inventory.trusted_at && setup.inventory.facts > setup.inventory.usable;
  const blocked = !template || template.structure.problems.length > 0 || setup.missing.length > 0 || setup.conflicts.length > 0
    || (needsTrust && !trust && setup.inventory.usable === 0);
  const confirm = () => void run(async () => {
    await api("/documents/setup", "POST", { template_id: template && !template.confirmed ? template.id : null,
      profile: true, inventory: needsTrust && trust });
    await reload();
    onReady();
  });
  return <section className="card settings setup-panel">
    <h2>One-time setup</h2>
    <p className="muted">Nova already found your details. Check them once and every later {kind ? documentLabel(kind).toLowerCase() : "document"} takes one click.</p>
    {messages}
    <ol className="setup-steps">
      <li><h3>Your Word template</h3>
        {template ? <><p>{template.filename} · {template.structure.slots.filter(slot => ["position", "engagement"].includes(slot.role)).length} roles
          and {template.structure.slots.filter(slot => slot.role === "bullet").length} bullets detected{template.confirmed && " · in use"}</p>
          {template.structure.problems.map(problem => <p key={problem} className="error">{problem}</p>)}</>
          : <p>Choose the Word résumé every tailored version should match. Nova keeps a private copy and never changes your file.</p>}
        {(!template || template.structure.problems.length > 0) &&
          <label>Résumé template (.docx)<input type="file" accept=".docx" onChange={event => void upload(event)} disabled={busy} /></label>}
      </li>
      <li><h3>Your profile</h3>
        <ProfileSummary setup={setup} />
        {setup.profile_pending > 0 && setup.profile_confirmed_at && <p>{setup.profile_pending} new detail{setup.profile_pending > 1 ? "s were" : " was"} found since you last confirmed.</p>}
        {setup.missing.map(item => <p key={item} className="error">{item}</p>)}
        {setup.conflicts.map(conflict => <div key={conflict.kind} className="warning">
          <p>Nova found more than one {kindLabels[conflict.kind].toLowerCase()}. Which is correct?</p>
          {conflict.options.map(option => <button key={option.id} className="outline" disabled={busy} onClick={() => void run(async () => {
            for (const other of conflict.options.filter(entry => entry.id !== option.id))
              await api(`/profile/${other.id}/review`, "PUT", { status: "rejected", version: other.version });
            await reload();
          })}>{option.text}</button>)}
        </div>)}
        {setup.alternates.length > 0 && <details><summary>Other sources word {setup.alternates.length} detail{setup.alternates.length > 1 ? "s" : ""} differently</summary>
          <ul className="alternatives">{setup.alternates.map(entry => <li key={entry.id}>Nova uses “{entry.text}”. Also found: {entry.others.map(text => `“${text}”`).join(", ")}</li>)}</ul>
        </details>}
        <details><summary>Review or edit profile details</summary><ProfilePanel changed={() => void reload()} /></details>
      </li>
      <li><h3>Your master inventory</h3>
        {setup.inventory.facts === 0 ? <p className="error">Import your master inventory in <a href="#experience">Professional Experience</a> first.</p>
          : setup.inventory.trusted_at ? <p>Trusted since {centralDate(setup.inventory.trusted_at)} · {setup.inventory.usable} entries available.</p>
          : <label className="checkbox"><input type="checkbox" checked={trust} onChange={event => setTrust(event.target.checked)} />
            Use my master inventory ({setup.inventory.facts} entries in {setup.inventory.sections} sections) as a trusted source,
            without approving each entry. Rejected and withheld entries are never used.</label>}
      </li>
    </ol>
    <button className="primary" disabled={busy || blocked} onClick={confirm}>
      {kind ? `Confirm and generate ${documentLabel(kind).toLowerCase()}` : "Confirm"}</button>
  </section>;
}

// Document screen -----------------------------------------------------------------------------------

/** Move one bullet within its section. Marks the section as arranged by the owner, so page fitting keeps it as is. */
export function moveBullet(content: DocumentView["content"], groupIndex: number, lineIndex: number, step: -1 | 1) {
  const group = content.groups![groupIndex];
  const target = lineIndex + step;
  if (target < 0 || target >= group.bullets.length) return;
  const [line] = group.bullets.splice(lineIndex, 1);
  group.bullets.splice(target, 0, line);
  group.owner_order = true;
}

/** The saved preview with each section's bullets replaced by the editor's current bullets, in their current order. */
export function livePreview(view: Pick<DocumentView, "content" | "preview">, draft: DocumentView["content"]): PreviewLine[] {
  const owner = new Map<string, number>();
  view.content.groups?.forEach((group, index) => group.bullets.forEach(line => owner.set(line.id, index)));
  const groupAt = (line: PreviewLine) => line.id === undefined ? undefined : owner.get(line.id);
  const last = new Map<number, number>();
  view.preview.forEach((line, position) => { const group = groupAt(line); if (group !== undefined) last.set(group, position); });
  const seen = new Map<number, number>();
  const shown = (line: Line) => [line.lead_in, line.text].filter(Boolean).join(" ").replace(/\s+/g, " ").trim();
  return view.preview.flatMap((line, position) => {
    const group = groupAt(line);
    if (group === undefined) return [line];
    const bullets = draft.groups?.[group]?.bullets ?? [];
    const slot = seen.get(group) ?? 0;
    seen.set(group, slot + 1);
    const here = [...bullets.slice(slot, slot + 1), ...(last.get(group) === position ? bullets.slice(slot + 1) : [])];
    return here.map(entry => ({ role: "bullet", text: shown(entry), id: entry.id }));
  });
}

function Preview({ view, lines = view.preview }: { view: DocumentView; lines?: PreviewLine[] }) {
  return <article className={`document-preview ${view.kind}`} aria-label={`${documentLabel(view.kind)} preview`}>
    {lines.map((line, index) => line.role === "heading" ? <h4 key={index}>{line.text}</h4>
      : <p key={index} className={`preview-${line.role}`}>{line.text}</p>)}
  </article>;
}

function Evidence({ view }: { view: DocumentView }) {
  const lines: { label: string; line: Line }[] = [];
  if (view.content.summary) lines.push({ label: "Summary", line: view.content.summary });
  view.content.groups?.forEach(group => group.bullets.forEach(line => lines.push({ label: view.labels[group.item_id] ?? "", line })));
  view.content.paragraphs?.forEach(line => lines.push({ label: "Paragraph", line }));
  const state = (fact?: FactView) => !fact ? "unavailable" : fact.status === "approved" ? "approved" : fact.trusted ? "trusted inventory" : fact.status;
  return <ul className="evidence-list">{lines.map(({ label, line }) => <li key={line.id}>
    <p>{line.text}</p>
    <p className="muted">{label} · {line.origin}{line.rationale && ` · ${line.rationale}`}</p>
    {line.fact_ids.map(id => <p key={id} className="muted">Fact {id} · {view.facts[id]?.section} ({state(view.facts[id])}) · “{view.facts[id]?.text}”</p>)}
  </li>)}</ul>;
}

function Editor({ view, save, cancel, busy }: { view: DocumentView; save: (content: DocumentView["content"]) => void; cancel: () => void; busy: boolean }) {
  const [draft, setDraft] = useState(() => structuredClone(view.content));
  const update = (change: (content: DocumentView["content"]) => void) => setDraft(previous => {
    const next = structuredClone(previous); change(next); return next;
  });
  const area = (line: Line, label: string, onChange: (text: string) => void, onRemove?: () => void,
                move?: { up?: () => void; down?: () => void }) => <div className="line-editor" key={line.id}>
    <textarea aria-label={label} value={line.text} maxLength={1200} onChange={event => onChange(event.target.value)} />
    <div className="line-actions">
      {move && <>
        <button className="text-button" aria-label={`Move ${label} up`} title="Move up" disabled={!move.up} onClick={move.up}>↑ Up</button>
        <button className="text-button" aria-label={`Move ${label} down`} title="Move down" disabled={!move.down} onClick={move.down}>↓ Down</button>
      </>}
      {onRemove && <button className="text-button" onClick={onRemove}>Remove</button>}
    </div>
  </div>;
  return <section className="document-editor">
    <p className="muted">Edit the wording freely. When you save, Nova checks every change against your inventory and refits the pages.</p>
    {draft.kind === "resume" && draft.summary && <section><h3>Summary</h3>
      {view.originals.summary && view.originals.summary !== draft.summary.text && <details><summary>Compare with your template</summary>
        <Diff before={view.originals.summary} after={draft.summary.text} /></details>}
      {area(draft.summary, "Summary", text => update(content => { content.summary!.text = text; content.summary!.origin = "owner"; }))}
    </section>}
    {draft.kind === "resume" && <section><h3>Technical skills</h3>
      <div className="skill-chips">{draft.skills!.map(skill => <span key={skill} className="chip">{skill}
        <button className="text-button" aria-label={`Remove ${skill}`} onClick={() => update(content => { content.skills = content.skills!.filter(entry => entry !== skill); })}>✕</button></span>)}</div>
    </section>}
    {draft.groups?.map((group, groupIndex) => <section key={group.item_id}>
      <h3>{view.labels[group.item_id] ?? "Section"}</h3>
      {group.bullets.map((line, lineIndex) => area(line, `Bullet ${lineIndex + 1} for ${view.labels[group.item_id] ?? "section"}`,
        text => update(content => { const target = content.groups![groupIndex].bullets[lineIndex]; target.text = text; target.origin = "owner"; }),
        () => update(content => { const removed = content.groups![groupIndex].bullets.splice(lineIndex, 1)[0]; content.groups![groupIndex].candidates.unshift(...removed.fact_ids.slice(0, 1)); }),
        { up: lineIndex > 0 ? () => update(content => moveBullet(content, groupIndex, lineIndex, -1)) : undefined,
          down: lineIndex < group.bullets.length - 1 ? () => update(content => moveBullet(content, groupIndex, lineIndex, 1)) : undefined }))}
      {group.candidates.some(id => view.facts[id]) && <details><summary>Add another accomplishment</summary>
        <ul className="candidates">{group.candidates.filter(id => view.facts[id]).slice(0, 25).map(id => <li key={id}>
          {view.facts[id].text}
          <button className="text-button" onClick={() => update(content => {
            const target = content.groups![groupIndex];
            target.candidates = target.candidates.filter(entry => entry !== id);
            target.bullets.push({ id: crypto.randomUUID().slice(0, 10), text: view.facts[id].text, fact_ids: [id], lead_in: "", rationale: "Added by owner", origin: "owner" });
          })}>Add</button></li>)}</ul></details>}
    </section>)}
    {draft.kind === "cover_letter" && draft.paragraphs!.map((line, index) => area(line, `Paragraph ${index + 1}`,
      text => update(content => { content.paragraphs![index].text = text; content.paragraphs![index].origin = "owner"; }),
      () => update(content => { content.paragraphs!.splice(index, 1); })))}
    <div className="detail-actions">
      <button className="primary" disabled={busy || JSON.stringify(draft) === JSON.stringify(view.content)} onClick={() => save(draft)}>Save and finish</button>
      <button className="outline" disabled={busy} onClick={cancel}>Cancel</button>
    </div>
    {draft.kind === "resume" && <section><h3>Preview</h3><Preview view={view} lines={livePreview(view, draft)} /></section>}
  </section>;
}

function DocumentScreen({ jobId, kind }: { jobId: string; kind: Kind }) {
  const [setup, setSetup] = useState<Setup>();
  const [view, setView] = useState<DocumentView>();
  const [phase, setPhase] = useState<"loading" | "setup" | "working" | "view" | "edit">("loading");
  const { busy, run, messages, error } = useAction();
  const label = documentLabel(kind);
  const reload = async () => setSetup(await api<Setup>("/documents/setup"));
  const produce = async (path: string) => {
    setPhase("working");
    try { setView(await api<DocumentView>(path, "POST")); } finally { setPhase("view"); }
  };
  useEffect(() => { void run(async () => {
    const [state, existing] = await Promise.all([api<Setup>("/documents/setup"),
      api<DocumentSummary[]>(`/documents?job_id=${encodeURIComponent(jobId)}`)]);
    setSetup(state);
    const match = existing.find(entry => entry.kind === kind);
    if (match) {
      const found = await api<DocumentView>(`/documents/${match.id}`);
      // A saved document without a Word file (for example from the earlier step-by-step flow) is finished now.
      if (found.status === "draft") await produce(`/documents/${match.id}/finish`);
      else { setView(found); setPhase("view"); }
    }
    else if (state.ready) await produce(`/jobs/${jobId}/documents/${kind}/generate`);
    else setPhase("setup");
  }); }, [jobId, kind]);

  if (phase === "setup" && setup) return <>{messages}
    <SetupPanel setup={setup} reload={reload} kind={kind} onReady={() => void run(() => produce(`/jobs/${jobId}/documents/${kind}/generate`))} /></>;
  if (!view) return <section className="card settings">{messages}
    {phase === "working" ? <p role="status" className="working">Writing your {label.toLowerCase()} from your inventory, then checking every claim,
      the posting keywords and the page count in Word. This usually takes under a minute.</p>
      : !error && <p role="status">Loading…</p>}
    {error && phase === "view" && <button className="primary" disabled={busy} onClick={() => void run(() => produce(`/jobs/${jobId}/documents/${kind}/generate`))}>Try again</button>}
  </section>;

  const clarifications = view.issues.filter(issue => !pageIssue(issue));
  const pageNotes = view.page_check && view.page_check.status !== "verified" ? view.page_check.notes : [];
  const download = view.download_revision !== null;
  return <section className="card settings document-screen">
    <div className="job-heading">
      <div><h2>{label} · {view.job.title}</h2><p className="muted">{view.job.company}</p></div>
      <span className={`badge ${view.status}`}>{view.status === "ready" ? "Ready" : view.status === "needs_attention" ? "Needs your input" : "Draft"}</span>
    </div>
    {messages}
    {phase === "working" && <p role="status" className="working">Regenerating and rechecking…</p>}
    {phase === "view" && <div className="detail-actions">
      {download && <a className="primary" href={`/api/documents/${view.id}/download`}>Download DOCX</a>}
      <button className="outline" disabled={busy} onClick={() => setPhase("edit")}>Edit</button>
      <button className="outline" disabled={busy} onClick={() => void run(async () => {
        await produce(`/documents/${view.id}/regenerate`); return `A new ${label.toLowerCase()} is ready.`;
      })}>Regenerate</button>
    </div>}
    <p className="status-line">{statusLine(view).join(" · ")}</p>
    {clarifications.length > 0 && <div className="clarify" role="alert">
      <h3>Nova needs your input before finishing this version</h3>
      <ul>{clarifications.map(issue => <li key={issue}>{issue}</li>)}</ul>
      <p className="muted">{download ? `Revision ${view.download_revision} is still available to download. ` : ""}Choose Edit to adjust the wording,
        or Regenerate to start again from your inventory.</p>
      <button className="outline" disabled={busy} onClick={() => void run(async () => { await produce(`/documents/${view.id}/finish`); })}>Try again</button>
    </div>}
    {pageNotes.map(note => <p key={note} className="warning">{note}</p>)}
    {phase === "edit" ? <Editor view={view} busy={busy} cancel={() => setPhase("view")} save={content => void run(async () => {
      const next = await api<DocumentView>(`/documents/${view.id}/edit`, "PUT", { revision: view.revision, content });
      setView(next); setPhase("view");
      return next.status === "ready" ? "Saved. Nova rechecked it and updated the Word file." : undefined;
    })} /> : <Preview view={view} />}
    <details className="advanced"><summary>Evidence and checks</summary>
      {view.content.notes?.map(note => <p key={note} className="muted">{note}</p>)}
      {view.page_check && <><h4>Page check</h4>
        <p>{view.page_check.status}{view.page_check.renderer && ` · ${view.page_check.renderer}`} · {centralDate(view.page_check.checked_at)}</p>
        {view.kind === "resume" && view.page_check.bottom_whitespace_pt != null &&
          <p>Bottom whitespace including the margin
            {view.page_check.first_page_whitespace_pt != null && ` · Page 1 ${(view.page_check.first_page_whitespace_pt / 72).toFixed(2)}″`}
            {` · Last page ${(view.page_check.bottom_whitespace_pt / 72).toFixed(2)}″`}</p>}
        {view.page_check.notes.map(note => <p key={note} className="muted">{note}</p>)}</>}
      {view.ats && <><h4>ATS keywords</h4>
        <p>Shown · {view.ats.covered.join(", ") || "none"}</p>
        <p>Supported by your inventory but not shown · {view.ats.supported_not_shown.join(", ") || "none"}</p>
        <p>Not in your inventory, so never added · {view.ats.not_evidenced.join(", ") || "none"}</p>
        {view.ats.warnings.map(warning => <p key={warning} className="muted">{warning}</p>)}</>}
      <h4>Where each line comes from</h4>
      <Evidence view={view} />
      <h4>Versions</h4>
      <ol className="history">{view.revisions.map(entry => <li key={entry.revision}>
        Revision {entry.revision} · {entry.origin} · {centralDate(entry.created_at)}{entry.exported && " · Word file saved"}</li>)}</ol>
    </details>
    <p><a href="#documents">All documents</a></p>
  </section>;
}

// Pages ---------------------------------------------------------------------------------------------

export function DocumentsPage({ jobs, request }: { jobs: Job[]; request?: { jobId: string; kind: Kind } }) {
  const [list, setList] = useState<DocumentSummary[]>();
  const { run, messages } = useAction();
  useEffect(() => { if (!request) void run(async () => setList(await api<DocumentSummary[]>("/documents"))); }, []);
  if (request) return <>
    <header className="hero page-hero"><h1>Documents</h1></header>
    <DocumentScreen jobId={request.jobId} kind={request.kind} />
  </>;
  const saved = jobs.filter(job => !job.synthetic && job.state === "saved" && (job.screening.status !== "exclude" || job.restored));
  const open = (jobId: string, kind: Kind) => { location.hash = `documents/${encodeURIComponent(jobId)}/${kind}`; };
  return <>
    <header className="hero page-hero"><h1>Documents</h1>
      <p className="hero-meta">Résumés and cover letters written from your own inventory, in your Word template.</p></header>
    {messages}
    <section className="card settings"><h2>Your documents</h2>
      {list && !list.length && <p>Nothing yet. Open a saved job and choose Generate résumé.</p>}
      <ul className="document-list">{list?.map(entry => <li key={entry.id}>
        <button className="text-button" onClick={() => open(entry.job_id, entry.kind)}>{entry.title} · {entry.company}</button>
        <span className="detail-actions"><span className="muted">{documentLabel(entry.kind)}</span>
          {entry.download_revision !== null
            ? <a className="outline" href={`/api/documents/${entry.id}/download`} aria-label={`Download ${documentLabel(entry.kind)} DOCX`}>Download DOCX</a>
            : <button className="outline" onClick={() => open(entry.job_id, entry.kind)}>Finish and download</button>}</span>
      </li>)}</ul>
    </section>
    {saved.length > 0 && <section className="card settings"><h2>Saved jobs</h2>
      <ul className="document-list">{saved.map(job => <li key={job.id}><span>{job.title || "Untitled"} · {job.company || "Company unknown"}</span>
        <span className="detail-actions"><button className="outline" onClick={() => open(job.id, "resume")}>Generate résumé</button>
          <button className="outline" onClick={() => open(job.id, "cover_letter")}>Generate cover letter</button></span></li>)}</ul>
    </section>}
  </>;
}

/** Settings → Résumés and cover letters: OpenAI tailoring, inventory trust, and the profile and template details. */
export function ResumeSettings() {
  const [setup, setSetup] = useState<Setup>();
  const { busy, run, messages } = useAction();
  const reload = async () => setSetup(await api<Setup>("/documents/setup"));
  useEffect(() => { void run(reload); }, []);
  const change = (body: { openai?: boolean; trust_inventory?: boolean }, message: string) =>
    void run(async () => { setSetup(await api<Setup>("/documents/settings", "PUT", body)); return message; });
  if (!setup) return <section className="card settings"><h2>Résumés and cover letters</h2>{messages}</section>;
  return <section className="card settings resume-settings">
    <h2>Résumés and cover letters</h2>
    {messages}
    <label className="checkbox"><input type="checkbox" checked={setup.drafting.chosen} disabled={busy}
      onChange={event => change({ openai: event.target.checked }, event.target.checked ? "OpenAI tailoring is on." : "OpenAI tailoring is off.")} />
      Use OpenAI to tailor wording and choose the strongest accomplishments</label>
    <p className="muted">{setup.drafting.reason} Nova sends only the job posting and the inventory entries being considered, never your name,
      contact details or full résumé. Every line is checked against your inventory, and Nova drafts locally if OpenAI is unavailable.</p>
    <label className="checkbox"><input type="checkbox" checked={Boolean(setup.inventory.trusted_at)} disabled={busy || setup.inventory.facts === 0}
      onChange={event => change({ trust_inventory: event.target.checked }, event.target.checked
        ? "Your master inventory is trusted." : "Trust removed. Only individually approved entries will be used.")} />
      Trust my master inventory ({setup.inventory.facts} entries) without approving each entry</label>
    <dl className="facts">
      <div><dt>Template</dt><dd>{setup.template?.confirmed ? setup.template.filename : "Not set up"}</dd></div>
      <div><dt>Profile</dt><dd>{setup.steps.profile ? "Confirmed" : "Needs one confirmation"}</dd></div>
      <div><dt>Word page check</dt><dd>{setup.word ? "Available" : "Unavailable"}</dd></div>
    </dl>
    {!setup.ready && <details className="advanced" open><summary>Finish setup</summary>
      <SetupPanel setup={setup} reload={reload} onReady={() => undefined} /></details>}
    <details className="advanced"><summary>Edit résumé profile</summary><ProfilePanel changed={() => void reload()} /></details>
    <details className="advanced"><summary>Manage template</summary><TemplatePanel /></details>
  </section>;
}
