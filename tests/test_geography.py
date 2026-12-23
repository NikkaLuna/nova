"""Hard United States (Texas) work-location eligibility across every discovery source. Offline only.

Geographic eligibility is a gate, not a weighted preference: ineligible jobs are excluded, unproven ones are
held for verification, and neither is scored or sent to evaluation.
"""
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend import geography
from backend.discovery import DiscoverySettings, Finding
from backend.evaluation import EvaluationUnavailable
from backend.main import create_app
from backend.posting_extraction import board_data, normalize_job
from backend.job_urls import board_for
from backend.screening import JobInput, Result, screen, scoring_allowed
from backend.store import Store
from backend.theirstack import job_data, search_body
from tests.test_discovery_theirstack import NOW, nova, ts_job
from tests.test_outlook_linkedin import outlook_source

PERMANENT = " This is a permanent position. Salary $150,000–$170,000."


def check(title="Senior Python Engineer", location="", description="", texas="unknown", place=None):
    return geography.assess(title, location, description, texas, place)


# The required regression cases.
@pytest.mark.parametrize("title, location, description", [
    ("Software Development Engineer in Test - Poland Remote", "", "Join our QA team."),
    ("Senior Python Engineer", "Remote - Canada", "Join our platform team."),
    ("Senior Python Engineer", "Remote", "This role is remote within Europe. Candidates must be located in the EU."),
])
def test_foreign_remote_positions_are_excluded(title, location, description):
    found = check(title, location, description)
    assert found.status == "excluded" and found.rule == geography.OUTSIDE


def test_united_states_remote_is_eligible_when_texas_is_permitted():
    assert check(location="United States",
                 description="Fully remote. Open to candidates anywhere in the United States.").status == "eligible"
    assert check(description="Remote (US). We hire in all 50 states.", location="Remote, US").status == "eligible"


@pytest.mark.parametrize("description", [
    "Remote in the US, except Texas, Alaska and Hawaii.",
    "We are not able to hire residents of Texas at this time.",
    "Residents of Texas and Colorado are not eligible for this role.",
    "We can only hire in the following states: California, New York, Colorado, Washington.",
])
def test_us_remote_that_excludes_texas_is_excluded(description):
    found = check(location="Remote, United States", description=description)
    assert found.status == "excluded" and found.rule == "Texas residents excluded"


def test_worldwide_remote_is_eligible_only_with_explicit_us_employment():
    assert check(location="Anywhere", description="We are a worldwide remote company. We hire in the US, Canada "
                                                  "and the UK.").status == "eligible"
    held = check(location="Worldwide", description="Work from anywhere in the world.")
    assert held.status == "verify" and held.rule == geography.CONFIRM


@pytest.mark.parametrize("location", ["Remote", ""])
def test_remote_with_unknown_country_is_held_for_verification(location):
    found = check(location=location, description="This is a fully remote position. Build Python services.")
    assert found.status == "verify" and found.rule == geography.CONFIRM


def test_bare_alert_listing_with_only_a_location_label_is_held_unless_in_texas():
    # An email alert whose public posting could not be read: its label cannot show restrictions or exclusions.
    held = check("AI/ML Engineer - Remote", "United States", "")
    assert held.status == "verify" and "location label" in held.excerpt
    assert check("Forward Deployed Engineer", "Austin, Texas, United States", "").status == "eligible"
    assert check("Engineer", "Houston, TX", "").status == "eligible"
    assert check("Engineer (US Remote)", "", "").status == "eligible"     # Stated in the title itself.
    assert check("Engineer", "Toronto, Ontario, Canada", "").status == "excluded"


def test_explicit_foreign_restriction_overrides_conflicting_us_location_metadata():
    # TheirStack geocoded Akamai's "Poland Remote" postings as Poland, Maine, United States.
    assert check("Software Development Engineer in Test II - Poland Remote", "Poland, Maine, United States",
                 "Build tools and SDKs for configuring cloud products.").status == "excluded"
    assert check(location="Austin, Texas, United States",
                 description="This position is based in Poland. Candidates must be located in Poland.").status == "excluded"


