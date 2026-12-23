import pytest

from backend.store import Store


@pytest.fixture(autouse=True)
def seed_isolated_job_fixtures(monkeypatch):
    monkeypatch.setattr(Store, "seed_test_jobs", True)


@pytest.fixture(autouse=True)
def isolate_theirstack_credential(monkeypatch):
    monkeypatch.delenv("THEIRSTACK_API_KEY", raising=False)
    monkeypatch.setattr("backend.theirstack.windows_user_key", lambda: "")


@pytest.fixture(autouse=True)
def block_real_network(monkeypatch):
    """Tests never reach the internet. Tests of the fetch policy replace the connection class themselves."""
    def refuse(self):
        raise OSError("Network access is disabled in tests.")
    monkeypatch.setattr("backend.public_fetch.PinnedConnection.connect", refuse)
