import re
from datetime import date
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .inventory import Fact, usable
from .positioning import Positioning
from .roles import FOCUS_FLOOR, RolePreferences, role_focus, role_tier
from .screening import FLOOR, YEARS, Result, required_years
from .store import Job


Dimension = Literal["Technical alignment", "Responsibilities", "Technical ownership",
                    "Experience and seniority", "Compensation", "Advancement", "Role focus"]
Level = Literal["direct", "transferable", "gap", "unknown"]
# Role focus is how much of the described work is the owner's target work (roles.py). The rest is inventory evidence.
WEIGHTS = {"Technical alignment": 21, "Responsibilities": 18, "Technical ownership": 10,
           "Experience and seniority": 7, "Compensation": 7, "Advancement": 7, "Role focus": 30}
TOPICS = ("python", "apis", "langchain", "document automation", "sql", "typescript", "react",
          "salesforce", "terraform", "ci/cd", "etl", "integrations", "data pipelines",
          "ai workflows", "automation", "software development", "machine learning", "agent architecture",
          "evaluation", "monitoring", "java", "javascript", "aws", "azure", "gcp", "snowflake",
          "airflow", "kubernetes", "docker", "fastapi", "django", "flask", "postgresql", "redis",
          "kafka", "spark", "data modeling", "system design", "observability", "backend services", "ai agents",
          "version control", "workflow orchestration", "event-driven systems", "production software",
          "llm", "openai", "structured extraction", "error handling", "microservices")
# Other wordings of the same topic, so postings and inventory facts meet on one name.
ALIASES = {"llm": r"llms?|large language models?|generative ai|gen[ -]?ai",
           "backend services": r"back[ -]?end",
           "structured extraction": r"structured (?:data )?extraction|document (?:intelligence|processing|extraction)|"
                                    r"(?:text|multi-entity) extraction|attachment ingestion",
           "error handling": r"error[ -]handling|retries|bounded retries|fault[ -]toleran(?:t|ce)|exception handling",
           "microservices": r"micro[ -]?services?"}
REVIEWABLE_TOOLS = {"salesforce", "terraform", "ci/cd", "monitoring"}
TRANSFER = {"langchain": {"ai workflows"}, "ai workflows": {"langchain"},
            "document automation": {"automation"}, "integrations": {"apis"},
            "backend services": {"apis", "fastapi", "django", "flask"},
            "ai agents": {"langchain", "ai workflows"}, "workflow orchestration": {"airflow", "etl"},
            # Building backends, APIs or Python systems is software development, whatever the job title was.
            "software development": {"backend services", "apis", "python"},
            "production software": {"backend services", "apis", "python"},
            "llm": {"langchain", "openai"}, "openai": {"llm"}, "microservices": {"apis", "backend services"}}
REQUIRED = re.compile(r"\b(?:requirements|requires?|required|must|minimum|mandatory)\b", re.I)
PREFERRED = re.compile(r"\b(?:preferred|nice to have|optional)\b", re.I)
CORE = re.compile(r"\b(?:build|design|develop|maintain|implement|own|lead|deliver|create|administer|run)\b", re.I)
SENIOR = re.compile(r"\b(?:architect|standards|independent|independently|senior ownership)\b", re.I)
OWNERSHIP = re.compile(r"\b(?:own|ownership|lead|architect)\b", re.I)
EXPLICIT_OWNERSHIP = re.compile(r"^\s*(?:I\s+)?(?:independently\s+)?(?:architected|owned)\s+[^.;\n]{0,90}"
                                r"\b(?:api|service|platform|system|architecture|pipeline|application|workflow)s?\b", re.I)
