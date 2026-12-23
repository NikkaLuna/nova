"""One-click résumé and cover letter generation: one-time setup, trusted inventory, automatic checks and export."""
import base64
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend.budget import Budget
from backend.documents import DocumentSettings, Documents, Revise, SetupConfirm
from backend.evaluation import Matching
from backend.inventory import Inventory, Review, matching_facts
from backend.main import create_app
from backend.openai_drafting import OpenAIDrafting, Proposal, ProposedLine
from backend.profile import ItemValue, NewItem
from backend.store import Store
from tests.test_documents import FakeClient, job_input
from tests.word_fixtures import INVENTORY_MD, PORTFOLIO, FakeRenderer, facts, template_bytes


def fresh(tmp_path, renderer=None):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    Inventory(store).ingest(facts())
    docs = Documents(store, Budget(store), renderer=renderer if renderer is not None else FakeRenderer(usable=330.0))
    info, _ = docs.import_template("synthetic-template.docx", template_bytes())
    for skill in ("Python", "SQL", "LangChain"):
        docs.profile.add(NewItem(kind="skill", value=ItemValue(text=skill)))
    job = store.add(job_input())
    return store, docs, job, info


def ready(tmp_path, renderer=None):
    store, docs, job, info = fresh(tmp_path, renderer)
    docs.confirm_setup(SetupConfirm(template_id=info.id, profile=True, inventory=True))
    return store, docs, job, info


def test_one_time_setup_replaces_individual_approvals(tmp_path):
    store, docs, job, info = fresh(tmp_path)
    state = docs.setup()
    assert state["ready"] is False
    assert state["steps"] == {"template": False, "profile": False, "inventory": False}
    assert state["template"]["id"] == info.id and state["inventory"] == {
        "facts": 10, "usable": 0, "trusted_at": None, "sections": 3}
    with pytest.raises(ValueError, match="one-time"):
        docs.generate(job.id, "resume")

    state = docs.confirm_setup(SetupConfirm(template_id=info.id, profile=True, inventory=True))
    assert state["ready"] is True and state["inventory"]["usable"] == 10 and state["profile_pending"] == 0
    # Trust does not rewrite individual review states; rejected and withheld facts never become usable.
    inventory = Inventory(store)
    assert {fact.status for fact in inventory.list_facts()} == {"pending"}
    assert all(fact.trusted for fact in inventory.list_facts())
    inventory.review("H-4", False, Review(status="rejected", version=1))
    assert docs.setup()["inventory"]["usable"] == 9
    # Differing wording from another source is shown, not asked about; a newly found item asks once.
    docs.profile.add(NewItem(kind="contact", value=ItemValue(text="Second contact line")))
    state = docs.setup()
    assert state["ready"] is True and any("Second contact line" in entry["others"] for entry in state["alternates"])
    docs.profile.add(NewItem(kind="position", value=ItemValue(text="Lead Engineer | New Fixture Co", employer="New Fixture Co",
                                                              title="Lead Engineer")))
    state = docs.setup()
    assert state["ready"] is False and state["profile_pending"] == 1 and state["steps"]["profile"] is False
    assert docs.confirm_setup(SetupConfirm(profile=True))["ready"] is True


def test_generate_produces_a_finished_verified_resume_without_approvals(tmp_path):
    store, docs, job, _ = ready(tmp_path)
    view = docs.generate(job.id, "resume")
    assert view.status == "ready" and view.exported and view.issues == []
    assert view.page_check["status"] == "verified" and view.page_check["pages"] == 2
    assert view.ats["covered"] and view.download_revision == view.revision
    texts = {fact.id: fact.text for fact in facts()}
    bullets = [line for group in view.content["groups"] for line in group["bullets"]]
    assert bullets and all(line["text"] == texts[line["fact_ids"][0]] for line in bullets)
    assert view.preview[0] == {"role": "name", "text": "TAYLOR SAMPLE"}
    assert any(entry["role"] == "bullet" and entry["text"] == bullets[0]["text"] for entry in view.preview)
    assert view.job == {"title": "Applied AI Engineer", "company": "Fixture Health"}
    # Saved against the job, with evidence traceability recorded internally.
    assert [entry["id"] for entry in docs.summaries(job.id)] == [view.id]
    with closing(sqlite3.connect(store.path)) as db:
        cited = {row[0] for row in db.execute("SELECT fact_id FROM document_facts")}
    assert cited == {fact_id for line in bullets for fact_id in line["fact_ids"]}
    path, filename = docs.export_file(view.id)
    assert path.read_bytes()[:2] == b"PK" and filename == "fixture-health-Resume.docx"


