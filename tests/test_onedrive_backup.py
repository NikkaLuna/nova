"""Secondary OneDrive backup copies, against an in-memory stand-in for Microsoft Graph (no network)."""
import hashlib
import json
import zipfile
from datetime import UTC, datetime, timedelta
from urllib.parse import unquote, urlsplit

import pytest

from backend import onedrive_backup, outlook_graph
from backend.backup import backup_root, create_backup, folder_for, list_backups, restore_backup, sha256, stamp
from backend.onedrive_backup import (DRIVE, OneDriveBackup, OneDriveError, OneDriveSettings, created_from, extract,
                                     scheduled_name)
from backend.outlook import put
from backend.store import Store

FOLDER = "Nova Backups"


class FakeAuth:
    def __init__(self):
        self.connected = True

    def status(self):
        return {"status": "cached" if self.connected else "disconnected", "error": None, "dependencies": True}

    def token(self, settings, force_refresh=False):
        if not self.connected:
            raise outlook_graph.OutlookAuthError("not connected")
        return "fixture-token"

    def connect(self, settings):
        self.connected = True

    def disconnect(self):
        self.connected = False


class FakeDrive:
    """Just enough of Graph's app-folder API: quota, list, metadata, upload, download and delete."""

    def __init__(self, remaining=5_000_000_000):
        self.files: dict[str, bytes] = {}
        self.remaining = remaining
        self.online = True
        self.corrupt_downloads = False
        self.calls = []

    def send(self, method, url, token=None, data=None, content_type=None, limit=None):
        self.calls.append((method, url))
        if not self.online:
            raise OneDriveError("OneDrive is unreachable. Nova will copy the backup when it is available again.")
        if token is None:
            name = unquote(urlsplit(url).path.rsplit("/", 1)[1])
            body = self.files[name]
            return 200, (b"x" + body[1:] if self.corrupt_downloads else body)
        assert token == "fixture-token"
        if url.startswith(f"{DRIVE}?") or url == DRIVE:
            return 403, b'{"error": {"code": "accessDenied"}}'      # As in Graph: app-folder access cannot read /me/drive.
        if url == f"{DRIVE}/special/approot?$select=parentReference":
            return 200, json.dumps({"parentReference": {"driveId": "fixture1d2e3f", "path": "/drive/root:/Apps"}}).encode()
        if url == "https://graph.microsoft.com/v1.0/drives/fixture1d2e3f?$select=quota":
            return 200, json.dumps({"quota": {"total": 5_000_000_000, "used": 1, "remaining": self.remaining,
                                              "state": "normal"}}).encode()
        assert url.startswith(DRIVE)
        if method == "DELETE":
            self.files.pop(unquote(url.rsplit("/", 1)[1]), None)
            return 204, b""
        path = unquote(urlsplit(url).path).split("/special/approot:/", 1)[1]
        if path.endswith(":/children"):
            if not self.files:
                return 404, b"{}"
            return 200, json.dumps({"value": [{"id": name, "name": name, "size": len(body)}
                                              for name, body in self.files.items()]}).encode()
        if path.endswith(":/content"):
            name = path.removesuffix(":/content").split("/", 1)[1]
            if name in self.files:
                return 409, b"{}"
            self.files[name] = data
            self.remaining -= len(data)
            return 201, json.dumps({"id": name, "name": name, "size": len(data)}).encode()
        if path == FOLDER:
            return 200, json.dumps({"name": FOLDER, "webUrl": "https://onedrive.live.com/fixture",
                                    "parentReference": {"path": "/drive/root:/Apps/Nova"}}).encode()
        name = path.split("/", 1)[1]
        if name not in self.files:
            return 404, b"{}"
        return 200, json.dumps({"id": name, "name": name, "size": len(self.files[name]),
                                "@microsoft.graph.downloadUrl": f"https://public.files.1drv.com/{name}"}).encode()

    def network_calls(self):
        return len(self.calls)


def setup(tmp_path, remaining=5_000_000_000):
    store = Store(tmp_path / "live" / "nova.sqlite3")
    store.path.parent.mkdir()
    store.initialize()
    with store.connect(write=True) as db:
        put(db, "outlook_discovery", json.dumps({"enabled": True, "mailbox": "nova.alerts@example.com",
                                                  "client_id": "3a1427ca-dfbd-4b95-a7bf-da9c125d966d"}))
    drive = FakeDrive(remaining)
    copies = OneDriveBackup(store, FakeAuth(), drive)
    return store, drive, copies


def zip_name(backup):
    return f"{backup.name}.zip"


