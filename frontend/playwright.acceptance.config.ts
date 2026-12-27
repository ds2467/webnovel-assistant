import { randomUUID } from "node:crypto";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const ACCEPT_PORT = 54932;
const AUTH_PATH = resolve(dirname(fileURLToPath(import.meta.url)), ".accept-auth.json");
const credentials = loadCredentials();
const ACCEPT_DATA_DIR = mkdtempSync(join(tmpdir(), "shimo-accept-app-"));
process.env.WORKBENCH_TEST_STARTUP_TOKEN = credentials.startupToken;
process.env.WORKBENCH_TEST_CSRF_TOKEN = credentials.csrfToken;
process.env.WORKBENCH_TEST_APP_DATA = ACCEPT_DATA_DIR;
process.env.WORKBENCH_TEST_REGISTRY = join(ACCEPT_DATA_DIR, "projects.json");
process.env.WORKBENCH_TEST_AUTH_PATH = AUTH_PATH;

/**
 * Real-library acceptance: copies SHIMO_LIBRARY (default E:/网文创作) into a
 * temp directory and walks the built workbench against the real backend. The
 * original library is only read by the copy step, never written.
 */
export default defineConfig({
  testDir: "./acceptance",
  globalTeardown: "./e2e/teardown.ts",
  fullyParallel: false,
  workers: 1,
  timeout: 120_000,
  use: {
    baseURL: `http://127.0.0.1:${ACCEPT_PORT}`,
    viewport: { width: 1440, height: 960 },
    headless: true,
    screenshot: "on",
  },
  webServer: {
    command: `..\\.venv\\Scripts\\python.exe ..\\tests\\e2e\\server.py --port ${ACCEPT_PORT}`,
    url: `http://127.0.0.1:${ACCEPT_PORT}/workbench.html`,
    timeout: 30_000,
    reuseExistingServer: false,
    env: {
      WORKBENCH_TEST_STARTUP_TOKEN: credentials.startupToken,
      WORKBENCH_TEST_CSRF_TOKEN: credentials.csrfToken,
      WORKBENCH_TEST_APP_DATA: ACCEPT_DATA_DIR,
      WORKBENCH_TEST_REGISTRY: join(ACCEPT_DATA_DIR, "projects.json"),
      LOCALAPPDATA: ACCEPT_DATA_DIR,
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
