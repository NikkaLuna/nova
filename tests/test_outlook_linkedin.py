"""Regression tests from real LinkedIn job alerts (sanitized) and the combined Run now workflow. Offline only."""
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from backend.discovery import Discovery, run_lock
from backend.discovery_all import latest, run_all
from backend.main import create_app
from backend.outlook import OutlookDiscovery, OutlookSettings
from backend.outlook_alerts import parse_alert, posting_link
from backend.theirstack import TheirStackError
from tests.test_discovery_theirstack import nova, ts_job
from tests.test_outlook import ADDRESS, CLIENT, Auth, Inbox


FIXTURES = Path(__file__).parent / "fixtures" / "outlook"
NOW = datetime(2026, 12, 23, 2, 0, tzinfo=UTC)

# Each card as it appears in the received email: title, company · location, LinkedIn job ID.
EXPECTED = {
    "linkedin_confirmation_applied_ai.html": [
        ("AI/ML Engineer, Internal Platforms", "RecruiterForge", "United States", "4504014836"),
        ("AI Engineer - Public Sector", "Unstructured", "United States", "4428882890"),
        ("Forward Deployed Engineer - Applied AI", "Banyan Software", "Austin, Texas, United States", "4486749996"),
        ("AI Product Engineer", "VeeRteq Solutions LLC", "Washington, District of Columbia, United States", "4503765328"),
        ("AI Engineer", "Uneek Global", "United States", "4502747115"),
        ("AI Solutions Engineer", "BGDC Distribution", "United States", "4501838700"),
    ],
    "linkedin_confirmation_python_backend.html": [
        ("Backend Engineer", "Evlo AI", "Atlanta, Georgia, United States", "4504465117"),
        ("Senior Software Engineer (Platform Core)", "Pindrop", "United States", "4504463679"),
        ("Backend Engineer", "Evlo AI", "Raleigh, North Carolina, United States", "4504452462"),
        ("Python Developer", "AgileGrid Solutions", "United States", "4505188433"),
        ("Senior Software Engineer", "Lyra Health", "United States", "4501863743"),
        ("Software Engineer", "TalnFlo", "United States", "4492498571"),
    ],
    "linkedin_confirmation_ai_software.html": [
        ("AI/ML Engineer, Internal Platforms", "RecruiterForge", "United States", "4504014836"),
        ("Forward Deployed Engineer - Applied AI", "Banyan Software", "Austin, Texas, United States", "4486749996"),
        ("AI Solutions Engineer", "Mirion Technologies", "United States", "4481203693"),
        ("AI Engineer", "Uneek Global", "United States", "4502747115"),
        ("AI Solutions Engineer", "BGDC Distribution", "United States", "4501838700"),
        ("Senior GenAI Application Engineer", "Roboyo", "Austin, Texas, United States", "4501683736"),
    ],
}


def message(name, message_id=None, received=NOW - timedelta(hours=1), transform=None):
    content = (FIXTURES / name).read_text(encoding="utf-8")
    subject = re.match(r"<!-- subject: (.*) -->", content)[1]
    if transform:
        content, subject = transform(content, subject)
    return {"id": message_id or name, "subject": subject, "receivedDateTime": received.isoformat().replace("+00:00", "Z"),
            "body": {"contentType": "html", "content": content}}


def cards(findings):
    return [(f.draft.title, f.draft.company, f.draft.posting_location, key.removeprefix("linkedin:")) for key, f in findings]


@pytest.mark.parametrize("name", EXPECTED)
def test_real_linkedin_alerts_extract_each_card_and_nothing_else(name):
    stats = {}
    findings = parse_alert(message(name), NOW, stats)
    assert cards(findings) == EXPECTED[name]
    # Distinct feed, profile, all-jobs search, two help pages and alert management links are counted and ignored.
    assert stats["links_ignored"] == 6
    for key, finding in findings:
        job = finding.draft
        assert finding.provider == "Outlook · LinkedIn"
        assert finding.url == f"https://www.linkedin.com/jobs/view/{key.removeprefix('linkedin:')}"
        assert str(job.url) == finding.url and "?" not in finding.url
        # Nothing is inferred from the email: no date from receipt, no salary or remote status, no badge text.
        assert job.posted_at is None and finding.evidence.earliest is None and finding.evidence.state(NOW) == "unverified"
        assert job.salary_min is None and job.salary_max is None and job.workplace == "unknown"
        assert job.description == "" and job.verified_at is None
        assert not re.search(r"job alert|manage|actively recruiting|easy apply|alumni|intended for", job.title + job.company, re.I)


