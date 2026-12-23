import base64
import hashlib
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from backend.backup import TABLES, backup_root, create_backup, documents_dir, list_backups, restore_backup, verify_backup
from backend.budget import Budget, BudgetExceeded
from backend.documents import Approve, Documents, Revise
from backend.inventory import Inventory, Review
from backend.main import create_app
from backend.migrations import CURRENT_VERSION, install_phase_three, install_phase_two
from backend.openai_drafting import OpenAIDrafting, Proposal, ProposedLine
from backend.profile import Edit, Review as ProfileReview, json_suggestions, markdown_suggestions
from backend.screening import JobInput
from backend.store import Store
from backend.word_template import analyze, check_export, load
from tests.word_fixtures import DUMMY_BULLET, INVENTORY_MD, PORTFOLIO, REPO, FakeRenderer, facts, template_bytes


POSTING = ("Build Python APIs and LangChain workflows for document automation. Requirements: Python, SQL and "
           "monitoring experience. Preferred: Kafka.")


def job_input(**changes):
    return JobInput.model_validate({
        "title": "Applied AI Engineer", "company": "Fixture Health", "url": None, "description": POSTING,
        "workplace": "remote", "texas": "allowed", "employment": "permanent",
        "salary_min": 12_500_000, "salary_max": 14_000_000} | changes)


def approve_everything(store, docs):
    for item in docs.profile.items():
        if item.value.include or item.kind in {"name", "contact", "summary", "skill"}:
            docs.profile.review(item.id, ProfileReview(status="approved", version=item.version))
    inventory = Inventory(store)
    for fact in inventory.list_facts():
        if fact.status == "pending":
            inventory.review(fact.source.id, False, Review(status="approved", version=fact.version))


def setup(tmp_path, renderer=None, approve=True, skills=("Python", "SQL", "LangChain")):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    Inventory(store).ingest(facts())
    docs = Documents(store, Budget(store), renderer=renderer if renderer is not None else FakeRenderer())
    data = template_bytes()
    info, _ = docs.import_template("synthetic-template.docx", data)
    docs.confirm_template(info.id)
    from backend.profile import NewItem, ItemValue
    for skill in skills:
        docs.profile.add(NewItem(kind="skill", value=ItemValue(text=skill)))
    job = store.add(job_input())
    if approve:
        approve_everything(store, docs)
    return store, docs, job, data, info


def test_template_analysis_finds_roles_and_rejects_tables():
    structure = analyze(template_bytes())
    roles = [slot.role for slot in structure.slots]
    assert structure.problems == []
    assert roles[:4] == ["name", "contact", "heading", "summary"]
    assert roles.count("position") == 1 and roles.count("engagement") == 2 and roles.count("project") == 1
    assert roles.count("bullet") == 7 and "skills" not in roles
    assert any("tables" in problem for problem in analyze(template_bytes(with_table=True)).problems)


def test_template_import_keeps_master_bytes_and_creates_only_pending_suggestions(tmp_path):
    store, docs, _, data, info = setup(tmp_path, approve=False)
    stored = documents_dir(store.path) / "templates" / f"{info.sha256}.docx"
    assert stored.read_bytes() == data and info.sha256 == hashlib.sha256(data).hexdigest()
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == len(facts())
    items = docs.profile.items()
    assert items and {item.status for item in items} == {"pending"}
    kinds = {item.kind for item in items}
    assert {"name", "contact", "summary", "position", "engagement", "project", "certification", "education"} <= kinds
    contact = next(item for item in items if item.kind == "contact")
    assert contact.value.segments[0].url == PORTFOLIO
    engagements = {item.value.client: item.value.sections for item in items if item.kind == "engagement"}
    assert engagements == {"Harbor Demo": ["Harbor Demo · synthetic integrations"],
                           "Cedar Data": ["Cedar Data · synthetic platform"]}
    # Template text never becomes inventory evidence, and reimport changes nothing.
    assert not any(DUMMY_BULLET in item.value.text for item in items)
    again, merged = docs.import_template("copy.docx", data)
    assert again.id == info.id and merged["added"] == 0 and len(docs.profile.items()) == len(items)


