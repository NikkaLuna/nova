"""Phase 5 application tracking: status timeline, contacts and salary notes, frozen submitted documents, follow-ups.

Only the owner changes an application. Nova never infers an outcome, and saving or preparing a résumé never counts
as applying. Corrections mark events removed instead of deleting them, so dates are never lost.
"""
import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from pydantic import BaseModel, Field

from .budget import CENTRAL
from .migrations import STAGES
from .store import Store, timestamp


LABELS = {
    "saved": "Saved", "resume_prepared": "Résumé prepared", "applied": "Applied",
    "recruiter_contacted": "Recruiter contacted", "phone_screening": "Phone screening", "assessment": "Assessment",
    "technical_interview": "Technical interview", "final_interview": "Final interview",
    "offer_received": "Offer received", "rejected": "Rejected", "withdrawn": "Withdrawn",
    "no_response": "No response", "offer_accepted": "Offer accepted",
}
PRE_SUBMISSION = {"saved", "resume_prepared"}
INTERVIEWS = {"phone_screening", "assessment", "technical_interview", "final_interview"}
# Stages that mean the employer answered, which closes Nova's automatic "follow up" reminder.
RESPONSES = {"recruiter_contacted", *INTERVIEWS, "offer_received", "rejected", "offer_accepted"}
FOLLOW_UP_DAYS = 7


def today() -> date:
    return datetime.now(UTC).astimezone(CENTRAL).date()


class StageChange(BaseModel):
    stage: str
    occurred_on: date
    note: str = Field(default="", max_length=2000)


class EventCorrection(BaseModel):
    occurred_on: date
    note: str = Field(default="", max_length=2000)


class Details(BaseModel):
    contacts: str = Field(default="", max_length=4000)
    salary_notes: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=8000)


class NewReminder(BaseModel):
    due_on: date
    note: str = Field(min_length=1, max_length=300)


class ReminderAction(BaseModel):
    action: str
    until: date | None = None


def check_stage(change: StageChange):
    if change.stage not in STAGES:
        raise ValueError("Choose one of Nova's application statuses.")
    if change.stage not in INTERVIEWS and change.occurred_on > today():
        raise ValueError("Only interviews and assessments can be dated in the future.")


