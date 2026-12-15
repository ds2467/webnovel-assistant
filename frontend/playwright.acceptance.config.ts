import { randomUUID } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const ACCEPT_PORT = 54932;
const AUTH_PATH = resolve(dirname(fileURLToPath(import.meta.url)), ".accept-auth.json");
const credentials = loadCredentials();
process.env.WORKBENCH_TEST_STARTUP_TOKEN = credentials.startupToken;
process.env.WORKBENCH_TEST_CSRF_TOKEN = credentials.csrfToken;

/**
 * Real-library acceptance: copies SHIMO_LIBRARY (default E:/网文创作) into a
 * temp directory and walks the built workbench against the real backend. The
 * original library is only read by the copy step, never written.
 */
export default defineConfig({
  testDir: "./acceptance",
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
