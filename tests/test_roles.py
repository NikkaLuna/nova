"""Role preferences: what Nova searches for and how it ranks jobs. Synthetic data only, no network."""
import json
from datetime import date

from fastapi.testclient import TestClient

from backend.discovery import Discovery
from backend.evaluation import Matching
from backend.inventory import FactSource, Inventory
from backend.main import create_app
from backend.roles import PRIMARY, RolePreferences, role_focus, role_tier
from backend.screening import JobInput
from backend.store import Store

SOFTWARE = ("Build Python backend services and REST APIs. Develop LLM applications with LangChain and Azure OpenAI. "
            "Own error handling and retries. Build Python APIs.")
WAREHOUSE = ("Build ETL and Python APIs for the data warehouse. Develop SQL stored procedures, Tableau dashboards and "
             "BI reporting. Build Python APIs.")


def job(title, description, number=1):
    return JobInput(title=title, company="Acme", url=f"https://example.invalid/{number}", description=description,
                    workplace="remote", texas="allowed", employment="permanent", salary_min=13_000_000,
                    salary_max=15_000_000)


def store_with_facts(tmp_path):
    store = Store(tmp_path / "nova.sqlite3")
    store.initialize()
    Inventory(store).ingest([FactSource(
        id="work", text="Built Python backend APIs and ETL in SQL, with LLM applications on LangChain and OpenAI, "
        "bounded retries, stored procedures and reporting", source_evidence="Synthetic work log", kind="responsibility",
        skills=["Python", "APIs", "SQL", "ETL"])])
    return store


def test_the_work_outweighs_the_title_and_preferences_rescore_at_once(tmp_path):
    store = store_with_facts(tmp_path)
    match = Matching(store)
    disguised = store.add(job("Data Engineer", SOFTWARE, 1))
    warehouse = store.add(job("Software Engineer", WAREHOUSE, 2))
    strong, weak = match.run(disguised.id)[0], match.run(warehouse.id)[0]
    assert strong.score >= 90 and strong.score > weak.score + 10      # Neither job nor candidate title is penalized.
    assert weak.placement == "opportunities_only" and "ranked lower" in weak.reason
    with TestClient(create_app(store.path)) as client:
        changed = client.post("/api/discovery/preferences", json={"roles": ["Data Engineer"], "lower_work": [],
                                                                  "priority_work": ["SQL", "ETL", "reporting"]})
        assert changed.status_code == 200 and changed.json()["secondary_roles"]      # Lists not sent are kept.
        assert client.get(f"/api/jobs/{warehouse.id}/evaluation").json()["score"] > weak.score


def test_titles_and_thin_postings():
    preferences = RolePreferences()
    assert [role_tier(title, preferences) for title in (
        "Senior Back-End Engineer", "Software Engineer, AI Platform", "Data Platform Engineer", "Solutions Consultant",
        "Senior BI Engineer", "Staff Software Engineer")] == [0, 0, 1, 2, 3, 3]
    assert role_tier("Software Engineer, Mobility", preferences) == 0      # Whole words only.
    assert role_focus("Engineer", "Great benefits.", preferences) is None


def test_former_default_roles_upgrade_and_other_settings_survive(tmp_path):
    store = store_with_facts(tmp_path)
    old = {"roles": ["Applied AI Engineer", "Data Engineer", "Technical Lead", "Robotics Engineer"], "theirstack": True,
           "credits_per_run": 7, "monthly_credit_cap": 200}
    with store.connect(write=True) as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('discovery', ?)", (json.dumps(old),))
    settings = Discovery(store).settings()
    assert settings.roles == [*PRIMARY, "Robotics Engineer"] and "Data Engineer" in settings.secondary_roles
    assert (settings.theirstack, settings.credits_per_run, settings.monthly_credit_cap) == (True, 7, 200)


def test_refresh_rescores_old_evaluations_without_spending_budget(tmp_path):
    store = store_with_facts(tmp_path)
    match = Matching(store)
    saved = store.add(job("Backend Engineer", SOFTWARE))
    match.run(saved.id)
    used = match.budget.balance().day_used_cents
    with store.connect(write=True) as db:
        db.execute("UPDATE evaluations SET fingerprint = 'older-rules'")
    assert match.current(saved.id) is None and match.refresh() == 1 and match.refresh() == 0
    assert match.current(saved.id).as_of <= date.max and match.budget.balance().day_used_cents == used
