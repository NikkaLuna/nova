from fastapi.testclient import TestClient

from backend.main import create_app


def find(data, job_id):
    return next(job for job in data["jobs"] if job["id"] == job_id)


def test_decisions_and_preferences_survive_restart(tmp_path):
    database = tmp_path / "nova.sqlite3"
    with TestClient(create_app(database)) as client:
        dashboard = client.get("/api/dashboard").json()
        assert len(dashboard["jobs"]) == 20
        assert dashboard["settings"]["first_name"] == "Andrea"
        assert sum(job["state"] == "saved" for job in dashboard["jobs"]) == 8
        saved = client.post("/api/jobs/sample-1/decisions", json={"action": "save"})
        assert saved.json()["state"] == "saved"
        assert client.post("/api/jobs/sample-1/decisions", json={"action": "save"}).json() == saved.json()
        dismissed = client.post("/api/jobs/sample-2/decisions", json={"action": "dismiss", "note": "Too much on-call"})
        assert dismissed.json()["state"] == "dismissed"
        assert client.post("/api/jobs/sample-2/decisions", json={"action": "save"}).status_code == 409
        restored = client.post("/api/jobs/edge-1/decisions", json={"action": "restore"})
        assert restored.json()["restored"] is True
        assert client.put("/api/preferences", json={"first_name": "Taylor", "mode": "passive"}).status_code == 200

    with TestClient(create_app(database)) as client:
        dashboard = client.get("/api/dashboard").json()
        assert len(dashboard["jobs"]) == 20
        assert dashboard["settings"] | {"seeded_at": None} == {
            "first_name": "Taylor", "mode": "passive", "seeded_at": None,
        }
        assert len(find(dashboard, "sample-1")["history"]) == 1
        assert find(dashboard, "sample-1")["state"] == "saved"
        assert find(dashboard, "sample-2")["history"][0]["note"] == "Too much on-call"
        assert find(dashboard, "edge-1")["screening"]["status"] == "exclude"
        assert find(dashboard, "edge-1")["restored"] is True
        restored = client.post("/api/jobs/sample-2/decisions", json={"action": "restore"}).json()
        assert restored["state"] == "new"
        assert [event["action"] for event in restored["history"]] == ["dismiss", "restore"]


def test_url_only_and_paste_completion(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        response = client.post("/api/jobs", json={"url": "https://example.invalid/jobs/42"})
        assert response.status_code == 201
        job = response.json()
        assert job["synthetic"] is False
        assert job["screening"]["status"] == "review"
        assert job["posted_at"] is None and job["verified_at"] is None and job["score"] is None
        assert any(item["rule"] == "Incomplete posting" for item in job["screening"]["findings"])
        details = {
            "url": job["url"], "title": "Fixture API Engineer", "company": "Test Co",
            "description": "Build Python APIs. <script>alert('posting text')</script>",
            "workplace": "remote", "texas": "allowed", "employment": "permanent",
            "salary_min": 12_500_000, "salary_max": 14_000_000,
        }
        updated = client.put(f"/api/jobs/{job['id']}", json=details).json()
        assert updated["screening"]["status"] == "pass"
        assert updated["description"] == details["description"]
        assert updated["first_seen"] == job["first_seen"]
        assert updated["history"][0]["action"] == "updated"
        assert client.put("/api/jobs/sample-1", json=details).status_code == 409


def test_input_validation_and_health(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        assert client.get("/api/health").json() == {"app": "Nova", "phase": 2, "mode": "offline"}
        for bad in ({}, {"url": "javascript:alert(1)"},
                    {"description": "Posting", "salary_min": 10000, "salary_max": 10}):
            assert client.post("/api/jobs", json=bad).status_code == 422
        assert client.post("/api/jobs/unknown/decisions", json={"action": "save"}).status_code == 404
        assert client.get("/api/health", headers={"Host": "remote.example"}).status_code == 400


def test_new_exclusion_requires_fresh_override(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        data = {"description": "Build APIs. Austin office work is required.", "workplace": "hybrid"}
        job = client.post("/api/jobs", json=data).json()
        url = f"/api/jobs/{job['id']}"
        assert client.post(url + "/decisions", json={"action": "restore"}).json()["restored"]
        edited = client.put(url, json=data | {"employment": "contract"}).json()
        assert edited["restored"] is False
        assert "Remote only: Workplace: hybrid" in edited["history"][-1]["note"]
        assert len(client.put(url, json=data | {"employment": "contract"}).json()["history"]) == 2
