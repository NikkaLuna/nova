"""Nova for the Playwright suite: an isolated database per test and no access to the owner's credentials.

POST /__test__/reset (answered only by this test server) shuts the current Nova app down and starts a new one on
a new empty database in the suite's temporary folder, so every browser test starts from the same fresh state and
tests can run alone or in any order.
"""
import os
from contextlib import AsyncExitStack
from pathlib import Path
from tempfile import gettempdir

database = Path(os.environ["NOVA_DB_PATH"]).resolve()
if (database.parent.parent != Path(gettempdir()).resolve()
        or not database.parent.name.startswith("nova-smoke-")
        or database.name != "test.sqlite3"):
    raise RuntimeError("Browser fixtures require the isolated Playwright database.")

# The suite never sees the owner's API keys, including the TheirStack key Nova reads from the Windows user
# environment, so a fresh test install behaves like one with no keys and cannot reach a paid provider.
for variable in ("THEIRSTACK_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(variable, None)
import backend.theirstack  # noqa: E402

backend.theirstack.windows_user_key = lambda: ""

from backend.main import create_app  # noqa: E402
from backend.store import Store  # noqa: E402

Store.seed_test_jobs = True
RESET = "/__test__/reset"


class FreshNova:
    """ASGI wrapper that serves the current Nova app and replaces it with a fresh one on request."""

    def __init__(self):
        self.app = None
        self.stack = None
        self.runs = 0

    async def start(self):
        if self.stack is not None:
            await self.stack.aclose()          # Runs the old app's shutdown, which stops its cleanup task.
        self.runs += 1
        folder = database.parent / f"run-{self.runs}"
        folder.mkdir()
        self.app = create_app(folder / "test.sqlite3")
        self.stack = AsyncExitStack()
        await self.stack.enter_async_context(self.app.router.lifespan_context(self.app))

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    try:
                        await self.start()
                    except Exception as error:   # Report startup failures to uvicorn instead of hanging.
                        await send({"type": "lifespan.startup.failed", "message": str(error)})
                        return
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    if self.stack is not None:
                        await self.stack.aclose()
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] == "http" and scope["path"] == RESET and scope["method"] == "POST":
            await self.start()
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        await self.app(scope, receive, send)


app = FreshNova()
