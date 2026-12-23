"""Templates, tailored document revisions, page checks and DOCX exports.

generate() is the one-click path: draft (OpenAI when the owner enabled it, otherwise local), fit to the page
target in Word, validate every claim against the inventory, run the ATS and export checks, and save the DOCX
against the job. Only a genuine problem (an unsupported claim, missing essentials, a failed export check) stops
the export, and it is reported as a clarification.

Files live in the database's private documents folder (backup.documents_dir). Template copies and exports
are written once with exclusive creation and never modified, so backups and the master stay consistent.
"""
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .backup import documents_dir
from .budget import CENTRAL, BudgetExceeded
from .inventory import TRUST_KEY, Fact, fact_row, inventory_trusted, usable, withheld
from .openai_drafting import OpenAIDrafting, drafting_status
from .positioning import brief, load_positioning
from .profile import INCLUDABLE, Profile, ProfileItem, template_suggestions, used
from .screening import Result
from .store import Store, Job, timestamp
from .tailoring import (Content, CoverContent, PageCheck, ResumeContent, ats_report, blocking_issues, checked_at,
                        draft_cover_letter, draft_resume, fit_resume, ranked_facts, render, render_cover, resume_plan,
                        consulting_clients, section_roles)
from .word_pages import Renderer, RendererUnavailable
from .word_template import LETTER_LAYOUTS, Block, TemplateStructure, analyze, check_export, visible_text


MAX_TEMPLATE_BYTES = 10_000_000


class TemplateInfo(BaseModel):
    id: str
    filename: str
    sha256: str
    bytes: int
    confirmed: bool
    imported_at: str
    structure: TemplateStructure


class DocumentView(BaseModel):
    id: str
    job_id: str
    kind: Literal["resume", "cover_letter"]
    template_id: str
    revision: int
    origin: str
    content: dict
    page_check: dict | None
    ats: dict | None
    approved_at: str | None
    exported: bool
    issues: list[str]
    facts: dict[str, dict]
    originals: dict[str, str]
    revisions: list[dict]
    status: Literal["ready", "needs_attention", "draft"] = "draft"
    download_revision: int | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    preview: list[dict] = Field(default_factory=list)
    job: dict = Field(default_factory=dict)


class SetupConfirm(BaseModel):
    template_id: str | None = None
    profile: bool = False
    inventory: bool = False


class DocumentSettings(BaseModel):
    openai: bool | None = None
    trust_inventory: bool | None = None


OPENAI_KEY = "openai_tailoring"
PROFILE_KEY = "profile_confirmed_at"
PAGE_ISSUE = "Run the page check before approving."


class Revise(BaseModel):
    revision: int = Field(ge=1)
    content: dict


class Approve(BaseModel):
    revision: int = Field(ge=1)
    confirm_pages: bool = False


def parse_content(raw: dict) -> Content:
    if raw.get("kind") == "cover_letter":
        return CoverContent.model_validate(raw)
    return ResumeContent.model_validate(raw)


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:40] or "job"


