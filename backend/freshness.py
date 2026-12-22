"""Evidence for a posting's ORIGINAL publication time, kept as a conservative interval [earliest, latest].

Only a source field documented as the original posting date may set `earliest`. Modification, repost,
index and discovery times never do. A publication or update timestamp that is not documented as the
original can only cap `latest` (the original cannot be later than any later publish or update), which is
enough to show a posting is too old but never enough to qualify it.

A job qualifies for the 48-hour shortlist only when `earliest` is within the window. If the latest
possible original publication is outside the window it is stale. Everything else is freshness-unverified.

Provider policy, checked Dec 18, 2026 against each provider's documentation:
- TheirStack `date_posted` "Date when the job was posted" (when it went live at the source), date only,
  timezone not documented. Earliest plausible instant: 00:00 of that date at UTC+14; latest: 23:59:59 at
  UTC-12. Ignored when the job is flagged `reposted` or has `date_reposted`, because the docs do not say
  whether `date_posted` then refers to the original.
- Greenhouse `first_published`: an undocumented example field. Upper bound only (`updated_at` is not a bound,
  because a draft can change before it is published).
- Ashby `publishedAt` "when the job was last published". Upper bound only.
- Lever: the documented postings fields carry no date. No evidence.
"""
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone

WINDOW = timedelta(hours=48)
EARLIEST_ZONE = timezone(timedelta(hours=14))
LATEST_ZONE = timezone(timedelta(hours=-12))


@dataclass
class Evidence:
    earliest: datetime | None = None
    latest: datetime | None = None
    notes: list[str] = field(default_factory=list)

    def cap(self, instant: datetime | None, note: str):
        if instant is not None:
            self.latest = instant if self.latest is None else min(self.latest, instant)
            self.notes.append(note)

    def merge(self, other: "Evidence") -> "Evidence":
        """Intersect two intervals for the same posting."""
        earliest = max(filter(None, (self.earliest, other.earliest)), default=None)
        latest = min(filter(None, (self.latest, other.latest)), default=None)
        return Evidence(earliest, latest, [*self.notes, *other.notes])

    def disagrees(self) -> bool:
        return self.earliest is not None and self.latest is not None and self.earliest > self.latest

    def state(self, now: datetime) -> str:
        return "unverified" if self.disagrees() else status(self.earliest, self.latest, now)


def stored_evidence(db) -> dict[str, Evidence]:
    """Combine recorded original-publication bounds for each active job."""
    grouped: dict[str, Evidence] = {}
    for row in db.execute("""SELECT s.job_id, s.published_earliest, s.published_latest, s.date_evidence
                             FROM discovery_sources s JOIN jobs j ON j.id = s.job_id
                             WHERE j.archived_at IS NULL ORDER BY s.run_id"""):
        job_id = row["job_id"]
        evidence = Evidence(instant(row["published_earliest"]), instant(row["published_latest"]),
                            json.loads(row["date_evidence"]))
        grouped[job_id] = grouped[job_id].merge(evidence) if job_id in grouped else evidence
    return grouped


def instant(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


def day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def theirstack(job: dict) -> Evidence:
    evidence = Evidence()
    posted = day(job.get("date_posted"))
    if posted is None:
        evidence.notes.append("TheirStack gave no posting date.")
        return evidence
    latest = datetime.combine(posted, time(23, 59, 59), LATEST_ZONE).astimezone(UTC)
    if job.get("reposted") or job.get("date_reposted"):
        evidence.notes.append(f"TheirStack marks this job as reposted (posted {posted}); the original date is unclear.")
        return evidence
    evidence.earliest = datetime.combine(posted, time(0), EARLIEST_ZONE).astimezone(UTC)
    evidence.latest = latest
    evidence.notes.append(f"TheirStack posting date {posted} (day only; earliest plausible "
                          f"{evidence.earliest:%Y-%m-%d %H:%M} UTC).")
    return evidence


def board(provider: str, raw: dict) -> Evidence:
    evidence = Evidence()
    if provider == "Greenhouse":
        # updated_at is not used: a draft can be edited before it is first published.
        evidence.cap(instant(raw.get("first_published")), "Greenhouse first_published (undocumented; upper bound only).")
    elif provider == "Ashby":
        evidence.cap(instant(raw.get("publishedAt")), "Ashby publishedAt is the last publication (upper bound only).")
    else:
        evidence.notes.append(f"{provider} does not document a posting date.")
    return evidence


def status(earliest: datetime | None, latest: datetime | None, now: datetime) -> str:
    cutoff = now.astimezone(UTC) - WINDOW
    if earliest is not None and earliest >= cutoff:
        return "qualified"
    if latest is not None and latest < cutoff:
        return "stale"
    return "unverified"
