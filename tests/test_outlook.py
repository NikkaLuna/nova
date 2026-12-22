import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from backend.discovery import Discovery, run_lock
from backend.main import create_app
from backend.outlook import OutlookDiscovery, OutlookSchedule, OutlookSettings
from backend.outlook_alerts import parse_alert, posting_link
from backend.outlook_graph import GraphInbox, OutlookAuthError, OutlookError
from backend.store import Store


CLIENT = "12345678-1234-4000-8000-123456789abc"
ADDRESS = "job-alerts@example.test"
NOW = datetime(2027, 1, 16, 15, 0, tzinfo=UTC)
LINKEDIN = "https://www.linkedin.com/jobs/view/32101?trk=fixture"
INDEED = "https://www.indeed.com/viewjob?jk=aaaa1234"


def html(message_id="a"):
    return {"id": message_id, "subject": "Job alert · Python",
            "receivedDateTime": NOW.isoformat(),
            "body": {"contentType": "html", "content": f"""
            <html><body><h1>Your job alert</h1>
            <article><a href="{LINKEDIN}">Python Backend Engineer</a>
            <p>Company: Sample Health</p><p>Location: Remote US</p>
            <p>Description: Build REST APIs. Permanent role anywhere in the United States.</p>
            <p>Salary: $130,000–$150,000 annually</p><p>Posted: 2027-01-15T18:30:00Z</p></article>
            <article><a href="{INDEED}">Applied AI Engineer</a>
            <p>Employer: Sample Studio</p><p>Location: Remote Texas</p>
            <p>Summary: Build Python AI workflows.</p></article>
            <a href="https://www.linkedin.com/jobs/search/?keywords=python">View all jobs</a>
            <a href="javascript:void(0)">Unsubscribe</a></body></html>"""}}


def plain(message_id="b", posted="2027-01-01T12:00:00Z"):
    return {"id": message_id, "subject": "Fwd: Dice job alert",
            "receivedDateTime": NOW.isoformat(),
            "body": {"contentType": "text", "content":
                     "Forwarded message\nFrom: alerts@example.test\nJob title: Software Engineer\n"
                     "Employer: Older Employer\nLocation: Remote\n"
                     f"Posted: {posted}\nhttps://www.dice.com/job-detail/54321"}}


class Inbox:
    def __init__(self, messages=()):
        self.items = messages
        self.calls = []
        self.fail = False

    def messages(self, settings, lower, upper):
        self.calls.append((lower, upper))
        yield from self.items
        if self.fail:
            raise OutlookError("Graph page failed.")

    def test(self, settings):
        self.calls.append(("test", settings.mailbox))


class Auth:
    state = "cached"

    def status(self):
        return {"status": self.state, "error": None, "dependencies": True}

    def connect(self, settings):
        self.state = "cached"

    def disconnect(self):
        self.state = "disconnected"


def test_alerts_parse_multiple_sources_and_never_use_receipt_as_posting_date():
    first, second = [finding for _, finding in parse_alert(html(), NOW)]
    assert first.provider == "Outlook · LinkedIn" and first.draft.company == "Sample Health"
    assert first.draft.workplace == "remote" and first.draft.texas == "allowed"
    assert first.draft.salary_min == 13_000_000 and first.draft.salary_max == 15_000_000
    assert first.evidence.state(NOW) == "qualified" and first.draft.verified_at is None
    assert second.provider == "Outlook · Indeed" and second.evidence.state(NOW) == "unverified"
    assert second.draft.posted_at is None
    [(_, forwarded)] = parse_alert(plain(), NOW)
    assert forwarded.draft.company == "Older Employer" and forwarded.evidence.state(NOW) == "stale"
    [(_, dated)] = parse_alert(plain(posted="Jan 1, 2027"), NOW)
    assert dated.draft.posted_at.isoformat() == "2027-01-01" and dated.evidence.state(NOW) == "stale"
    confirmation = {"subject": "Activate your account", "body": {"contentType": "html",
                   "content": '<a href="https://www.wellfound.com/jobs/123">Activate account</a>'}}
    assert not parse_alert(confirmation, NOW)
    malicious = {"subject": "Unrelated", "body": {"contentType": "text",
                 "content": "Python Engineer\nhttps://127.0.0.1/jobs/123\nhttps://careers.local/jobs/123"}}
    assert not parse_alert(malicious, NOW)
    linkedin = "https://www.linkedin.com/comm/jobs/view/python-engineer-32101?trk=mail"
    assert posting_link(linkedin)[:2] == ("https://www.linkedin.com/jobs/view/32101", "linkedin:32101")


@pytest.mark.parametrize(("url", "expected"), [
    ("https://www.glassdoor.com/job-listing/python-engineer-JV_123", "Glassdoor"),
    ("https://www.monster.com/job-openings/python-engineer-123", "Monster"),
    ("https://wellfound.com/jobs/123-python-engineer", "Wellfound"),
    ("https://careers.example.com/jobs/456-python-engineer", "Employer career alert"),
])
def test_public_alert_link_shapes(url, expected):
    msg = {"body": {"contentType": "html", "content": f'<h2><a href="{url}">Python Engineer</a></h2>'}}
    [(_, item)] = parse_alert(msg, NOW)
    assert item.provider == f"Outlook · {expected}"


