import json
from datetime import UTC, datetime

import pytest

from backend.backup import list_backups, verify_backup
from backend.discovery import Discovery, DiscoverySettings, Feed, Finding
from backend.job_identity import identify, same_job
from backend.job_urls import posting_identity
from backend.migrations import (install_discovery_lifecycle, install_phase_five, install_phase_four, install_phase_four_b,
                                install_phase_three, install_phase_two)
from backend.posting_extraction import PostingExtractor
from backend.screening import JobInput
from backend.store import Store
from backend.tracking import StageChange, Tracking, today
from tests.test_discovery import FixtureFetch


DESCRIPTION = ("Build backend tools for developer productivity. Own package upgrades, troubleshoot compatibility, "
               "write migration checks and measure rollout health. Work with service owners to adapt build systems, "
               "document upgrade paths, coordinate recovery plans and automate dependency audits across a shared "
               "software platform. USA base pay range per year is $140,000 to $160,000.")


def posting(url="https://www.linkedin.com/jobs/view/code-standards-100001/", **changes):
    return JobInput.model_validate({"url": url, "company": "Fixture", "title": "Senior Backend Engineer (Standards)",
                                    "description": DESCRIPTION, "workplace": "remote", **changes})


def test_urls_and_requisitions_are_conservative():
    assert posting_identity("http://uk.linkedin.com/jobs/view/name-100001/?trk=share") == "linkedin:100001"
    assert posting_identity("https://example.invalid/jobs/234?utm_medium=email&requisition=B") == \
        "https://example.invalid/jobs/234?requisition=B"
    assert posting_identity("https://example.invalid/jobs/?utm_source=email") is None
    base = identify(posting(requisition_id="REQ-1"))
    assert same_job(base, identify(posting("https://www.indeed.com/viewjob?jk=12345678", requisition_id="REQ-1")))
    assert not same_job(base, identify(posting(requisition_id="REQ-2")))
    assert not same_job(base, identify(posting("https://www.linkedin.com/jobs/view/100002/", posting_location="Remote Canada")))
    a = identify(posting("https://job-boards.greenhouse.io/fixture/jobs/111"))
    b = identify(posting("https://job-boards.greenhouse.io/fixture/jobs/222"))
    assert not same_job(a, b)  # Distinct employer openings stay distinct even with identical copy.


def test_manual_analysis_retains_verified_employer_link():
    index = "https://index.invalid/jobs/copy-123"
    employer = "https://job-boards.greenhouse.io/fixture/jobs/111"
    page = {"@type": "JobPosting", "url": employer, "title": "Backend Engineer",
            "hiringOrganization": {"name": "Fixture"}, "description": DESCRIPTION}
    transport = FixtureFetch({index: f'<script type="application/ld+json">{json.dumps(page)}</script>',
                              "https://boards-api.greenhouse.io/v1/boards/fixture/jobs/111?content=true": {
                                  "id": 111, "title": "Backend Engineer", "company_name": "Fixture",
                                  "content": DESCRIPTION, "requisition_id": "REQ-001"}})
    draft, _, _ = PostingExtractor(transport).retrieve(index)
    assert str(draft.url) == index and str(draft.application_url) == employer
    assert draft.requisition_id == "REQ-001"


def test_cross_source_and_manual_dedupe_before_evaluation(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    current = datetime.now(UTC)
    primary = store.add(posting())
    urls = ["https://www.linkedin.com/jobs/view/100002/", "https://www.indeed.com/viewjob?jk=12345678&utm_source=email"]
    with store.connect(write=True) as db:
        for run_id in (1, 2):
            db.execute("INSERT INTO discovery_runs(id,trigger,started_at,status) VALUES (?, 'manual', ?, 'complete')",
                       (run_id, current.isoformat()))
    discovery = Discovery(store)
    for run_id in (1, 2):
        for url in urls:
            job, added = discovery.record(run_id, Finding(url, "TheirStack", "verified", posting(url)), now=current)
            assert not added and job.id == primary.id
    with pytest.raises(ValueError, match="already"):
        store.add(posting("https://www.linkedin.com/jobs/view/100003/"))
    assert len([job for job in store.dashboard()[0] if not job.synthetic]) == 1
    assert {row["url"] for row in discovery.sources(primary.id)} == set(urls)


def test_discovery_batch_passes_only_one_opportunity_to_matching(tmp_path, monkeypatch):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    discovery = Discovery(store)
    discovery.configure(DiscoverySettings(feeds=[Feed(board="fixture")]))
    urls = [f"https://www.linkedin.com/jobs/view/{i}/" for i in (100001, 100002, 100003)]
    monkeypatch.setattr(discovery, "feed_findings", lambda *_: [Finding(url, "Fixture", "verified", posting(url)) for url in urls])
    batches = []
    monkeypatch.setattr(discovery.matching, "evaluate_saved", lambda jobs: batches.append([job.id for job in jobs]))
    assert discovery.run()["added"] == 1
    assert discovery.run()["added"] == 0
    assert len(batches[0]) == 1 and batches[0] == batches[1]


def test_v7_consolidation_preserves_personal_records(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = Store(path)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
        for step in (install_phase_two, install_phase_three, install_phase_four, install_phase_four_b,
                     install_phase_five, install_discovery_lifecycle):
            step(db)
        for index in (1, 2, 3):
            store.insert(db, f"copy-{index}", posting(f"https://www.linkedin.com/jobs/view/10000{index}/"))
        db.execute("UPDATE jobs SET state = 'saved' WHERE id = 'copy-2'")
        store.record(db, "copy-3", "save", "Keep this note")
    store.initialize()
    assert [job.id for job in store.dashboard()[0] if not job.synthetic] == ["copy-2"]
    backup, = list_backups(path)
    assert verify_backup(path, backup.name).schema_version == 7
    assert store.duplicate("https://www.linkedin.com/jobs/view/100003/").id == "copy-2"
    with store.connect() as db:
        assert [decision.note for decision in store.get(db, "copy-2").history] == ["Keep this note"]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_consolidation_keeps_colliding_documents_and_application_timelines(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    with store.connect(write=True) as db:
        store.insert(db, "first", posting())
        store.insert(db, "second", posting("https://www.linkedin.com/jobs/view/100002/"))
        db.execute("INSERT INTO templates VALUES ('t','fixture.docx','sha','fixture.docx',1,'{}',1,'now')")
        for job_id in ("first", "second"):
            db.execute("INSERT INTO documents VALUES (?, ?, 'resume', 't', 'now')", (job_id, job_id))
            db.execute("INSERT INTO document_revisions (document_id, revision, content, origin, created_at) VALUES (?,1,'{}','local','now')", (job_id,))
    tracking = Tracking(store)
    applications = [tracking.start(job_id, StageChange(stage="saved", occurred_on=today(), note=job_id))
                    for job_id in ("first", "second")]
    with store.connect(write=True) as db:
        store.consolidate_duplicates(db)
        assert db.execute("SELECT COUNT(*) FROM document_revisions").fetchone()[0] == 2
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    assert [job.id for job in store.dashboard()[0] if not job.synthetic] == ["first"]
    for application, note in zip(applications, ("first", "second")):
        view = tracking.get(application["id"])
        assert view["job_id"] == "first" and view["events"][0]["note"] == note
