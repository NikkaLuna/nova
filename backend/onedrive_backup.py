"""Secondary backup: copy each verified scheduled backup to the dedicated Nova account's OneDrive.

Nova uploads through Microsoft Graph with the delegated Files.ReadWrite.AppFolder permission only, so it can read
and write its own app folder (Apps/<app registration name>) in that OneDrive and nothing else. The mailbox
permission (Mail.Read) stays read-only in its own encrypted cache file. Nothing here touches the Windows OneDrive
sync app or the owner's personal OneDrive.

Each copy is one zip of a verified backup folder containing only the files its manifest lists. After uploading,
Nova downloads the file back from OneDrive and compares its SHA-256, so a copy counts only once OneDrive's servers
hold the exact bytes. The live database never leaves this computer, and credentials are never in a backup.
"""
import hashlib
import json
import re
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .backup import (DATABASE_FILE, MANIFEST_FILE, NAME, SCHEDULED, BackupError, BackupInfo, backup_root, folder_for,
                     list_backups, read_manifest, retained, safe_relative, sha256, verify_folder)
from .discovery import run_lock
from .outlook import OutlookSettings, put, value
from .outlook_graph import NoRedirect, OutlookAuth, OutlookError
from .store import Store, timestamp

SETTINGS = "onedrive_backup"
STATUS = "onedrive_backup_status"
UPLOADED = "onedrive_backup_uploaded"
SCOPES = ["https://graph.microsoft.com/Files.ReadWrite.AppFolder"]
DRIVE = "https://graph.microsoft.com/v1.0/me/drive"
# App-folder access cannot read /me/drive, but it can read the same drive's quota by its ID.
QUOTA = re.compile(r"^https://graph\.microsoft\.com/v1\.0/drives/[A-Za-z0-9!._-]{1,100}\?\$select=quota$")
UPLOAD_LIMIT = 200_000_000          # Graph's single-request upload accepts up to 250 MB.
RESERVE = 25_000_000                # Free space left untouched in the OneDrive.
COPIES = 46                         # 30 daily + 4 weekly + 12 monthly, the most the rotation can keep.
DOWNLOAD_HOSTS = ("1drv.com", "microsoftpersonalcontent.com", "onedrive.live.com", "livefilestore.com",
                  "sharepoint.com")
STAMP = re.compile(r"^nova-backup-(\d{8}T\d{12})Z-")


class OneDriveError(RuntimeError):
    pass


class OneDriveSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = False
    account: str = Field(default="", max_length=254)       # Blank uses the dedicated Outlook mailbox account.
    folder: str = Field(default="Nova Backups", min_length=1, max_length=80)

    @field_validator("account")
    @classmethod
    def address(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter the Nova Microsoft account email address.")
        return value.casefold()

    @field_validator("folder")
    @classmethod
    def plain_name(cls, value):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]*", value) or value.endswith((".", " ")):
            raise ValueError("Use a simple folder name with letters, numbers, spaces, dots, dashes or underscores.")
        return value


def created_from(name: str) -> str:
    match = STAMP.match(name)
    return datetime.strptime(match.group(1), "%Y%m%dT%H%M%S%f").replace(tzinfo=UTC).isoformat() if match else ""


def scheduled_name(name: str) -> bool:
    return bool(NAME.fullmatch(name) and f"-{SCHEDULED}-" in name and created_from(name))


def archive(db_path: Path, name: str, staging: Path) -> Path:
    """Zip a verified backup folder. Only the manifest and the files it lists are included."""
    folder = folder_for(db_path, name)
    verify_folder(folder, name)
    manifest = read_manifest(folder)
    target = staging / f"{name}.zip"
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(folder / MANIFEST_FILE, f"{name}/{MANIFEST_FILE}")
        for entry in manifest["files"]:
            bundle.write(folder / entry["path"], f"{name}/{entry['path']}")
    return target


