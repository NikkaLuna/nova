"""Discovery orchestration shared by the dashboard and the Windows runner.

Sources: TheirStack (primary, Phase 4B), employer boards Nova finds automatically from TheirStack results,
optional manual boards (Advanced Settings) and optional OpenAI web search. Every source row records the
evidence interval for the posting's original publication (see freshness.py). A finding known to be older
than 48 hours never becomes a job; one whose age cannot be established is kept as freshness-unverified.
"""
import json
import os
import re
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from . import freshness, geography
from .budget import CENTRAL, periods
from .discovery_schedule import DiscoverySchedule
from .discovery_summary import OUTDATED_NOTE, RunSummary, run_details, strong_matches
from .discovery_web import MAX_CENTS, WebSearch
from .evaluation import Matching
from .job_urls import Board, board_for
from .posting_extraction import PostingExtractor, board_data, expired, normalize_job
from .public_fetch import https_parts, RetrievalError
from .roles import RolePreferences, role_tier, upgraded
from .screening import JobInput, Result, screen
from .store import Store, timestamp
from .theirstack import TheirStack, TheirStackError, job_data, search_body


# Free employer boards also keep nearby titles. Nova then ranks them by the work they describe.
FEED_TITLE = re.compile(r"\b(ai|llm|python|back.?end|integration|software engineer)\b", re.I)
SECONDARY_SHARE = 5     # One credit in five may go to secondary roles.
SEARCH_LIMIT = 8
FEED_LIMIT = 12
AUTO_BOARD_MAX = 300
BOARDS_PER_RUN = 40
THEIRSTACK_GAP = timedelta(minutes=60)
SEEN_DAYS = 4
LIMITATIONS = [
    "TheirStack posting dates are day-only with an undocumented timezone, so Nova counts from the earliest "
    "plausible time (00:00 at UTC+14). Some postings from the previous day will show as unverified.",
    "Employer boards do not document an original publication date. Their dates can only show that a posting "
    "is too old, never that it is fresh.",
    "TheirStack's free plan returns at most 25 jobs per request and licenses its data for evaluation.",
    "Dice is not confirmed in TheirStack's sources. Email alerts (Phase 4B.3) are not built.",
]


class Feed(BaseModel):
    provider: Literal["Greenhouse", "Ashby", "Lever"] = "Greenhouse"
    board: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    company: str | None = Field(default=None, max_length=160, exclude=True)  # Known for boards found automatically.

    def endpoint(self) -> str:
        if self.provider == "Greenhouse":
            return f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs?content=true"
        if self.provider == "Ashby":
            return f"https://api.ashbyhq.com/posting-api/job-board/{self.board}?includeCompensation=true"
        return f"https://api.lever.co/v0/postings/{self.board}?mode=json"


class DiscoverySettings(RolePreferences):
    preferences_confirmed_at: str | None = None
    theirstack: bool = False
    theirstack_schedule: Literal["twice_daily", "daily", "manual"] = "daily"
    monthly_credit_cap: int = Field(default=350, ge=0, le=1_000_000)
    credits_per_run: int = Field(default=10, ge=1, le=500)
    free_check_hours: Literal[0, 1, 2, 4] = 0
    automatic: DiscoverySchedule = Field(default_factory=DiscoverySchedule)
    expire_unsaved_days: Literal[0, 1, 3, 7, 14, 30] = 3
    auto_boards: bool = True
    feeds: list[Feed] = Field(default_factory=list, max_length=50)
    paid_search: bool = False
    keep_for_writing_cents: int = Field(default=20, ge=0, le=100)
    keep_for_afternoon_cents: int = Field(default=MAX_CENTS, ge=0, le=100)
    # Hard eligibility: jobs must be workable from this country and open to residents of this state.
    work_country: str = "United States"
    work_region: str = "Texas"

    @model_validator(mode="after")
    def known_place(self):
        geography.Place(country=self.work_country, region=self.work_region)
        return self

    @property
    def place(self) -> geography.Place:
        return geography.Place(country=self.work_country, region=self.work_region)


@dataclass
class Finding:
    url: str
    provider: str
    availability: str
    draft: JobInput | None = None
    notes: tuple[str, ...] = ()
    evidence: freshness.Evidence = field(default_factory=freshness.Evidence)
    provider_job_id: int | None = None


