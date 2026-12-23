"""Fill in job alert listings from public postings, before screening and scoring. Free and local.

An email alert gives only a title, company, location and link. Nova reuses its posting extraction:
1. The alert's own link, when the site permits automated retrieval and publishes JobPosting data.
   LinkedIn and Indeed disallow it in robots.txt, so Nova never reads them and never signs in.
2. The employer's own public Greenhouse, Ashby or Lever board, found among the boards Nova already
   follows or by the company's name. A posting is used only when its title matches exactly, the board's
   company matches, and one opening fits the alert's location.
Nothing is invented: what no public posting states stays unknown, and an alert whose eligibility cannot
be established stays held for verification. No paid provider and no model is used.
"""
import json
import re
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from . import freshness
from .job_urls import Board, board_for
from .posting_extraction import board_data
from .public_fetch import RetrievalError, https_parts
from .screening import JobInput

PROVIDERS = ("Greenhouse", "Ashby", "Lever")
# Enrichment is best effort: no failure in a public source may stop discovery.
FAILURES = (RetrievalError, ValueError, LookupError, TypeError, AttributeError, OSError)
SUFFIX = re.compile(r"\b(?:inc|llc|ltd|limited|corp|corporation|co|company|gmbh|plc|pbc|technologies|technology|"
                    r"software|solutions|labs|group|holdings|ai|health|hq)\b")
RETRY_AFTER = timedelta(hours=24)
BACKFILL_LIMIT = 15
ATTEMPTS = "alert_enrichment_attempts"


def words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def company_key(name: str) -> str:
    return words(re.sub(r"[,.]", " ", name))


def same_company(a: str, b: str) -> bool:
    a, b = company_key(a), company_key(b)
    if not a or not b:
        return False
    core_a, core_b = " ".join(SUFFIX.sub(" ", a).split()), " ".join(SUFFIX.sub(" ", b).split())
    return a == b or (core_a and core_a == core_b)


def slugs(company: str) -> list[str]:
    key = company_key(company)
    core = " ".join(SUFFIX.sub(" ", key).split())
    return [slug for slug in dict.fromkeys((key.replace(" ", ""), key.replace(" ", "-"), core.replace(" ", ""))) if slug]


@dataclass
class Session:
    """Per-run cache, so each board and each refused site is asked once."""
    refused: set[str] = field(default_factory=set)
    feeds: dict[tuple[str, str], tuple[list, str | None] | None] = field(default_factory=dict)
    enriched: int = 0
    attempted: int = 0


def endpoint(provider: str, board: str) -> str:
    if provider == "Greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
    if provider == "Ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true"
    return f"https://api.lever.co/v0/postings/{board}?mode=json"


def feed(discovery, session: Session, provider: str, board: str):
    key = (provider, board.casefold())
    if key not in session.feeds:
        try:
            payload = json.loads(discovery.extractor.transport.get(endpoint(provider, board)).text)
            jobs = payload if provider == "Lever" else payload.get("jobs")
            if not isinstance(jobs, list):
                raise ValueError
            name = None
            if provider == "Greenhouse":
                name = next((job.get("company_name") for job in jobs if isinstance(job, dict) and job.get("company_name")), None)
            elif provider == "Ashby" and isinstance(payload, dict):
                name = payload.get("name") if isinstance(payload.get("name"), str) else None
            session.feeds[key] = (jobs, name)
        except FAILURES:
            session.feeds[key] = None
    return session.feeds[key]


def candidate_boards(discovery, company: str) -> list[tuple[str, str, bool]]:
    """(provider, board, known) for the employer: boards Nova already follows first, then name guesses."""
    with discovery.store.connect() as db:
        known = [(row[0], row[1], True) for row in db.execute("SELECT provider, board, company FROM discovery_boards")
                 if row[2] and same_company(row[2], company)]
    guessed = [(provider, slug, False) for slug in slugs(company) for provider in PROVIDERS]
    seen, result = set(), []
    for provider, board, is_known in known + guessed:
        if (provider, board.casefold()) not in seen:
            seen.add((provider, board.casefold()))
            result.append((provider, board, is_known))
    return result


