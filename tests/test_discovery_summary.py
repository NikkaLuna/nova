import json
from datetime import timedelta

from fastapi.testclient import TestClient

from backend.discovery_summary import OUTDATED_NOTE
from backend.freshness import Evidence
from backend.discovery import Finding
from backend.main import create_app
from backend.screening import JobInput
from backend.store import Store
from tests.test_discovery import at, setup


def test_legacy_audit_recovers_the_december_22_board_breakdown(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    # Reproduce the recorded dispositions from the 10:38 run with synthetic URLs and jobs.
    with store.connect(write=True) as db:
        now = "2026-12-22T16:38:01.227797+00:00"
        db.execute("""INSERT INTO discovery_runs (id, trigger, started_at, status, checked)
                      VALUES (10, 'manual', ?, 'complete', 17)""", (now,))
        for provider, old_only, duplicate_only, both in (("Greenhouse", 10, 1, 2), ("Ashby", 1, 1, 2)):
            outcomes = [(True, False)] * old_only + [(False, True)] * duplicate_only + [(True, True)] * both
            for index, (old, duplicate) in enumerate(outcomes):
                job_id = f"{provider}-{index}"
                url = f"https://example.com/jobs/{job_id}"
                if duplicate:
                    store.insert(db, job_id, JobInput(url=url), first_seen="2026-12-20T16:00:00+00:00")
                db.execute("""INSERT INTO discovery_sources (run_id, url, provider, availability, job_id, notes)
                              VALUES (10, ?, ?, 'verified', ?, ?)""",
                           (url, f"{provider} employer feed", job_id if duplicate else None,
                            json.dumps([OUTDATED_NOTE] if old else [])))
    with TestClient(create_app(store.path)) as client:
        details = client.get("/api/discovery").json()["last_run"]["details"]
        assert (details["outdated"], details["duplicates"], details["outdated_duplicates"]) == (11, 2, 4)
        assert [(item["name"], item["checked"]) for item in details["sources"]] == [
            ("Ashby employer feed", 4), ("Greenhouse employer feed", 13),
        ]
        assert details["theirstack"]["status"] == "not_searched"
        with store.connect(write=True) as db:
            db.execute("UPDATE discovery_runs SET checked = 18 WHERE id = 10")
        incomplete = client.get("/api/discovery").json()["last_run"]["details"]
        assert incomplete["duplicates"] is None and incomplete["sources"][0]["checked"] is None


def test_new_run_records_overlap_and_exclusion_reasons(tmp_path, monkeypatch):
    nova = setup(tmp_path, {})
    now = at("2026-12-22T10:38")
    existing = JobInput(url="https://example.com/jobs/existing")
    excluded = JobInput(url="https://example.com/jobs/excluded", description="Active security clearance is required.")
    nova.store.add(existing)
    evidence = Evidence(now - timedelta(days=4), now - timedelta(days=4))
    findings = [Finding(str(existing.url), "Greenhouse employer feed", "verified", existing, evidence=evidence),
                Finding(str(excluded.url), "Greenhouse employer feed", "verified", excluded)]
    monkeypatch.setattr(nova.discovery, "feed_findings", lambda *args: findings)
    run = nova.discovery.run(now=now)
    assert (run["checked"], run["added"]) == (2, 1)
    assert run["details"]["outdated_duplicates"] == 1
    assert run["details"]["outdated"] == run["details"]["duplicates"] == 0
    assert run["details"]["excluded"] == 1
    assert run["details"]["reasons"]["Security clearance"] == 1