def test_profile_sources_merge_and_owner_edits_keep_confirmation(tmp_path):
    _, docs, _, _, _ = setup(tmp_path, approve=False)
    result = docs.profile.merge(markdown_suggestions(INVENTORY_MD))
    badge = {"@context": [], "type": ["VerifiableCredential"], "name": "Fictional Cloud Practitioner",
             "issuer": {"name": "Example Cloud"}, "validFrom": "2024-01-01", "validUntil": "2027-01-01"}
    docs.profile.merge(json_suggestions(badge))
    items = docs.profile.items()
    position = next(item for item in items if item.kind == "position" and item.value.employer == "Fixture Labs")
    assert {source["source"] for source in position.sources} == {"template", "markdown"}
    older = next(item for item in items if item.value.employer == "Old Lantern Co")
    assert older.value.include is False and older.status == "pending" and result["added"] >= 1
    cert = next(item for item in items if item.kind == "certification")
    assert {source["source"] for source in cert.sources} >= {"template", "markdown", "credential"}
    approved = docs.profile.review(cert.id, ProfileReview(status="approved", version=cert.version))
    edited = docs.profile.edit(cert.id, Edit(value=approved.value.model_copy(update={"text": "Edited line"}),
                                             version=approved.version))
    # The owner's own edit is their confirmation; a stale version is still refused.
    assert edited.status == "approved" and edited.version == approved.version + 1 and edited.value.text == "Edited line"
    with pytest.raises(ValueError):
        docs.profile.edit(cert.id, Edit(value=edited.value, version=approved.version))


def test_draft_uses_only_inventory_evidence_and_blocks_unapproved_claims(tmp_path):
    store, docs, job, _, _ = setup(tmp_path, approve=False)
    inventory = Inventory(store)
    inventory.review("H-4", False, Review(status="rejected", version=1))
    view = docs.create(job.id, "resume")
    texts = {fact.id: fact.text for fact in facts()}
    bullets = [line for group in view.content["groups"] for line in group["bullets"]]
    assert bullets and all(line["text"] == texts[line["fact_ids"][0]] for line in bullets)
    assert "H-4" not in {fact_id for line in bullets for fact_id in line["fact_ids"]}
    assert all("H-4" not in group["candidates"] for group in view.content["groups"])
    # Highest-relevance Harbor evidence comes first: Python, APIs, LangChain, SQL, monitoring.
    harbor = view.content["groups"][0]
    assert len(harbor["bullets"]) == 3 and harbor["bullets"][0]["fact_ids"] in (["H-1"], ["H-2"], ["H-3"], ["H-5"])
    assert any("not approved or trusted" in issue for issue in view.issues)
    assert any("résumé profile" in issue for issue in view.issues)
    with pytest.raises(ValueError, match="Resolve"):
        docs.approve(view.id, Approve(revision=view.revision, confirm_pages=True))