class Tracking:
    def __init__(self, store: Store, documents_root=None):
        self.store = store
        self.documents_root = documents_root

    # Reading
    def overview(self) -> dict:
        with self.store.connect() as db:
            applications = [self._view(db, row) for row in
                            db.execute("SELECT * FROM applications ORDER BY updated_at DESC, id")]
        now = today().isoformat()
        follow_ups = [dict(reminder, title=app["title"], company=app["company"], job_id=app["job_id"])
                      for app in applications for reminder in app["reminders"] if reminder["due"]]
        interviews = sorted(
            (dict(event, application_id=app["id"], job_id=app["job_id"], title=app["title"], company=app["company"],
                  label=LABELS[event["stage"]], upcoming=event["occurred_on"] >= now)
             for app in applications for event in app["events"]
             if event["stage"] in INTERVIEWS and not event["removed_at"]),
            key=lambda event: event["occurred_on"])
        return {"applications": applications, "follow_ups": sorted(follow_ups, key=lambda r: r["due_on"]),
                "interviews": interviews, "stages": [{"id": stage, "label": LABELS[stage]} for stage in STAGES]}

    def by_job(self) -> dict[str, dict]:
        """The current stage of each tracked job, for the dashboard."""
        return {app["job_id"]: {"id": app["id"], "stage": app["stage"], "label": LABELS[app["stage"]],
                                "submitted_on": app["submitted_on"]}
                for app in self.overview()["applications"]}

    def get(self, application_id: str) -> dict:
        with self.store.connect() as db:
            return self._view(db, self._row(db, application_id))

    @staticmethod
    def _row(db, application_id):
        row = db.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone()
        if row is None:
            raise KeyError(application_id)
        return row

    def _view(self, db, row) -> dict:
        events = [dict(event) for event in db.execute(
            "SELECT * FROM application_events WHERE application_id = ? ORDER BY occurred_on, id", (row["id"],))]
        live = [event for event in events if not event["removed_at"]]
        applied = [event["occurred_on"] for event in live if event["stage"] not in PRE_SUBMISSION
                   and event["stage"] != "withdrawn"]
        # A submission needs an "applied" event; later stages alone (a corrected or skipped history) also imply it.
        submitted_on = min(applied) if applied else None
        now = today().isoformat()
        reminders = [{**dict(reminder), "due": reminder["state"] == "open"
                      and max(reminder["due_on"], reminder["snoozed_until"] or "") <= now}
                     for reminder in db.execute("SELECT * FROM reminders WHERE application_id = ? ORDER BY due_on, id",
                                                (row["id"],))]
        prep = db.execute("SELECT * FROM interview_prep WHERE application_id = ? ORDER BY id DESC LIMIT 1",
                          (row["id"],)).fetchone()
        snapshot = json.loads(row["posting_snapshot"])
        stage = live[-1]["stage"] if live else "saved"
        canonical = db.execute("SELECT COALESCE(merged_into, id) FROM jobs WHERE id = ?", (row["job_id"],)).fetchone()[0]
        return {
            "id": row["id"], "job_id": canonical, "title": snapshot.get("title") or "Untitled posting",
            "company": snapshot.get("company") or "Company unknown", "url": snapshot.get("url"),
            "created_at": row["created_at"], "updated_at": row["updated_at"], "stage": stage, "label": LABELS[stage],
            "submitted_on": submitted_on, "frozen_score": row["frozen_score"], "contacts": row["contacts"],
            "salary_notes": row["salary_notes"], "notes": row["notes"], "posting_snapshot": snapshot,
            "submitted_documents": json.loads(row["submitted_documents"]),
            "events": [{**event, "label": LABELS[event["stage"]]} for event in events],
            "reminders": reminders,
            "prep": {**json.loads(prep["content"]), "origin": prep["origin"], "created_at": prep["created_at"]}
            if prep else None,
        }

    # Changes, all made only by the owner
    def start(self, job_id: str, change: StageChange, score: int | None = None) -> dict:
        check_stage(change)
        with self.store.connect(write=True) as db:
            job = self.store.get(db, job_id)
            if job.synthetic:
                raise ValueError("Sample jobs cannot be tracked as applications.")
            if db.execute("SELECT 1 FROM applications WHERE job_id = ?", (job_id,)).fetchone():
                raise ValueError("This job is already tracked in Applications.")
            application_id = str(uuid4())
            snapshot = job.model_dump_json(include={"title", "company", "url", "description", "workplace", "texas",
                                                    "employment", "salary_min", "salary_max", "posted_at", "details"})
            db.execute("""INSERT INTO applications (id, job_id, created_at, posting_snapshot, frozen_score, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)""", (application_id, job_id, timestamp(), snapshot, score, timestamp()))
            self._add_event(db, application_id, job_id, change)
            self.store.record(db, job_id, "tracked", f"Application started: {LABELS[change.stage]}")
            return self._view(db, self._row(db, application_id))

    def add_event(self, application_id: str, change: StageChange) -> dict:
        check_stage(change)
        with self.store.connect(write=True) as db:
            row = self._row(db, application_id)
            self._add_event(db, application_id, row["job_id"], change)
            return self._view(db, self._row(db, application_id))

    def _add_event(self, db, application_id, job_id, change: StageChange):
        db.execute("""INSERT INTO application_events (application_id, stage, occurred_on, note, recorded_at)
            VALUES (?, ?, ?, ?, ?)""", (application_id, change.stage, change.occurred_on.isoformat(),
                                        change.note.strip(), timestamp()))
        if change.stage not in PRE_SUBMISSION and change.stage != "withdrawn":
            self._freeze_documents(db, application_id, job_id)
        if change.stage == "applied" and not db.execute(
                "SELECT 1 FROM reminders WHERE application_id = ? AND origin = 'auto'", (application_id,)).fetchone():
            due = change.occurred_on + timedelta(days=FOLLOW_UP_DAYS)
            db.execute("""INSERT INTO reminders (application_id, due_on, note, origin, state, updated_at)
                VALUES (?, ?, 'Follow up if you have not heard back', 'auto', 'open', ?)""",
                       (application_id, due.isoformat(), timestamp()))
        if change.stage in RESPONSES:
            db.execute("""UPDATE reminders SET state = 'done', updated_at = ?
                WHERE application_id = ? AND origin = 'auto' AND state = 'open'""", (timestamp(), application_id))
        self._touch(db, application_id)

    def _freeze_documents(self, db, application_id, job_id):
        """Record the exact exported files at submission. Later edits make new revisions and never change these."""
        if json.loads(self._row(db, application_id)["submitted_documents"]):
            return
        frozen = []
        for row in db.execute("""SELECT d.kind, r.id, r.revision, r.file_path, r.sha256 FROM documents d
                JOIN document_revisions r ON r.document_id = d.id
                WHERE d.job_id = ? AND r.file_path IS NOT NULL
                AND r.revision = (SELECT MAX(revision) FROM document_revisions
                                  WHERE document_id = d.id AND file_path IS NOT NULL)
                ORDER BY d.kind""", (job_id,)):
            frozen.append({"kind": row["kind"], "revision_id": row["id"], "revision": row["revision"],
                           "file": row["file_path"].split("/")[-1], "sha256": row["sha256"]})
        if frozen:
            db.execute("UPDATE applications SET submitted_documents = ? WHERE id = ?",
                       (json.dumps(frozen), application_id))

    def correct_event(self, application_id: str, event_id: int, correction: EventCorrection) -> dict:
        with self.store.connect(write=True) as db:
            event = self._event(db, application_id, event_id)
            check_stage(StageChange(stage=event["stage"], occurred_on=correction.occurred_on))
            db.execute("UPDATE application_events SET occurred_on = ?, note = ? WHERE id = ?",
                       (correction.occurred_on.isoformat(), correction.note.strip(), event_id))
            self._touch(db, application_id)
            return self._view(db, self._row(db, application_id))

    def remove_event(self, application_id: str, event_id: int) -> dict:
        with self.store.connect(write=True) as db:
            self._event(db, application_id, event_id)
            remaining = db.execute("""SELECT COUNT(*) FROM application_events
                WHERE application_id = ? AND removed_at IS NULL""", (application_id,)).fetchone()[0]
            if remaining <= 1:
                raise ValueError("An application keeps at least one status. Add the correct one first.")
            db.execute("UPDATE application_events SET removed_at = ? WHERE id = ?", (timestamp(), event_id))
            self._touch(db, application_id)
            return self._view(db, self._row(db, application_id))

    @staticmethod
    def _event(db, application_id, event_id):
        event = db.execute("""SELECT * FROM application_events WHERE id = ? AND application_id = ?
            AND removed_at IS NULL""", (event_id, application_id)).fetchone()
        if event is None:
            raise KeyError(event_id)
        return event

    def update_details(self, application_id: str, details: Details) -> dict:
        with self.store.connect(write=True) as db:
            self._row(db, application_id)
            db.execute("UPDATE applications SET contacts = ?, salary_notes = ?, notes = ? WHERE id = ?",
                       (details.contacts.strip(), details.salary_notes.strip(), details.notes.strip(), application_id))
            self._touch(db, application_id)
            return self._view(db, self._row(db, application_id))

    def add_reminder(self, application_id: str, reminder: NewReminder) -> dict:
        with self.store.connect(write=True) as db:
            self._row(db, application_id)
            db.execute("""INSERT INTO reminders (application_id, due_on, note, origin, state, updated_at)
                VALUES (?, ?, ?, 'manual', 'open', ?)""",
                       (application_id, reminder.due_on.isoformat(), reminder.note.strip(), timestamp()))
            return self._view(db, self._row(db, application_id))

    def act_on_reminder(self, reminder_id: int, action: ReminderAction) -> dict:
        with self.store.connect(write=True) as db:
            reminder = db.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            if reminder is None:
                raise KeyError(reminder_id)
            if action.action == "snooze":
                until = action.until or today() + timedelta(days=3)
                if until <= today():
                    raise ValueError("Snooze until a later date.")
                values = ("open", until.isoformat())
            elif action.action in ("done", "dismiss"):
                values = ("done" if action.action == "done" else "dismissed", reminder["snoozed_until"])
            elif action.action == "reopen":
                values = ("open", None)
            else:
                raise ValueError("Unknown follow-up action.")
            db.execute("UPDATE reminders SET state = ?, snoozed_until = ?, updated_at = ? WHERE id = ?",
                       (*values, timestamp(), reminder_id))
            return self._view(db, self._row(db, reminder["application_id"]))

    def save_prep(self, application_id: str, content: dict, origin: str) -> dict:
        with self.store.connect(write=True) as db:
            self._row(db, application_id)
            db.execute("INSERT INTO interview_prep (application_id, content, origin, created_at) VALUES (?, ?, ?, ?)",
                       (application_id, json.dumps(content), origin, timestamp()))
            return self._view(db, self._row(db, application_id))

    def submitted_file(self, application_id: str, revision_id: int):
        with self.store.connect() as db:
            frozen = json.loads(self._row(db, application_id)["submitted_documents"])
            if not any(item["revision_id"] == revision_id for item in frozen):
                raise KeyError(revision_id)
            row = db.execute("SELECT file_path, sha256 FROM document_revisions WHERE id = ?", (revision_id,)).fetchone()
        return row["file_path"], row["sha256"]

    @staticmethod
    def _touch(db, application_id):
        db.execute("UPDATE applications SET updated_at = ? WHERE id = ?", (timestamp(), application_id))