def test_edit_and_regenerate_finish_automatically_and_unsupported_claims_ask_first(tmp_path):
    _, docs, job, _ = ready(tmp_path)
    view = docs.generate(job.id, "resume")
    content = view.content
    line = next(line for line in content["groups"][0]["bullets"] if line["fact_ids"] == ["H-1"])
    line["text"], line["origin"] = "Built Python APIs syncing 99 fictional warehouses.", "owner"
    attention = docs.edit(view.id, Revise(revision=view.revision, content=content))
    assert attention.status == "needs_attention" and not attention.exported
    assert any("numbers not in its evidence (99)" in issue for issue in attention.issues)
    assert attention.download_revision == view.revision          # The last finished version stays downloadable.

    content = attention.content
    line = next(line for line in content["groups"][0]["bullets"] if line["fact_ids"] == ["H-1"])
    line["text"] = "Built Python APIs that kept 12 fictional warehouses in sync."
    fixed = docs.edit(attention.id, Revise(revision=attention.revision, content=content))
    assert fixed.status == "ready" and fixed.exported and fixed.download_revision == fixed.revision
    assert any(line["origin"] == "owner" for group in fixed.content["groups"] for line in group["bullets"])

    again = docs.regenerate(fixed.id)
    assert again.status == "ready" and again.revision > fixed.revision and again.id == view.id


def test_cover_letter_and_missing_word_still_finish(tmp_path):
    _, docs, job, _ = ready(tmp_path, renderer=FakeRenderer(available=False))
    letter = docs.generate(job.id, "cover_letter")
    assert letter.status == "ready" and letter.exported
    assert letter.page_check["status"] == "unverified" and "Word" in letter.page_check["notes"][0]
    assert letter.preview[0]["role"] == "name" and any("Fixture Health" in entry["text"] for entry in letter.preview)
    resume = docs.generate(job.id, "resume")
    assert resume.status == "ready" and resume.page_check["status"] == "unverified"


def test_trusting_the_inventory_refreshes_match_evidence_only_when_turned_on(tmp_path):
    store, docs, job, _ = fresh(tmp_path)
    matching = Matching(store)
    with store.connect() as db:
        before = matching.fingerprint(job, matching_facts(db, False))
        assert not any(fact.trusted for fact in matching_facts(db, False))
    refreshed = []
    docs.on_trust = lambda: refreshed.append(True)
    docs.update_settings(DocumentSettings(trust_inventory=True))
    with store.connect() as db:
        trusted = matching_facts(db, False)
        assert all(fact.trusted for fact in trusted) and matching.fingerprint(job, trusted) != before
    docs.update_settings(DocumentSettings(trust_inventory=True))     # Unchanged: no second refresh.
    docs.update_settings(DocumentSettings(trust_inventory=False))
    with store.connect() as db:
        assert matching.fingerprint(job, matching_facts(db, False)) == before
    assert refreshed == [True, True]


