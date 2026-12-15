import { defineConfig } from "@playwright/test";

const LAYOUT_PORT = 5174;

/**
 * Layout checks run against the in-memory preview page (src/preview.tsx), not
 * the real backend: they assert rendered geometry (truncation, overflow) that
 * jsdom cannot measure. Keep data-dependent checks in ./e2e.
 */
export default defineConfig({
  testDir: "./layout",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: `http://127.0.0.1:${LAYOUT_PORT}`,
    viewport: { width: 1024, height: 768 },
    headless: true,
  },
  webServer: {
    command: `npx vite --port ${LAYOUT_PORT} --strictPort`,
    url: `http://127.0.0.1:${LAYOUT_PORT}/preview.html`,
    timeout: 30_000,
    reuseExistingServer: false,
  },
});
