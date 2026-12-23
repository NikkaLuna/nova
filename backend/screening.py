import re
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, HttpUrl, Field, model_validator

from . import geography


FLOOR = 11_000_000
MAX_REQUIRED_YEARS = 6


class PostingDetails(BaseModel, str_strip_whitespace=True):
    required_years: int | None = Field(default=None, ge=0, le=100)
    preferred_years: int | None = Field(default=None, ge=0, le=100)
    required_skills: list[str] = Field(default_factory=list, max_length=100)
    preferred_skills: list[str] = Field(default_factory=list, max_length=100)
    education: str = Field(default="", max_length=3000)
    travel: str = Field(default="", max_length=3000)
    on_call: str = Field(default="", max_length=3000)
    clearance: str = Field(default="", max_length=3000)
    employment_terms: str = Field(default="", max_length=300)
    concerns: list[str] = Field(default_factory=list, max_length=30)


class JobInput(BaseModel, str_strip_whitespace=True):
    title: str = Field(default="", max_length=160)
    company: str = Field(default="", max_length=160)
    url: HttpUrl | None = None
    application_url: HttpUrl | None = None
    posting_location: str = Field(default="", max_length=500)
    requisition_id: str = Field(default="", max_length=160)
    description: str = Field(default="", max_length=30_000)
    workplace: Literal["remote", "hybrid", "onsite", "unknown"] = "unknown"
    texas: Literal["allowed", "excluded", "unknown"] = "unknown"
    employment: Literal["permanent", "contract", "contract_to_hire", "unknown"] = "unknown"
    employer_maturity: Literal["established", "startup", "unknown"] = "unknown"
    sector: Literal["finance", "government", "other", "unknown"] = "unknown"
    industry: str = Field(default="", max_length=160)
    posted_at: date | None = None
    verified_at: datetime | None = None
    details: PostingDetails = Field(default_factory=PostingDetails)
    salary_min: int | None = Field(default=None, ge=0, le=1_000_000_000)
    salary_max: int | None = Field(default=None, ge=0, le=1_000_000_000)

    @model_validator(mode="after")
    def validate_intake(self):
        if not (self.url or self.description):
            raise ValueError("Add a posting URL or paste the description.")
        if self.salary_min is not None and self.salary_max is not None:
            if self.salary_min > self.salary_max:
                raise ValueError("Salary ceiling must be at least the salary minimum.")
        return self


class Result(StrEnum):
    PASS = "pass"
    REVIEW = "review"
    EXCLUDE = "exclude"


class Finding(BaseModel):
    level: Result
    rule: str
    excerpt: str


class Screening(BaseModel):
    status: Result
    findings: list[Finding]
    # None only on screenings stored before geographic eligibility existed. Those are reassessed at startup.
    geography: Literal["eligible", "verify", "excluded"] | None = None


GEOGRAPHY_RULES = {geography.OUTSIDE, geography.CONFIRM}


def geography_rules(place: "geography.Place") -> set[str]:
    return GEOGRAPHY_RULES | ({f"{place.region} residents excluded"} if place.region else set())


def scoring_allowed(screening: Screening) -> bool:
    """Geographic eligibility is a hard gate. Ineligible or unverified jobs are never scored or evaluated."""
    return screening.status != Result.EXCLUDE and screening.geography not in {"verify", "excluded"}


YEARS = re.compile(
    r"\b(\d+)(?:\s*(?:[-–—]|to)\s*\d+|\+)?\s+years?\b",
    re.IGNORECASE,
)
PRIMARY = re.compile(r"\b(primary|main|most work|centered on|full.time)\b", re.IGNORECASE)
DUTIES = re.compile(
    r"\b(devops|infrastructure|production clusters|react interfaces|front.end|"
    r"mathematical optimization|training objectives|sql report|stored procedure)",
    re.IGNORECASE,
)
CLEARANCE = re.compile(r"\b(?:(?:security|secret|active)\s+)?clearance\b", re.IGNORECASE)


def required_years(excerpt: str) -> list[int]:
    text = excerpt.lower()
    required = re.compile(r"\b(require[ds]?|minimum|at least|must)\b")
    if not required.search(text):
        return []
    years = []
    matches = list(YEARS.finditer(text))
    for index, match in enumerate(matches):
        prefix = text[matches[index - 1].end() if index else 0:match.start()]
        suffix = text[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(text)]
        if re.search(r"\b(preferred|nice to have)\s*[:(]?\s*$", prefix):
            continue
        if re.match(r"\s*(?:of [\w -]+? )?(?:is )?preferred\b", suffix):
            continue
        years.append(int(match[1]))
    return years


