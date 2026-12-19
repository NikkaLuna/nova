import json
from datetime import date

from fastapi.testclient import TestClient

from backend.documents import DocumentSettings
from backend.evidence import Requirement, support
from backend.inventory import Fact, FactSource, Inventory
from backend.main import create_app
from backend.openai_drafting import OpenAIDrafting, Proposal, ProposedLine
from backend.positioning import KEY, Positioning, SalaryRange, brief
from backend.tailoring import Line, fact_scores, validate_line
from tests.test_documents import FakeClient, job_input
from tests.test_streamlined_documents import ready


def settings():
    return Positioning(enabled=True, target=SalaryRange(low=125000, high=140000), preferred=130000,
                       stretch=150000, role_targets={"Applied AI Engineer": SalaryRange(low=125000, high=150000)})


def test_documents_receive_relevant_guidance_with_same_approved_fact_validation(tmp_path, monkeypatch):
    store, docs, _, _ = ready(tmp_path)
    job = store.add(job_input(title="Applied AI Engineer", description="Build LangChain workflows and LLM integrations."))
    with store.connect(write=True) as db:
        db.execute("INSERT INTO settings VALUES (?, ?)", (KEY, settings().model_dump_json()))
    captures = []

    def reply(kwargs):
        captures.append(kwargs)
        target = "summary" if "groups" in json.loads(kwargs["input"]) else "paragraph"
        return Proposal(lines=[ProposedLine(target=target, text="Managed 940 people.", fact_ids=["H-2"],
                                            rationale="unsupported")])

    monkeypatch.setenv("OPENAI_API_KEY", "offline-test-key")
    monkeypatch.setattr("backend.openai_drafting.importlib.util.find_spec", lambda _: True)
    docs.update_settings(DocumentSettings(openai=True))
    docs.drafter = OpenAIDrafting(docs.drafter.budget, client_factory=lambda: FakeClient(reply))
    resume = docs.generate(job.id, "resume")
    letter = docs.generate(job.id, "cover_letter")
    assert len(captures) == 2
    for call in captures:
        assert brief(("applied_ai",))[0] in call["instructions"]
        assert brief(("data",))[0] not in call["instructions"]
        assert "130000" not in call["input"] and "150000" not in call["input"]
        assert json.loads(call["input"])["posting"]["title"] == "Applied AI Engineer"
    assert "940" not in resume.content["summary"]["text"]
    assert all("940" not in paragraph["text"] for paragraph in letter.content["paragraphs"])


def test_local_positioning_prefers_supported_professional_evidence(tmp_path):
    store, _, _, _ = ready(tmp_path)
    job = store.add(job_input(title="Python Backend Engineer"))
    owned = FactSource(id="ownership", text="Independently architected a Python API service.",
                       source_evidence="Synthetic design review", skills=["Python", "APIs"], kind="responsibility")
    professional = Fact(source=owned, synthetic=False, status="approved", version=1)
    portfolio_source = FactSource.model_validate({**owned.model_dump(), "id": "portfolio", "original_kind": "portfolio"})
    portfolio = professional.model_copy(update={"source": portfolio_source})
    pending = professional.model_copy(update={"source": owned.model_copy(update={"id": "pending"}), "status": "pending"})
    facts = [professional, portfolio, pending]
    scores = fact_scores(job, facts, settings())
    baseline = fact_scores(job, facts)
    assert scores["ownership"] > baseline["ownership"]
    assert scores["portfolio"] == baseline["portfolio"] and scores["pending"] == baseline["pending"]
    req = Requirement(dimension="Technical ownership", topic="python", required=True, excerpt="Own Python services.")
    assert support(req, [portfolio, pending], date.today(), explicit_ownership=True) == ("gap", [])
    assert support(req, facts, date.today(), explicit_ownership=True) == ("direct", ["ownership"])
    tenure = Requirement(dimension="Experience and seniority", topic="python", required=True,
                         excerpt="Requires three years of Python.", years=3)
    assert support(tenure, facts, date.today(), explicit_ownership=True) == ("unknown", [])


