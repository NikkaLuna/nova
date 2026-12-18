import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.inventory import FactSource, Inventory
from backend.main import create_app
from backend.openai_extraction import OptionalExtraction
from backend.posting_extraction import PostingExtractor
from backend.public_fetch import PublicFetch, PublicResponse, RetrievalError
from backend.screening import JobInput, PostingDetails
from backend.store import Store


URL = "https://job-boards.greenhouse.io/fixture/jobs/123"
API = "https://boards-api.greenhouse.io/v1/boards/fixture/jobs/123?content=true"
POSTING = {
    "id": 123, "title": "Python Engineer", "company_name": "Test Health",
    "content": """<p>Fully remote anywhere in the United States.</p>
        <p>This is a permanent position.</p><h2>Responsibilities</h2><p>Build Python APIs.</p>
        <h2>Requirements</h2><p>2+ years of Python. Bachelor’s degree required.</p>
        <h2>Preferred qualifications</h2><p>3 years using Terraform.</p>
        <h2>Benefits</h2><p>Salary $125,000 to $145,000 annually.</p>
        <p>Participate in the on-call rotation.</p><p>Up to 5% travel.</p>""",
    "first_published": "2026-01-19T12:00:00Z",
}


class FixtureFetch:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        result = self.routes[url]
        if isinstance(result, Exception):
            raise result
        return PublicResponse(url, json.dumps(result) if isinstance(result, dict) else result)

    page = get


def test_analyze_preview_is_personal_read_only_and_deduplicates(tmp_path, monkeypatch):
    transport = FixtureFetch({API: POSTING})
    path = tmp_path / "nova.sqlite3"
    monkeypatch.setenv("NOVA_ENABLE_OPENAI_EXTRACTION", "0")
    with TestClient(create_app(path, PostingExtractor(transport))) as client:
        Inventory(Store(path)).ingest([
            FactSource(id="demo-work", text="Built Python APIs", source_evidence="Synthetic work log",
                       kind="responsibility", skills=["Python", "APIs"]),
            FactSource(id="demo-portfolio", text="Built Terraform automation", source_evidence="Synthetic portfolio log",
                       kind="responsibility", skills=["Terraform"], original_kind="Portfolio"),
        ])
        draft = client.post("/api/jobs/analyze", json={"url": URL}).json()
        assert draft["provider"] == "Greenhouse public API"
        job = draft["job"]
        assert (job["title"], job["company"], job["workplace"], job["texas"], job["employment"]) == (
            "Python Engineer", "Test Health", "remote", "allowed", "permanent",
        )
        assert (job["salary_min"], job["salary_max"], job["posted_at"]) == (12_500_000, 14_500_000, "2026-01-19")
        details = job["details"]
        assert (details["required_years"], details["preferred_years"]) == (2, 3)
        assert "python" in details["required_skills"] and "terraform" in details["preferred_skills"]
        assert "degree" in details["education"] and "rotation" in details["on_call"] and "5%" in details["travel"]
        assert draft["evaluation"]["score"] is not None
        assert draft["evaluation"]["portfolio_fact_ids"] == ["demo-portfolio"]
        assert len(client.get("/api/dashboard").json()["jobs"]) == 20
        assert client.get("/api/budget").json()["day_used_cents"] == 0
        excluded = client.post("/api/jobs/preview", json=job | {"texas": "excluded"}).json()
        assert excluded["evaluation"] is None and excluded["job"]["screening"]["status"] == "exclude"
        saved = client.post("/api/jobs", json=job)
        assert saved.status_code == 201
        alias = "https://boards.greenhouse.io/fixture/jobs/123?utm_source=board"
        assert client.post("/api/jobs/analyze", json={"url": alias}).status_code == 409
        assert client.post("/api/jobs", json=job | {"url": alias}).status_code == 409
        assert transport.calls == [API]
        assert client.post("/api/jobs/analyze", json={"url": alias, "job_id": saved.json()["id"]}).status_code == 200
        assert transport.calls == [API, API]


def test_jsonld_and_unknown_salary():
    url = "https://careers.example.invalid/jobs/backend"
    payload = {"@type": "JobPosting", "title": "Backend Developer", "hiringOrganization": {"name": "Fixture"},
               "description": "<p>Build Python services.</p>", "jobLocationType": "TELECOMMUTE",
               "applicantLocationRequirements": {"name": "United States"}, "datePosted": "2026-05-01",
               "baseSalary": {"currency": "USD", "value": {"unitText": "HOUR", "minValue": 55, "maxValue": 65}}}
    page = "<script type='application/ld+json'>" + json.dumps(payload) + "</script>"
    job, _, provider = PostingExtractor(FixtureFetch({url: page})).retrieve(url)
    assert provider == "JobPosting JSON-LD"
    assert job.workplace == "remote"
    assert job.texas == job.employment == "unknown"
    assert job.salary_min is None and job.salary_max is None
    payload["validThrough"] = "2000-01-01T00:00:00Z"
    expired = "<script type='application/ld+json'>" + json.dumps(payload) + "</script>"
    with pytest.raises(RetrievalError, match="expired"):
        PostingExtractor(FixtureFetch({url: expired})).retrieve(url)


