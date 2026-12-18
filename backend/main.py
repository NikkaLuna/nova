from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .backup import BackupError, BackupInfo, create_backup, list_backups, verify_backup
from .budget import Balance, BudgetExceeded
from .evaluation import EvaluationUnavailable, Matching
from .evidence import Evaluation, EvaluationSummary
from .inventory import AddFact, DEMO, Fact, Inventory, InventoryImport, Review
from .inventory_markdown import MarkdownInventory, parse_markdown_inventory
from .openai_extraction import OptionalExtraction
from .posting_extraction import PostingExtractor
from .public_fetch import RetrievalError, https_parts
from .screening import JobInput
from .store import Job, Store, default_db


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


class Preferences(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=50)
    mode: Literal["active", "passive"]


class Settings(Preferences):
    seeded_at: str


class Dashboard(BaseModel):
    jobs: list[Job]
    settings: Settings
    evaluations: dict[str, EvaluationSummary]
    deferred_evaluations: dict[str, str]


class Action(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    action: Literal["save", "dismiss", "restore"]
    note: str = Field(default="", max_length=500)


class EvaluationResult(BaseModel):
    evaluation: Evaluation
    reused: bool


class AnalyzeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2083)
    job_id: str | None = Field(default=None, max_length=160)


class PostingAnalysis(BaseModel):
    job: Job
    evaluation: Evaluation | None
    provider: str = ""
    warnings: list[str] = Field(default_factory=list)


def duplicate_error():
    return HTTPException(409, "This posting is already in Opportunities. Open it and use Edit posting to analyze it again.")


def create_app(db_path: Path | None = None, extractor: PostingExtractor | None = None) -> FastAPI:
    store = Store(db_path or default_db())
    inventory = Inventory(store)
    matching = Matching(store)
    postings = extractor or PostingExtractor()
    optional_ai = OptionalExtraction(matching.budget)

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
        yield

    app = FastAPI(title="Nova", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.get("/api/health")
    def health():
        return {"app": "Nova", "phase": 2, "mode": "offline"}

    @app.get("/api/dashboard", response_model=Dashboard)
    def dashboard():
        jobs, settings = store.dashboard()
        return Dashboard(jobs=jobs, settings=Settings(**settings), evaluations=matching.summaries(jobs),
                         deferred_evaluations=matching.deferred(jobs))

    @app.get("/api/inventory")
    def list_inventory() -> list[Fact]:
        return inventory.list_facts()

    @app.post("/api/inventory")
    def add_fact(fact: AddFact):
        try:
            return {"added": inventory.ingest([fact])}
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/inventory/import")
    def import_inventory(payload: InventoryImport | MarkdownInventory):
        try:
            if isinstance(payload, MarkdownInventory):
                payload = parse_markdown_inventory(payload)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        try:
            added = inventory.ingest(payload.facts)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        jobs, _ = store.dashboard()
        return {"added": added, "evaluated": matching.evaluate_saved(jobs)}

    @app.post("/api/inventory/demo")
    def import_demo():
        return {"added": inventory.ingest(DEMO, synthetic=True)}

    @app.put("/api/inventory/{scope}/{fact_id:path}")
    def review_fact(scope: Literal["sample", "personal"], fact_id: str, review: Review) -> Fact:
        try:
            return inventory.review(fact_id, scope == "sample", review)
        except KeyError as error:
            raise HTTPException(404, "Fact not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/budget")
    def budget() -> Balance:
        return matching.budget.balance()

    @app.get("/api/jobs/{job_id}/evaluation")
    def current_evaluation(job_id: str) -> Evaluation | None:
        try:
            return matching.current(job_id)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error

    @app.post("/api/jobs/{job_id}/evaluation")
    def evaluate_job(job_id: str) -> EvaluationResult:
        try:
            result, reused = matching.run(job_id)
            return EvaluationResult(evaluation=result, reused=reused)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error
        except BudgetExceeded as error:
            raise HTTPException(429, str(error)) from error
        except EvaluationUnavailable as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/jobs", status_code=201)
    def add_job(job: JobInput) -> Job:
        try:
            saved = store.add(job)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        matching.evaluate_saved([saved])
        return saved

    @app.post("/api/jobs/analyze")
    def analyze_posting(request: AnalyzeRequest) -> PostingAnalysis:
        url = request.url.strip()
        editing = request.job_id or ""
        if editing:
            try:
                with store.connect() as db:
                    existing = store.get(db, editing)
            except KeyError as error:
                raise HTTPException(404, "Job not found") from error
            if existing.synthetic:
                raise HTTPException(409, "Sample postings cannot be edited.")
        try:
            https_parts(url)
            if store.duplicate(url, omit=editing):
                raise duplicate_error()
            draft, warnings, provider = postings.retrieve(url)
        except RetrievalError as error:
            status = 410 if error.status in {404, 410} else 422
            raise HTTPException(status, str(error)) from error
        if draft.url and store.duplicate(str(draft.url), omit=editing):
            raise duplicate_error()
        try:
            draft, note = optional_ai.enrich(draft)
            if note:
                warnings.append(note)
        except (BudgetExceeded, ValueError) as error:
            warnings.append(str(error))
        job, evaluation = matching.preview(draft)
        return PostingAnalysis(job=job, evaluation=evaluation, provider=provider, warnings=warnings)

    @app.post("/api/jobs/preview")
    def preview_posting(draft: JobInput) -> PostingAnalysis:
        job, evaluation = matching.preview(draft)
        return PostingAnalysis(job=job, evaluation=evaluation)

    @app.put("/api/jobs/{job_id}")
    def complete_job(job_id: str, job: JobInput) -> Job:
        try:
            saved = store.complete(job_id, job)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        matching.evaluate_saved([saved])
        return saved

    @app.post("/api/jobs/{job_id}/decisions")
    def decide_job(job_id: str, action: Action) -> Job:
        try:
            return store.decide(job_id, action.action, action.note)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    # Restore is intentionally absent from the web API. It runs offline through Backup-Nova.ps1
    # while Nova is stopped and only with the owner's explicit approval.
    @app.get("/api/backups")
    def backups() -> list[BackupInfo]:
        return list_backups(store.path)

    @app.post("/api/backups", status_code=201)
    def back_up_now() -> BackupInfo:
        try:
            return create_backup(store.path, "manual")
        except BackupError as error:
            raise HTTPException(409, f"The backup was not created. {error}") from error

    @app.post("/api/backups/{name}/verify")
    def verify(name: str) -> BackupInfo:
        try:
            return verify_backup(store.path, name)
        except KeyError as error:
            raise HTTPException(404, "Backup not found") from error
        except BackupError as error:
            raise HTTPException(409, f"Verification failed. {error}") from error

    @app.put("/api/preferences")
    def set_preferences(preferences: Preferences):
        store.set_preferences(preferences.model_dump())
        return preferences

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def frontend():
        if not (DIST / "index.html").is_file():
            raise HTTPException(503, "Run Setup-Nova.ps1 to build Nova.")
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-store"})

    return app


app = create_app()
