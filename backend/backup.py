"""Verified local backups and owner-approved offline restore for Nova's SQLite database.

Each backup is a new folder named with a UTC timestamp and a random suffix, so no backup can
replace another. A backup is built in a staging folder with SQLite's backup facility, described
by a manifest with SHA-256 checksums and record counts, and fully verified before it is published.
Restore is never exposed through the web API. It requires explicit approval, verifies the backup
again and preserves the current database before writing.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from .migrations import CURRENT_VERSION
from .screening import JobInput, Screening


FORMAT = 2
READABLE_FORMATS = {1, 2}
DATABASE_FILE = "nova.sqlite3"
DOCUMENTS = "documents"
MANIFEST_FILE = "manifest.json"
NAME = re.compile(r"^nova-backup-\d{8}T\d{12}Z-[a-z0-9-]{1,40}-[0-9a-f]{8}$")
SIDECARS = ("-journal", "-wal", "-shm")
TABLES = {
    1: ("jobs", "decisions", "settings"),
    2: ("jobs", "decisions", "settings", "facts", "evaluations", "deferred_evaluations", "usage"),
    3: ("jobs", "decisions", "settings", "facts", "evaluations", "deferred_evaluations", "usage",
        "profile_items", "templates", "documents", "document_revisions", "document_facts"),
}
TABLES[4] = (*TABLES[3], "discovery_runs", "discovery_sources")
TABLES[5] = (*TABLES[4], "discovery_boards", "provider_credits")
TABLES[6] = (*TABLES[5], "applications", "application_events", "reminders", "interview_prep")
TABLES[7] = TABLES[6]
TABLES[8] = TABLES[7]
TABLES[9] = TABLES[8]
TABLES[10] = TABLES[9]
TABLES[11] = (*TABLES[10], "interview_workspaces")
TABLES[12] = TABLES[11]
TABLES[13] = (*TABLES[12], "outlook_processed")


class BackupError(RuntimeError):
    pass


class BackupInfo(BaseModel):
    name: str
    created_at: str
    reason: str
    schema_version: int
    bytes: int
    record_counts: dict[str, int]
    problem: str | None = None


def backup_root(db_path: Path) -> Path:
    """Backups live beside the database, outside the project folder by default."""
    return Path(db_path).parent / "backups"


def documents_dir(db_path: Path) -> Path:
    """Templates and exported documents for this database, kept beside it outside the project."""
    db_path = Path(db_path)
    return db_path.with_name(f"{db_path.stem}-documents")


def document_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(path for path in root.rglob("*") if path.is_file())


def safe_relative(value) -> bool:
    if not isinstance(value, str) or "\\" in value or value.startswith("/") or ":" in value:
        return False
    parts = value.split("/")
    return len(parts) >= 2 and parts[0] == DOCUMENTS and all(part not in {"", ".", ".."} for part in parts)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stamp(now: datetime) -> str:
    return now.strftime("%Y%m%dT%H%M%S%fZ")


def copy_database(source: Path, target: Path):
    """Consistent copy through SQLite's online backup facility."""
    with closing(sqlite3.connect(source, timeout=10)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def inspect(path: Path) -> tuple[int, dict[str, int]]:
    """Check integrity, foreign keys, schema compatibility and representative records."""
    from .inventory import FactSource  # Imported here to avoid a store -> backup -> inventory cycle.

    try:
        with closing(sqlite3.connect(path)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise BackupError("The database failed SQLite's integrity check.")
            if db.execute("PRAGMA foreign_key_check").fetchall():
                raise BackupError("The database has broken record links (foreign key check failed).")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in TABLES:
                newest = CURRENT_VERSION
                raise BackupError(f"Database schema version {version} is not supported (Nova supports 1–{newest}).")
            present = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            missing = [table for table in TABLES[version] if table not in present]
            if missing:
                raise BackupError(f"The database is missing required tables: {', '.join(missing)}.")
            counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES[version]}
            settings = dict(db.execute("SELECT key, value FROM settings").fetchall())
            if not {"first_name", "mode"} <= settings.keys():
                raise BackupError("The database settings are incomplete.")
            for snapshot, screening in db.execute("SELECT snapshot, screening FROM jobs"):
                JobInput.model_validate_json(snapshot)
                Screening.model_validate_json(screening)
            if version >= 2:
                for (source,) in db.execute("SELECT source FROM facts"):
                    FactSource.model_validate_json(source)
            if version >= 3:
                for (value,) in db.execute("SELECT value FROM profile_items"):
                    if not isinstance(json.loads(value), dict):
                        raise BackupError("A stored profile item is malformed.")
                for (content,) in db.execute("SELECT content FROM document_revisions"):
                    if not isinstance(json.loads(content), dict):
                        raise BackupError("A stored document revision is malformed.")
            return version, counts
    except sqlite3.DatabaseError as error:
        raise BackupError(f"The database could not be read: {error}") from error
    except (ValidationError, ValueError) as error:
        raise BackupError("A stored job, inventory or document record does not match Nova's current format.") from error


def linked_files(path: Path) -> dict[str, str]:
    """Document files the database refers to, as relative path -> SHA-256."""
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] < 3:
            return {}
        rows = db.execute("""SELECT path, sha256 FROM templates
            UNION ALL SELECT file_path, sha256 FROM document_revisions WHERE file_path IS NOT NULL""").fetchall()
    return {f"{DOCUMENTS}/{relative}": digest for relative, digest in rows}


