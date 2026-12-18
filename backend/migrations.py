import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4


def upgrade_backup(path: Path):
    backup = path.with_name(f"{path.name}.v1.bak")
    staging = path.with_name(f"{path.name}.{uuid4().hex}.backup-tmp")
    try:
        with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(staging)) as copy:
            source.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("Nova could not verify the database copy before upgrading.")
        os.replace(staging, backup)
    finally:
        staging.unlink(missing_ok=True)


def install_phase_two(db):
    db.execute("""CREATE TABLE facts (
        id TEXT NOT NULL, synthetic INTEGER NOT NULL, source TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')),
        version INTEGER NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY (id, synthetic)
    )""")
    db.execute("""CREATE TABLE evaluations (
        job_id TEXT NOT NULL REFERENCES jobs(id), fingerprint TEXT NOT NULL,
        evidence TEXT NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY (job_id, fingerprint)
    )""")
    db.execute("""CREATE TABLE deferred_evaluations (
        job_id TEXT PRIMARY KEY REFERENCES jobs(id),
        fingerprint TEXT NOT NULL, reason TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE usage (
        attempt_id TEXT PRIMARY KEY, feature TEXT NOT NULL, pricing_version TEXT NOT NULL,
        central_day TEXT NOT NULL, central_month TEXT NOT NULL,
        reserved_cents INTEGER NOT NULL CHECK(reserved_cents >= 0),
        actual_cents INTEGER CHECK(actual_cents BETWEEN 0 AND reserved_cents),
        evaluation INTEGER NOT NULL CHECK(evaluation IN (0, 1))
    )""")
    db.execute("CREATE INDEX usage_by_date ON usage(central_month, central_day)")
    db.execute("PRAGMA user_version = 2")
