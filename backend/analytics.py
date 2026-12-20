"""Phase 6 reporting. Read-only counts over the owner's real records (sample jobs are excluded).

Rules (PROJECT_SPECIFICATION.md "Reporting"):
- Applications count once, by submission date. Drafts (Saved, Résumé prepared) never count.
- A first screening or later interview counts once per application.
- Every rate shows its numerator, denominator and pending cases; unknowns stay separate.
- Time saved is an estimate from the owner's editable baselines, never a measurement.
- OpenAI spending and TheirStack credits are reported separately.
"""
import re
from datetime import UTC, date, datetime, timedelta
from statistics import median

from pydantic import BaseModel, Field

from .budget import CENTRAL
from .tracking import PRE_SUBMISSION, Tracking, today


SCREENING_OR_LATER = {"phone_screening", "assessment", "technical_interview", "final_interview",
                      "offer_received", "offer_accepted"}
HUMAN_RESPONSE = {"recruiter_contacted", "phone_screening", "assessment", "technical_interview", "final_interview",
                  "offer_received", "offer_accepted"}   # A rejection is often automated, so it is not a human response.
CLOSED = {"rejected", "withdrawn", "no_response", "offer_accepted"}
SALARY_BINS = [(None, 11_000_000, "Under $110k"), (11_000_000, 12_000_000, "$110k–$120k"),
               (12_000_000, 14_000_000, "$120k–$140k"), (14_000_000, 16_000_000, "$140k–$160k"),
               (16_000_000, None, "$160k and above")]
BASELINES_KEY = "analytics_baselines"
SMALL_SAMPLE = 20


class Baselines(BaseModel):
    """Minutes the owner estimates each task took before Nova."""
    screen_job: int = Field(default=10, ge=0, le=600)
    resume: int = Field(default=60, ge=0, le=600)
    cover_letter: int = Field(default=30, ge=0, le=600)
    interview_prep: int = Field(default=45, ge=0, le=600)


class Filters(BaseModel):
    start: date | None = None
    end: date | None = None
    family: str = ""
    source: str = ""
    band: str = ""


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {"and", "of", "the", "senior", "sr", "staff", "lead", "ii", "iii"}


def family_of(title: str, roles: list[str]) -> str:
    title_words = words(title)
    for role in roles:
        if words(role) and words(role) <= title_words:
            return role
    best = max(roles, key=lambda role: len(words(role) & title_words), default="")
    return best if best and len(words(best) & title_words) >= 2 else "Other"


def central_day(stamp: str) -> str:
    """The Central calendar day of a stored UTC timestamp, so evening records count on the owner's day."""
    moment = datetime.fromisoformat(stamp)
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(CENTRAL).date().isoformat()


def rate(numerator: int, denominator: int, pending: int = 0) -> dict:
    return {"numerator": numerator, "denominator": denominator, "pending": pending,
            "percent": round(100 * numerator / denominator) if denominator else None}


