import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  build: {
    outDir: "../app/static",
    emptyOutDir: true,
    rollupOptions: {
      input: {
        workbench: resolve(__dirname, "workbench.html"),
        admin: resolve(__dirname, "admin.html"),
      },
      output: {
        manualChunks(id) {
          if (id.includes("node_modules")) return "react-vendor";
          if (id.includes("/src/components/") || id.includes("\\src\\components\\")) {
            return "ui-components";
          }
          return undefined;
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    css: true,
    testTimeout: 20000,
    hookTimeout: 20000,
  },
});
