"""Phase 6: analytics against raw records, privacy scan, off-device backup copies, clean install and full upgrade."""
import sqlite3
import subprocess
from contextlib import closing
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend import privacy, tracking
from backend.backup import BackupError, TABLES, copy_backup, create_backup, list_backups, verify_folder
from backend.main import create_app
from backend.migrations import CURRENT_VERSION
from backend.store import Store
from tests.test_tracking import POSTING


def add(client, **changes):
    response = client.post("/api/jobs", json={**POSTING, "url": None, **changes})
    assert response.status_code == 201
    return response.json()["id"]


def track(client, job_id, *events):
    first, *rest = events
    app = client.post(f"/api/jobs/{job_id}/application", json={"stage": first[0], "occurred_on": str(first[1])}).json()
    for stage, day in rest:
        app = client.post(f"/api/applications/{app['id']}/events", json={"stage": stage, "occurred_on": str(day)}).json()
    return app


def test_analytics_counts_match_raw_records(tmp_path):
    today = tracking.today()
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        interviewed = add(client, title="Python Backend Engineer")
        waiting = add(client, title="Data Analyst", salary_min=None, salary_max=None)
        draft = add(client, title="Applied AI Engineer", salary_min=10_000_000, salary_max=10_500_000)
        track(client, interviewed, ("applied", today - timedelta(days=10)), ("phone_screening", today - timedelta(days=6)))
        track(client, waiting, ("applied", today - timedelta(days=3)))
        track(client, draft, ("resume_prepared", today))
        with closing(sqlite3.connect(tmp_path / "nova.sqlite3")) as db, db:
            db.execute("""INSERT INTO usage VALUES ('a1', 'drafting', 'p1', ?, ?, 9, 4, 0)""",
                       (str(today), str(today)[:7]))
            db.execute("""INSERT INTO provider_credits (provider, recorded_at, central_month, requested, returned,
                charged) VALUES ('TheirStack', ?, ?, 10, 6, 6)""", (f"{today}T12:00:00+00:00", str(today)[:7]))

        report = client.get("/api/analytics").json()
        apps = report["applications"]
        # The TESTING.md case: two applications, one interview and one pending give 1/2 with one pending.
        assert apps["submitted"] == 2 and apps["not_yet_submitted"] == 1
        assert apps["interview_rate"] == {"numerator": 1, "denominator": 2, "pending": 1, "percent": 50}
        assert apps["rejection_rate"]["numerator"] == 0
        assert apps["days_to_first_response"] == {"median": 4, "count": 1, "without_response": 1}
        assert apps["oldest_submission_days"] == 10 and apps["small_sample"]
        assert sum(week["count"] for week in apps["by_week"]) == 2
        postings = report["postings"]
        assert postings["seen"] == 3 and postings["salary_unknown"] == 1  # Sample jobs never count.
        assert {row["label"]: row["count"] for row in postings["salary"]}["Under $110k"] == 1
        assert report["time_saved"]["counts"]["screen_job"] == 3 and report["time_saved"]["minutes"] == 30
        assert report["costs"] == {"openai_cents": 4, "openai_attempts": 1, "openai_unreconciled": 0,
                                   "theirstack_credits": 6, "theirstack_requests": 1}
        assert "Python Backend Engineer" in report["options"]["family"] and report["options"]["source"] == ["Manual entry"]

        family = client.get("/api/analytics", params={"family": "Python Backend Engineer"}).json()
        assert family["applications"]["submitted"] == 1 and family["applications"]["interview_rate"]["percent"] == 100
        old = client.get("/api/analytics", params={"start": str(today - timedelta(days=30)),
                                                   "end": str(today - timedelta(days=5))}).json()
        assert old["applications"]["submitted"] == 1 and old["costs"]["openai_cents"] == 0
        assert client.get("/api/analytics", params={"start": str(today), "end": str(today - timedelta(days=1))}).status_code == 422
        assert client.put("/api/analytics/baselines", json={"screen_job": 20, "resume": 60, "cover_letter": 30,
                                                           "interview_prep": 45}).status_code == 200
        assert client.get("/api/analytics").json()["time_saved"]["minutes"] == 60