class Documents:
    def __init__(self, store: Store, budget, renderer: Renderer | None = None, drafter: OpenAIDrafting | None = None,
                 on_trust=None):
        self.store = store
        self.profile = Profile(store)
        self.renderer = renderer
        self.drafter = drafter or OpenAIDrafting(budget)
        self.on_trust = on_trust            # Refreshes match scores after the inventory's trust changes.

    # Settings and one-time setup -----------------------------------------------------------------
    @staticmethod
    def _setting(db, key: str) -> str | None:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    @staticmethod
    def _store_setting(db, key: str, value: str | None):
        if value is None:
            db.execute("DELETE FROM settings WHERE key = ?", (key,))
        else:
            db.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                       (key, value))

    def drafting_state(self, db=None) -> dict:
        if db is None:
            with self.store.connect() as db:
                return self.drafting_state(db)
        return drafting_status(self._setting(db, OPENAI_KEY) == "on")

    def setup(self) -> dict:
        """What the one-click flow needs, and the few things only the owner can resolve."""
        with self.store.connect() as db:
            templates = [self._template(row) for row in db.execute("SELECT * FROM templates ORDER BY imported_at DESC")]
            active = next((template for template in templates if template.confirmed), None)
            candidate = active or next((template for template in templates if not template.structure.problems), None)
            items = self.profile.items(db)
            trusted_at = inventory_trusted(db)
            facts = [fact_row(row, trusted_at is not None)
                     for row in db.execute("SELECT * FROM facts WHERE synthetic = 0 AND status != 'rejected'")]
            facts = [fact for fact in facts if not withheld(fact)]
            drafting = self.drafting_state(db)
            profile_confirmed_at = self._setting(db, PROFILE_KEY)
        live = [item for item in items if used(item)]
        pending = [item for item in live if item.status == "pending"]
        missing, conflicts = [], []
        for kind, label in (("name", "your name"), ("contact", "a contact line"), ("summary", "a professional summary")):
            if not any(item.kind == kind for item in live):
                missing.append(f"Add {label} to your résumé profile.")
        if not any(item.kind == "position" for item in live):
            missing.append("Add at least one position to your résumé profile.")
        if not facts:
            missing.append("Import your master inventory in Professional Experience.")
        for kind in ("name", "contact"):
            options = [item for item in live if item.kind == kind]
            if len(options) > 1:
                conflicts.append({"kind": kind, "options": [{"id": item.id, "text": item.value.text, "version": item.version,
                                                             "sources": sorted({source.get("source", "") for source in item.sources})}
                                                            for item in options]})
        alternates = [{"id": item.id, "kind": item.kind, "text": item.value.text,
                       "others": sorted({source["text"] for source in item.sources
                                         if source.get("text") and source["text"] != item.value.text})}
                      for item in live]
        alternates = [entry for entry in alternates if entry["others"]]
        usable_count = sum(usable(fact) for fact in facts)
        profile = {kind: [item.value.text for item in live if item.kind == kind]
                   for kind in ("name", "contact", "summary", "skill", "position", "engagement", "project",
                                "certification", "education")}
        steps = {
            "template": active is not None,
            "profile": not pending and not conflicts,
            "inventory": usable_count > 0,
        }
        return {
            "ready": all(steps.values()) and not missing,
            "steps": steps,
            "missing": missing,
            "conflicts": conflicts,
            "alternates": alternates,
            "template": candidate.model_dump() if candidate else None,
            "profile": profile,
            "profile_pending": len(pending),
            "profile_confirmed_at": profile_confirmed_at,
            "excluded": sum(1 for item in items if item.kind in INCLUDABLE and not item.value.include
                            and item.status != "rejected"),
            "inventory": {"facts": len(facts), "usable": usable_count, "trusted_at": trusted_at,
                          "sections": len({fact.source.project_id for fact in facts if fact.source.project_id})},
            "drafting": drafting,
            "word": bool(self.renderer and self.renderer.available()),
        }

    def confirm_setup(self, confirm: SetupConfirm) -> dict:
        if confirm.template_id:
            self.confirm_template(confirm.template_id)
        if confirm.profile:
            self.profile.confirm()
            with self.store.connect(write=True) as db:
                self._store_setting(db, PROFILE_KEY, timestamp())
        if confirm.inventory:
            self.update_settings(DocumentSettings(trust_inventory=True))
        return self.setup()

    def update_settings(self, change: DocumentSettings) -> dict:
        trust_changed = False
        with self.store.connect(write=True) as db:
            if change.openai is not None:
                self._store_setting(db, OPENAI_KEY, "on" if change.openai else None)
            if change.trust_inventory is not None:
                current = inventory_trusted(db)
                if change.trust_inventory and current is None:
                    self._store_setting(db, TRUST_KEY, timestamp())
                    trust_changed = True
                elif not change.trust_inventory and current is not None:
                    self._store_setting(db, TRUST_KEY, None)
                    trust_changed = True
        if trust_changed and self.on_trust:
            self.on_trust()
        return self.setup()

    @property
    def root(self) -> Path:
        return documents_dir(self.store.path)

    # Templates ------------------------------------------------------------------------------------
    def templates(self) -> list[TemplateInfo]:
        with self.store.connect() as db:
            return [self._template(row) for row in db.execute("SELECT * FROM templates ORDER BY imported_at DESC")]

    def _template(self, row) -> TemplateInfo:
        return TemplateInfo(id=row["id"], filename=row["filename"], sha256=row["sha256"], bytes=row["bytes"],
                            confirmed=bool(row["confirmed"]), imported_at=row["imported_at"],
                            structure=TemplateStructure.model_validate_json(row["structure"]))

    def import_template(self, filename: str, data: bytes) -> tuple[TemplateInfo, dict]:
        if not data or len(data) > MAX_TEMPLATE_BYTES:
            raise ValueError("Choose a Word .docx file under 10 MB.")
        try:
            structure = analyze(data)
        except Exception as error:
            raise ValueError("Nova could not read this file as a Word .docx document.") from error
        digest = hashlib.sha256(data).hexdigest()
        relative = f"templates/{digest}.docx"
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with open(target, "xb") as handle:      # Write-once private copy of the master's exact bytes.
                handle.write(data)
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError("The stored template copy does not match the original. Nothing was imported.")
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT * FROM templates WHERE sha256 = ?", (digest,)).fetchone()
            if row is None:
                db.execute("INSERT INTO templates VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                           (digest[:16], Path(filename).name[:200] or "template.docx", digest, relative, len(data),
                            structure.model_dump_json(), timestamp()))
                row = db.execute("SELECT * FROM templates WHERE sha256 = ?", (digest,)).fetchone()
        info = self._template(row)
        merged = self.profile.merge(template_suggestions(data, structure, info.id)) if not structure.problems else \
            {"added": 0, "updated": 0}
        return info, merged

    def confirm_template(self, template_id: str) -> TemplateInfo:
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT * FROM templates WHERE id = ?", (template_id,)).fetchone()
            if row is None:
                raise KeyError(template_id)
            if self._template(row).structure.problems:
                raise ValueError("Resolve the template problems before confirming it.")
            db.execute("UPDATE templates SET confirmed = 0")
            db.execute("UPDATE templates SET confirmed = 1 WHERE id = ?", (template_id,))
            return self._template(db.execute("SELECT * FROM templates WHERE id = ?", (template_id,)).fetchone())

    def _active_template(self, db) -> tuple[TemplateInfo, bytes]:
        row = db.execute("SELECT * FROM templates WHERE confirmed = 1").fetchone()
        if row is None:
            raise ValueError("Import your résumé template in Documents and confirm its structure first.")
        return self._template_bytes(row)

    def _template_bytes(self, row) -> tuple[TemplateInfo, bytes]:
        info = self._template(row)
        data = (self.root / row["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != info.sha256:
            raise ValueError("The stored template copy changed on disk. Import the master template again.")
        return info, data

    # Documents ------------------------------------------------------------------------------------
    def _facts(self, db) -> dict[str, Fact]:
        rows = db.execute("SELECT * FROM facts WHERE synthetic = 0 AND status != 'rejected' ORDER BY id")
        trusted = inventory_trusted(db) is not None
        facts = [fact_row(row, trusted) for row in rows]
        return {fact.source.id: fact for fact in facts if not getattr(fact.source, "withheld_from_matching", False)
                and fact.source.approval_state != "rejected" or fact.status == "approved"}

    def summaries(self, job_id: str | None = None) -> list[dict]:
        with self.store.connect() as db:
            rows = db.execute("""SELECT d.id, COALESCE(j.merged_into, d.job_id) AS job_id, d.kind, r.revision, r.approved_at, r.page_check,
                       r.file_path IS NOT NULL AS exported,
                       (SELECT MAX(revision) FROM document_revisions WHERE document_id = d.id
                        AND file_path IS NOT NULL) AS download_revision,
                       json_extract(j.snapshot, '$.title') AS title, json_extract(j.snapshot, '$.company') AS company
                FROM documents d JOIN document_revisions r ON r.document_id = d.id
                JOIN jobs j ON j.id = d.job_id
                WHERE r.revision = (SELECT MAX(revision) FROM document_revisions WHERE document_id = d.id)
                AND (? IS NULL OR COALESCE(j.merged_into, d.job_id) = ? OR d.job_id = ?)
                ORDER BY r.created_at DESC""", (job_id, job_id, job_id)).fetchall()
            return [{**dict(row), "page_check": json.loads(row["page_check"]) if row["page_check"] else None}
                    for row in rows]

    @staticmethod
    def _eligible(job: Job):
        if job.synthetic:
            raise ValueError("Tailored documents use your personal profile. Add the job to Nova first; "
                             "sample postings stay in demo mode.")
        if job.screening.status == Result.EXCLUDE and not job.restored:
            raise ValueError("This job has a confirmed exclusion. Restore it for review before tailoring.")

    def create(self, job_id: str, kind: str) -> DocumentView:
        with self.store.connect(write=True) as db:
            job = self.store.get(db, job_id)
            self._eligible(job)
            existing = db.execute("SELECT id FROM documents WHERE job_id = ? AND kind = ?", (job_id, kind)).fetchone()
            if existing:
                return self._view(db, existing["id"])
            template, _ = self._active_template(db)
            items = self.profile.items(db)
            facts = list(self._facts(db).values())
            positioning = load_positioning(db)
            if kind == "resume":
                if not any(item.kind == "name" for item in items) or not any(item.kind == "contact" for item in items):
                    raise ValueError("Add your name and contact line to the résumé profile first.")
                content = draft_resume(job, items, facts, template.structure, template.id, positioning)
            else:
                content = draft_cover_letter(job, items, facts, positioning)
            document_id = hashlib.sha256(f"{job_id}:{kind}:{timestamp()}".encode()).hexdigest()[:16]
            db.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?)", (document_id, job_id, kind, template.id, timestamp()))
            self._insert_revision(db, document_id, 1, content, "local")
            return self._view(db, document_id)

    def _insert_revision(self, db, document_id, revision, content: Content, origin, page_check: PageCheck | None = None):
        db.execute("""INSERT INTO document_revisions (document_id, revision, content, origin, page_check, created_at)
            VALUES (?, ?, ?, ?, ?, ?)""", (document_id, revision, content.model_dump_json(), origin,
                                           page_check.model_dump_json() if page_check else None, timestamp()))

    def _latest(self, db, document_id):
        row = db.execute("""SELECT * FROM document_revisions WHERE document_id = ?
            ORDER BY revision DESC LIMIT 1""", (document_id,)).fetchone()
        if row is None:
            raise KeyError(document_id)
        return row

    def _document(self, db, document_id):
        row = db.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        if row is None:
            raise KeyError(document_id)
        return row

    # One-click generation -------------------------------------------------------------------------
    def generate(self, job_id: str, kind: str) -> DocumentView:
        """Draft, tailor, fit, validate and export in one step, saved against the job."""
        state = self.setup()
        if not state["ready"]:
            raise ValueError("Finish the one-time résumé setup first. " + " ".join(state["missing"]))
        with self.store.connect(write=True) as db:
            job = self.store.get(db, job_id)
            self._eligible(job)
            template, _ = self._active_template(db)
            items = self.profile.items(db)
            facts = {fact_id: fact for fact_id, fact in self._facts(db).items() if usable(fact)}
            positioning = load_positioning(db)
            if kind == "resume":
                content = draft_resume(job, items, list(facts.values()), template.structure, template.id, positioning)
            else:
                content = draft_cover_letter(job, items, list(facts.values()), positioning)
            existing = db.execute("SELECT id FROM documents WHERE job_id = ? AND kind = ?", (job_id, kind)).fetchone()
            if existing:
                document_id = existing["id"]
                db.execute("UPDATE documents SET template_id = ? WHERE id = ?", (template.id, document_id))
            else:
                document_id = hashlib.sha256(f"{job_id}:{kind}:{timestamp()}".encode()).hexdigest()[:16]
                db.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?)",
                           (document_id, job_id, kind, template.id, timestamp()))
            skills = [item.value.text for item in items if item.kind == "skill" and item.status == "approved"]
            drafting = self.drafting_state(db)
        origin, notes = "local", []
        if drafting["enabled"]:
            try:
                guidance = brief(positioning.focus(job))
                if isinstance(content, ResumeContent):
                    content, notes = self.drafter.tailor(content, job, facts, skills, consulting_clients(items), guidance)
                else:
                    roles = section_roles(items)
                    ranked = [fact.source.id for fact in ranked_facts(job, list(facts.values()), positioning, roles)]
                    content, notes = self.drafter.write_letter(job, facts, ranked, roles, skills, content, guidance)
                origin = "openai" if any(line.origin == "openai" for line in (
                    [content.summary, *(line for group in content.groups for line in group.bullets)]
                    if isinstance(content, ResumeContent) else content.paragraphs)) else "local"
            except (ValueError, BudgetExceeded) as error:
                notes = [f"OpenAI tailoring was skipped: {error} Nova used local drafting instead."]
        content.notes = notes
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT MAX(revision) AS latest FROM document_revisions WHERE document_id = ?",
                             (document_id,)).fetchone()
            self._insert_revision(db, document_id, (row["latest"] or 0) + 1, content, origin)
        return self.finalize(document_id)

    def regenerate(self, document_id: str) -> DocumentView:
        with self.store.connect() as db:
            document = self._document(db, document_id)
        return self.generate(document["job_id"], document["kind"])

    def edit(self, document_id: str, change: Revise) -> DocumentView:
        """Save the owner's changes and finish them automatically (page fit, checks, export)."""
        before = self.get(document_id).revision
        view = self.revise(document_id, change)
        return self.finalize(document_id) if view.revision != before else view

    def finish(self, document_id: str) -> DocumentView:
        """Complete a saved document that has no Word file yet, such as a draft from the earlier step-by-step flow."""
        view = self.get(document_id)
        return view if view.exported else self.finalize(document_id)

    def finalize(self, document_id: str) -> DocumentView:
        """Background checks after any draft or edit. Exports unless a genuine problem needs the owner."""
        view = self.check(document_id, in_place=True)
        blockers = [issue for issue in view.issues if not self._page_issue(issue)]
        resume_layout_failed = (view.kind == "resume" and view.page_check is not None
                                and view.page_check["status"] in {"underflow", "overflow", "layout"})
        if blockers or resume_layout_failed or view.exported:
            return view
        try:
            return self._write_export(document_id, view.revision, confirm_pages=False, remeasure=False)
        except Exception as error:   # Record the actual reason so the owner sees it until it is resolved.
            reason = str(error) if isinstance(error, ValueError) else \
                f"Nova could not build the Word file ({type(error).__name__}: {error})."
            with self.store.connect(write=True) as db:
                current = self._latest(db, document_id)
                if current["revision"] == view.revision and not current["file_path"]:
                    check = json.loads(current["page_check"]) if current["page_check"] else {}
                    db.execute("UPDATE document_revisions SET page_check = ? WHERE id = ?",
                               (json.dumps({**check, "export_error": reason}), current["id"]))
                return self._view(db, document_id)

    @staticmethod
    def _page_issue(issue: str) -> bool:
        return issue == PAGE_ISSUE or issue.startswith("The page check found")

    def get(self, document_id: str) -> DocumentView:
        with self.store.connect() as db:
            return self._view(db, document_id)

    def _view(self, db, document_id) -> DocumentView:
        document = self._document(db, document_id)
        revision = self._latest(db, document_id)
        content = parse_content(json.loads(revision["content"]))
        items = {item.id: item for item in self.profile.items(db)}
        facts = self._facts(db)
        job = self.store.get(db, document["job_id"])
        template_row = db.execute("SELECT * FROM templates WHERE id = ?", (document["template_id"],)).fetchone()
        structure = self._template(template_row).structure
        issues = blocking_issues(content, items, facts, job)
        page_check = json.loads(revision["page_check"]) if revision["page_check"] else None
        if page_check is None:
            issues.append(PAGE_ISSUE)
        elif page_check.get("export_error") and not revision["file_path"]:
            issues.append(f"The Word file was not saved: {page_check['export_error']} Choose Try again, or Edit or "
                          f"Regenerate if the reason points to the content.")
        elif page_check["status"] in {"overflow", "underflow"}:
            pages = page_check["pages"]
            issues.append((f"The page check found {pages} page{'s' if pages != 1 else ''}. Adjust the content and check again."
                           if pages is not None else "Word could not verify the layout correction. Run the page check again."))
        elif page_check["status"] == "layout":
            issues.append("The résumé needs a verified page-break correction before exporting.")
        used = set()
        if isinstance(content, ResumeContent):
            used |= set(content.summary.fact_ids)
            used |= {content.skill_evidence[skill] for skill in content.skills if skill in content.skill_evidence}
            for group in content.groups:
                used |= {fact_id for line in group.bullets for fact_id in line.fact_ids}
                used |= set(group.candidates)
        else:
            used |= {fact_id for line in content.paragraphs for fact_id in line.fact_ids}
        fact_view = {fact_id: {"text": facts[fact_id].source.text, "status": facts[fact_id].status,
                               "version": facts[fact_id].version, "section": facts[fact_id].source.project_id or "",
                               "trusted": facts[fact_id].trusted,
                               "evidence": facts[fact_id].source.source_evidence[:1500]}
                     for fact_id in sorted(used) if fact_id in facts}
        originals = {}
        for item in items.values():
            for source in item.sources:
                if source.get("source") == "template" and source.get("template") == document["template_id"]:
                    originals[item.id] = source.get("text", "")
        summary_slot = next((slot for slot in structure.slots if slot.role == "summary"), None)
        skills_slot = next((slot for slot in structure.slots if slot.role == "skills"), None)
        originals["summary"] = summary_slot.text if summary_slot else ""
        originals["skills"] = skills_slot.text if skills_slot else ""
        history = [{"revision": row["revision"], "origin": row["origin"], "created_at": row["created_at"],
                    "approved_at": row["approved_at"], "exported": bool(row["file_path"])}
                   for row in db.execute("SELECT * FROM document_revisions WHERE document_id = ? ORDER BY revision DESC",
                                         (document_id,))]
        download = next((entry["revision"] for entry in history if entry["exported"]), None)
        exported = bool(revision["file_path"])
        status = "ready" if exported else (
            "needs_attention" if download or any(not self._page_issue(issue) for issue in issues) else "draft")
        labels = {item_id: items[item_id].value.text for item_id in (content.items if isinstance(content, ResumeContent)
                                                                      else []) if item_id in items}
        if isinstance(content, ResumeContent):
            labels.update({group.item_id: group.portfolio_section for group in content.groups if group.portfolio_section})
        return DocumentView(id=document_id, job_id=document["job_id"], kind=document["kind"],
                            template_id=document["template_id"], revision=revision["revision"], origin=revision["origin"],
                            content=content.model_dump(), page_check=page_check,
                            ats=json.loads(revision["ats"]) if revision["ats"] else None,
                            approved_at=revision["approved_at"], exported=exported, issues=issues,
                            facts=fact_view, originals=originals, revisions=history, status=status,
                            download_revision=download, labels=labels,
                            preview=self._preview(content, items, structure, document["template_id"]),
                            job={"title": job.title, "company": job.company})

    @staticmethod
    def _preview(content: Content, items: dict[str, ProfileItem], structure: TemplateStructure,
                 template_id: str) -> list[dict]:
        """The document's visible text in order, for a quick on-screen preview of what the DOCX contains."""
        try:
            if isinstance(content, CoverContent):
                chosen = {item.kind: item for item in sorted(items.values(), key=lambda entry: entry.sort)
                          if item.kind in {"name", "contact"} and item.status != "rejected"}
                lines = [{"role": "name", "text": chosen["name"].value.text},
                         {"role": "contact", "text": chosen["contact"].value.text},
                         {"role": "body", "text": content.greeting}]
                lines += [{"role": "body", "text": line.text, "id": line.id} for line in content.paragraphs]
                name = chosen["name"].value.text
                return lines + [{"role": "closing", "text": content.closing},
                                {"role": "signature", "text": name.title() if name.isupper() else name}]
            plan, _, _ = resume_plan(content, items, structure, template_id)
        except (KeyError, StopIteration, IndexError):
            return []
        headings = {slot.section: slot.text for slot in structure.slots if slot.role == "heading"}
        lines = [{"role": "name", "text": visible_text(plan.name)}, {"role": "contact", "text": visible_text(plan.contact)}]
        if headings.get("summary"):
            lines.append({"role": "heading", "text": headings["summary"]})
        lines.append({"role": "summary", "text": visible_text(plan.summary)})
        if plan.skills:
            lines += [{"role": "heading", "text": "TECHNICAL SKILLS"}, {"role": "skills", "text": " · ".join(plan.skills)}]
        # Each bullet carries its line id, so the editor can show reordered or edited bullets before saving.
        ids: dict[str, list[str]] = {}
        for group in content.groups:
            for line in group.bullets:
                ids.setdefault(visible_text(Block(role="bullet", text=line.text, lead_in=line.lead_in)), []).append(line.id)
        for section, blocks in plan.sections.items():
            if blocks:
                lines.append({"role": "heading", "text": headings.get(section, section.upper())})
                for block in blocks:
                    entry = {"role": block.role, "text": visible_text(block)}
                    if block.role == "bullet" and ids.get(entry["text"]):
                        entry["id"] = ids[entry["text"]].pop(0)
                    lines.append(entry)
        return lines

    def revise(self, document_id: str, change: Revise, origin="owner") -> DocumentView:
        with self.store.connect(write=True) as db:
            self._document(db, document_id)
            latest = self._latest(db, document_id)
            if latest["revision"] != change.revision:
                raise ValueError("This document changed. Reload it before saving.")
            try:
                content = parse_content(change.content)
            except ValidationError as error:
                raise ValueError("The document content is incomplete or invalid.") from error
            if content.model_dump() == parse_content(json.loads(latest["content"])).model_dump():
                return self._view(db, document_id)
            self._insert_revision(db, document_id, latest["revision"] + 1, content, origin)
            return self._view(db, document_id)

    def draft_ai(self, document_id: str) -> tuple[DocumentView, list[str]]:
        with self.store.connect() as db:
            document = self._document(db, document_id)
            latest = self._latest(db, document_id)
            content = parse_content(json.loads(latest["content"]))
            job = self.store.get(db, document["job_id"])
            facts = self._facts(db)
            skills = [item.value.text for item in self.profile.items(db) if item.kind == "skill" and item.status == "approved"]
            drafting = self.drafting_state(db)
        if not drafting["enabled"]:
            raise ValueError(drafting["reason"])
        updated, warnings = self.drafter.draft(content, job, facts, skills)
        view = self.revise(document_id, Revise(revision=latest["revision"], content=updated.model_dump()), origin="openai")
        return view, warnings

    def _render(self, db, document, content: Content) -> tuple[bytes, set[str], dict[str, str], TemplateInfo]:
        row = db.execute("SELECT * FROM templates WHERE id = ?", (document["template_id"],)).fetchone()
        template, data = self._template_bytes(row)
        items = {item.id: item for item in self.profile.items(db)}
        if isinstance(content, ResumeContent):
            output, _, allowed, links = render(content, items, template.structure, template.id, data)
        else:
            today = datetime.now(UTC).astimezone(CENTRAL).strftime("%B %d, %Y").replace(" 0", " ")
            output, allowed, links = render_cover(content, items, template.structure, template.id, data, today)
        return output, allowed, links, template

    def check(self, document_id: str, in_place: bool = False) -> DocumentView:
        """Fit to two pages with Word where available, record the page check and ATS report.

        in_place (the automatic path) updates the just-created, unexported revision instead of adding a "fit" one.
        """
        with self.store.connect() as db:
            document = self._document(db, document_id)
            latest = self._latest(db, document_id)
            content = parse_content(json.loads(latest["content"]))
            items = {item.id: item for item in self.profile.items(db)}
            facts = self._facts(db)
            job = self.store.get(db, document["job_id"])
            row = db.execute("SELECT * FROM templates WHERE id = ?", (document["template_id"],)).fetchone()
            template, data = self._template_bytes(row)
        if isinstance(content, ResumeContent):
            fitted, page_check = fit_resume(content, items, facts, job, template.structure, template.id, data, self.renderer)
        else:
            fitted, page_check = self._fit_letter(document_id, content)
        ats = ats_report(fitted, job, facts, items, template.structure)
        with self.store.connect(write=True) as db:
            current = self._latest(db, document_id)
            if current["revision"] != latest["revision"]:
                raise ValueError("This document changed during the check. Check it again.")
            if fitted.model_dump() != content.model_dump():
                if in_place and not current["file_path"]:
                    db.execute("UPDATE document_revisions SET content = ? WHERE id = ?",
                               (fitted.model_dump_json(), current["id"]))
                else:
                    self._insert_revision(db, document_id, latest["revision"] + 1, fitted, "fit", page_check)
                current = self._latest(db, document_id)
            db.execute("UPDATE document_revisions SET page_check = ?, ats = ? WHERE id = ?",
                       (page_check.model_dump_json(), json.dumps(ats), current["id"]))
            return self._view(db, document_id)

    LETTER_FILL = (0.95, 0.985)    # Target share of the usable height: text ends 0.75–1 inch above the page bottom.

    def _fit_letter(self, document_id: str, content: CoverContent) -> tuple[CoverContent, PageCheck]:
        """Choose the layout step that keeps the letter on one page and ends 0.75–1 inch above its bottom.

        Starts from the content's step and moves one step at a time, measuring each in Word. A step that lands just
        past the range wins only if it is closer to it. A short letter stops at the last step and keeps its natural
        whitespace. Without Word the letter keeps its default step.
        """
        content = content.model_copy(update={"layout": min(content.layout, len(LETTER_LAYOUTS) - 1)})
        best, best_check = content, self._measure_letter(document_id, content)
        if best_check.status == "unverified":
            return best, best_check
        tried = {content.layout: best_check}
        step = -1 if best_check.status == "overflow" else 1 if (best_check.fill or 1) < self.LETTER_FILL[0] else 0
        layout = content.layout
        while step:
            layout += step
            if not 0 <= layout < len(LETTER_LAYOUTS) or layout in tried:
                break
            candidate = content.model_copy(update={"layout": layout})
            check = tried[layout] = self._measure_letter(document_id, candidate)
            if step < 0:
                best, best_check = candidate, check
                if check.status != "overflow":
                    break
            elif check.status == "overflow":
                break
            elif (check.fill or 0) > self.LETTER_FILL[1]:
                if check.fill - self.LETTER_FILL[1] < self.LETTER_FILL[0] - (best_check.fill or 0):
                    best, best_check = candidate, check
                break
            else:
                best, best_check = candidate, check
                if (check.fill or 0) >= self.LETTER_FILL[0]:
                    break
        return best, best_check

    def _measure_letter(self, document_id: str, content: CoverContent) -> PageCheck:
        if self.renderer is None or not self.renderer.available():
            return PageCheck(status="unverified", target=1, checked_at=checked_at(), notes=[
                "Microsoft Word is unavailable, so Nova could not verify the page count. Open the downloaded file "
                "in Word to confirm the letter fits on one page."])
        with self.store.connect() as db:
            output, _, _, _ = self._render(db, self._document(db, document_id), content)
        try:
            measured = self.renderer.measure(output)
        except RendererUnavailable as error:
            return PageCheck(status="unverified", target=1, checked_at=checked_at(), notes=[str(error)])
        status = "verified" if measured.pages == 1 else "overflow"
        notes = [] if status == "verified" else ["Shorten the letter until it fits on one page."]
        return PageCheck(status=status, pages=measured.pages, target=1, renderer=self.renderer.name,
                         checked_at=checked_at(), notes=notes, fill=measured.fill)

    def approve(self, document_id: str, approval: Approve) -> DocumentView:
        with self.store.connect() as db:
            document = self._document(db, document_id)
            latest = self._latest(db, document_id)
            if latest["revision"] != approval.revision:
                raise ValueError("This document changed. Review the latest revision before approving.")
            if latest["file_path"]:
                return self._view(db, document_id)
            view = self._view(db, document_id)
            page_check = view.page_check
            issues = [issue for issue in view.issues if issue != "Run the page check before approving."
                      or not approval.confirm_pages]
            if page_check and page_check["status"] == "unverified" and not approval.confirm_pages:
                issues.append("Word could not verify the page count. Confirm the page count yourself to approve.")
            if issues:
                raise ValueError("Resolve these items before approving: " + " ".join(issues[:6]))
        return self._write_export(document_id, approval.revision, approval.confirm_pages, remeasure=True)

    def _write_export(self, document_id: str, revision: int, confirm_pages: bool, remeasure: bool) -> DocumentView:
        with self.store.connect() as db:
            document = self._document(db, document_id)
            latest = self._latest(db, document_id)
            if latest["revision"] != revision:
                raise ValueError("This document changed. Review the latest revision.")
            content = parse_content(json.loads(latest["content"]))
            output, allowed, links, template = self._render(db, document, content)
            facts = self._facts(db)
            job = self.store.get(db, document["job_id"])
        problems = check_export(output, allowed, links)
        if problems:
            raise ValueError("The export did not pass its checks: " + " ".join(problems[:5]))
        target = 2 if isinstance(content, ResumeContent) else 1
        if remeasure and self.renderer is not None and self.renderer.available():
            try:
                measured = self.renderer.measure(output)
            except RendererUnavailable:
                measured = None
            if measured is not None and measured.pages != target:
                raise ValueError(f"Word now counts {measured.pages} pages. Run the page check again.")
            if measured is None and not confirm_pages:
                raise ValueError("Word could not verify the page count. Confirm the page count yourself to approve.")
        name = f"exports/{slug(job.company)}-{slug(job.title)}-{document['kind'].replace('_', '-')}-" \
               f"{document_id[:8]}-r{latest['revision']}.docx"
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as handle:           # An approved export is never overwritten.
            handle.write(output)
        digest = hashlib.sha256(output).hexdigest()
        used = set()
        if isinstance(content, ResumeContent):
            used = {fact_id for group in content.groups for line in group.bullets for fact_id in line.fact_ids} \
                | set(content.summary.fact_ids)
            used |= {content.skill_evidence[skill] for skill in content.skills if skill in content.skill_evidence}
        else:
            used = {fact_id for line in content.paragraphs for fact_id in line.fact_ids}
        with self.store.connect(write=True) as db:
            current = self._latest(db, document_id)
            if current["revision"] != latest["revision"] or current["file_path"]:
                path.unlink(missing_ok=True)
                raise ValueError("This document changed while exporting. Review it again.")
            page_check = json.loads(current["page_check"]) if current["page_check"] else {}
            if confirm_pages and page_check.get("status") != "verified":
                page_check = {**page_check, "status": "confirmed by owner", "checked_at": checked_at()}
            db.execute("""UPDATE document_revisions SET approved_at = ?, file_path = ?, sha256 = ?, page_check = ?
                WHERE id = ?""", (timestamp(), name, digest, json.dumps(page_check), current["id"]))
            for fact_id in sorted(used):
                if fact_id in facts:
                    db.execute("INSERT INTO document_facts VALUES (?, ?, ?)", (current["id"], fact_id, facts[fact_id].version))
            return self._view(db, document_id)

    def export_file(self, document_id: str) -> tuple[Path, str]:
        with self.store.connect() as db:
            document = self._document(db, document_id)
            row = db.execute("""SELECT * FROM document_revisions WHERE document_id = ? AND file_path IS NOT NULL
                ORDER BY revision DESC LIMIT 1""", (document_id,)).fetchone()
            if row is None:
                raise KeyError(document_id)
            job = self.store.get(db, document["job_id"])
        path = self.root / row["file_path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("The exported file changed on disk since approval.")
        label = "Resume" if document["kind"] == "resume" else "Cover_Letter"
        return path, f"{slug(job.company)}-{label}.docx"

    def drafting(self) -> dict:
        return self.drafting_state()
