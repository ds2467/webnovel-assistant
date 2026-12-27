import { randomUUID } from "node:crypto";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const TEST_PORT = 54931;
const SERVER_TIMEOUT_MS = 30_000;
const AUTH_PATH = resolve(dirname(fileURLToPath(import.meta.url)), ".e2e-auth.json");
const credentials = loadCredentials();
const TEST_DATA_DIR = mkdtempSync(join(tmpdir(), "shimo-e2e-app-"));
process.env.WORKBENCH_TEST_STARTUP_TOKEN = credentials.startupToken;
process.env.WORKBENCH_TEST_CSRF_TOKEN = credentials.csrfToken;
process.env.WORKBENCH_TEST_APP_DATA = TEST_DATA_DIR;
process.env.WORKBENCH_TEST_REGISTRY = join(TEST_DATA_DIR, "projects.json");
process.env.WORKBENCH_TEST_AUTH_PATH = AUTH_PATH;

export default defineConfig({
  testDir: "./e2e",
  globalTeardown: "./e2e/teardown.ts",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: `http://127.0.0.1:${TEST_PORT}`,
    viewport: { width: 1440, height: 960 },
    headless: true,
    screenshot: "on",
  },
  webServer: {
    command: `..\\.venv\\Scripts\\python.exe ..\\tests\\e2e\\server.py --port ${TEST_PORT}`,
    url: `http://127.0.0.1:${TEST_PORT}/workbench.html`,
    timeout: SERVER_TIMEOUT_MS,
    reuseExistingServer: false,
    env: {
      WORKBENCH_TEST_STARTUP_TOKEN: credentials.startupToken,
      WORKBENCH_TEST_CSRF_TOKEN: credentials.csrfToken,
      WORKBENCH_TEST_APP_DATA: TEST_DATA_DIR,
      WORKBENCH_TEST_REGISTRY: join(TEST_DATA_DIR, "projects.json"),
      LOCALAPPDATA: TEST_DATA_DIR,
    },
  },
});

function loadCredentials(): { startupToken: string; csrfToken: string } {
  try {
    return JSON.parse(readFileSync(AUTH_PATH, "utf-8"));
  } catch {
    const generated = { startupToken: randomUUID(), csrfToken: randomUUID() };
    writeFileSync(AUTH_PATH, JSON.stringify(generated), { flag: "wx", mode: 0o600 });
    return generated;
  }
}
