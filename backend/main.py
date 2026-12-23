import asyncio
import base64
import hashlib
import binascii
import json
import logging
import sqlite3
from contextlib import asynccontextmanager, suppress
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import geography
from .analytics import Analytics, Baselines, Filters
from .assistant import Assistant, Question
from .backup import BackupError, BackupInfo, create_backup, list_backups, verify_backup
from .onedrive_backup import OneDriveBackup, OneDriveError, OneDriveSettings
from .budget import Balance, BudgetExceeded
from .interview import GeneratePrep, InterviewWorkspace, MockAnswer, PrepNotes, Progress, SalaryPreferences
from .discovery import Discovery, DiscoverySettings
from .discovery_web import MAX_CENTS as SEARCH_MAX_CENTS
from .documents import Approve, DocumentSettings, DocumentView, Documents, Revise, SetupConfirm, TemplateInfo
from .evaluation import EvaluationUnavailable, Matching
from .evidence import Evaluation, EvaluationSummary
from .inventory import AddFact, DEMO, Fact, Inventory, InventoryImport, Review
from .inventory_markdown import MarkdownInventory, parse_markdown_inventory
from .openai_extraction import OptionalExtraction
from .discovery_all import latest as combined_run, run_all
from .outlook import OutlookDiscovery, OutlookSettings
from .outlook_graph import OutlookError
from .posting_extraction import PostingExtractor
from .positioning import KEY as POSITIONING_KEY, Positioning, load_positioning
from .profile import Edit as ProfileEdit, NewItem, ProfileItem, Review as ProfileReview, json_suggestions, markdown_suggestions
from .public_fetch import RetrievalError, https_parts
from .roles import RolePreferences, families
from .screening import JobInput
from .store import ConfirmationRequired, Job, Store, default_db
from .tracking import Details, EventCorrection, NewReminder, ReminderAction, StageChange, Tracking
from .word_pages import Renderer, WordRenderer


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
CLEANUP_INTERVAL = 15 * 60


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
    freshness: dict[str, dict] = Field(default_factory=dict)
    applications: dict[str, dict] = Field(default_factory=dict)


class Action(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    action: Literal["save", "dismiss", "restore", "delete", "undelete"]
    note: str = Field(default="", max_length=500)
    confirm: bool = False   # Required to delete a job with saved status, notes, documents, prep or applications.


class EvaluationResult(BaseModel):
    evaluation: Evaluation
    reused: bool


class AnalyzeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2083)
    job_id: str | None = Field(default=None, max_length=160)


