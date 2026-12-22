from fastapi.testclient import TestClient

from backend.backup import list_backups, verify_backup
from backend.main import create_app
from backend.screening import JobInput
from backend.store import Store, timestamp


def test_new_installation_starts_empty_on_every_launch(tmp_path, monkeypatch):
    monkeypatch.setattr(Store, "seed_test_jobs", False)
    path = tmp_path / "nova.sqlite3"
    for _ in range(2):
        with TestClient(create_app(path)) as client:
            assert client.get("/api/dashboard").json()["jobs"] == []


def test_upgrade_removes_only_confirmed_samples_after_verified_backup(tmp_path, monkeypatch):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    saved = store.add(JobInput(title="Engineer", company="Genuine Employer", description="Build software."))
    discovered = JobInput(title="Developer", company="Another Employer", description="Maintain software.")
    now = timestamp()
    with store.connect(write=True) as db:
        db.execute("DROP TABLE outlook_processed")
        db.execute("DROP TABLE interview_workspaces")
        db.execute("ALTER TABLE discovery_runs DROP COLUMN summary")
        db.execute("PRAGMA user_version = 8")
        sample_id = db.execute("SELECT id FROM jobs WHERE synthetic = 1").fetchone()[0]
        db.execute("UPDATE jobs SET state = 'saved' WHERE id IN (?, ?)", (saved.id, sample_id))
        db.executemany("INSERT INTO decisions (job_id, action, recorded_at, note) VALUES (?, 'save', ?, ?)",
                       [(sample_id, now, "Sample decision"), (saved.id, now, "Keep this note")])
        store.insert(db, "discovered", discovered, discovered=True)
        db.execute("""INSERT INTO applications (id, job_id, created_at, posting_snapshot, notes, updated_at)
                      VALUES ('application', ?, ?, '{}', 'Keep application history', ?)""", (saved.id, now, now))
        before = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
        settings = db.execute("SELECT * FROM settings ORDER BY key").fetchall()

    monkeypatch.setattr(Store, "seed_test_jobs", False)
    assert store.initialize() == before - 2
    assert store.initialize() == 0
    backup, = list_backups(store.path)
    assert backup.reason == "pre-migration-v8"
    assert verify_backup(store.path, backup.name).record_counts["jobs"] == before
    jobs, _ = store.dashboard()
    assert {job.id for job in jobs} == {saved.id, "discovered"}
    assert next(job for job in jobs if job.id == saved.id).history[0].note == "Keep this note"
    with store.connect() as db:
        assert db.execute("SELECT notes FROM applications").fetchone()[0] == "Keep application history"
        assert db.execute("SELECT * FROM settings ORDER BY key").fetchall() == settings
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