def test_forwarded_through_safe_links_and_regular_daily_alerts_parse_the_same_cards():
    def safelinks(content, subject):
        wrap = lambda match: 'href="https://nam12.safelinks.protection.outlook.com/?url=' + quote(
            match[1].replace("&amp;", "&"), safe="") + '&amp;data=05%7C02%7Credacted&amp;reserved=0"'
        return re.sub(r'href="(https://www\.linkedin\.com[^"]*)"', wrap, content), subject

    def daily(content, subject):
        # Regular daily alerts use the same job cards under a different heading.
        content = content.replace("Your job alert has been created: Applied AI Engineer in United States",
                                  "Your job alert for Applied AI Engineer in United States")
        content = content.replace("You’ll receive notifications when new jobs are posted that match your search preferences.",
                                  "6 new jobs match your preferences.")
        return content, "Applied AI Engineer: Uneek Global - AI Engineer and more"

    expected = EXPECTED["linkedin_confirmation_applied_ai.html"]
    assert cards(parse_alert(message("linkedin_confirmation_applied_ai.html", transform=safelinks), NOW)) == expected
    assert cards(parse_alert(message("linkedin_confirmation_applied_ai.html", transform=daily), NOW)) == expected


def test_plain_text_forward_reads_each_card_above_its_link_without_borrowing_the_next():
    text = ("---------- Forwarded message ---------\nFrom: LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>\n"
            "Subject: Your job alert for Python Backend Engineer\n\nYour job alert for Python Backend Engineer\n"
            "Backend Engineer\nEvlo AI\nAtlanta, Georgia, United States\n"
            "View job: https://www.linkedin.com/comm/jobs/view/4504465117/?trackingId=abc&refId=def&midToken=secret\n\n"
            "---------------------------------------------------------\n\n"
            "Python Developer\nAgileGrid Solutions\nUnited States\n"
            "View job: https://www.linkedin.com/comm/jobs/view/4505188433/?trackingId=ghi&otpToken=secret\n\n"
            "See all jobs: https://www.linkedin.com/comm/jobs/search/?keywords=Python\n"
            "Unsubscribe: https://www.linkedin.com/comm/psettings/email-unsubscribe?token=secret\n")
    found = parse_alert({"subject": "Fwd: Your job alert for Python Backend Engineer",
                         "body": {"contentType": "text", "content": text}}, NOW)
    assert cards(found) == [("Backend Engineer", "Evlo AI", "Atlanta, Georgia, United States", "4504465117"),
                            ("Python Developer", "AgileGrid Solutions", "United States", "4505188433")]
    assert all(f.draft.description == "" and "secret" not in f.url for _, f in found)


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/comm/jobs/alerts?lipi=x&midToken=y&otpToken=z",
    "https://www.linkedin.com/comm/jobs/search-results/?keywords=AI+Engineer",
    "https://www.linkedin.com/comm/feed/?lipi=x",
    "https://www.linkedin.com/comm/in/sample-member?lipi=x",
    "https://www.linkedin.com/help/linkedin/answer/67?lang=en",
    "https://www.indeed.com/jobs?q=python",
    "https://careers.example.com/jobs/alerts/manage",
    "https://careers.example.com/jobs/search?q=python",
    "https://careers.example.com/account/settings",
])
def test_navigation_alert_management_and_search_links_are_never_postings(url):
    assert posting_link(url) is None


def test_job_identifiers_normalize_tracking_and_session_parameters():
    assert posting_link("https://www.linkedin.com/comm/jobs/collections/recommended/?currentJobId=4504014836&lipi=x")[:2] == (
        "https://www.linkedin.com/jobs/view/4504014836", "linkedin:4504014836")
    first = posting_link("https://careers.example.com/jobs/456-python-engineer?utm_source=x&otpToken=a&midToken=b")
    second = posting_link("https://careers.example.com/jobs/456-python-engineer?trk=y&otpToken=c")
    assert first[:2] == second[:2] == ("https://careers.example.com/jobs/456-python-engineer",) + first[1:2]
    assert "token" not in first[1].casefold()


