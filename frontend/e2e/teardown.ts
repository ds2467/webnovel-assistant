import { rm } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** Remove short-lived credentials and isolated app data after the server stops. */
export default async function removeTestArtifacts() {
  const defaultAuthPath = resolve(dirname(fileURLToPath(import.meta.url)), "../.e2e-auth.json");
  await rm(process.env.WORKBENCH_TEST_AUTH_PATH ?? defaultAuthPath, { force: true });
  if (process.env.WORKBENCH_TEST_APP_DATA) {
    await rm(process.env.WORKBENCH_TEST_APP_DATA, { recursive: true, force: true });
  }
}
