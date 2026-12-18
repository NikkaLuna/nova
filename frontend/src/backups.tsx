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
  </section>;
}
