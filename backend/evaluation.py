import hashlib
import json
from datetime import UTC, datetime
from threading import Lock
from typing import Protocol

from .budget import Budget, BudgetExceeded, CENTRAL
from .evidence import (Criterion, Evidence, Evaluation, EvaluationSummary, normalize,
                       posting_plan, score_evidence, support)
from .inventory import Fact, matching_facts
from .positioning import load_positioning
from .roles import load as load_preferences
from . import geography
from .screening import YEARS, JobInput, Result, screen, scoring_allowed
from .store import Job, Store, timestamp


VERSIONS = ("balanced-rules-3", "mock-prompt-1", "structured-evidence-1")
SIMULATED_MAX_CENTS = 3
SIMULATED_ACTUAL_CENTS = 1


class EvaluationUnavailable(ValueError):
    pass


class Adapter(Protocol):
    identifier: str

    def evaluate(self, posting: str, facts: list[Fact], as_of) -> dict: ...


class MockAdapter:
    """Local structured-response stand-in. It has no credentials, network or action tools."""

    identifier = "nova-offline-mock-v1"

    def evaluate(self, posting: str, facts: list[Fact], as_of) -> dict:
        requirements, concerns = posting_plan(posting, facts)
        criteria = []
        for item in requirements:
            level, ids = support(item, facts, as_of)
            criteria.append(Criterion(**item.model_dump(), level=level, fact_ids=ids))
        confidence = "moderate" if any(item.dimension == "Responsibilities" and item.level == "direct"
                                       for item in criteria) else "limited"
        return Evidence(criteria=criteria, concerns=concerns, confidence=confidence).model_dump()


def evaluation_text(job: Job) -> str:
    details = job.details
    additions = []
    if details.required_skills:
        additions.append("Required skills: " + ", ".join(details.required_skills))
    if details.preferred_skills:
        additions.append("Preferred skills: " + ", ".join(details.preferred_skills))
    mentioned_years = {int(match[1]) for match in YEARS.finditer(job.description)}
    if details.required_years is not None and details.required_years not in mentioned_years:
        additions.append(f"Requires {details.required_years} years of relevant experience.")
    if details.preferred_years is not None and details.preferred_years not in mentioned_years:
        additions.append(f"{details.preferred_years} years of relevant experience preferred.")
    # A section reset keeps structured review fields separate from any preceding source section.
    return "\n".join([job.description, "Responsibilities", *additions]) if additions else job.description


def verify(payload: dict, job: Job, facts: list[Fact], as_of) -> Evidence:
    evidence = Evidence.model_validate(payload)
    description = evaluation_text(job)
    requirements, concerns = posting_plan(description, facts)
    available_ids = {fact.source.id for fact in facts}
    if len(evidence.criteria) != len(requirements):
        raise ValueError("Evaluation omitted or introduced posting criteria.")
    remaining = {item.model_dump_json() for item in requirements}
    for item in evidence.criteria:
        if normalize(item.excerpt) not in normalize(description):
            raise ValueError("Evaluation quoted evidence missing from the posting.")
        if not set(item.fact_ids).issubset(available_ids):
            raise ValueError("Evaluation cited an unknown or rejected fact.")
        key = item.model_dump_json(exclude={"level", "fact_ids"})
        if key not in remaining:
            raise ValueError("Evaluation criterion is not supported by the posting.")
        remaining.remove(key)
        level, ids = support(item, facts, as_of)
        if item.level != level or item.fact_ids != ids:
            raise ValueError("Evaluation match is not supported by the available inventory evidence.")
    if evidence.concerns != concerns:
        raise ValueError("Evaluation concerns do not match the posting evidence.")
    return evidence


