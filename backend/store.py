import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

from . import freshness, geography
from .backup import create_backup
from .fixtures import sample_jobs
from .job_identity import Identity, conflicts, hard_conflicts, identify, same_job
from .migrations import (CURRENT_VERSION, install_discovery_lifecycle, install_discovery_summary,
                         install_interview_workspaces, install_job_consolidation, install_outlook_discovery,
                         recover_discovery_origins, remove_sample_jobs,
                         install_phase_five, install_phase_four, install_phase_four_b, install_phase_three,
                         install_phase_two)
from .screening import JobInput, Screening, geography_rules, screen, status_of


# Records that cleanup never archives: saved, noted, documented, applied-to or prepared-for jobs.
PROTECTED = """(j.state = 'saved'
      OR EXISTS (SELECT 1 FROM decisions d WHERE d.job_id = j.id AND (d.action IN ('save', 'updated') OR trim(d.note) != ''))
      OR EXISTS (SELECT 1 FROM documents d WHERE d.job_id = j.id)
      OR EXISTS (SELECT 1 FROM applications a WHERE a.job_id = j.id)
      OR EXISTS (SELECT 1 FROM interview_workspaces i WHERE i.job_id = j.id))"""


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


class ConfirmationRequired(ValueError):
    """Deleting this job would hide work the owner attached to it. Nothing changed."""


