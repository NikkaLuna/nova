"""Phase 4B.1: TheirStack primary source, strict 48-hour freshness, credits, automatic boards. Offline only."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import freshness
from backend import theirstack
from backend.backup import TABLES, list_backups, verify_backup
from backend.discovery import Discovery, DiscoverySettings
from backend.discovery_web import WebSearch
from backend.evaluation import Matching
from backend.inventory import FactSource, Inventory
from backend.main import create_app
from backend.migrations import CURRENT_VERSION, install_phase_four, install_phase_three, install_phase_two
from backend.posting_extraction import PostingExtractor
from backend.store import Store
from backend.theirstack import TheirStack, TheirStackError
from tests.test_discovery import BODY, CountingAdapter, FixtureFetch, at, posting


def test_persisted_windows_key_works_with_blank_or_stale_process_environment(monkeypatch):
    monkeypatch.setattr(theirstack, "windows_user_key", lambda: "test-user-key")
    assert TheirStack().available()
    monkeypatch.setenv("THEIRSTACK_API_KEY", "test-stale-process-key")
    assert theirstack.api_key() == "test-user-key"
    monkeypatch.setattr(theirstack, "windows_user_key", lambda: "")
    assert theirstack.api_key() == "test-stale-process-key"


NOW = datetime.now(UTC)
TODAY = NOW.date().isoformat()
BOARD_API = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/{}?content=true"
BOARD_FEED = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"


def ts_job(job_id, *, final=None, url=None, posted=TODAY, **extra):
    return {"id": job_id, "job_title": "Python Backend Engineer", "url": url or f"https://www.linkedin.com/jobs/view/{job_id}",
            "final_url": final, "date_posted": posted, "discovered_at": NOW.isoformat(),
            "company_object": {"name": "Acme Health"}, "description": "Build Python APIs. 2+ years of Python. "
            "Fully remote anywhere in the United States. This is a permanent position.",
            "remote": True, "min_annual_salary_usd": 130000, "max_annual_salary_usd": 150000, **extra}


class FakeTheirStack:
    def __init__(self, jobs=(), credits=350, charged=None, error=None):
        self.jobs, self.credits, self.charged, self.error = list(jobs), credits, charged, error
        self.requests = []

    def request(self, method, path, key, body=None):
        self.requests.append((method, path, body))
        if path.endswith("credit-balance"):
            return {"credits_left": self.credits}, {}
        if self.error:
            raise self.error
        excluded = set(body.get("job_id_not") or [])
        page = [job for job in self.jobs if job["id"] not in excluded][:body["limit"]]
        charged = len(page) if self.charged is None else self.charged
        self.credits -= charged
        return {"data": page}, {"x-credits-charged": str(charged), "x-credits-remaining": str(self.credits)}

    def searches(self):
        return [body for method, path, body in self.requests if path == "/v1/jobs/search"]


def nova(tmp_path, jobs=(), routes=None, key="test-key", **settings):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    Inventory(store).ingest([FactSource(id="work", text="Built Python APIs", source_evidence="Synthetic work log",
                                        kind="responsibility", skills=["Python", "APIs"])])
    adapter = CountingAdapter()
    matching = Matching(store, adapter)
    fake = FakeTheirStack(jobs)
    transport = FixtureFetch(routes or {})
    discovery = Discovery(store, matching, PostingExtractor(transport), WebSearch(matching.budget, None),
                          TheirStack(fake, key=key) if key else TheirStack(fake, key=""))
    discovery.configure(DiscoverySettings(theirstack=True, **settings))
    return SimpleNamespace(store=store, discovery=discovery, fake=fake, transport=transport, adapter=adapter)


def test_freshness_evidence_is_conservative():
    now = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
    today = freshness.theirstack({"date_posted": "2026-12-18"})
    assert today.earliest == datetime(2026, 12, 17, 10, 0, tzinfo=UTC)  # 00:00 at UTC+14.
    assert freshness.status(today.earliest, today.latest, now) == "qualified"
    yesterday = freshness.theirstack({"date_posted": "2026-12-17"})
    assert freshness.status(yesterday.earliest, yesterday.latest, now) == "unverified"  # Could be 53 h old.
    old = freshness.theirstack({"date_posted": "2026-12-14"})
    assert freshness.status(old.earliest, old.latest, now) == "stale"
    repost = freshness.theirstack({"date_posted": "2026-12-18", "reposted": True})
    assert repost.earliest is None and freshness.status(repost.earliest, repost.latest, now) == "unverified"
    assert freshness.theirstack({}).earliest is None and freshness.status(None, None, now) == "unverified"
    # Board timestamps can prove a posting is old but never that it is new.
    recent = freshness.board("Greenhouse", {"first_published": "2026-12-18T12:00:00Z", "updated_at": "2026-12-01T00:00:00Z"})
    assert recent.earliest is None and freshness.status(recent.earliest, recent.latest, now) == "unverified"
    ashby_old = freshness.board("Ashby", {"publishedAt": "2026-12-10T12:00:00+00:00"})
    assert freshness.status(ashby_old.earliest, ashby_old.latest, now) == "stale"
    assert freshness.board("Lever", {"createdAt": 1766000000000}).latest is None


def test_theirstack_run_verifies_with_employer_learns_boards_and_skips_stale(tmp_path):
    fresh = ts_job(1, final="https://job-boards.greenhouse.io/acme/jobs/555")
    old = ts_job(2, posted=(NOW - timedelta(days=4)).date().isoformat())
    blurred = ts_job(3, has_blurred_data=True)
    routes = {BOARD_API.format(555): posting(555, "Python Backend Engineer")}
    app = nova(tmp_path, [fresh, old, blurred], routes, credits_per_run=5)
    run = app.discovery.run()
    assert run["added"] == 1 and run["checked"] == 3
    details = run["details"]
    assert details["outdated"] == 1 and details["review"] == 1 and details["outdated_duplicates"] == 0
    assert details["theirstack"]["status"] == "successful"
    assert details["theirstack"]["returned"] == details["theirstack"]["credits_used"] == 3
    assert details["theirstack"]["credits_remaining"] == 347
    body, extra = app.fake.searches()
    assert body["job_title_or"][0] == "Software Engineer" and "Data Engineer" not in body["job_title_or"]
    assert "Back End Engineer" in body["job_title_or"] and "Python" in body["job_description_contains_or"]
    assert "Data Engineer" in extra["job_title_or"] and extra["job_description_pattern_and"] and extra["limit"] == 1
    assert extra["job_id_not"] == [1, 2, 3]  # Never pays twice for a job both searches would return.
    avoided = [re.compile(pattern, re.I) for pattern in body["job_title_pattern_not"]]
    assert any(p.search("Senior BI Engineer") for p in avoided) and any(p.search("Front-End Engineer") for p in avoided)
    assert not any(p.search("Software Engineer, Mobility and JavaScript") for p in avoided)
    assert body["job_country_code_or"] == ["US"]
    assert body["workplace_types_or"] == ["remote"] and body["posted_at_max_age_days"] == 2 and body["limit"] == 4
    assert "job_id_not" not in body and "Built Python APIs" not in json.dumps(body)
    (job,) = [job for job in app.store.dashboard()[0] if not job.synthetic]
    assert job.company == "Test Health"  # The employer's own board copy, not the aggregator's.
    assert str(job.url) == "https://job-boards.greenhouse.io/acme/jobs/555"
    assert app.discovery.freshness()[job.id]["status"] == "qualified"
    with app.store.connect() as db:
        assert [tuple(row) for row in db.execute("SELECT provider, board, company FROM discovery_boards")] == [
            ("Greenhouse", "acme", "Acme Health")]
        stale = db.execute("SELECT job_id, notes FROM discovery_sources WHERE url LIKE '%/2'").fetchone()
        credits = db.execute("SELECT requested, returned, charged, remaining FROM provider_credits").fetchone()
    assert stale["job_id"] is None and "more than 48 hours" in stale["notes"]
    assert tuple(credits) == (4, 3, 3, 347)
    assert any("hid this job's company" in " ".join(item["notes"]) for item in app.discovery.overview()["review"])
    with TestClient(create_app(app.store.path)) as client:
        assert client.get("/api/dashboard").json()["freshness"][job.id]["status"] == "qualified"


def test_incremental_retrieval_never_pays_twice(tmp_path):
    jobs = [ts_job(index) for index in range(1, 8)]
    app = nova(tmp_path, jobs, credits_per_run=3)
    app.discovery.run(now=NOW)
    cooldown = app.discovery.run(now=NOW + timedelta(minutes=30))
    assert cooldown["checked"] == 0  # Within the hour: no call.
    assert cooldown["details"]["theirstack"]["status"] == "cooldown"
    assert cooldown["details"]["theirstack"]["credits_used"] == 0
    app.discovery.run(now=NOW + timedelta(hours=2))
    first, second = app.fake.searches()
    assert second["discovered_at_gte"] == first["discovered_at_gte"]  # A full page keeps the watermark...
    assert second["job_id_not"] == [1, 2, 3]  # ...and excludes what was already paid for.
    app.discovery.run(now=NOW + timedelta(hours=4))
    app.discovery.run(now=NOW + timedelta(hours=6))  # Only job 7 is left: a short page moves the watermark.
    assert app.fake.searches()[2]["job_id_not"] == [1, 2, 3, 4, 5, 6]
    fifth = app.fake.searches()[-1]
    assert fifth["discovered_at_gte"] == (NOW + timedelta(hours=4)).isoformat(timespec="seconds")
    with app.store.connect() as db:
        assert db.execute("SELECT SUM(charged) FROM provider_credits").fetchone()[0] == 7


def test_credit_limits_and_missing_key_stop_before_any_search(tmp_path, monkeypatch):
    monkeypatch.delenv("THEIRSTACK_API_KEY", raising=False)
    capped = nova(tmp_path / "a", [ts_job(1)], monthly_credit_cap=0)
    result = capped.discovery.run()
    assert "this month's limit" in " ".join(result["notices"]) and not capped.fake.requests
    assert result["details"]["theirstack"]["status"] == "budget_limit"
    empty = nova(tmp_path / "b", [ts_job(1)])
    empty.fake.credits = 0
    assert "no credits left" in " ".join(empty.discovery.run()["notices"]) and not empty.fake.searches()
    keyless = nova(tmp_path / "c", [ts_job(1)], key=None)
    result = keyless.discovery.run()
    assert "THEIRSTACK_API_KEY" in " ".join(result["notices"]) and not keyless.fake.requests
    assert result["details"]["theirstack"]["status"] == "error"
    refused = nova(tmp_path / "d", [ts_job(1)])
    refused.fake.error = TheirStackError("TheirStack credits are used up for this period.", 402)
    result = refused.discovery.run()
    assert result["status"] == "partial" and "used up" in " ".join(result["notices"])
    with refused.store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM provider_credits").fetchone()[0] == 0
    small = nova(tmp_path / "e", [ts_job(index) for index in range(1, 9)], credits_per_run=25, monthly_credit_cap=4)
    small.discovery.run()
    assert small.fake.searches()[0]["limit"] == 4  # Never more than the monthly allowance left.


def test_schedule_free_checks_and_daily_provider_slot(tmp_path):
    from backend.discovery_schedule import DiscoverySchedule

    routes = {BOARD_API.format(555): posting(555), BOARD_FEED: {"jobs": [posting(556, first_published=None)]}}
    app = nova(tmp_path, [ts_job(1, final="https://job-boards.greenhouse.io/acme/jobs/555")], routes,
               theirstack_schedule="daily", free_check_hours=1)
    config = app.discovery.settings()
    app.discovery.configure(config.model_copy(update={"automatic": DiscoverySchedule(
        frequency="twice_daily", weekdays=list(range(7)), times=["08:30", "16:30"])}), now=at("2026-12-17T07:00"))
    run = app.discovery.run
    assert run(scheduled=True, now=at("2026-12-17T08:31"))["trigger"] == "morning"
    assert len(app.fake.searches()) == 2 and BOARD_FEED in app.transport.calls  # The new board is polled too.
    hourly = run(scheduled=True, now=at("2026-12-17T09:40"))
    assert hourly["trigger"] == "hourly" and len(app.fake.searches()) == 2  # Free sources only.
    assert hourly["details"]["theirstack"]["status"] == "disabled"
    assert app.discovery.overview()["last_run"]["details"] == hourly["details"]
    assert run(scheduled=True, now=at("2026-12-17T10:00"))["status"] == "up_to_date"
    assert run(scheduled=True, now=at("2026-12-17T16:31"))["trigger"] == "afternoon"
    assert len(app.fake.searches()) == 2  # Daily schedule: no afternoon credits.
    app.discovery.configure(config, now=at("2026-12-18T07:00"))
    assert run(scheduled=True, now=at("2026-12-19T09:15"))["trigger"] == "catch_up"
    assert run(scheduled=True, now=at("2026-12-19T11:00"))["status"] == "up_to_date"  # No hourly checks weekly.


def test_report_preferences_and_api(tmp_path):
    app = nova(tmp_path, [ts_job(1, final="https://job-boards.greenhouse.io/acme/jobs/555"), ts_job(2)],
               {BOARD_API.format(555): posting(555)})
    app.discovery.run()
    report = app.discovery.report()
    (source,) = [item for item in report["sources"] if item["source"] == "TheirStack"]
    assert source["found"] == 2 and source["qualified"] == 2 and source["jobs"] == 2
    assert source["max_latency_hours_median"] is not None and report["credits"]["used_this_month"] == 2
    assert report["boards"] == {"auto": 1, "manual": 0} and report["limitations"]
    with TestClient(create_app(app.store.path)) as client:
        assert client.post("/api/discovery/preferences", json={"roles": ["A"]}).status_code == 422
        confirmed = client.post("/api/discovery/preferences", json={"roles": ["AI Engineer", "ai engineer", "Data Engineer"]})
        assert confirmed.json()["roles"] == ["AI Engineer", "Data Engineer"] and confirmed.json()["preferences_confirmed_at"]
        overview = client.get("/api/discovery").json()
        assert overview["auto_boards"] == 1 and overview["credits"]["used_this_month"] == 2
        assert client.get("/api/discovery/report").status_code == 200


def test_v4_database_upgrades_after_verified_backup(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = Store(path)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
        install_phase_two(db)
        install_phase_three(db)
        install_phase_four(db)
    store.initialize()
    (copy,) = list_backups(path)
    assert copy.reason == "pre-migration-v4" and set(copy.record_counts) == set(TABLES[4])
    verify_backup(path, copy.name)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (CURRENT_VERSION,)
        columns = {row[1] for row in db.execute("PRAGMA table_info(discovery_sources)")}
    assert {"published_earliest", "published_latest", "date_evidence"} <= columns
