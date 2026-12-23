"""Run-level discovery reporting from local outcomes and the provider ledger."""
import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime

from .screening import Result


OUTDATED_NOTE = "Published more than 48 hours ago, so Nova did not add it."


@dataclass
class Counts:
    checked: int = 0
    added: int = 0
    review: int = 0
    excluded: int = 0
    outdated: int = 0
    duplicates: int = 0
    outdated_duplicates: int = 0


@dataclass
class RunSummary:
    sources: dict[str, Counts] = field(default_factory=dict)
    reasons: Counter = field(default_factory=Counter)
    errors: list[str] = field(default_factory=list)
    theirstack_status: str = "disabled"
    theirstack_balance: int | None = None
    theirstack_usage_unknown: bool = False
    strong: int = 0
    location_unverified: int = 0

    def source(self, name):
        return self.sources.setdefault(name, Counts())

    def record(self, finding, screening, *, outdated, duplicate, added):
        provider = finding.provider
        counts = self.source(provider if provider.startswith("Outlook · ") else provider.split(" · ", 1)[0])
        counts.checked += 1
        counts.added += added
        if outdated and duplicate:
            counts.outdated_duplicates += 1
        elif outdated:
            counts.outdated += 1
        elif duplicate:
            counts.duplicates += 1
        elif added and screening.status == Result.EXCLUDE:
            counts.excluded += 1
            self.reasons.update({item.rule for item in screening.findings if item.level == Result.EXCLUDE})
        elif not added and finding.availability == "expired":
            counts.excluded += 1
            self.reasons.update(set(finding.notes) or {"Posting expired"})
        elif (added and screening.status == Result.REVIEW) or finding.availability == "review":
            counts.review += 1
            # Held until its work location is confirmed: hidden by default and never scored.
            self.location_unverified += bool(added and screening.geography == "verify")


def strong_matches(evaluations):
    """New jobs that passed screening and earned Nova's Recommended placement, as Home's Strong matches shows."""
    return sum(job.screening.status == Result.PASS and evaluation.placement == "recommended"
               for job, evaluation in evaluations)


def legacy_summary(db, run):
    """Recover only results supported by historical audit rows."""
    start = datetime.fromisoformat(run["started_at"]).replace(microsecond=0)
    sources = {}
    reasons = Counter()
    rows = db.execute("""SELECT s.provider, s.job_id, s.notes, s.availability, j.first_seen
        FROM discovery_sources s LEFT JOIN jobs j ON j.id = s.job_id WHERE s.run_id = ? ORDER BY s.rowid""",
                      (run["id"],)).fetchall()
    # A missing audit row or a later reassignment can make the historical disposition ambiguous.
    complete_audit = len(rows) == run["checked"] and run["status"] in {"complete", "partial"}
    first_seen = {row["job_id"]: datetime.fromisoformat(row["first_seen"]) for row in rows if row["first_seen"]}
    new_jobs = {job_id for job_id, when in first_seen.items() if when == start}
    exact = complete_audit and len(new_jobs) == run["added"] and all(when <= start for when in first_seen.values())
    screened = exact and not new_jobs
    for row in rows:
        item = sources.setdefault(row["provider"], Counts())
        item.checked += 1
        if exact:
            notes = json.loads(row["notes"])
            outdated = OUTDATED_NOTE in notes
            job_id = row["job_id"]
            added = job_id in new_jobs
            if added:
                new_jobs.remove(job_id)
            duplicate = job_id is not None and not added
            item.added += added
            item.outdated_duplicates += outdated and duplicate
            item.outdated += outdated and not duplicate
            item.duplicates += duplicate and not outdated
            if not outdated and not duplicate and not added:
                item.review += row["availability"] == "review"
                if row["availability"] == "expired":
                    item.excluded += 1
                    reasons.update(set(notes) or {"Posting expired"})
    return {
        "sources": {name: {key: value if {"checked": complete_audit, "review": screened,
                                           "excluded": screened}.get(key, exact) else None
                           for key, value in asdict(item).items()} for name, item in sources.items()},
        "reasons": dict(reasons) if screened else None, "errors": [],
        "theirstack_status": "unavailable", "theirstack_balance": None, "theirstack_usage_unknown": False,
        "dispositions_available": exact,
    }


def run_details(db, run):
    if run["status"] == "running":
        return None
    stored = run["summary"]
    details = json.loads(stored) if stored else legacy_summary(db, run)
    credits = db.execute("""SELECT COUNT(*), SUM(returned), SUM(charged) FROM provider_credits
        WHERE provider = 'TheirStack' AND run_id = ?""", (run["id"],)).fetchone()
    balance = db.execute("""SELECT remaining, recorded_at FROM provider_credits
        WHERE provider = 'TheirStack' AND run_id <= ? AND remaining IS NOT NULL ORDER BY id DESC LIMIT 1""",
                         (run["id"],)).fetchone()
    status = details["theirstack_status"]
    if not stored:
        provider_notices = [note for note in run["notices"] if note.startswith("TheirStack")]
        if any(note.startswith("TheirStack paused:") for note in provider_notices):
            status = "budget_limit"
        elif provider_notices:
            status = "error"
        elif credits[0]:
            status = "successful"
        elif run["status"] == "complete":
            status = "not_searched"
    available = details.get("dispositions_available", True)
    sources = details["sources"]
    totals = {
        name: sum(source[name] for source in sources.values())
        if available and (name not in ("review", "excluded") or details["reasons"] is not None)
        and all(source[name] is not None for source in sources.values()) else None
        for name in ("review", "excluded", "outdated", "duplicates", "outdated_duplicates")
    }
    remaining = details["theirstack_balance"]
    if balance is not None:
        # A balance returned by a search is newer than the pre-search balance.
        remaining = balance[0] if remaining is None or credits[0] else remaining
    used = credits[2]
    if details["theirstack_usage_unknown"]:
        used = None
    elif used is None and (stored or run["status"] == "complete"):
        used = 0
    return {
        **totals, "sources": [{"name": name, **counts} for name, counts in sorted(sources.items())],
        "reasons": details["reasons"], "errors": details["errors"], "outlook": details.get("outlook"),
        "strong": details.get("strong"), "location_unverified": details.get("location_unverified"),
        "theirstack": {"status": status, "credits_used": used, "credits_remaining": remaining,
                       "returned": credits[1] if credits[0] else None,
                       "last_balance_at": balance["recorded_at"] if balance is not None else None},
    }