def outlook_source(tmp_path, messages, store=None):
    if store is None:
        from backend.store import Store
        store = Store(tmp_path / "nova.sqlite3")
        store.initialize()
    auth = Auth()
    inbox = Inbox(messages)
    mailbox = OutlookDiscovery(store, auth, inbox)
    mailbox.configure(OutlookSettings(enabled=True, mailbox=ADDRESS, client_id=CLIENT))
    auth.state = "cached"
    return mailbox, inbox


def test_outlook_run_deduplicates_across_alerts_and_keeps_distinct_openings(tmp_path):
    mailbox, inbox = outlook_source(tmp_path, [message(name, f"m{n}") for n, name in enumerate(EXPECTED)])
    run = mailbox.run(now=NOW)
    mail = run["details"]["outlook"]
    assert run["status"] == "complete" and run["added"] == 14 and run["checked"] == 18
    assert mail["emails_checked"] == 3 and mail["alerts_identified"] == 3 and mail["listings_extracted"] == 18
    assert mail["duplicates_skipped"] == 4 and mail["links_ignored"] == 18 and mail["jobs_needing_review"] == 14
    jobs = [job for job in mailbox.store.dashboard()[0] if not job.synthetic]
    assert len(jobs) == 14
    assert sorted(job.posting_location for job in jobs if job.company == "Evlo AI") == [
        "Atlanta, Georgia, United States", "Raleigh, North Carolina, United States"]
    assert not [job for job in jobs if re.search(r"job alert|manage", job.title, re.I)]
    with mailbox.store.connect() as db:
        # Bare alert listings lack a description, so no evaluation budget is reserved for them.
        assert not db.execute("SELECT 1 FROM usage").fetchall()
        assert not db.execute("SELECT 1 FROM discovery_sources WHERE url LIKE '%token%' OR url LIKE '%/alerts%'").fetchall()


def test_reprocessing_rereads_only_the_window_without_resetting_history(tmp_path):
    mailbox, inbox = outlook_source(tmp_path, [message("linkedin_confirmation_applied_ai.html", "m1")])
    first = mailbox.run(now=NOW)
    assert first["added"] == 6
    with mailbox.store.connect() as db:
        checkpoint = db.execute("SELECT value FROM settings WHERE key LIKE 'outlook_checkpoint:%'").fetchone()[0]
    later = NOW + timedelta(hours=2)
    normal = mailbox.run(now=later)
    assert normal["details"]["outlook"]["emails_already_processed"] == 1 and normal["added"] == 0
    again = mailbox.run(now=later, reprocess_since=NOW - timedelta(hours=3))
    assert again["details"]["outlook"]["emails_already_processed"] == 0
    assert again["details"]["outlook"]["listings_extracted"] == 6 and again["details"]["outlook"]["duplicates_skipped"] == 6
    assert again["added"] == 0 and inbox.calls[-1][0] == (NOW - timedelta(hours=3)).isoformat()
    with mailbox.store.connect() as db:
        assert db.execute("SELECT value FROM settings WHERE key LIKE 'outlook_checkpoint:%'").fetchone()[0] >= checkpoint
    with pytest.raises(ValueError):
        mailbox.run(scheduled=True, reprocess_since=NOW)


def combined(tmp_path, ts_jobs, messages, **settings):
    app = nova(tmp_path, ts_jobs, **settings)
    mailbox, inbox = outlook_source(tmp_path, messages, app.store)
    return app, mailbox, inbox