def extract(archive_path: Path, name: str, destination: Path) -> Path:
    """Unpack a downloaded copy into destination/name and verify it. Nothing is overwritten."""
    if not NAME.fullmatch(name):
        raise BackupError("That is not a Nova backup name.")
    destination = Path(destination)
    target = destination / name
    if target.exists():
        raise BackupError(f"{target} already exists. Nothing was overwritten.")
    staging = destination / f".fetch-{uuid4().hex}"
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive_path) as bundle:
            members = bundle.namelist()
            if len(members) != len(set(members)):
                raise BackupError("The OneDrive copy lists a file twice.")
            for member in members:
                relative = member.removeprefix(f"{name}/")
                if relative == member or not (relative in {MANIFEST_FILE, DATABASE_FILE} or safe_relative(relative)):
                    raise BackupError("The OneDrive copy contains an unexpected file.")
                path = staging / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(bundle.read(member))
        verify_folder(staging, name)
        staging.rename(target)
        return target
    except zipfile.BadZipFile as error:
        raise BackupError("The OneDrive copy is not a readable archive.") from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)


class GraphDrive:
    """Minimal Microsoft Graph client limited to the signed-in account's app folder."""

    def __init__(self):
        self.opener = build_opener(NoRedirect())

    def send(self, method, url, token=None, data=None, content_type=None, limit=UPLOAD_LIMIT + 1):
        parts = urlsplit(url)
        if token is not None and (parts.scheme != "https" or not (url.startswith(DRIVE) or QUOTA.fullmatch(url))):
            raise OneDriveError("Nova only calls Microsoft Graph for its OneDrive app folder.")
        if token is None and (parts.scheme != "https" or not parts.hostname
                              or not parts.hostname.casefold().endswith(DOWNLOAD_HOSTS)):
            raise OneDriveError("OneDrive returned an unexpected download location.")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        if content_type:
            headers["Content-Type"] = content_type
        try:
            with self.opener.open(Request(url, data=data, method=method, headers=headers), timeout=120) as response:
                body = response.read(limit)
                return response.status, body
        except HTTPError as error:
            return error.code, error.read(65_536)
        except (URLError, OSError) as error:
            raise OneDriveError("OneDrive is unreachable. Nova will copy the backup when it is available again.") from error


def path_url(folder: str, name: str | None = None) -> str:
    target = quote(folder) + (f"/{quote(name)}" if name else "")
    return f"{DRIVE}/special/approot:/{target}"


