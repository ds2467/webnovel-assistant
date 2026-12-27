import type { ShellBootstrap } from "../types";
import type {
  UpdateApplyResult,
  UpdateDownloadResult,
  UpdateStatus,
} from "../types/update";
import { ApiError, type ApiEnvelope } from "./core";

type Fetcher = typeof fetch;

async function updateRequest<T>(
  bootstrap: ShellBootstrap,
  path: string,
  init: RequestInit = {},
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${bootstrap.startupToken}`);
  if (init.body) headers.set("Content-Type", "application/json");
  if (init.method && init.method !== "GET") headers.set("X-CSRF-Token", bootstrap.csrfToken);
  const response = await fetcher(path, {
    ...init,
    headers,
    credentials: "same-origin",
  });
  let envelope: ApiEnvelope<T>;
  try {
    envelope = await response.json() as ApiEnvelope<T>;
  } catch {
    throw new ApiError("本地服务返回了无法识别的响应", "INVALID_RESPONSE", response.status);
  }
  if (!response.ok) {
    throw new ApiError(envelope.message, String(envelope.code), response.status);
  }
  return envelope.data;
}

export function checkForUpdate(
  bootstrap: ShellBootstrap,
  refresh = false,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<UpdateStatus> {
  const query = refresh ? "?refresh=true" : "";
  return updateRequest<UpdateStatus>(bootstrap, `/api/update/check${query}`, {}, fetcher);
}

export function downloadUpdate(
  bootstrap: ShellBootstrap,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<UpdateDownloadResult> {
  return updateRequest<UpdateDownloadResult>(bootstrap, "/api/update/download", {
    method: "POST",
  }, fetcher);
}

export function applyUpdate(
  bootstrap: ShellBootstrap,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<UpdateApplyResult> {
  return updateRequest<UpdateApplyResult>(bootstrap, "/api/update/apply", {
    method: "POST",
  }, fetcher);
}