@pytest.mark.parametrize("response, status", [
    (RetrievalError("Unavailable", 410), 410),
    (RetrievalError("The site disallows automated retrieval"), 422),
    (RetrievalError("Network timeout"), 422),
    ("<html><body>Sign in</body></html>", 422),
])
def test_failure_and_manual_fallback(tmp_path, response, status):
    site = "https://career.example.invalid/posting"
    with TestClient(create_app(tmp_path / "test.sqlite3", PostingExtractor(FixtureFetch({site: response})))) as client:
        assert client.post("/api/jobs/analyze", json={"url": site}).status_code == status
        assert client.post("/api/jobs", json={"url": site, "description": "Paste for review"}).status_code == 201


def test_incomplete_and_conflicting_pay():
    job, warnings, _ = PostingExtractor(FixtureFetch({
        API: POSTING | {"content": ""}, URL: "<html>no posting content</html>",
    })).retrieve(URL)
    assert not job.description and warnings
    conflict = POSTING | {"content": POSTING["content"] + "<p>Base salary $135,000–$150,000 annually.</p>"}
    job, warnings, _ = PostingExtractor(FixtureFetch({API: conflict})).retrieve(URL)
    assert job.salary_max is None and any("conflicting" in note for note in warnings)


def test_permitted_html_excludes_application_forms():
    url = "https://careers.example.invalid/posting"
    page = """<main><h1>Technical Lead</h1><p>Build and maintain Python APIs.</p>
        <p>Annual base salary starting at $130,000.</p><form><p>Enter your phone number</p></form></main>"""
    job, _, provider = PostingExtractor(FixtureFetch({url: page})).retrieve(url)
    assert provider == "Public HTML"
    assert job.title == "Technical Lead" and not job.company
    assert "phone number" not in job.description
    assert job.salary_min == 13_000_000 and job.salary_max is None


@pytest.mark.parametrize(("site", "endpoint", "payload", "provider"), [
    ("https://jobs.lever.co/test/12345678-1234-1234-1234-123456789abc",
     "https://api.lever.co/v0/postings/test/12345678-1234-1234-1234-123456789abc?mode=json",
     {"id": "12345678-1234-1234-1234-123456789abc", "text": "API Engineer", "companyName": "Fixture",
      "descriptionPlain": "Build APIs", "workplaceType": "hybrid",
      "salaryRange": {"currency": "USD", "interval": "per-year", "min": 120000, "max": 140000}},
     "Lever public API"),
    ("https://jobs.ashbyhq.com/test/12345678-1234-1234-1234-123456789abc",
     "https://api.ashbyhq.com/posting-api/job-board/test?includeCompensation=true",
     {"jobs": [{"jobUrl": "https://jobs.ashbyhq.com/test/12345678-1234-1234-1234-123456789abc",
                "title": "API Engineer", "companyName": "Fixture", "descriptionPlain": "Build APIs",
                "workplaceType": "Hybrid", "compensation": {"compensationTiers": [{"components": [
                    {"compensationType": "Salary", "currencyCode": "USD", "interval": "YEAR",
                     "minValue": 120000, "maxValue": 140000},
                ]}]}}]}, "Ashby public API"),
])
def test_supported_board_fixture(site, endpoint, payload, provider):
    job, _, label = PostingExtractor(FixtureFetch({endpoint: payload})).retrieve(site)
    assert job.title == "API Engineer" and job.workplace == "hybrid"
    assert job.salary_min == 12_000_000
    assert label == provider


def test_public_fetch_blocks_private_dns_and_honors_robots(monkeypatch):
    monkeypatch.setattr("backend.public_fetch.socket.getaddrinfo", lambda *a, **k: [
        (2, 1, 6, "", ("127.0.0.1", 443)),
    ])
    with pytest.raises(RetrievalError, match="public network addresses"):
        PublicFetch().get("https://test.example.invalid")

    transport = PublicFetch()
    monkeypatch.setattr(transport, "get", lambda url: PublicResponse(url, "User-agent: *\nDisallow: /private"))
    with pytest.raises(RetrievalError, match="disallows"):
        transport.page("https://test.example.invalid/private/job")


def test_optional_ai_uses_only_grounded_public_text_and_reserves_once(monkeypatch):
    import sys
    from backend.openai_extraction import Enrichment, QuotedField

    attempts = []

    class FakeSDK:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
            self.responses = self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def parse(self, **kwargs):
            attempts.append(kwargs)
            assert not kwargs["store"] and "tools" not in kwargs
            assert kwargs["input"] == "The role includes business trips."
            return SimpleNamespace(usage=SimpleNamespace(input_tokens=200, output_tokens=50),
                                   output_parsed=Enrichment(fields=[
                                       QuotedField(field="travel", excerpt="The role includes business trips."),
                                       QuotedField(field="clearance", excerpt="Fabricated requirement"),
                                   ]))

    reserved, reconciled = [], []
    budget = SimpleNamespace(reserve=lambda **values: reserved.append(values) or "attempt",
                             reconcile=lambda *values: reconciled.append(values))
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeSDK, OpenAIError=RuntimeError))
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("NOVA_ENABLE_OPENAI_EXTRACTION", "1")
    adapter = OptionalExtraction(budget)
    job = JobInput(description="The role includes business trips.", details=PostingDetails())
    updated, _ = adapter.enrich(job)
    assert updated.details.travel and not updated.details.clearance
    assert adapter.enrich(job)[0] == updated
    assert len(attempts) == len(reserved) == len(reconciled) == 1