@pytest.mark.parametrize("title, location, description, expected", [
    ("Engineer - New Mexico Remote", "", "", "eligible"),           # A US state, not Mexico.
    ("Engineer", "Indianapolis, IN", "Remote", "eligible"),         # Indiana, not India.
    ("Engineer", "Remote", "Open to candidates based in Canada or the US.", "eligible"),
    ("Engineer", "Remote - North America", "Build Python services.", "eligible"),
    ("Engineer", "Remote, Canada; Remote, United States", "Build Python services.", "eligible"),
    ("Engineer", "Remote, Poland; Remote, United Kingdom", "", "excluded"),
    ("Engineer", "Bangalore, India", "", "excluded"),
    ("Engineer", "Remote", "**Location:** USA", "eligible"),          # Markdown emphasis is ignored.
    ("Engineer", "Remote", "Must be based in Mexico. You'll work with our Poland-based team.", "excluded"),
    ("Engineer", "Remote", "You will collaborate with our Poland-based team.", "verify"),   # Not a restriction.
    ("Engineer", "Remote - US", "Occasional travel to our Austin, Texas office.", "eligible"),
])
def test_place_names_are_read_as_locations_only_in_context(title, location, description, expected):
    assert check(title, location, description).status == expected


def test_geographic_preferences_are_configurable():
    canada = geography.Place(country="Canada", region="")
    assert check(location="Remote - Canada", description="Build services.", place=canada).status == "eligible"
    assert check(location="Remote - United States", place=canada).status == "excluded"
    florida = geography.Place(region="Florida")
    assert check(location="Remote, US", description="Remote in the US, except Texas.", place=florida).status == "eligible"
    with pytest.raises(ValueError):
        geography.Place(country="Atlantis")
    with pytest.raises(ValueError):
        DiscoverySettings(work_country="Canada", work_region="Texas")
    # TheirStack's upstream country filter follows the setting. Local validation still runs on every result.
    assert search_body(DiscoverySettings(work_country="Canada", work_region=""), limit=5, discovered_after="x",
                       exclude_ids=[])["job_country_code_or"] == ["CA"]
    assert search_body(DiscoverySettings(), limit=5, discovered_after="x", exclude_ids=[])["job_country_code_or"] == ["US"]


def draft(title="Senior Python Engineer", location="", description="Build Python APIs." + PERMANENT,
          url="https://jobs.example.com/1", **extra):
    return JobInput(title=title, company="Acme", url=url, posting_location=location,
                    description=description, workplace="remote", **extra)


def test_screening_makes_geography_a_hard_gate_before_scoring():
    excluded = screen(draft("SDET - Poland Remote", "Poland, Maine, United States"))
    assert excluded.status == Result.EXCLUDE and excluded.geography == "excluded"
    assert any(f.rule == geography.OUTSIDE and f.level == Result.EXCLUDE for f in excluded.findings)
    held = screen(draft(location="Remote"))
    assert held.geography == "verify" and not scoring_allowed(held)
    assert any(f.rule == geography.CONFIRM and f.level == Result.REVIEW for f in held.findings)
    eligible = screen(draft(location="United States", texas="allowed"))
    assert eligible.geography == "eligible" and scoring_allowed(eligible)


# Every source reaches screening through the same normalized posting, so each is checked here.
@pytest.mark.parametrize("source, data", [
    ("TheirStack", job_data(ts_job(1, job_title="Software Development Engineer in Test - Poland Remote",
                                   locations=[{"display_name": "Poland, Maine, United States"}],
                                   description="Join our QA team. This is a permanent position."))),
    ("Greenhouse", {"title": "Backend Engineer", "company": "Acme", "location": "Remote - Canada",
                    "description": "Build Python services."}),
    ("Ashby", {"title": "Backend Engineer", "company": "Acme", "location": "Remote (EMEA)", "workplace": "Remote",
               "description": "Build Python services."}),
    ("Lever", {"title": "Backend Engineer", "company": "Acme", "location": "London, England, United Kingdom",
               "description": "Build Python services. Remote."}),
    ("Indeed", {"title": "Backend Engineer (Remote, Poland)", "company": "Acme", "location": "",
                "description": "Build Python services."}),
    ("LinkedIn", {"title": "Backend Engineer", "company": "Acme", "location": "Toronto, Ontario, Canada",
                  "description": ""}),
])
def test_every_source_excludes_foreign_postings_locally(source, data):
    job, _ = normalize_job("https://jobs.example.com/posting/1", data)
    assert screen(job).geography == "excluded", source


