"""Run now: every enabled discovery source in one locked pass.

Outlook job alerts run first, then TheirStack, employer boards and optional web search. Each source keeps its own
run record, schedule, checkpoint and credit rules. Both record through the same store, so a listing found by either
source, or already in Nova, becomes one job. One source failing never stops the other.
"""
import json

from .discovery import Discovery, run_lock
from .outlook import OutlookDiscovery
from .store import timestamp


KEY = "discovery_combined_last"
SOURCES = {"outlook": "Outlook job alerts", "discovery": "TheirStack and employer boards"}
FAILED = {"interrupted", "failed"}


def attempt(action):
    try:
        result = action()
    except Exception as error:  # A source failure is reported; the other source still runs.
        return {"state": "failed", "reason": str(error) or type(error).__name__}
    if result.get("status") == "disabled":
        return {"state": "skipped", "reason": " ".join(result.get("notices") or []) or "Not set up."}
    if not result.get("id"):
        return {"state": "failed", "reason": " ".join(result.get("notices") or []) or "The source did not run."}
    return {"state": "ran", "run_id": result["id"], "status": result["status"]}


def overall(parts):
    ran = [part for part in parts.values() if part["state"] == "ran"]
    failed = [part for part in parts.values() if part["state"] == "failed" or part.get("status") in FAILED]
    if not ran and not failed:
        return "disabled"
    if failed and len(failed) == len([part for part in parts.values() if part["state"] != "skipped"]):
        return "failed"
    if failed or any(part.get("status") == "partial" for part in ran):
        return "partial"
    return "complete"


def run_all(discovery: Discovery, outlook: OutlookDiscovery, *, now=None):
    store = discovery.store
    with run_lock(store) as acquired:
        if not acquired:
            return {"status": "running", "notices": ["A discovery run is already in progress. Try again when it finishes."]}
        started = timestamp()
        parts = {}
        settings = outlook.settings()
        if not (settings.mailbox and settings.client_id):
            parts["outlook"] = {"state": "skipped", "reason": "Outlook job alerts are not set up."}
        elif outlook.auth.status()["status"] != "cached":
            parts["outlook"] = {"state": "skipped", "reason": "Connect Outlook in Settings to include job alerts."}
        else:
            parts["outlook"] = attempt(lambda: outlook.run(now=now, locked=True))
        # TheirStack applies its own enabled setting, monthly cap and per-run limit inside Discovery.run.
        parts["discovery"] = attempt(lambda: discovery.run(now=now, locked=True))
        record = {"started_at": started, "finished_at": timestamp(), "status": overall(parts), "parts": parts}
        with store.connect(write=True) as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (KEY, json.dumps(record)))
    return latest(store, current_only=False)


def total(runs, key):
    values = [(run.get("details") or {}).get(key) for run in runs]
    return None if not runs or any(value is None for value in values) else sum(values)


def latest(store, *, current_only=True):
    """The last combined Run now, with both sources' results. By default only while no later run has replaced it."""
    with store.connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
        if not row:
            return None
        record = json.loads(row[0])
        ids = [part["run_id"] for part in record["parts"].values() if part.get("run_id")]
        newest = db.execute("SELECT MAX(id) FROM discovery_runs").fetchone()[0]
        if current_only and ids and newest not in ids:
            return None
        if current_only and not ids:
            # A combined run where nothing ran is current only until any source records a run.
            later = db.execute("SELECT 1 FROM discovery_runs WHERE started_at > ? LIMIT 1", (record["started_at"],)).fetchone()
            if later:
                return None
        runs = {}
        for name, part in record["parts"].items():
            info = None
            if part.get("run_id"):
                info = Discovery.run_info(db, db.execute("SELECT * FROM discovery_runs WHERE id = ?",
                                                         (part["run_id"],)).fetchone())
            runs[name] = info
    ran = [run for run in runs.values() if run]
    mail = (runs.get("outlook") or {}).get("details") or {}
    stack = (runs.get("discovery") or {}).get("details") or {}
    errors = {}
    for name, part in record["parts"].items():
        run = runs.get(name) or {}
        found = [*(run.get("notices") or []), *((run.get("details") or {}).get("errors") or [])]
        if part["state"] == "failed":
            found.append(part["reason"])
        if run.get("status") == "interrupted":
            found.append("This source stopped before it could finish.")
        if found:
            errors[SOURCES[name]] = list(dict.fromkeys(found))
    return {
        "status": record["status"], "started_at": record["started_at"], "finished_at": record["finished_at"],
        "new_jobs": sum(run.get("added") or 0 for run in ran),
        **{key: total(ran, key) for key in ("review", "excluded", "outdated", "duplicates", "outdated_duplicates", "strong",
                                                 "location_unverified")},
        "outlook": mail.get("outlook"),
        "theirstack": stack.get("theirstack"),
        "sources": {name: {**part, "label": SOURCES[name], "run": runs.get(name)} for name, part in record["parts"].items()},
        "errors": errors,
    }