def test_run_now_checks_outlook_then_theirstack_and_consolidates(tmp_path):
    # The same LinkedIn posting the alert listed, as TheirStack returns it with a full description.
    shared = ts_job(4504014836, job_title="AI/ML Engineer, Internal Platforms", company_object={"name": "RecruiterForge"})
    other = ts_job(9001, url="https://www.linkedin.com/jobs/view/9001")
    app, mailbox, inbox = combined(tmp_path, [shared, other], [message("linkedin_confirmation_applied_ai.html", "m1")],
                                   credits_per_run=5)
    result = run_all(app.discovery, mailbox, now=NOW)
    assert result["status"] == "complete"
    assert result["sources"]["outlook"]["state"] == result["sources"]["discovery"]["state"] == "ran"
    outlook_run, stack_run = result["sources"]["outlook"]["run"], result["sources"]["discovery"]["run"]
    assert outlook_run["id"] < stack_run["id"] and outlook_run["added"] == 6
    # TheirStack's copy of the alert's posting joins the existing job instead of creating another.
    assert stack_run["added"] == 1 and stack_run["details"]["duplicates"] == 1
    assert result["new_jobs"] == 7 and result["duplicates"] == 1
    assert result["outlook"]["emails_checked"] == 1 and result["outlook"]["links_ignored"] == 6
    assert result["theirstack"]["returned"] == 2 and result["theirstack"]["credits_used"] == 2
    assert isinstance(result["strong"], int) and result["errors"] == {}
    jobs = [job for job in app.store.dashboard()[0] if not job.synthetic]
    assert len(jobs) == 7
    with app.store.connect() as db:
        providers = {row[0] for row in db.execute("""SELECT provider FROM discovery_sources s JOIN jobs j ON j.id = s.job_id
            WHERE j.snapshot LIKE '%4504014836%'""")}
    assert providers == {"Outlook · LinkedIn", "TheirStack"}  # Attribution to both sources is kept.
    # Only the job with a full description was evaluated.
    assert app.adapter.calls == 1
    assert latest(app.store)["new_jobs"] == 7
    # Settings' own Outlook check is still separate, and a later run replaces the combined summary.
    mailbox.run(now=NOW + timedelta(minutes=5))
    assert latest(app.store) is None


def test_one_source_failing_never_stops_the_other(tmp_path):
    app, mailbox, inbox = combined(tmp_path, [ts_job(9001)], [message("linkedin_confirmation_applied_ai.html", "m1")])
    app.fake.error = TheirStackError("TheirStack is unavailable.")
    result = run_all(app.discovery, mailbox, now=NOW)
    assert result["status"] == "partial" and result["new_jobs"] == 6
    assert any("TheirStack" in note for note in result["errors"]["TheirStack and employer boards"])

    def broken(*args, **kwargs):
        raise RuntimeError("Mailbox parsing failed.")
    mailbox.run = broken
    app.fake.error = None
    result = run_all(app.discovery, mailbox, now=NOW + timedelta(minutes=1))
    assert result["status"] == "partial" and result["sources"]["outlook"]["state"] == "failed"
    assert result["errors"]["Outlook job alerts"] == ["Mailbox parsing failed."]
    assert result["sources"]["discovery"]["run"]["added"] == 1


def test_run_now_respects_disabled_sources_and_the_shared_lock(tmp_path):
    app, mailbox, inbox = combined(tmp_path, [ts_job(9001)], [])
    app.discovery.configure(app.discovery.settings().model_copy(update={"theirstack": False}))
    mailbox.auth.state = "disconnected"
    result = run_all(app.discovery, mailbox, now=NOW)
    assert result["status"] == "disabled" and not app.fake.searches() and not inbox.calls
    assert result["sources"]["outlook"]["state"] == "skipped"
    with run_lock(app.store):
        assert run_all(app.discovery, mailbox, now=NOW)["status"] == "running"
        mailbox.auth.state = "cached"
        # A scheduled Outlook check waits while Run now or another discovery holds the lock.
        assert mailbox.run(scheduled=True, now=NOW)["status"] == "running"
        assert app.discovery.run(scheduled=True, now=NOW)["status"] == "running"
    assert not inbox.calls


def test_run_all_endpoint_and_overview(tmp_path):
    inbox = Inbox([message("linkedin_confirmation_python_backend.html", "m1")])
    auth = Auth()
    with TestClient(create_app(tmp_path / "nova.sqlite3", outlook_auth=auth, outlook_inbox=inbox)) as client:
        assert client.put("/api/outlook/settings", json={"enabled": True, "mailbox": ADDRESS, "client_id": CLIENT}).status_code == 200
        auth.state = "cached"
        result = client.post("/api/discovery/run-all").json()
        assert result["new_jobs"] == 6 and result["sources"]["outlook"]["state"] == "ran"
        assert result["sources"]["discovery"]["state"] == "skipped"
        overview = client.get("/api/discovery").json()
        assert overview["combined_run"]["new_jobs"] == 6 and overview["outlook_run"]["added"] == 6
        titles = {job["title"] for job in client.get("/api/dashboard").json()["jobs"]}
        assert {"Backend Engineer", "Python Developer", "Software Engineer"} <= titles
