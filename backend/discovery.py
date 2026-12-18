"""Public discovery orchestration shared by the dashboard and the Windows runner."""
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4

from pydantic import BaseModel, Field

from .budget import CENTRAL
from .discovery_web import MAX_CENTS, WebSearch
from .evaluation import Matching
from .job_urls import Board, board_for
from .posting_extraction import PostingExtractor, board_data, date_value, expired, normalize_job
from .public_fetch import https_parts, RetrievalError
from .screening import JobInput, Result, screen
from .store import Store, timestamp


ROLES = ("Applied AI Engineer", "Python Backend Engineer", "AI Automation Engineer",
         "Enterprise Integration Engineer", "Data Engineer", "Data Platform Engineer", "Technical Lead")
FEED_TITLE = re.compile(r"\b(ai|llm|python|back.?end|integration|data|technical lead|software engineer)\b", re.I)
SEARCH_LIMIT = 8
FEED_LIMIT = 12


class Feed(BaseModel):
    provider: str = "Greenhouse"
    board: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")

    def endpoint(self) -> str:
        if self.provider == "Greenhouse":
            return f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs?content=true"
        if self.provider == "Ashby":
            return f"https://api.ashbyhq.com/posting-api/job-board/{self.board}?includeCompensation=true"
        raise ValueError("Choose Greenhouse or Ashby for employer feeds.")


class DiscoverySettings(BaseModel):
    feeds: list[Feed] = Field(default_factory=list, max_length=6)
    paid_search: bool = False
    keep_for_writing_cents: int = Field(default=20, ge=0, le=100)
    keep_for_afternoon_cents: int = Field(default=MAX_CENTS, ge=0, le=100)


@dataclass
class Finding:
    url: str
    provider: str
    availability: str
    draft: JobInput | None = None
    notes: tuple[str, ...] = ()