def test_permissions_stay_narrow_and_separate():
    assert onedrive_backup.SCOPES == ["https://graph.microsoft.com/Files.ReadWrite.AppFolder"]
    assert outlook_graph.SCOPES == ["https://graph.microsoft.com/Mail.Read"]       # The mailbox stays read-only.
    from pathlib import Path
    mail = outlook_graph.OutlookAuth(Path("x/nova.sqlite3"))
    files = outlook_graph.OutlookAuth(Path("x/nova.sqlite3"), name="onedrive", scopes=onedrive_backup.SCOPES)
    assert mail.path.name == "nova-outlook.dpapi" and files.path.name == "nova-onedrive.dpapi"
    assert mail.scopes == outlook_graph.SCOPES and files.scopes == onedrive_backup.SCOPES
    for url in ("https://graph.microsoft.com/v1.0/me/messages", "https://graph.microsoft.com/v1.0/drives/abc",
                "https://graph.microsoft.com/v1.0/drives/abc/root/children",
                "https://graph.microsoft.com/v1.0/drives/abc?$select=quota&x=1"):
        with pytest.raises(OneDriveError, match="app folder"):
            onedrive_backup.GraphDrive().send("GET", url, "token")
    assert onedrive_backup.QUOTA.fullmatch("https://graph.microsoft.com/v1.0/drives/abc123?$select=quota")


def test_verified_backup_is_copied_checked_on_onedrive_and_never_duplicated(tmp_path):
    store, drive, copies = setup(tmp_path)
    assert copies.sync() == {"status": "disabled", "copied": []} and drive.network_calls() == 0
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    backup = create_backup(store.path, "scheduled")
    manual = create_backup(store.path, "manual")
    result = copies.sync()
    assert result["status"] == "complete" and result["copied"] == [backup.name]
    assert set(drive.files) == {zip_name(backup)}                    # Manual backups are not uploaded.
    stored = drive.files[zip_name(backup)]
    record = copies.uploaded()[backup.name]
    assert record["sha256"] == hashlib.sha256(stored).hexdigest() and record["bytes"] == len(stored)
    assert any(method == "GET" and "1drv.com" in url for method, url in drive.calls)   # Read back from OneDrive.
    status = copies.overview()
    assert status["status"]["synced"] is True and status["status"]["last_backup"] == backup.name
    assert status["destination"] == "OneDrive · nova.alerts@example.com · /Apps/Nova/Nova Backups"
    assert status["status"]["folder_url"] == "https://onedrive.live.com/fixture" and status["pending"] == 0

    # Nothing pending: no network call and no second copy.
    before = drive.network_calls()
    assert copies.sync()["status"] == "up_to_date" and drive.network_calls() == before
    assert copies.sync(manual=True)["copied"] == [] and len(drive.files) == 1
    assert {item.name for item in list_backups(store.path)} == {backup.name, manual.name}


def test_only_manifest_files_are_uploaded_and_fetch_restores_in_isolation(tmp_path):
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    backup = create_backup(store.path, "scheduled")
    # A stray file in the backup folder (for example a token cache copied there by mistake) is never uploaded.
    (folder_for(store.path, backup.name) / "nova-outlook.dpapi").write_bytes(b"secret")
    copies.sync()
    with zipfile.ZipFile(__import__("io").BytesIO(drive.files[zip_name(backup)])) as bundle:
        members = set(bundle.namelist())
    assert f"{backup.name}/nova-outlook.dpapi" not in members
    assert {f"{backup.name}/manifest.json", f"{backup.name}/nova.sqlite3"} <= members

    live_checksum = sha256(store.path)
    scratch = tmp_path / "scratch"
    restored_db = scratch / "nova.sqlite3"
    fetched = copies.fetch(backup.name, backup_root(restored_db))
    assert fetched == backup_root(restored_db) / backup.name
    result = restore_backup(restored_db, backup.name, approved=True)
    assert result["record_counts"] == backup.record_counts and result["previous_data"] is None
    assert sha256(store.path) == live_checksum                         # Live data unchanged.
    with pytest.raises(Exception, match="already exists"):
        copies.fetch(backup.name, backup_root(restored_db))


def test_unverified_backup_is_never_copied_and_failure_is_reported(tmp_path):
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    backup = create_backup(store.path, "scheduled")
    database = folder_for(store.path, backup.name) / "nova.sqlite3"
    database.write_bytes(database.read_bytes() + b"tampered")
    result = copies.sync()
    assert result["status"] == "failed" and "checksum" in result["error"] and drive.files == {}
    assert copies.overview()["status"]["error"] and copies.uploaded() == {}


def test_offline_copy_waits_and_is_recovered_once_onedrive_returns(tmp_path):
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    backup = create_backup(store.path, "scheduled")
    drive.online = False
    failed = copies.sync()
    assert failed["status"] == "failed" and "unreachable" in failed["error"]
    assert copies.overview()["pending"] == 1 and copies.overview()["status"]["synced"] is False
    drive.online = True
    assert copies.sync()["copied"] == [backup.name]
    assert copies.overview()["pending"] == 0 and copies.overview()["status"]["error"] is None

    # A copy deleted from OneDrive by hand is copied again while its local backup is retained.
    drive.files.clear()
    assert copies.sync(manual=True)["copied"] == [backup.name] and zip_name(backup) in drive.files


def test_a_copy_that_does_not_match_on_onedrive_is_not_counted(tmp_path):
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    backup = create_backup(store.path, "scheduled")
    drive.corrupt_downloads = True
    result = copies.sync()
    assert result["status"] == "failed" and "did not match" in result["error"] and copies.uploaded() == {}
    drive.corrupt_downloads = False
    assert copies.sync()["copied"] == [backup.name]                     # The mismatched upload is replaced.
    assert len(drive.files) == 1