def test_run_recovers_checkpoint_and_is_independent_of_other_providers(tmp_path, monkeypatch):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    source = Inbox([html(), plain()])
    auth = Auth()
    mailbox = OutlookDiscovery(store, auth, source)
    config = OutlookSettings(enabled=True, mailbox=ADDRESS, client_id=CLIENT)
    mailbox.configure(config)
    auth.state = "cached"
    with store.connect(write=True) as db:
        db.execute("DELETE FROM settings WHERE key='outlook_schedule_since'")
    def unexpected(*args, **kwargs):
        pytest.fail("Outlook must not call another discovery source")
    monkeypatch.setattr(Discovery, "theirstack_findings", unexpected)
    monkeypatch.setattr(Discovery, "boards_due", unexpected)

    source.fail = True
    failed = mailbox.run(scheduled=True, now=NOW)
    assert failed["status"] == "partial" and failed["details"]["outlook"]["errors"] == 1
    assert failed["added"] == 2 and failed["details"]["outlook"]["outdated_skipped"] == 1
    assert mailbox.overview()["last_successful_check"] is None
    assert mailbox.run(scheduled=True, now=NOW + timedelta(minutes=5))["status"] == "up_to_date"

    source.fail = False
    resumed = OutlookDiscovery(store, auth, source)
    success = resumed.run(scheduled=True, now=NOW + timedelta(minutes=35))
    assert success["status"] == "complete" and success["added"] == 0
    assert success["details"]["outlook"]["emails_already_processed"] == 2
    assert resumed.overview()["last_successful_check"]
    assert resumed.run(scheduled=True, now=NOW + timedelta(minutes=40))["status"] == "up_to_date"

    later = NOW + timedelta(days=5)
    source.items = [html("forwarded-copy")]
    catchup = resumed.run(scheduled=True, now=later)
    assert source.calls[0][0] == "2027-01-14T15:00:00+00:00"
    assert source.calls[-1][0] == "2027-01-16T15:25:00+00:00"
    assert catchup["details"]["outlook"]["duplicates_skipped"] == 2
    assert catchup["details"]["theirstack"]["credits_used"] == 0
    assert resumed.discovery.overview()["last_run"] is None
    assert resumed.discovery.overview()["outlook_run"]["id"] == catchup["id"]
    assert {item["source"] for item in resumed.discovery.report(now=later)["sources"]} == {"Outlook"}
    with store.connect() as db:
        assert not db.execute("SELECT 1 FROM provider_credits").fetchall()
    with run_lock(store):
        assert resumed.run()["status"] == "running"


def test_configuration_endpoints_block_cross_site_requests_and_test_without_import(tmp_path):
    inbox = Inbox([html()])
    with TestClient(create_app(tmp_path / "nova.sqlite3", outlook_auth=Auth(), outlook_inbox=inbox)) as client:
        state = client.get("/api/outlook").json()
        assert not state["settings"]["enabled"]
        assert state["settings"]["schedule"]["frequency"] == "daily"
        assert state["settings"]["schedule"]["times"] == ["08:30"]
        assert client.post("/api/outlook/run", headers={"Origin": "https://untrusted.example"}).status_code == 403
        response = client.put("/api/outlook/settings", json={"mailbox": ADDRESS, "client_id": CLIENT})
        assert response.status_code == 200
        assert client.post("/api/outlook/connect").json()["authentication"]["status"] == "cached"
        assert client.post("/api/outlook/test").status_code == 200 and inbox.calls == [("test", ADDRESS)]
        response = client.post("/api/outlook/run")
        assert response.json()["added"] == 2
        assert client.post("/api/outlook/disconnect").json()["authentication"]["status"] == "disconnected"


def test_graph_follows_only_inbox_pages_and_refreshes_silently(monkeypatch):
    class Token:
        calls = []

        def token(self, settings, force_refresh=False):
            self.calls.append(force_refresh)
            return "new" if force_refresh else "cached"

    graph = GraphInbox(Token())
    original = graph.read
    calls = []
    def read(url, token):
        calls.append((url, token))
        if token == "cached":
            raise OutlookAuthError("Unauthorized")
        if urlsplit(url).hostname == "evil.example":
            return original(url, token)
        return {"value": [{"id": "email"}], "@odata.nextLink": "https://evil.example/v1.0/me/mailFolders/inbox/messages"}
    monkeypatch.setattr(graph, "read", read)
    with pytest.raises(OutlookError, match="unexpected mailbox page"):
        list(graph.messages(OutlookSettings(), "2027-01-14T00:00:00Z", "2027-01-16T00:00:00Z"))
    assert graph.auth.calls == [False, True]
    filters = parse_qs(urlsplit(calls[0][0]).query)
    assert "receivedDateTime" in filters["$filter"][0]
    assert "body" in filters["$select"][0]


def test_custom_schedule_keeps_independent_central_slots():
    custom = OutlookSchedule(frequency="custom", weekdays=[2, 0], times=["17:15", "08:30", "12:00"])
    assert custom.weekdays == [0, 2]
    assert custom.times == ["08:30", "12:00", "17:15"]
    assert next(custom.slots(NOW, future=True)).isoformat() == "2027-01-18T14:30:00+00:00"