class Matching:
    def __init__(self, store: Store, adapter: Adapter | None = None):
        self.store = store
        self.budget = Budget(store)
        self.adapter = adapter or MockAdapter()
        self._evaluation_lock = Lock()

    def fingerprint(self, job: Job, facts: list[Fact]) -> str:
        material_fields = {"title", "company", "workplace", "texas", "employment",
                           "salary_min", "salary_max", "employer_maturity", "sector", "details"}
        payload = [VERSIONS, self.adapter.identifier, job.synthetic,
                   job.model_dump(mode="json", include=material_fields),
                   "\n".join(normalize(line) for line in job.description.splitlines()),
                   # Trusted facts add a marker, so trusting the inventory refreshes scores; untrusted keys are unchanged.
                   [(fact.source.id, fact.version, "trusted") if fact.trusted else (fact.source.id, fact.version)
                    for fact in facts]]
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def current(self, job_id: str) -> Evaluation | None:
        with self.store.connect() as db:
            job = self.store.get(db, job_id)
            facts = matching_facts(db, job.synthetic)
            return self._cached(db, job, facts)

    def summaries(self, jobs: list[Job]) -> dict[str, EvaluationSummary]:
        with self.store.connect() as db:
            by_scope = {scope: matching_facts(db, scope) for scope in (True, False)}
            results = {}
            for job in jobs:
                current = self._cached(db, job, by_scope[job.synthetic])
                if current is not None:
                    results[job.id] = EvaluationSummary(**current.model_dump())
            return results

    def deferred(self, jobs: list[Job]) -> dict[str, str]:
        with self.store.connect() as db:
            by_scope = {scope: matching_facts(db, scope) for scope in (True, False)}
            queued = {row["job_id"]: row for row in db.execute("SELECT * FROM deferred_evaluations")}
            return {job.id: queued[job.id]["reason"] for job in jobs if job.id in queued
                    and self.fingerprint(job, by_scope[job.synthetic]) == queued[job.id]["fingerprint"]}

    def evaluate_saved(self, jobs: list[Job]) -> int:
        """Evaluate on explicit intake and import actions without blocking the save if evidence is missing."""
        evaluated = 0
        for job in jobs:
            if job.synthetic or job.state == "dismissed":
                continue
            try:
                self.run(job.id)
            except (EvaluationUnavailable, BudgetExceeded):
                continue
            evaluated += 1
        return evaluated

    def preview(self, draft: JobInput) -> tuple[Job, Evaluation | None]:
        recorded_at = timestamp()
        with self.store.connect() as db:
            place = geography.load(db)
        job = Job(**draft.model_dump(), id="preview", synthetic=False, first_seen=recorded_at,
                  state="new", restored=False, screening=screen(draft, place), score=None, rationale=None,
                  warning=None, history=[])
        if not scoring_allowed(job.screening) or not job.description or not job.title or not job.company:
            return job, None
        with self.store.connect() as db:
            facts = matching_facts(db, False)
            preferences = load_preferences(db)
            positioning = load_positioning(db)
        if not facts:
            return job, None
        as_of = datetime.now(UTC).astimezone(CENTRAL).date()
        evidence = verify(MockAdapter().evaluate(evaluation_text(job), facts, as_of), job, facts, as_of)
        return job, score_evidence(job, evidence, facts, as_of, recorded_at, preferences, positioning)

    def run(self, job_id: str) -> tuple[Evaluation, bool]:
        with self._evaluation_lock:
            with self.store.connect() as db:
                job = self.store.get(db, job_id)
                if job.screening.status == Result.EXCLUDE:
                    raise EvaluationUnavailable("This job has a confirmed exclusion. See the screening evidence.")
                if not scoring_allowed(job.screening):
                    raise EvaluationUnavailable("Confirm that this job can be worked from your location before "
                                                "evaluating it. Use Edit posting to add the work location.")
                if not job.description or not job.title or not job.company or any(
                    item.rule == "Core duties need evidence" for item in job.screening.findings
                ):
                    raise EvaluationUnavailable("Add the posting title, company and core duties before evaluating.")
                facts = matching_facts(db, job.synthetic)
                if not facts:
                    source = "Load sample inventory" if job.synthetic else "Import inventory"
                    raise EvaluationUnavailable(f"Use {source} in Professional Experience to add evidence for this job.")
                cached = self._cached(db, job, facts)
                if cached is not None:
                    return cached, True

            as_of = datetime.now(UTC).astimezone(CENTRAL).date()
            key = self.fingerprint(job, facts)
            for attempt_number in range(2):
                try:
                    attempt = self.budget.reserve(feature="job_evaluation", price_version="simulation-v1",
                                                  cents=SIMULATED_MAX_CENTS, evaluation=True)
                except BudgetExceeded as error:
                    message = f"{error} Evaluation deferred. Use Evaluate match to retry when budget is available."
                    with self.store.connect(write=True) as db:
                        db.execute("INSERT OR REPLACE INTO deferred_evaluations VALUES (?, ?, ?)",
                                   (job.id, key, message))
                    raise BudgetExceeded(message) from error
                try:
                    payload = self.adapter.evaluate(evaluation_text(job), facts, as_of)
                except TimeoutError:
                    if attempt_number == 0:
                        continue
                    raise EvaluationUnavailable("The simulated response timed out. Its budget reservation remains.")
                break
            self.budget.reconcile(attempt, SIMULATED_ACTUAL_CENTS)
            try:
                evidence = verify(payload, job, facts, as_of)
            except ValueError as error:
                raise EvaluationUnavailable("The simulator returned unsupported evidence. No evaluation was saved.") from error
            recorded_at = timestamp()
            with self.store.connect(write=True) as db:
                latest = self.store.get(db, job_id)
                if key != self.fingerprint(latest, matching_facts(db, latest.synthetic)):
                    raise EvaluationUnavailable("The posting or inventory changed. Run the evaluation again.")
                db.execute("INSERT OR IGNORE INTO evaluations VALUES (?, ?, ?, ?)",
                           (job.id, key, evidence.model_dump_json(), recorded_at))
                db.execute("DELETE FROM deferred_evaluations WHERE job_id = ?", (job.id,))
                preferences = load_preferences(db)
                positioning = load_positioning(db)
            return score_evidence(job, evidence, facts, as_of, recorded_at, preferences, positioning), False

    def refresh(self) -> int:
        """Rescore jobs whose saved evaluation predates the current rules. Local only: no model call and no budget."""
        refreshed = 0
        if not isinstance(self.adapter, MockAdapter):
            return refreshed
        with self.store.connect(write=True) as db:
            facts = matching_facts(db, False)
            as_of = datetime.now(UTC).astimezone(CENTRAL).date()
            for (job_id,) in db.execute("SELECT DISTINCT job_id FROM evaluations").fetchall():
                job = self.store.get(db, job_id)
                if job.synthetic or not facts or not scoring_allowed(job.screening) or self._cached(db, job, facts):
                    continue
                try:
                    evidence = verify(self.adapter.evaluate(evaluation_text(job), facts, as_of), job, facts, as_of)
                except ValueError:
                    continue    # Never stop Nova from starting. Evaluate match still works for this job.
                db.execute("INSERT OR IGNORE INTO evaluations VALUES (?, ?, ?, ?)",
                           (job.id, self.fingerprint(job, facts), evidence.model_dump_json(), timestamp()))
                refreshed += 1
        return refreshed

    def recorded(self, job_ids) -> list[tuple[Job, Evaluation]]:
        """Saved evaluations for these jobs, for run reporting. Never evaluates and never reserves budget."""
        found = []
        with self.store.connect() as db:
            for job_id in job_ids:
                try:
                    job = self.store.get(db, job_id)
                except KeyError:  # Merged or removed since the run recorded it.
                    continue
                if evaluation := self._cached(db, job, matching_facts(db, job.synthetic)):
                    found.append((job, evaluation))
        return found

    def _cached(self, db, job: Job, facts: list[Fact]) -> Evaluation | None:
        if not facts or not scoring_allowed(job.screening):
            return None
        row = db.execute("SELECT evidence, recorded_at FROM evaluations WHERE job_id = ? AND fingerprint = ?",
                         (job.id, self.fingerprint(job, facts))).fetchone()
        if not row:
            return None
        evidence = Evidence.model_validate_json(row["evidence"])
        as_of = datetime.now(UTC).astimezone(CENTRAL).date()
        for criterion in evidence.criteria:
            if criterion.years is not None:
                criterion.level, criterion.fact_ids = support(criterion, facts, as_of)
        return score_evidence(job, evidence, facts, as_of, row["recorded_at"], load_preferences(db), load_positioning(db))