class Upload(BaseModel):
    filename: str = Field(min_length=1, max_length=260)
    content_base64: str = Field(min_length=1, max_length=14_000_000)

    def data(self) -> bytes:
        try:
            return base64.b64decode(self.content_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise HTTPException(422, "The uploaded file could not be read.") from error


class ProfileImport(BaseModel):
    filename: str = Field(min_length=1, max_length=260)
    text: str = Field(min_length=1, max_length=2_000_000)


class NewDocument(BaseModel):
    kind: Literal["resume", "cover_letter"]


class PostingAnalysis(BaseModel):
    job: Job
    evaluation: Evaluation | None
    provider: str = ""
    warnings: list[str] = Field(default_factory=list)


def duplicate_error():
    return HTTPException(409, "This posting is already in Opportunities. Open it and use Edit posting to analyze it again.")


def create_app(db_path: Path | None = None, extractor: PostingExtractor | None = None,
               renderer: Renderer | None = None, drafter=None, web=None, theirstack=None, interview_coach=None,
               outlook_auth=None, outlook_inbox=None, onedrive_auth=None, onedrive_drive=None) -> FastAPI:
    store = Store(db_path or default_db())
    inventory = Inventory(store)
    matching = Matching(store)
    postings = extractor or PostingExtractor()
    optional_ai = OptionalExtraction(matching.budget)
    discovery = Discovery(store, matching, postings, web, theirstack)
    outlook = OutlookDiscovery(store, outlook_auth, outlook_inbox, discovery)
    documents = Documents(store, matching.budget, renderer=renderer or WordRenderer(), drafter=drafter,
                          on_trust=lambda: matching.evaluate_saved(store.dashboard()[0]))
    tracking = Tracking(store)
    onedrive = OneDriveBackup(store, onedrive_auth, onedrive_drive)
    assistant = Assistant(store, matching, tracking)
    interview = InterviewWorkspace(store, matching, interview_coach)
    analytics = Analytics(store, matching, tracking, roles=lambda: families(discovery.settings()))

    async def cleanup_periodically():
        while True:
            await asyncio.sleep(CLEANUP_INTERVAL)
            try:
                await asyncio.to_thread(discovery.cleanup)
            except sqlite3.Error:
                logging.getLogger(__name__).warning("Could not archive expired job opportunities. Will retry.")

    @asynccontextmanager
    async def lifespan(_app):
        removed = store.initialize()
        if removed:
            logging.getLogger("uvicorn.error").info("Removed %d confirmed sample jobs during database upgrade.", removed)
        discovery.cleanup()
        matching.refresh()
        cleanup_task = asyncio.create_task(cleanup_periodically())
        try:
            yield
        finally:
            cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task

    app = FastAPI(title="Nova", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.get("/api/profile/positioning")
    def positioning() -> Positioning:
        with store.connect() as db:
            return load_positioning(db)

    @app.put("/api/profile/positioning")
    def update_positioning(profile: Positioning) -> Positioning:
        with store.connect(write=True) as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (POSITIONING_KEY, profile.model_dump_json()))
        return profile

    @app.get("/api/health")
    def health():
        return {"app": "Nova", "phase": 6, "mode": "local"}

    # Reading discovery state never starts a run or any paid work. Only Run now and the scheduled runner do.
    @app.get("/api/discovery")
    def discovery_overview():
        with store.connect() as db:
            review = db.execute("SELECT value FROM settings WHERE key = 'geography_review'").fetchone()
        return {**discovery.overview(), "search_max_cents": SEARCH_MAX_CENTS, "combined_run": combined_run(store),
                "work_locations": {"countries": list(geography.COUNTRIES), "states": list(geography.STATES)},
                "geography_review": json.loads(review[0]) if review else None}

    @app.put("/api/discovery/settings")
    def discovery_settings(settings: DiscoverySettings) -> DiscoverySettings:
        try:
            saved = discovery.configure(settings)
            discovery.cleanup()
            return saved
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/discovery/preferences")
    def confirm_discovery_preferences(preferences: RolePreferences) -> DiscoverySettings:
        try:
            return discovery.confirm_preferences(preferences.model_dump(exclude_unset=True))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/discovery/report")
    def discovery_report():
        return discovery.report()

    def outlook_local_action(request: Request):
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            raise HTTPException(403, "Open Nova locally to change or check Outlook discovery.")

    def outlook_call(action):
        try:
            return action()
        except OutlookError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/outlook")
    def outlook_overview():
        return outlook.overview()

    @app.put("/api/outlook/settings", dependencies=[Depends(outlook_local_action)])
    def outlook_settings(settings: OutlookSettings):
        return outlook_call(lambda: outlook.configure(settings))

    @app.post("/api/outlook/connect", dependencies=[Depends(outlook_local_action)])
    def outlook_connect():
        return outlook_call(outlook.connect)

    @app.post("/api/outlook/disconnect", dependencies=[Depends(outlook_local_action)])
    def outlook_disconnect():
        return outlook_call(outlook.disconnect)

    @app.post("/api/outlook/test", dependencies=[Depends(outlook_local_action)])
    def outlook_test():
        return outlook_call(outlook.test_connection)

    @app.post("/api/outlook/run", dependencies=[Depends(outlook_local_action)])
    def outlook_run():
        return outlook_call(outlook.run)

    @app.post("/api/discovery/run")
    def run_discovery():
        return discovery.run()

    @app.post("/api/discovery/run-all")
    def run_all_discovery():
        # Home's Run now: Outlook alerts, then TheirStack and boards, under one lock. Settings keeps each source's own check.
        return run_all(discovery, outlook)

    @app.get("/api/jobs/{job_id}/sources")
    def job_sources(job_id: str):
        return discovery.sources(job_id)

    @app.get("/api/dashboard", response_model=Dashboard)
    def dashboard():
        jobs, settings = store.dashboard()
        return Dashboard(jobs=jobs, settings=Settings(**settings), evaluations=matching.summaries(jobs),
                         deferred_evaluations=matching.deferred(jobs), freshness=discovery.freshness(),
                         applications=tracking.by_job())

    # Phase 5 tracking. Only the owner's explicit actions change an application.
    def tracking_call(action):
        try:
            return action()
        except KeyError as error:
            raise HTTPException(404, "Application record not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/applications")
    def applications():
        return tracking.overview()

    @app.post("/api/jobs/{job_id}/application", status_code=201)
    def start_application(job_id: str, change: StageChange):
        summary = matching.current(job_id) if store_has(job_id) else None
        return tracking_call(lambda: tracking.start(job_id, change, summary.score if summary else None))

    def store_has(job_id: str) -> bool:
        with store.connect() as db:
            return db.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone() is not None

    @app.post("/api/applications/{application_id}/events")
    def add_stage(application_id: str, change: StageChange):
        return tracking_call(lambda: tracking.add_event(application_id, change))

    @app.put("/api/applications/{application_id}/events/{event_id}")
    def correct_stage(application_id: str, event_id: int, correction: EventCorrection):
        return tracking_call(lambda: tracking.correct_event(application_id, event_id, correction))

    @app.delete("/api/applications/{application_id}/events/{event_id}")
    def remove_stage(application_id: str, event_id: int):
        return tracking_call(lambda: tracking.remove_event(application_id, event_id))

    @app.put("/api/applications/{application_id}")
    def application_details(application_id: str, details: Details):
        return tracking_call(lambda: tracking.update_details(application_id, details))

    @app.post("/api/applications/{application_id}/reminders", status_code=201)
    def add_follow_up(application_id: str, reminder: NewReminder):
        return tracking_call(lambda: tracking.add_reminder(application_id, reminder))

    @app.post("/api/reminders/{reminder_id}")
    def follow_up_action(reminder_id: int, action: ReminderAction):
        return tracking_call(lambda: tracking.act_on_reminder(reminder_id, action))

    @app.post("/api/applications/{application_id}/prep")
    def prepare_interview(application_id: str):
        return tracking_call(lambda: assistant.prepare(application_id))

    def interview_call(action):
        try:
            return action()
        except KeyError as error:
            raise HTTPException(404, "The saved job or interview question is unavailable.") from error
        except BudgetExceeded as error:
            raise HTTPException(429, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/jobs/{job_id}/interview")
    def interview_workspace(job_id: str):
        return interview_call(lambda: interview.workspace(job_id))

    @app.post("/api/jobs/{job_id}/interview/generate")
    def generate_interview(job_id: str, request: GeneratePrep):
        return interview_call(lambda: interview.generate(job_id, request))

    @app.put("/api/jobs/{job_id}/interview/notes")
    def save_interview_notes(job_id: str, notes: PrepNotes):
        return interview_call(lambda: interview.save_notes(job_id, notes))

    @app.put("/api/jobs/{job_id}/interview/salary")
    def save_interview_salary(job_id: str, targets: SalaryPreferences):
        return interview_call(lambda: interview.save_salary(job_id, targets))

    @app.put("/api/jobs/{job_id}/interview/questions/{question_id}")
    def update_interview_progress(job_id: str, question_id: str, mark: Progress):
        return interview_call(lambda: interview.progress(job_id, question_id, mark))

    @app.post("/api/jobs/{job_id}/interview/attempts")
    def practice_interview(job_id: str, answer: MockAnswer):
        return interview_call(lambda: interview.attempt(job_id, answer))

    @app.get("/api/applications/{application_id}/documents/{revision_id}")
    def submitted_document(application_id: str, revision_id: int):
        name, digest = tracking_call(lambda: tracking.submitted_file(application_id, revision_id))
        path = documents.root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise HTTPException(409, "The submitted file is missing or changed on disk since it was approved.")
        return FileResponse(path, filename=path.name,
                            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    # Analytics only reads records. Baselines are the owner's own estimates of manual effort.
    @app.get("/api/analytics")
    def analytics_report(start: date | None = None, end: date | None = None, family: str = "", source: str = "",
                         band: str = ""):
        try:
            return analytics.report(Filters(start=start, end=end, family=family, source=source, band=band))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.put("/api/analytics/baselines")
    def analytics_baselines(baselines: Baselines) -> Baselines:
        return analytics.set_baselines(baselines)

    # Ask Nova is read-only: it answers from stored records and never changes data or spends budget.
    @app.post("/api/ask")
    def ask_nova(question: Question):
        return assistant.ask(question.question)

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
        original = payload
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
        evaluated = matching.evaluate_saved(jobs)
        profile = {"added": 0}
        if isinstance(original, MarkdownInventory):
            # The master inventory's employment and credential sections prefill pending profile suggestions.
            profile = documents.profile.merge(markdown_suggestions(original.markdown))
        documents.profile.remap()
        return {"added": added, "evaluated": evaluated, "profile_suggestions": profile["added"]}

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
            if (duplicate := store.duplicate(url, omit=editing)) and not duplicate.archived_at:
                raise duplicate_error()
            draft, warnings, provider = postings.retrieve(url)
        except RetrievalError as error:
            status = 410 if error.status in {404, 410} else 422
            raise HTTPException(status, str(error)) from error
        if (duplicate := store.duplicate(omit=editing, draft=draft)) and not duplicate.archived_at:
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
            return store.decide(job_id, action.action, action.note, confirm=action.confirm)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error
        except ConfirmationRequired as error:
            raise HTTPException(428, str(error)) from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/profile/confirm")
    def confirm_profile():
        return documents.confirm_setup(SetupConfirm(profile=True))

    @app.get("/api/profile")
    def profile_items():
        with store.connect() as db:
            return {"items": documents.profile.items(db), "sections": documents.profile.sections(db)}

    @app.post("/api/profile", status_code=201)
    def add_profile_item(item: NewItem) -> ProfileItem:
        return documents.profile.add(item)

    @app.post("/api/profile/import")
    def import_profile(upload: ProfileImport):
        name = upload.filename.lower()
        try:
            if name.endswith((".md", ".markdown")):
                suggestions = markdown_suggestions(upload.text)
            elif name.endswith(".json"):
                suggestions = json_suggestions(json.loads(upload.text))
            else:
                raise ValueError("Import a Nova inventory Markdown file, a Nova profile JSON file or a credential "
                                 "JSON file. Import résumé templates under Template.")
        except (ValueError, TypeError) as error:
            raise HTTPException(422, str(error) if not isinstance(error, json.JSONDecodeError)
                                else "The JSON file could not be read.") from error
        if not suggestions:
            raise HTTPException(422, "No profile information was found in this file.")
        return documents.profile.merge(suggestions)

    @app.put("/api/profile/{item_id}")
    def edit_profile_item(item_id: str, edit: ProfileEdit) -> ProfileItem:
        try:
            return documents.profile.edit(item_id, edit)
        except KeyError as error:
            raise HTTPException(404, "Profile item not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.put("/api/profile/{item_id}/review")
    def review_profile_item(item_id: str, review: ProfileReview) -> ProfileItem:
        try:
            return documents.profile.review(item_id, review)
        except KeyError as error:
            raise HTTPException(404, "Profile item not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/templates")
    def templates() -> list[TemplateInfo]:
        return documents.templates()

    @app.post("/api/templates", status_code=201)
    def import_template(upload: Upload):
        if not upload.filename.lower().endswith(".docx"):
            raise HTTPException(422, "Choose a Word .docx file.")
        try:
            info, merged = documents.import_template(upload.filename, upload.data())
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return {"template": info, "profile": merged}

    @app.put("/api/templates/{template_id}/confirm")
    def confirm_template(template_id: str) -> TemplateInfo:
        try:
            return documents.confirm_template(template_id)
        except KeyError as error:
            raise HTTPException(404, "Template not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/drafting")
    def drafting():
        return {**documents.drafting(), "word": documents.renderer.available() if documents.renderer else False}

    @app.get("/api/documents")
    def list_documents(job_id: str | None = None):
        return documents.summaries(job_id)

    @app.get("/api/documents/setup")
    def document_setup():
        return documents.setup()

    @app.post("/api/documents/setup")
    def confirm_document_setup(confirm: SetupConfirm):
        try:
            return documents.confirm_setup(confirm)
        except KeyError as error:
            raise HTTPException(404, "Template not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.put("/api/documents/settings")
    def document_settings(change: DocumentSettings):
        return documents.update_settings(change)

    @app.post("/api/jobs/{job_id}/documents/{kind}/generate")
    def generate_document(job_id: str, kind: Literal["resume", "cover_letter"]) -> DocumentView:
        try:
            return documents.generate(job_id, kind)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/api/jobs/{job_id}/documents", status_code=201)
    def create_document(job_id: str, request: NewDocument) -> DocumentView:
        try:
            return documents.create(job_id, request.kind)
        except KeyError as error:
            raise HTTPException(404, "Job not found") from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    def document_call(action):
        try:
            return action()
        except KeyError as error:
            raise HTTPException(404, "Document not found") from error
        except BudgetExceeded as error:
            raise HTTPException(429, str(error)) from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/documents/{document_id}")
    def get_document(document_id: str) -> DocumentView:
        return document_call(lambda: documents.get(document_id))

    @app.put("/api/documents/{document_id}")
    def revise_document(document_id: str, change: Revise) -> DocumentView:
        return document_call(lambda: documents.revise(document_id, change))

    @app.put("/api/documents/{document_id}/edit")
    def edit_document(document_id: str, change: Revise) -> DocumentView:
        return document_call(lambda: documents.edit(document_id, change))

    @app.post("/api/documents/{document_id}/finish")
    def finish_document(document_id: str) -> DocumentView:
        return document_call(lambda: documents.finish(document_id))

    @app.post("/api/documents/{document_id}/regenerate")
    def regenerate_document(document_id: str) -> DocumentView:
        return document_call(lambda: documents.regenerate(document_id))

    @app.post("/api/documents/{document_id}/draft")
    def draft_document(document_id: str):
        view, warnings = document_call(lambda: documents.draft_ai(document_id))
        return {"document": view, "warnings": warnings}

    @app.post("/api/documents/{document_id}/check")
    def check_document(document_id: str) -> DocumentView:
        return document_call(lambda: documents.check(document_id))

    @app.post("/api/documents/{document_id}/approve")
    def approve_document(document_id: str, approval: Approve) -> DocumentView:
        return document_call(lambda: documents.approve(document_id, approval))

    @app.get("/api/documents/{document_id}/download")
    def download_document(document_id: str):
        path, filename = document_call(lambda: documents.export_file(document_id))
        return FileResponse(path, filename=filename,
                            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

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

    # Secondary copies in the Nova account's OneDrive app folder. Reading the status makes no network call.
    def onedrive_call(action):
        try:
            return action()
        except (OneDriveError, OutlookError) as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/backups/onedrive")
    def onedrive_overview():
        return onedrive.overview()

    @app.put("/api/backups/onedrive/settings", dependencies=[Depends(outlook_local_action)])
    def onedrive_settings(settings: OneDriveSettings):
        return onedrive_call(lambda: onedrive.configure(settings))

    @app.post("/api/backups/onedrive/connect", dependencies=[Depends(outlook_local_action)])
    def onedrive_connect():
        return onedrive_call(onedrive.connect)

    @app.post("/api/backups/onedrive/disconnect", dependencies=[Depends(outlook_local_action)])
    def onedrive_disconnect():
        return onedrive_call(onedrive.disconnect)

    @app.post("/api/backups/onedrive/sync", dependencies=[Depends(outlook_local_action)])
    def onedrive_sync():
        result = onedrive.sync(manual=True)
        return {**result, "overview": onedrive.overview()}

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