class Store:
    seed_test_jobs = False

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
                return 0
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
            if version < 8:
                install_job_consolidation(db)
                self.consolidate_duplicates(db)
            removed = remove_sample_jobs(db) if version < 9 and not self.seed_test_jobs else 0
            if version < 10:
                install_discovery_summary(db)
            if version < 11:
                install_interview_workspaces(db)
            if version < 12:
                recover_discovery_origins(db)
            if version < 13:
                install_outlook_discovery(db)
            return removed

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
        if self.seed_test_jobs:
            for job_id, job, score, rationale, warning, state in sample_jobs():
                self.insert(db, job_id, job, synthetic=True, score=score,
                            rationale=rationale, warning=warning, state=state)
        db.execute("PRAGMA user_version = 1")

    def insert(self, db, job_id, job, *, synthetic=False, score=None, rationale=None,
               warning=None, state="new", discovered=False, first_seen=None):
        rules = screen(job, geography.load(db))
        db.execute("""INSERT INTO jobs
            (id, snapshot, screening, synthetic, first_seen, state, score, rationale, warning)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (job_id, job.model_dump_json(), rules.model_dump_json(),
                    synthetic, first_seen or timestamp(), state, score, rationale, warning))
        if discovered:
            # A discovery outside the owner's work location never reaches the active list. The archived record
            # keeps its identity, so the same posting is recognized and skipped if it is found again.
            archived = timestamp() if rules.geography == "excluded" and state == "new" else None
            db.execute("UPDATE jobs SET discovered = 1, archived_at = ? WHERE id = ?", (archived, job_id))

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
                    for row in db.execute("""SELECT * FROM jobs WHERE merged_into IS NULL AND (? OR archived_at IS NULL)
                                            AND (? OR synthetic = 0) ORDER BY first_seen DESC, id""",
                                          (include_archived, self.seed_test_jobs))]
            settings = dict(db.execute("SELECT key, value FROM settings").fetchall())
            return jobs, settings

    def archive_unsaved_discoveries(self, days: int, now=None) -> int:
        now = (now or datetime.now(UTC)).astimezone(UTC)
        intake_cutoff = now - timedelta(days=days) if days else None
        with self.connect(write=True) as db:
            eligible = db.execute(f"""SELECT j.id, j.first_seen FROM jobs j
                WHERE j.discovered = 1 AND j.synthetic = 0 AND j.merged_into IS NULL AND j.archived_at IS NULL
                  AND NOT {PROTECTED}""").fetchall()
            if not eligible:
                return 0
            publication = freshness.stored_evidence(db)
            archived_at = now.isoformat(timespec="seconds")
            archive = []
            for job_id, first_seen in eligible:
                entered_at = freshness.instant(first_seen)
                timed_out = intake_cutoff is not None and entered_at is not None and entered_at <= intake_cutoff
                evidence = publication.get(job_id)
                outdated = evidence is not None and evidence.state(now) == "stale"
                if timed_out or outdated:
                    archive.append((archived_at, job_id))
            return db.executemany("UPDATE jobs SET archived_at = ? WHERE id = ?", archive).rowcount

    def review_geography(self, now=None) -> dict | None:
        """Reassess every stored job once per rules version and work-location setting, and any job stored
        without an assessment (for example by an older Nova process still running). Local only.

        Only the geographic findings change. Unprotected discoveries outside the work location are archived,
        so they leave the active list but keep their identity for deduplication. Protected records are kept
        and flagged by their exclusion finding. Returns the counts, or None when nothing was due.
        """
        now = (now or datetime.now(UTC)).astimezone(UTC)
        with self.connect(write=True) as db:
            place = geography.load(db)
            done = db.execute("SELECT value FROM settings WHERE key = 'geography_reviewed'").fetchone()
            stored_version, _, stored_place = (done[0] if done else "0|").partition("|")
            current_version, _, current_place = place.key.partition("|")
            # One-way: a Nova process running older rules never overwrites a newer review of the same setting.
            if stored_place == current_place and stored_version.isdigit() and int(stored_version) > int(current_version):
                return None
            everything = not done or done[0] != place.key
            rows = db.execute("SELECT * FROM jobs WHERE merged_into IS NULL AND synthetic = 0" + (
                "" if everything else " AND json_extract(screening, '$.geography') IS NULL")).fetchall()
            if not everything and not rows:
                return None
            ours = geography_rules(place)
            protected = {row[0] for row in db.execute(f"SELECT j.id FROM jobs j WHERE {PROTECTED}")}
            counts = {"reviewed": 0, "eligible": 0, "verify": 0, "excluded": 0, "archived": 0,
                      "kept_protected": 0, "changed": 0}
            archived_at = now.isoformat(timespec="seconds")
            for row in rows:
                job = JobInput.model_validate_json(row["snapshot"])
                old = Screening.model_validate_json(row["screening"])
                fresh = screen(job, place)
                findings = [item for item in old.findings if item.rule not in ours]
                findings += [item for item in fresh.findings if item.rule in ours]
                updated = Screening(status=status_of(findings), findings=findings, geography=fresh.geography)
                counts["reviewed"] += 1
                counts[fresh.geography] += 1
                if updated != old:
                    counts["changed"] += 1
                    restored = bool(row["restored"]) and updated.status == old.status
                    db.execute("UPDATE jobs SET screening = ?, restored = ? WHERE id = ?",
                               (updated.model_dump_json(), restored, row["id"]))
                if fresh.geography == "excluded":
                    if row["id"] in protected or not row["discovered"]:
                        counts["kept_protected"] += row["archived_at"] is None
                    elif row["archived_at"] is None:
                        db.execute("UPDATE jobs SET archived_at = ? WHERE id = ?", (archived_at, row["id"]))
                        counts["archived"] += 1
            report = {"reviewed_at": archived_at, "rules": place.key, **counts}
            db.execute("INSERT OR REPLACE INTO settings VALUES ('geography_reviewed', ?)", (place.key,))
            if everything:  # Settings shows the last full review. A top-up of late jobs only adds to it.
                db.execute("INSERT OR REPLACE INTO settings VALUES ('geography_review', ?)", (json.dumps(report),))
            return report

    def add(self, job: JobInput) -> Job:
        with self.connect(write=True) as db:
            if existing := self.duplicate_in(db, draft=job):
                if not self.get(db, existing).archived_at:
                    raise ValueError("This posting is already in Opportunities.")
                db.execute("""UPDATE jobs SET snapshot = ?, screening = ?, archived_at = NULL,
                              discovered = 0, state = 'new', restored = 0 WHERE id = ?""",
                           (job.model_dump_json(), screen(job, geography.load(db)).model_dump_json(), existing))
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
            if self.duplicate_in(db, draft=job, omit=job_id):
                raise ValueError("This posting is already in Opportunities.")
            if current.model_dump(include=set(JobInput.model_fields)) == job.model_dump():
                return current
            updated_screening = screen(job, geography.load(db))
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

    def duplicate(self, url: str = "", omit: str = "", *, draft: JobInput | None = None) -> Job | None:
        with self.connect() as db:
            job_id = self.duplicate_in(db, url, omit=omit, draft=draft)
            return self.get(db, job_id) if job_id else None

    @staticmethod
    def posting_identities(db):
        groups: dict[str, list[Identity]] = {}
        for row in db.execute("SELECT id, merged_into, snapshot FROM jobs WHERE synthetic = 0 ORDER BY first_seen, id"):
            groups.setdefault(row["merged_into"] or row["id"], []).append(identify(JobInput.model_validate_json(row["snapshot"])))
        for row in db.execute("""SELECT DISTINCT job_id, provider, provider_job_id, url, employer_url, snapshot
                                  FROM discovery_sources WHERE job_id IS NOT NULL AND availability = 'verified'"""):
            if row["job_id"] not in groups:
                continue
            draft = JobInput.model_validate_json(row["snapshot"]) if row["snapshot"] else None
            identity = identify(draft, (row["url"], row["employer_url"]))
            if row["provider_job_id"] is not None:
                identity = replace(identity, links=identity.links | {f"{row['provider']}:{row['provider_job_id']}"})
            if identity not in groups[row["job_id"]]:
                groups[row["job_id"]].append(identity)
        return groups

    def duplicate_in(self, db, url: str = "", omit: str = "", *, draft: JobInput | None = None,
                     provider_key: tuple[str, int] | None = None) -> str | None:
        identity = identify(draft, (url,))
        if provider_key:
            identity = replace(identity, links=identity.links | {f"{provider_key[0]}:{provider_key[1]}"})
        if not (identity.links or identity.requisition or identity.body):
            return None
        matches, direct = [], []
        for job_id, known in self.posting_identities(db).items():
            if job_id == omit or any(hard_conflicts(identity, other) for other in known):
                continue
            if any(identity.links & other.links for other in known):
                direct.append(job_id)
            elif not any(conflicts(identity, other) for other in known) and any(same_job(identity, other) for other in known):
                matches.append(job_id)
        confirmed = direct or matches
        return confirmed[0] if len(confirmed) == 1 else None

    def consolidate_duplicates(self, db):
        identities = self.posting_identities(db)
        confirmed = []
        for job_id, known in identities.items():
            candidates = [group for group in confirmed if
                          not any(conflicts(left, right) for member in group for left in identities[member] for right in known)
                          and any(same_job(left, right) for member in group for left in identities[member] for right in known)]
            if len(candidates) == 1:
                candidates[0].append(job_id)
            else:
                confirmed.append([job_id])
        for group in (group for group in confirmed if len(group) > 1):
            rows = [db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone() for job_id in group]
            winner = min(rows, key=lambda row: (row["state"] != "saved", row["archived_at"] is not None,
                                                row["discovered"], row["first_seen"], row["id"]))
            keep = winner["id"]
            db.execute("""UPDATE jobs SET first_seen = ?, discovered = ?, archived_at = ?, restored = ? WHERE id = ?""",
                       (min(row["first_seen"] for row in rows), min(row["discovered"] for row in rows),
                        winner["archived_at"], max(row["restored"] for row in rows), keep))
            for old in (job_id for job_id in group if job_id != keep):
                self._merge_job(db, keep, old)

    @staticmethod
    def _merge_job(db, keep, old):
        for table in ("decisions", "discovery_sources"):
            db.execute(f"UPDATE {table} SET job_id = ? WHERE job_id = ?", (keep, old))
        db.execute("""UPDATE documents SET job_id = ? WHERE job_id = ? AND kind NOT IN
                      (SELECT kind FROM documents WHERE job_id = ?)""", (keep, old, keep))
        db.execute("""UPDATE applications SET job_id = ? WHERE job_id = ? AND NOT EXISTS
                      (SELECT 1 FROM applications WHERE job_id = ?)""", (keep, old, keep))
        db.execute("""INSERT OR IGNORE INTO evaluations SELECT ?, fingerprint, evidence, recorded_at
                      FROM evaluations WHERE job_id = ?""", (keep, old))
        # Keep both original snapshots and any colliding documents or applications, with their original IDs.
        db.execute("UPDATE jobs SET merged_into = ? WHERE id = ? OR merged_into = ?", (keep, old, old))

    @staticmethod
    def attachments(db, job_id: str) -> list[str]:
        """Owner work that makes a deletion need confirmation. All of it stays stored after deletion."""
        found = []
        if db.execute("SELECT 1 FROM jobs WHERE id = ? AND state = 'saved'", (job_id,)).fetchone():
            found.append("saved status")
        if db.execute("SELECT 1 FROM decisions WHERE job_id = ? AND trim(note) != ''", (job_id,)).fetchone():
            found.append("notes")
        if count := db.execute("SELECT COUNT(*) FROM documents WHERE job_id = ?", (job_id,)).fetchone()[0]:
            found.append(f"{count} generated document{'s' if count > 1 else ''}")
        if db.execute("SELECT 1 FROM interview_workspaces WHERE job_id = ?", (job_id,)).fetchone():
            found.append("interview preparation")
        if db.execute("SELECT 1 FROM applications WHERE job_id = ?", (job_id,)).fetchone():
            found.append("application history")
        return found

    def delete(self, db, job: Job, confirm: bool) -> Job:
        """Quick Delete reuses archival: the job leaves every list at once, its identity keeps it from being
        rediscovered, and analytics, discovery statistics, documents and application history are kept."""
        if job.archived_at:
            return job
        attached = self.attachments(db, job.id)
        if attached and not confirm:
            listed = ", ".join(attached[:-1]) + (" and " if len(attached) > 1 else "") + attached[-1]
            raise ConfirmationRequired(f"This job has {listed}. Deleting it removes the job from your lists. "
                                       "Those records stay stored and Undo brings the job back.")
        db.execute("UPDATE jobs SET archived_at = ? WHERE id = ?", (timestamp(), job.id))
        self.record(db, job.id, "delete", "")
        return self.get(db, job.id)

    def undelete(self, db, job: Job) -> Job:
        last = db.execute("SELECT action FROM decisions WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job.id,)).fetchone()
        if not job.archived_at or not last or last[0] != "delete":
            raise ValueError("Only a deleted job can be brought back with Undo.")
        db.execute("UPDATE jobs SET archived_at = NULL WHERE id = ?", (job.id,))
        self.record(db, job.id, "undelete", "")
        return self.get(db, job.id)

    def decide(self, job_id: str, action: str, note: str, *, confirm: bool = False) -> Job:
        with self.connect(write=True) as db:
            job = self.get(db, job_id)
            if action == "delete":
                return self.delete(db, job, confirm)
            if action == "undelete":
                return self.undelete(db, job)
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