def test_approved_export_preserves_formatting_and_master(tmp_path):
    store, docs, job, data, info = setup(tmp_path)
    master_hash = hashlib.sha256(data).hexdigest()
    view = docs.create(job.id, "resume")
    view = docs.check(view.id)
    assert view.page_check["status"] in {"verified", "underflow"}
    renderer = docs.renderer
    if view.page_check["status"] == "underflow":
        renderer.usable = 330.0
        view = docs.check(view.id)
    assert view.page_check["status"] == "verified" and view.page_check["pages"] == 2, view.page_check
    assert view.issues == []
    approved = docs.approve(view.id, Approve(revision=view.revision))
    assert approved.exported and approved.approved_at
    path, _ = docs.export_file(view.id)
    output = load(path.read_bytes())
    original = load(data)
    texts = [paragraph.text for paragraph in output.paragraphs]
    assert DUMMY_BULLET not in " ".join(texts)
    # Unchanged approved lines are byte-identical to the template, including mixed runs and colors.
    for index in (0, 1, 3):
        assert output.paragraphs[index]._p.xml == original.paragraphs[index]._p.xml
    skills = output.paragraphs[4]
    assert skills.runs[0].bold and skills.runs[0].text.startswith("TECHNICAL SKILLS")
    assert skills._p.findall(".//" + qn("w:br")) and " · " in skills.text
    spacing = skills._p.pPr.find(qn("w:spacing"))
    assert (spacing.get(qn("w:before")), spacing.get(qn("w:after")), spacing.get(qn("w:line")),
            spacing.get(qn("w:lineRule"))) == ("240", "120", "280", "exact")
    assert skills.runs[0].font.name == "Times New Roman"
    bullets = [paragraph for paragraph in output.paragraphs if paragraph.style.name == "List Bullet"]
    assert len(bullets) >= 4
    assert any("Repository" == link.text and link.address == REPO for p in output.paragraphs for link in p.hyperlinks)
    headings = [paragraph.text for paragraph in output.paragraphs if paragraph.style.name == "Heading 1"]
    assert headings == ["SUMMARY", "PROFESSIONAL EXPERIENCE", "TECHNICAL PROJECTS", "CERTIFICATIONS", "EDUCATION"]
    project_index = texts.index(next(text for text in texts if text.startswith("Sample Pipeline Showcase")))
    assert output.paragraphs[project_index + 1].style.name == "List Bullet"
    assert hashlib.sha256((documents_dir(store.path) / "templates" / f"{info.sha256}.docx").read_bytes()).hexdigest() \
        == master_hash
    with store.connect() as db:
        linked = db.execute("SELECT COUNT(*) FROM document_facts").fetchone()[0]
    assert linked == len([line for group in approved.content["groups"] for line in group["bullets"]])
    # An approved export is immutable; approving again changes nothing.
    assert docs.approve(view.id, Approve(revision=approved.revision)).revision == approved.revision


def test_overflow_and_sparse_pages(tmp_path):
    store, docs, job, _, _ = setup(tmp_path, renderer=FakeRenderer(usable=120.0))
    view = docs.check(docs.create(job.id, "resume").id)
    assert view.page_check["status"] == "overflow" and view.page_check["pages"] > 2
    assert any("Removed" in note for note in view.page_check["notes"])
    assert all(len(group["bullets"]) >= 1 for group in view.content["groups"])
    with pytest.raises(ValueError, match="page"):
        docs.approve(view.id, Approve(revision=view.revision))

    sparse = Documents(store, Budget(store), renderer=FakeRenderer(usable=5000.0))
    other = store.add(job_input(title="Python Backend Engineer"))
    view = sparse.check(sparse.create(other.id, "resume").id)
    assert view.page_check["status"] == "underflow" and view.page_check["pages"] == 1
    assert any("Added" in note for note in view.page_check["notes"])
    assert any(group["candidates"] for group in view.content["groups"])  # Weak facts never pad a sparse résumé.
    assert not view.exported


def test_missing_renderer_requires_manual_page_confirmation(tmp_path):
    _, docs, job, _, _ = setup(tmp_path, renderer=FakeRenderer(available=False))
    view = docs.check(docs.create(job.id, "resume").id)
    assert view.page_check["status"] == "unverified" and view.page_check["pages"] is None
    with pytest.raises(ValueError, match="Confirm the page count"):
        docs.approve(view.id, Approve(revision=view.revision))
    approved = docs.approve(view.id, Approve(revision=view.revision, confirm_pages=True))
    assert approved.page_check["status"] == "confirmed by owner"