class OneDriveBackup:
    def __init__(self, store: Store, auth=None, drive=None):
        self.store = store
        self.auth = auth or OutlookAuth(store.path, name="onedrive", scopes=SCOPES)
        self.drive = drive or GraphDrive()

    # Settings and status --------------------------------------------------------------------------------------

    def settings(self) -> OneDriveSettings:
        with self.store.connect() as db:
            raw = value(db, SETTINGS)
        try:
            return OneDriveSettings.model_validate_json(raw) if raw else OneDriveSettings()
        except ValidationError:
            return OneDriveSettings()

    def identity(self, settings=None):
        settings = settings or self.settings()
        with self.store.connect() as db:
            raw = value(db, "outlook_discovery")
        outlook = OutlookSettings.model_validate_json(raw) if raw else OutlookSettings()
        return SimpleNamespace(client_id=outlook.client_id, mailbox=settings.account or outlook.mailbox)

    def uploaded(self) -> dict:
        with self.store.connect() as db:
            raw = value(db, UPLOADED)
        return json.loads(raw) if raw else {}

    def save(self, key, content):
        with self.store.connect(write=True) as db:
            put(db, key, json.dumps(content))

    def status(self) -> dict:
        with self.store.connect() as db:
            raw = value(db, STATUS)
        return json.loads(raw) if raw else {}

    def record(self, **changes):
        self.save(STATUS, {**self.status(), **changes, "checked_at": timestamp()})

    def pending(self, settings=None) -> list[BackupInfo]:
        done = self.uploaded()
        local = [item for item in list_backups(self.store.path) if item.reason == SCHEDULED and item.problem is None]
        keep = retained([*self.remote_infos(done), *local])
        return sorted((item for item in local if item.name not in done and item.name in keep),
                      key=lambda item: item.created_at)

    @staticmethod
    def remote_infos(done: dict) -> list[BackupInfo]:
        return [BackupInfo(name=name, created_at=created_from(name), reason=SCHEDULED, schema_version=0, bytes=0,
                           record_counts={}) for name in done if scheduled_name(name)]

    def overview(self) -> dict:
        settings = self.settings()
        who = self.identity(settings)
        status = self.status()
        done = self.uploaded()
        return {"settings": settings, "account": who.mailbox, "app_registration": bool(who.client_id),
                "authentication": self.auth.status(), "destination": f"OneDrive · {who.mailbox or 'not set'} · "
                f"{status.get('folder_path') or 'Apps/<Nova app>/' + settings.folder}", "status": status, "copies": len(done),
                "pending": len(self.pending(settings)) if settings.enabled else 0}

    def configure(self, settings: OneDriveSettings) -> dict:
        with run_lock(self.store, "onedrive") as acquired:
            if not acquired:
                raise OneDriveError("A OneDrive copy is in progress. Try again when it finishes.")
            previous = self.settings()
            moved = (settings.account, settings.folder) != (previous.account, previous.folder)
            if settings.account != previous.account:
                self.auth.disconnect()
            if settings.enabled and (moved or not previous.enabled):
                self.storage_check(settings)
            with self.store.connect(write=True) as db:
                put(db, SETTINGS, settings.model_dump_json())
                if moved:       # A new destination receives every retained backup again.
                    db.execute("DELETE FROM settings WHERE key IN (?, ?)", (UPLOADED, STATUS))
        return self.overview()

    def connect(self) -> dict:
        who = self.identity()
        if not who.client_id or not who.mailbox:
            raise OneDriveError("Set up the Nova Microsoft account under Outlook job alerts first (the app "
                                "registration client ID and address), then connect OneDrive.")
        self.auth.connect(who)
        return self.overview()

    def disconnect(self) -> dict:
        self.auth.disconnect()
        return self.overview()

    # Graph calls -----------------------------------------------------------------------------------------------

    def token(self, settings, refresh=False):
        try:
            return self.auth.token(self.identity(settings), force_refresh=refresh)
        except OutlookError as error:
            raise OneDriveError("OneDrive needs you to sign in again. Choose Connect OneDrive in Settings → Backups.") from error

    def call(self, settings, token, method, url, **kwargs):
        status, body = self.drive.send(method, url, token[0], **kwargs)
        if status == 401:
            token[0] = self.token(settings, refresh=True)
            status, body = self.drive.send(method, url, token[0], **kwargs)
        if status == 401:
            raise OneDriveError("OneDrive needs you to sign in again. Choose Connect OneDrive in Settings → Backups.")
        if status == 403:
            raise OneDriveError("OneDrive denied access. Reconnect OneDrive and allow access to Nova's app folder.")
        if status == 507:
            raise OneDriveError("The Nova OneDrive is out of storage. Nothing was deleted to make room.")
        return status, body

    @staticmethod
    def json_of(status, body, action):
        if status >= 300:
            raise OneDriveError(f"OneDrive could not {action} (HTTP {status}).")
        try:
            return json.loads(body)
        except ValueError as error:
            raise OneDriveError(f"OneDrive returned an unreadable answer while trying to {action}.") from error

    def quota(self, settings, token) -> dict:
        root = self.json_of(*self.call(settings, token, "GET", f"{DRIVE}/special/approot?$select=parentReference"),
                            "open Nova's app folder")
        drive_id = str((root.get("parentReference") or {}).get("driveId") or "")
        if not re.fullmatch(r"[A-Za-z0-9!._-]{1,100}", drive_id):
            raise OneDriveError("OneDrive did not identify the drive that holds Nova's app folder.")
        data = self.json_of(*self.call(settings, token, "GET", f"https://graph.microsoft.com/v1.0/drives/{drive_id}?$select=quota"),
                            "read the storage quota")
        quota = data.get("quota") or {}
        if not isinstance(quota.get("remaining"), int):
            raise OneDriveError("OneDrive did not report the available storage, so nothing was copied.")
        return {key: quota.get(key) for key in ("total", "used", "remaining", "state")}

    def storage_check(self, settings):
        token = [self.token(settings)]
        quota = self.quota(settings, token)
        largest = max((item.bytes for item in list_backups(self.store.path) if item.problem is None), default=0)
        needed = RESERVE + COPIES * largest
        if quota["remaining"] < needed:
            raise OneDriveError(f"The Nova OneDrive has {quota['remaining'] // 1_000_000} MB free, but keeping "
                                f"{COPIES} backups needs about {needed // 1_000_000} MB. Automatic copying stays off.")
        self.record(storage=quota)

    def remote_files(self, settings, token) -> dict[str, dict]:
        found, url = {}, f"{path_url(settings.folder)}:/children?$select=id,name,size&$top=200"
        for _ in range(50):
            status, body = self.call(settings, token, "GET", url)
            if status == 404:
                return found
            data = self.json_of(status, body, "list the backup folder")
            for item in data.get("value", []):
                found[item["name"]] = item
            url = data.get("@odata.nextLink")
            if not url:
                return found
        raise OneDriveError("The OneDrive backup folder listing was too long.")

    def item(self, settings, token, name):
        status, body = self.call(settings, token, "GET", path_url(settings.folder, name))
        return None if status == 404 else self.json_of(status, body, "read the uploaded copy")

    def location(self, settings, token) -> dict:
        """Where the copies are, as OneDrive reports it (for example /drive/root:/Apps/Nova/Nova Backups)."""
        status, body = self.call(settings, token, "GET", f"{path_url(settings.folder)}?$select=name,webUrl,parentReference")
        if status != 200:
            return {}
        data = self.json_of(status, body, "read the backup folder")
        parent = str((data.get("parentReference") or {}).get("path") or "").removeprefix("/drive/root:")
        return {"folder_path": f"{parent}/{data.get('name', settings.folder)}", "folder_url": data.get("webUrl")}

    def delete(self, settings, token, item_id):
        status, _ = self.call(settings, token, "DELETE", f"{DRIVE}/items/{quote(item_id)}")
        if status not in {204, 404}:
            raise OneDriveError(f"OneDrive could not remove an expired copy (HTTP {status}).")

    def matches(self, settings, token, name, digest, size) -> bool:
        """True only when OneDrive's servers return exactly the uploaded bytes."""
        item = self.item(settings, token, name)
        url = (item or {}).get("@microsoft.graph.downloadUrl")
        if not item or item.get("size") != size or not url:
            return False
        status, body = self.drive.send("GET", url, None)
        return status == 200 and hashlib.sha256(body).hexdigest() == digest

    # Copying ---------------------------------------------------------------------------------------------------

    def sync(self, *, manual=False) -> dict:
        """Copy pending verified scheduled backups and apply the 30/4/12 rotation in OneDrive.

        Without pending work or a manual request it makes no network call. Failures are recorded and returned,
        never raised, so the local backup and the rest of Nova carry on.
        """
        settings = self.settings()
        if not settings.enabled:
            return {"status": "disabled", "copied": []}
        with run_lock(self.store, "onedrive") as acquired:
            if not acquired:
                return {"status": "running", "copied": []}
            done = self.uploaded()
            pending = self.pending(settings)
            keep = retained([*self.remote_infos(done), *pending])
            expired = [name for name in done if scheduled_name(name) and name not in keep]
            if not (pending or expired or manual):
                return {"status": "up_to_date", "copied": []}
            copied, removed = [], []
            try:
                token = [self.token(settings)]
                remote = self.remote_files(settings, token)
                # A copy removed from OneDrive by hand is copied again while its local backup is retained.
                for name in [name for name in done if f"{name}.zip" not in remote]:
                    done.pop(name)
                self.save(UPLOADED, done)
                pending = self.pending(settings)
                keep = retained([*self.remote_infos(done), *pending])
                for name in [name for name in done if scheduled_name(name) and name not in keep]:
                    self.delete(settings, token, remote[f"{name}.zip"]["id"])
                    done.pop(name)
                    removed.append(name)
                    self.save(UPLOADED, done)
                for backup in pending:
                    quota = self.quota(settings, token)
                    copied.append(self.copy(settings, token, backup.name, quota, remote))
                    done[backup.name] = copied[-1]
                    self.save(UPLOADED, done)
                quota = self.quota(settings, token)
                latest = max(done, key=created_from, default=None)
                self.record(last_success_at=timestamp(), last_backup=latest, error=None, storage=quota,
                            synced=True, copies=len(done), **self.location(settings, token))
                return {"status": "complete", "copied": [entry["name"] for entry in copied], "removed": removed}
            except (OneDriveError, BackupError, OSError) as error:
                self.record(error=str(error), synced=False, failed_at=timestamp())
                return {"status": "failed", "error": str(error), "copied": [entry["name"] for entry in copied],
                        "removed": removed}

    def copy(self, settings, token, name, quota, remote) -> dict:
        staging = backup_root(self.store.path) / f".onedrive-{uuid4().hex}"
        staging.mkdir()
        try:
            bundle = archive(self.store.path, name, staging)     # Verifies the local backup first.
            data = bundle.read_bytes()
            digest, size, filename = hashlib.sha256(data).hexdigest(), len(data), bundle.name
            if size > UPLOAD_LIMIT:
                raise OneDriveError(f"{name} is too large for a single OneDrive upload.")
            if quota["remaining"] - size < RESERVE:
                raise OneDriveError("The Nova OneDrive does not have enough free storage for the next backup. "
                                    "Nothing was deleted to make room.")
            if filename in remote and self.matches(settings, token, filename, digest, size):
                return {"name": name, "sha256": digest, "bytes": size, "verified_at": timestamp()}
            if filename in remote:      # An interrupted or different earlier upload of the same backup.
                self.delete(settings, token, remote[filename]["id"])
            url = f"{path_url(settings.folder, filename)}:/content?@microsoft.graph.conflictBehavior=fail"
            status, body = self.call(settings, token, "PUT", url, data=data, content_type="application/zip")
            if status not in {200, 201}:
                raise OneDriveError(f"OneDrive did not accept {filename} (HTTP {status}).")
            if not self.matches(settings, token, filename, digest, size):
                raise OneDriveError(f"The OneDrive copy of {name} did not match after uploading. It will be retried.")
            return {"name": name, "sha256": digest, "bytes": size, "verified_at": timestamp()}
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def fetch(self, name: str, destination: Path) -> Path:
        """Download one OneDrive copy and unpack it, verified, into destination/name."""
        settings = self.settings()
        token = [self.token(settings)]
        filename = f"{name}.zip"
        item = self.item(settings, token, filename)
        url = (item or {}).get("@microsoft.graph.downloadUrl")
        if not item or not url:
            raise OneDriveError(f"{filename} is not in the OneDrive backup folder.")
        status, body = self.drive.send("GET", url, None)
        if status != 200 or len(body) != item.get("size"):
            raise OneDriveError(f"OneDrive could not return {filename} (HTTP {status}).")
        expected = self.uploaded().get(name, {}).get("sha256")
        if expected and hashlib.sha256(body).hexdigest() != expected:
            raise OneDriveError(f"The OneDrive copy of {name} differs from the copy Nova verified when uploading.")
        destination = Path(destination)
        destination.mkdir(parents=True, exist_ok=True)
        download = destination / f".download-{uuid4().hex}.zip"
        download.write_bytes(body)
        try:
            return extract(download, name, destination)
        finally:
            download.unlink(missing_ok=True)
