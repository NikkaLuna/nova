import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend import backup as backups
from backend.backup import (BackupError, backup_root, create_backup, list_backups, main as backup_cli,
                            restore_backup, sha256, verify_backup)
from backend.main import create_app
from backend.migrations import CURRENT_VERSION
from backend.store import Store


def current_store(path):
    store = Store(path)
    store.initialize()
    return store


def phase_one_store(path):
    store = Store(path)
    with store.connect(write=True) as db:
        store.initialize_phase_one(db)
    return store


def states(store):
    jobs, settings = store.dashboard()
    return {job.id: job.state for job in jobs}, settings["first_name"]


def test_backups_get_unique_names_and_verified_manifests(tmp_path):
    path = tmp_path / "nova.sqlite3"
    current_store(path)
    first, second = create_backup(path), create_backup(path)
    assert first.name != second.name and first.reason == second.reason == "manual"
    assert [item.name for item in list_backups(path)] == [second.name, first.name]
    folder = backup_root(path) / first.name
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == CURRENT_VERSION and manifest["format"] == 2
    assert manifest["files"] == [{"path": "nova.sqlite3", "bytes": (folder / "nova.sqlite3").stat().st_size,
                                  "sha256": sha256(folder / "nova.sqlite3")}]
    assert manifest["record_counts"]["jobs"] == first.record_counts["jobs"] > 0
    assert verify_backup(path, first.name) == first
    # No staging, verification or restore folders are left behind.
    assert sorted(entry.name for entry in backup_root(path).iterdir()) == sorted([first.name, second.name])