GENERIC = {"remote", "us", "usa", "u", "s", "united", "states", "of", "america", "anywhere", "hybrid", "onsite",
           "on", "site", "the", "in", "only"}


def location_fits(alert: str, posting: str) -> bool:
    """The alert's city (its first part), when it names one, must appear in the board's location."""
    first = words(alert.split(",")[0]) if "," in alert else ""
    return not first or first in words(posting)


def generic(location: str) -> bool:
    """A country-wide or remote label that names no particular city."""
    return set(words(location).split()) <= GENERIC


def posting_url(provider: str, board: str, raw: dict) -> str | None:
    if provider == "Ashby":
        url = raw.get("jobUrl")
        found = board_for(url) if isinstance(url, str) else None
        return url if found and found.board.casefold() == board.casefold() else None
    posting = str(raw.get("id"))
    if provider == "Greenhouse" and re.fullmatch(r"[0-9]+", posting):
        return f"https://job-boards.greenhouse.io/{board}/jobs/{posting}"
    if provider == "Lever" and re.fullmatch(r"[0-9a-fA-F-]{36}", posting):
        return f"https://jobs.lever.co/{board}/{posting}"
    return None


def from_board(discovery, session: Session, alert: JobInput, now: datetime):
    title = words(alert.title)
    for provider, board, known in candidate_boards(discovery, alert.company):
        listing = feed(discovery, session, provider, board)
        if not listing:
            continue
        jobs, name = listing
        # A guessed board must prove it is this employer. Lever and Ashby publish no company name, so only a
        # guess that spells the whole company name is accepted there.
        if not known and not (name and same_company(name, alert.company)
                              or not name and board == company_key(alert.company).replace(" ", "")):
            continue
        titled = []
        for raw in jobs:
            if not isinstance(raw, dict) or raw.get("isListed") is False:
                continue
            if words(str(raw.get("title") if provider != "Lever" else raw.get("text") or "")) != title:
                continue
            location = raw.get("location")
            location = location.get("name") if isinstance(location, dict) else location
            if provider == "Lever":
                location = (raw.get("categories") or {}).get("location")
            titled.append((raw, str(location or "")))
        # The alert's city picks between openings. A single opening also fits a country-wide or remote label.
        matches = [raw for raw, location in titled if location_fits(alert.posting_location, location)]
        if not matches and len(titled) == 1 and generic(titled[0][1]):
            matches = [titled[0][0]]
        if len(matches) != 1:
            continue    # None here, or several openings the alert cannot tell apart.
        raw = matches[0]
        url = posting_url(provider, board, raw)
        if not url:
            continue
        try:
            https_parts(url)
            draft, warnings, _ = discovery.extractor.retrieve(url)
        except FAILURES:
            continue
        if not draft.description or (draft.company and not same_company(draft.company, alert.company)):
            continue
        # Ashby and Lever postings may omit the company. The alert named it, and the board was verified for it.
        draft = draft.model_copy(update={"company": draft.company or alert.company})
        discovery.remember_board(Board(provider, board, str(raw.get("id") or "")), draft.company or alert.company)
        return draft, warnings, provider, freshness.board(provider, raw)
    return None


def from_link(discovery, session: Session, url: str, alert: JobInput):
    host = (https_parts(url).hostname or "").casefold()
    if host in session.refused:
        return None
    try:
        draft, warnings, provider = discovery.extractor.retrieve(url, discovery=True)
    except FAILURES as error:
        if "disallows" in str(error) or "permission" in str(error) or "access restriction" in str(error):
            session.refused.add(host)
        return None
    if words(draft.title) != words(alert.title) or not same_company(draft.company, alert.company):
        return None
    return draft, warnings, provider, None