def test_positioning_changes_exported_bullets_summary_and_letter_with_no_ai(tmp_path, monkeypatch):
    monkeypatch.delenv("NOVA_ENABLE_OPENAI_DRAFTING", raising=False)
    store, docs, _, _ = ready(tmp_path)
    section = next(section for item in docs.profile.items() if item.kind == "engagement"
                   for section in item.value.sections if "Harbor" in section)
    examples = [
        FactSource(id="ARCH", project_id=section, kind="responsibility", skills=["LangChain", "APIs"],
                   text="Independently architected an enterprise LangChain platform with API-grounded responses.",
                   source_evidence="Synthetic design review"),
        FactSource(id="PERF", project_id=section, kind="responsibility", skills=["LangChain"],
                   text="Reduced LangChain retry failures by 18% during the validation window.",
                   source_evidence="Synthetic validation log", measurement_scope="Fixture validation window"),
        FactSource(id="DATA", project_id=section, kind="responsibility", skills=["SQL", "data pipelines"],
                   text="Owned SQL data pipelines and reconciled warehouse records.", source_evidence="Synthetic work log"),
        FactSource(id="PORT-1", project_id="Fixture document intelligence", original_kind="Portfolio",
                   text="Built a document intelligence workflow with structured extraction.", source_evidence="Fixture project"),
        FactSource(id="PORT-2", project_id="Fixture document intelligence", original_kind="Portfolio",
                   text="Implemented RAG to retrieve relevant policy context.", source_evidence="Fixture project"),
    ]
    Inventory(store).ingest(examples)
    ai = store.add(job_input(title="Applied AI Engineer",
                             description="Build LangChain APIs. Design LangChain APIs for grounded enterprise workflows that retrieve external context."))
    data = store.add(job_input(title="Data Platform Engineer", description="Maintain SQL data pipelines and SQL warehouses."))
    original = docs.generate(ai.id, "resume")
    with store.connect(write=True) as db:
        db.execute("INSERT INTO settings VALUES (?, ?)", (KEY, settings().model_dump_json()))
    resume = docs.generate(ai.id, "resume")
    other = docs.generate(data.id, "resume")
    letter = docs.generate(ai.id, "cover_letter")
    assert resume.status == letter.status == "ready", (resume.issues, letter.issues)
    assert original.content["summary"]["fact_ids"] == []
    assert resume.content["summary"]["fact_ids"][0] == "ARCH"
    assert "Independently architected" not in resume.content["summary"]["text"]
    assert "engineering" in resume.content["summary"]["text"].lower()
    assert other.content["summary"]["fact_ids"][0] == "DATA"
    assert "ARCH" not in other.content["summary"]["fact_ids"]
    selected = [group for group in resume.content["groups"] if group["portfolio_section"]]
    assert [group["portfolio_section"] for group in selected] == ["Fixture document intelligence"]
    assert all(not group["portfolio_section"] for group in other.content["groups"])
    harbor = next(group for group in resume.content["groups"] if any("ARCH" in line["fact_ids"] for line in group["bullets"]))
    assert harbor["bullets"][0]["fact_ids"] == ["ARCH"]
    lead = letter.content["paragraphs"][1]
    assert lead["fact_ids"][0] == "ARCH" and "independently architected" in lead["text"]
    assert any("18% during the validation window" in line["text"] for line in harbor["bullets"])


def test_salary_preferences_rescore_cached_evidence_and_keep_hard_exclusions(tmp_path):
    with TestClient(create_app(tmp_path / "nova.sqlite3")) as client:
        client.post("/api/inventory", json={"id": "api", "text": "Built Python APIs.", "skills": ["Python", "APIs"],
                    "kind": "responsibility", "source_evidence": "Synthetic project log"})
        client.put("/api/inventory/personal/api", json={"status": "approved", "version": 1})
        posting = job_input(title="Python Backend Engineer", description="Build Python APIs.",
                            salary_min=12_500_000, salary_max=14_000_000).model_dump(mode="json")
        job_id = client.post("/api/jobs", json=posting).json()["id"]
        url = f"/api/jobs/{job_id}/evaluation"
        def pay(evaluation):
            return next(item["fit"] for item in evaluation["components"] if item["dimension"] == "Compensation")

        prior = client.get(url).json()
        assert pay(prior) == 100
        before = client.get("/api/budget").json()
        client.put("/api/profile/positioning", json=settings().model_dump())
        current = client.get(url).json()
        assert pay(current) == 50 and current["recorded_at"] == prior["recorded_at"]
        assert current["criteria"] == prior["criteria"]
        bad = client.post("/api/jobs/preview", json={**posting, "texas": "excluded"}).json()
        assert bad["job"]["screening"]["status"] == "exclude" and bad["evaluation"] is None
        missing = client.post("/api/jobs/preview", json={**posting, "salary_min": None, "salary_max": None}).json()
        assert pay(missing["evaluation"]) is None
        assert client.get("/api/budget").json() == before


def test_openai_cannot_turn_a_validation_result_into_a_daily_claim():
    source = FactSource(id="metric", text="Avoided 53 calls during the validation window.",
                        source_evidence="Synthetic validation log", measurement_scope="One validation window")
    fact = Fact(source=source, status="approved", version=1, synthetic=False)
    line = Line(text="Avoided 53 calls daily.", fact_ids=["metric"], origin="openai")
    assert any("cadence" in issue for issue in validate_line(line, {"metric": fact}, []))
    line.text = "Avoided 53 downstream calls."
    assert any("measurement window" in issue for issue in validate_line(line, {"metric": fact}, []))
    line.text = "Avoided 53 calls over the documented validation window."
    assert not validate_line(line, {"metric": fact}, [])


def test_openai_cannot_invent_independence_architectural_ownership_or_direct_reports():
    source = FactSource(id="contribution", text="Contributed Python APIs and mentored engineers.",
                        source_evidence="Synthetic implementation review")
    fact = Fact(source=source, status="approved", version=1, synthetic=False)
    line = Line(text="Independently architected Python APIs and managed a team of engineers.",
                fact_ids=["contribution"], origin="openai")
    problems = validate_line(line, {"contribution": fact}, [])
    for claim in ("independent or sole ownership", "architectural ownership", "personnel management"):
        assert any(claim in item for item in problems)
