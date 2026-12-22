import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from backend.backup import list_backups, verify_backup
from backend.discovery import Discovery, DiscoverySettings, Feed, Finding
from backend.discovery_schedule import DiscoverySchedule
from backend.freshness import Evidence
from backend.main import create_app
from backend.migrations import (install_phase_five, install_phase_four, install_phase_four_b, install_phase_three,
                                install_phase_two)
from backend.screening import JobInput
from backend.store import Store
from backend.tracking import StageChange, Tracking, today
from tests.test_discovery import at


def posting(number):
    return JobInput(title=f"Python Engineer {number}", company="Fixture",
                    url=f"https://example.invalid/jobs/{number}", description="Build Python APIs.")


def add_discovered(discovery, number, now, run_id=1, evidence=None):
    job = posting(number)
    with discovery.store.connect(write=True) as db:
        db.execute("""INSERT OR IGNORE INTO discovery_runs(id, trigger, started_at, status)
                    VALUES (?, 'manual', ?, 'complete')""", (run_id, now.isoformat()))
    return discovery.record(run_id, Finding(str(job.url), "TheirStack", "verified", job,
                                            evidence=evidence or Evidence(), provider_job_id=number), now=now)


def test_schedule_settings_support_central_custom_days_and_skip_interrupted_slot(tmp_path):
    now = at("2027-03-13T08:31")
    store = Store(tmp_path / "nova.sqlite3")
    config = {"frequency": "daily", "weekdays": [1, 4], "times": ["11:10"]}
    with TestClient(create_app(store.path)) as client:
        initial = client.get("/api/discovery").json()
        assert initial["settings"]["automatic"] == {"frequency": "weekly", "weekdays": [5], "times": ["08:30"]}
        assert initial["next_run_at"] and initial["settings"]["expire_unsaved_days"] == 3
        assert client.put("/api/discovery/settings", json={**initial["settings"], "automatic": config}).status_code == 200
        assert client.get("/api/discovery").json()["settings"]["automatic"] == config
        bad = {**config, "frequency": "twice_daily", "times": ["11:10", "11:10"]}
        assert client.put("/api/discovery/settings", json={"automatic": bad}).status_code == 422
    assert next(DiscoverySchedule.model_validate(config).slots(now, future=True)) == at("2027-03-16T11:10")
    assert next(DiscoverySchedule(weekdays=[6], times=["02:30"]).slots(now, future=True)) == at("2027-03-14T03:30")
    with store.connect(write=True) as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('discovery_schedule_since', ?)", (at("2027-03-15T06:00").isoformat(),))
        db.execute("""INSERT INTO discovery_runs(slot, trigger, started_at, status)
                    VALUES ('2027-03-16T11:10:00-05:00', 'morning', ?, 'running')""", (at("2027-03-16T11:10").isoformat(),))
    runner = Discovery(store)
    runner.configure(runner.settings().model_copy(update={"theirstack": True}))
    assert runner.run(scheduled=True, now=at("2027-03-16T11:11"))["status"] == "up_to_date"
    with store.connect() as db:
        assert db.execute("SELECT status FROM discovery_runs").fetchone()[0] == "interrupted"
        assert not db.execute("SELECT * FROM provider_credits").fetchall()


