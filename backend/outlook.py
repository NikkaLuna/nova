"""Independent, resumable Outlook discovery, sharing Nova's local intake and run ledger."""
import hashlib
import json
import re
from contextlib import nullcontext
from dataclasses import asdict
from datetime import UTC, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .budget import CENTRAL
from .discovery import Discovery, iso, parsed, run_lock
from .discovery_schedule import DiscoverySchedule
from . import enrichment
from .discovery_summary import RunSummary, strong_matches
from .outlook_alerts import parse_alert
from .outlook_graph import GraphInbox, OutlookAuth, OutlookAuthError, OutlookError
from .screening import Result
from .store import timestamp


SETTINGS = "outlook_discovery"
CHECKPOINT = "outlook_checkpoint:"
AUTH_ERROR = "outlook_auth_error"


class OutlookSchedule(DiscoverySchedule):
    frequency: Literal["disabled", "weekly", "daily", "twice_daily", "custom"] = "daily"
    weekdays: list[int] = Field(default_factory=lambda: list(range(7)), max_length=7)
    times: list[str] = Field(default_factory=lambda: ["08:30"], max_length=6)

    @model_validator(mode="after")
    def valid_schedule(self):
        if self.frequency != "custom":
            if self.frequency in ("daily", "twice_daily"):
                self.weekdays = list(range(7))
            return super().valid_schedule()
        if not self.weekdays or len(set(self.weekdays)) != len(self.weekdays) or any(
                not 0 <= value <= 6 for value in self.weekdays):
            raise ValueError("Choose distinct days for Outlook discovery.")
        if not self.times or len(set(self.times)) != len(self.times) or any(
                len(value) != 5 or time.fromisoformat(value).strftime("%H:%M") != value for value in self.times):
            raise ValueError("Choose distinct Outlook times in hours and minutes.")
        self.weekdays.sort()
        self.times.sort()
        return self


class OutlookSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = False
    mailbox: str = Field(default="", max_length=254)
    client_id: UUID | None = None
    lookback_hours: int = Field(default=48, ge=1, le=720)
    schedule: OutlookSchedule = Field(default_factory=OutlookSchedule)

    @field_validator("mailbox")
    @classmethod
    def address(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter the dedicated mailbox email address.")
        return value.casefold()


def value(db, key):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def put(db, key, content):
    db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, content))


