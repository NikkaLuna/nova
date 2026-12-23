"""Evidence-based résumé and cover letter drafting, validation and two-page fitting.

Selection and scoring are deterministic Python. Bullets start as the exact text of inventory facts.
Any rewritten line (owner edit or opt-in OpenAI proposal) must cite facts and may not introduce numbers
or technologies that those facts and the approved profile do not contain (AI_REQUIREMENTS.md).
"""
import math
import re
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .budget import CENTRAL
from .evaluation import evaluation_text
from .evidence import TOPICS, find_topics, mentions, normalize, portfolio_fact
from .inventory import Fact, usable, withheld
from .profile import ProfileItem
from .positioning import Positioning, TRACKS, Track
from .roles import has_term
from .store import Job
from .word_pages import Measurement, Renderer, RendererUnavailable
from .word_template import (LETTER_DEFAULT, SEPARATOR, SKILLS_LABEL, Block, ResumePlan,
                            TemplateStructure, apply_spacing, keep_blocks,
                            render_letter, render_resume, visible_text)


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
CADENCE = re.compile(r"\b(?:daily|weekly|monthly|quarterly|annually|yearly|per\s+(?:day|week|month|quarter|year)|"
                     r"each\s+(?:day|week|month|quarter|year)|every\s+(?:day|week|month|quarter|year))\b", re.I)
WINDOW = re.compile(r"\b(?:validation|test|measurement|observation|evaluation|monitoring|pilot)\s+"
                    r"(?:window|period|run|sample)\b", re.I)
DELIVERY = re.compile(r"\b(?:independently\s+(?:architected|built|designed|implemented)|architected|owned|"
                      r"technical ownership|sole (?:engineer|implementer)|led|mentored|onboarded)\b", re.I)
OUTCOME = re.compile(r"\b(?:reduced|increased|cut|improved|accelerated|avoided|avoiding|saved|processed|validated|"
                     r"without (?:failures|errors)|match rate)\b", re.I)
RESPONSIBILITY_CLAIMS = {
    "independent or sole ownership": re.compile(r"\b(?:independently|sole (?:engineer|implementer|owner)|"
                                                r"single-handedly)\b", re.I),
    "architectural ownership": re.compile(r"\b(?:architected|architectural ownership|owned the architecture)\b", re.I),
    "personnel management": re.compile(r"\b(?:direct reports?|managed (?:an? |the |my )?(?:team|engineers|staff)|"
                                       r"personnel management)\b", re.I),
}
# Related work can use different language on the posting and in the inventory.
AI_DUTIES = (
    (("retrieve external context", "give ai agents access", "grounded responses", "retrieval"),
     ("grounded", "structured extraction", "api resolution", "retrieve")),
    (("cost", "latency", "performance degradation"),
     ("avoided", "avoiding", "latency", "inference controls", "rate limits")),
    (("test coverage", "evaluation suites", "monitor deployed models", "running safely in production"),
     ("validated", "validation", "automated testing", "bounded retries", "telemetry")),
)
MARKDOWN = re.compile(r"\*\*|__|`")
MIN_BULLETS = {"engagement": 2, "position": 2, "project": 1}
DEFAULT_BULLETS = {"engagement": 4, "position": 3, "project": 2}


class Line(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:10])
    text: str = Field(min_length=1, max_length=1200)
    fact_ids: list[str] = Field(default_factory=list, max_length=20)
    lead_in: str = Field(default="", max_length=120)
    rationale: str = Field(default="", max_length=600)
    origin: Literal["template", "inventory", "local", "openai", "owner"] = "inventory"


class Group(BaseModel):
    item_id: str
    bullets: list[Line]
    candidates: list[str] = Field(default_factory=list)
    portfolio_section: str = ""             # Exact inventory section for a portfolio project without a profile item.
    owner_order: bool = False               # The owner arranged these bullets: fitting never adds, removes or reorders them.


class ResumeContent(BaseModel):
    kind: Literal["resume"] = "resume"
    summary: Line
    skills: list[str]
    skill_evidence: dict[str, str] = Field(default_factory=dict)
    groups: list[Group]
    items: list[str]                       # Included profile item IDs, in document order.
    notes: list[str] = Field(default_factory=list)
    balanced_pages: list[int] = Field(default_factory=list)
    protect_breaks: bool = False


class CoverContent(BaseModel):
    kind: Literal["cover_letter"] = "cover_letter"
    greeting: str = "Dear Hiring Team,"
    paragraphs: list[Line]
    closing: str = "Sincerely,"
    notes: list[str] = Field(default_factory=list)
    # Index into word_template.LETTER_LAYOUTS, chosen by the page check. No upper limit, so a letter saved under an
    # older, longer list still opens; rendering uses the last step for it.
    layout: int = Field(default=LETTER_DEFAULT, ge=0)


Content = ResumeContent | CoverContent


def clean(text: str) -> str:
    return normalize(MARKDOWN.sub("", text))


def numbers(text: str) -> set[str]:
    return {match.replace(",", "") for match in NUMBER.findall(text)}


def job_keywords(job: Job, facts: list[Fact]) -> tuple[set[str], set[str]]:
    text = evaluation_text(job)
    skills = {skill.lower() for fact in facts for skill in fact.source.skills}
    found = set(find_topics(text, skills))
    required = found | {skill.lower() for skill in job.details.required_skills}
    preferred = {skill.lower() for skill in job.details.preferred_skills}
    return required, preferred


def fact_terms(fact: Fact) -> set[str]:
    return set(find_topics(fact.source.text, {skill.lower() for skill in fact.source.skills})) | {
        skill.lower() for skill in fact.source.skills}


def relevance(fact: Fact, required: set[str], preferred: set[str]) -> float:
    terms = fact_terms(fact)
    return 3 * len(terms & required) + len(terms & preferred) + (0.5 if usable(fact) else 0) \
        + (0.25 if numbers(fact.source.text) else 0)


WORD = re.compile(r"[a-z][a-z0-9+#]*")
STOPWORDS = set("""a an and are as at be been by for from has have in into is it its of on or our that the their this to
we with you your will can who what which while within across over per via using use used including include such
experience experiences team teams work working role roles ability strong years year plus new more most other
engineer engineering senior junior level ii iii""".split())
AI_WORDS = {"llm", "llms", "genai", "openai", "gpt", "rag", "langchain", "agentic", "agents", "agent", "prompt",
            "prompts", "inference", "embeddings", "ml", "nlp"}


def word_list(text: str) -> list[str]:
    found = [word for word in WORD.findall(text.lower()) if word not in STOPWORDS and (len(word) > 2 or word in {"ai", "ml"})]
    return found + ["ai" for word in found if word in AI_WORDS]


def words(text: str) -> set[str]:
    return set(word_list(text))


LEXICAL_SCALE = 6


def lexical_scores(job: Job, facts: list[Fact]) -> dict[str, float]:
    """Overlap between each fact and the words the posting stresses, scaled to 0–6.

    Complements the fixed technology vocabulary, so wording such as "LLM" or "AI automation" still counts. A posting
    word counts only if the posting repeats it or it is in the title (boilerplate mentioned once is ignored), and it
    counts more the more often the posting uses it and the rarer it is across the inventory. Only ranks existing
    facts; never adds anything.
    """
    if not facts:
        return {}
    frequency_in_posting: dict[str, int] = {}
    for word in word_list(evaluation_text(job)):
        frequency_in_posting[word] = frequency_in_posting.get(word, 0) + 1
    title = words(job.title)
    stressed = {word: math.log(1 + count) for word, count in frequency_in_posting.items() if count > 1 or word in title}
    tokens = {fact.source.id: words(fact.source.text) for fact in facts}
    spread: dict[str, int] = {}
    for found in tokens.values():
        for word in found:
            spread[word] = spread.get(word, 0) + 1
    raw = {fact_id: sum((math.log(len(facts) / spread[word]) + 0.5) * stressed[word] for word in found if word in stressed)
           for fact_id, found in tokens.items()}
    top = max(raw.values(), default=0) or 1
    return {fact_id: round(LEXICAL_SCALE * value / top, 3) for fact_id, value in raw.items()}


def ordered_items(items: list[ProfileItem]) -> list[ProfileItem]:
    return [item for item in sorted(items, key=lambda entry: entry.sort) if item.status != "rejected"]


def template_index(item: ProfileItem, template_id: str) -> int | None:
    return next((source["index"] for source in item.sources
                 if source.get("source") == "template" and source.get("template") == template_id), None)


def group_bullet_count(structure: TemplateStructure, index: int | None, kind: str) -> int:
    if index is None:
        return DEFAULT_BULLETS[kind]
    count = 0
    for slot in structure.slots[index + 1:]:
        if slot.role == "bullet":
            count += 1
        elif slot.role not in {"spacer"}:
            break
    return count or DEFAULT_BULLETS[kind]