@contextmanager
def run_lock(store: Store, name: str = "discovery"):
    # Tied to the open file handle, so a terminated runner never leaves a stale lock.
    with open(store.path.with_suffix(f".{name}.lock"), "a+b") as handle:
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


def iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat(timespec="seconds") if value else None


def parsed(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class Discovery:
    def __init__(self, store: Store, matching=None, extractor=None, web=None, theirstack=None):
        self.store = store
        self.matching = matching or Matching(store)
        self.extractor = extractor or PostingExtractor()
        self.web = web or WebSearch(self.matching.budget)
        self.theirstack = theirstack or TheirStack()

    # Settings and read-only views. None of these starts a run or any paid work.
    def settings(self) -> DiscoverySettings:
        with self.store.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key = 'discovery'").fetchone()
        return DiscoverySettings.model_validate(upgraded(row[0])) if row else DiscoverySettings()

    def configure(self, settings: DiscoverySettings, *, now=None):
        if len({(f.provider, f.board.lower()) for f in settings.feeds}) != len(settings.feeds):
            raise ValueError("List each employer board once.")
        with self.store.connect(write=True) as db:
            previous = db.execute("SELECT value FROM settings WHERE key = 'discovery'").fetchone()
            prior = DiscoverySettings.model_validate(upgraded(previous[0])) if previous else DiscoverySettings()
            if prior.automatic != settings.automatic:
                db.execute("INSERT OR REPLACE INTO settings VALUES ('discovery_schedule_since', ?)",
                           (iso(now or datetime.now(UTC)),))
            db.execute("INSERT OR REPLACE INTO settings VALUES ('discovery', ?)", (settings.model_dump_json(),))
        return settings

    def cleanup(self, *, now=None):
        # Geographic review runs once per rules version or work-location change, before the age cleanup.
        self.store.review_geography(now=now)
        return self.store.archive_unsaved_discoveries(self.settings().expire_unsaved_days, now=now)

    def confirm_preferences(self, changes: dict) -> DiscoverySettings:
        config = self.settings().model_copy(update={**changes, "preferences_confirmed_at": timestamp()})
        return self.configure(DiscoverySettings.model_validate(config.model_dump()))

    @staticmethod
    def run_info(db, row):
        if row is None:
            return None
        result = dict(row)
        result["notices"] = json.loads(result["notices"])
        result["search_usage"] = json.loads(result["search_usage"]) if result["search_usage"] else None
        result["details"] = run_details(db, result)
        del result["summary"]
        return result

    def credits(self, now=None):
        now = now or datetime.now(UTC)
        config = self.settings()
        month = periods(now)[1]
        with self.store.connect() as db:
            used = db.execute("""SELECT COALESCE(SUM(charged), 0) FROM provider_credits
                WHERE provider = 'TheirStack' AND central_month = ?""", (month,)).fetchone()[0]
            last = db.execute("""SELECT remaining, recorded_at FROM provider_credits WHERE provider = 'TheirStack'
                ORDER BY id DESC LIMIT 1""").fetchone()
        local = now.astimezone(CENTRAL)
        days = ((local.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)).day
        return {"used_this_month": used, "monthly_cap": config.monthly_credit_cap,
                "projected_month": round(used / local.day * days) if used else 0,
                "provider_remaining": last["remaining"] if last else None,
                "last_checked": last["recorded_at"] if last else None}

    def overview(self):
        config = self.settings()
        with self.store.connect() as db:
            run = db.execute("SELECT * FROM discovery_runs WHERE trigger NOT IN ('outlook_manual', 'outlook_scheduled') ORDER BY id DESC LIMIT 1").fetchone()
            outlook = db.execute("SELECT * FROM discovery_runs WHERE trigger IN ('outlook_manual', 'outlook_scheduled') ORDER BY id DESC LIMIT 1").fetchone()
            review = [dict(row) for row in db.execute("""SELECT s.url, s.provider, s.notes, s.availability
                FROM discovery_sources s WHERE s.availability = 'review' AND s.run_id = (
                    SELECT MAX(last.run_id) FROM discovery_sources last
                    WHERE last.url = s.url AND last.provider = s.provider)
                ORDER BY s.run_id DESC, s.url LIMIT 20""")]
            boards = db.execute("SELECT COUNT(*) FROM discovery_boards WHERE origin = 'auto'").fetchone()[0]
            last_run = self.run_info(db, run)
            outlook_run = self.run_info(db, outlook)
        for item in review:
            item["notes"] = json.loads(item["notes"])
        next_run = next(config.automatic.slots(datetime.now(UTC), future=True), None)
        return {"settings": config, "last_run": last_run, "outlook_run": outlook_run, "review": review, "next_run_at": iso(next_run),
                "theirstack_key": self.theirstack.available(), "auto_boards": boards, "credits": self.credits()}

    def sources(self, job_id):
        with self.store.connect() as db:
            return [{**dict(row), "notes": json.loads(row["notes"]), "date_evidence": json.loads(row["date_evidence"])}
                    for row in db.execute("""
                SELECT s.url, s.provider, s.employer_url, s.availability, s.notes, s.date_evidence, r.started_at
                FROM discovery_sources s JOIN discovery_runs r ON s.run_id = r.id
                WHERE s.job_id = ? AND s.run_id = (SELECT MAX(latest.run_id) FROM discovery_sources latest
                   WHERE latest.job_id = s.job_id AND latest.url = s.url AND latest.provider = s.provider)
                ORDER BY r.id DESC, s.url""", (job_id,))]

    def freshness(self, now=None) -> dict[str, dict]:
        """Per discovered job: qualified (published within 48 h), unverified or stale. Manual jobs are absent."""
        now = now or datetime.now(UTC)
        with self.store.connect() as db:
            grouped = freshness.stored_evidence(db)
        result = {}
        for job_id, evidence in grouped.items():
            notes = list(dict.fromkeys(evidence.notes))[-4:]
            if evidence.disagrees():
                notes.append("Sources disagree about when this job was published.")
            result[job_id] = {"status": evidence.state(now), "published_earliest": iso(evidence.earliest),
                              "published_latest": iso(evidence.latest), "evidence": notes}
        return result

    def report(self, now=None):
        """Phase 4B.2 measurements for the last 30 days: coverage, freshness at discovery, latency and credits."""
        now = now or datetime.now(UTC)
        since = iso(now - timedelta(days=30))
        families = {}
        with self.store.connect() as db:
            rows = db.execute("""SELECT s.provider, s.job_id, s.availability, s.published_earliest, s.published_latest,
                       r.started_at FROM discovery_sources s JOIN discovery_runs r ON s.run_id = r.id
                       WHERE r.started_at >= ?""", (since,)).fetchall()
            boards = dict(db.execute("SELECT origin, COUNT(*) FROM discovery_boards GROUP BY origin").fetchall())
        for row in rows:
            family = ("Outlook" if row["provider"].startswith("Outlook · ") else
                      "TheirStack" if row["provider"] == "TheirStack" else "Web search"
                      if row["provider"].startswith("Web search") else "Employer boards")
            item = families.setdefault(family, {"source": family, "found": 0, "jobs": set(), "qualified": 0,
                                                "unverified": 0, "stale": 0, "unavailable": 0, "latency": []})
            item["found"] += 1
            if row["job_id"]:
                item["jobs"].add(row["job_id"])
            if row["availability"] != "verified":
                item["unavailable"] += 1
                continue
            earliest, found_at = parsed(row["published_earliest"]), parsed(row["started_at"])
            state = freshness.status(earliest, parsed(row["published_latest"]), found_at)
            item[state] += 1
            if state == "qualified":
                item["latency"].append((found_at - earliest).total_seconds() / 3600)
        sources = []
        for item in families.values():
            latency = item.pop("latency")
            sources.append({**item, "jobs": len(item["jobs"]),
                            "max_latency_hours_median": round(median(latency), 1) if latency else None})
        return {"since": since, "sources": sorted(sources, key=lambda item: item["source"]),
                "boards": {"auto": boards.get("auto", 0), "manual": len(self.settings().feeds)},
                "credits": self.credits(now), "limitations": LIMITATIONS}

    # Sources
    def boards_due(self, config: DiscoverySettings) -> list[Feed]:
        boards = list(config.feeds)
        if config.auto_boards:
            with self.store.connect() as db:
                rows = db.execute("""SELECT provider, board, company FROM discovery_boards WHERE origin = 'auto'
                    ORDER BY COALESCE(last_checked, '') LIMIT ?""", (BOARDS_PER_RUN,)).fetchall()
            manual = {(feed.provider, feed.board.casefold()) for feed in boards}
            boards += [Feed(provider=row["provider"], board=row["board"], company=row["company"]) for row in rows
                       if (row["provider"], row["board"]) not in manual]
        return boards

    def remember_board(self, board: Board, company: str | None):
        with self.store.connect(write=True) as db:
            if db.execute("SELECT COUNT(*) FROM discovery_boards").fetchone()[0] < AUTO_BOARD_MAX:
                db.execute("""INSERT OR IGNORE INTO discovery_boards (provider, board, origin, added_at, company)
                           VALUES (?, ?, 'auto', ?, ?)""", (board.provider, board.board.casefold(), timestamp(), company))

    def checked_board(self, feed: Feed, status: str):
        with self.store.connect(write=True) as db:
            db.execute("UPDATE discovery_boards SET last_checked = ?, last_status = ? WHERE provider = ? AND board = ?",
                       (timestamp(), status, feed.provider, feed.board.casefold()))

    def feed_findings(self, feed: Feed, now: datetime, preferences: RolePreferences):
        try:
            payload = json.loads(self.extractor.transport.get(feed.endpoint()).text)
            jobs = payload if feed.provider == "Lever" else payload["jobs"]
            if not isinstance(jobs, list):
                raise ValueError()
        except (KeyError, TypeError, ValueError) as error:
            raise RetrievalError("Employer feed could not be read.") from error
        company = None
        if feed.provider == "Greenhouse":
            company = next((item.get("company_name") for item in jobs if isinstance(item, dict)
                            and item.get("company_name")), None)
            if not company and jobs:
                try:
                    response = self.extractor.transport.get(feed.endpoint().split("/jobs?")[0])
                    company = json.loads(response.text).get("name")
                except (ValueError, AttributeError):
                    company = None
        elif feed.provider == "Ashby":
            company = payload.get("name")
        candidates = []
        for raw in jobs:
            if not isinstance(raw, dict) or raw.get("isListed") is False:
                continue
            title = raw.get("title") if feed.provider != "Lever" else raw.get("text")
            if not isinstance(title, str):
                continue
            tier = role_tier(title, preferences)
            if tier == 3 or (tier == 2 and not FEED_TITLE.search(title)):
                continue
            if feed.provider == "Ashby":
                url = raw.get("jobUrl")
                board = board_for(url) if isinstance(url, str) else None
                if not board or (board.provider, board.board.casefold()) != ("Ashby", feed.board.casefold()):
                    continue
                try:
                    https_parts(url)
                except RetrievalError:
                    continue
                data = board_data(board, {"jobs": [raw]})
            else:
                posting = str(raw.get("id"))
                pattern = r"[0-9]+" if feed.provider == "Greenhouse" else r"[0-9a-fA-F-]{36}"
                if not re.fullmatch(pattern, posting):
                    continue
                board = Board(feed.provider, feed.board, posting)
                url = (f"https://job-boards.greenhouse.io/{feed.board}/jobs/{posting}" if feed.provider == "Greenhouse"
                       else f"https://jobs.lever.co/{feed.board}/{posting}")
                data = board_data(board, raw)
            data["company"] = data.get("company") or company or feed.company
            candidates.append((url, data, freshness.board(feed.provider, raw), tier))
        # Primary roles first, then the newest by any publication evidence; undated postings last.
        candidates.sort(key=lambda item: item[2].latest or datetime.min.replace(tzinfo=UTC), reverse=True)
        candidates.sort(key=lambda item: item[3])
        provider = f"{feed.provider} employer feed"
        for url, data, evidence, _ in candidates[:FEED_LIMIT]:
            if expired(data.get("deadline")):
                yield Finding(url, provider, "expired", notes=("The employer application deadline passed.",))
                continue
            try:
                draft, warnings = normalize_job(url, data)
            except ValueError:
                yield Finding(url, provider, "review", notes=("Employer data could not be read. Paste the posting text.",))
                continue
            if draft.title and draft.description and draft.company:
                yield Finding(url, provider, "verified", draft, tuple(warnings), evidence)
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
            evidence = freshness.Evidence(notes=["Web pages do not establish an original publication date."])
            return Finding(url, f"Web search · {provider}", "verified", draft, tuple(warnings), evidence)
        except (RetrievalError, ValueError) as error:
            status = "expired" if isinstance(error, RetrievalError) and error.status in (404, 410) else "review"
            return Finding(url, "Web search", status, notes=(str(error) if isinstance(error, RetrievalError)
                                                             else "Posting data could not be read.",))

    def theirstack_finding(self, job: dict) -> Finding | None:
        url, final = job.get("url"), job.get("final_url")
        url = url if isinstance(url, str) and url.startswith("https://") else final
        if not isinstance(url, str) or not url.startswith("https://"):
            return None
        if self.archived_link(url) or (isinstance(final, str) and final != url and self.archived_link(final)):
            return None
        evidence = freshness.theirstack(job)
        if job.get("has_blurred_data"):
            return Finding(url, "TheirStack", "review", notes=("TheirStack hid this job's company details on the "
                                                               "current plan.",), evidence=evidence)
        employer = final if isinstance(final, str) and final.startswith("https://") else None
        board = board_for(employer) if employer else None
        warnings: list[str] = []
        draft = None
        if board:
            self.remember_board(board, job_data(job).get("company"))
            try:
                # The employer's own board is the authoritative copy of the posting text.
                draft, warnings, _ = self.extractor.retrieve(employer)
            except RetrievalError as error:
                if error.status in (404, 410):
                    return Finding(url, "TheirStack", "expired", notes=("The employer no longer lists this job.",),
                                   evidence=evidence)
                warnings.append("The employer's board could not be read, so TheirStack's copy is shown.")
        if draft is None or not (draft.title and draft.company and draft.description):
            try:
                draft, more = normalize_job(employer or url, job_data(job))
            except ValueError:
                return Finding(url, "TheirStack", "review", notes=("TheirStack's job data could not be read.",),
                               evidence=evidence)
            warnings += more
        if not (draft.title and draft.company and draft.description):
            return Finding(url, "TheirStack", "review", notes=("TheirStack's job data was incomplete.",), evidence=evidence)
        return Finding(url, "TheirStack", "verified", draft, tuple(warnings), evidence)

    def theirstack_findings(self, run_id, config: DiscoverySettings, now: datetime, notices: list[str], summary: RunSummary):
        summary.source("TheirStack")
        if not self.theirstack.available():
            summary.theirstack_status = "error"
            notices.append("TheirStack is on, but THEIRSTACK_API_KEY is not set for this Windows user.")
            return []
        month = periods(now)[1]
        with self.store.connect() as db:
            used = db.execute("""SELECT COALESCE(SUM(charged), 0) FROM provider_credits
                WHERE provider = 'TheirStack' AND central_month = ?""", (month,)).fetchone()[0]
            last = db.execute("""SELECT recorded_at, watermark FROM provider_credits WHERE provider = 'TheirStack'
                ORDER BY id DESC LIMIT 1""").fetchone()
            seen = [job_id for (ids,) in db.execute("""SELECT job_ids FROM provider_credits
                WHERE provider = 'TheirStack' AND recorded_at >= ?""", (iso(now - timedelta(days=SEEN_DAYS)),))
                    for job_id in json.loads(ids)]
            archived = [row[0] for row in db.execute("""SELECT DISTINCT s.provider_job_id FROM discovery_sources s
                JOIN jobs j ON j.id = s.job_id WHERE j.archived_at IS NOT NULL AND s.provider_job_id IS NOT NULL
                ORDER BY s.provider_job_id DESC LIMIT 1000""")]
        if last and now - parsed(last["recorded_at"]) < THEIRSTACK_GAP:
            summary.theirstack_status = "cooldown"
            return []  # Checked within the hour. Nothing new is likely, so save the credits.
        allowance = min(config.credits_per_run, config.monthly_credit_cap - used)
        if allowance <= 0:
            summary.theirstack_status = "budget_limit"
            notices.append(f"TheirStack paused: this month's limit of {config.monthly_credit_cap} credits is used.")
            return []
        try:
            summary.theirstack_balance = self.theirstack.balance()
            allowance = min(allowance, summary.theirstack_balance)
            if allowance <= 0:
                summary.theirstack_status = "budget_limit"
                notices.append("TheirStack paused: the account has no credits left this period.")
                return []
        except TheirStackError as error:
            summary.theirstack_status = "error"
            notices.append(str(error))
            return []
        watermark = last["watermark"] if last else iso(now - timedelta(days=2))
        summary.theirstack_status = "successful"
        reserved = allowance // SECONDARY_SHARE if config.secondary_roles else 0
        searches = [(False, allowance - reserved)] + ([(True, reserved)] if reserved else [])
        jobs, complete = [], True
        for index, (secondary, limit) in enumerate(searches):
            try:
                exclusions = sorted(list(dict.fromkeys([*archived, *sorted(set(seen), reverse=True)]))[:1000])
                page = self.theirstack.search(search_body(config, limit=limit, discovered_after=watermark,
                                                          exclude_ids=exclusions, secondary=secondary))
            except TheirStackError as error:
                summary.theirstack_status = "budget_limit" if error.status == 402 else "error"
                summary.theirstack_usage_unknown = error.status is None
                notices.append(str(error))
                break
            ids = [job["id"] for job in page.jobs if type(job.get("id")) is int]
            seen += ids
            # A full page may have more matches. Keep the watermark until every search comes back short, and
            # exclude the IDs already paid for instead.
            complete = complete and len(page.jobs) < limit
            next_mark = iso(now) if complete and index == len(searches) - 1 else watermark
            with self.store.connect(write=True) as db:
                db.execute("""INSERT INTO provider_credits (provider, run_id, recorded_at, central_month, requested,
                           returned, charged, remaining, watermark, job_ids)
                           VALUES ('TheirStack', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                           (run_id, iso(now), month, limit, len(page.jobs), page.charged, page.remaining, next_mark,
                            json.dumps(ids)))
            jobs += page.jobs
        findings = []
        for job in jobs:
            if finding := self.theirstack_finding(job):
                if type(job.get("id")) is int:
                    finding.provider_job_id = job["id"]
                findings.append(finding)
        return findings

    def archived_link(self, url: str) -> bool:
        try:
            https_parts(url)
        except RetrievalError:
            return False
        with self.store.connect() as db:
            if not db.execute("SELECT 1 FROM jobs WHERE archived_at IS NOT NULL LIMIT 1").fetchone():
                return False
            job_id = self.store.duplicate_in(db, url)
            return bool(job_id and self.store.get(db, job_id).archived_at)

    def record(self, run_id, finding, attempt=None, now=None, summary: RunSummary | None = None):
        draft = finding.draft
        employer = str(draft.url) if draft and draft.url else None
        evidence = finding.evidence
        stale = freshness.status(evidence.earliest, evidence.latest, now or datetime.now(UTC)) == "stale"
        with self.store.connect(write=True) as db:
            provider_key = (finding.provider, finding.provider_job_id) if finding.provider_job_id is not None else None
            job_id = self.store.duplicate_in(db, finding.url, draft=draft, provider_key=provider_key)
            if job_id and self.store.get(db, job_id).archived_at:
                if summary:
                    summary.record(finding, None, outdated=stale, duplicate=True, added=False)
                return None, False
            # A posting known to be older than 48 hours never becomes a new job. Its source row is kept.
            added = bool(not job_id and draft and not stale)
            if added:
                job_id = str(uuid4())
                self.store.insert(db, job_id, draft, discovered=True, first_seen=iso(now))
            notes = list(finding.notes)
            if stale:
                notes.append(OUTDATED_NOTE)
            if job_id and draft and not added:
                current = self.store.get(db, job_id)
                # Preserve edits to a manually added job. Refresh only Nova's own retrieved copy.
                managed = db.execute("SELECT 1 FROM discovery_sources WHERE job_id = ? AND availability = 'verified'",
                                     (job_id,)).fetchone()
                content = set(JobInput.model_fields) - {"verified_at"}
                changed = current.model_dump(include=content) != draft.model_dump(include=content)
                if (changed and managed and current.verified_at
                        and not any(event.action == "updated" for event in current.history)):
                    rules = screen(draft, geography.load(db))
                    if current.restored and rules != current.screening:
                        # The owner restored this job against earlier screening evidence. Never replace that
                        # reviewed copy silently. Keep the new snapshot with the source for comparison.
                        notes.append("The source changed after you restored this job. Nova kept the copy you "
                                     "reviewed. Use Edit posting to compare and update it.")
                    else:
                        db.execute("UPDATE jobs SET snapshot = ?, screening = ? WHERE id = ?",
                                   (draft.model_dump_json(), rules.model_dump_json(), job_id))
            db.execute("""INSERT OR IGNORE INTO discovery_sources (run_id, url, provider, job_id, employer_url,
                       availability, snapshot, notes, attempt_id, published_earliest, published_latest, date_evidence,
                       provider_job_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (run_id, finding.url, finding.provider, job_id, employer, finding.availability,
                        draft.model_dump_json() if draft else None, json.dumps(notes), attempt,
                        iso(evidence.earliest), iso(evidence.latest), json.dumps(evidence.notes), finding.provider_job_id))
            job = self.store.get(db, job_id) if job_id and draft else None
        if summary:
            summary.record(finding, job.screening if job else None, outdated=stale, duplicate=bool(job_id and not added),
                           added=added)
        return job, added

    def run(self, *, scheduled=False, now=None, locked=False):
        """TheirStack, employer boards and optional web search. `locked` means the caller holds the run lock."""
        cleanup_at = now
        now = now or datetime.now(UTC)
        with nullcontext(True) if locked else run_lock(self.store) as acquired:
            if not acquired:
                return {"status": "running", "notices": ["A discovery run is already in progress."]}
            config = self.settings()
            schedule = config.automatic
            if scheduled and schedule.frequency == "disabled":
                return {"status": "disabled", "notices": ["Automatic discovery is off. Run now is available."]}
            boards = self.boards_due(config)
            if not (config.theirstack or boards or config.paid_search):
                return {"status": "disabled", "notices": ["Turn on a discovery source in Settings first."]}
            slot = None
            trigger = "manual"
            kind = "full"
            with self.store.connect(write=True) as db:
                db.execute("""UPDATE discovery_runs SET status = 'interrupted', finished_at = ?,
                       notices = '["The previous run stopped before it could finish."]' WHERE status = 'running'""",
                           (timestamp(),))
                if scheduled:
                    due = next(schedule.slots(now), None)
                    since = db.execute("SELECT value FROM settings WHERE key = 'discovery_schedule_since'").fetchone()
                    if not due or (since and due < parsed(since[0])):
                        return {"status": "up_to_date"}
                    # Only the latest due slot may run after downtime, with no backlog replay.
                    slot = due.astimezone(CENTRAL).isoformat()
                    if db.execute("SELECT 1 FROM discovery_runs WHERE slot = ?", (slot,)).fetchone():
                        last = db.execute("""SELECT MAX(started_at) FROM discovery_runs WHERE status != 'running'
                                             AND trigger NOT IN ('outlook_manual', 'outlook_scheduled')""").fetchone()[0]
                        hours = config.free_check_hours
                        if not (schedule.frequency in {"daily", "twice_daily"} and hours and boards
                                and now.astimezone(CENTRAL).weekday() in schedule.weekdays
                                and (not last or now - datetime.fromisoformat(last) >= timedelta(hours=hours))):
                            return {"status": "up_to_date"}
                        slot, trigger, kind = None, "hourly", "free"
                    else:
                        trigger = (("weekly" if schedule.frequency == "weekly" else
                                    "morning" if due.astimezone(CENTRAL).hour < 12 else "afternoon")
                                   if now - due < timedelta(minutes=30) else "catch_up")
                provider_checked_today = db.execute("""SELECT 1 FROM provider_credits WHERE provider = 'TheirStack'
                    AND recorded_at >= ? LIMIT 1""", (iso(now.astimezone(CENTRAL).replace(hour=0, minute=0, second=0, microsecond=0)),)).fetchone()
                run_id = db.execute("INSERT INTO discovery_runs (slot, trigger, started_at, status) VALUES (?, ?, ?, 'running')",
                                    (slot, trigger, now.astimezone(UTC).isoformat())).lastrowid
            added = checked = 0
            notices = []
            findings = []
            audit = {}
            summary = RunSummary()
            finished = False
            try:
                use_theirstack = config.theirstack and kind == "full" and (
                    trigger == "manual" or config.theirstack_schedule == "twice_daily"
                    or (config.theirstack_schedule == "daily" and not provider_checked_today))
                if use_theirstack:
                    findings.extend(self.theirstack_findings(run_id, config, now, notices, summary))
                    boards = self.boards_due(config)  # Include boards learned from this run's results.
                for feed in boards:
                    summary.source(f"{feed.provider} employer feed")
                    try:
                        found = list(self.feed_findings(feed, now, config))
                        findings.extend(found)
                        self.checked_board(feed, "ok")
                    except RetrievalError:
                        self.checked_board(feed, "failed")
                        warning = f"{feed.provider} board {feed.board} could not be checked."
                        summary.errors.append(warning)
                        if feed in config.feeds:
                            notices.append(warning)
                if config.paid_search and kind == "full":
                    summary.source("Web search")
                    offset = (run_id - 1) * 2 % len(config.roles)
                    roles = tuple((config.roles + config.roles)[offset:offset + 2])
                    day_floor = config.keep_for_writing_cents
                    if (schedule.frequency == "twice_daily"
                        and now.astimezone(CENTRAL).strftime("%H:%M") < schedule.times[-1]):
                        day_floor += config.keep_for_afternoon_cents
                    search = self.web.search(roles, day_floor=day_floor, month_floor=config.keep_for_writing_cents, now=now)
                    audit = search.usage
                    with self.store.connect(write=True) as db:
                        db.execute("UPDATE discovery_runs SET search_usage = ? WHERE id = ?", (json.dumps(audit), run_id))
                    if search.notice:
                        notices.append(search.notice)
                    findings.extend(self.web_finding(url) for url in search.urls[:SEARCH_LIMIT] if not self.archived_link(url))
                if any(f.availability == "review" for f in findings):
                    notices.append("Some links could not be verified. See Settings → Discovery for manual review.")
                jobs = {}
                for finding in findings:
                    attempt = audit.get("attempt_id") if finding.provider.startswith("Web search") else None
                    job, new = self.record(run_id, finding, attempt, now, summary)
                    checked += 1
                    added += new
                    if job and job.screening.status != Result.EXCLUDE:
                        jobs[job.id] = (finding.evidence.earliest or datetime.min.replace(tzinfo=UTC), job)
                self.cleanup(now=cleanup_at)
                if jobs:
                    with self.store.connect() as db:
                        active = {row[0] for row in db.execute("SELECT id FROM jobs WHERE archived_at IS NULL")}
                    jobs = {job_id: item for job_id, item in jobs.items() if job_id in active}
                # Freshest first, so a tight evaluation budget goes to the newest postings.
                ordered = [job for _, job in sorted(jobs.values(), key=lambda pair: (pair[0], pair[1].id), reverse=True)]
                self.matching.evaluate_saved(ordered)
                summary.strong = strong_matches(self.matching.recorded(job.id for job in ordered))
                finished = True
            finally:
                with self.store.connect(write=True) as db:
                    status = ("partial" if notices else "complete") if finished else "interrupted"
                    details = {**vars(summary), "sources": {name: asdict(counts) for name, counts in summary.sources.items()},
                               "reasons": dict(summary.reasons)}
                    db.execute("""UPDATE discovery_runs SET finished_at = ?, status = ?, checked = ?, added = ?,
                                  notices = ?, summary = ? WHERE id = ?""",
                               (timestamp(), status, checked, added, json.dumps(notices), json.dumps(details), run_id))
                    result = db.execute("SELECT * FROM discovery_runs WHERE id = ?", (run_id,)).fetchone()
                    result = self.run_info(db, result)
            return result
