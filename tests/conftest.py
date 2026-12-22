import pytest

from backend.store import Store


@pytest.fixture(autouse=True)
def seed_isolated_job_fixtures(monkeypatch):
    monkeypatch.setattr(Store, "seed_test_jobs", True)