SKILL_CATALOG = {
    "Python": ("Python",), "SQL": ("SQL", "T-SQL"), "Azure OpenAI": ("Azure OpenAI",),
    "Vertex AI": ("Vertex AI",), "LangChain": ("LangChain",), "Microsoft Graph": ("Microsoft Graph",),
    "OAuth 2.0": ("OAuth 2.0",), "REST APIs": ("REST API",), "Structured Validation": ("structured validation", "validated response contracts"),
    "LLM Orchestration": ("LLM orchestration", "enterprise LLM workflows"), "SQLite": ("SQLite",),
    "SQL Server": ("SQL Server",), "Automated Testing": ("automated testing", "unit and integration testing", "regression testing"),
    "Observability": ("observability", "performance instrumentation"), "Persistent Deduplication": ("persistent deduplication", "persistent pre-inference duplicate detection"),
    "API Integration": ("API integration", "API integrations"), "Deterministic Business Logic": ("business rules", "deterministic logic", "deterministic/LLM"),
    "Entity Resolution": ("entity resolution", "multi-identifier API resolution"), "Git": ("Git",), "Docker": ("Docker",),
    "Azure Data Factory": ("Azure Data Factory",), "Azure Synapse": ("Azure Synapse",), "OpenShift": ("OpenShift",),
    "Pydantic": ("Pydantic",), "RAG": ("RAG", "retrieval augmented generation"),
}


def supports_skill(fact: Fact, skill: str) -> bool:
    return usable(fact) and not portfolio_fact(fact) and any(
        has_term(term, fact.source.text) for term in SKILL_CATALOG.get(skill, ()))


def positioned_skills(job: Job, professional: list[Fact], used: set[str], scores: dict[str, float]):
    posting = f"{job.title} {job.description}"
    ranked = sorted(professional, key=lambda fact: (fact.source.id not in used, -scores[fact.source.id], fact.source.id))
    selected = {}
    for skill, terms in SKILL_CATALOG.items():
        fact = next((fact for fact in ranked if supports_skill(fact, skill)), None)
        if fact:
            direct = any(has_term(term, posting) for term in terms)
            selected[skill] = ((not direct, fact.source.id not in used), fact.source.id)
    result = sorted(selected, key=lambda skill: selected[skill][0])
    if "REST APIs" in result and "API Integration" in result:
        result.remove("API Integration")
    return {skill: selected[skill][1] for skill in result[:19]}


def synthesis(facts: list[Fact], focus: tuple[Track, ...]) -> Line | None:
    def first(*terms):
        return next((fact for fact in facts if all(has_term(term, fact.source.text) for term in terms)), None)

    owner = first("independently architected", "Python", "AI")
    hybrid = next((fact for fact in facts if has_term("LLM", fact.source.text)
                   and has_term("deterministic", fact.source.text)), None)
    leadership = next((fact for fact in facts if re.search(r"\b(?:mentoring|technical onboarding|mentored)\b", fact.source.text, re.I)), None)
    data = next((fact for fact in facts if has_term("CDC", fact.source.text) and has_term("production", fact.source.text)), None)
    if owner and focus[0] in {"backend", "applied_ai", "technical_lead"}:
        sentences = ["Python backend and applied AI engineer with independent ownership of enterprise automation, "
                     "from architecture and integration through production safeguards."]
        sources = [owner]
        if hybrid:
            sentences.append("Designs hybrid LLM systems that pair model capabilities with deterministic processing.")
            sources.append(hybrid)
        if leadership and data:
            sentences.append("Brings hands-on technical leadership and a production data engineering foundation.")
            sources.extend([leadership, data])
        return Line(text=" ".join(sentences), fact_ids=list(dict.fromkeys(f.source.id for f in sources)), origin="local",
                    rationale="Professional identity synthesized from verified enterprise engineering evidence")
    if data and focus[0] == "data":
        return Line(text="Data engineering experience building production change-data-capture systems, with a focus on "
                         "reliable incremental data processing.", fact_ids=[data.source.id], origin="local",
                    rationale="Production data engineering focus")
    if facts:
        terms = [skill for skill in SKILL_CATALOG if supports_skill(facts[0], skill)][:3]
        if terms:
            return Line(text=f"Engineering experience with {join_words(terms)}.", fact_ids=[facts[0].source.id],
                        origin="local", rationale="Target-role capabilities supported by professional evidence")
    return None


def groups_for(items: list[ProfileItem], template_id: str | None = None) -> list[tuple[ProfileItem, list[ProfileItem]]]:
    """Keep client engagements with their template employer even if profile imports changed sort order."""
    live = [item for item in ordered_items(items) if item.kind in {"position", "engagement"}]
    template_parents = {}
    if template_id:
        placed = [(index, item) for item in live if (index := template_index(item, template_id)) is not None]
        parent = None
        for _, item in sorted(placed, key=lambda entry: entry[0]):
            if item.kind == "position":
                parent = item.id
            elif parent is not None:
                template_parents[item.id] = parent
    positions = {item.id: (item, []) for item in live if item.kind == "position"}
    parent = None
    for item in live:
        if item.kind == "position":
            parent = item.id
        elif (owner := template_parents.get(item.id, parent)) in positions:
            positions[owner][1].append(item)
    if template_id:
        for _, engagements in positions.values():
            engagements.sort(key=lambda item: (template_index(item, template_id) is None,
                                               template_index(item, template_id) or item.sort))
    return list(positions.values())


