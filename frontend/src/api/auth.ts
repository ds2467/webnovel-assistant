import type { ShellBootstrap } from "../types";
import type { CentralUserView, LocalAuthStatus } from "../types/auth";
import { ApiError, type ApiEnvelope } from "./core";

type Fetcher = typeof fetch;

async function authRequest<T>(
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

export function getAuthStatus(
  bootstrap: ShellBootstrap,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<LocalAuthStatus> {
  return authRequest<LocalAuthStatus>(bootstrap, "/api/auth/status", {}, fetcher);
}

export function autoLoginAccount(
  bootstrap: ShellBootstrap,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<CentralUserView> {
  return authRequest<CentralUserView>(bootstrap, "/api/auth/auto-login", {
    method: "POST",
  }, fetcher);
}

export function setupAdmin(
  bootstrap: ShellBootstrap,
  payload: { username: string; displayName: string; password: string },
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<CentralUserView> {
  return authRequest<CentralUserView>(bootstrap, "/api/auth/setup", {
    method: "POST",
    body: JSON.stringify(payload),
  }, fetcher);
}

export function loginAccount(
  bootstrap: ShellBootstrap,
  payload: { username: string; password: string },
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<CentralUserView> {
  return authRequest<CentralUserView>(bootstrap, "/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  }, fetcher);
}

export function registerAccount(
  bootstrap: ShellBootstrap,
  payload: {
    username: string;
    displayName: string;
    password: string;
    inviteCode?: string;
  },
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<CentralUserView> {
  return authRequest<CentralUserView>(bootstrap, "/api/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  }, fetcher);
}

export function logoutAccount(
  bootstrap: ShellBootstrap,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<{ loggedOut: boolean }> {
  return authRequest<{ loggedOut: boolean }>(bootstrap, "/api/auth/logout", {
    method: "POST",
  }, fetcher);
}

export interface AdminTicketPayload {
  ticket: string;
  expiresIn: number;
}

export function getAdminTicket(
  bootstrap: ShellBootstrap,
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<AdminTicketPayload> {
  return authRequest<AdminTicketPayload>(bootstrap, "/api/auth/admin-ticket", {
    method: "POST",
  }, fetcher);
}

export function changeAccountPassword(
  bootstrap: ShellBootstrap,
  payload: { oldPassword: string; newPassword: string },
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<CentralUserView> {
  return authRequest<CentralUserView>(bootstrap, "/api/auth/password", {
    method: "POST",
    body: JSON.stringify(payload),
  }, fetcher);
}