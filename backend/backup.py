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
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from .migrations import CURRENT_VERSION
from .screening import JobInput, Screening


FORMAT = 1
DATABASE_FILE = "nova.sqlite3"
MANIFEST_FILE = "manifest.json"
NAME = re.compile(r"^nova-backup-\d{8}T\d{12}Z-[a-z0-9-]{1,40}-[0-9a-f]{8}$")
SIDECARS = ("-journal", "-wal", "-shm")
TABLES = {
    1: ("jobs", "decisions", "settings"),
    2: ("jobs", "decisions", "settings", "facts", "evaluations", "deferred_evaluations", "usage"),
}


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
            return version, counts
    except sqlite3.DatabaseError as error:
        raise BackupError(f"The database could not be read: {error}") from error
    except ValidationError as error:
        raise BackupError("A stored job or inventory record does not match Nova's current format.") from error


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
    if not isinstance(manifest, dict) or manifest.get("app") != "Nova" or manifest.get("format") != FORMAT:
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
    if [entry.get("path") for entry in files] != [DATABASE_FILE]:
        raise BackupError("The backup manifest lists unexpected files.")
    database = folder / DATABASE_FILE
    if not database.is_file():
        raise BackupError("The backup database file is missing.")
    if database.stat().st_size != files[0].get("bytes") or sha256(database) != files[0].get("sha256"):
        raise BackupError("The backup database checksum does not match its manifest.")
    # Open a staging copy so verification can never alter the stored backup.
    staging = folder.parent / f".verify-{uuid4().hex}"
    staging.mkdir()
    try:
        trial = staging / DATABASE_FILE
        shutil.copyfile(database, trial)
        version, counts = inspect(trial)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if version != info.schema_version or counts != info.record_counts:
        raise BackupError("The backup contents do not match the schema version or record counts in its manifest.")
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
        manifest = {
            "format": FORMAT, "app": "Nova", "name": name, "created_at": now.isoformat(timespec="seconds"),
            "reason": label, "schema_version": version, "sqlite_version": sqlite3.sqlite_version,
            "files": [{"path": DATABASE_FILE, "bytes": database.stat().st_size, "sha256": sha256(database)}],
            "record_counts": counts,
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
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # SQLite's backup facility writes the live file transactionally and handles its journal.
        copy_database(source, db_path)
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