def tailor_reply(kwargs):
    import json
    payload = json.loads(kwargs["input"])
    first = payload["groups"][0]
    pool = [fact["id"] for fact in first["pool"]]
    return Proposal(lines=[
        ProposedLine(target="summary", text="Engineer building Python APIs and LangChain workflows.", fact_ids=["H-1"],
                     rationale="Posting focus"),
        ProposedLine(target=first["group"], text="Built Python APIs keeping 12 fictional warehouses in sync.",
                     fact_ids=["H-1"], rationale="Python APIs"),
        ProposedLine(target=first["group"], text="Boosted revenue 300% with Kubernetes.", fact_ids=[pool[1]],
                     rationale="Invented"),
        ProposedLine(target=first["group"], text="Used Cedar facts.", fact_ids=["C-1"], rationale="Wrong group"),
    ])


def test_openai_tailoring_is_a_setting_validates_every_line_and_falls_back(tmp_path, monkeypatch):
    store, docs, job, _ = ready(tmp_path)
    monkeypatch.delenv("NOVA_ENABLE_OPENAI_DRAFTING", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    assert docs.setup()["drafting"]["enabled"] is False                # Off until the owner turns it on.
    client = FakeClient(tailor_reply)
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: client)
    state = docs.update_settings(DocumentSettings(openai=True))
    assert state["drafting"]["enabled"] is True

    view = docs.generate(job.id, "resume")
    assert view.origin == "openai" and view.status == "ready"
    harbor = view.content["groups"][0]
    assert harbor["bullets"][0] == {**harbor["bullets"][0], "text": "Built Python APIs keeping 12 fictional warehouses "
                                    "in sync.", "fact_ids": ["H-1"], "origin": "openai"}
    # The invented metric and the out-of-group citation were rejected; local exact-fact bullets filled the slots.
    # Three tailored slots, plus any bullet added afterwards to use spare room on page two.
    assert len([line for line in harbor["bullets"] if "remaining space" not in line["rationale"]]) == 3
    assert not any("300" in line["text"] for line in harbor["bullets"])
    assert all(line["fact_ids"][0].startswith("H-") for line in harbor["bullets"])
    assert view.content["summary"]["origin"] == "openai"
    assert any("rejected" in note for note in view.content["notes"])
    request = client.calls[0]["input"]
    assert "TAYLOR" not in request and "taylor@example.com" not in request and PORTFOLIO not in request
    assert "Harbor Demo" not in request                                  # Section labels stay local.
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM usage WHERE feature = 'document_drafting' AND actual_cents IS NOT NULL"
                          ).fetchone()[0] == 1

    # A failed provider call falls back to local drafting and still finishes the résumé.
    class Broken(FakeClient):
        def parse(self, **kwargs):
            raise RuntimeError("network down")
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: Broken(tailor_reply))
    fallback = docs.regenerate(view.id)
    assert fallback.origin == "local" and fallback.status == "ready"
    assert "skipped" in fallback.content["notes"][0]
    # Exhausted budget: no provider call, local result.
    blocked = FakeClient(tailor_reply)
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: blocked)
    monkeypatch.setattr("backend.budget.DAY_CAP", 0)
    assert docs.regenerate(view.id).origin == "local" and blocked.calls == []