def test_cleanup_preserves_history_protected_and_manual_jobs(tmp_path, monkeypatch):
    path = tmp_path / "nova.sqlite3"
    store = Store(path)
    store.initialize()
    discovery = Discovery(store)
    now = datetime.now(UTC).replace(microsecond=0)
    old = now - timedelta(days=3)
    jobs = [add_discovered(discovery, number, old if number != 2 else old + timedelta(seconds=1))[0]
            for number in range(1, 9)]
    manual = store.add(posting(9))
    store.decide(jobs[2].id, "save", "")
    store.decide(jobs[3].id, "dismiss", "My personal note")
    applications = Tracking(store)
    applications.start(jobs[6].id, StageChange(stage="applied", occurred_on=today()))
    prep = applications.start(jobs[7].id, StageChange(stage="saved", occurred_on=today()))
    applications.save_prep(prep["id"], {"notes": "Fixture"}, "local")
    with store.connect(write=True) as db:
        db.execute("UPDATE jobs SET first_seen = ? WHERE id = ?", (old.isoformat(), manual.id))
        db.execute("INSERT INTO templates VALUES ('t', 'fixture.docx', 'fixture', 'fixture.docx', 1, '{}', 1, ?)", (old.isoformat(),))
        db.execute("INSERT INTO documents VALUES ('draft', ?, 'cover_letter', 't', ?)", (jobs[4].id, old.isoformat()))
    config = discovery.settings()
    discovery.configure(config.model_copy(update={"expire_unsaved_days": 0}))
    assert discovery.cleanup(now=now) == 0
    discovery.configure(config)
    assert discovery.cleanup(now=now) == 2
    assert discovery.cleanup(now=now) == 0
    assert {j.id for j in store.dashboard()[0] if not j.synthetic} == {manual.id, *(j.id for j in jobs[1:5]),
                                                                     jobs[6].id, jobs[7].id}
    assert len([j for j in store.dashboard(include_archived=True)[0] if not j.synthetic]) == 9
    assert discovery.archived_link(str(jobs[0].url) + "?utm_source=repeat")
    assert add_discovered(discovery, 1, now, run_id=2) == (None, False)
    assert store.add(posting(1)).id == jobs[0].id  # Intentional manual intake revives the existing record.
    monkeypatch.setattr("backend.main.CLEANUP_INTERVAL", 0.02)
    # Post-start cleanup remains independent of providers and the automatic schedule.
    with TestClient(create_app(path)) as client:
        extra, _ = add_discovered(discovery, 10, old - timedelta(days=1))
        for _ in range(100):
            if discovery.archived_link(str(extra.url)):
                break
            time.sleep(0.02)
        assert discovery.archived_link(str(extra.url))
        assert all(job["id"] != extra.id for job in client.get("/api/dashboard").json()["jobs"])
        assert extra.id not in client.get("/api/dashboard").json()["freshness"]
        assert client.get("/api/analytics").json()["postings"]["seen"] == 10


