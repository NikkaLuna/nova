"""Résumé profile: separately approved name, contact, positions, engagements, projects, credentials and skills.

Imports only ever create pending suggestions. A value prefilled from a template, inventory, profile file
or credential is never treated as approved (WORD_TEMPLATE.md). Template paragraphs become profile
suggestions, never inventory evidence, and template imports change no inventory records.
"""
import json
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .evidence import normalize
from .store import Store, timestamp
from .word_template import DATE_RANGE, SKILLS_LABEL, TemplateStructure, contact_segments, paragraph_links


Kind = Literal["name", "contact", "summary", "skill", "position", "engagement", "project", "certification", "education"]
State = Literal["pending", "approved", "rejected"]
KINDS = ("name", "contact", "summary", "skill", "position", "engagement", "project", "certification", "education")
GENERIC = {"and", "the", "of", "for", "with", "a", "an", "to", "in", "on", "data", "engineer", "engineering",
           "software", "client", "engagement", "transportation", "pipeline", "platform", "project", "projects",
           "enterprise", "ai", "applied", "python", "backend", "remote", "program", "documentation", "code"}


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=2083)

    @field_validator("url")
    @classmethod
    def supported(cls, value):
        if value and not re.match(r"^(?:https?://|mailto:)\S+$", value, re.I):
            raise ValueError("Links must start with https://, http:// or mailto:.")
        return value or None


class ItemValue(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=2000)
    segments: list[Link] = Field(default_factory=list, max_length=20)
    links: list[Link] = Field(default_factory=list, max_length=10)
    sections: list[str] = Field(default_factory=list, max_length=50)
    include: bool = True
    employer: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=300)
    dates: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=200)
    client: str = Field(default="", max_length=200)


class ProfileItem(BaseModel):
    id: str
    kind: Kind
    value: ItemValue
    status: State
    version: int
    sort: int
    sources: list[dict]
    updated_at: str


class NewItem(BaseModel):
    kind: Kind
    value: ItemValue


class Edit(BaseModel):
    value: ItemValue
    version: int = Field(ge=1)


class Review(BaseModel):
    status: State
    version: int = Field(ge=1)


class Suggestion(BaseModel):
    kind: Kind
    value: ItemValue
    source: dict