def test_streamlined_api_flow(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3", renderer=FakeRenderer(usable=330.0))) as client:
        assert client.get("/api/documents/setup").json()["ready"] is False
        upload = {"filename": "template.docx", "content_base64": base64.b64encode(template_bytes()).decode()}
        template_id = client.post("/api/templates", json=upload).json()["template"]["id"]
        client.post("/api/inventory/import", json={"markdown": INVENTORY_MD})
        client.post("/api/inventory/import", json={"schema_version": "2.1", "facts": [
            fact.model_dump(mode="json") for fact in facts()]})
        job = client.post("/api/jobs", json=job_input().model_dump(mode="json")).json()
        assert client.post(f"/api/jobs/{job['id']}/documents/resume/generate").status_code == 409
        state = client.post("/api/documents/setup", json={"template_id": template_id, "profile": True,
                                                          "inventory": True}).json()
        assert state["ready"] is True, state
        document = client.post(f"/api/jobs/{job['id']}/documents/resume/generate").json()
        assert document["status"] == "ready", document["issues"]
        download = client.get(f"/api/documents/{document['id']}/download")
        assert download.status_code == 200 and download.content[:2] == b"PK"
        content = document["content"]
        content["summary"]["text"] += " Focused on reliable delivery."
        content["summary"]["origin"] = "owner"
        edited = client.put(f"/api/documents/{document['id']}/edit",
                            json={"revision": document["revision"], "content": content}).json()
        assert edited["status"] == "ready" and edited["revision"] > document["revision"]
        regenerated = client.post(f"/api/documents/{document['id']}/regenerate").json()
        assert regenerated["status"] == "ready"
        assert [entry["id"] for entry in client.get(f"/api/documents?job_id={job['id']}").json()] == [document["id"]]
        assert client.put("/api/documents/settings", json={"openai": True}).json()["drafting"]["chosen"] is True
        letter = client.post(f"/api/jobs/{job['id']}/documents/cover_letter/generate").json()
        assert letter["status"] == "ready"


def test_unfinished_document_from_the_earlier_flow_finishes_and_downloads(tmp_path):
    store, docs, job, _ = ready(tmp_path)
    legacy = docs.check(docs.create(job.id, "resume").id)          # Drafted and checked, never approved.
    assert legacy.status == "draft" and not legacy.exported and legacy.download_revision is None
    assert docs.summaries(job.id)[0]["download_revision"] is None
    finished = docs.finish(legacy.id)
    assert finished.status == "ready" and finished.exported and finished.download_revision == finished.revision
    assert docs.export_file(finished.id)[0].read_bytes()[:2] == b"PK"
    assert docs.summaries(job.id)[0]["download_revision"] == finished.revision
    assert docs.finish(legacy.id).revision == finished.revision      # Finishing twice changes nothing.


def test_export_failure_reason_is_kept_until_retry(tmp_path, monkeypatch):
    _, docs, job, _ = ready(tmp_path)
    monkeypatch.setattr("backend.documents.check_export", lambda *_: ["A paragraph contains hidden text."])
    failed = docs.generate(job.id, "resume")
    assert failed.status == "needs_attention" and not failed.exported
    reason = next(issue for issue in failed.issues if "Word file was not saved" in issue)
    assert "hidden text" in reason and reason in docs.get(failed.id).issues      # Still shown after reloading.
    monkeypatch.undo()
    retried = docs.finish(failed.id)
    assert retried.status == "ready" and retried.exported and not any("not saved" in issue for issue in retried.issues)


def test_local_cover_letter_reads_as_connected_prose_and_is_signed(tmp_path):
    _, docs, job, _ = ready(tmp_path)
    letter = docs.generate(job.id, "cover_letter")
    paragraphs = [line["text"] for line in letter.content["paragraphs"]]
    assert letter.content["greeting"] == "Dear Fixture Health Hiring Team,"
    assert paragraphs[0].startswith("I am writing to apply for the Applied AI Engineer position at Fixture Health.")
    # Harbor Demo is a consulting client in the fixture profile, so it is never presented as an employer.
    assert paragraphs[1].startswith("As a consultant supporting Harbor Demo, I ") and " I also " in paragraphs[1]
    assert not any(text.startswith("At Harbor Demo") for text in paragraphs)
    assert all(" i " not in text for text in paragraphs)
    assert "I would welcome the opportunity" in paragraphs[-1]
    assert [entry["text"] for entry in letter.preview[-2:]] == ["Sincerely,", "Taylor Sample"]
    from backend.word_template import load
    path, _ = docs.export_file(letter.id)
    texts = [paragraph.text for paragraph in load(path.read_bytes()).paragraphs if paragraph.text.strip()]
    assert texts[-2:] == ["Sincerely,", "Taylor Sample"]


def letter_reply(paragraphs):
    def reply(kwargs):
        return Proposal(lines=[ProposedLine(target="paragraph", text=text, fact_ids=ids, rationale="")
                               for text, ids in paragraphs(kwargs)])
    return reply


def test_openai_writes_a_full_letter_with_placeholders_and_falls_back_safely(tmp_path, monkeypatch):
    import json
    _, docs, job, _ = ready(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    docs.update_settings(DocumentSettings(openai=True))

    def good(kwargs):
        facts = json.loads(kwargs["input"])["facts"]
        harbor = next(fact["organization"] for fact in facts if fact["id"] == "H-1")
        assert next(fact["relationship"] for fact in facts if fact["id"] == "H-1") == "consulting client"
        return [("I am applying for the Applied AI Engineer role at Fixture Health because my recent work matches "
                 "its focus on Python and LangChain.", ["H-1", "H-2"]),
                (f"As a consultant supporting {harbor}, I built Python APIs that synced 12 fictional warehouses, then wrote LangChain workflows "
                 "that automated synthetic documents end to end.", ["H-1", "H-2"]),
                ("I would value a conversation about how this experience could help your team.", [])]
    client = FakeClient(letter_reply(good))
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: client)
    letter = docs.generate(job.id, "cover_letter")
    assert letter.origin == "openai" and letter.status == "ready"
    assert letter.content["paragraphs"][1]["text"].startswith("As a consultant supporting Harbor Demo, I built Python APIs")
    request = client.calls[0]["input"]
    assert "Harbor Demo" not in request and "{{A}}" in request and "TAYLOR" not in request and PORTFOLIO not in request
    assert "OpenAI wrote the letter" in letter.content["notes"][0]

    def invented(_kwargs):
        return [("With 15 years of Kubernetes leadership, I am a strong fit.", []),
                ("I built Python APIs that synced 12 fictional warehouses.", ["H-1"]),
                ("Thank you for considering my application.", [])]
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: FakeClient(letter_reply(invented)))
    fallback = docs.regenerate(letter.id)
    assert fallback.origin == "local" and fallback.status == "ready"
    assert "Kept Nova's own letter" in fallback.content["notes"][0]
    assert fallback.content["paragraphs"][1]["text"].startswith("As a consultant supporting Harbor Demo, I ")

    def employed(kwargs):
        facts = json.loads(kwargs["input"])["facts"]
        harbor = next(fact["organization"] for fact in facts if fact["id"] == "H-1")
        return [("I am applying for the Applied AI Engineer role at Fixture Health.", []),
                (f"At {harbor}, I built Python APIs that synced 12 fictional warehouses.", ["H-1"]),
                (f"As a consultant supporting {harbor}, I wrote LangChain workflows for synthetic documents.", ["H-2"]),
                ("Thank you for considering my application.", [])]
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: FakeClient(letter_reply(employed)))
    attributed = docs.regenerate(letter.id)
    texts = [line["text"] for line in attributed.content["paragraphs"]]
    assert not any("At Harbor Demo" in text for text in texts) and len(texts) == 3
    assert any("presents consulting client Harbor Demo as an employer" in note for note in attributed.content["notes"])

    def bad_middle(_kwargs):
        return [("I am applying for the Applied AI Engineer role at Fixture Health.", []),
                ("I built Python APIs that synced 12 fictional warehouses.", ["H-1"]),
                ("I also cut costs by 80% at {{Z}}.", ["H-3"]),
                ("Thank you for considering my application.", [])]
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: FakeClient(letter_reply(bad_middle)))
    trimmed = docs.regenerate(letter.id)
    assert trimmed.origin == "openai" and len(trimmed.content["paragraphs"]) == 3
    assert any("Dropped a paragraph" in note for note in trimmed.content["notes"])


