"""Read-only Graph client and Windows-user-scoped MSAL cache for the job-alert mailbox."""
import importlib.util
import json
import os
from threading import Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


SCOPES = ["https://graph.microsoft.com/Mail.Read"]
AUTHORITY = "https://login.microsoftonline.com/consumers"
INBOX = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages"
PAGE_LIMIT = 100


class OutlookError(RuntimeError):
    pass


class OutlookAuthError(OutlookError):
    pass


def installed():
    return os.name == "nt" and all(importlib.util.find_spec(name) for name in ("msal", "msal_extensions"))


class OutlookAuth:
    """Delegated sign-in for the dedicated Nova Microsoft account. Each use keeps its own encrypted cache file and
    permission set: the mailbox reader uses Mail.Read only, the OneDrive backup copy uses its app folder only."""

    def __init__(self, db_path, *, name="outlook", scopes=SCOPES):
        self.path = db_path.with_name(f"{db_path.stem}-{name}.dpapi")
        self.scopes = list(scopes)
        self.lock = Lock()
        self.signing_in = False
        self.error = None
        self.generation = 0

    def persistence(self, path=None):
        if not installed():
            raise OutlookAuthError("Install the optional Windows Outlook dependencies first.")
        from msal_extensions import FilePersistenceWithDataProtection

        return FilePersistenceWithDataProtection(str(path or self.path))

    def application(self, settings, cache):
        from msal import PublicClientApplication

        return PublicClientApplication(str(settings.client_id), authority=AUTHORITY, token_cache=cache, timeout=20)

    def status(self):
        with self.lock:
            return {"status": ("signing_in" if self.signing_in else "cached" if self.path.is_file() else "disconnected"),
                    "error": self.error, "dependencies": installed()}

    def connect(self, settings):
        if not settings.client_id or not settings.mailbox:
            raise OutlookAuthError("Save the dedicated mailbox address and application client ID first.")
        self.persistence()
        with self.lock:
            if self.signing_in:
                return
            self.signing_in = True
            self.error = None
            generation = self.generation
        Thread(target=self.sign_in, args=(settings, generation), daemon=True).start()

    def sign_in(self, settings, generation):
        from msal import SerializableTokenCache

        error = None
        try:
            cache = SerializableTokenCache()
            app = self.application(settings, cache)
            result = app.acquire_token_interactive(scopes=self.scopes, login_hint=settings.mailbox,
                                                   prompt="select_account", timeout=180)
            usernames = {str(account.get("username") or "").casefold() for account in app.get_accounts()}
            if "access_token" not in result:
                raise OutlookAuthError("Microsoft sign-in did not complete. Check the app registration and try again.")
            if usernames != {settings.mailbox.casefold()}:
                raise OutlookAuthError("Use the dedicated mailbox address you saved in Nova to sign in.")
            with self.lock:
                if generation == self.generation:
                    staging = self.path.with_suffix(".dpapi.new")
                    from msal_extensions import CrossPlatLock

                    with CrossPlatLock(str(self.path) + ".lockfile"):
                        self.persistence(staging).save(cache.serialize())
                        os.replace(staging, self.path)
        except OutlookAuthError as failure:
            error = str(failure)
        except Exception:
            error = "Microsoft sign-in or Windows token storage failed."
        finally:
            with self.lock:
                if generation == self.generation:
                    self.error = error
                    self.signing_in = False

    def token(self, settings, *, force_refresh=False):
        if not self.path.is_file() or not settings.client_id or not settings.mailbox:
            raise OutlookAuthError("Connect the dedicated Outlook mailbox in Settings.")
        try:
            from msal_extensions import PersistedTokenCache

            cache = PersistedTokenCache(self.persistence())
            app = self.application(settings, cache)
            accounts = app.get_accounts(username=settings.mailbox)
            result = app.acquire_token_silent(self.scopes, account=accounts[0], force_refresh=force_refresh) if accounts else None
            if result and result.get("access_token"):
                return result["access_token"]
        except Exception as error:
            raise OutlookAuthError("The Outlook session could not refresh. Test the connection or reconnect in Settings.") from error
        raise OutlookAuthError("Microsoft requires a new sign-in. Reconnect Outlook in Settings.")

    def disconnect(self):
        with self.lock:
            self.generation += 1
            self.signing_in = False
            self.error = None
            self.path.unlink(missing_ok=True)
            self.path.with_suffix(".dpapi.new").unlink(missing_ok=True)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GraphInbox:
    def __init__(self, auth):
        self.auth = auth
        self.opener = build_opener(NoRedirect())

    def read(self, url, token):
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != "graph.microsoft.com" or parts.fragment
                or parts.path.casefold() not in {"/v1.0/me/mailfolders/inbox/messages",
                                                   "/v1.0/me/mailfolders('inbox')/messages"}):
            raise OutlookError("Microsoft Graph returned an unexpected mailbox page link.")
        request = Request(url, method="GET", headers={"Authorization": f"Bearer {token}",
                          "Accept": "application/json", "Prefer": 'IdType="ImmutableId"'})
        try:
            with self.opener.open(request, timeout=20) as response:
                body = response.read(8_000_001)
                if len(body) > 8_000_000:
                    raise OutlookError("Microsoft Graph returned an oversized mailbox page.")
                data = json.loads(body)
        except HTTPError as error:
            if error.code == 401:
                raise OutlookAuthError("Microsoft Graph rejected the Outlook session.") from error
            if error.code == 403:
                raise OutlookError("Microsoft Graph denied mailbox access. Check delegated Mail.Read consent.") from error
            raise OutlookError(f"Microsoft Graph could not read the inbox (HTTP {error.code}).") from error
        except (URLError, OSError, ValueError) as error:
            raise OutlookError("Microsoft Graph could not read the inbox.") from error
        if not isinstance(data, dict) or not isinstance(data.get("value"), list):
            raise OutlookError("Microsoft Graph returned an incomplete inbox response.")
        return data

    def page(self, url, settings, token):
        try:
            return self.read(url, token), token
        except OutlookAuthError:
            token = self.auth.token(settings, force_refresh=True)
            return self.read(url, token), token

    def test(self, settings):
        token = self.auth.token(settings)
        self.page(INBOX + "?" + urlencode({"$top": 1, "$select": "id"}), settings, token)

    def messages(self, settings, lower, upper):
        token = self.auth.token(settings)
        url = INBOX + "?" + urlencode({
            "$filter": f"receivedDateTime ge {lower} and receivedDateTime lt {upper}",
            "$orderby": "receivedDateTime asc", "$select": "id,subject,body,from,receivedDateTime", "$top": 25,
        })
        for _ in range(PAGE_LIMIT):
            page, token = self.page(url, settings, token)
            for item in page["value"]:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
                    raise OutlookError("Microsoft Graph returned a message without a stable identifier.")
                yield item
            url = page.get("@odata.nextLink")
            if not url:
                return
            if not isinstance(url, str):
                raise OutlookError("Microsoft Graph returned an invalid mailbox page link.")
        raise OutlookError("Mailbox paging exceeded the local limit. The checkpoint was kept for retry.")
