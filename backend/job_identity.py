"""Conservative identity rules for manual intake, discovery and existing rows."""
import re
import unicodedata
from dataclasses import dataclass

from .job_urls import board_for, posting_identity
from .screening import JobInput


def normalized(value: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold()))


def location(job: JobInput) -> str:
    value = normalized(job.posting_location)
    if value in {"us", "u s", "usa", "united states", "remote us", "remote u s", "remote usa", "remote united states"}:
        return "united states"
    if value in {"canada", "remote canada"}:
        return "canada"
    if value not in {"", "remote", "hybrid", "onsite", "unknown"}:
        return value
    text = job.description
    usa = re.search(r"\b(?:USA? base pay range|remote (?:US\b|United States)|anywhere in (?:the )?(?:US\b|United States))", text, re.I)
    canada = re.search(r"\b(?:CAN base pay range|remote Canada|anywhere in Canada)\b", text, re.I)
    return "united states" if usa and not canada else "canada" if canada and not usa else ""


@dataclass(frozen=True)
class Identity:
    links: frozenset[str]
    applications: frozenset[str]
    requisition: str = ""
    company: str = ""
    title: str = ""
    place: str = ""
    workplace: str = "unknown"
    body: str = ""


def identify(job: JobInput | None, urls=()) -> Identity:
    addresses = [str(url) for url in (*urls, job.url if job else None, job.application_url if job else None) if url]
    links = frozenset(key for url in addresses if (key := posting_identity(url)))
    applications = frozenset(key for url in addresses if board_for(url) and (key := posting_identity(url)))
    if not job:
        return Identity(links, applications)
    if job.application_url and not job.application_url.host.endswith(("linkedin.com", "indeed.com")):
        if key := posting_identity(str(job.application_url)):
            applications |= {key}
    requisition = job.requisition_id
    if not requisition and (match := re.search(r"\b(?:requisition|req)\s*(?:id|number|#)\s*[:#]?\s*([A-Z0-9][\w-]{2,})\b",
                                              job.description, re.I)):
        requisition = match[1]
    body = normalized(job.description)
    return Identity(links, applications, requisition.strip().casefold(), normalized(job.company), normalized(job.title),
                    location(job), job.workplace, body if len(body) >= 300 and len(set(body.split())) >= 35 else "")


def hard_conflicts(left: Identity, right: Identity) -> bool:
    return bool((left.company and right.company and left.company != right.company)
                or (left.requisition and right.requisition and left.requisition != right.requisition)
                or (left.applications and right.applications and left.applications.isdisjoint(right.applications)))


def conflicts(left: Identity, right: Identity) -> bool:
    return hard_conflicts(left, right) or bool(
        not left.links.intersection(right.links) and left.place and right.place and left.place != right.place)


def same_job(left: Identity, right: Identity) -> bool:
    if conflicts(left, right):
        return False
    if left.links & right.links:
        return True
    if not left.company or left.company != right.company:
        return False
    if left.requisition and left.requisition == right.requisition:
        return True
    # A long exact description corroborates syndication only when role and geographic scope also agree.
    return bool(left.title and left.title == right.title and left.place and left.place == right.place
                and left.workplace == right.workplace and left.body and left.body == right.body)
