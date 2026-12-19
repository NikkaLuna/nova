"""The owner's role preferences: one editable list set shared by discovery, scoring and analytics.

Preferences decide what Nova searches for and how it ranks jobs. They never exclude a job (screening.py does that)
and never read or change the professional inventory. The owner's official job title is not an input anywhere here.
"""
import json
import re

from pydantic import BaseModel, Field, field_validator


# "AI Engineer" also covers titles such as "AI Engineer II" that the longer names would miss.
PRIMARY = ("Software Engineer", "Backend Software Engineer", "Python Software Engineer", "Backend Engineer",
           "Applied AI Engineer", "AI Software Engineer", "LLM Application Engineer", "Generative AI Engineer",
           "AI Automation Engineer", "AI Integration Engineer", "Software Engineer AI Platform", "AI Engineer")
SECONDARY = ("Data Engineer", "Data Platform Engineer", "Cloud Engineer")
SEARCH_TERMS = ("Python", "LangChain", "Azure OpenAI", "FastAPI")
PRIORITY_WORK = ("Python", "backend", "software engineering", "software development", "software architecture",
                 "system design", "REST", "API", "integrations", "microservices", "modular", "LLM",
                 "large language model", "generative AI", "LangChain", "OpenAI", "AI agents", "AI workflows",
                 "workflow automation", "document intelligence", "document processing", "structured extraction",
                 "error handling", "retries", "validation", "reliability", "unit testing", "end-to-end",
                 "enterprise applications", "production software")
LOWER_WORK = ("ETL", "ELT", "SQL", "stored procedures", "data warehouse", "data warehousing", "data modeling",
              "data pipelines", "data visualization", "reporting", "reports", "dashboards", "business intelligence",
              "BI", "Power BI", "Tableau", "QuickSight", "Looker", "SSIS", "SSRS", "Informatica", "analytics")
AVOID_TITLES = ("ETL", "BI", "Business Intelligence", "SQL", "Reporting", "Analytics", "Data Visualization",
                "Frontend", "Mobile", "iOS", "Android", "Embedded", "Java", "DevOps", "Staff", "Principal",
                "Manager", "Intern")
# The seven defaults before the December 2026 move to software engineering.
FORMER = ("Applied AI Engineer", "Python Backend Engineer", "AI Automation Engineer",
          "Enterprise Integration Engineer", "Data Engineer", "Data Platform Engineer", "Technical Lead")
FOCUS_FLOOR = 40        # Below this, a job is mostly ETL, SQL, reporting or BI work.
MIN_SIGNALS = 3         # Fewer distinct signals than this say too little about the work.


class RolePreferences(BaseModel):
    roles: list[str] = Field(default_factory=lambda: list(PRIMARY), min_length=1, max_length=20)
    secondary_roles: list[str] = Field(default_factory=lambda: list(SECONDARY), max_length=20)
    search_terms: list[str] = Field(default_factory=lambda: list(SEARCH_TERMS), max_length=40)
    priority_work: list[str] = Field(default_factory=lambda: list(PRIORITY_WORK), max_length=60)
    lower_work: list[str] = Field(default_factory=lambda: list(LOWER_WORK), max_length=60)
    avoid_titles: list[str] = Field(default_factory=lambda: list(AVOID_TITLES), max_length=40)

    @field_validator("*", mode="after")
    @classmethod
    def clean_lists(cls, values, info):
        if info.field_name not in RolePreferences.model_fields:
            return values
        cleaned = {}
        for value in values:
            value = " ".join(value.replace(",", " ").split())       # TheirStack rejects commas.
            if not 2 <= len(value) <= 60:
                raise ValueError("Each role or term needs 2–60 characters.")
            cleaned.setdefault(value.casefold(), value)
        return list(cleaned.values())


def upgraded(raw: str) -> dict:
    """Stored discovery settings. Ones saved before secondary roles existed get the new targets, plus any role the
    owner had added by hand. Every other setting is kept."""
    data = json.loads(raw)
    if "secondary_roles" not in data:
        known = {role.casefold() for role in (*FORMER, *PRIMARY, *SECONDARY)}
        data["roles"] = [*PRIMARY, *(role for role in data.get("roles", []) if role.casefold() not in known)][:20]
    return data


def load(db) -> RolePreferences:
    row = db.execute("SELECT value FROM settings WHERE key = 'discovery'").fetchone()
    if not row:
        return RolePreferences()
    data = upgraded(row[0])
    return RolePreferences(**{name: data[name] for name in RolePreferences.model_fields if name in data})


def title_words(title: str) -> set[str]:
    text = re.sub(r"\b(back|front)[\s-]+end\b", r"\1end", title.lower())
    text = re.sub(r"\bgen[\s-]?ai\b", "generative ai", text)
    return {"engineer" if word == "developer" else word for word in re.findall(r"[a-z0-9+#.]*[a-z0-9+#]", text)}


def term_pattern(term: str) -> str:
    """Whole words only, without lookarounds, so "BI" never matches "mobile" in any regex dialect."""
    text = re.sub(r"\b(back|front)[\s-]*end\b", r"\1 end", term, flags=re.I)
    joined = r"[\s-]+".join(re.sub(r"([^\w\s])", r"\\\1", word) for word in re.split(r"[\s-]+", text) if word)
    return re.sub(r"(?i)\b(back|front)\[\\s-\]\+end", r"\1[\\s-]*end", joined)


def has_term(term: str, text: str) -> bool:
    return bool(re.search(rf"(?:^|\W){term_pattern(term)}s?(?:\W|$)", text, re.I))


def avoided(title: str, preferences: RolePreferences) -> bool:
    return any(has_term(term, title) for term in preferences.avoid_titles)


def role_tier(title: str, preferences: RolePreferences) -> int:
    """0 primary, 1 secondary, 2 other, 3 a title the owner ranks low. Breaks ties; the work itself sets the score."""
    if avoided(title, preferences):
        return 3
    found = title_words(title)
    for tier, roles in enumerate((preferences.roles, preferences.secondary_roles)):
        if any(title_words(role) <= found for role in roles):
            return tier
    return 2


def role_focus(title: str, description: str, preferences: RolePreferences) -> int | None:
    """Share of the posting's distinct work signals that are target work, 0–100. None when it says too little."""
    text = f"{title}\n{description}"
    wanted = sum(has_term(term, text) for term in preferences.priority_work)
    lower = sum(has_term(term, text) for term in preferences.lower_work)
    return round(100 * wanted / (wanted + lower)) if wanted + lower >= MIN_SIGNALS else None


def families(preferences: RolePreferences) -> list[str]:
    """Most specific first, so "AI Software Engineer" is not counted as "Software Engineer"."""
    return sorted([*preferences.roles, *preferences.secondary_roles], key=lambda role: -len(title_words(role)))