class Analytics:
    def __init__(self, store, matching, tracking: Tracking, roles=lambda: []):
        self.store, self.matching, self.tracking, self.roles = store, matching, tracking, roles

    def baselines(self) -> Baselines:
        with self.store.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (BASELINES_KEY,)).fetchone()
        return Baselines.model_validate_json(row["value"]) if row else Baselines()

    def set_baselines(self, baselines: Baselines) -> Baselines:
        with self.store.connect(write=True) as db:
            db.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                       (BASELINES_KEY, baselines.model_dump_json()))
        return baselines

    def report(self, filters: Filters) -> dict:
        end = filters.end or today()
        start = filters.start or end - timedelta(days=89)
        if start > end:
            raise ValueError("The start date must be on or before the end date.")
        lo, hi = start.isoformat(), end.isoformat()
        jobs, _ = self.store.dashboard(include_archived=True)
        jobs = [job for job in jobs if not job.synthetic]
        summaries = self.matching.summaries(jobs)
        roles = list(self.roles())
        with self.store.connect() as db:
            sources = {}
            for row in db.execute("""SELECT job_id, provider FROM discovery_sources WHERE job_id IS NOT NULL
                    ORDER BY run_id, rowid"""):
                sources.setdefault(row["job_id"], row["provider"])
            documents = db.execute("""SELECT COALESCE(j.merged_into, d.job_id) AS job_id, d.kind, MIN(r.approved_at) AS exported FROM documents d
                JOIN jobs j ON j.id = d.job_id JOIN document_revisions r ON r.document_id = d.id WHERE r.file_path IS NOT NULL
                GROUP BY d.id""").fetchall()
            preps = db.execute("""SELECT COALESCE(j.merged_into, a.job_id) AS job_id, p.created_at FROM interview_prep p
                JOIN applications a ON a.id = p.application_id JOIN jobs j ON j.id = a.job_id""").fetchall()
            usage = db.execute("""SELECT COALESCE(SUM(COALESCE(actual_cents, reserved_cents)), 0) AS cents,
                SUM(actual_cents IS NULL) AS open, COUNT(*) AS attempts FROM usage
                WHERE central_day BETWEEN ? AND ?""", (lo, hi)).fetchone()
            charges = [row["charged"] for row in db.execute("SELECT recorded_at, charged FROM provider_credits")
                       if lo <= central_day(row["recorded_at"]) <= hi]

        def attributes(job) -> dict:
            summary = summaries.get(job.id)
            return {"family": family_of(job.title, roles), "source": sources.get(job.id, "Manual entry"),
                    "band": summary.band if summary else "Not evaluated"}

        info = {job.id: attributes(job) for job in jobs}
        selected = {job.id for job in jobs if all(
            not wanted or info[job.id][key] == wanted
            for key, wanted in (("family", filters.family), ("source", filters.source), ("band", filters.band)))}
        options = {key: sorted({value[key] for value in info.values()}) for key in ("family", "source", "band")}

        # Applications: the cohort is every application submitted within the dates.
        applications = [app for app in self.tracking.overview()["applications"]
                        if app["job_id"] in selected and app["submitted_on"] and lo <= app["submitted_on"] <= hi]
        drafts = sum(1 for app in self.tracking.overview()["applications"]
                     if app["job_id"] in selected and not app["submitted_on"] and app["stage"] in PRE_SUBMISSION)
        interviewed = responded = rejected = pending = 0
        response_days = []
        for app in applications:
            live = [event for event in app["events"] if not event["removed_at"]]
            stages = {event["stage"] for event in live}
            interviewed += bool(stages & SCREENING_OR_LATER)
            rejected += "rejected" in stages
            if not stages & (HUMAN_RESPONSE | CLOSED):
                pending += 1
            # A scheduled interview is known from the day it was recorded, so use the earlier of the two dates.
            answers = [min(event["occurred_on"], central_day(event["recorded_at"])) for event in live
                       if event["stage"] in HUMAN_RESPONSE]
            if answers:
                responded += 1
                response_days.append(max(0, (date.fromisoformat(min(answers))
                                             - date.fromisoformat(app["submitted_on"])).days))
        submitted = len(applications)
        weeks: dict[str, int] = {}
        for app in applications:
            day = date.fromisoformat(app["submitted_on"])
            monday = (day - timedelta(days=day.weekday())).isoformat()
            weeks[monday] = weeks.get(monday, 0) + 1
        oldest = min((app["submitted_on"] for app in applications), default=None)
        statuses: dict[str, int] = {}
        for app in applications:
            statuses[app["label"]] = statuses.get(app["label"], 0) + 1

        # Postings first seen within the dates.
        seen = [job for job in jobs if job.id in selected and lo <= central_day(job.first_seen) <= hi]
        bins = {label: 0 for *_, label in SALARY_BINS}
        unknown_pay = 0
        for job in seen:
            if job.salary_min is None and job.salary_max is None:
                unknown_pay += 1
                continue
            middle = ((job.salary_min or job.salary_max) + (job.salary_max or job.salary_min)) / 2
            for low, high, label in SALARY_BINS:
                if (low is None or middle >= low) and (high is None or middle < high):
                    bins[label] += 1
                    break

        baselines = self.baselines()
        counted = {
            "screen_job": len(seen),
            "resume": sum(1 for row in documents if row["kind"] == "resume" and row["job_id"] in selected
                          and row["exported"] and lo <= central_day(row["exported"]) <= hi),
            "cover_letter": sum(1 for row in documents if row["kind"] == "cover_letter" and row["job_id"] in selected
                                and row["exported"] and lo <= central_day(row["exported"]) <= hi),
            "interview_prep": sum(1 for row in preps if row["job_id"] in selected and lo <= central_day(row["created_at"]) <= hi),
        }
        minutes = sum(counted[key] * getattr(baselines, key) for key in counted)

        return {
            "start": lo, "end": hi, "filters": filters.model_dump(mode="json"), "options": options,
            "applications": {
                "submitted": submitted, "not_yet_submitted": drafts,
                "oldest_submission_days": (end - date.fromisoformat(oldest)).days if oldest else None,
                "interview_rate": rate(interviewed, submitted, pending),
                "response_rate": rate(responded, submitted, pending),
                "rejection_rate": rate(rejected, submitted, pending),
                "days_to_first_response": {"median": median(response_days) if response_days else None,
                                           "count": len(response_days), "without_response": submitted - len(response_days)},
                "by_week": [{"week": week, "count": count} for week, count in sorted(weeks.items())],
                "statuses": [{"label": label, "count": count} for label, count in sorted(statuses.items())],
                "small_sample": submitted < SMALL_SAMPLE,
            },
            "postings": {"seen": len(seen), "salary": [{"label": label, "count": count} for label, count in bins.items()],
                         "salary_unknown": unknown_pay},
            "time_saved": {"counts": counted, "baselines": baselines.model_dump(), "minutes": minutes},
            "costs": {"openai_cents": usage["cents"], "openai_attempts": usage["attempts"],
                      "openai_unreconciled": usage["open"] or 0,
                      "theirstack_credits": sum(charges), "theirstack_requests": len(charges)},
        }