def test_ashby_and_greenhouse_board_payloads_keep_the_location_for_validation():
    greenhouse = board_for("https://job-boards.greenhouse.io/acme/jobs/123")
    data = board_data(greenhouse, {"id": 123, "title": "Backend Engineer", "company_name": "Acme",
                                   "content": "Build Python services.", "location": {"name": "Remote - Poland"}})
    assert screen(normalize_job("https://job-boards.greenhouse.io/acme/jobs/123", data)[0]).geography == "excluded"


def finding(url, job, provider="TheirStack · LinkedIn"):
    return Finding(url=url, provider=provider, availability="verified", draft=job)


def test_discovery_archives_foreign_jobs_before_evaluation_and_skips_them_on_rediscovery(tmp_path):
    foreign = ts_job(101, job_title="Software Development Engineer in Test - Poland Remote",
                     locations=[{"display_name": "Poland, Maine, United States"}],
                     description="Join our QA team. Python test frameworks. This is a permanent position.")
    unknown = ts_job(102, job_title="Senior Python Engineer", description="Build Python APIs. Fully remote. "
                                                                         "This is a permanent position.")
    eligible = ts_job(103)
    app = nova(tmp_path, [foreign, unknown, eligible])
    run = app.discovery.run(now=NOW)
    assert run["added"] == 3
    details = run["details"]
    assert details["reasons"].get(geography.OUTSIDE) == 1 and details["location_unverified"] == 1
    jobs = {job.title: job for job in app.store.dashboard()[0] if not job.synthetic}
    # The foreign job left the active list at intake. The held job stays, unscored, for verification.
    assert "Software Development Engineer in Test - Poland Remote" not in jobs
    assert jobs["Senior Python Engineer"].screening.geography == "verify"
    assert app.adapter.calls == 1    # Only the eligible job reached evaluation.
    archived = [job for job in app.store.dashboard(include_archived=True)[0] if "Poland" in job.title]
    assert len(archived) == 1 and archived[0].archived_at and archived[0].screening.geography == "excluded"
    with pytest.raises(EvaluationUnavailable):
        app.discovery.matching.run(jobs["Senior Python Engineer"].id)
    # A later run finds the same posting again: it is recognized as a duplicate and never re-added or scored.
    app.fake.jobs = [foreign]
    again = app.discovery.run(now=NOW + timedelta(hours=1))
    assert again["added"] == 0 and app.adapter.calls == 1
    assert len([job for job in app.store.dashboard(include_archived=True)[0] if "Poland" in job.title]) == 1


def test_outlook_alert_listings_outside_the_us_never_reach_the_dashboard(tmp_path):
    received = NOW - timedelta(hours=1)
    html = ("<html><body>"
            '<a href="https://www.linkedin.com/comm/jobs/view/4500000001/?trk=x">Backend Engineer</a>'
            "<p>Acme · Toronto, Ontario, Canada</p>"
            '<a href="https://www.linkedin.com/comm/jobs/view/4500000002/?trk=y">Python Engineer</a>'
            "<p>Beta · United States</p></body></html>")
    mailbox, _ = outlook_source(tmp_path, [{"id": "m1", "subject": "Your job alert for Python Engineer",
                                            "receivedDateTime": received.isoformat().replace("+00:00", "Z"),
                                            "body": {"contentType": "html", "content": html}}])
    run = mailbox.run(now=NOW)
    assert run["added"] == 2 and run["details"]["reasons"].get(geography.OUTSIDE) == 1
    active = [job.title for job in mailbox.store.dashboard()[0] if not job.synthetic]
    assert active == ["Python Engineer"]