def text_findings(description: str) -> list[Finding]:
    findings = []
    for excerpt in re.split(r"(?<=[.!?])\s+|\n+", description):
        if not excerpt.strip():
            continue
        text = excerpt.lower()
        years = required_years(excerpt)
        if years and max(years) > MAX_REQUIRED_YEARS:
            alternative = re.search(r"\bor\b", text)
            if not alternative or min(years) > MAX_REQUIRED_YEARS:
                level = Result.REVIEW if alternative else Result.EXCLUDE
                findings.append(Finding(level=level, rule="Required experience or alternative path",
                                        excerpt=excerpt))
        if CLEARANCE.search(text) and not re.search(
            r"\bno [^.]*clearance|clearance (?:is )?not required", text
        ):
            optional = re.search(r"\b(may|optional|preferred)\b", text)
            mandatory = re.search(r"\b(must|required|requires|mandatory)\b", text)
            findings.append(Finding(level=Result.EXCLUDE if mandatory and not optional else Result.REVIEW,
                                    rule="Security clearance", excerpt=excerpt))
        if PRIMARY.search(text) and DUTIES.search(text):
            primary_duty = re.split(r"\b(?:occasional(?:ly)?|collaborate|supporting|secondary)\b", text)[0]
            # Direct AI workflow work can have substantial supporting infrastructure duties.
            primary_duty = re.split(r"\b(?:improve ci/cd|introduce terraform)\b", primary_duty)[0]
            if DUTIES.search(primary_duty):
                findings.append(Finding(level=Result.EXCLUDE, rule="Incompatible primary duties",
                                        excerpt=excerpt))
        if re.search(r"responsibilities unavailable|only tags supplied|duties (?:unclear|unavailable)", text):
            findings.append(Finding(level=Result.REVIEW, rule="Core duties need evidence", excerpt=excerpt))
    return findings


def geography_findings(job: JobInput, place: "geography.Place") -> tuple[str, list[Finding]]:
    found = geography.assess(job.title, job.posting_location, job.description, job.texas, place)
    if not found.rule:
        return found.status, []
    level = Result.EXCLUDE if found.status == "excluded" else Result.REVIEW
    return found.status, [Finding(level=level, rule=found.rule, excerpt=found.excerpt)]


def status_of(findings: list[Finding]) -> Result:
    levels = {finding.level for finding in findings}
    return Result.EXCLUDE if Result.EXCLUDE in levels else Result.REVIEW if levels else Result.PASS


def screen(job: JobInput, place: "geography.Place | None" = None) -> Screening:
    place = place or geography.Place()
    evidence = "\n".join(filter(None, (job.description, job.details.clearance)))
    findings = list({(item.rule, item.excerpt): item for item in text_findings(evidence)}.values())

    def add(level: Result, rule: str, excerpt: str):
        findings.append(Finding(level=level, rule=rule, excerpt=excerpt))

    has_years_finding = any(item.rule == "Required experience or alternative path" for item in findings)
    if job.details.required_years is not None and job.details.required_years > MAX_REQUIRED_YEARS and not has_years_finding:
        add(Result.EXCLUDE, "Required experience or alternative path",
            f"Required minimum entered for this posting: {job.details.required_years} years")

    if job.workplace in {"hybrid", "onsite"}:
        add(Result.EXCLUDE, "Remote only", f"Workplace: {job.workplace}")
    elif job.workplace == "unknown":
        add(Result.REVIEW, "Confirm remote work", "Workplace: unknown")
    if job.texas == "excluded":
        add(Result.EXCLUDE, "Must allow Texas", "Texas eligibility: excluded")
    elif job.texas == "unknown":
        add(Result.REVIEW, "Confirm Texas eligibility", "Texas eligibility: unknown")
    if job.employment == "contract":
        add(Result.EXCLUDE, "Standard contract", "Employment: contract")
    elif job.employment == "contract_to_hire":
        add(Result.REVIEW, "Contract-to-hire", "Employment: contract-to-hire")
    elif job.employment == "unknown":
        add(Result.REVIEW, "Confirm employment type", "Employment: unknown")
    if job.salary_max is not None and job.salary_max < FLOOR:
        add(Result.EXCLUDE, "Salary ceiling below $110,000", f"Annual ceiling: ${job.salary_max / 100:,.2f}")
    elif job.salary_min is not None and job.salary_min < FLOOR:
        add(Result.REVIEW, "Pay may fall below $110,000", f"Annual lower bound: ${job.salary_min / 100:,.2f}")
    elif job.salary_min is None:
        add(Result.REVIEW, "Confirm annual salary", "Annual lower bound: unknown")
    if not job.description or not job.title or not job.company:
        add(Result.REVIEW, "Incomplete posting", "Add the title, company and original description for review.")
    eligibility, located = geography_findings(job, place)
    findings.extend(located)
    return Screening(status=status_of(findings), findings=findings, geography=eligibility)


def fixture_placement(*, description: str, alignment: str, verified_years: int,
                      years: int | None, mandatory_years: bool, salary_low: int,
                      salary_high: int) -> tuple[str, list[str]]:
    """Place structured synthetic examples. Candidate evidence review belongs to phase 2."""
    warnings = []
    if salary_high < FLOOR:
        return "excluded", ["Salary ceiling below $110,000"]
    if salary_low < FLOOR:
        warnings.append("Pay may fall below $110,000")
    if alignment == "primary_infrastructure":
        return "excluded", [*warnings, "Incompatible primary duties"]
    if mandatory_years and years is not None:
        if years > MAX_REQUIRED_YEARS:
            return "excluded", [*warnings, "Required experience exceeds six years"]
        if years > verified_years:
            warnings.append(f"Requires {years} years and fixture verifies {verified_years}")
            if years >= 5 and salary_high > 20_000_000:
                warnings.append("High-pay shortlist rule applies to this required tenure gap")
            return "opportunities_only", warnings
    if alignment == "core_seniority_gap":
        return "opportunities_only", [*warnings, "Comparable specialty ownership is missing"]
    if alignment == "domain_gap":
        return "worth_reviewing", [*warnings, description.split(", ")[-1]]
    if alignment == "mixed_ai_automation":
        return "worth_reviewing", [
            *warnings, "Supporting infrastructure ownership", "Up to 20 travel days annually",
            "In-person final interview",
        ]
    return "daily", warnings
