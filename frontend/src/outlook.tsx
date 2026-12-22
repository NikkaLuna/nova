import { useEffect, useState, type FormEvent } from "react";
import { api, centralDate } from "./jobs";
import { RunStatus, type DiscoveryRun } from "./discovery";

type Frequency = "disabled" | "daily" | "twice_daily" | "weekly" | "custom";
interface OutlookSettings {
  enabled: boolean; mailbox: string; client_id: string | null; lookback_hours: number;
  schedule: { frequency: Frequency; weekdays: number[]; times: string[] };
}
interface OutlookState {
  settings: OutlookSettings;
  authentication: { status: string; error: string | null; dependencies: boolean };
  last_successful_check: string | null;
  next_scheduled_check: string | null;
}

const frequencies: Record<Frequency, string> = {
  disabled: "Disabled", daily: "Daily", twice_daily: "Twice daily", weekly: "Weekly", custom: "Custom days and times",
};
const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const statuses: Record<string, string> = {
  disconnected: "Disconnected", signing_in: "Waiting for Microsoft sign-in",
  cached: "Connected · cached Windows session", needs_sign_in: "Sign-in needs attention",
};

export function OutlookSettingsPanel({ changed }: { changed: () => Promise<void> }) {
  const [state, setState] = useState<OutlookState>();
  const [draft, setDraft] = useState<OutlookSettings>();
  const [result, setResult] = useState<DiscoveryRun>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    api<OutlookState>("/outlook").then(value => {
      if (active) { setState(value); setDraft(value.settings); }
    }).catch((failure: Error) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (state?.authentication.status !== "signing_in") return;
    const timer = window.setInterval(() => {
      void api<OutlookState>("/outlook").then(setState).catch(() => undefined);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [state?.authentication.status]);

  async function act(operation: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try { await operation(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Outlook could not complete the request."); }
    finally { setBusy(false); }
  }

  const authAction = (path: string, message: string) => void act(async () => {
    setState(await api<OutlookState>(`/outlook/${path}`, "POST"));
    setNotice(message);
  });
  async function check() {
    await act(async () => {
      setResult(await api<DiscoveryRun>("/outlook/run", "POST"));
      setState(await api<OutlookState>("/outlook"));
      await changed();
    });
  }
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    const form = new FormData(event.currentTarget);
    const frequency = draft.schedule.frequency;
    const weekdays = frequency === "weekly" ? [Number(form.get("day"))] :
      frequency === "custom" ? form.getAll("weekday").map(Number) : days.map((_, day) => day);
    const times = frequency === "custom" ? String(form.get("custom_times")).split(",").map(item => item.trim()).filter(Boolean)
      : [String(form.get("first_time") || "08:30"), ...(frequency === "twice_daily" ? [String(form.get("second_time"))] : [])];
    void act(async () => {
      const value = await api<OutlookState>("/outlook/settings", "PUT", {
        enabled: form.has("enabled"), mailbox: String(form.get("mailbox")), client_id: String(form.get("client_id")).trim() || null,
        lookback_hours: Number(form.get("lookback")), schedule: { frequency, weekdays, times },
      });
      setState(value);
      setDraft(value.settings);
      setNotice("Outlook settings saved.");
    });
  }

  const auth = state?.authentication;
  const signingIn = auth?.status === "signing_in";
  const connected = auth?.status === "cached" || auth?.status === "needs_sign_in";
  return <section className="card settings-card discovery-settings outlook-settings">
    <h2>Outlook job alerts</h2>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {!state && !error && <p role="status">Loading Outlook settings…</p>}
    {state && draft && <>
      <dl className="job-grid">
        <div><dt>Authentication</dt><dd>{statuses[auth?.status ?? ""]}</dd></div>
        <div><dt>Last successful mailbox check</dt><dd>{state.last_successful_check ?
          centralDate(state.last_successful_check) : "Not checked yet"}</dd></div>
        <div><dt>Next scheduled mailbox check</dt><dd>{state.next_scheduled_check ?
          centralDate(state.next_scheduled_check) : "Automatic Outlook discovery off"}</dd></div>
      </dl>
      {auth?.error && <p className="error" role="alert">{auth.error}</p>}
      {auth && !auth.dependencies && <p>Install the optional Outlook dependencies from README.md.</p>}
      <div className="job-actions">
        <button className="primary" disabled={busy || signingIn || !auth?.dependencies || !state.settings.mailbox || !state.settings.client_id}
          onClick={() => authAction("connect", "Complete sign-in in the Microsoft browser window.")}>Connect Outlook</button>
        <button className="outline" disabled={busy || (!connected && !signingIn)}
          onClick={() => authAction("disconnect", "Outlook disconnected.")}>Disconnect Outlook</button>
        <button className="outline" disabled={busy || !connected}
          onClick={() => authAction("test", "Outlook can read the dedicated inbox.")}>Test connection</button>
        <button className="outline" disabled={busy || auth?.status !== "cached"} onClick={() => void check()}>Check job alerts now</button>
      </div>
      {result && <RunStatus run={result} />}
      <form onSubmit={save} key={JSON.stringify(state.settings)}>
        <fieldset>
          <legend>Dedicated mailbox and independent schedule</legend>
          <label>Mailbox email address<input name="mailbox" type="email" defaultValue={state.settings.mailbox} /></label>
          <label>Microsoft application (client) ID<input name="client_id" defaultValue={state.settings.client_id ?? ""} /></label>
          <label className="checkbox"><input type="checkbox" name="enabled" defaultChecked={state.settings.enabled} /> Enable automatic Outlook discovery</label>
          <label>Initial email lookback in hours<input type="number" name="lookback" min={1} max={720}
            defaultValue={state.settings.lookback_hours} required /></label>
          <p className="muted">After the first successful check, Nova resumes from its mailbox checkpoint. The 48-hour original job posting window still applies.</p>
          <label>Outlook frequency<select value={draft.schedule.frequency} onChange={event => setDraft({
            ...draft, schedule: { ...draft.schedule, frequency: event.target.value as Frequency },
          })}>{Object.entries(frequencies).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          {draft.schedule.frequency === "weekly" && <label>Day<select name="day" defaultValue={state.settings.schedule.weekdays[0] ?? 5}>
            {days.map((day, i) => <option key={day} value={i}>{day}</option>)}</select></label>}
          {draft.schedule.frequency === "custom" ? <>
            <fieldset><legend>Outlook days</legend>{days.map((day, i) => <label className="checkbox" key={day}>
              <input type="checkbox" name="weekday" value={i} defaultChecked={state.settings.schedule.weekdays.includes(i)} />{day}
            </label>)}</fieldset>
            <label>Times in Central (HH:MM, separated by commas)<input name="custom_times" required
              defaultValue={state.settings.schedule.times.join(", ")} /></label>
          </> : draft.schedule.frequency !== "disabled" && <label>First time (Central)<input name="first_time" type="time"
            defaultValue={state.settings.schedule.times[0] ?? "08:30"} required /></label>}
          {draft.schedule.frequency === "twice_daily" && <label>Second time (Central)<input name="second_time" type="time"
            defaultValue={state.settings.schedule.times[1] ?? "16:30"} required /></label>}
          <button className="outline" disabled={busy || signingIn}>Save Outlook settings</button>
        </fieldset>
      </form>
      <p className="muted">Outlook checks the dedicated inbox without changing emails or querying TheirStack. Automatic checks require the separate Nova Outlook Windows task.</p>
    </>}
  </section>;
}
