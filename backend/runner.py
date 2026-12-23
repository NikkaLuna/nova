"""Headless entry point for Windows Task Scheduler. Registration is opt-in through Register-NovaTasks.ps1.

    python -m backend.runner discover [--scheduled]
    python -m backend.runner backup            (then copies pending verified backups to OneDrive, if turned on)
    python -m backend.runner onedrive-sync     (copy to OneDrive now and check the OneDrive folder)
    python -m backend.runner onedrive-fetch NAME --to FOLDER   (download and verify one OneDrive copy)
    python -m backend.runner geography
    python -m backend.runner enrich-alerts

Each run appends one status line (no job text, profile or credentials) to nova-runner.log beside the database.
"""
import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import enrichment
from .backup import BackupError, scheduled_backup
from .discovery import Discovery, run_lock
from .onedrive_backup import OneDriveBackup, OneDriveError
from .outlook import OutlookDiscovery
from .outlook_graph import OutlookError
from .store import Store, default_db


LOG_LINES = 500


def log(db_path: Path, message: str):
    path = db_path.with_name("nova-runner.log")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[-(LOG_LINES - 1):] if path.is_file() else []
        lines.append(f"{datetime.now(UTC).isoformat(timespec='seconds')} {message}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.runner", description="Nova scheduled tasks")
    parser.add_argument("--db", type=Path, help="Database path (defaults to NOVA_DB_PATH or %%LOCALAPPDATA%%\\Nova)")
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("discover", help="Run job discovery")
    discover.add_argument("--scheduled", action="store_true", help="Run only if a scheduled slot is due")
    outlook = commands.add_parser("outlook", help="Read job alerts from the dedicated Outlook inbox")
    outlook.add_argument("--scheduled", action="store_true", help="Run only if an Outlook slot is due")
    outlook.add_argument("--reprocess-since", type=datetime.fromisoformat, metavar="ISO-TIME",
                         help="Manual repair: reread messages received since this UTC time even if processed before")
    commands.add_parser("outlook-test", help="Verify silent Outlook authentication without processing job alerts")
    commands.add_parser("backup", help="Create the daily verified backup, rotate, then copy to OneDrive if turned on")
    commands.add_parser("onedrive-sync", help="Copy verified scheduled backups to the Nova OneDrive now")
    fetch = commands.add_parser("onedrive-fetch", help="Download one OneDrive backup copy and verify it")
    fetch.add_argument("name", help="Backup name, for example nova-backup-...-scheduled-1a2b3c4d")
    fetch.add_argument("--to", type=Path, required=True, help="Folder to unpack into (never the live data folder)")
    commands.add_parser("geography", help="Reassess stored jobs for work-location eligibility now (local, no credits)")
    commands.add_parser("enrich-alerts", help="Fill in email-alert jobs from public postings now (free sources only)")
    args = parser.parse_args(argv)
    db_path = args.db or default_db()
    if not db_path.is_file():
        # Never create an empty database from a background task. Start Nova once first.
        log(db_path, f"{args.command}: skipped, no Nova database yet")
        print("No Nova database yet. Start Nova once before scheduling tasks.", file=sys.stderr)
        return 2
    try:
        if args.command == "backup":
            result = scheduled_backup(db_path)
            message = (f"backup: {result['status']} {result['created'] or ''} "
                       f"removed {len(result['removed'])}").replace("  ", " ")
            # The secondary copy runs only after the local backup succeeded or was already done. Its failure is
            # recorded for Settings and logged, but never changes the local backup's result.
            copy = OneDriveBackup(Store(db_path)).sync()
            if result["status"] == "up_to_date" and copy["status"] in {"disabled", "up_to_date", "running"}:
                return 0        # Hourly retries with nothing to do stay quiet.
            if copy["status"] not in {"disabled", "up_to_date"}:
                message += f" | onedrive: {copy['status']} copied {len(copy['copied'])}" + (
                    f" ({copy['error']})" if copy.get("error") else "")
        elif args.command in {"onedrive-sync", "onedrive-fetch"}:
            copies = OneDriveBackup(Store(db_path))
            if args.command == "onedrive-fetch":
                live = db_path.parent.resolve()
                target = args.to.resolve()
                if target == live or live in target.parents and target != live / "backups":
                    print("Choose a folder outside Nova's live data folder (or its backups folder).", file=sys.stderr)
                    return 2
                print(copies.fetch(args.name, args.to))
                return 0
            result = copies.sync(manual=True)
            if result["status"] == "disabled":
                print("OneDrive copies are off. Turn them on in Settings → Backups.", file=sys.stderr)
                return 1
            message = f"onedrive: {result['status']} copied {len(result['copied'])} removed {len(result.get('removed', []))}" + (
                f" ({result['error']})" if result.get("error") else "")
            log(db_path, message)
            print(message)
            return 0 if result["status"] == "complete" else 1
        else:
            store = Store(db_path)
            store.initialize()
            if args.command == "geography":
                with run_lock(store) as acquired:
                    if not acquired:
                        print("A discovery run is in progress. Try again when it finishes.", file=sys.stderr)
                        return 1
                    report = store.review_geography()
                print(json.dumps(report, indent=2) if report else "Already reviewed under the current rules and setting.")
                log(db_path, f"geography: {'reviewed' if report else 'up to date'}")
                return 0
            if args.command == "enrich-alerts":
                discovery = Discovery(store)
                with run_lock(store) as acquired:
                    if not acquired:
                        print("A discovery run is in progress. Try again when it finishes.", file=sys.stderr)
                        return 1
                    store.review_geography()
                    session = enrichment.Session()
                    filled = enrichment.backfill(discovery, session, datetime.now(UTC), limit=50)
                    with store.connect() as db:
                        jobs = [store.get(db, job_id) for job_id in filled]
                    discovery.matching.evaluate_saved([job for job in jobs if not job.archived_at])
                print(json.dumps({"attempted": session.attempted, "filled": len(filled)}))
                log(db_path, f"enrich-alerts: attempted {session.attempted} filled {len(filled)}")
                return 0
            if args.command == "outlook-test":
                OutlookDiscovery(store).test_connection()
                print("Outlook inbox access verified with the cached Windows user session.")
                return 0
            source = OutlookDiscovery(store) if args.command == "outlook" else Discovery(store)
            if args.command == "outlook" and args.reprocess_since:
                if args.scheduled:
                    parser.error("--reprocess-since is a manual option")
                since = args.reprocess_since if args.reprocess_since.tzinfo else args.reprocess_since.replace(tzinfo=UTC)
                result = source.run(reprocess_since=since)
            else:
                result = source.run(scheduled=args.scheduled)
            if args.scheduled and result["status"] in {"up_to_date", "disabled", "running"}:
                return 0
            message = (f"{args.command}: {result['status']} checked {result.get('checked', 0)} added {result.get('added', 0)}"
                       + "".join(f" | {notice}" for notice in result.get("notices") or []))
    except (BackupError, OneDriveError, OutlookError, OSError, RuntimeError, sqlite3.Error) as error:
        log(db_path, f"{args.command}: failed: {error}")
        print(f"{args.command} failed: {error}", file=sys.stderr)
        return 1
    log(db_path, message)
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