def test_analytics_uses_central_days_for_evening_records(tmp_path):
    path = tmp_path / "nova.sqlite3"
    with TestClient(create_app(path)) as client:
        job_id = add(client)
        with closing(sqlite3.connect(path)) as db, db:
            # 7:30 PM Central on December 10 is already December 11 in UTC.
            db.execute("UPDATE jobs SET first_seen = '2026-12-11T01:30:00+00:00' WHERE id = ?", (job_id,))
            db.execute("""INSERT INTO provider_credits (provider, recorded_at, central_month, requested, returned,
                charged) VALUES ('TheirStack', '2026-12-11T01:30:00+00:00', '2026-12', 5, 5, 5)""")

        def on(day):
            report = client.get("/api/analytics", params={"start": day, "end": day}).json()
            return report["postings"]["seen"], report["costs"]["theirstack_credits"]
        assert on("2026-12-10") == (1, 5) and on("2026-12-11") == (0, 0)


def git_repo(path, files):
    path.mkdir()
    for name, data in files.items():
        (path / name).write_bytes(data)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=path, check=True)


def test_privacy_scan_reports_locations_never_secrets(tmp_path, monkeypatch, capsys):
    fake_key = "sk-" + "x" * 30
    monkeypatch.setenv("THEIRSTACK_API_KEY", "ts-secret-value-123")
    clean = tmp_path / "clean"
    git_repo(clean, {"README.md": b"Set THEIRSTACK_API_KEY in PowerShell."})
    data = tmp_path / "data"
    (data / "backups" / "nova-backup-x").mkdir(parents=True)
    (data / "nova-runner.log").write_text("run ok")
    assert privacy.scan(clean, data)["findings"] == []

    leaky = tmp_path / "leaky"
    git_repo(leaky, {"config.py": f"KEY = '{fake_key}'".encode(), "nova.sqlite3": b"db"})
    (data / "backups" / "nova-backup-x" / "nova.sqlite3").write_bytes(b"...ts-secret-value-123...")
    found = privacy.scan(leaky, data)["findings"]
    assert {item["problem"] for item in found} == {"OpenAI-style API key", "a private file type is tracked by Git",
                                                   "the value of THEIRSTACK_API_KEY"}
    report = str(found)
    assert fake_key not in report and "ts-secret-value-123" not in report


def test_backups_copy_to_another_folder_and_verify(tmp_path):
    path = tmp_path / "nova.sqlite3"
    Store(path).initialize()
    info = create_backup(path, "manual")
    elsewhere = tmp_path / "usb"
    elsewhere.mkdir()
    target = copy_backup(path, info.name, elsewhere)
    assert verify_folder(target, info.name).record_counts == info.record_counts
    with pytest.raises(BackupError, match="already exists"):
        copy_backup(path, info.name, elsewhere)
    with pytest.raises(BackupError, match="outside Nova"):
        copy_backup(path, info.name, tmp_path / "backups")
    with pytest.raises(BackupError, match="does not exist"):
        copy_backup(path, info.name, tmp_path / "missing")


def test_clean_install_and_upgrade_from_every_version_keep_records(tmp_path):
    fresh = tmp_path / "fresh.sqlite3"
    Store(fresh).initialize()
    with closing(sqlite3.connect(fresh)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert set(TABLES[CURRENT_VERSION]) <= tables and not list_backups(fresh)  # A new database needs no backup.

    old = tmp_path / "old.sqlite3"
    store = Store(old)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
        db.execute("UPDATE jobs SET state = 'dismissed' WHERE id = 'sample-1'")
    store.initialize()
    (backup,) = list_backups(old)
    assert backup.reason == "pre-migration-v1" and backup.schema_version == 1
    with closing(sqlite3.connect(old)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
        assert db.execute("SELECT state FROM jobs WHERE id = 'sample-1'").fetchone() == ("dismissed",)
    with TestClient(create_app(old)) as client:
        assert client.get("/api/analytics").status_code == 200
        assert client.get("/api/applications").json()["applications"] == []