def identity(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


class OutlookDiscovery:
    def __init__(self, store, auth=None, inbox=None, discovery=None):
        self.store = store
        self.auth = auth or OutlookAuth(store.path)
        self.inbox = inbox or GraphInbox(self.auth)
        # The default Matching adapter is local. Posting extraction reads only public postings and employer
        # boards to fill in bare alert listings (enrichment.py); this source never uses web search or TheirStack.
        self.discovery = discovery or Discovery(store)

    def settings(self):
        with self.store.connect() as db:
            stored = value(db, SETTINGS)
        return OutlookSettings.model_validate_json(stored) if stored else OutlookSettings()

    def overview(self):
        settings = self.settings()
        auth = self.auth.status()
        with self.store.connect() as db:
            last = value(db, "outlook_last_success:" + identity(settings.mailbox)) if settings.mailbox else None
            error = value(db, AUTH_ERROR)
        if auth["status"] == "cached" and error:
            auth = {**auth, "status": "needs_sign_in", "error": error}
        now = datetime.now(UTC)
        slot = next(settings.schedule.slots(now, future=True), None) if settings.enabled else None
        return {"settings": settings, "authentication": auth, "last_successful_check": last,
                "next_scheduled_check": iso(slot)}

    def configure(self, settings):
        with run_lock(self.store) as acquired:
            if not acquired:
                raise OutlookError("Discovery is already in progress. Try again when it finishes.")
            previous = self.settings()
            if (settings.mailbox, settings.client_id) != (previous.mailbox, previous.client_id):
                self.auth.disconnect()
            with self.store.connect(write=True) as db:
                put(db, SETTINGS, settings.model_dump_json())
                if (settings.mailbox, settings.client_id) != (previous.mailbox, previous.client_id):
                    db.execute("DELETE FROM settings WHERE key = ?", (AUTH_ERROR,))
                if (settings.enabled, settings.schedule) != (previous.enabled, previous.schedule):
                    put(db, "outlook_schedule_since", timestamp())
        return self.overview()

    def connect(self):
        with run_lock(self.store) as acquired:
            if not acquired:
                raise OutlookError("Discovery is already in progress. Try again when it finishes.")
            self.auth.connect(self.settings())
            with self.store.connect(write=True) as db:
                db.execute("DELETE FROM settings WHERE key = ?", (AUTH_ERROR,))
        return self.overview()

    def disconnect(self):
        with run_lock(self.store) as acquired:
            if not acquired:
                raise OutlookError("Discovery is already in progress. Try again when it finishes.")
            self.auth.disconnect()
            with self.store.connect(write=True) as db:
                db.execute("DELETE FROM settings WHERE key = ?", (AUTH_ERROR,))
        return self.overview()

    def test_connection(self):
        with run_lock(self.store) as acquired:
            if not acquired:
                raise OutlookError("Discovery is already in progress. Try again when it finishes.")
            try:
                self.inbox.test(self.settings())
            except OutlookAuthError as error:
                with self.store.connect(write=True) as db:
                    put(db, AUTH_ERROR, str(error))
                raise
            with self.store.connect(write=True) as db:
                db.execute("DELETE FROM settings WHERE key = ?", (AUTH_ERROR,))
        return self.overview()

    def processed(self, mailbox, kind, identifier):
        with self.store.connect() as db:
            return db.execute("SELECT 1 FROM outlook_processed WHERE mailbox = ? AND kind = ? AND identifier = ?",
                              (mailbox, kind, identifier)).fetchone() is not None

    def mark(self, mailbox, kind, identifier):
        with self.store.connect(write=True) as db:
            db.execute("INSERT OR IGNORE INTO outlook_processed VALUES (?, ?, ?)", (mailbox, kind, identifier))

    def due(self, db, settings, now):
        slot = next(settings.schedule.slots(now), None)
        since = parsed(value(db, "outlook_schedule_since"))
        if slot is None or since and slot < since:
            return None
        key = f"outlook:{slot.astimezone(CENTRAL).isoformat()}"
        if db.execute("SELECT 1 FROM discovery_runs WHERE slot = ?", (key,)).fetchone():
            return None
        last = db.execute("""SELECT started_at FROM discovery_runs WHERE trigger = 'outlook_scheduled'
                             AND status IN ('partial', 'interrupted') ORDER BY id DESC LIMIT 1""").fetchone()
        if last and slot <= parsed(last[0]) and now - parsed(last[0]) < timedelta(minutes=30):
            return None
        return key

    def run(self, *, scheduled=False, now=None, locked=False, reprocess_since=None):
        """Check the mailbox. `locked` means the caller already holds the discovery run lock.

        `reprocess_since` (manual only) rereads messages received since then even if they were processed before.
        Listings already recorded stay deduplicated; the checkpoint never moves backward.
        """
        if scheduled and reprocess_since:
            raise ValueError("Reprocessing is a manual action.")
        cleanup_at = now
        now = now or datetime.now(UTC)
        settings = self.settings()
        if scheduled and (not settings.enabled or settings.schedule.frequency == "disabled"
                          or self.auth.status()["status"] != "cached"):
            return {"status": "disabled", "notices": []}
        with nullcontext(True) if locked else run_lock(self.store) as acquired:
            if not acquired:
                return {"status": "running", "notices": ["Discovery is already in progress."]}
            settings = self.settings()
            mailbox = identity(settings.mailbox)
            trigger = "outlook_scheduled" if scheduled else "outlook_manual"
            with self.store.connect(write=True) as db:
                db.execute("""UPDATE discovery_runs SET status = 'interrupted', finished_at = ?
                              WHERE status = 'running' AND trigger IN ('outlook_manual', 'outlook_scheduled')""",
                           (timestamp(),))
                slot = self.due(db, settings, now) if scheduled and settings.enabled else None
                if scheduled and not slot:
                    return {"status": "up_to_date", "notices": []}
                previous = parsed(value(db, CHECKPOINT + mailbox))
                lower = previous - timedelta(minutes=10) if previous else now - timedelta(hours=settings.lookback_hours)
                if reprocess_since:
                    lower = min(lower, reprocess_since)
                run_id = db.execute("""INSERT INTO discovery_runs (trigger, started_at, status)
                                       VALUES (?, ?, 'running')""", (trigger, now.isoformat())).lastrowid
            summary = RunSummary()
            metrics = dict(emails_checked=0, alerts_identified=0, listings_extracted=0, links_ignored=0,
                           duplicates_skipped=0, outdated_skipped=0, jobs_needing_review=0, emails_already_processed=0,
                           errors=0, listings_enriched=0)
            session = enrichment.Session()
            stats = {}
            jobs = {}
            added = 0
            status = "complete"
            auth_error = None
            try:
                for message in self.inbox.messages(settings, iso(lower), iso(now)):
                    metrics["emails_checked"] += 1
                    message_id = identity(message["id"])
                    received = parsed(str(message.get("receivedDateTime") or "").replace("Z", "+00:00") or None)
                    again = bool(reprocess_since and received and received >= reprocess_since)
                    if not again and self.processed(mailbox, "message", message_id):
                        metrics["emails_already_processed"] += 1
                        continue
                    findings = parse_alert(message, now, stats)
                    if findings:
                        metrics["alerts_identified"] += 1
                    for key, finding in findings:
                        metrics["listings_extracted"] += 1
                        # A later alert can supply original-date evidence even when the first alert could not.
                        listed = identity(f"{key}|{iso(finding.evidence.earliest)}|{iso(finding.evidence.latest)}")
                        outdated = finding.evidence.state(now) == "stale"
                        if self.processed(mailbox, "listing", listed):
                            summary.record(finding, None, outdated=outdated, duplicate=True, added=False)
                            metrics["duplicates_skipped"] += 1
                            continue
                        counts = summary.source(finding.provider)
                        old_duplicate = counts.duplicates + counts.outdated_duplicates
                        # A new bare listing takes the public posting's details before screening and scoring.
                        if finding.draft and not finding.draft.description and not self.store.duplicate(
                                finding.url, draft=finding.draft):
                            finding = enrichment.enrich(self.discovery, session, finding, now)
                        job, new = self.discovery.record(run_id, finding, now=now, summary=summary)
                        self.mark(mailbox, "listing", listed)
                        duplicate = counts.duplicates + counts.outdated_duplicates > old_duplicate
                        metrics["duplicates_skipped"] += duplicate
                        metrics["outdated_skipped"] += outdated and not duplicate
                        added += new
                        if new and job.screening.status != Result.EXCLUDE:
                            jobs[job.id] = job
                            metrics["jobs_needing_review"] += (job.screening.status == Result.REVIEW
                                                               or finding.evidence.state(now) == "unverified")
                    self.mark(mailbox, "message", message_id)
            except OutlookError as error:
                status = "partial"
                metrics["errors"] += 1
                summary.errors.append(str(error))
                if isinstance(error, OutlookAuthError):
                    auth_error = str(error)
            metrics["links_ignored"] = stats.get("links_ignored", 0)
            # Earlier alert jobs still without a description are retried, at most once a day each.
            for job_id in enrichment.backfill(self.discovery, session, now):
                with self.store.connect() as db:
                    jobs[job_id] = self.store.get(db, job_id)
            metrics["listings_enriched"] = session.enriched
            self.discovery.cleanup(now=cleanup_at)
            if jobs:
                with self.store.connect() as db:
                    active = {row[0] for row in db.execute("SELECT id FROM jobs WHERE archived_at IS NULL")}
                fresh = [job for job_id, job in jobs.items() if job_id in active]
                # Evaluation skips jobs without a title, company and description, such as bare alert listings.
                self.discovery.matching.evaluate_saved(fresh)
                summary.strong = strong_matches(self.discovery.matching.recorded(job.id for job in fresh))
            details = {**vars(summary), "sources": {name: asdict(counts) for name, counts in summary.sources.items()},
                       "reasons": dict(summary.reasons), "outlook": metrics}
            with self.store.connect(write=True) as db:
                if auth_error:
                    put(db, AUTH_ERROR, auth_error)
                elif status == "complete":
                    db.execute("DELETE FROM settings WHERE key = ?", (AUTH_ERROR,))
                    put(db, CHECKPOINT + mailbox, iso(max(now, previous)) if previous else iso(now))
                    put(db, "outlook_last_success:" + mailbox, timestamp())
                db.execute("""UPDATE discovery_runs SET slot = ?, finished_at = ?, status = ?, checked = ?, added = ?,
                              notices = ?, summary = ? WHERE id = ?""",
                           (slot if status == "complete" else None, timestamp(), status, metrics["listings_extracted"], added,
                            json.dumps(summary.errors), json.dumps(details), run_id))
                run = self.discovery.run_info(db, db.execute("SELECT * FROM discovery_runs WHERE id = ?", (run_id,)).fetchone())
            return run