def test_verification_detects_tampering_and_mismatched_manifests(tmp_path):
    path = tmp_path / "nova.sqlite3"
    current_store(path)
    corrupted, recount, renamed = create_backup(path), create_backup(path), create_backup(path)
    database = backup_root(path) / corrupted.name / "nova.sqlite3"
    data = bytearray(database.read_bytes())
    data[-10] ^= 0xFF
    database.write_bytes(bytes(data))
    with pytest.raises(BackupError, match="checksum"):
        verify_backup(path, corrupted.name)

    manifest_path = backup_root(path) / recount.name / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["record_counts"]["jobs"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(BackupError, match="record counts"):
        verify_backup(path, recount.name)

    target = renamed.name[:-8] + "0" * 8
    (backup_root(path) / renamed.name).rename(backup_root(path) / target)
    with pytest.raises(BackupError, match="does not match its manifest"):
        verify_backup(path, target)

    for name in ("../nova.sqlite3", "nova-backup-missing", ""):
        with pytest.raises(KeyError):
            verify_backup(path, name)


def test_backup_refuses_corrupt_or_unsupported_databases_without_leaving_files(tmp_path):
    corrupt = tmp_path / "corrupt" / "nova.sqlite3"
    corrupt.parent.mkdir()
    corrupt.write_bytes(b"not a database" * 100)
    with pytest.raises(BackupError):
        create_backup(corrupt)
    assert list(backup_root(corrupt).iterdir()) == []

    future = tmp_path / "future.sqlite3"
    current_store(future)
    with closing(sqlite3.connect(future)) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(BackupError, match="schema version 99"):
        create_backup(future)

    with pytest.raises(BackupError, match="no Nova database"):
        create_backup(tmp_path / "missing.sqlite3")


def test_restore_requires_approval_and_preserves_current_data(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = current_store(path)
    store.decide("sample-1", "save", "Before backup")
    snapshot = create_backup(path)
    store.decide("sample-2", "dismiss", "After backup")
    store.set_preferences({"first_name": "Taylor"})
    later = states(store)

    before = sha256(path)
    with pytest.raises(BackupError, match="approval"):
        restore_backup(path, snapshot.name, approved=False)
    assert sha256(path) == before and len(list_backups(path)) == 1

    result = restore_backup(path, snapshot.name, approved=True)
    restored_states, name = states(Store(path))
    assert restored_states["sample-1"] == "saved" and restored_states["sample-2"] != "dismissed"
    assert name == "Andrea"
    safety = verify_backup(path, result["previous_data"])
    assert safety.reason == "pre-restore"
    # The pre-restore backup holds the data that the restore replaced.
    restore_backup(path, safety.name, approved=True)
    assert states(Store(path)) == later
    # The original backup is still intact after being restored from.
    assert verify_backup(path, snapshot.name) == snapshot


def test_restore_refuses_a_damaged_backup_without_touching_live_data(tmp_path):
    path = tmp_path / "nova.sqlite3"
    current_store(path)
    damaged = create_backup(path)
    (backup_root(path) / damaged.name / "nova.sqlite3").write_bytes(b"damaged")
    before = sha256(path)
    with pytest.raises(BackupError):
        restore_backup(path, damaged.name, approved=True)
    assert sha256(path) == before
    assert [item.name for item in list_backups(path)] == [damaged.name]


def test_restore_over_unreadable_or_missing_database(tmp_path):
    path = tmp_path / "nova.sqlite3"
    store = current_store(path)
    store.decide("sample-1", "save", "")
    snapshot = create_backup(path)
    damaged = b"not a database" * 100
    path.write_bytes(damaged)
    result = restore_backup(path, snapshot.name, approved=True)
    assert result["previous_data"].startswith("nova-preserved-")
    assert (backup_root(path) / result["previous_data"] / "nova.sqlite3").read_bytes() == damaged
    assert states(Store(path))[0]["sample-1"] == "saved"

    path.unlink()
    assert restore_backup(path, snapshot.name, approved=True)["previous_data"] is None
    assert states(Store(path))[0]["sample-1"] == "saved"


def test_restored_older_schema_upgrades_after_a_new_premigration_backup(tmp_path):
    path = tmp_path / "nova.sqlite3"
    legacy = phase_one_store(path)
    with legacy.connect(write=True) as db:
        db.execute("UPDATE jobs SET state = 'saved' WHERE id = 'sample-1'")
    # A copy left by the earlier upgrade routine must survive untouched.
    legacy_copy = path.with_name("nova.sqlite3.v1.bak")
    legacy_copy.write_bytes(b"earlier migration copy")
    old = create_backup(path, "phase one")
    assert old.schema_version == 1 and old.reason == "phase-one"

    upgraded = current_store(path)
    upgraded.decide("sample-2", "dismiss", "")
    restore_backup(path, old.name, approved=True)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
    current_store(path)
    assert states(Store(path))[0]["sample-1"] == "saved"
    migrations = [item for item in list_backups(path) if item.reason == "pre-migration-v1"]
    assert len(migrations) == 2 and len({item.name for item in migrations}) == 2
    for item in list_backups(path):
        verify_backup(path, item.name)
    assert legacy_copy.read_bytes() == b"earlier migration copy"


def test_failed_premigration_backup_blocks_the_upgrade(tmp_path, monkeypatch):
    path = tmp_path / "nova.sqlite3"
    phase_one_store(path)

    def refuse(*_args, **_kwargs):
        raise BackupError("simulated disk failure")

    monkeypatch.setattr("backend.store.create_backup", refuse)
    with pytest.raises(BackupError):
        Store(path).initialize()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        assert db.execute("SELECT name FROM sqlite_master WHERE name = 'facts'").fetchone() is None


def test_api_creates_lists_and_verifies_but_never_restores(tmp_path):
    database = tmp_path / "nova.sqlite3"
    with TestClient(create_app(database)) as client:
        assert client.get("/api/backups").json() == []
        created = client.post("/api/backups")
        assert created.status_code == 201
        name = created.json()["name"]
        assert [item["name"] for item in client.get("/api/backups").json()] == [name]
        assert client.post(f"/api/backups/{name}/verify").json()["name"] == name
        assert client.post("/api/backups/nova-backup-unknown/verify").status_code == 404
        assert client.post(f"/api/backups/{name}/restore").status_code in {404, 405}
        (backup_root(database) / name / "nova.sqlite3").write_bytes(b"damaged")
        failed = client.post(f"/api/backups/{name}/verify")
        assert failed.status_code == 409 and "checksum" in failed.json()["detail"]


def test_command_line_restore_needs_the_approval_flag(tmp_path, monkeypatch, capsys):
    path = tmp_path / "nova.sqlite3"
    store = current_store(path)
    monkeypatch.setenv("NOVA_DB_PATH", str(path))
    assert backup_cli(["create"]) == 0
    name = list_backups(path)[0].name
    store.decide("sample-1", "dismiss", "")
    assert backup_cli(["restore", name]) == 1
    assert "approval" in capsys.readouterr().err
    assert states(store)[0]["sample-1"] == "dismissed"
    assert backup_cli(["restore", name, "--approve"]) == 0
    assert states(store)[0]["sample-1"] != "dismissed"
    assert backup_cli(["verify", "nova-backup-unknown"]) == 2
    assert backup_cli(["list"]) == 0


def test_backup_names_never_collide_even_when_generated_together(tmp_path, monkeypatch):
    path = tmp_path / "nova.sqlite3"
    current_store(path)
    monkeypatch.setattr(backups, "stamp", lambda _now: "20261218T000000000000Z")
    names = {create_backup(path).name for _ in range(5)}
    assert len(names) == 5
