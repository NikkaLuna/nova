"""Per-installation preferences. The profile never supplies evidence of a qualification."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .roles import has_term, title_words


Track = Literal["backend", "applied_ai", "data", "technical_lead"]
TRACKS = {
    "backend": ("backend", "python", "api", "enterprise software", "application state", "business rules", "idempotent"),
    "applied_ai": ("applied ai", "ai", "llm", "langchain", "structured output", "grounding", "orchestration"),
    "data": ("data engineer", "data platform", "pipeline", "cdc", "warehouse", "reconciliation", "sql"),
    "technical_lead": ("technical lead", "senior", "architecture", "mentoring", "technical ownership", "delivery"),
}
GUIDANCE = {
    "backend": "Lead with Python architecture, enterprise integration, business rules, application state and reliable delivery.",
    "applied_ai": "Lead with production AI integration, grounded workflows, structured validation and reliability safeguards.",
    "data": "Show how enterprise data reliability, performance and scale complement software architecture.",
    "technical_lead": "Show hands-on technical decisions, delivery and mentoring. Claim personnel management only with explicit evidence.",
}
KEY = "professional_positioning"


class SalaryRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    low: int = Field(ge=1_000, le=1_000_000)
    high: int = Field(ge=1_000, le=1_000_000)

    @model_validator(mode="after")
    def ordered(self):
        if self.high < self.low:
            raise ValueError("A salary target ceiling must be at or above its lower end.")
        return self


class Positioning(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = False
    tracks: list[Track] = Field(default_factory=lambda: list(TRACKS), min_length=1, max_length=4)
    target: SalaryRange = Field(default_factory=lambda: SalaryRange(low=120_000, high=140_000))
    preferred: int = Field(default=120_000, ge=1_000, le=1_000_000)
    stretch: int | None = Field(default=None, ge=1_000, le=1_000_000)
    role_targets: dict[str, SalaryRange] = Field(default_factory=dict, max_length=20)
    engagement_order: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_profile(self):
        if len(set(self.tracks)) != len(self.tracks):
            raise ValueError("List each positioning focus once.")
        if any(not title_words(title) or len(title) > 80 for title in self.role_targets):
            raise ValueError("Use job titles of up to 80 characters for role-specific targets.")
        if not self.target.low <= self.preferred <= self.target.high:
            raise ValueError("The preferred salary must fall within the target range.")
        if self.stretch is not None and self.stretch < self.target.high:
            raise ValueError("The stretch target must be at or above the target range.")
        return self

    def focus(self, job) -> tuple[Track, ...]:
        if not self.enabled or job.synthetic:
            return ()
        # Title signals carry more weight than a long list of nice-to-haves in the posting.
        ranks = {track: sum(3 * has_term(term, job.title) + has_term(term, job.description)
                            for term in TRACKS[track]) for track in self.tracks}
        ordered = sorted(self.tracks, key=ranks.get, reverse=True)
        return tuple(track for track in ordered[:2] if ranks[track])

    def salary(self, title: str) -> SalaryRange:
        found = title_words(title)
        matches = [role for role in self.role_targets if title_words(role) <= found] if self.enabled else []
        return self.role_targets[max(matches, key=lambda role: len(title_words(role)))] if matches else self.target


def load_positioning(db) -> Positioning:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (KEY,)).fetchone()
    return Positioning.model_validate_json(row[0]) if row else Positioning()


def brief(focus: tuple[Track, ...]) -> list[str]:
    return [GUIDANCE[track] for track in focus]