def test_storage_is_checked_before_enabling_and_before_each_copy(tmp_path):
    store, drive, copies = setup(tmp_path, remaining=30_000_000)
    create_backup(store.path, "manual")
    with pytest.raises(OneDriveError, match="Automatic copying stays off"):
        copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    assert copies.settings().enabled is False
    drive.remaining = 5_000_000_000
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    create_backup(store.path, "scheduled")
    drive.remaining = 1_000
    result = copies.sync()
    assert result["status"] == "failed" and "storage" in result["error"] and drive.files == {}


def test_rotation_keeps_30_daily_4_weekly_12_monthly_and_never_touches_other_files(tmp_path):
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    start = datetime.now(UTC) - timedelta(days=400)
    names = [f"nova-backup-{stamp(start + timedelta(days=index))}-scheduled-{index:08x}" for index in range(399)]
    for name in names:
        drive.files[f"{name}.zip"] = b"old"
    drive.files["nova-backup-20260101T000000000000Z-manual-0000abcd.zip"] = b"manual"
    drive.files["notes.txt"] = b"owner file"
    copies.save(onedrive_backup.UPLOADED, {name: {"sha256": "x", "bytes": 3} for name in names})
    backup = create_backup(store.path, "scheduled")
    result = copies.sync()
    assert result["status"] == "complete" and result["copied"] == [backup.name]
    kept = [name for name in drive.files if scheduled_name(name.removesuffix(".zip"))]
    assert len(kept) <= 46 and f"{backup.name}.zip" in kept
    assert all(f"{name}.zip" in drive.files for name in names[-29:])  # The newest 29 days plus today.
    assert drive.files["notes.txt"] == b"owner file"
    assert "nova-backup-20260101T000000000000Z-manual-0000abcd.zip" in drive.files
    assert set(copies.uploaded()) == {name.removesuffix(".zip") for name in kept}
    assert created_from(backup.name)


def test_new_destination_receives_every_retained_backup_again(tmp_path):
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    create_backup(store.path, "scheduled")
    copies.sync()
    copies.configure(OneDriveSettings(enabled=True, folder="Elsewhere"))
    assert copies.uploaded() == {} and copies.overview()["pending"] == 1


def test_extract_refuses_unexpected_archive_members(tmp_path):
    name = "nova-backup-20261223T150001251623Z-scheduled-f81297fe"
    archive = tmp_path / "copy.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(f"{name}/../escape.txt", b"x")
    with pytest.raises(Exception, match="unexpected file"):
        extract(archive, name, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()


def test_runner_copies_after_the_local_backup_and_a_copy_failure_keeps_the_backup(tmp_path, monkeypatch):
    from backend import runner
    store, drive, copies = setup(tmp_path)
    copies.configure(OneDriveSettings(enabled=True, folder=FOLDER))
    monkeypatch.setattr(runner, "OneDriveBackup", lambda store: OneDriveBackup(store, FakeAuth(), drive))
    drive.online = False
    assert runner.main(["--db", str(store.path), "backup"]) == 0
    log = (store.path.parent / "nova-runner.log").read_text(encoding="utf-8")
    assert "backup: created" in log and "onedrive: failed copied 0" in log
    assert len([item for item in list_backups(store.path) if item.reason == "scheduled"]) == 1
    drive.online = True
    assert runner.main(["--db", str(store.path), "backup"]) == 0        # The hourly retry recovers the copy.
    assert len(drive.files) == 1 and "onedrive: complete copied 1" in (store.path.parent / "nova-runner.log").read_text()
    lines = len((store.path.parent / "nova-runner.log").read_text().splitlines())
    assert runner.main(["--db", str(store.path), "backup"]) == 0        # Nothing to do: quiet, no network.
    assert len((store.path.parent / "nova-runner.log").read_text().splitlines()) == lines


def test_api_reads_status_without_network_and_settings_need_a_local_request(tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    drive = FakeDrive()
    with TestClient(create_app(tmp_path / "nova.sqlite3", onedrive_auth=FakeAuth(), onedrive_drive=drive)) as client:
        overview = client.get("/api/backups/onedrive").json()
        assert overview["settings"]["enabled"] is False and overview["copies"] == 0 and drive.network_calls() == 0
        assert client.put("/api/backups/onedrive/settings", json={"enabled": True},
                          headers={"origin": "https://elsewhere.example"}).status_code == 403
        assert client.put("/api/backups/onedrive/settings", json={"enabled": True, "folder": "../x"}).status_code == 422
        saved = client.put("/api/backups/onedrive/settings", json={"enabled": True, "folder": FOLDER})
        assert saved.status_code == 200 and saved.json()["settings"]["enabled"] is True
        client.post("/api/backups", json={})
        synced = client.post("/api/backups/onedrive/sync").json()
        assert synced["status"] == "complete" and synced["copied"] == [] and synced["overview"]["status"]["synced"]