GROWTH = re.compile(r"\b(?:mentorship|mentoring|professional development|promotion)\b", re.I)
CONCERNS = {
    "On-call": r"\bon[- ]call\b",
    "Overtime": r"\b(?:overtime|weekends|after[- ]hours)\b",
    "Staffing": r"\b(?:thin staffing|lean team|sole engineer)\b",
    "Travel": r"\btravel\b",
    "In-person interview": r"\bin[- ]person\b[^.]*\binterview\b",
    "Supporting infrastructure": r"\b(?:terraform|ci/cd|infrastructure)\b",
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Requirement(StrictModel):
    dimension: Dimension
    topic: str = Field(min_length=1, max_length=120)
    required: bool
    excerpt: str = Field(min_length=1, max_length=2000)
    years: int | None = Field(default=None, ge=1, le=100)
    relevant_topics: list[str] = Field(default_factory=list)


class Criterion(Requirement):
    level: Level
    fact_ids: list[str] = Field(max_length=1000)


class Concern(StrictModel):
    label: str
    excerpt: str


class Evidence(StrictModel):
    criteria: list[Criterion] = Field(max_length=300)
    concerns: list[Concern] = Field(max_length=100)
    confidence: Literal["limited", "moderate"]


class Component(BaseModel):
    dimension: Dimension
    fit: int | None


class EvaluationSummary(BaseModel):
    score: int | None
    coverage: int
    band: str
    placement: Literal["recommended", "worth_reviewing", "opportunities_only"]
    provisional: bool
    career_priority: int
    employer_preference: int


class Evaluation(EvaluationSummary):
    reason: str
    components: list[Component]
    criteria: list[Criterion]
    concerns: list[Concern]
    facts: dict[str, str]
    portfolio_fact_ids: list[str] = Field(default_factory=list)
    unreviewed_fact_ids: list[str]
    gaps: list[str]
    confidence: Literal["limited", "moderate"]
    recorded_at: str
    as_of: date


def normalize(value: str) -> str:
    return " ".join(value.split())


def mentions(topic: str, text: str) -> bool:
    if topic in ALIASES:
        return bool(re.search(rf"(?<!\w)(?:{ALIASES[topic]})(?!\w)", text, re.I))
    suffix = "s?" if topic in {"api", "integration"} else ""
    return bool(re.search(rf"(?<!\w){re.escape(topic)}{suffix}(?!\w)", text, re.I))


def topic_name(topic: str) -> str:
    return {"api": "apis", "integration": "integrations"}.get(topic, topic)


def find_topics(excerpt: str, fact_topics: set[str]) -> list[str]:
    names = fact_topics | set(TOPICS)
    return sorted(topic for topic in names if mentions({"apis": "api", "integrations": "integration"}.get(topic, topic), excerpt))


def posting_plan(description: str, facts: list[Fact]) -> tuple[list[Requirement], list[Concern]]:
    requirements = []
    concerns = []
    headings = {"requirements": True, "qualifications": True, "minimum qualifications": True,
                "what you’ll need": True, "what you'll need": True, "preferred qualifications": False,
                "nice to have": False, "responsibilities": None, "what you will do": None,
                "what you’ll do": None, "what you'll do": None, "pay & perks": None,
                "benefits": None, "interview process": None}
    section = None
    fact_topics = {topic_name(normalize(skill.lower())) for fact in facts for skill in fact.source.skills}
    role_topics = find_topics(description, fact_topics)
    for excerpt in (normalize(part) for part in re.split(r"(?<=[.!?])\s+|\n+", description)):
        if not excerpt or len(excerpt) > 2000:
            continue
        heading = excerpt.lower().rstrip(":")
        if heading in headings:
            section = headings[heading]
            continue
        preferred = bool(PREFERRED.search(excerpt))
        required = (section is True or bool(REQUIRED.search(excerpt))) and not preferred
        primary_clause = re.split(r",\s*(?=improve\b|introduce\b|support\b|assist\b)", excerpt, maxsplit=1, flags=re.I)[0]
        primary_topics = find_topics(primary_clause, fact_topics)
        topics = find_topics(excerpt, fact_topics)
        core = bool(CORE.search(excerpt)) and not preferred
        alternatives = required and len(topics) > 1 and bool(re.search(r"\bor\b", excerpt, re.I))
        for topic in topics:
            if not (core or required or preferred or section is not None):
                continue
            requirements.append(Requirement(dimension="Technical alignment", topic=topic,
                                             required=required and not alternatives, excerpt=excerpt))
            if core and topic in primary_topics:
                requirements.append(Requirement(dimension="Responsibilities", topic=topic,
                                                 required=required, excerpt=excerpt))
            if OWNERSHIP.search(excerpt) and core and topic in primary_topics:
                requirements.append(Requirement(dimension="Technical ownership", topic=topic,
                                                 required=required or bool(SENIOR.search(excerpt)), excerpt=excerpt))
        if core and not primary_topics:
            requirements.append(Requirement(dimension="Responsibilities", topic="unclassified duty",
                                             required=required, excerpt=excerpt))
        minima = required_years(excerpt)
        years_required = bool(minima) or required
        if not minima and (required or preferred) and "not required" not in excerpt.lower():
            minima = [int(match[1]) for match in YEARS.finditer(excerpt)]
        if minima:
            years = min(minima) if re.search(r"\bor\b", excerpt, re.I) else max(minima)
            requirements.append(Requirement(dimension="Experience and seniority",
                                             topic=topics[0] if len(topics) == 1 else "relevant experience",
                                             required=years_required, excerpt=excerpt, years=years,
                                             relevant_topics=topics or role_topics))
        elif required and (not topics or alternatives):
            topic = "unclassified alternative" if alternatives else "unclassified requirement"
            requirements.append(Requirement(dimension="Technical alignment", topic=topic,
                                             required=True, excerpt=excerpt))
        if GROWTH.search(excerpt):
            requirements.append(Requirement(dimension="Advancement", topic="mentorship or development",
                                             required=False, excerpt=excerpt))
        for label, pattern in CONCERNS.items():
            if re.search(pattern, excerpt, re.I):
                concerns.append(Concern(label=label, excerpt=excerpt))
    # Repeated identical snippets should not add score weight.
    return (
        list({item.model_dump_json(): item for item in requirements}.values())[:300],
        list({item.model_dump_json(): item for item in concerns}.values())[:100],
    )


def verified_intervals(facts: list[Fact], as_of: date) -> tuple[int, list[str]]:
    spans = []
    for fact in facts:
        claim = fact.source
        end = as_of if claim.ongoing else claim.end_date
        if claim.start_date and end and claim.start_date < min(end, as_of):
            spans.append((claim.start_date, min(end, as_of), claim.id))
    latest = date.min
    total = 0
    for start, end, _ in sorted(spans):
        if end > latest:
            total += (end - max(latest, start)).days
            latest = end
    return total, sorted({fact_id for _, _, fact_id in spans})


def day_requirement(as_of: date, years: int) -> int:
    try:
        start = as_of.replace(year=as_of.year - years)
    except ValueError:
        start = as_of.replace(year=as_of.year - years, day=28)
    return (as_of - start).days


def support(requirement: Requirement, facts: list[Fact], as_of: date, explicit_ownership=False) -> tuple[Level, list[str]]:
    kinds = {"Responsibilities": {"responsibility", "ownership"}, "Technical ownership": {"ownership"},
             "Experience and seniority": {"tenure"}, "Advancement": {"advancement"}}
    allowed = kinds.get(requirement.dimension)
    relevant = []
    related = []
    for fact in facts:
        claim = fact.source
        ownership = (explicit_ownership and requirement.dimension == "Technical ownership"
                     and claim.kind == "responsibility" and usable(fact) and EXPLICIT_OWNERSHIP.match(claim.text)
                     and requirement.topic in find_topics(re.split(r"[.;\n]", claim.text, maxsplit=1)[0], set()))
        if allowed is not None and claim.kind not in allowed and not ownership:
            continue
        skills = {topic_name(normalize(skill.lower())) for skill in claim.skills}
        skills.update(find_topics(claim.text, set()))
        if portfolio_fact(fact) and requirement.dimension in {"Experience and seniority", "Technical ownership"}:
            continue
        if portfolio_fact(fact) and requirement.dimension in {"Technical alignment", "Responsibilities"}:
            if requirement.topic in skills or skills & TRANSFER.get(requirement.topic, set()):
                related.append(claim.id)
            continue
        if (requirement.topic in skills or
            (requirement.years is not None and skills.intersection(requirement.relevant_topics)) or
            requirement.dimension == "Advancement"):
            relevant.append(fact)
        elif skills & TRANSFER.get(requirement.topic, set()):
            related.append(claim.id)
    if requirement.years is not None:
        days, ids = verified_intervals(relevant, as_of)
        if not ids:
            return "unknown", []
        return ("direct" if days >= day_requirement(as_of, requirement.years) else "gap"), ids
    if relevant:
        return "direct", sorted(fact.source.id for fact in relevant)
    if related:
        return "transferable", sorted(related)
    if requirement.required and requirement.dimension != "Responsibilities" and not requirement.topic.startswith("unclassified"):
        return "gap", []
    return "unknown", []


def portfolio_fact(fact: Fact) -> bool:
    return str(getattr(fact.source, "original_kind", "")).casefold() == "portfolio" or (
        str(getattr(fact.source, "evidence_origin", "")).casefold() == "portfolio"
    )


def score_evidence(job: Job, evidence: Evidence, facts: list[Fact], as_of: date,
                   recorded_at: str, preferences: RolePreferences | None = None,
                   positioning: Positioning | None = None) -> Evaluation:
    preferences = preferences or RolePreferences()
    focus = role_focus(job.title, job.description, preferences)
    personalized = positioning and positioning.enabled and not job.synthetic
    criteria = evidence.criteria
    if personalized:
        adjusted = []
        for item in criteria:
            if item.dimension == "Technical ownership" and item.level != "direct":
                level, ids = support(item, facts, as_of, explicit_ownership=True)
                if level == "direct":
                    item = item.model_copy(update={"level": level, "fact_ids": ids})
            adjusted.append(item)
        criteria = adjusted
    values = {"direct": Fraction(1), "transferable": Fraction(1, 2), "gap": Fraction(0)}
    components = []
    weighted = Fraction(0)
    coverage = 0
    for dimension, weight in WEIGHTS.items():
        # A topic mentioned in several places counts once in its dimension.
        known = {}
        for criterion in criteria:
            if criterion.dimension == dimension and criterion.level in values:
                level = values[criterion.level]
                known[criterion.topic] = min(known.get(criterion.topic, level), level)
        if dimension == "Compensation" and job.salary_min is not None and job.salary_min >= FLOOR:
            preferred = 12_000_000
            if personalized:
                target = positioning.salary(job.title)
                preferred = min(max(positioning.preferred, target.low), target.high) * 100
            known["annual pay"] = Fraction(1) if job.salary_min >= preferred else Fraction(1, 2)
        if dimension == "Role focus" and focus is not None:
            known["target work"] = Fraction(focus, 100)
        average = sum(known.values(), Fraction(0)) / len(known) if known else None
        if average is not None:
            weighted += average * weight
            coverage += weight
        components.append(Component(dimension=dimension, fit=round(100 * average) if average is not None else None))

    core = [item for item in criteria if item.dimension == "Responsibilities"]
    supported_work = any(item.level != "unknown" for item in criteria
                         if item.dimension in {"Technical alignment", "Responsibilities", "Technical ownership"})
    score = round(100 * weighted / coverage) if coverage and core and supported_work else None
    gaps = [item for item in criteria if item.required and item.level != "direct"]
    binding = [item for item in gaps if item.years or item.dimension == "Technical ownership"]
    cited_ids = {fact_id for item in criteria for fact_id in item.fact_ids}
    unreviewed = [fact.source.id for fact in facts if fact.source.id in cited_ids and fact.status != "approved"
                  and not fact.trusted]
    provisional = (job.screening.status != Result.PASS or score is None or
                   bool(unreviewed) or any(item.level == "unknown" for item in [*gaps, *core]))
    band = ("Unscored" if score is None else "Priority" if score >= 90 else "Strong" if score >= 80
            else "Review" if score >= 70 else "Stretch" if score >= 60 else "Low")
    if gaps and any(item.level != "unknown" for item in gaps):
        band = "Stretch"
    placement = "opportunities_only"
    reason = "Review the evidence and gaps in Opportunities."
    core_direct = bool(core) and sum(item.level == "direct" for item in core) * 2 > len(core)
    mixed = any(item.label == "Supporting infrastructure" for item in evidence.concerns) and any(
        item.topic in {"ai workflows", "langchain", "automation"} for item in core
    )
    if score is None:
        reason = "A reliable score needs core duties and supporting evidence."
    elif binding:
        reason = "Mandatory tenure or specialty ownership needs supporting evidence."
        if any((item.years or 0) >= 5 for item in binding) and (job.salary_max or 0) > 20_000_000:
            reason = "A five- or six-year required tenure gap and a ceiling above $200,000 keep this role off the shortlist."
    elif score >= 80 and core_direct and not gaps and not provisional and not mixed:
        placement, reason = "recommended", "Strong direct support for the work and available requirements."
    elif score >= 80 and core_direct and not gaps and unreviewed:
        placement, reason = "worth_reviewing", "Strong alignment based on inventory evidence that has yet to be reviewed."
    elif core_direct and (gaps or evidence.concerns) and all(item.topic in REVIEWABLE_TOOLS for item in gaps):
        placement, reason = "worth_reviewing", "Strong core alignment with specific gaps or conditions to review."
    if score is not None and focus is not None and focus < FOCUS_FLOOR:
        placement, reason = "opportunities_only", "Mostly ETL, SQL, reporting or BI work, which you ranked lower."
    return Evaluation(
        score=score, band=band, coverage=coverage, placement=placement, provisional=provisional,
        career_priority=role_tier(job.title, preferences),
        employer_preference={"established": 1, "startup": -1, "unknown": 0}[job.employer_maturity]
        - int(job.sector == "finance"),
        reason=reason, components=components, criteria=criteria, concerns=evidence.concerns,
        facts={fact.source.id: fact.source.text for fact in facts if fact.source.id in cited_ids},
        portfolio_fact_ids=[fact.source.id for fact in facts if fact.source.id in cited_ids and portfolio_fact(fact)],
        unreviewed_fact_ids=unreviewed,
        gaps=list(dict.fromkeys(f"{item.topic}: {item.level} — {item.excerpt}" for item in gaps)),
        confidence=evidence.confidence, recorded_at=recorded_at, as_of=as_of,
    )