def test_api_finish_and_both_downloads_for_one_job(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3", renderer=FakeRenderer(usable=330.0))) as client:
        upload = {"filename": "template.docx", "content_base64": base64.b64encode(template_bytes()).decode()}
        template_id = client.post("/api/templates", json=upload).json()["template"]["id"]
        client.post("/api/inventory/import", json={"schema_version": "2.1", "facts": [
            fact.model_dump(mode="json") for fact in facts()]})
        job = client.post("/api/jobs", json=job_input().model_dump(mode="json")).json()
        client.post("/api/documents/setup", json={"template_id": template_id, "profile": True, "inventory": True})
        legacy = client.post(f"/api/jobs/{job['id']}/documents", json={"kind": "resume"}).json()
        assert client.get(f"/api/documents/{legacy['id']}/download").status_code == 404
        assert client.post(f"/api/documents/{legacy['id']}/finish").json()["status"] == "ready"
        letter = client.post(f"/api/jobs/{job['id']}/documents/cover_letter/generate").json()
        listed = client.get(f"/api/documents?job_id={job['id']}").json()
        assert {entry["kind"]: entry["download_revision"] is not None for entry in listed} == {
            "resume": True, "cover_letter": True}
        for document_id in (legacy["id"], letter["id"]):
            download = client.get(f"/api/documents/{document_id}/download")
            assert download.status_code == 200 and download.content[:2] == b"PK"


class StrandingRenderer(FakeRenderer):
    """Two pages that break cleanly before the Cedar engagement title, until the document has more than `limit`
    paragraphs; then the break falls just after that title, stranding it at the bottom of page one."""
    def __init__(self, limit, **kwargs):
        super().__init__(**kwargs)
        self.limit = limit

    def measure(self, data):
        result = super().measure(data)
        from backend.word_template import load
        texts = [paragraph.text for paragraph in load(data).paragraphs]
        if result.pages != 2:
            return result
        index = next(i for i, text in enumerate(texts) if text.startswith("Client Engagement: Cedar"))
        last_on_first = index if len(texts) > self.limit else index - 1
        return result.model_copy(update={"paragraph_pages": [1 if i <= last_on_first else 2 for i in range(len(texts))]})


def bullets_of(view):
    return [line for group in view.content["groups"] for line in group["bullets"]]


def test_spare_room_uses_distinct_relevant_bullets_and_skips_weak_evidence(tmp_path):
    from backend.tailoring import stranded_titles
    assert stranded_titles(["heading", "bullet", "position", "spacer", "bullet"], [1, 1, 1, 2, 2]) == 1
    assert stranded_titles(["heading", "bullet"], [1, 1]) == 0 and stranded_titles(["heading"], [1, 2]) is None

    _, roomy, job2, _ = ready(tmp_path / "roomy", renderer=StrandingRenderer(limit=100, usable=330.0))
    more = roomy.generate(job2.id, "resume")
    assert more.page_check["pages"] == 2
    extra = [line for line in bullets_of(more) if "remaining space" in line["rationale"]]
    # The template has 7 bullet slots; one relevant, distinct fact (H-5) is added. The weak leftovers are not.
    assert [line["fact_ids"] for line in extra] == [["H-5"]] and len(bullets_of(more)) == 8
    ids = [fact_id for line in bullets_of(more) for fact_id in line["fact_ids"]]
    assert len(ids) == len(set(ids))                                # Nothing repeated.
    assert any("remaining space" in note for note in more.page_check["notes"])
    assert more.status == "ready"


def test_extra_bullet_is_refused_when_it_strands_a_title_or_repeats_evidence(tmp_path):
    store, docs, job, _ = ready(tmp_path, renderer=StrandingRenderer(limit=100, usable=330.0))
    plain = docs.generate(job.id, "resume")
    count = len([line for line in bullets_of(plain) if "remaining space" in line["rationale"]])
    assert count >= 1
    from backend.word_template import load
    paragraphs = len(load(docs.export_file(plain.id)[0].read_bytes()).paragraphs)
    docs.renderer = StrandingRenderer(limit=paragraphs - count, usable=330.0)
    stranded = docs.regenerate(plain.id)
    assert not any("remaining space" in line["rationale"] for line in bullets_of(stranded))
    assert stranded.page_check["status"] == "verified"
    assert any("section title alone" in note for note in stranded.page_check["notes"])

    # A near-copy of a bullet already shown is never added.
    docs.renderer = StrandingRenderer(limit=100, usable=330.0)
    Inventory(store).ingest([facts()[0].model_copy(update={"id": "H-9", "text": facts()[0].text.replace("12", "12")
                                                           + " Again."})])
    again = docs.regenerate(plain.id)
    assert "H-9" not in {fact_id for line in bullets_of(again) for fact_id in line["fact_ids"]}


def test_import_order_cannot_orphan_template_engagements(tmp_path):
    store, docs, job, _ = ready(tmp_path)
    from backend.profile import NewItem
    excluded = docs.profile.add(NewItem(kind="position", value={
        "text": "Another employer | Test Engineer", "include": False,
    }))
    with store.connect(write=True) as db:
        db.execute("UPDATE profile_items SET sort = 2 WHERE id = ?", (excluded.id,))
        db.execute("UPDATE profile_items SET sort = 1 WHERE kind = 'position' AND id != ?", (excluded.id,))
        db.execute("UPDATE profile_items SET sort = 50 WHERE kind = 'engagement'")
    view = docs.generate(job.id, "resume")
    shown = {fact for line in bullets_of(view) for fact in line["fact_ids"]}
    assert any(item.startswith("H-") for item in shown)
    assert any(item.startswith("C-") for item in shown)
    assert view.exported


def test_word_trial_keeps_trying_page_two_candidates_and_shorter_wording(tmp_path, monkeypatch):
    from backend.tailoring import compact_claim, shorter_equivalent
    from backend.word_template import load
    from backend.word_pages import Measurement

    class PageTwoRenderer(FakeRenderer):
        def __init__(self):
            super().__init__()
            self.trials = []

        def measure(self, data):
            paragraphs = [paragraph.text for paragraph in load(data).paragraphs]
            cedar = next(i for i, text in enumerate(paragraphs) if text.startswith("Client Engagement: Cedar"))
            seen = [text for text in paragraphs if text.startswith(("Zinc", "Oak", "Elm", "Birch", "Ash"))]
            self.trials.append(seen)
            pages = [1] * cedar + [2] * (len(paragraphs) - cedar)
            if any(text.startswith("Zinc") or "in order to" in text for text in seen):
                return Measurement(pages=3, paragraph_pages=pages, fill=0.1, renderer=self.name)
            gap = 105 - 18 * len(seen)
            return Measurement(pages=2, paragraph_pages=pages, paragraph_end_pages=pages,
                               fill=round((720 - (gap - 36)) / 720, 3),
                               bottom_whitespace_pt=gap, remaining_body_pt=gap - 36, renderer=self.name)

    renderer = PageTwoRenderer()
    store, docs, job, _ = ready(tmp_path, renderer=renderer)
    root = facts()[4]
    texts = [
        ("Z-1", "Zinc safeguard reviewed SQL releases with synthetic policy checks."),
        ("Z-2", "Oak queue linked test alerts in order to notify 7 fictional services."),
        ("Z-3", "Elm tooling audited warehouse scripts for English fixtures."),
        ("Z-4", "Birch telemetry reconciled mock schemas each hour."),
    ]
    cedar_section = facts()[5].project_id
    Inventory(store).ingest([root.model_copy(update={"id": key, "text": text, "project_id": cedar_section})
                             for key, text in texts])
    monkeypatch.setattr("backend.tailoring.lexical_scores", lambda *args: {"C-1": 100, "C-3": 100})
    rankings = dict(zip((key for key, _ in texts), [9, 8, 7, 6]))
    # fact_scores is a complete table: draft_resume also ranks with it. Facts not listed are not relevant here.
    monkeypatch.setattr("backend.tailoring.fact_scores", lambda job, facts, *args: (
        {fact.source.id: 0 for fact in facts} | {
            "H-1": 10, "H-2": 10, "H-3": 10, "C-1": 10, "C-3": 10, "P-1": 10, "P-2": 10,
        } | rankings))
    view = docs.generate(job.id, "resume")
    added = {line["fact_ids"][0]: line["text"] for line in bullets_of(view)
             if "remaining space" in line["rationale"]}
    assert set(added) == {"Z-2", "Z-3", "Z-4"}
    assert added["Z-2"] == shorter_equivalent(texts[1][1]) and "7 fictional services" in added["Z-2"]
    assert view.page_check["bottom_whitespace_pt"] == 51
    assert view.exported and view.page_check["pages"] == 2
    claim = "Built the warehouse data reconciliation workflow with the operations team"
    assert compact_claim(claim + ", supporting migration planning.") == claim + "."
    for trailing in ("supporting 12 planned migrations.", "supporting a pilot only."):
        text = f"{claim}, {trailing}"
        assert compact_claim(text) == text


def test_word_verified_wrong_page_count_blocks_one_click_export(tmp_path):
    for line_height, expected in [(120, "overflow"), (5000, "underflow")]:
        _, docs, job, _ = ready(tmp_path / expected, renderer=FakeRenderer(usable=line_height))
        view = docs.generate(job.id, "resume")
        assert view.page_check["status"] == expected
        assert not view.exported and view.download_revision is None


def test_spare_page_two_uses_candidate_from_section_ending_on_full_page_one(monkeypatch):
    from types import SimpleNamespace

    from backend.inventory import Fact
    from backend.tailoring import Group, Line, ResumeContent, use_space
    from backend.word_pages import Measurement

    source = facts()[4]
    extra = Fact(source=source, synthetic=False, status="approved", version=1)
    content = ResumeContent(summary=Line(text="Synthetic profile"), skills=[], items=["position"], groups=[
        Group(item_id="position", bullets=[Line(text="Built Python APIs.", fact_ids=["shown"])],
              candidates=[source.id])])
    original = SimpleNamespace(roles=["position", "bullet", "heading", "bullet"])
    expanded = SimpleNamespace(roles=["position", "bullet", "bullet", "heading", "bullet"])
    before = Measurement(pages=2, paragraph_pages=[1, 1, 2, 2], first_page_whitespace_pt=46, fill=.90,
                         bottom_whitespace_pt=95, renderer="Fixture")
    after = Measurement(pages=2, paragraph_pages=[1, 1, 2, 2, 2], first_page_whitespace_pt=46, fill=.98,
                        bottom_whitespace_pt=50, renderer="Fixture")
    monkeypatch.setattr("backend.tailoring.render", lambda *_: (b"fixture", expanded, None, None))
    rendered, measured, _ = use_space(content, {"position": SimpleNamespace(kind="position")}, {source.id: extra},
                                      {"shown": 10, source.id: 8}, None, "fixture", b"fixture",
                                      SimpleNamespace(measure=lambda _: after), before, original, [])
    assert measured.bottom_whitespace_pt == 50
    assert [line.fact_ids for line in rendered.groups[0].bullets] == [["shown"], [source.id]]


def test_space_available_on_page_one_can_be_used_without_hurting_page_two():
    from backend.tailoring import space_improved
    from backend.word_pages import Measurement

    before = Measurement(pages=2, paragraph_pages=[1, 2], fill=.98, renderer="Fixture",
                         first_page_whitespace_pt=85, bottom_whitespace_pt=47)
    assert space_improved(before, before.model_copy(update={"first_page_whitespace_pt": 52}))
    assert not space_improved(before, before.model_copy(update={
        "first_page_whitespace_pt": 52, "bottom_whitespace_pt": 61,
    }))


def test_interrupted_recheck_does_not_export_known_overflow(tmp_path):
    from backend.word_pages import RendererUnavailable

    class InterruptedRenderer(FakeRenderer):
        def measure(self, data):
            if self.calls:
                raise RendererUnavailable("Word was interrupted.")
            return super().measure(data)

    _, docs, job, _ = ready(tmp_path, renderer=InterruptedRenderer(usable=120))
    view = docs.generate(job.id, "resume")
    assert view.page_check["status"] == "overflow"
    assert view.page_check["pages"] is None and not view.exported