def test_manual_imports_are_screened_for_location(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    job = store.add(draft("Backend Engineer - Canada Remote", "Remote - Canada"))
    # Manual entries are never archived automatically. They are excluded, flagged and hidden by default.
    assert job.screening.status == Result.EXCLUDE and job.screening.geography == "excluded" and not job.archived_at


def stored(store, db, job_id, job, *, discovered=True, state="new", screening=None):
    store.insert(db, job_id, job, discovered=discovered, state=state)
    if screening is not None:   # Simulate a record stored before geography existed.
        db.execute("UPDATE jobs SET screening = ?, archived_at = NULL WHERE id = ?", (screening, job_id))


def test_existing_records_are_reviewed_once_and_protected_records_are_kept_and_flagged(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    legacy = json.dumps({"status": "review", "findings": [
        {"level": "review", "rule": "Confirm Texas eligibility", "excerpt": "Texas eligibility: unknown"}]})
    poland = draft("SDET - Poland Remote", "Poland, Maine, United States")
    with store.connect(write=True) as db:
        stored(store, db, "foreign", poland, screening=legacy)
        stored(store, db, "foreign-saved", draft("SDET - Poland Remote", "Poland, Maine, United States", url="https://jobs.example.com/2"),
               state="saved", screening=legacy)
        stored(store, db, "unknown", draft(location="Remote", url="https://jobs.example.com/3"), screening=legacy)
        stored(store, db, "us", draft(location="United States", url="https://jobs.example.com/4"), screening=legacy)
        db.execute("INSERT INTO decisions (job_id, action, recorded_at, note) VALUES ('foreign-saved', 'save', 'x', 'Keep')")
        db.execute("DELETE FROM settings WHERE key = 'geography_reviewed'")
    report = store.review_geography(now=NOW)
    assert {key: report[key] for key in ("excluded", "verify", "eligible", "archived", "kept_protected")} == {
        "excluded": 2, "verify": 1, "eligible": 1, "archived": 1, "kept_protected": 1}
    with store.connect() as db:
        rows = {row["id"]: row for row in db.execute("SELECT * FROM jobs WHERE synthetic = 0")}
    assert rows["foreign"]["archived_at"] and not rows["foreign-saved"]["archived_at"]
    saved = json.loads(rows["foreign-saved"]["screening"])
    assert saved["status"] == "exclude" and saved["geography"] == "excluded"
    # Only geographic findings change. Earlier findings are kept.
    assert {f["rule"] for f in saved["findings"]} == {"Confirm Texas eligibility", geography.OUTSIDE}
    assert rows["foreign-saved"]["state"] == "saved"
    assert json.loads(rows["unknown"]["screening"])["geography"] == "verify" and not rows["unknown"]["archived_at"]
    # Already reviewed under these rules and settings: nothing to do until either changes.
    assert store.review_geography(now=NOW) is None
    # A review by newer rules is never undone by a Nova process still running older ones.
    with store.connect(write=True) as db:
        db.execute("UPDATE settings SET value = ? WHERE key = 'geography_reviewed'",
                   (f"{geography.VERSION + 1}|United States|Texas",))
    assert store.review_geography(now=NOW) is None
    with store.connect(write=True) as db:
        db.execute("UPDATE settings SET value = ? WHERE key = 'geography_reviewed'", (geography.Place().key,))
    # A job stored without an assessment, such as by an older Nova process still running, is picked up alone.
    with store.connect(write=True) as db:
        stored(store, db, "late", draft("Engineer - Canada Remote", url="https://jobs.example.com/5"), screening=legacy)
    late = store.review_geography(now=NOW)
    assert late["reviewed"] == 1 and late["archived"] == 1
    assert store.review_geography(now=NOW) is None
    with store.connect(write=True) as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('discovery', ?)",
                   (DiscoverySettings(work_country="Canada", work_region="").model_dump_json(),))
    assert store.review_geography(now=NOW)["rules"] == geography.Place(country="Canada", region="").key


def test_discovery_overview_offers_work_locations_and_reports_the_review(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        overview = client.get("/api/discovery").json()
        assert "United States" in overview["work_locations"]["countries"]
        assert "Texas" in overview["work_locations"]["states"]
        assert overview["geography_review"]["rules"] == geography.Place().key