def draft_resume(job: Job, items: list[ProfileItem], facts: list[Fact], structure: TemplateStructure,
                 template_id: str, positioning: Positioning | None = None) -> ResumeContent:
    required, preferred = job_keywords(job, facts)
    focus = positioning.focus(job) if positioning else ()
    roles = section_roles(items)
    scores = fact_scores(job, facts, positioning, roles)
    by_section: dict[str, list[Fact]] = {}
    for fact in facts:
        if fact.status == "rejected" or withheld(fact):
            continue
        by_section.setdefault(fact.source.project_id or "", []).append(fact)

    def ranked(sections: list[str]) -> list[Fact]:
        pool = [fact for section in sections for fact in by_section.get(section, [])]
        return sorted(pool, key=lambda fact: (-scores[fact.source.id], fact.source.id))

    chosen_words: list[set[str]] = []

    def take(pool: list[Fact], count: int) -> tuple[list[Fact], list[str]]:
        selected = []
        for fact in pool:
            found = words(fact.source.text)
            if len(selected) < count and all(overlap(found, other) < 0.8 for other in chosen_words):
                selected.append(fact)
                chosen_words.append(found)
        return selected, [fact.source.id for fact in pool if fact not in selected]

    live = ordered_items(items)
    summaries = [item for item in live if item.kind == "summary"]
    summary = max(summaries, key=lambda item: (len(set(find_topics(item.value.text, set())) & required),
                                               item.status == "approved", -item.sort), default=None)
    skill_items = [item for item in live if item.kind == "skill"]
    wanted = required | preferred

    def matches(item: ProfileItem) -> bool:
        text = item.value.text.lower()
        return text in wanted or any(mentions(keyword, text) or mentions(text, keyword) for keyword in wanted)

    # Posting-relevant approved skills first, then the rest in profile order. Nothing new is added.
    skills = sorted(skill_items, key=lambda item: (not matches(item), item.sort))
    included, groups = [], []
    for position, engagements in groups_for(items, template_id):
        if not position.value.include:
            continue
        included.append(position.id)
        owners = [entry for entry in engagements if entry.value.include] or [position]
        if focus and engagements and positioning.engagement_order:
            order = positioning.engagement_order
            owners.sort(key=lambda item: next((i for i, client in enumerate(order)
                                               if has_term(client, item.value.client)), len(order)))
        redistribute = bool(focus and focus[0] in {"backend", "applied_ai"} and len(owners) > 1)
        if redistribute:
            lead = max(owners, key=lambda item: sum(positioning_strength(fact, focus, required, preferred, job.description)
                                                   for fact in ranked(item.value.sections)[:5]))
            redistribute = any(positioning_strength(fact, focus, required, preferred, job.description)
                               for fact in ranked(lead.value.sections)[:5])
        for owner in owners:
            if owner is not position:
                included.append(owner.id)
            pool = ranked(owner.value.sections)
            count = group_bullet_count(structure, template_index(owner, template_id), owner.kind)
            if redistribute:
                count = 11 if owner == lead else min(6, count)
                if owner != lead:
                    impact = next((fact for fact in pool if usable(fact) and has_term("reduced", fact.source.text)
                                   and numbers(fact.source.text)), None)
                    if impact and impact not in pool[:count]:
                        pool = [*pool[:count - 1], impact, *(fact for fact in pool[count - 1:] if fact != impact)]
            selected, rest = take(pool, count)
            groups.append(Group(item_id=owner.id, bullets=[
                Line(text=clean(fact.source.text), fact_ids=[fact.source.id], origin="inventory",
                     rationale=", ".join(sorted(fact_terms(fact) & (required | preferred))) or "Relevant inventory evidence")
                for fact in selected], candidates=rest))
    projects = [item for item in live if item.kind == "project" and item.value.include]
    inventory_project = None
    if projects and focus and focus[0] == "applied_ai" and any(
        has_term(term, job.description) for term in (*AI_DUTIES[0][0], "clinical data", "unstructured data")
    ) and first_slot(structure, "project") is not None:
        mapped = {section for item in items if item.kind == "project" for section in item.value.sections}
        pools = {section: [fact for fact in ranked([section]) if usable(fact) and portfolio_fact(fact)]
                 for section in by_section if section and section not in mapped}
        # Prefer a project with both document extraction and retrieval evidence for a role that uses external context.
        candidates = {section: pool for section, pool in pools.items()
                      if any(has_term("structured extraction", f.source.text) or has_term("document intelligence", f.source.text)
                             for f in pool)
                      and any(has_term("RAG", f.source.text) or has_term("policy retrieval", f.source.text) for f in pool)}
        if candidates:
            inventory_project = max(candidates, key=lambda section: sum(scores[f.source.id] for f in candidates[section][:3]))
            def project_relevance(item):
                pool = ranked(item.value.sections)
                return sum(scores[f.source.id] for f in pool[:2]) + 3 * sum(
                    any(has_term(term, f.source.text) for term in ("semantic search", "anomaly detection", "MLflow", "playbook retrieval"))
                    for f in pool if usable(f))
            projects.remove(min(projects, key=project_relevance))
    for item in projects:
        included.append(item.id)
        count = group_bullet_count(structure, template_index(item, template_id), "project")
        selected, rest = take(ranked(item.value.sections), count)
        groups.append(Group(item_id=item.id, bullets=[
            Line(text=clean(fact.source.text), fact_ids=[fact.source.id], origin="inventory",
                 rationale="Portfolio evidence") for fact in selected], candidates=rest))
    if inventory_project:
        selected, rest = take(candidates[inventory_project], 4)
        groups.append(Group(item_id=f"inventory-project:{inventory_project}", portfolio_section=inventory_project,
                            bullets=[Line(text=clean(fact.source.text), fact_ids=[fact.source.id], origin="inventory",
                                          rationale="Role-relevant portfolio evidence") for fact in selected], candidates=rest))
    for item in live:
        if item.kind in {"name", "contact", "certification", "education"} and (item.kind in {"name", "contact"}
                                                                               or item.value.include):
            included.append(item.id)
    summary_line = Line(text=summary.value.text if summary else "Add and approve a summary in the résumé profile.",
                        origin="template", rationale="Approved profile summary" if summary else "",
                        fact_ids=[])
    skill_evidence = {}
    if summary:
        included.append(summary.id)
        if focus:
            used = {fact_id for group in groups for bullet in group.bullets for fact_id in bullet.fact_ids}
            professional = [fact for fact in sorted(facts, key=lambda fact: (-scores[fact.source.id], fact.source.id))
                            if usable(fact) and not portfolio_fact(fact)
                            and roles.get(fact.source.project_id or "", ("", ""))[1] in {"position", "engagement"}]
            summary_line = synthesis(professional, focus) or summary_line
            skill_evidence = positioned_skills(job, professional, used, scores)
    skills_text = list(skill_evidence) if len(skill_evidence) >= len(skills) else [item.value.text for item in skills]
    return ResumeContent(summary=summary_line, skills=skills_text, skill_evidence={
        key: skill_evidence[key] for key in skills_text if key in skill_evidence}, groups=groups,
                         items=included)


PAST_TENSE = {"built", "wrote", "led", "ran", "made", "drove", "grew", "cut", "set", "won", "taught", "sold", "held",
              "kept", "brought", "took", "found", "began", "chose", "sent", "became", "did", "rebuilt", "oversaw",
              "rewrote", "undertook", "shipped", "spun", "stood", "wrote", "drew", "upheld", "split"}


def positioning_strength(fact: Fact, focus: tuple[Track, ...], required: set[str], preferred: set[str],
                         description: str) -> float:
    if not focus or not usable(fact) or portfolio_fact(fact):
        return 0
    text = fact.source.text
    signals = f"{text} {' '.join(fact.source.skills)}"
    track = next((i for i, name in enumerate(focus) if any(has_term(term, signals) for term in TRACKS[name])), None)
    if track is None:
        return 0
    applied_ai = focus[track] == "applied_ai" and any(
        any(has_term(term, description) for term in posting_terms) and any(has_term(term, text) for term in fact_terms_)
        for posting_terms, fact_terms_ in AI_DUTIES
    )
    if not applied_ai and not fact_terms(fact) & (required | preferred):
        return 0
    # Elevate indicators of responsibility and impact only after the fact matches the target work.
    ownership = fact.source.kind == "ownership" or DELIVERY.search(text)
    outcome = numbers(text) and OUTCOME.search(text)
    return (2 if track == 0 else 1) + 2 * bool(ownership) + 1.5 * bool(outcome) + 3 * applied_ai


def fact_scores(job: Job, facts: list[Fact], positioning: Positioning | None = None,
                roles: dict[str, tuple[str, str]] | None = None) -> dict[str, float]:
    required, preferred = job_keywords(job, facts)
    lexical = lexical_scores(job, facts)
    scores = {fact.source.id: relevance(fact, required, preferred) + lexical.get(fact.source.id, 0) for fact in facts}
    focus = positioning.focus(job) if positioning else ()
    if not focus:
        return scores
    for fact in facts:
        if (roles or {}).get(fact.source.project_id or "", ("", ""))[1] != "project":
            scores[fact.source.id] += positioning_strength(fact, focus, required, preferred, job.description)
    return scores


def ranked_facts(job: Job, facts: list[Fact], positioning: Positioning | None = None,
                 roles: dict[str, tuple[str, str]] | None = None) -> list[Fact]:
    scores = fact_scores(job, facts, positioning, roles)
    return sorted((fact for fact in facts if fact.status != "rejected"),
                  key=lambda fact: (-scores[fact.source.id], fact.source.id))


def section_roles(items: list[ProfileItem]) -> dict[str, tuple[str, str]]:
    """Inventory section → (display name, profile kind) for confirmed, included positions, engagements and projects."""
    roles: dict[str, tuple[str, str]] = {}
    for item in ordered_items(items):
        if item.kind not in {"position", "engagement", "project"} or not item.value.include:
            continue
        label = (item.value.client if item.kind == "engagement" else item.value.employer if item.kind == "position"
                 else item.value.title) or item.value.text.split("|")[0]
        label = label.split("(")[0].strip(" -–·|&,")
        for section in item.value.sections:
            roles.setdefault(section, (label, item.kind))
    return roles


def first_person(text: str) -> str:
    """Turn an accomplishment bullet into a sentence: "Built X." → "I built X." Other wording stays as written."""
    sentence = clean(text).rstrip()
    if not sentence.endswith((".", "!", "?")):
        sentence += "."
    first, _, rest = sentence.partition(" ")
    word = first.lower()
    past = lambda value: value in PAST_TENSE or value.endswith("ed")
    if rest and first[1:].islower() and past(word):
        return f"I {word} {rest}"
    second = rest.split(" ", 1)[0].lower()
    if rest and first[1:].islower() and word.endswith("ly") and past(second):   # "Independently built …"
        return f"I {word} {rest}"
    return sentence


DISPLAY = {"sql": "SQL", "azure": "Azure", "apis": "APIs", "etl": "ETL", "aws": "AWS", "gcp": "GCP", "ci/cd": "CI/CD",
           "fastapi": "FastAPI", "postgresql": "PostgreSQL", "typescript": "TypeScript", "javascript": "JavaScript",
           "langchain": "LangChain", "ai workflows": "AI workflows", "ai agents": "AI agents", "python": "Python",
           "java": "Java", "react": "React", "kafka": "Kafka", "spark": "Spark", "snowflake": "Snowflake",
           "airflow": "Airflow", "docker": "Docker", "kubernetes": "Kubernetes", "redis": "Redis", "django": "Django",
           "flask": "Flask", "llm": "LLM applications", "openai": "OpenAI", "terraform": "Terraform", "salesforce": "Salesforce"}


