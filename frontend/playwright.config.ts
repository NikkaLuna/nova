import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";

const database = join(mkdtempSync(join(tmpdir(), "nova-smoke-")), "test.sqlite3");
const root = resolve(import.meta.dirname, "..");

export default defineConfig({
  testDir: "./browser",
  workers: 1,
  use: {
    channel: "msedge",
    baseURL: "http://127.0.0.1:8876",
    viewport: { width: 1586, height: 992 },
  },
  webServer: {
    command: ".venv\\Scripts\\python.exe -m uvicorn tests.browser_app:app --host 127.0.0.1 --port 8876 --no-access-log",
    cwd: root,
    url: "http://127.0.0.1:8876/api/health",
    // Word is turned off so the suite is deterministic; it then covers the manual page confirmation path.
    env: { NOVA_DB_PATH: database, NOVA_WORD_CHECK: "0" },
    reuseExistingServer: false,
    stderr: "pipe",
  },
});
