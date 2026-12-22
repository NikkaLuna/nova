import pytest

from backend.store import Store


@pytest.fixture(autouse=True)
def seed_isolated_job_fixtures(monkeypatch):
    monkeypatch.setattr(Store, "seed_test_jobs", True)


@pytest.fixture(autouse=True)
def isolate_theirstack_credential(monkeypatch):
    monkeypatch.delenv("THEIRSTACK_API_KEY", raising=False)
    monkeypatch.setattr("backend.theirstack.windows_user_key", lambda: "")