def display_term(term: str, items: list[ProfileItem], facts: list[Fact]) -> str:
    for text in [*(item.value.text for item in items if item.kind == "skill"),
                 *(skill for fact in facts for skill in fact.source.skills)]:
        if text.lower() == term and text != text.lower():
            return text
    return DISPLAY.get(term, term)


def join_words(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


# Employment attribution. A consulting client is never presented as the owner's employer.
EMPLOYMENT_CUES = re.compile(
    r"\b(?:at|joined|join|employed (?:at|by)|worked (?:at|for)|working (?:at|for)|work (?:at|for)|while at|"
    r"time at|role at|roles at|tenure at|position at|career at|employer,?|as an? [\w/ -]{0,40}? (?:at|for)|"
    r"(?:engineer|developer|consultant|lead|manager|analyst) (?:at|for|with))\s+(?:the\s+)?$", re.I)
CONSULTING_CONTEXT = re.compile(r"consult|engagement|client|on behalf of|supporting", re.I)


def consulting_clients(items) -> list[str]:
    """Client names from confirmed engagements, including short forms such as "Swift" for "Swift Transportation"."""
    names = []
    for item in items:
        if item.kind == "engagement" and item.status != "rejected" and item.value.client:
            client = item.value.client.split("(")[0].strip(" -–·|&,")
            names.append(client)
    return sorted(set(names), key=len, reverse=True)


def misattributions(text: str, clients: list[str]) -> list[str]:
    """Phrases that present a consulting client as the owner's employer, such as "At Quantix, I built…"."""
    found = []
    for client in clients:
        for match in re.finditer(rf"(?<!\w){re.escape(client)}(?!\w)", text, re.I):
            before = text[max(0, match.start() - 60):match.start()]
            cue = EMPLOYMENT_CUES.search(before)
            if cue and not CONSULTING_CONTEXT.search(before[:cue.start()][-40:] + cue.group(0)):
                found.append(f"presents consulting client {client} as an employer (“{cue.group(0).strip()} {client}”)")
    return found


def role_lead(label: str, kind: str, index: int) -> str:
    """How a paragraph introduces where the work happened. Clients are named as consulting engagements."""
    if kind == "engagement":
        return f"As a consultant supporting {label}, " if index % 2 == 0 else \
            f"During a consulting engagement with {label}, "
    if kind == "project":
        return f"In my {label} project, " if label else "In a personal portfolio project, "
    if kind == "position":
        return f"At {label}, "
    return "In my recent work, " if index == 0 else "In another role, "


LETTER_TARGET = (350, 450)      # Words, when the inventory has enough relevant evidence.


def word_count(text: str) -> int:
    return len(text.split())


def clean_title(title: str) -> str:
    """"Senior Data Engineer - Remote" → "Senior Data Engineer": location suffixes don't belong in a sentence."""
    return re.sub(r"\s*[-–|(,]\s*(?:remote|hybrid|on-?site|usa?|united states)\)?\s*$", "", title, flags=re.I).strip() or title


def engineering_letter(job: Job, items: list[ProfileItem], by_section, roles, sections, focus) -> CoverContent | None:
    if not focus or focus[0] not in {"backend", "applied_ai"} or not sections:
        return None
    section = sections[0]
    client, kind = roles.get(section, ("", ""))
    employer = next((item.value.employer for item in ordered_items(items)
                     if item.kind == "position" and item.status == "approved" and item.value.include), "")
    pool = [fact for fact in by_section[section] if usable(fact) and not portfolio_fact(fact)]
    owner = next((f for f in pool if has_term("independently architected", f.source.text)
                  and has_term("Python", f.source.text) and has_term("AI", f.source.text)), None)
    hybrid = next((f for f in pool if has_term("LLM", f.source.text) and has_term("deterministic", f.source.text)
                   and has_term("structured extraction", f.source.text)), None)
    if not all((kind == "engagement", client, employer, owner, hybrid)):
        return None
    role, company = clean_title(job.title), job.company or "your team"

    def paragraph(text, facts, rationale):
        return Line(text=text, fact_ids=[fact.source.id for fact in facts], origin="local", rationale=rationale)

    paragraphs = [paragraph(
        f"I’m applying for the {role} position at {company}. My work combines Python backend engineering and enterprise "
        "applied AI. I design workflows that make model outputs usable inside business systems through structured "
        "extraction and deterministic processing.", [owner, hybrid], "Engineering identity and value proposition"),
        paragraph(f"Through {employer}, I independently architected and built the core of an enterprise AI automation "
                  f"platform for {client}. I owned the backend architecture and integration work. The platform paired "
                  "LLM-based extraction with rule-based routing and bounded API lookups so operational output followed "
                  "business rules.", [owner, hybrid], "Architecture and consulting attribution")]
    lookup = next((f for f in pool if has_term("ranked multi-identifier ETA orchestration", f.source.text)), None)
    configuration = next((f for f in pool if has_term("configuration-driven multi-mailbox framework", f.source.text)), None)
    if lookup and configuration:
        architecture = paragraphs[-1]
        architecture.text += (" Working across customer mailboxes meant keeping authentication and automation rules "
                              "separate. When a shipment identifier didn’t resolve, the lookup could fall back to "
                              "another field while keeping the search bounded and avoiding duplicate API calls.")
        architecture.fact_ids.extend([lookup.source.id, configuration.source.id])
    impact = next((f for f in pool if numbers(f.source.text) and WINDOW.search(f.source.text)
                   and OUTCOME.search(f.source.text)), None)
    reliability = next((f for f in pool if has_term("unit and integration testing", f.source.text)), None)
    mentor = next((f for f in pool if has_term("technical onboarding", f.source.text)), None)
    telemetry = next((f for f in pool if has_term("performance instrumentation", f.source.text)
                      and has_term("stage latency", f.source.text)), None)
    if impact and reliability:
        text = ("I treated reliability and cost as part of the design. Automated tests with mocked dependencies let me "
                "validate workflows without affecting live customer systems. " + first_person(impact.source.text))
        if mentor:
            text += " I used structured onboarding to help other developers learn the system and troubleshoot it."
        if telemetry:
            text += (" To make that troubleshooting practical, I instrumented the application to capture latency by "
                     "stage and trace model and API activity. Persistent telemetry and dashboards gave the team "
                     "concrete evidence about where time was spent during a workflow.")
        paragraphs.append(paragraph(text, [reliability, impact, *[f for f in (mentor, telemetry) if f]],
                                    "Production reliability, scoped outcome and technical leadership"))
    data = next(((name, fact) for other in sections[1:] if (name := roles.get(other, ("", ""))[0])
                 and roles[other][1] == "engagement" for fact in by_section[other]
                 if usable(fact) and has_term("production CDC pipelines", fact.source.text)), None)
    if data:
        name, scale = data
        performance = next((fact for fact in by_section[scale.source.project_id or ""]
                            if usable(fact) and has_term("reduced", fact.source.text) and numbers(fact.source.text)), None)
        text = f"My engagement with {name} adds experience designing reliable data flows at enterprise scale. " + first_person(scale.source.text)
        if performance:
            text += " " + first_person(performance.source.text)
        paragraphs.append(paragraph(text, [scale, *([performance] if performance else [])], "Complementary data engineering"))
    if focus[0] == "applied_ai" and any(has_term(term, job.description) for term in AI_DUTIES[0][0]):
        projects = [f for entries in by_section.values() for f in entries if usable(f) and portfolio_fact(f)]
        extraction = next((f for f in projects if has_term("Pydantic", f.source.text)
                           and has_term("shipment entities", f.source.text)), None)
        retrieval = next((f for f in projects if extraction and f.source.project_id == extraction.source.project_id
                          and has_term("RAG", f.source.text) and has_term("policy context", f.source.text)), None)
        if extraction and retrieval:
            paragraphs.append(paragraph(
                "In a personal project, I used Pydantic to validate shipment entities extracted "
                "from PDFs. I built a separate retrieval step that brought relevant policy context into validation. "
                "That project gave me another way to practice the work your posting describes: retrieving relevant "
                "context and checking extracted fields before a downstream system uses them.",
                [extraction, retrieval], "Relevant portfolio evidence in its own context"))
    need = "backend services" if has_term("backend services", job.description) else "the engineering work described in the posting"
    if has_term("clinical AI", job.description) and need == "backend services":
        need += " for clinical AI"
    paragraphs.append(paragraph(f"I’d bring that combination of backend ownership, applied AI and operational reliability "
                                f"to {company}’s work on {need}. I would welcome a conversation about how I could contribute.",
                                [owner, hybrid], "Connection to the target role"))
    return CoverContent(greeting=f"Dear {company} Hiring Team,", paragraphs=paragraphs)


def draft_cover_letter(job: Job, items: list[ProfileItem], facts: list[Fact],
                       positioning: Positioning | None = None) -> CoverContent:
    """A complete letter in connected prose, built only from confirmed profile details and inventory facts.

    Shape: a role-specific opening, two or three evidence paragraphs (one per engagement, position or project),
    a paragraph on further supported skills, and a closing. Facts are added strongest first until the letter
    reaches about 300–400 words, so a thin inventory gives a shorter letter rather than filler.
    """
    required, preferred = job_keywords(job, facts)
    roles = section_roles(items)
    scores = fact_scores(job, facts, positioning, roles)
    focus = positioning.focus(job) if positioning else ()
    by_section: dict[str, list[Fact]] = {}
    for fact in ranked_facts(job, facts, positioning, roles):
        section = fact.source.project_id or ""
        if portfolio_fact(fact) and roles.get(section, ("", ""))[1] != "project":
            section = f"Portfolio: {section}"
            roles[section] = ("", "project")
        by_section.setdefault(section, []).append(fact)
    title = words(job.title)
    role = clean_title(job.title)
    company = job.company or "your team"

    # Lead with the roles that best fit: their strongest evidence, plus a bonus when the role itself matches the title.
    def section_score(section: str) -> float:
        best = sum(scores[fact.source.id] for fact in by_section[section][:3])
        return best + 6 * len(words(section) & title)
    sections = sorted(by_section, key=lambda section: (-section_score(section), section))[:3]
    if focus:
        # Make a relevant professional story the lead, then keep the strongest complementary examples.
        lead_section = next((section for section in sorted(by_section, key=lambda key: (-section_score(key), key))
                             if roles.get(section, ("", ""))[1] in {"position", "engagement"}
                             and positioning_strength(by_section[section][0], focus, required, preferred,
                                                      job.description)), None)
        if lead_section is not None:
            sections = [lead_section, *(section for section in sections if section != lead_section)][:3]
            pool = by_section[lead_section]
            impact = next((fact for fact in pool[1:] if numbers(fact.source.text) and OUTCOME.search(fact.source.text)
                           and positioning_strength(fact, focus, required, preferred, job.description)), None)
            if impact and impact not in pool[:3]:
                # Keep the leading ownership story and its next strongest example, then give impact a slot.
                by_section[lead_section] = [*pool[:2], impact, *(fact for fact in pool[2:] if fact != impact)]
        if letter := engineering_letter(job, items, by_section, roles, sections, focus):
            return letter

    # Posting requirements the inventory supports, most-evidenced first.
    support_count: dict[str, int] = {}
    for fact in facts:
        for term in fact_terms(fact) & required:
            support_count[term] = support_count.get(term, 0) + 1
    matched = []
    for term in sorted(support_count, key=lambda value: (-support_count[value], value)):
        if not any(mentions(term, other) or mentions(other, term) for other in matched):
            matched.append(term)
    lead_fact = by_section[lead_section][0] if focus and lead_section is not None else None
    if lead_fact:
        lead_terms = fact_terms(lead_fact)
        matched.sort(key=lambda term: (term not in lead_terms, term not in required))
    opening_terms = ([term for term in matched if term in lead_terms] if lead_fact else matched)[:3]
    shown = [display_term(term, items, facts) for term in opening_terms]
    position = next((item for item in ordered_items(items) if item.kind == "position" and item.status == "approved"
                     and item.value.include and item.value.employer), None)

    opening = f"I am writing to apply for the {role} position at {company}."
    support: list[str] = []
    if shown:
        opening += f" Your emphasis on {join_words(shown)} lines up closely with my recent work"
        consulting = any(kind == "engagement" for _, kind in roles.values())
        # The official title is stated only where it helps the reader: a data role. It is never reworded.
        related = position and words(position.value.title) & title
        if position and consulting and not related:
            opening += (f" at {position.value.employer}, where I deliver consulting engagements for enterprise clients.")
        elif position and consulting:
            opening += (f" as a {position.value.title} at {position.value.employer}, where I deliver consulting "
                        "engagements for enterprise clients." if position.value.title else
                        f" at {position.value.employer}, where I deliver consulting engagements for enterprise clients.")
        else:
            opening += "."
        support = [lead_fact.source.id if lead_fact and term in fact_terms(lead_fact)
                   else next(fact.source.id for fact in facts if term in fact_terms(fact)) for term in opening_terms]
    paragraphs = [Line(text=opening, fact_ids=list(dict.fromkeys(support)), origin="local",
                       rationale="Posting title and matching evidence")]

    closing = (f"I am confident this background would translate well to the {role} position, and I would welcome the "
               f"opportunity to discuss it with the {company} team. Thank you for your time and consideration.")
    frame = word_count(opening) + word_count(closing)
    budget = LETTER_TARGET[1] - frame - 45        # Room for the connecting sentences.
    enough = LETTER_TARGET[0] - frame
    chosen: dict[str, list[Fact]] = {section: [] for section in sections}
    total = 0
    # Round-robin, strongest first: each section's first fact, then second, then third, within the word budget.
    for depth in range(3):
        for section in sections:
            pool = by_section[section]
            if depth < len(pool) and (depth == 0 or total < enough):
                fact = pool[depth]
                size = word_count(fact.source.text) + 3
                if total + size > budget and total:
                    continue
                chosen[section].append(fact)
                total += size
    named = set(opening_terms)
    for index, section in enumerate(section for section in sections if chosen[section]):
        sentences = [first_person(fact.source.text) for fact in chosen[section]]
        label, kind = roles.get(section, ("", ""))
        lead = role_lead(label, kind, index)
        first = sentences[0]
        body = [lead + first if first.startswith("I ") else
                f"{lead.rstrip(', ')}, my work included the following. {first}"]
        for position_index, sentence in enumerate(sentences[1:]):
            connector = "I also" if position_index == 0 else "In addition, I"
            body.append(f"{connector} {sentence[2:]}" if sentence.startswith("I ") else sentence)
        # Tie the paragraph back to the posting, using only posting terms these facts support.
        relevant = [term for term in matched if term not in named
                    and any(term in fact_terms(fact) for fact in chosen[section])][:3]
        if len(relevant) > 1 or (focus and relevant and index == 0):
            named.update(relevant)
            names = join_words([display_term(term, items, facts) for term in relevant])
            body.append([f"That work speaks directly to this role's focus on {names}.",
                         f"I would bring the same hands-on experience with {names} to {company}.",
                         f"It also draws on {names}, which this posting mentions."][index % 3])
        paragraphs.append(Line(text=" ".join(body), fact_ids=[fact.source.id for fact in chosen[section]],
                               origin="local", rationale="Most relevant inventory evidence"))

    # Other topics from the posting that the inventory supports. One leftover term alone would only be filler.
    shown_text = " ".join(line.text for line in paragraphs).lower()
    extra = [term for term in matched if not mentions(term, shown_text)][:4]
    if len(extra) > 1:
        evidence = [next(fact.source.id for fact in facts if term in fact_terms(fact)) for term in extra]
        names = join_words([display_term(term, items, facts) for term in extra])
        paragraphs.append(Line(text=f"My background also includes {names}, which this posting mentions as well.",
                               fact_ids=list(dict.fromkeys(evidence)), origin="local",
                               rationale="Further posting requirements the inventory supports"))
    paragraphs.append(Line(text=closing, origin="local", rationale="Closing"))
    return CoverContent(greeting=f"Dear {job.company} Hiring Team," if job.company else "Dear Hiring Team,",
                        paragraphs=paragraphs)


# Validation -----------------------------------------------------------------------------------------

def validate_line(line: Line, facts: dict[str, Fact], approved_skills: list[str], *, allowed_text: str = "",
                  requires_facts: bool = True) -> list[str]:
    problems = []
    cited = [facts[fact_id] for fact_id in line.fact_ids if fact_id in facts]
    if len(cited) != len(line.fact_ids):
        problems.append("cites an unknown or excluded inventory fact")
    if requires_facts and not line.fact_ids:
        problems.append("cites no inventory evidence")
    evidence = " ".join([*(fact.source.text for fact in cited), allowed_text])
    full = f"{line.lead_in} {line.text}"
    extra = numbers(full) - numbers(evidence)
    if extra:
        problems.append(f"contains numbers not in its evidence ({', '.join(sorted(extra))})")
    if line.origin == "openai":
        for label, pattern in RESPONSIBILITY_CLAIMS.items():
            if pattern.search(full) and not pattern.search(evidence):
                problems.append(f"claims {label} without supporting evidence")
    if numbers(full) and line.origin == "openai":
        source_cadence = {match.group().lower() for match in CADENCE.finditer(evidence)}
        if any(match.group().lower() not in source_cadence for match in CADENCE.finditer(full)):
            problems.append("adds an unsupported reporting cadence to a numerical claim")
        for fact in cited:
            scope = fact.source.measurement_scope or ""
            if (numbers(full) & numbers(fact.source.text) and WINDOW.search(f"{fact.source.text} {scope}")
                and not WINDOW.search(full) and normalize(fact.source.text) not in normalize(full)):
                problems.append("drops the documented measurement window from a numerical claim")
                break
    terms = set(TOPICS) | {skill.lower() for skill in approved_skills} | {
        skill.lower() for fact in facts.values() for skill in fact.source.skills}
    supported = {skill.lower() for fact in cited for skill in fact.source.skills} | {
        skill.lower() for skill in approved_skills}
    unsupported = sorted(term for term in terms if mentions(term, full) and not mentions(term, evidence)
                         and not any(term == skill or mentions(term, skill) for skill in supported))
    if unsupported:
        problems.append(f"mentions technologies its evidence does not support ({', '.join(unsupported)})")
    return problems


def blocking_issues(content: Content, items: dict[str, ProfileItem], facts: dict[str, Fact],
                    job: Job) -> list[str]:
    issues = []
    approved_skills = [item.value.text for item in items.values() if item.kind == "skill" and item.status == "approved"]
    clients = consulting_clients(items.values())
    used_facts = set()
    if isinstance(content, ResumeContent):
        for item_id in content.items:
            item = items.get(item_id)
            if item is None:
                issues.append("A profile item used in this résumé no longer exists.")
            elif item.status != "approved":
                issues.append(f"Confirm your résumé profile. The {item.kind} “{item.value.text[:60]}” is new "
                              f"or unconfirmed.")
        for skill in content.skills:
            match = next((item for item in items.values() if item.kind == "skill" and item.value.text == skill), None)
            evidence_id = content.skill_evidence.get(skill, "")
            evidence = facts.get(evidence_id)
            if evidence and supports_skill(evidence, skill):
                used_facts.add(evidence_id)
                continue
            if match is None or match.status != "approved":
                issues.append(f"Confirm your résumé profile or remove the skill “{skill}”.")
        summary_items = " ".join(items[item_id].value.text for item_id in content.items
                                 if item_id in items and items[item_id].kind == "summary")
        for problem in validate_line(content.summary, facts, approved_skills, allowed_text=summary_items,
                                     requires_facts=False):
            issues.append(f"Summary {problem}.")
        for problem in misattributions(content.summary.text, clients):
            issues.append(f"Summary {problem}.")
        used_facts.update(content.summary.fact_ids)
        for group in content.groups:
            if group.portfolio_section and (not group.bullets or any(
                not line.fact_ids or any(not (fact_id in facts and usable(facts[fact_id]) and portfolio_fact(facts[fact_id])
                                              and facts[fact_id].source.project_id == group.portfolio_section)
                                        for fact_id in line.fact_ids) for line in group.bullets
            )):
                issues.append("A portfolio entry needs verified evidence from its inventory section.")
            for line in group.bullets:
                used_facts.update(line.fact_ids)
                for problem in [*validate_line(line, facts, approved_skills), *misattributions(line.text, clients)]:
                    issues.append(f"Bullet “{line.text[:60]}” {problem}.")
    else:
        context = " ".join([job.title, job.company, *(
            value for item in items.values() if item.status == "approved" and item.kind in {"position", "engagement", "project"}
            for value in (item.value.client, item.value.employer, item.value.title, item.value.text))])
        for line in content.paragraphs:
            used_facts.update(line.fact_ids)
            for problem in misattributions(line.text, clients):
                issues.append(f"Paragraph “{line.text[:60]}” {problem}.")
            for problem in validate_line(line, facts, approved_skills, allowed_text=context,
                                         requires_facts=line.origin not in {"local"} and line.fact_ids != []):
                issues.append(f"Paragraph “{line.text[:60]}” {problem}.")
        for kind in ("name", "contact"):
            item = next((entry for entry in items.values() if entry.kind == kind and entry.status != "rejected"), None)
            if item is None or item.status != "approved":
                issues.append(f"Confirm your {kind} in the résumé profile.")
    for fact_id in sorted(used_facts):
        fact = facts.get(fact_id)
        if fact is not None and not usable(fact):
            issues.append(f"Inventory fact {fact_id} is not approved or trusted. Trust your master inventory in "
                          f"Settings, or approve the fact.")
    return issues


# Rendering plan ------------------------------------------------------------------------------------

def first_slot(structure: TemplateStructure, role: str, section: str | None = None) -> int | None:
    return next((slot.index for slot in structure.slots if slot.role == role
                 and (section is None or slot.section == section)), None)


def bullet_prototype(structure: TemplateStructure, origin: int | None, section: str) -> int | None:
    if origin is not None:
        for slot in structure.slots[origin + 1:]:
            if slot.role == "bullet":
                return slot.index
            if slot.role not in {"spacer"}:
                break
    return first_slot(structure, "bullet", section) or first_slot(structure, "bullet")


def resume_plan(content: ResumeContent, items: dict[str, ProfileItem], structure: TemplateStructure,
                template_id: str) -> tuple[ResumePlan, set[str], dict[str, str]]:
    bullet_texts = {slot.text: slot.index for slot in structure.slots if slot.role == "bullet"}

    def item_block(item: ProfileItem, role: str) -> Block:
        origin = template_index(item, template_id)
        prototype = first_slot(structure, role) if role != "contact" else first_slot(structure, "contact")
        value = item.value
        prototype = prototype if prototype is not None else origin
        if origin is not None and normalize(value.text) == structure.slots[origin].text:
            # Unchanged approved line: the renderer copies the template paragraph exactly, links included.
            return Block(role=role, text=value.text, origin=origin, prototype=prototype)
        links = [link.model_dump() for link in value.links] if role == "project" else []
        text = value.text
        for link in links:
            text = normalize(text.replace(link["text"], " "))
        return Block(role=role, text=text or value.text, origin=origin, prototype=prototype, links=links,
                     segments=[segment.model_dump() for segment in value.segments] if role == "contact" else [])

    def bullets(group: Group, origin: int | None, section: str) -> list[Block]:
        prototype = bullet_prototype(structure, origin, section)
        return [Block(role="bullet", text=line.text, lead_in=line.lead_in, prototype=prototype,
                      origin=bullet_texts.get(visible_text(Block(role="bullet", text=line.text, lead_in=line.lead_in))))
                for line in group.bullets]

    chosen = [items[item_id] for item_id in content.items if item_id in items]
    name = next(item for item in chosen if item.kind == "name")
    contact = next(item for item in chosen if item.kind == "contact")
    summary_origin = first_slot(structure, "summary")
    summary_item = next((item for item in chosen if item.kind == "summary"), None)
    summary = Block(role="summary", text=content.summary.text, lead_in=content.summary.lead_in,
                    origin=template_index(summary_item, template_id) if summary_item else None, prototype=summary_origin)
    groups = {group.item_id: group for group in content.groups}
    experience, projects = [], []
    for item in chosen:
        if item.kind == "position":
            experience.append(item_block(item, "position"))
            if item.id in groups:
                experience += bullets(groups[item.id], template_index(item, template_id), "experience")
        elif item.kind == "engagement":
            block = item_block(item, "engagement")
            if block.prototype is None:
                block.prototype = first_slot(structure, "position")
            experience.append(block)
            if item.id in groups:
                experience += bullets(groups[item.id], template_index(item, template_id), "experience")
        elif item.kind == "project":
            block = item_block(item, "project")
            if block.prototype is None:
                block.prototype = first_slot(structure, "engagement") or first_slot(structure, "position")
            projects.append(block)
            if item.id in groups:
                projects += bullets(groups[item.id], template_index(item, template_id), "projects")
    for group in content.groups:
        if group.portfolio_section:
            projects.append(Block(role="project", text="", lead_in=group.portfolio_section,
                                  prototype=first_slot(structure, "project")))
            projects += bullets(group, None, "projects")
    sections = {"experience": experience, "projects": projects,
                "certifications": [item_block(item, "certification") for item in chosen if item.kind == "certification"],
                "education": [item_block(item, "education") for item in chosen if item.kind == "education"]}
    for role in ("certification", "education"):
        key = "certifications" if role == "certification" else role
        for block in sections[key]:
            if block.prototype is None:
                block.prototype = first_slot(structure, role) or summary_origin
    plan = ResumePlan(name=item_block(name, "name"), contact=item_block(contact, "contact"), summary=summary,
                      skills=content.skills, sections=sections)
    allowed = {slot.text for slot in structure.slots if slot.role == "heading"}
    blocks = [plan.name, plan.contact, plan.summary, *[block for group in sections.values() for block in group]]
    allowed |= {visible_text(block) for block in blocks}
    if content.skills:
        allowed.add(normalize(f"{SKILLS_LABEL} {SEPARATOR.join(content.skills)}"))
    links = {}
    for item in chosen:
        for link in [*item.value.segments, *item.value.links]:
            if link.url:
                links[link.url] = link.text
    return plan, allowed, links


def render(content: ResumeContent, items, structure, template_id, data: bytes):
    plan, allowed, links = resume_plan(content, items, structure, template_id)
    rendered = render_resume(data, structure, plan)
    output = rendered.data
    if content.balanced_pages and len(content.balanced_pages) == len(rendered.roles):
        output = apply_spacing(output, rendered.roles, content.balanced_pages)
    if content.protect_breaks:
        output = keep_blocks(output, rendered.roles)
    return output, rendered, allowed, links


# Fitting ---------------------------------------------------------------------------------------------

class PageCheck(BaseModel):
    status: Literal["verified", "overflow", "underflow", "layout", "unverified"]
    pages: int | None = None
    target: int = 2
    renderer: str = ""
    checked_at: str
    notes: list[str] = Field(default_factory=list)
    fill: float | None = None
    bottom_whitespace_pt: float | None = None
    first_page_whitespace_pt: float | None = None
    remaining_body_pt: float | None = None


def checked_at() -> str:
    return datetime.now(UTC).astimezone(CENTRAL).isoformat(timespec="seconds")


TITLE_ROLES = {"heading", "position", "engagement", "project"}
TARGET_BOTTOM_PT = 54
MAX_LAYOUT_TRIALS = 20


def stranded_titles(roles: list[str], pages: list[int]) -> int | None:
    """How many headings or role/project titles sit at the bottom of a page with their content on the next one.

    None when Word's paragraph list does not line up with the rendered roles (the check is then not possible).
    """
    if len(roles) != len(pages):
        return None
    count = 0
    for index, role in enumerate(roles):
        if role in TITLE_ROLES:
            following = next((later for later in range(index + 1, len(roles)) if roles[later] != "spacer"), None)
            if following is not None and pages[following] != pages[index]:
                count += 1
    return count


def overlap(first: set[str], second: set[str]) -> float:
    return len(first & second) / max(1, min(len(first), len(second)))


def split_bullets(roles: list[str], measured: Measurement) -> bool:
    return any(role == "bullet" and first != last for role, first, last in
               zip(roles, measured.paragraph_pages, measured.paragraph_end_pages))


def clean_layout(roles: list[str], measured: Measurement) -> bool:
    return stranded_titles(roles, measured.paragraph_pages) == 0 and not split_bullets(roles, measured)


def append_positions(content: ResumeContent, items, roles: list[str]) -> dict[str, int]:
    included = [(item_id, items[item_id].kind) for item_id in content.items if item_id in items
                and items[item_id].kind in {"position", "engagement", "project"}]
    included += [(group.item_id, "project") for group in content.groups if group.portfolio_section]
    indices = [index for index, role in enumerate(roles) if role in {"position", "engagement", "project"}]
    if len(indices) != len(included) or any(roles[index] != kind for index, (_, kind) in zip(indices, included)):
        return {}
    positions = {}
    for index, (item_id, _) in zip(indices, included):
        after = index + 1
        while after < len(roles) and roles[after] == "bullet":
            after += 1
        positions[item_id] = after
    return positions


def shorter_equivalent(text: str) -> str:
    # These substitutions preserve actions, attribution, qualifiers, technical terms and numbers.
    for phrase, replacement in ((r"\bin order to\b", "to"), (r"\bas well as\b", "and"),
                                (r"\ba total of\s+(?=\d)", ""), (r"\bon a daily basis\b", "daily"),
                                (r"\bwith the use of\b", "using")):
        text = re.sub(phrase, replacement, text, flags=re.IGNORECASE)
    return clean(text)


def compact_claim(text: str) -> str:
    """Keep a complete sourced action when its trailing explanatory clause can be omitted safely."""
    claim, marker, context = text.partition(", supporting ")
    if (marker and len(claim.split()) >= 8 and not NUMBER.search(context)
            and not re.search(r"\b(?:only|not|without|partial(?:ly)?|prototype|pilot|test(?:ing)?|sandbox|"
                              r"limited|during|under|approved|conditional)\b", context, re.IGNORECASE)):
        return claim.rstrip(".") + "."
    return text


def space_improved(before: Measurement, after: Measurement) -> bool:
    if before.pages < after.pages:
        return True
    if before.bottom_whitespace_pt is not None and after.bottom_whitespace_pt is not None:
        if after.bottom_whitespace_pt < before.bottom_whitespace_pt:
            return True
        return (before.first_page_whitespace_pt is not None and after.first_page_whitespace_pt is not None
                and after.first_page_whitespace_pt < before.first_page_whitespace_pt
                and (after.bottom_whitespace_pt == before.bottom_whitespace_pt or
                     (after.bottom_whitespace_pt <= TARGET_BOTTOM_PT and
                      after.first_page_whitespace_pt + after.bottom_whitespace_pt <
                      before.first_page_whitespace_pt + before.bottom_whitespace_pt)))
    return before.fill is not None and after.fill is not None and after.fill > before.fill


def use_space(content: ResumeContent, items, facts: dict[str, Fact], score: dict[str, float], structure, template_id,
              data: bytes, renderer: Renderer, measured: Measurement, rendered, notes: list[str]):
    """Spend a bounded number of layout checks on relevant additions, preferring room on page two."""
    shown = [line for group in content.groups for line in group.bullets]
    used = {fact_id for line in shown for fact_id in line.fact_ids}
    shown_scores = [score.get(line.fact_ids[0], 0) for line in shown if line.fact_ids]
    floor = 0.5 * sum(shown_scores) / len(shown_scores) if shown_scores else 0
    tried: set[tuple[str, str]] = set()
    attempts = 0
    while attempts < MAX_LAYOUT_TRIALS:
        last_filled = (measured.pages == 2 and measured.bottom_whitespace_pt is not None
                       and measured.bottom_whitespace_pt <= TARGET_BOTTOM_PT)
        first_filled = (measured.first_page_whitespace_pt is not None
                        and measured.first_page_whitespace_pt <= TARGET_BOTTOM_PT)
        if last_filled and (measured.first_page_whitespace_pt is None
                            or first_filled):
            break
        texts = [words(line.text) for group in content.groups for line in group.bullets]
        positions = append_positions(content, items, rendered.roles)
        if len(rendered.roles) != len(measured.paragraph_pages):
            break
        options = []
        for group in content.groups:
            index = positions.get(group.item_id)
            if index is None or group.owner_order:
                continue
            on_second = measured.paragraph_pages[index - 1] == 2
            if last_filled and (on_second or first_filled):
                continue
            for fact_id in group.candidates:
                if (fact_id not in facts or not usable(facts[fact_id]) or fact_id in used
                        or (group.item_id, fact_id) in tried):
                    continue
                relevant = score.get(fact_id, 0) > 0 and score.get(fact_id, 0) >= floor
                exact = clean(facts[fact_id].source.text)
                distinct = all(overlap(words(exact), text) < 0.8 for text in texts)
                if relevant and distinct:
                    options.append((on_second, score[fact_id], -len(exact), fact_id, group.item_id, index, exact))
        if not options:
            break
        _, _, _, fact_id, group_id, index, exact = max(options)
        tried.add((group_id, fact_id))
        problem = "would leave the same amount of room on the last page"
        shorter = shorter_equivalent(exact)
        for wording in dict.fromkeys((exact, shorter, compact_claim(shorter))):
            if not wording or len(wording) > 1200 or attempts >= MAX_LAYOUT_TRIALS:
                continue
            trial = content.model_copy(deep=True)
            target = next(entry for entry in trial.groups if entry.item_id == group_id)
            target.bullets.append(Line(text=wording, fact_ids=[fact_id], origin="inventory",
                                       rationale="Added to use remaining space on the page"))
            target.candidates.remove(fact_id)
            if trial.balanced_pages:
                trial.balanced_pages.insert(index, measured.paragraph_pages[index - 1])
            try:
                output, trial_rendered, _, _ = render(trial, items, structure, template_id, data)
                attempts += 1
                result = renderer.measure(output)
                if trial.balanced_pages and result.pages == 2 and trial.balanced_pages != result.paragraph_pages:
                    if attempts >= MAX_LAYOUT_TRIALS:
                        break
                    trial.balanced_pages = result.paragraph_pages
                    attempts += 1
                    output, trial_rendered, _, _ = render(trial, items, structure, template_id, data)
                    result = renderer.measure(output)
            except RendererUnavailable:
                notes.append("Word stopped responding during optimization. Kept the last measured version.")
                return content, measured, rendered
            if result.pages > 2:
                problem = "would push the résumé onto a third page"
            elif not clean_layout(trial_rendered.roles, result):
                problem = "would leave a section title alone at a page break or split a bullet"
            elif trial.balanced_pages and trial.balanced_pages != result.paragraph_pages:
                problem = "would move the approved page-two spacing across the page break"
            elif space_improved(measured, result):
                content, measured, rendered = trial, result, trial_rendered
                used.add(fact_id)
                notes.append(f"Added {fact_id} to use remaining space on the page"
                             + (" with concise, source-supported wording." if wording != exact else "."))
                break
        else:
            notes.append(f"Did not add {fact_id} because it {problem}.")
    if attempts >= MAX_LAYOUT_TRIALS:
        notes.append("Reached the Word layout-check limit and kept the best fitting version.")
    return content, measured, rendered


def fit_resume(content: ResumeContent, items, facts: dict[str, Fact], job: Job, structure, template_id,
               data: bytes, renderer: Renderer | None) -> tuple[ResumeContent, PageCheck]:
    """Choose bullets so the résumé renders on exactly two pages. Never shrinks fonts or margins."""
    if renderer is None or not renderer.available():
        return content, PageCheck(status="unverified", checked_at=checked_at(), notes=[
            "Microsoft Word is unavailable, so Nova could not verify the page count. Open the downloaded file in "
            "Word to confirm it is exactly two pages."])
    content = content.model_copy(deep=True)
    content.balanced_pages = []
    notes = []
    score = fact_scores(job, list(facts.values()))
    kinds = {item_id: items[item_id].kind for item_id in items}
    last_measurement = None
    try:
        for _ in range(24):
            output, rendered, _, _ = render(content, items, structure, template_id, data)
            measured = renderer.measure(output)
            last_measurement = measured
            if (measured.pages == 2 and measured.paragraph_end_pages and not content.protect_breaks
                    and not clean_layout(rendered.roles, measured)):
                content.protect_breaks = True
                notes.append("Kept headings with the following content and prevented split bullets.")
                continue
            if measured.pages > 2:
                # The owner's own lines are removed last.
                removable = [(score.get(line.fact_ids[0] if line.fact_ids else "", 0) + (100 if line.origin == "owner" else 0),
                              index, group, line)
                             for group in content.groups if not group.owner_order
                             and len(group.bullets) > MIN_BULLETS.get(kinds.get(group.item_id), 1)
                             for index, line in enumerate(group.bullets)]
                if not removable:
                    if any(group.owner_order for group in content.groups):
                        notes.append("The résumé runs past two pages. Nova kept the bullets and order you arranged and "
                                     "removed nothing from those sections. Shorten or remove a bullet, then save again.")
                    else:
                        notes.append("The résumé still runs past two pages with the minimum bullets. Shorten the wording "
                                     "of long bullets or remove a section, then check again.")
                    return content, PageCheck(status="overflow", pages=measured.pages, renderer=renderer.name,
                                              checked_at=checked_at(), notes=notes, fill=measured.fill)
                _, _, group, line = min(removable, key=lambda entry: (entry[0], -entry[1]))
                group.bullets.remove(line)
                group.candidates = [*line.fact_ids[:1], *group.candidates]
                notes.append(f"Removed “{line.text[:70]}” to fit two pages.")
                continue
            break
        else:
            return content, PageCheck(status="overflow", pages=None, renderer=renderer.name, checked_at=checked_at(),
                                      notes=[*notes, "Nova stopped adjusting after several attempts."])
        sparse = (measured.bottom_whitespace_pt > TARGET_BOTTOM_PT if measured.bottom_whitespace_pt is not None
                  else measured.fill is not None and measured.fill < 0.6)
        if measured.pages == 2 and sparse and clean_layout(rendered.roles, measured):
            trial = content.model_copy(update={"balanced_pages": measured.paragraph_pages})
            try:
                balanced = renderer.measure(render(trial, items, structure, template_id, data)[0])
            except RendererUnavailable:
                balanced = None
            if (balanced is not None and balanced.pages == 2 and clean_layout(rendered.roles, balanced)
                    and trial.balanced_pages == balanced.paragraph_pages
                    and (space_improved(measured, balanced) or measured.fill == balanced.fill)):
                content, measured = trial, balanced
                notes.append("Applied the approved page-two spacing to reduce empty space.")
            else:
                notes.append("Retained the template spacing because the approved spacing pass did not improve the measured layout.")
        content, measured, rendered = use_space(content, items, facts, score, structure, template_id, data,
                                                 renderer, measured, rendered, notes)
        status = "verified" if measured.pages == 2 else ("overflow" if measured.pages > 2 else "underflow")
        if status == "verified" and measured.paragraph_end_pages and not clean_layout(rendered.roles, measured):
            status = "layout"
            notes.append("Word found a stranded title or a bullet split across pages. Edit the content before exporting.")
        if status == "underflow":
            notes.append("The résumé is still one page. Nova found no additional relevant evidence that would produce two clean pages.")
        if status != "verified" and any(group.owner_order for group in content.groups):
            notes.append("Nova did not add, remove or reorder bullets in the sections you arranged. "
                         "Edit those bullets to fit two pages.")
        return content, PageCheck(status=status, pages=measured.pages, renderer=renderer.name, checked_at=checked_at(),
                                  notes=notes, fill=measured.fill, bottom_whitespace_pt=measured.bottom_whitespace_pt,
                                  first_page_whitespace_pt=measured.first_page_whitespace_pt,
                                  remaining_body_pt=measured.remaining_body_pt)
    except RendererUnavailable as error:
        if last_measurement is not None:
            status = "overflow" if last_measurement.pages > 2 else "layout"
            return content, PageCheck(status=status, renderer=renderer.name, checked_at=checked_at(),
                                      notes=[*notes, "Word could not verify the correction. Run the page check again."])
        return content, PageCheck(status="unverified", checked_at=checked_at(), notes=[
            f"{error} Open the downloaded file in Word to confirm the page count."])


# ATS report ------------------------------------------------------------------------------------------

def ats_report(content: Content, job: Job, facts: dict[str, Fact], items: dict[str, ProfileItem],
               structure: TemplateStructure | None) -> dict:
    required, preferred = job_keywords(job, list(facts.values()))
    keywords = sorted(required | preferred)
    if isinstance(content, ResumeContent):
        texts = [content.summary.text, *content.skills, *(line.text for group in content.groups for line in group.bullets)]
    else:
        texts = [line.text for line in content.paragraphs]
    shown = " ".join(texts)
    evidence = {term for fact in facts.values() if fact.status != "rejected" for term in fact_terms(fact)}
    approved_skills = {item.value.text.lower() for item in items.values() if item.kind == "skill" and item.status == "approved"}
    covered = [keyword for keyword in keywords if mentions(keyword, shown)]
    supported = [keyword for keyword in keywords if keyword not in covered and (keyword in evidence or keyword in approved_skills)]
    gaps = [keyword for keyword in keywords if keyword not in covered and keyword not in supported]
    warnings = list(structure.warnings) if structure else []
    headings = {slot.section for slot in structure.slots if slot.role == "heading"} if structure else set()
    if structure and not {"experience", "education"} <= headings:
        warnings.append("Use standard section headings such as Professional Experience and Education.")
    return {"keywords": keywords, "covered": covered, "supported_not_shown": supported, "not_evidenced": gaps,
            "warnings": warnings}


def render_cover(content: CoverContent, items: dict[str, ProfileItem], structure: TemplateStructure,
                 template_id: str, data: bytes, today: str) -> tuple[bytes, set[str], dict[str, str]]:
    chosen = {item.kind: item for item in sorted(items.values(), key=lambda entry: entry.sort)
              if item.kind in {"name", "contact"} and item.status != "rejected"}
    name, contact = chosen["name"], chosen["contact"]
    name_block = Block(role="name", text=name.value.text, origin=template_index(name, template_id),
                       prototype=first_slot(structure, "name"))
    contact_block = Block(role="contact", text=contact.value.text, origin=template_index(contact, template_id),
                          prototype=first_slot(structure, "contact"),
                          segments=[segment.model_dump() for segment in contact.value.segments])
    body = [today, content.greeting, *(line.text for line in content.paragraphs), content.closing,
            name.value.text.title() if name.value.text.isupper() else name.value.text]
    output = render_letter(data, structure, name_block, contact_block, body, layout=content.layout)
    allowed = {visible_text(name_block), visible_text(contact_block), *(normalize(text) for text in body)}
    links = {link.url: link.text for link in contact.value.segments if link.url}
    return output, allowed, links