def test_fabricated_metrics_skills_and_fact_ids_are_blocked(tmp_path):
    _, docs, job, _, _ = setup(tmp_path)
    view = docs.check(docs.create(job.id, "resume").id)
    for change, expected in (
        (lambda line: line.update(text=line["text"] + " Saved 85% of costs."), "numbers"),
        (lambda line: line.update(text=line["text"] + " Deployed on Kubernetes."), "technologies"),
        (lambda line: line.update(fact_ids=["INVENTED-1"]), "unknown"),
        (lambda line: line.update(fact_ids=[]), "no inventory evidence"),
    ):
        content = json.loads(json.dumps(view.content))
        change(content["groups"][0]["bullets"][0])
        revised = docs.revise(view.id, Revise(revision=docs.get(view.id).revision, content=content))
        assert any(expected in issue for issue in revised.issues), revised.issues
        with pytest.raises(ValueError):
            docs.approve(view.id, Approve(revision=revised.revision, confirm_pages=True))
    # An accurate owner edit that keeps the evidence's numbers is accepted for review.
    content = json.loads(json.dumps(view.content))
    content["groups"][0]["bullets"][0].update(text="Synced 12 fictional warehouses through Python APIs.",
                                             fact_ids=["H-1"], origin="owner")
    revised = docs.revise(view.id, Revise(revision=docs.get(view.id).revision, content=content))
    assert not any("Bullet" in issue for issue in revised.issues)


def test_export_checks_catch_residual_and_hidden_content():
    data = template_bytes()
    document = load(data)
    allowed = {paragraph.text for paragraph in document.paragraphs}
    assert check_export(data, allowed, {PORTFOLIO: "Portfolio", REPO: "Repository"}) == []
    problems = check_export(data, allowed - {DUMMY_BULLET}, {PORTFOLIO: "Portfolio"})
    assert any("approved source" in problem for problem in problems)
    assert any("unapproved address" in problem for problem in problems)
    run = document.paragraphs[3].runs[0]._r
    run.get_or_add_rPr().append(run.makeelement(qn("w:vanish"), {}))
    import io
    buffer = io.BytesIO()
    document.save(buffer)
    assert any("hidden" in problem for problem in check_export(buffer.getvalue(), allowed, {PORTFOLIO: "Portfolio",
                                                                                               REPO: "Repository"}))


def test_cover_letter_uses_letterhead_and_cited_evidence(tmp_path):
    _, docs, job, _, _ = setup(tmp_path, renderer=FakeRenderer(usable=2000.0))
    view = docs.check(docs.create(job.id, "cover_letter").id)
    assert view.page_check["status"] == "verified" and view.page_check["target"] == 1
    approved = docs.approve(view.id, Approve(revision=view.revision))
    path, filename = docs.export_file(approved.id)
    texts = [paragraph.text for paragraph in load(path.read_bytes()).paragraphs]
    assert texts[0] == "TAYLOR SAMPLE" and texts[1].startswith("Portfolio")
    assert "Applied AI Engineer position at Fixture Health" in texts[4]
    assert texts[-1] == "Taylor Sample" and filename.endswith("Cover_Letter.docx")


class FakeClient:
    def __init__(self, proposal, usage=True):
        self.proposal, self.usage, self.calls = proposal, usage, []
        self.responses = SimpleNamespace(parse=self.parse)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        usage = SimpleNamespace(input_tokens=2000, output_tokens=500) if self.usage else None
        return SimpleNamespace(output_parsed=self.proposal(kwargs), usage=usage)


