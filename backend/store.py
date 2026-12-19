import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

from .fixtures import sample_jobs
from .job_urls import url_identity
from .backup import create_backup
from .migrations import (CURRENT_VERSION, install_discovery_lifecycle, install_phase_five, install_phase_four, install_phase_four_b,
                         install_phase_three,
                         install_phase_two)
from .screening import JobInput, Screening, screen


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def default_db() -> Path:
    if path := os.getenv("NOVA_DB_PATH"):
        return Path(path)
    return Path(os.getenv("LOCALAPPDATA", Path.home() / ".local" / "share")) / "Nova" / "phase1-demo.sqlite3"


class Decision(BaseModel):
    action: str
    recorded_at: str
    note: str


class Job(JobInput):
    id: str
    synthetic: bool
    first_seen: str
    state: str
    restored: bool
    screening: Screening
    score: int | None
    rationale: str | None
    warning: str | None
    history: list[Decision]
    archived_at: str | None = None


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self, *, write=False):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            if write:
                connection.execute("BEGIN IMMEDIATE")
            else:
                connection.execute("BEGIN")
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == CURRENT_VERSION:
                return
            if version > CURRENT_VERSION:
                raise RuntimeError("This database version is unsupported by Nova.")
            if version == 0:
                self.initialize_phase_one(db)
            else:
                # Every upgrade of existing data starts from a new verified, timestamped backup.
                # A failed backup raises here, so the upgrade is rolled back and never runs unprotected.
                create_backup(self.path, f"pre-migration-v{version}")
            if version < 2:
                install_phase_two(db)
            if version < 3:
                install_phase_three(db)
            if version < 4:
                install_phase_four(db)
            if version < 5:
                install_phase_four_b(db)
            if version < 6:
                install_phase_five(db)
            if version < 7:
                install_discovery_lifecycle(db)
                if version:
                    db.execute("INSERT OR IGNORE INTO settings VALUES ('discovery_schedule_since', ?)", (timestamp(),))

    def initialize_phase_one(self, db):
        db.execute("""CREATE TABLE jobs (
                id TEXT PRIMARY KEY, snapshot TEXT NOT NULL, screening TEXT NOT NULL,
                synthetic INTEGER NOT NULL, first_seen TEXT NOT NULL, state TEXT NOT NULL,
                restored INTEGER NOT NULL DEFAULT 0, score INTEGER, rationale TEXT, warning TEXT
            )""")
        db.execute("""CREATE TABLE decisions (
                id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
                action TEXT NOT NULL, recorded_at TEXT NOT NULL, note TEXT NOT NULL
            )""")
        db.execute("CREATE INDEX decisions_by_job ON decisions(job_id, id)")
        db.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.executemany("INSERT INTO settings VALUES (?, ?)", [
            ("first_name", "Andrea"), ("mode", "active"), ("seeded_at", timestamp()),
        ])
        for job_id, job, score, rationale, warning, state in sample_jobs():
            self.insert(db, job_id, job, synthetic=True, score=score,
                        rationale=rationale, warning=warning, state=state)
        db.execute("PRAGMA user_version = 1")

    def insert(self, db, job_id, job, *, synthetic=False, score=None, rationale=None,
               warning=None, state="new", discovered=False, first_seen=None):
        db.execute("""INSERT INTO jobs
            (id, snapshot, screening, synthetic, first_seen, state, score, rationale, warning)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (job_id, job.model_dump_json(), screen(job).model_dump_json(),
                    synthetic, first_seen or timestamp(), state, score, rationale, warning))
        if discovered:
            db.execute("UPDATE jobs SET discovered = 1 WHERE id = ?", (job_id,))

    def decode(self, row, history) -> Job:
        fields = dict(row)
        snapshot = JobInput.model_validate_json(fields.pop("snapshot"))
        screening = Screening.model_validate_json(fields.pop("screening"))
        return Job(**snapshot.model_dump(), **fields, screening=screening, history=history)

    def get(self, db, job_id) -> Job:
        row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        history = db.execute("""SELECT action, recorded_at, note FROM decisions
            WHERE job_id = ? ORDER BY id""", (job_id,))
        return self.decode(row, [Decision(**dict(event)) for event in history])

    def dashboard(self, *, include_archived=False):
        with self.connect() as db:
            history = {}
            for event in db.execute("SELECT * FROM decisions ORDER BY id"):
                history.setdefault(event["job_id"], []).append(Decision(**dict(event)))
            jobs = [self.decode(row, history.get(row["id"], []))
                    for row in db.execute("""SELECT * FROM jobs WHERE ? OR archived_at IS NULL
                                            ORDER BY first_seen DESC, id""", (include_archived,))]
            settings = dict(db.execute("SELECT key, value FROM settings").fetchall())
            return jobs, settings

    def archive_unsaved_discoveries(self, days: int, now=None) -> int:
        if not days:
            return 0
        now = (now or datetime.now(UTC)).astimezone(UTC)
        with self.connect(write=True) as db:
            return db.execute("""UPDATE jobs AS j SET archived_at = ?
                WHERE j.discovered = 1 AND j.synthetic = 0 AND j.archived_at IS NULL AND j.state != 'saved'
                  AND j.first_seen <= ?
                  AND NOT EXISTS (SELECT 1 FROM decisions d WHERE d.job_id = j.id
                                  AND (d.action IN ('save', 'updated') OR trim(d.note) != ''))
                  AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.job_id = j.id)
                  AND NOT EXISTS (SELECT 1 FROM applications a WHERE a.job_id = j.id)""",
                (now.isoformat(timespec="seconds"), (now - timedelta(days=days)).isoformat(timespec="seconds"))).rowcount

    def add(self, job: JobInput) -> Job:
        with self.connect(write=True) as db:
            if job.url and (existing := self.duplicate_in(db, str(job.url))):
                if not self.get(db, existing).archived_at:
                    raise ValueError("This posting is already in Opportunities.")
                db.execute("""UPDATE jobs SET snapshot = ?, screening = ?, archived_at = NULL,
                              discovered = 0, state = 'new', restored = 0 WHERE id = ?""",
                           (job.model_dump_json(), screen(job).model_dump_json(), existing))
                self.record(db, existing, "updated", "Added manually from expired discovery.")
                return self.get(db, existing)
            job_id = str(uuid4())
            self.insert(db, job_id, job)
            return self.get(db, job_id)

    def complete(self, job_id: str, job: JobInput) -> Job:
        with self.connect(write=True) as db:
            current = self.get(db, job_id)
            if current.synthetic:
                raise ValueError("Sample postings cannot be edited.")
            if job.url and self.duplicate_in(db, str(job.url), omit=job_id):
                raise ValueError("This posting is already in Opportunities.")
            if current.model_dump(include=set(JobInput.model_fields)) == job.model_dump():
                return current
            updated_screening = screen(job)
            restored = current.restored and current.screening == updated_screening
            db.execute("UPDATE jobs SET snapshot = ?, screening = ?, restored = ? WHERE id = ?",
                       (job.model_dump_json(), updated_screening.model_dump_json(), restored, job_id))
            previous_reasons = [
                f"{finding.rule}: {finding.excerpt}"
                for finding in current.screening.findings if finding.level == "exclude"
            ]
            note = "Prior exclusion evidence\n" + "\n".join(previous_reasons) if previous_reasons else ""
            self.record(db, job_id, "updated", note)
            return self.get(db, job_id)

    def duplicate(self, url: str, omit: str = "") -> Job | None:
        with self.connect() as db:
            job_id = self.duplicate_in(db, url, omit=omit)
            return self.get(db, job_id) if job_id else None

    def duplicate_in(self, db, url: str, omit: str = "") -> str | None:
        identity = url_identity(url)
        for row in db.execute("SELECT id, json_extract(snapshot, '$.url') AS url FROM jobs WHERE id != ?", (omit,)):
            if row["url"] and url_identity(row["url"]) == identity:
                return row["id"]
        for row in db.execute("""SELECT DISTINCT job_id, url, employer_url FROM discovery_sources
            WHERE job_id IS NOT NULL AND job_id != ? AND availability = 'verified'""", (omit,)):
            if any(value and url_identity(value) == identity for value in (row["url"], row["employer_url"])):
                return row["job_id"]
        return None

    def decide(self, job_id: str, action: str, note: str) -> Job:
        with self.connect(write=True) as db:
            job = self.get(db, job_id)
            if action == "restore":
                if job.state != "dismissed" and (job.screening.status != "exclude" or job.restored):
                    return job
                state, restored = "new", job.restored or job.screening.status == "exclude"
            else:
                if action == "save" and job.state == "dismissed":
                    raise ValueError("Restore this dismissed job before saving.")
                state, restored = ("saved" if action == "save" else "dismissed"), job.restored
                if state == job.state:
                    return job
            db.execute("UPDATE jobs SET state = ?, restored = ?, archived_at = NULL WHERE id = ?", (state, restored, job_id))
            self.record(db, job_id, action, note)
            return self.get(db, job_id)

    def record(self, db, job_id, action, note):
        db.execute("INSERT INTO decisions (job_id, action, recorded_at, note) VALUES (?, ?, ?, ?)",
                   (job_id, action, timestamp(), note))

    def set_preferences(self, values):
        with self.connect(write=True) as db:
            db.executemany("UPDATE settings SET value = ? WHERE key = ?",
                           [(value, key) for key, value in values.items()])