def test_v6_upgrade_keeps_mixed_legacy_rows_and_backups(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = Store(path)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
        for migrate in (install_phase_two, install_phase_three, install_phase_four, install_phase_four_b, install_phase_five):
            migrate(db)
        store.insert(db, "legacy", posting(1), first_seen="2020-01-01T00:00:00+00:00")
    store.initialize()
    (backup,) = list_backups(path)
    assert backup.schema_version == 6 and verify_backup(path, backup.name).problem is None
    assert Discovery(store).cleanup() == 0
    assert any(job.id == "legacy" for job in store.dashboard()[0])


def test_rediscovery_does_not_extend_expiration_and_startup_sweeps(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    discovery = Discovery(store)
    original_time = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)
    original, added = add_discovered(discovery, 11, original_time)
    assert added

    # Refresh the body and the source's verification time just before expiry.
    refreshed_at = original_time + timedelta(days=3, seconds=-1)
    draft = posting(11).model_copy(update={"description": "Build and maintain Python APIs.", "verified_at": refreshed_at})
    with store.connect(write=True) as db:
        db.execute("UPDATE jobs SET snapshot = json_set(snapshot, '$.verified_at', ?) WHERE id = ?",
                   (original_time.isoformat(), original.id))
        db.execute("INSERT INTO discovery_runs(id, trigger, started_at, status) VALUES (2, 'manual', ?, 'complete')",
                   (refreshed_at.isoformat(),))
    refreshed, added = discovery.record(2, Finding(str(draft.url), "TheirStack", "verified", draft), now=refreshed_at)
    assert not added and refreshed.id == original.id
    assert refreshed.description == draft.description and refreshed.verified_at == refreshed_at
    assert refreshed.first_seen == original.first_seen
    assert discovery.cleanup(now=refreshed_at) == 0

    with TestClient(create_app(store.path)) as client:
        assert all(job["id"] != original.id for job in client.get("/api/dashboard").json()["jobs"])
    assert discovery.archived_link(str(original.url))


def test_publication_expiration_uses_the_same_proof_as_dashboard(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    discovery = Discovery(store)
    now = datetime.now(UTC).replace(microsecond=0)
    entry = now - timedelta(hours=12)
    stale = now - timedelta(hours=49)
    boundary = now - timedelta(hours=48)

    older, _ = add_discovered(discovery, 21, entry, evidence=Evidence(latest=stale))
    exactly_48, _ = add_discovered(discovery, 22, entry, evidence=Evidence(boundary, boundary))
    unknown, _ = add_discovered(discovery, 23, entry)
    conflicting, _ = add_discovered(discovery, 24, entry, evidence=Evidence(latest=stale))
    add_discovered(discovery, 24, now, run_id=2, evidence=Evidence(earliest=entry))
    saved, _ = add_discovered(discovery, 25, entry, evidence=Evidence(latest=stale))
    store.decide(saved.id, "save", "")
    prep, _ = add_discovered(discovery, 26, entry, evidence=Evidence(latest=stale))
    with store.connect(write=True) as db:
        db.execute("INSERT INTO interview_workspaces (job_id, notes) VALUES (?, 'Practice notes')", (prep.id,))
    manual = store.add(posting(27))
    add_discovered(discovery, 27, entry, evidence=Evidence(latest=stale))
    stale_on_rediscovery, _ = add_discovered(discovery, 28, entry, evidence=Evidence(latest=stale))
    add_discovered(discovery, 28, now, run_id=2)  # A newer observation has no evidence of a new original date.

    labels = discovery.freshness(now)
    assert labels[older.id]["status"] == labels[stale_on_rediscovery.id]["status"] == "stale"
    assert labels[unknown.id]["status"] == labels[conflicting.id]["status"] == "unverified"
    assert labels[exactly_48.id]["status"] == "qualified"
    discovery.configure(discovery.settings().model_copy(update={"expire_unsaved_days": 0}))
    assert discovery.cleanup(now=now) == 2  # The posting-age limit is independent of the configurable timer.
    assert discovery.cleanup(now=now) == 0
    assert {job.id for job in store.dashboard()[0] if not job.synthetic} == {
        exactly_48.id, unknown.id, conflicting.id, saved.id, prep.id, manual.id,
    }
    assert add_discovered(discovery, 21, now, run_id=2) == (None, False)
    assert discovery.archived_link(str(older.url))
    discovery.configure(discovery.settings().model_copy(update={"expire_unsaved_days": 3}))
    assert discovery.cleanup(now=entry + timedelta(hours=72)) == 3
    with store.connect() as db:
        assert not db.execute("SELECT * FROM provider_credits").fetchall()
        assert not db.execute("SELECT * FROM usage").fetchall()


def test_discovery_sweeps_outdated_duplicates_before_evaluation(tmp_path, monkeypatch):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    discovery = Discovery(store)
    discovery.configure(DiscoverySettings(feeds=[Feed(board="fixture")]))
    now = datetime.now(UTC).replace(microsecond=0)
    old, _ = add_discovered(discovery, 31, now - timedelta(hours=6),
                            evidence=Evidence(latest=now - timedelta(hours=51)))
    incoming = posting(31)
    monkeypatch.setattr(discovery, "feed_findings", lambda *_: [Finding(str(incoming.url), "Greenhouse employer feed",
                                                                       "verified", incoming)])
    evaluated = []
    monkeypatch.setattr(discovery.matching, "evaluate_saved", evaluated.extend)
    result = discovery.run(now=now)
    assert result["status"] == "complete" and result["checked"] == 1 and result["added"] == 0
    assert discovery.archived_link(str(old.url)) and not evaluated
    assert all(job.id != old.id for job in store.dashboard()[0])


def test_upgrade_recovers_audited_legacy_intake_and_keeps_ambiguous_manual_jobs(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    old = datetime.now(UTC).replace(microsecond=0) - timedelta(days=4)
    with store.connect(write=True) as db:
        db.execute("DROP TABLE outlook_processed")
        db.execute("PRAGMA user_version = 11")
        for run_id in (1, 2, 3):
            start = old + timedelta(minutes=run_id)
            db.execute("""INSERT INTO discovery_runs (id, trigger, status, started_at, finished_at, added, checked)
                          VALUES (?, 'manual', 'complete', ?, ?, 1, 1)""",
                       (run_id, start.isoformat(), (start + timedelta(seconds=30)).isoformat()))
            job = posting(run_id)
            store.insert(db, f"candidate-{run_id}", job, first_seen=(start + timedelta(seconds=5)).isoformat())
            url = str(job.url if run_id != 3 else posting(999).url)
            db.execute("""INSERT INTO discovery_sources (run_id, url, provider, job_id, availability, notes)
                          VALUES (?, ?, 'TheirStack', ?, 'verified', '[]')""",
                       (run_id, url, f"candidate-{run_id}"))
            if run_id == 2:
                store.insert(db, "manual", posting(100), first_seen=(start + timedelta(seconds=7)).isoformat())
    with TestClient(create_app(store.path)) as client:
        active = {job["id"] for job in client.get("/api/dashboard").json()["jobs"] if not job["synthetic"]}
    assert active == {"candidate-2", "candidate-3", "manual"}
    with store.connect() as db:
        assert db.execute("SELECT id FROM jobs WHERE discovered = 1").fetchone()[0] == "candidate-1"
        assert db.execute("SELECT archived_at FROM jobs WHERE id = 'candidate-1'").fetchone()[0]
    (backup,) = list_backups(store.path)
    assert verify_backup(store.path, backup.name).schema_version == 11