def enrich_draft(discovery, session: Session, alert: JobInput, url: str, now: datetime):
    """The public posting for an alert listing, or None. The alert's link stays the job's source link."""
    if alert.description or not alert.title or not alert.company:
        return None
    session.attempted += 1
    found = from_link(discovery, session, url, alert) or from_board(discovery, session, alert, now)
    if not found:
        return None
    draft, warnings, provider, evidence = found
    session.enriched += 1
    note = f"Description retrieved from the employer's public {provider} posting." if provider in PROVIDERS \
        else f"Description retrieved from the public posting ({provider})."
    return draft, [*warnings, note], evidence


def enrich(discovery, session: Session, finding, now: datetime):
    """An alert finding with the public posting's details, or the finding unchanged."""
    if not finding.draft:
        return finding
    result = enrich_draft(discovery, session, finding.draft, finding.url, now)
    if not result:
        return finding
    draft, notes, evidence = result
    merged = finding.evidence
    if evidence is not None and evidence.state(now) == "stale":
        merged = finding.evidence.merge(evidence)   # The board proves the posting is too old.
    return replace(finding, draft=draft, notes=(*finding.notes, *notes), evidence=merged)


def backfill(discovery, session: Session, now: datetime, limit: int = BACKFILL_LIMIT) -> list[str]:
    """Retry active alert jobs still lacking a description, at most once a day each. Never touches a posting
    the owner edited. Returns the job IDs whose posting was filled in."""
    from . import geography
    from .screening import screen
    from .store import PROTECTED
    with discovery.store.connect() as db:
        attempts = json.loads((db.execute("SELECT value FROM settings WHERE key = ?", (ATTEMPTS,)).fetchone()
                               or ['{}'])[0])
        rows = db.execute("""SELECT j.id, j.snapshot, MIN(s.url) FROM jobs j JOIN discovery_sources s ON s.job_id = j.id
            WHERE s.provider LIKE 'Outlook · %' AND j.archived_at IS NULL AND j.merged_into IS NULL AND j.synthetic = 0
              AND json_extract(j.snapshot, '$.description') = ''
              AND NOT EXISTS (SELECT 1 FROM decisions d WHERE d.job_id = j.id AND d.action = 'updated')
            GROUP BY j.id ORDER BY j.first_seen DESC""").fetchall()
    filled = []
    for job_id, snapshot, url in rows:
        last = attempts.get(job_id)
        if last and now - datetime.fromisoformat(last) < RETRY_AFTER:
            continue
        if session.attempted >= limit:
            break
        alert = JobInput.model_validate_json(snapshot)
        attempts[job_id] = now.astimezone(UTC).isoformat(timespec="seconds")
        result = enrich_draft(discovery, session, alert, url, now)
        if not result:
            continue
        draft, notes, _ = result
        with discovery.store.connect(write=True) as db:
            current = db.execute("SELECT snapshot FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not current or current[0] != snapshot:
                continue    # Changed meanwhile: keep the newer copy.
            rules = screen(draft, geography.load(db))
            db.execute("UPDATE jobs SET snapshot = ?, screening = ? WHERE id = ?",
                       (draft.model_dump_json(), rules.model_dump_json(), job_id))
            for source_id, existing in db.execute("SELECT rowid, notes FROM discovery_sources WHERE job_id = ? AND url = ?",
                                                   (job_id, url)).fetchall():
                db.execute("UPDATE discovery_sources SET employer_url = ?, notes = ? WHERE rowid = ?",
                           (str(draft.url), json.dumps([*json.loads(existing or "[]"), *notes]), source_id))
            protected = db.execute(f"SELECT 1 FROM jobs j WHERE j.id = ? AND {PROTECTED}", (job_id,)).fetchone()
            if rules.geography == "excluded" and not protected:
                db.execute("UPDATE jobs SET archived_at = ? WHERE id = ?", (now.isoformat(timespec="seconds"), job_id))
        filled.append(job_id)
    with discovery.store.connect(write=True) as db:
        active = {row[0] for row in db.execute("SELECT id FROM jobs WHERE archived_at IS NULL")}
        attempts = {key: value for key, value in attempts.items() if key in active}
        db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (ATTEMPTS, json.dumps(attempts)))
    return filled