def folder_for(db_path: Path, name: str) -> Path:
    if not NAME.fullmatch(name):
        raise KeyError(name)
    folder = backup_root(db_path) / name
    if not folder.is_dir():
        raise KeyError(name)
    return folder


def read_manifest(folder: Path) -> dict:
    try:
        manifest = json.loads((folder / MANIFEST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise BackupError("The backup manifest is missing or unreadable.") from error
    if not isinstance(manifest, dict) or manifest.get("app") != "Nova" or manifest.get("format") not in READABLE_FORMATS:
        raise BackupError("The backup manifest is not a supported Nova manifest.")
    return manifest


def info_from(manifest: dict) -> BackupInfo:
    try:
        return BackupInfo(name=manifest["name"], created_at=manifest["created_at"], reason=manifest["reason"],
                          schema_version=manifest["schema_version"], bytes=manifest["files"][0]["bytes"],
                          record_counts=manifest["record_counts"])
    except (KeyError, IndexError, TypeError, ValidationError) as error:
        raise BackupError("The backup manifest is incomplete.") from error


def verify_folder(folder: Path, name: str) -> BackupInfo:
    manifest = read_manifest(folder)
    info = info_from(manifest)
    if info.name != name:
        raise BackupError("The backup folder name does not match its manifest.")
    files = manifest["files"]
    paths = [entry.get("path") for entry in files]
    if not paths or paths[0] != DATABASE_FILE or len(set(paths)) != len(paths) or not all(
            safe_relative(path) for path in paths[1:]) or (manifest["format"] == 1 and len(paths) != 1):
        raise BackupError("The backup manifest lists unexpected files.")
    for entry in files:
        stored = folder / entry["path"]
        if not stored.is_file():
            raise BackupError(f"The backup file {entry['path']} is missing.")
        if stored.stat().st_size != entry.get("bytes") or sha256(stored) != entry.get("sha256"):
            label = "database" if entry["path"] == DATABASE_FILE else f"file {entry['path']}"
            raise BackupError(f"The backup {label} checksum does not match its manifest.")
    actual = {path.relative_to(folder).as_posix() for path in document_files(folder / DOCUMENTS)}
    if actual != set(paths[1:]):
        raise BackupError("The backup documents folder does not match its manifest.")
    database = folder / DATABASE_FILE
    # Open a staging copy so verification can never alter the stored backup.
    staging = folder.parent / f".verify-{uuid4().hex}"
    staging.mkdir()
    try:
        trial = staging / DATABASE_FILE
        shutil.copyfile(database, trial)
        version, counts = inspect(trial)
        links = linked_files(trial)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if version != info.schema_version or counts != info.record_counts:
        raise BackupError("The backup contents do not match the schema version or record counts in its manifest.")
    checksums = {entry["path"]: entry["sha256"] for entry in files}
    for path, digest in links.items():
        if checksums.get(path) != digest:
            raise BackupError(f"The backup is missing linked document {path} or its checksum differs.")
    return info


def create_backup(db_path: Path, reason: str = "manual") -> BackupInfo:
    """Create a verified backup. Raises BackupError and leaves no partial backup on failure."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise BackupError("There is no Nova database to back up yet.")
    label = re.sub(r"[^a-z0-9-]+", "-", reason.lower()).strip("-")[:40] or "manual"
    root = backup_root(db_path)
    root.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    name = f"nova-backup-{stamp(now)}-{label}-{uuid4().hex[:8]}"
    staging = root / f".staging-{uuid4().hex}"
    staging.mkdir()
    try:
        database = staging / DATABASE_FILE
        try:
            copy_database(db_path, database)
        except sqlite3.DatabaseError as error:
            raise BackupError(f"The database could not be copied: {error}") from error
        version, counts = inspect(database)
        # Templates and exports are write-once, so every file the snapshot refers to already exists.
        listed = [{"path": DATABASE_FILE, "bytes": database.stat().st_size, "sha256": sha256(database)}]
        source_documents = documents_dir(db_path)
        for source in document_files(source_documents):
            relative = f"{DOCUMENTS}/{source.relative_to(source_documents).as_posix()}"
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            listed.append({"path": relative, "bytes": target.stat().st_size, "sha256": sha256(target)})
        manifest = {
            "format": FORMAT, "app": "Nova", "name": name, "created_at": now.isoformat(timespec="seconds"),
            "reason": label, "schema_version": version, "sqlite_version": sqlite3.sqlite_version,
            "files": listed, "record_counts": counts,
        }
        (staging / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        info = verify_folder(staging, name)
        # Renaming onto an existing folder fails, so a published backup is never replaced.
        os.rename(staging, root / name)
        return info
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def list_backups(db_path: Path) -> list[BackupInfo]:
    root = backup_root(db_path)
    if not root.is_dir():
        return []
    found = []
    for folder in root.iterdir():
        if not folder.is_dir() or not NAME.fullmatch(folder.name):
            continue
        try:
            found.append(info_from(read_manifest(folder)))
        except BackupError as error:
            found.append(BackupInfo(name=folder.name, created_at="", reason="unknown", schema_version=0,
                                    bytes=0, record_counts={}, problem=str(error)))
    return sorted(found, key=lambda item: item.name, reverse=True)


def verify_backup(db_path: Path, name: str) -> BackupInfo:
    return verify_folder(folder_for(db_path, name), name)


def copy_backup(db_path: Path, name: str, destination: Path) -> Path:
    """Copy a verified backup to another folder (for example a USB drive) and verify the copy there.

    Same-device backups cannot survive a disk failure. The owner chooses the destination. Nothing is overwritten,
    and a copy that fails verification is removed again.
    """
    verify_backup(db_path, name)
    destination = Path(destination).resolve()
    root = backup_root(db_path).resolve()
    if destination == root or root in destination.parents:
        raise BackupError("Choose a folder outside Nova's own backups folder, ideally on another drive.")
    if not destination.is_dir():
        raise BackupError(f"The destination folder {destination} does not exist.")
    target = destination / name
    if target.exists():
        raise BackupError(f"{target} already exists. Nothing was overwritten.")
    shutil.copytree(folder_for(db_path, name), target)
    try:
        verify_folder(target, name)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


SCHEDULED = "scheduled"
RETAIN = {"daily": 30, "weekly": 4, "monthly": 12}
CENTRAL = ZoneInfo("America/Chicago")
BACKUP_HOUR = 9     # The daily scheduled backup is due at 9:00 AM Central.


def latest_slot(now: datetime) -> datetime:
    """The most recent 9:00 AM Central at or before now."""
    local = now.astimezone(CENTRAL)
    slot = local.replace(hour=BACKUP_HOUR, minute=0, second=0, microsecond=0)
    return slot if local >= slot else (local - timedelta(days=1)).replace(hour=BACKUP_HOUR, minute=0, second=0,
                                                                          microsecond=0)


def retained(backups: list[BackupInfo]) -> set[str]:
    """Names to keep: the newest scheduled backup of each of the last 30 days, 4 ISO weeks and 12 months."""
    keep = set()
    newest_first = sorted(backups, key=lambda item: item.created_at, reverse=True)
    for period, count in RETAIN.items():
        seen = []
        for item in newest_first:
            local = datetime.fromisoformat(item.created_at).astimezone(CENTRAL)
            key = (local.date() if period == "daily" else local.isocalendar()[:2] if period == "weekly"
                   else (local.year, local.month))
            if key not in seen:
                seen.append(key)
                if len(seen) > count:
                    break
                keep.add(item.name)
    return keep


def scheduled_backup(db_path: Path, now: datetime | None = None) -> dict:
    """The 9:00 AM Central backup. It is due when no verified scheduled backup exists since the latest 9:00 AM,
    so a backup missed while the PC was off or signed out is made once when the task next runs (at sign-in or
    when Windows starts the missed run). Rotation runs only after the new backup verifies, and only ever removes
    earlier scheduled backups. Manual, pre-migration and pre-restore backups are never deleted."""
    db_path = Path(db_path)
    slot = latest_slot(now or datetime.now(UTC))
    current = [item for item in list_backups(db_path) if item.reason == SCHEDULED and item.problem is None]
    if any(datetime.fromisoformat(item.created_at) >= slot for item in current):
        return {"status": "up_to_date", "created": None, "removed": []}
    created = create_backup(db_path, SCHEDULED)
    scheduled = [item for item in list_backups(db_path) if item.reason == SCHEDULED and item.problem is None]
    keep = retained(scheduled) | {created.name}
    removed = []
    for item in scheduled:
        if item.name not in keep:
            shutil.rmtree(folder_for(db_path, item.name))
            removed.append(item.name)
    return {"status": "created", "created": created.name, "removed": removed}


def preserve_raw(db_path: Path) -> Path:
    """Byte-for-byte copy of an unreadable live database and its journals, checked by SHA-256."""
    folder = backup_root(db_path) / f"nova-preserved-{stamp(datetime.now(UTC))}-{uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    files = []
    for source in [db_path, *(db_path.with_name(db_path.name + suffix) for suffix in SIDECARS)]:
        if source.is_file():
            target = folder / source.name
            shutil.copyfile(source, target)
            if sha256(target) != sha256(source):
                raise BackupError("Nova could not preserve the current database. Nothing was restored.")
            files.append({"path": source.name, "bytes": target.stat().st_size, "sha256": sha256(target)})
    live_documents = documents_dir(db_path)
    for source in document_files(live_documents):
        relative = f"{DOCUMENTS}/{source.relative_to(live_documents).as_posix()}"
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if sha256(target) != sha256(source):
            raise BackupError("Nova could not preserve the current documents. Nothing was restored.")
        files.append({"path": relative, "bytes": target.stat().st_size, "sha256": sha256(target)})
    (folder / MANIFEST_FILE).write_text(json.dumps({
        "format": FORMAT, "app": "Nova", "kind": "unverified raw copy before restore", "files": files,
    }, indent=2), encoding="utf-8")
    return folder


def restore_backup(db_path: Path, name: str, *, approved: bool) -> dict:
    """Replace the live database with a verified backup. Run only while Nova is stopped."""
    if not approved:
        raise BackupError("Restore requires the owner's explicit approval. Nothing changed.")
    db_path = Path(db_path)
    folder = folder_for(db_path, name)
    info = verify_folder(folder, name)
    safety = None
    if db_path.exists():
        try:
            safety = create_backup(db_path, "pre-restore").name
        except BackupError:
            # The current database is unreadable. Keep its exact bytes, then clear it for the restore.
            safety = preserve_raw(db_path).name
            for path in [db_path, *(db_path.with_name(db_path.name + suffix) for suffix in SIDECARS)]:
                path.unlink(missing_ok=True)
    staging = backup_root(db_path) / f".restore-{uuid4().hex}"
    staging.mkdir()
    try:
        source = staging / DATABASE_FILE
        shutil.copyfile(folder / DATABASE_FILE, source)
        if sha256(source) != sha256(folder / DATABASE_FILE):
            raise BackupError("The staged restore copy does not match the backup. Nothing was restored.")
        documents = staging / DOCUMENTS
        documents.mkdir()
        for stored in document_files(folder / DOCUMENTS):
            target = staging / stored.relative_to(folder).as_posix()
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stored, target)
            if sha256(target) != sha256(stored):
                raise BackupError("A staged document does not match the backup. Nothing was restored.")
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # SQLite's backup facility writes the live file transactionally and handles its journal.
        copy_database(source, db_path)
        # The replaced documents are already in the pre-restore backup or preserved copy.
        live_documents = documents_dir(db_path)
        replaced = live_documents.with_name(f"{live_documents.name}.replaced-{uuid4().hex}")
        if live_documents.exists():
            os.rename(live_documents, replaced)
        os.rename(documents, live_documents)
        shutil.rmtree(replaced, ignore_errors=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    version, counts = inspect(db_path)
    if version != info.schema_version or counts != info.record_counts:
        raise BackupError(f"The restored database did not match the backup. Your prior data is in {safety}.")
    return {"restored": name, "schema_version": version, "record_counts": counts, "previous_data": safety}


def main(argv: list[str] | None = None) -> int:
    from .store import default_db

    parser = argparse.ArgumentParser(prog="python -m backend.backup", description="Nova local backups")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List backups")
    commands.add_parser("create", help="Create and verify a backup")
    commands.add_parser("verify", help="Verify a backup").add_argument("name")
    copy = commands.add_parser("copy", help="Copy a verified backup to another folder and verify the copy")
    copy.add_argument("name")
    copy.add_argument("destination")
    restore = commands.add_parser("restore", help="Restore a backup while Nova is stopped")
    restore.add_argument("name")
    restore.add_argument("--approve", action="store_true", help="Confirm the owner approved this restore")
    args = parser.parse_args(argv)
    db_path = default_db()
    try:
        if args.command == "list":
            print(f"Backups folder {backup_root(db_path)}")
            backups = list_backups(db_path)
            if not backups:
                print("No backups yet.")
            for item in backups:
                detail = item.problem or f"{item.created_at} · {item.reason} · schema {item.schema_version} · " \
                    + ", ".join(f"{count} {table}" for table, count in item.record_counts.items())
                print(f"{item.name}\n    {detail}")
        elif args.command == "create":
            print(f"Backup created and verified: {create_backup(db_path).name}")
        elif args.command == "verify":
            info = verify_backup(db_path, args.name)
            print(f"Backup verified: {info.name} (schema {info.schema_version}, checksums, integrity and records match)")
        elif args.command == "copy":
            target = copy_backup(db_path, args.name, Path(args.destination))
            print(f"Backup copied and verified: {target}")
        else:
            result = restore_backup(db_path, args.name, approved=args.approve)
            print(f"Restored {result['restored']}.")
            if result["previous_data"]:
                print(f"Your previous data was kept in {result['previous_data']}.")
    except KeyError:
        print("No backup with that name. Use the list command to see available backups.", file=sys.stderr)
        return 2
    except (BackupError, OSError) as error:
        print(f"Backup action failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