def test_openai_drafting_is_opt_in_validated_and_budgeted(tmp_path, monkeypatch):
    store, docs, job, _, _ = setup(tmp_path)
    view = docs.create(job.id, "resume")
    with pytest.raises(ValueError, match="off"):
        docs.draft_ai(view.id)

    monkeypatch.setenv("NOVA_ENABLE_OPENAI_DRAFTING", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    harbor = view.content["groups"][0]["bullets"]
    first = next(line for line in harbor if line["fact_ids"] == ["H-1"])
    second = next(line for line in harbor if line["fact_ids"] != ["H-1"])

    def proposal(_kwargs):
        return Proposal(lines=[
            ProposedLine(target=first["id"], text="Synced 12 fictional warehouses with Python APIs.",
                         fact_ids=first["fact_ids"], rationale="Concise"),
            ProposedLine(target=second["id"], text="Improved throughput by 300% with Kubernetes.",
                         fact_ids=second["fact_ids"], rationale="Invented"),
        ])

    client = FakeClient(proposal)
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: client)
    updated, warnings = docs.draft_ai(view.id)
    lines = {line["id"]: line for group in updated.content["groups"] for line in group["bullets"]}
    assert lines[first["id"]]["origin"] == "openai"
    assert lines[second["id"]]["text"] == second["text"] and lines[second["id"]]["origin"] == "inventory"
    assert any("Kept the local wording" in warning for warning in warnings)
    request = client.calls[0]
    assert request["store"] is False and "TAYLOR" not in request["input"] and "taylor@example.com" not in request["input"]
    assert PORTFOLIO not in request["input"]
    with store.connect() as db:
        rows = db.execute("SELECT feature, reserved_cents, actual_cents FROM usage").fetchall()
    assert [tuple(row) for row in rows] == [("document_drafting", rows[0][1], 1)] and rows[0][1] >= 1

    # No usage data: settle at the reservation. Exhausted budget: no provider call.
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: FakeClient(lambda _k: Proposal(lines=[]),
                                                                                        usage=False))
    docs.draft_ai(view.id)
    with store.connect() as db:
        reserved, actual = db.execute("SELECT reserved_cents, actual_cents FROM usage ORDER BY rowid DESC").fetchone()
    assert actual == reserved
    blocked = FakeClient(proposal)
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: blocked)
    monkeypatch.setattr("backend.budget.DAY_CAP", 0)
    with pytest.raises(BudgetExceeded):
        docs.draft_ai(view.id)
    assert blocked.calls == []


def test_backups_include_documents_and_restore_them(tmp_path):
    store, docs, job, _, info = setup(tmp_path, renderer=FakeRenderer(usable=330.0))
    view = docs.check(docs.create(job.id, "resume").id)
    docs.approve(view.id, Approve(revision=view.revision))
    path, _ = docs.export_file(view.id)
    backup = create_backup(store.path)
    folder = backup_root(store.path) / backup.name
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    listed = {entry["path"] for entry in manifest["files"]}
    assert f"documents/templates/{info.sha256}.docx" in listed
    assert f"documents/exports/{path.name}" in listed
    verify_backup(store.path, backup.name)

    # A tampered or missing linked document fails verification.
    exported = folder / "documents" / "exports" / path.name
    original = exported.read_bytes()
    exported.write_bytes(b"changed")
    with pytest.raises(Exception, match="checksum"):
        verify_backup(store.path, backup.name)
    exported.write_bytes(original)

    # Restore brings back documents removed after the backup and keeps the replaced set in a pre-restore backup.
    path.unlink()
    extra = documents_dir(store.path) / "exports" / "later.docx"
    extra.write_bytes(b"later")
    result = restore_backup(store.path, backup.name, approved=True)
    assert path.read_bytes() == original and not extra.exists()
    safety = backup_root(store.path) / result["previous_data"] / "documents" / "exports" / "later.docx"
    assert safety.read_bytes() == b"later"
    assert Documents(store, Budget(store)).export_file(view.id)[0] == path


def legacy_decision(db, job_id, action, note):
    """Record a decision the way the original schema stored it. Today's Store.decide also writes columns that
    later migrations add (such as archived_at), so it cannot seed a database that has not been upgraded yet."""
    db.execute("UPDATE jobs SET state = ? WHERE id = ?", ({"save": "saved", "dismiss": "dismissed"}[action], job_id))
    db.execute("INSERT INTO decisions (job_id, action, recorded_at, note) VALUES (?, ?, ?, ?)",
               (job_id, action, "2026-12-01T12:00:00+00:00", note))


