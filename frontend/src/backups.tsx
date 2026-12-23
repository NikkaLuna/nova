import { useEffect, useState } from "react";
import { api, centralDate } from "./jobs";

export interface Backup {
  name: string;
  created_at: string;
  reason: string;
  schema_version: number;
  bytes: number;
  record_counts: Record<string, number>;
  problem: string | null;
}

export function backupReason(reason: string) {
  if (reason === "manual") return "Manual backup";
  if (reason === "pre-restore") return "Before a restore";
  if (reason === "scheduled") return "Scheduled daily backup";
  const upgrade = /^pre-migration-v(\d+)$/.exec(reason);
  if (upgrade) return `Before upgrading from version ${upgrade[1]}`;
  return reason.replaceAll("-", " ");
}

export interface OneDriveState {
  settings: { enabled: boolean; account: string; folder: string };
  account: string; app_registration: boolean; destination: string; copies: number; pending: number;
  authentication: { status: "cached" | "disconnected" | "signing_in"; error: string | null; dependencies: boolean };
  status: {
    last_success_at?: string; last_backup?: string | null; error?: string | null; synced?: boolean; failed_at?: string;
    checked_at?: string; folder_url?: string | null; storage?: { remaining: number; total: number | null; used: number | null };
  };
}

/** One plain sentence about the OneDrive copy, from recorded status only. */
export function oneDriveSummary(state: OneDriveState): string {
  if (!state.settings.enabled) return "Off. Backups stay only on this computer.";
  if (state.status.error) return `Last attempt failed: ${state.status.error}`;
  if (!state.status.last_success_at) return "On. No copy has reached OneDrive yet.";
  const waiting = state.pending ? ` ${state.pending} backup${state.pending === 1 ? "" : "s"} waiting to copy.` : "";
  return `Verified on OneDrive · ${state.copies} cop${state.copies === 1 ? "y" : "ies"}.${waiting}`;
}

