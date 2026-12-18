from datetime import date
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .store import Store, timestamp


State = Literal["pending", "approved", "rejected"]


class FactSource(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=4000)
    source_evidence: str = Field(min_length=1, max_length=8000)
    skills: list[str] = Field(default_factory=list, max_length=40)
    kind: Literal["skill", "responsibility", "ownership", "tenure", "advancement"] = "skill"
    project_id: str | None = Field(default=None, max_length=160)
    measurement_scope: str | None = Field(default=None, max_length=1000)
    start_date: date | None = None
    end_date: date | None = None
    ongoing: bool = False
    approval_state: State = "pending"

    @model_validator(mode="after")
    def supported_dates(self):
        if self.end_date and (not self.start_date or self.end_date < self.start_date or self.ongoing):
            raise ValueError("Provide a valid start and end, or mark the dated experience as ongoing.")
        if self.ongoing and not self.start_date:
            raise ValueError("An ongoing date range requires a start date.")
        if any(not skill or len(skill) > 80 for skill in self.skills):
            raise ValueError("Each skill must be between 1 and 80 characters.")
        return self


class InventoryImport(BaseModel):
    model_config = ConfigDict(extra="allow")
    schema_version: Literal["2.1"]
    facts: list[FactSource] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({fact.id for fact in self.facts}) != len(self.facts):
            raise ValueError("The import contains duplicate fact IDs.")
        return self


class AddFact(FactSource):
    id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=160)


class Review(BaseModel):
    status: State
    version: int = Field(ge=1)


class Fact(BaseModel):
    source: FactSource
    synthetic: bool
    status: State
    version: int
    # A pending personal fact counts as reviewed once the owner trusts the master inventory (one confirmation).
    trusted: bool = False


TRUST_KEY = "inventory_trusted_at"


def inventory_trusted(db) -> str | None:
    row = db.execute("SELECT value FROM settings WHERE key = ?", (TRUST_KEY,)).fetchone()
    return row["value"] if row else None


def withheld(fact: Fact) -> bool:
    return bool(getattr(fact.source, "withheld_from_matching", False))


def usable(fact: Fact) -> bool:
    """Approved individually, or pending in the trusted personal inventory. Rejected and withheld never count."""
    return not withheld(fact) and (fact.status == "approved" or (fact.trusted and fact.status == "pending"))


DEMO = [
    FactSource(id="demo-python", text="Built and maintained Python APIs for a fictional operations team.",
               source_evidence="Synthetic project log records Python API implementation and maintenance.",
               skills=["Python", "APIs"], kind="responsibility", project_id="demo-service"),
    FactSource(id="demo-ai", text="Built LangChain workflows for fictional document automation.",
               source_evidence="Synthetic project notes list LangChain workflow implementation.",
               skills=["LangChain", "document automation"], kind="responsibility", project_id="demo-docs"),
    FactSource(id="demo-ownership", text="Owned the deployment of a fictional Python API service.",
               source_evidence="Synthetic release log assigns ownership of the Python API service.",
               skills=["Python", "APIs"], kind="ownership", project_id="demo-service"),
    FactSource(id="demo-tenure", text="Worked on Python APIs from January 2022 through January 2025.",
               source_evidence="Synthetic activity log dates project work to Jan 2022–Jan 2025.",
               skills=["Python", "APIs"], kind="tenure", project_id="demo-service",
               start_date=date(2022, 1, 1), end_date=date(2025, 1, 1)),
]


def fact_row(row, trusted: bool = False) -> Fact:
    fact = Fact(source=FactSource.model_validate_json(row["source"]), synthetic=bool(row["synthetic"]),
                status=row["status"], version=row["version"])
    if trusted and not fact.synthetic and fact.status == "pending" and not withheld(fact):
        fact.trusted = True
    return fact


def matching_facts(db, synthetic: bool) -> list[Fact]:
    trusted = not synthetic and inventory_trusted(db) is not None
    facts = (fact_row(row, trusted) for row in db.execute(
        "SELECT * FROM facts WHERE synthetic = ? AND status != 'rejected' ORDER BY id", (synthetic,)
    ))
    return [fact for fact in facts if not getattr(fact.source, "withheld_from_matching", False)
            and (fact.status == "approved" or fact.source.approval_state != "rejected")]


class Inventory:
    def __init__(self, store: Store):
        self.store = store

    def list_facts(self) -> list[Fact]:
        with self.store.connect() as db:
            trusted = inventory_trusted(db) is not None
            return [fact_row(row, trusted) for row in db.execute("SELECT * FROM facts ORDER BY synthetic, recorded_at, id")]

    def ingest(self, sources: list[FactSource], synthetic: bool = False) -> int:
        added = 0
        with self.store.connect(write=True) as db:
            for fact in sources:
                row = db.execute("SELECT source FROM facts WHERE id = ? AND synthetic = ?",
                                 (fact.id, synthetic)).fetchone()
                if row:
                    if FactSource.model_validate_json(row["source"]) != fact:
                        raise ValueError(f"A different fact already uses ID {fact.id}. Review the import first.")
                    continue
                db.execute("INSERT INTO facts VALUES (?, ?, ?, 'pending', 1, ?)",
                           (fact.id, synthetic, fact.model_dump_json(), timestamp()))
                added += 1
        return added

    def review(self, fact_id: str, synthetic: bool, review: Review) -> Fact:
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT * FROM facts WHERE id = ? AND synthetic = ?", (fact_id, synthetic)).fetchone()
            if row is None:
                raise KeyError(fact_id)
            fact = fact_row(row)
            if fact.version != review.version:
                raise ValueError("This fact changed. Reload the inventory before reviewing it.")
            if fact.status != review.status:
                db.execute("UPDATE facts SET status = ?, version = version + 1 WHERE id = ? AND synthetic = ?",
                           (review.status, fact_id, synthetic))
            return fact_row(db.execute("SELECT * FROM facts WHERE id = ? AND synthetic = ?", (fact_id, synthetic)).fetchone(),
                            inventory_trusted(db) is not None)
