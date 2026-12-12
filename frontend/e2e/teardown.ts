import { rm } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** Remove the short-lived random credentials after the test server stops. */
export default async function removeTestCredentials() {
  await rm(resolve(dirname(fileURLToPath(import.meta.url)), "../.e2e-auth.json"), { force: true });
}
