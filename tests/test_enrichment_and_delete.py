"""Alert enrichment from public postings, and Quick Delete. Offline: every request goes to fixture routes."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend import enrichment, geography
from backend.discovery import Finding
from backend.main import create_app
from backend.outlook import OutlookDiscovery, OutlookSettings
from backend.public_fetch import RetrievalError
from backend.screening import JobInput
from backend.store import ConfirmationRequired
from tests.test_discovery_theirstack import nova
from tests.test_outlook import ADDRESS, CLIENT, Auth, Inbox

NOW = datetime.now(UTC).replace(microsecond=0)
LINK = "https://www.linkedin.com/jobs/view/{}"
GH_FEED = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"
GH_POST = "https://boards-api.greenhouse.io/v1/boards/{}/jobs/{}?content=true"
BODY = ("<p>Build Python services and LLM workflows. Fully remote anywhere in the United States. "
        "This is a permanent position.</p><p>3+ years of Python required.</p>"
        "<p>Salary $150,000 to $170,000 annually.</p>")


def card(job_id, title, company, location):
    return (f'<a href="https://www.linkedin.com/comm/jobs/view/{job_id}/?trk=x">{title}</a>'
            f"<p>{company} · {location}</p>")


def alert(*cards, message_id="m1"):
    return {"id": message_id, "subject": "Your job alert for Python Engineer",
            "receivedDateTime": (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "body": {"contentType": "html", "content": "<html><body>" + "".join(cards) + "</body></html>"}}


def gh_job(job_id, title, company, location="Remote - US", content=BODY):
    return {"id": job_id, "title": title, "company_name": company, "content": content,
            "location": {"name": location}, "first_published": (NOW - timedelta(hours=5)).isoformat(),
            "absolute_url": f"https://job-boards.greenhouse.io/x/jobs/{job_id}"}


def refuse_linkedin(routes, *ids):
    for job_id in ids:
        routes[LINK.format(job_id)] = RetrievalError("The site disallows automated retrieval of this page.")


def mailbox_for(app, messages):
    auth, inbox = Auth(), Inbox(messages)
    mailbox = OutlookDiscovery(app.store, auth, inbox, app.discovery)
    mailbox.configure(OutlookSettings(enabled=True, mailbox=ADDRESS, client_id=CLIENT))
    auth.state = "cached"
    return mailbox


def active(store):
    return {job.title + " · " + job.posting_location: job for job in store.dashboard()[0] if not job.synthetic}


def test_alert_listing_is_filled_from_the_employers_public_board_before_screening_and_scoring(tmp_path):
    routes = {GH_FEED.format("acmehealth"): {"jobs": [gh_job(7001, "Senior Python Engineer", "Acme Health"),
                                                      gh_job(7002, "Data Analyst", "Acme Health")]},
              GH_POST.format("acmehealth", 7001): gh_job(7001, "Senior Python Engineer", "Acme Health")}
    refuse_linkedin(routes, 4500000001)
    app = nova(tmp_path, routes=routes)
    run = mailbox_for(app, [alert(card(4500000001, "Senior Python Engineer", "Acme Health", "United States"))]).run(now=NOW)
    assert run["added"] == 1 and run["details"]["outlook"]["listings_enriched"] == 1
    job = active(app.store)["Senior Python Engineer · Remote - US"]
    # The public posting supplies the description, salary, employment type, experience and posting date.
    assert "LLM workflows" in job.description and job.salary_min == 15_000_000 and job.employment == "permanent"
    assert job.details.required_years == 3 and job.posted_at is not None
    assert job.screening.geography == "eligible" and str(job.url).startswith("https://job-boards.greenhouse.io/acmehealth/")
    assert app.adapter.calls == 1                 # Scored only after enrichment, with no paid provider.
    assert not app.fake.requests                  # TheirStack was never asked.
    with app.store.connect() as db:
        source = db.execute("SELECT url, notes FROM discovery_sources WHERE job_id = ?", (job.id,)).fetchone()
        assert source["url"] == LINK.format(4500000001)     # The alert stays the attributed source.
        assert "public Greenhouse posting" in source["notes"]
        assert db.execute("SELECT 1 FROM discovery_boards WHERE board = 'acmehealth'").fetchone()
        assert not db.execute("SELECT 1 FROM usage WHERE feature != 'job_evaluation'").fetchall()
    # LinkedIn refused automated retrieval, so it was asked once and never signed in to or worked around.
    assert app.transport.calls.count(LINK.format(4500000001)) == 1


def test_unretrievable_listing_stays_held_for_location_verification_without_a_score(tmp_path):
    routes = {}
    refuse_linkedin(routes, 4500000002, 4500000003)
    app = nova(tmp_path, routes=routes)
    mailbox_for(app, [alert(card(4500000002, "AI/ML Engineer - Remote", "Superworq", "United States"),
                            card(4500000003, "Forward Deployed Engineer", "Banyan", "Austin, Texas, United States"))]
                ).run(now=NOW)
    jobs = active(app.store)
    held = jobs["AI/ML Engineer - Remote · United States"]
    assert held.description == "" and held.screening.geography == "verify" and held.salary_min is None
    assert held.posted_at is None and held.workplace == "unknown"          # Nothing invented.
    assert jobs["Forward Deployed Engineer · Austin, Texas, United States"].screening.geography == "eligible"
    assert app.adapter.calls == 0
    # The refusal is remembered for the run: the second LinkedIn link was not requested.
    assert LINK.format(4500000003) not in app.transport.calls


def test_board_matches_need_the_same_company_and_one_opening_for_the_alerts_location(tmp_path):
    two = [gh_job(1, "Backend Engineer", "Evlo", "Atlanta, Georgia"), gh_job(2, "Backend Engineer", "Evlo", "Raleigh, NC")]
    routes = {GH_FEED.format("evlo"): {"jobs": two}, GH_POST.format("evlo", 2): two[1],
              # A board named like the employer but belonging to someone else is never used.
              GH_FEED.format("acme"): {"jobs": [gh_job(9, "Python Developer", "Acme Robotics")]}}
    refuse_linkedin(routes, 11, 12, 13)
    app = nova(tmp_path, routes=routes)
    mailbox_for(app, [alert(card(11, "Backend Engineer", "Evlo AI", "Raleigh, North Carolina, United States"),
                            card(12, "Backend Engineer", "Evlo AI", "United States"),
                            card(13, "Python Developer", "Acme", "United States"))]).run(now=NOW)
    jobs = active(app.store)
    assert "LLM workflows" in jobs["Backend Engineer · Raleigh, NC"].description
    assert jobs["Backend Engineer · United States"].description == ""      # Two openings fit: ambiguous.
    assert jobs["Python Developer · United States"].description == ""
    assert GH_POST.format("acme", 9) not in app.transport.calls


def test_single_opening_with_a_country_wide_label_and_unnamed_ashby_boards_are_matched(tmp_path):
    ashby = "https://api.ashbyhq.com/posting-api/job-board/unstructured?includeCompensation=true"
    posting = {"title": "AI Engineer - Public Sector", "location": "Remote", "isListed": True,
               "jobUrl": "https://jobs.ashbyhq.com/unstructured/3f2a8c1e-0000-4000-8000-1234567890ab", "descriptionPlain":
               "Build LLM pipelines. Fully remote anywhere in the United States. This is a permanent position."}
    routes = {GH_FEED.format("banyansoftware"): {"jobs": [gh_job(41, "Forward Deployed Engineer", "Banyan Software",
                                                                 "United States")]},
              GH_POST.format("banyansoftware", 41): gh_job(41, "Forward Deployed Engineer", "Banyan Software", "United States"),
              ashby: {"jobs": [posting]},
              # Ashby's API names no company and its page refuses automated reads: the alert supplies the name.
              posting["jobUrl"]: RetrievalError("The site disallows automated retrieval of this page.")}
    refuse_linkedin(routes, 51, 52)
    app = nova(tmp_path, routes=routes)
    mailbox_for(app, [alert(card(51, "Forward Deployed Engineer", "Banyan Software", "Austin, Texas, United States"),
                            card(52, "AI Engineer - Public Sector", "Unstructured", "United States"))]).run(now=NOW)
    jobs = active(app.store)
    assert "LLM workflows" in jobs["Forward Deployed Engineer · United States"].description
    unstructured = jobs["AI Engineer - Public Sector · Remote"]
    assert "LLM pipelines" in unstructured.description and unstructured.company == "Unstructured"
    assert unstructured.screening.geography == "eligible"


def test_earlier_bare_alert_jobs_are_backfilled_once_a_day_and_owner_edits_are_kept(tmp_path):
    routes = {}
    refuse_linkedin(routes, 21, 22)
    app = nova(tmp_path, routes=routes)
    mailbox = mailbox_for(app, [alert(card(21, "Senior Python Engineer", "Acme Health", "United States"),
                                      card(22, "Platform Engineer", "Acme Health", "United States"))])
    mailbox.run(now=NOW)
    jobs = active(app.store)
    edited = jobs["Platform Engineer · United States"]
    app.store.complete(edited.id, edited.model_copy(update={"description": "Owner's pasted notes."}))
    # Acme Health's board appears later. The next run fills in the remaining bare job.
    routes[GH_FEED.format("acmehealth")] = {"jobs": [gh_job(31, "Senior Python Engineer", "Acme Health"),
                                                     gh_job(32, "Platform Engineer", "Acme Health")]}
    routes[GH_POST.format("acmehealth", 31)] = gh_job(31, "Senior Python Engineer", "Acme Health")
    routes[GH_POST.format("acmehealth", 32)] = gh_job(32, "Platform Engineer", "Acme Health")
    later = NOW + timedelta(hours=1)
    mailbox.run(now=later)
    assert active(app.store)["Senior Python Engineer · United States"].description == ""   # Retried after 24 h only.
    run = mailbox.run(now=NOW + timedelta(hours=25))
    jobs = active(app.store)
    assert run["details"]["outlook"]["listings_enriched"] == 1
    assert "LLM workflows" in jobs["Senior Python Engineer · Remote - US"].description
    assert jobs["Platform Engineer · United States"].description == "Owner's pasted notes."
    assert app.adapter.calls >= 1


def discovered(app, url="https://jobs.example.com/1", title="Senior Python Engineer"):
    draft = JobInput(title=title, company="Acme", url=url, posting_location="United States", workplace="remote",
                     description="Build Python APIs. Fully remote anywhere in the United States.")
    job, added = app.discovery.record(None, Finding(url, "TheirStack · LinkedIn", "verified", draft), now=NOW)
    assert added
    return job


def test_quick_delete_hides_at_once_undoes_and_blocks_rediscovery(tmp_path):
    app = nova(tmp_path)
    job = discovered(app)
    with app.store.connect() as db:
        before = db.execute("SELECT COUNT(*) FROM discovery_sources").fetchone()[0]
    deleted = app.store.decide(job.id, "delete", "")
    assert deleted.archived_at and job.id not in {item.id for item in app.store.dashboard()[0]}
    assert app.store.decide(job.id, "undelete", "").archived_at is None
    app.store.decide(job.id, "delete", "")
    # Found again by a later run: recognized as the deleted job and never re-added.
    again, added = app.discovery.record(None, Finding(job.url and str(job.url), "TheirStack · LinkedIn", "verified",
                                                     JobInput(**job.model_dump(include=set(JobInput.model_fields)))),
                                        now=NOW + timedelta(hours=2))
    assert not added and job.id not in {item.id for item in app.store.dashboard()[0]}
    with app.store.connect() as db:
        # Statistics keep the job's source rows, and analytics still sees the record.
        assert db.execute("SELECT COUNT(*) FROM discovery_sources").fetchone()[0] == before
        assert [row[0] for row in db.execute("SELECT action FROM decisions WHERE job_id = ?", (job.id,))] == [
            "delete", "undelete", "delete"]
    assert job.id in {item.id for item in app.store.dashboard(include_archived=True)[0]}


def test_deleting_a_job_with_owner_work_needs_confirmation_and_keeps_that_work(tmp_path):
    app = nova(tmp_path)
    job = discovered(app)
    app.store.decide(job.id, "save", "Strong fit")
    with pytest.raises(ConfirmationRequired) as refused:
        app.store.decide(job.id, "delete", "")
    assert "saved status" in str(refused.value) and "notes" in str(refused.value)
    assert not app.store.dashboard()[0][0].archived_at
    deleted = app.store.decide(job.id, "delete", "", confirm=True)
    assert deleted.archived_at and deleted.state == "saved"      # Undo restores it exactly.
    assert app.store.decide(job.id, "undelete", "").state == "saved"


def test_undo_never_revives_a_job_archived_for_age_or_location(tmp_path):
    app = nova(tmp_path)
    job = discovered(app)
    with app.store.connect(write=True) as db:
        db.execute("UPDATE jobs SET archived_at = ? WHERE id = ?", (NOW.isoformat(), job.id))
    with pytest.raises(ValueError):
        app.store.decide(job.id, "undelete", "")


def test_delete_api_asks_for_confirmation_with_428_and_uses_no_provider(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        job = client.post("/api/jobs", json={"title": "Python Engineer", "company": "Acme",
                                             "url": "https://jobs.example.com/9", "description": "Remote (US)."}).json()
        assert client.post(f"/api/jobs/{job['id']}/decisions", json={"action": "save"}).status_code == 200
        refused = client.post(f"/api/jobs/{job['id']}/decisions", json={"action": "delete"})
        assert refused.status_code == 428 and "saved status" in refused.json()["detail"]
        done = client.post(f"/api/jobs/{job['id']}/decisions", json={"action": "delete", "confirm": True})
        assert done.status_code == 200 and done.json()["archived_at"]
        assert job["id"] not in {item["id"] for item in client.get("/api/dashboard").json()["jobs"]}
        assert client.post(f"/api/jobs/{job['id']}/decisions", json={"action": "undelete"}).json()["archived_at"] is None