def test_v2_database_upgrades_after_verified_backup(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = Store(path)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
        install_phase_two(db)
        legacy_decision(db, "sample-1", "save", "Kept")
    store.initialize()
    (copy,) = list_backups(path)
    assert copy.reason == "pre-migration-v2" and copy.schema_version == 2
    verify_backup(path, copy.name)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (CURRENT_VERSION,)
        assert db.execute("SELECT state FROM jobs WHERE id = 'sample-1'").fetchone() == ("saved",)
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert set(TABLES[CURRENT_VERSION]) <= tables


def test_v3_database_upgrades_to_discovery_schema_after_verified_backup(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = Store(path)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
        install_phase_two(db)
        install_phase_three(db)
        legacy_decision(db, "sample-1", "dismiss", "Not now")
    store.initialize()
    (copy,) = list_backups(path)
    assert copy.reason == "pre-migration-v3" and copy.schema_version == 3
    assert set(copy.record_counts) == set(TABLES[3])
    verify_backup(path, copy.name)
    after = create_backup(path, "manual")
    assert after.schema_version == CURRENT_VERSION and set(after.record_counts) == set(TABLES[CURRENT_VERSION])
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT state FROM jobs WHERE id = 'sample-1'").fetchone() == ("dismissed",)


def test_document_api_flow(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3", renderer=FakeRenderer(usable=330.0))) as client:
        assert client.get("/api/drafting").json()["enabled"] is False
        upload = {"filename": "template.docx", "content_base64": base64.b64encode(template_bytes()).decode()}
        created = client.post("/api/templates", json=upload)
        assert created.status_code == 201 and created.json()["profile"]["added"] > 0
        template_id = created.json()["template"]["id"]
        assert client.put(f"/api/templates/{template_id}/confirm").json()["confirmed"] is True
        assert client.post("/api/templates", json={**upload, "filename": "x.txt"}).status_code == 422
        assert client.post("/api/inventory/import", json={"schema_version": "2.1", "facts": [
            fact.model_dump(mode="json") for fact in facts()]}).status_code == 200
        imported = client.post("/api/profile/import", json={"filename": "inventory.md", "text": INVENTORY_MD})
        assert imported.json()["added"] >= 1
        sample = client.get("/api/dashboard").json()["jobs"][0]
        assert client.post(f"/api/jobs/{sample['id']}/documents", json={"kind": "resume"}).status_code == 409
        job = client.post("/api/jobs", json=job_input().model_dump(mode="json")).json()
        document = client.post(f"/api/jobs/{job['id']}/documents", json={"kind": "resume"}).json()
        assert document["issues"]
        for item in client.get("/api/profile").json()["items"]:
            if item["value"]["include"]:
                client.put(f"/api/profile/{item['id']}/review", json={"status": "approved", "version": item["version"]})
        for fact in client.get("/api/inventory").json():
            if not fact["synthetic"]:
                client.put(f"/api/inventory/personal/{fact['source']['id']}",
                           json={"status": "approved", "version": fact["version"]})
        checked = client.post(f"/api/documents/{document['id']}/check").json()
        assert checked["page_check"]["status"] == "verified", checked["page_check"]
        assert client.post(f"/api/documents/{document['id']}/draft").status_code == 409
        approved = client.post(f"/api/documents/{document['id']}/approve", json={"revision": checked["revision"]})
        assert approved.status_code == 200, approved.json()
        download = client.get(f"/api/documents/{document['id']}/download")
        assert download.status_code == 200 and download.content[:2] == b"PK"
        assert [item["id"] for item in client.get("/api/documents").json()] == [document["id"]]
