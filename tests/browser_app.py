import os
from pathlib import Path
from tempfile import gettempdir

from backend.store import Store

database = Path(os.environ["NOVA_DB_PATH"]).resolve()
if (database.parent.parent != Path(gettempdir()).resolve()
        or not database.parent.name.startswith("nova-smoke-")
        or database.name != "test.sqlite3"):
    raise RuntimeError("Browser fixtures require the isolated Playwright database.")

Store.seed_test_jobs = True

from backend.main import app
