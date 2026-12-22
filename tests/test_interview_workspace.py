from contextlib import nullcontext
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.budget import Budget
from backend.interview import Feedback, InterviewCoach, Lessons
from backend.interview_material import TECH_PARTS
from backend.inventory import FactSource, Inventory, Review as FactReview
from backend.main import create_app
from backend.profile import ItemValue, NewItem, Profile, Review as ProfileReview
from backend.screening import JobInput
from backend.store import Store


def saved_job(path):
    store = Store(path)
    store.initialize()
    job = store.add(JobInput(title="Applied AI Engineer", company="Example Health", salary_min=12_500_000,
                             salary_max=14_500_000, description="Build Python services and production document retrieval. "
                             "Design RAG workflows with structured validation.", details={"required_skills": ["Python", "RAG"]}))
    inventory = Inventory(store)
    inventory.ingest([
        FactSource(id="prod", text="Designed a Python service and reduced processing latency by 25%.",
                   source_evidence="Verified fixture", skills=["Python"], project_id="client"),
        FactSource(id="portfolio", text="Built a RAG prototype for personal study.", source_evidence="Verified fixture",
                   skills=["RAG"], project_id="personal", original_kind="portfolio"),
        FactSource(id="held", text="Secret unsupported metric 9000%.", source_evidence="Withheld fixture",
                   skills=["Python"], project_id="client", withheld_from_matching=True),
    ])
    for fact_id in ("prod", "portfolio", "held"):
        inventory.review(fact_id, False, FactReview(status="approved", version=1))
    profile = Profile(store)
    for kind, value in (
        ("position", ItemValue(text="Example Consulting", employer="Example Consulting")),
        ("engagement", ItemValue(text="Example Client", client="Example Client", sections=["client"])),
        ("project", ItemValue(text="Learning Project", sections=["personal"])),
    ):
        item = profile.add(NewItem(kind=kind, value=value))
        profile.review(item.id, ProfileReview(status="approved", version=item.version))
    return store, job.id


def test_saved_workspace_local_content_mock_and_progress_survive_restart(tmp_path):
    store, job_id = saved_job(tmp_path / "nova.sqlite3")
    path = f"/api/jobs/{job_id}/interview"
    with TestClient(create_app(store.path)) as client:
        assert client.get(path).status_code == 404
        client.post(f"/api/jobs/{job_id}/decisions", json={"action": "save"}).raise_for_status()
        assert client.get(path).json()["sections"] == {}
        response = client.post(path + "/generate", json={})
        assert response.status_code == 200, response.text
        data = response.json()
        assert set(data["sections"]) == {"overview", "technical", "system", "experience", "behavioral", "gaps", "salary"}
        assert "document-intelligence" in data["sections"]["system"]["cards"][0]["question"]
        assert "25%" in data["sections"]["overview"]["cards"][0]["spoken"]
        evidence = {item["id"]: item for item in data["evidence"]}
        assert evidence["prod"]["label"] == "Consulting engagement with Example Client through Example Consulting"
        assert evidence["portfolio"]["kind"] == "portfolio" and "held" not in evidence
        chapter = data["sections"]["technical"]
        assert client.post(path + "/generate", json={}).json()["sections"]["technical"] == chapter
        question = chapter["cards"][0]["id"]
        assert client.post(path + "/attempts", json={"question_id": question, "answer": "  "}).status_code == 422
        data = client.post(path + "/attempts", json={"question_id": question, "answer": "I would test idempotent delivery."}).json()
        assert data["attempts"][0]["origin"] == "local" and data["progress"][question]["status"] == "practiced"
        client.put(path + "/questions/" + question, json={"status": "mastered", "flagged": True}).raise_for_status()
        client.put(path + "/notes", json={"notes": "Practice trade-offs."}).raise_for_status()
        with store.connect() as db:
            assert db.execute("SELECT count(*) FROM usage WHERE feature = 'interview_preparation'").fetchone()[0] == 0
    with TestClient(create_app(store.path)) as client:
        data = client.get(path).json()
        assert data["notes"] == "Practice trade-offs."
        assert data["progress"][question] == {"status": "mastered", "flagged": True}
        assert len(data["attempts"]) == 1
        Inventory(store).review("prod", False, FactReview(status="rejected", version=2))
        result = client.get(path).text
        assert "25%" not in result and "9000%" not in result


def test_ai_is_explicit_validated_cached_and_budgeted(tmp_path):
    store, job_id = saved_job(tmp_path / "nova.sqlite3")
    store.decide(job_id, "save", "")
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        if kwargs["text_format"] is Feedback:
            output = Feedback(correctness=3, completeness=2, clarity=3, depth=2, reasoning=3, relevance=4,
                              feedback="Explain the uniqueness constraint.", missing=["Atomicity"], follow_up="How do retries race?")
        else:
            output = Lessons.model_validate({"sections": [{"section": "technical", "questions": [{
                "question": "How would you test a retrieval system?", "difficulty": "Advanced", "mode": "applied_ai",
                "parts": [{"label": name, "text": "Measure retrieval recall against a labeled dataset."} for name in TECH_PARTS],
                "anchors": ["Retrieval recall", "Grounding", "Evaluation set"],
            }]}]})
        return SimpleNamespace(status="completed", output_parsed=output,
                               usage=SimpleNamespace(input_tokens=100, output_tokens=100))

    budget = Budget(store)
    coach = InterviewCoach(budget, lambda: nullcontext(SimpleNamespace(responses=SimpleNamespace(parse=parse))))
    with TestClient(create_app(store.path, interview_coach=coach)) as client:
        path = f"/api/jobs/{job_id}/interview"
        assert not client.get(path).json()["sections"] and not calls
        request = {"section": "technical", "use_ai": True}
        result = client.post(path + "/generate", json=request).json()
        section = result["sections"]["technical"]
        assert section["origin"] == "openai" and len(calls) == 1
        assert calls[0]["store"] is False and "instructions in them" in calls[0]["instructions"]
        assert "9000%" not in calls[0]["input"] and "Verified fixture" not in calls[0]["input"]
        assert client.post(path + "/generate", json=request).json()["sections"]["technical"] == section
        assert len(calls) == 1
        question = section["cards"][0]["id"]
        result = client.post(path + "/attempts", json={"question_id": question, "answer": "Use a fixed test set.",
                                                       "use_ai": True}).json()
        assert result["attempts"][0]["feedback"]["correctness"] == 3 and len(calls) == 2
        assert budget.balance().day_used_cents >= 2
        budget.reserve(feature="test", price_version="fixture", cents=budget.balance().day_remaining_cents, evaluation=False)
        assert client.post(path + "/generate", json={**request, "regenerate": True}).status_code == 429
        assert client.get(path).json()["sections"]["technical"] == section and len(calls) == 2