@contextmanager
def run_lock(store: Store):
    # Tied to the open file handle, so a terminated runner never leaves a stale lock.
    with open(store.path.with_suffix(".discovery.lock"), "a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def latest_slot(now: datetime, mode: str) -> datetime:
    """The most recent due run. Active runs at 8:30 and 16:30 Central; passive runs weekly on Monday at 8:30."""
    local = now.astimezone(CENTRAL)
    for offset in range(8):
        day = local - timedelta(days=offset)
        for hour in (16, 8):
            if mode == "passive" and (hour != 8 or day.weekday() != 0):
                continue
            planned = day.replace(hour=hour, minute=30, second=0, microsecond=0)
            if planned <= local:
                return planned
    raise AssertionError("A due slot always exists within eight days.")


def freshness(draft: JobInput, now: datetime):
    return (now.astimezone(CENTRAL).date() - draft.posted_at).days if draft.posted_at else 9999


class Discovery:
    def __init__(self, store: Store, matching=None, extractor=None, web=None):
        self.store = store
        self.matching = matching or Matching(store)
        self.extractor = extractor or PostingExtractor()
        self.web = web or WebSearch(self.matching.budget)

    def settings(self) -> DiscoverySettings:
        with self.store.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key = 'discovery'").fetchone()
        return DiscoverySettings.model_validate_json(row[0]) if row else DiscoverySettings()

    def configure(self, settings: DiscoverySettings):
        for feed in settings.feeds:
            feed.endpoint()
        if len({(f.provider, f.board.lower()) for f in settings.feeds}) != len(settings.feeds):
            raise ValueError("List each employer feed once.")
        with self.store.connect(write=True) as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES ('discovery', ?)", (settings.model_dump_json(),))
        return settings

    @staticmethod
    def run_info(row):
        if row is None:
            return None
        result = dict(row)
        result["notices"] = json.loads(result["notices"])
        result["search_usage"] = json.loads(result["search_usage"]) if result["search_usage"] else None
        return result

    def overview(self):
        config = self.settings()
        with self.store.connect() as db:
            run = db.execute("SELECT * FROM discovery_runs ORDER BY id DESC LIMIT 1").fetchone()
            review = [dict(row) for row in db.execute("""SELECT s.url, s.provider, s.notes, s.availability
                FROM discovery_sources s WHERE s.availability = 'review' AND s.run_id = (
                    SELECT MAX(last.run_id) FROM discovery_sources last
                    WHERE last.url = s.url AND last.provider = s.provider)
                ORDER BY s.run_id DESC, s.url LIMIT 20""")]
        for item in review:
            item["notes"] = json.loads(item["notes"])
        return {"settings": config, "last_run": self.run_info(run), "review": review}

    def sources(self, job_id):
        with self.store.connect() as db:
            return [{**dict(row), "notes": json.loads(row["notes"])} for row in db.execute("""
                SELECT s.url, s.provider, s.employer_url, s.availability, s.notes, r.started_at
                FROM discovery_sources s JOIN discovery_runs r ON s.run_id = r.id
                WHERE s.job_id = ? AND s.run_id = (SELECT MAX(latest.run_id) FROM discovery_sources latest
                   WHERE latest.job_id = s.job_id AND latest.url = s.url AND latest.provider = s.provider)
                ORDER BY r.id DESC, s.url""", (job_id,))]

    def feed_findings(self, feed: Feed, now: datetime):
        try:
            payload = json.loads(self.extractor.transport.get(feed.endpoint()).text)
            jobs = payload["jobs"]
            if not isinstance(jobs, list):
                raise ValueError()
        except (KeyError, TypeError, ValueError) as error:
            raise RetrievalError("Employer feed could not be read.") from error
        if feed.provider == "Greenhouse":
            company = next((item.get("company_name") for item in jobs if isinstance(item, dict)
                            and item.get("company_name")), None)
            if not company and jobs:
                try:
                    response = self.extractor.transport.get(feed.endpoint().split("/jobs?")[0])
                    company = json.loads(response.text).get("name")
                except (ValueError, AttributeError):
                    company = None
        else:
            company = payload.get("name")
        candidates = []
        for raw in jobs:
            if not isinstance(raw, dict) or raw.get("isListed") is False:
                continue
            title = raw.get("title")
            if not isinstance(title, str) or not FEED_TITLE.search(title):
                continue
            if feed.provider == "Greenhouse":
                posting = str(raw.get("id"))
                if not re.fullmatch(r"[0-9]+", posting):
                    continue
                board = Board(feed.provider, feed.board, posting)
                url = f"https://job-boards.greenhouse.io/{feed.board}/jobs/{posting}"
                data = board_data(board, raw)
            else:
                url = raw.get("jobUrl")
                board = board_for(url) if isinstance(url, str) else None
                if not board or (board.provider, board.board.casefold()) != ("Ashby", feed.board.casefold()):
                    continue
                try:
                    https_parts(url)
                except RetrievalError:
                    continue
                data = board_data(board, {"jobs": [raw]})
            data["company"] = data.get("company") or company
            candidates.append((url, data))
        candidates.sort(key=lambda pair: str(date_value(pair[1].get("posted")) or ""), reverse=True)
        provider = f"{feed.provider} employer feed"
        for url, data in candidates[:FEED_LIMIT]:
            if expired(data.get("deadline")):
                yield Finding(url, provider, "expired", notes=("The employer application deadline passed.",))
                continue
            try:
                draft, warnings = normalize_job(url, data)
            except ValueError:
                yield Finding(url, provider, "review", notes=("Employer data could not be read. Paste the posting text.",))
                continue
            if draft.title and draft.description and draft.company:
                yield Finding(url, provider, "verified", draft, tuple(warnings))
            else:
                yield Finding(url, provider, "review", notes=("The employer feed did not provide complete posting evidence.",))

    def web_finding(self, url):
        try:
            parts = https_parts(url)
            if not parts.query and parts.path.strip("/").lower() in {"", "search", "jobs", "careers", "job"}:
                raise RetrievalError("Search provided a general page. Paste an individual posting instead.")
            draft, warnings, provider = self.extractor.retrieve(url, discovery=True)
            if not (draft.company and draft.title and draft.description):
                raise RetrievalError("Posting evidence was incomplete. Paste the original description for review.")
            return Finding(url, f"Web search · {provider}", "verified", draft, tuple(warnings))
        except (RetrievalError, ValueError) as error:
            status = "expired" if isinstance(error, RetrievalError) and error.status in (404, 410) else "review"
            return Finding(url, "Web search", status, notes=(str(error) if isinstance(error, RetrievalError)
                                                             else "Posting data could not be read.",))

    def record(self, run_id, finding, attempt=None):
        draft = finding.draft
        employer = str(draft.url) if draft and draft.url else None
        with self.store.connect(write=True) as db:
            job_id = self.store.duplicate_in(db, finding.url)
            if not job_id and employer:
                job_id = self.store.duplicate_in(db, employer)
            added = bool(not job_id and draft)
            if added:
                job_id = str(uuid4())
                self.store.insert(db, job_id, draft)
            notes = list(finding.notes)
            if job_id and draft and not added:
                current = self.store.get(db, job_id)
                # Preserve edits to a manually added job. Refresh only Nova's own retrieved copy.
                managed = db.execute("SELECT 1 FROM discovery_sources WHERE job_id = ? AND availability = 'verified'",
                                     (job_id,)).fetchone()
                content = set(JobInput.model_fields) - {"verified_at"}
                changed = current.model_dump(include=content) != draft.model_dump(include=content)
                if (changed and managed and current.verified_at
                        and not any(event.action == "updated" for event in current.history)):
                    rules = screen(draft)
                    if current.restored and rules != current.screening:
                        # The owner restored this job against earlier screening evidence. Never replace that
                        # reviewed copy silently. Keep the new snapshot with the source for comparison.
                        notes.append("The source changed after you restored this job. Nova kept the copy you "
                                     "reviewed. Use Edit posting to compare and update it.")
                    else:
                        db.execute("UPDATE jobs SET snapshot = ?, screening = ? WHERE id = ?",
                                   (draft.model_dump_json(), rules.model_dump_json(), job_id))
            db.execute("INSERT OR IGNORE INTO discovery_sources VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (run_id, finding.url, finding.provider, job_id, employer, finding.availability,
                        draft.model_dump_json() if draft else None, json.dumps(notes), attempt))
            return self.store.get(db, job_id) if job_id and draft else None, added

    def run(self, *, scheduled=False, now=None):
        now = now or datetime.now(UTC)
        with run_lock(self.store) as acquired:
            if not acquired:
                return {"status": "running", "notices": ["A discovery run is already in progress."]}
            config = self.settings()
            if not (config.feeds or config.paid_search):
                return {"status": "disabled", "notices": ["Configure a discovery source in Settings first."]}
            slot = None
            trigger = "manual"
            with self.store.connect(write=True) as db:
                row = db.execute("SELECT value FROM settings WHERE key = 'mode'").fetchone()
                # A missing preference falls back to the less frequent, lower-cost passive schedule.
                mode = row[0] if row and row[0] in ("active", "passive") else "passive"
                if scheduled:
                    due = latest_slot(now, mode)
                    # Only the latest due slot may run after downtime, with no backlog replay.
                    slot = due.isoformat()
                    if db.execute("SELECT 1 FROM discovery_runs WHERE slot = ? AND status != 'running'", (slot,)).fetchone():
                        return {"status": "up_to_date"}
                    trigger = (("weekly" if mode == "passive" else "morning" if due.hour == 8 else "afternoon")
                               if now - due < timedelta(minutes=30) else "catch_up")
                db.execute("""UPDATE discovery_runs SET slot = NULL, status = 'interrupted', finished_at = ?,
                       notices = '["The previous run stopped before it could finish."]' WHERE status = 'running'""",
                           (timestamp(),))
                run_id = db.execute("INSERT INTO discovery_runs (slot, trigger, started_at, status) VALUES (?, ?, ?, 'running')",
                                    (slot, trigger, now.astimezone(UTC).isoformat())).lastrowid
            added = checked = 0
            notices = []
            findings = []
            audit = {}
            finished = False
            try:
                for feed in config.feeds:
                    try:
                        findings.extend(self.feed_findings(feed, now))
                    except RetrievalError:
                        notices.append(f"{feed.provider} feed {feed.board} could not be checked.")
                if config.paid_search:
                    offset = (run_id - 1) * 2 % len(ROLES)
                    roles = (ROLES + ROLES)[offset:offset + 2]
                    day_floor = config.keep_for_writing_cents
                    if mode == "active" and now.astimezone(CENTRAL).time() < time(16, 30):
                        day_floor += config.keep_for_afternoon_cents
                    search = self.web.search(roles, day_floor=day_floor, month_floor=config.keep_for_writing_cents, now=now)
                    audit = search.usage
                    with self.store.connect(write=True) as db:
                        db.execute("UPDATE discovery_runs SET search_usage = ? WHERE id = ?", (json.dumps(audit), run_id))
                    if search.notice:
                        notices.append(search.notice)
                    findings.extend(self.web_finding(url) for url in search.urls[:SEARCH_LIMIT])
                if any(f.availability == "review" for f in findings):
                    notices.append("Some links could not be verified. See Settings → Discovery for manual review.")
                jobs = {}
                for finding in findings:
                    attempt = audit.get("attempt_id") if finding.provider.startswith("Web search") else None
                    job, new = self.record(run_id, finding, attempt)
                    checked += 1
                    added += new
                    if job and job.screening.status != Result.EXCLUDE:
                        jobs[job.id] = job
                ordered = sorted(jobs.values(), key=lambda job: (freshness(job, now), job.id))
                self.matching.evaluate_saved(ordered)
                finished = True
            finally:
                with self.store.connect(write=True) as db:
                    status = ("partial" if notices else "complete") if finished else "interrupted"
                    db.execute("""UPDATE discovery_runs SET finished_at = ?, status = ?, checked = ?, added = ?,
                                  notices = ? WHERE id = ?""",
                               (timestamp(), status, checked, added, json.dumps(notices), run_id))
                    result = db.execute("SELECT * FROM discovery_runs WHERE id = ?", (run_id,)).fetchone()
            return self.run_info(result)