function OneDrive() {
  const [state, setState] = useState<OneDriveState>();
  const [draft, setDraft] = useState<OneDriveState["settings"]>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const show = (value: OneDriveState) => { setState(value); setDraft(value.settings); };
  useEffect(() => { api<OneDriveState>("/backups/onedrive").then(show).catch(() => setError("OneDrive copy status is unavailable.")); }, []);
  useEffect(() => {
    if (state?.authentication.status !== "signing_in") return;
    const timer = window.setInterval(() => { void api<OneDriveState>("/backups/onedrive").then(setState).catch(() => undefined); }, 2000);
    return () => window.clearInterval(timer);
  }, [state?.authentication.status]);
  async function act(work: () => Promise<string>) {
    setBusy(true); setError(""); setNotice("");
    try { setNotice(await work()); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "The OneDrive request did not complete."); }
    finally { setBusy(false); }
  }
  if (!state || !draft) return error ? <p className="error" role="alert">{error}</p> : null;
  const auth = state.authentication.status;
  const storage = state.status.storage;
  return <fieldset className="onedrive-copy">
    <legend>Second copy in the Nova OneDrive</legend>
    <p className="muted">After each verified scheduled backup, Nova uploads a copy to the Nova account's OneDrive app folder and
      checks the copy stored on OneDrive. It uses only that folder, never your personal OneDrive, and keeps 30 daily,
      4 weekly and 12 monthly copies. Your live database and sign-in tokens are never uploaded.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    <dl className="facts">
      <div><dt>Status</dt><dd>{oneDriveSummary(state)}</dd></div>
      <div><dt>Destination</dt><dd>{state.status.folder_url
        ? <a href={state.status.folder_url} target="_blank" rel="noreferrer">{state.destination}</a> : state.destination}</dd></div>
      <div><dt>Last successful copy</dt><dd>{state.status.last_success_at
        ? `${centralDate(state.status.last_success_at)}${state.status.last_backup ? ` · ${state.status.last_backup}` : ""}` : "None yet"}</dd></div>
      {storage && <div><dt>OneDrive storage free</dt><dd>{Math.round(storage.remaining / 1_000_000).toLocaleString()} MB</dd></div>}
      <div><dt>Connection</dt><dd>{auth === "cached" ? "Connected" : auth === "signing_in" ? "Waiting for Microsoft sign-in" : "Not connected"}
        {state.authentication.error && ` · ${state.authentication.error}`}</dd></div>
    </dl>
    <div className="detail-actions">
      {auth === "cached"
        ? <button className="outline" disabled={busy} onClick={() => void act(async () => { show(await api<OneDriveState>("/backups/onedrive/disconnect", "POST")); return "OneDrive disconnected."; })}>Disconnect OneDrive</button>
        : <button className="outline" disabled={busy || auth === "signing_in" || !state.app_registration}
          onClick={() => void act(async () => { show(await api<OneDriveState>("/backups/onedrive/connect", "POST")); return `Sign in as ${state.account} in the Microsoft window.`; })}>Connect OneDrive</button>}
      {state.settings.enabled && auth === "cached" && <button className="outline" disabled={busy}
        onClick={() => void act(async () => {
          const result = await api<{ status: string; error?: string; copied: string[]; overview: OneDriveState }>("/backups/onedrive/sync", "POST");
          show(result.overview);
          if (result.status !== "complete") throw new Error(result.error ?? "The OneDrive copy did not complete.");
          return result.copied.length ? `Copied and verified on OneDrive · ${result.copied.join(", ")}` : "OneDrive is up to date.";
        })}>Copy to OneDrive now</button>}
    </div>
    {!state.app_registration && <p className="muted">Set up the Nova Microsoft account under Outlook job alerts first. OneDrive uses the same app registration.</p>}
    <form onSubmit={event => { event.preventDefault(); void act(async () => {
      show(await api<OneDriveState>("/backups/onedrive/settings", "PUT", draft));
      return draft.enabled ? "Saved. Nova checked the OneDrive storage and will copy each verified backup." : "Saved. OneDrive copies are off.";
    }); }}>
      <label className="checkbox"><input type="checkbox" checked={draft.enabled} disabled={busy}
        onChange={event => setDraft({ ...draft, enabled: event.target.checked })} /> Copy each verified scheduled backup to OneDrive</label>
      <label>Nova Microsoft account<input type="email" value={draft.account} placeholder={state.account || "nova.career.alerts@outlook.com"}
        onChange={event => setDraft({ ...draft, account: event.target.value })} /></label>
      <label>Folder in Nova's OneDrive app folder<input value={draft.folder} maxLength={80} required
        onChange={event => setDraft({ ...draft, folder: event.target.value })} /></label>
      <button className="primary" disabled={busy}>Save OneDrive copy settings</button>
    </form>
  </fieldset>;
}

export function Backups() {
  const [backups, setBackups] = useState<Backup[]>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = async () => setBackups(await api<Backup[]>("/backups"));

  useEffect(() => { load().catch(() => setError("Backups are temporarily unavailable.")); }, []);

  async function act(work: () => Promise<string>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setNotice(await work());
      await load();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Nova could not complete the backup action.");
    } finally {
      setBusy(false);
    }
  }

  const create = () => act(async () => `Backup created and verified · ${(await api<Backup>("/backups", "POST")).name}`);
  const verify = (name: string) => act(async () => {
    await api<Backup>(`/backups/${encodeURIComponent(name)}/verify`, "POST");
    return `Verified · ${name}. Checksums, integrity and records match.`;
  });

  return <section className="card settings" aria-labelledby="backups-heading">
    <h2 id="backups-heading">Backups</h2>
    <p className="muted">Verified copies stay on this computer beside Nova's database. Each backup is new and never replaces another.
      To restore, stop Nova and run <code>Backup-Nova.ps1 -Action Restore -Name &lt;backup&gt;</code>.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    <button className="primary" disabled={busy} onClick={() => void create()}>Back up now</button>
    {backups && (backups.length === 0 ? <p>No backups yet.</p> : <ul className="backup-list">
      {backups.map(item => <li key={item.name}>
        <div>
          <strong>{item.problem ? "Unreadable backup" : `${centralDate(item.created_at)} · ${backupReason(item.reason)}`}</strong>
          <span className="muted">{item.problem
            || `${item.record_counts.jobs ?? 0} jobs · ${item.record_counts.facts ?? 0} inventory facts · schema ${item.schema_version}`}</span>
          <code>{item.name}</code>
        </div>
        {!item.problem && <button className="outline" disabled={busy} onClick={() => void verify(item.name)}>Verify</button>}
      </li>)}
    </ul>)}
    <OneDrive />
  </section>;
}
