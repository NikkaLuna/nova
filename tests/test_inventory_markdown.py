from fastapi.testclient import TestClient

from backend.main import create_app


SAMPLE = """# Sample owner | Nova master experience inventory

## Employment and attribution
Background and source index for this synthetic test.

## Fixture project · Python services

### TEST-001 · API service
Implemented · pending review · S01

Built Python APIs for a test environment.

*Scope.* One service in the fixture project.

### TEST-002 · Withheld automation
Implemented · held · S02

**Withhold from export.** Keep this claim for reference.

### TEST-003 · Planned work
Planned · pending review · S03

Plan to build Salesforce integrations.

## Sources
S01 · Synthetic project log.
"""


def test_markdown_bulk_import_keeps_scope_and_skips_withheld_claims(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        job = client.post("/api/jobs", json={
            "title": "Fixture Engineer", "company": "Fixture Employer",
            "description": "Build Python APIs. Salesforce experience is required.",
            "workplace": "remote", "texas": "allowed", "employment": "permanent",
            "salary_min": 12_500_000,
        }).json()
        response = client.post("/api/inventory/import", json={"markdown": SAMPLE})
        assert response.json() == {"added": 3, "evaluated": 1, "profile_suggestions": 0}
        items = {entry["source"]["id"]: entry for entry in client.get("/api/inventory").json()}
        source = items["TEST-001"]["source"]
        assert source["project_id"] == "Fixture project · Python services"
        assert source["measurement_scope"] == "One service in the fixture project."
        assert source["source_references"] == "S01"
        assert source["original_review_state"] == "pending review"
        assert "Built Python APIs" in source["source_evidence"]
        assert items["TEST-002"]["source"]["withheld_from_matching"] is True
        assert items["TEST-003"]["source"]["withheld_from_matching"] is True
        result = client.get(f"/api/jobs/{job['id']}/evaluation").json()
        assert result["provisional"] is True
        assert set(result["facts"]) == {"TEST-001"}
        assert client.post("/api/inventory/import", json={"markdown": SAMPLE}).json() == {"added": 0, "evaluated": 1, "profile_suggestions": 0}


def test_markdown_import_rejects_unrecognized_files(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        assert client.post("/api/inventory/import", json={"markdown": "# A random file"}).status_code == 422
        bad = SAMPLE.replace("Implemented · held · S02", "Implemented")
        assert client.post("/api/inventory/import", json={"markdown": bad}).status_code == 422
        assert client.get("/api/inventory").json() == []
