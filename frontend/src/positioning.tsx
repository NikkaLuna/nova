import { useEffect, useState, type FormEvent } from "react";
import { api } from "./jobs";

const labels = { backend: "Backend software", applied_ai: "Applied AI", data: "Data engineering", technical_lead: "Technical leadership" };
type Track = keyof typeof labels;
type SalaryRange = { low: number; high: number };
type Positioning = { enabled: boolean; tracks: Track[]; target: SalaryRange; preferred: number;
  stretch: number | null; role_targets: Record<string, SalaryRange> };

export function PositioningSettings({ changed }: { changed: () => Promise<void> }) {
  const [profile, setProfile] = useState<Positioning>();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { void api<Positioning>("/profile/positioning").then(setProfile)
    .catch(() => setError("Positioning settings could not be loaded.")); }, []);

  async function save(next: unknown) {
    setBusy(true); setError(""); setMessage("");
    try {
      setProfile(await api<Positioning>("/profile/positioning", "PUT", next));
      setMessage("Positioning saved.");
      await changed();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The positioning profile could not be saved.");
    } finally { setBusy(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return;
    const values = new FormData(event.currentTarget);
    const first = values.get("focus") as Track;
    void save({ ...profile, enabled: values.has("enabled"),
      tracks: [first, ...profile.tracks.filter(track => track !== first)],
      target: { low: Number(values.get("low")), high: Number(values.get("high")) },
      preferred: Number(values.get("preferred")), stretch: Number(values.get("stretch")) || null });
  }

  return <section className="card settings"><h2>Professional positioning</h2>
    <p>Guide matching, résumés and cover letters using your verified inventory.</p>
    {error && <p className="error" role="alert">{error}</p>}
    {message && <p className="notice" role="status">{message}</p>}
    {profile && <>
      <form key={JSON.stringify(profile)} onSubmit={submit}>
        <label><input type="checkbox" name="enabled" defaultChecked={profile.enabled} /> Use professional positioning</label>
        <label>First focus when signals tie<select name="focus" defaultValue={profile.tracks[0]}>
          {Object.entries(labels).map(([track, label]) => <option key={track} value={track}>{label}</option>)}
        </select></label>
        <label>Target range start ($)<input type="number" name="low" min={1000} required defaultValue={profile.target.low} /></label>
        <label>Target range end ($)<input type="number" name="high" min={1000} required defaultValue={profile.target.high} /></label>
        <label>Preferred base ($)<input type="number" name="preferred" min={1000} required defaultValue={profile.preferred} /></label>
        <label>Stretch target ($)<input type="number" name="stretch" min={1000} defaultValue={profile.stretch ?? ""} /></label>
        <button className="primary" disabled={busy}>Save positioning</button>
      </form>
      {!!Object.keys(profile.role_targets).length && <details><summary>Role-specific salary targets</summary>
        <ul>{Object.entries(profile.role_targets).map(([role, target]) => <li key={role}>{role} · ${target.low.toLocaleString()}–${target.high.toLocaleString()}</li>)}</ul>
      </details>}
      <label>Import and save positioning JSON<input type="file" accept=".json,application/json" disabled={busy}
        onChange={async event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (!file) return;
          try { await save(JSON.parse(await file.text())); }
          catch { setError("Choose a valid positioning JSON file."); }
        }} /></label>
    </>}
  </section>;
}
