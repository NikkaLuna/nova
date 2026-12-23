"""Headless entry point for Windows Task Scheduler. Registration is opt-in through Register-NovaTasks.ps1.

    python -m backend.runner discover [--scheduled]
    python -m backend.runner backup

Each run appends one status line (no job text, profile or credentials) to nova-runner.log beside the database.
"""
import argparse
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from .backup import BackupError, scheduled_backup
from .discovery import Discovery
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
    commands.add_parser("backup", help="Create the daily verified backup and rotate scheduled backups")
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
        else:
            store = Store(db_path)
            store.initialize()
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
    except (BackupError, OutlookError, OSError, RuntimeError, sqlite3.Error) as error:
        log(db_path, f"{args.command}: failed: {error}")
        print(f"{args.command} failed: {error}", file=sys.stderr)
        return 1
    log(db_path, message)
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