def tokens(value: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", value.lower().replace("-", " ")) if word not in GENERIC and len(word) > 1}


def best_sections(label: str, sections: list[str], minimum: int = 1) -> list[str]:
    """Inventory sections whose names share the most distinctive words with a profile label."""
    wanted = tokens(label)
    scored = [(len(wanted & tokens(section.split(" · ")[0] if " · " in section else section)), section)
              for section in sections]
    top = max((score for score, _ in scored), default=0)
    if top < minimum:
        scored = [(len(wanted & tokens(section)), section) for section in sections]
        top = max((score for score, _ in scored), default=0)
    return sorted(section for score, section in scored if score == top and score >= minimum)


def key_for(kind: str, value: ItemValue) -> str:
    if kind in {"name", "contact"}:
        return kind
    if kind == "position" and value.employer:
        return f"position|{value.employer.lower()}|{value.title.lower()}"
    if kind == "engagement" and value.client:
        return f"engagement|{value.client.lower()}"
    return f"{kind}|{normalize(value.text).lower()}"


def same_entity(kind: str, existing: ItemValue, new: ItemValue) -> bool:
    if key_for(kind, existing) == key_for(kind, new):
        return True
    if kind == "project":
        return len(tokens(existing.title or existing.text) & tokens(new.title or new.text)) >= 2
    if kind in {"certification", "education"}:
        short, long = sorted((normalize(existing.title or existing.text).lower(), normalize(new.title or new.text).lower()), key=len)
        return len(short) >= 12 and short in long
    if kind == "position" and existing.employer and new.employer:
        return existing.employer.lower() == new.employer.lower() and (
            not existing.title or not new.title or existing.title.lower() == new.title.lower())
    return False


# Template prefill ---------------------------------------------------------------------------------

def split_skills(text: str) -> list[str]:
    body = text[len(SKILLS_LABEL):] if text.upper().startswith(SKILLS_LABEL) else text
    return [normalize(part) for part in re.split(r"[·•|,\u00b7]", body) if normalize(part).strip(":")]


def parse_position(text: str) -> dict:
    parts = [normalize(part) for part in text.split("|") if normalize(part)]
    dates = next((part for part in parts if DATE_RANGE.search(part)), "")
    rest = [part for part in parts if part != dates]
    return {"employer": rest[0] if rest else "", "title": rest[1] if len(rest) > 1 else "",
            "dates": dates, "location": rest[-1] if len(rest) > 3 else ""}


def parse_client(text: str) -> str:
    match = re.search(r"client engagement\s*:\s*([^|]+)", text, re.I) or re.search(r"^(.+?)\s*[-–—]\s*client engagement", text, re.I)
    if match:
        return normalize(match[1])
    return normalize(re.split(r"\s{2,}|\|", text)[0])


def template_suggestions(data: bytes, structure: TemplateStructure, template_id: str) -> list[Suggestion]:
    found = []

    def add(kind, index, text, **value):
        found.append(Suggestion(kind=kind, value=ItemValue(text=text, **value),
                                source={"source": "template", "template": template_id, "index": index, "text": text}))

    for slot in structure.slots:
        text = slot.text
        if slot.role == "name":
            add("name", slot.index, text)
        elif slot.role == "contact":
            segments = contact_segments(data, slot.index)
            add("contact", slot.index, text, segments=segments)
        elif slot.role == "summary":
            add("summary", slot.index, text)
        elif slot.role == "skills":
            for skill in split_skills(text):
                found.append(Suggestion(kind="skill", value=ItemValue(text=skill),
                                        source={"source": "template", "template": template_id, "index": slot.index,
                                                "text": skill}))
        elif slot.role == "position":
            add("position", slot.index, text, **parse_position(text))
        elif slot.role == "engagement":
            add("engagement", slot.index, text, client=parse_client(text))
        elif slot.role == "project":
            links = paragraph_links(data, slot.index)
            title = normalize(re.sub("|".join(re.escape(link["text"]) for link in links), " ", text)) if links else text
            add("project", slot.index, text, title=title, links=[Link(text=link["text"], url=link["url"]) for link in links])
        elif slot.role in {"certification", "education"}:
            links = paragraph_links(data, slot.index)
            add(slot.role, slot.index, text, links=[Link(text=link["text"], url=link["url"]) for link in links])
    return found


# Other sources ------------------------------------------------------------------------------------

def markdown_suggestions(markdown: str) -> list[Suggestion]:
    text = markdown.lstrip("\ufeff")
    found = []
    sections = re.split(r"(?m)^##\s+", text)
    for block in sections[1:]:
        heading, _, body = block.partition("\n")
        heading = heading.strip()
        if heading.lower().startswith("employment"):
            for match in re.finditer(r"\*\*(.+?)\s+·\s+(.+?)\s+·\s+(.+?)\.?\*\*", body):
                employer, title, dates = (normalize(part).rstrip(".") for part in match.groups())
                found.append(Suggestion(kind="position", value=ItemValue(
                    text=f"{employer} | {title} | {dates}", employer=employer, title=title, dates=dates, include=False),
                    source={"source": "markdown", "text": match[0].strip("*")}))
        elif heading.lower().startswith("education"):
            for line in re.findall(r"(?m)^-\s+(.+)$", body):
                name, _, note = line.partition(" — ")
                detail = normalize(note)
                kind = "education" if re.search(r"\b(?:bachelor|master|associate|degree|university|college)\b", line, re.I) \
                    else "certification"
                label = f"{normalize(name)} — {detail.split('.')[0].split(';')[0]}" if detail else normalize(name)
                found.append(Suggestion(kind=kind, value=ItemValue(text=label, title=normalize(name), include=False),
                                        source={"source": "markdown", "text": normalize(line), "detail": detail}))
    return found


def badge_suggestions(data: dict) -> list[Suggestion]:
    """Open Badges / verifiable credential JSON exported by credential issuers."""
    name = normalize(str(data.get("name") or ""))
    if not name:
        raise ValueError("The credential file has no credential name.")
    issuer = data.get("issuer")
    issuer_name = normalize(str(issuer.get("name") if isinstance(issuer, dict) else issuer or ""))
    start, end = str(data.get("validFrom") or "")[:4], str(data.get("validUntil") or "")[:4]
    years = f"{start} – {end}" if start and end else start
    text = " · ".join(part for part in (name, issuer_name, years) if part)
    detail = f"Credential file valid from {data.get('validFrom') or 'unknown'} until {data.get('validUntil') or 'no expiry listed'}."
    return [Suggestion(kind="certification", value=ItemValue(text=text, title=name, include=False),
                       source={"source": "credential", "text": text, "detail": detail})]


def json_suggestions(data: dict) -> list[Suggestion]:
    if data.get("nova_profile") == 1 and isinstance(data.get("items"), list):
        items = [NewItem.model_validate(item) for item in data["items"]]
        return [Suggestion(kind=item.kind, value=item.value, source={"source": "profile file", "text": item.value.text})
                for item in items]
    if "credentialSubject" in data or "issuer" in data and "name" in data:
        return badge_suggestions(data)
    raise ValueError("Choose a Nova profile JSON file (nova_profile: 1) or a credential badge JSON file.")


# Storage ------------------------------------------------------------------------------------------

INCLUDABLE = {"position", "engagement", "project", "certification", "education"}


def used(item: ProfileItem) -> bool:
    """Name, contact, summary and skills are always used; other kinds only when included."""
    return item.status != "rejected" and (item.kind not in INCLUDABLE or item.value.include)


def item_row(row) -> ProfileItem:
    return ProfileItem(id=row["id"], kind=row["kind"], value=ItemValue.model_validate_json(row["value"]),
                       status=row["status"], version=row["version"], sort=row["sort"],
                       sources=json.loads(row["sources"]), updated_at=row["updated_at"])


class Profile:
    def __init__(self, store: Store):
        self.store = store

    def items(self, db=None) -> list[ProfileItem]:
        if db is None:
            with self.store.connect() as db:
                return self.items(db)
        rows = db.execute("SELECT * FROM profile_items ORDER BY sort, id").fetchall()
        return [item_row(row) for row in rows]

    def sections(self, db) -> list[str]:
        return [row[0] for row in db.execute(
            "SELECT DISTINCT json_extract(source, '$.project_id') FROM facts WHERE synthetic = 0 "
            "AND json_extract(source, '$.project_id') IS NOT NULL ORDER BY 1")]

    def merge(self, suggestions: list[Suggestion]) -> dict:
        added = updated = 0
        touched = []
        with self.store.connect(write=True) as db:
            sections = self.sections(db)
            items = self.items(db)
            next_sort = max((item.sort for item in items), default=0) + 1
            for suggestion in suggestions:
                value = suggestion.value
                if suggestion.kind in {"position", "engagement", "project"} and not value.sections and sections:
                    label = value.client or value.title or value.employer or value.text
                    value = value.model_copy(update={"sections": best_sections(
                        label, sections, minimum=2 if suggestion.kind == "project" else 1)})
                match = next((item for item in items if item.kind == suggestion.kind
                              and same_entity(item.kind, item.value, value)), None)
                if match is None:
                    item = ProfileItem(id=str(uuid4()), kind=suggestion.kind, value=value, status="pending",
                                       version=1, sort=next_sort, sources=[suggestion.source], updated_at=timestamp())
                    next_sort += 1
                    db.execute("INSERT INTO profile_items VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (item.id, item.kind, item.value.model_dump_json(), item.status, item.version,
                                item.sort, json.dumps(item.sources), item.updated_at))
                    items.append(item)
                    touched.append(item.id)
                    added += 1
                    continue
                touched.append(match.id)
                if suggestion.source in match.sources:
                    continue
                sources = [*match.sources, suggestion.source]
                new_value = match.value
                from_template = suggestion.source.get("source") == "template"
                if from_template and match.status == "pending" and not any(
                        source.get("source") == "template" for source in match.sources):
                    # Prefer the template's wording so unchanged lines keep their exact formatting.
                    new_value = value.model_copy(update={"sections": match.value.sections or value.sections})
                db.execute("UPDATE profile_items SET value = ?, sources = ?, updated_at = ? WHERE id = ?",
                           (new_value.model_dump_json(), json.dumps(sources), timestamp(), match.id))
                match.sources, match.value = sources, new_value
                updated += 1
        return {"added": added, "updated": updated, "ids": touched}

    def add(self, item: NewItem) -> ProfileItem:
        result = self.merge([Suggestion(kind=item.kind, value=item.value,
                                        source={"source": "manual", "text": item.value.text, "id": str(uuid4())})])
        return next(entry for entry in self.items() if entry.id == result["ids"][0])

    def edit(self, item_id: str, edit: Edit) -> ProfileItem:
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT * FROM profile_items WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(item_id)
            item = item_row(row)
            if item.version != edit.version:
                raise ValueError("This profile item changed. Reload before editing it.")
            if item.value == edit.value:
                return item
            # The owner's own edit is their confirmation: an approved item stays approved, a pending one stays pending.
            db.execute("UPDATE profile_items SET value = ?, version = version + 1, "
                       "updated_at = ? WHERE id = ?", (edit.value.model_dump_json(), timestamp(), item_id))
            return item_row(db.execute("SELECT * FROM profile_items WHERE id = ?", (item_id,)).fetchone())

    def review(self, item_id: str, review: Review) -> ProfileItem:
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT * FROM profile_items WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(item_id)
            item = item_row(row)
            if item.version != review.version:
                raise ValueError("This profile item changed. Reload before reviewing it.")
            if item.status != review.status:
                db.execute("UPDATE profile_items SET status = ?, version = version + 1, updated_at = ? WHERE id = ?",
                           (review.status, timestamp(), item_id))
                return item_row(db.execute("SELECT * FROM profile_items WHERE id = ?", (item_id,)).fetchone())
            return item

    def confirm(self) -> int:
        """One-time confirmation: approve every pending item the résumé will use. Excluded items stay pending."""
        with self.store.connect(write=True) as db:
            pending = [item for item in self.items(db) if item.status == "pending" and used(item)]
            for item in pending:
                db.execute("UPDATE profile_items SET status = 'approved', version = version + 1, updated_at = ? "
                           "WHERE id = ?", (timestamp(), item.id))
            return len(pending)

    def remap(self) -> int:
        """Suggest inventory sections for pending items that have none, after a new inventory import."""
        changed = 0
        with self.store.connect(write=True) as db:
            sections = self.sections(db)
            for item in self.items(db):
                if item.kind in {"position", "engagement", "project"} and item.status == "pending" \
                        and not item.value.sections and sections:
                    label = item.value.client or item.value.title or item.value.employer or item.value.text
                    found = best_sections(label, sections, minimum=2 if item.kind == "project" else 1)
                    if found:
                        db.execute("UPDATE profile_items SET value = ? WHERE id = ?",
                                   (item.value.model_copy(update={"sections": found}).model_dump_json(), item.id))
                        changed += 1
        return changed
