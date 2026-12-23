import type { ApiEnvelope } from "./core";
import type {
  AdminAuditView,
  AdminModelGrantView,
  AdminOverview,
  AdminResetPasswordResult,
  AdminUsageReport,
  AdminUserCreatePayload,
  AdminUserUpdatePayload,
  AdminUserView,
  InvitationCreatePayload,
  InvitationView,
  LoginAuditPage,
  ModelChannelCreatePayload,
  ModelChannelTestResult,
  ModelChannelUpdatePayload,
  ModelChannelView,
  ModelGrantApprovePayload,
  ModelGrantUpdatePayload,
  RegistrationSettingsView,
} from "../types/admin";
import type { CentralAuthConfig, CentralUserView, RegistrationMode } from "../types/auth";
import type { ModelGrantStatus } from "../types/aiService";

type Fetcher = typeof fetch;

export class AdminApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "AdminApiError";
    this.code = code;
    this.status = status;
  }
}

export interface AdminSessionView {
  token: string;
  csrfToken: string;
  expiresAt: string;
  user: CentralUserView;
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  csrfToken = "",
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const response = await fetcher(path, {
    ...init,
    headers,
    credentials: "same-origin",
  });
  let envelope: ApiEnvelope<T>;
  try {
    envelope = await response.json() as ApiEnvelope<T>;
  } catch {
    throw new AdminApiError("中心服务返回了无法识别的响应", "INVALID_RESPONSE", response.status);
  }
  if (!response.ok) {
    throw new AdminApiError(
      envelope.message || "操作失败",
      String(envelope.code || "REQUEST_FAILED"),
      response.status,
    );
  }
  return envelope.data;
}

export function getCentralConfig(fetcher?: Fetcher): Promise<CentralAuthConfig> {
  return request<CentralAuthConfig>("/api/central/auth/config", {}, "", fetcher);
}

export function setupCentralAdmin(
  payload: { username: string; displayName: string; password: string },
  fetcher?: Fetcher,
): Promise<AdminSessionView> {
  return request<AdminSessionView>(
    "/api/central/auth/setup",
    { method: "POST", body: JSON.stringify(payload) },
    "",
    fetcher,
  );
}

export function loginCentralAdmin(
  payload: { username: string; password: string },
  fetcher?: Fetcher,
): Promise<AdminSessionView> {
  return request<AdminSessionView>(
    "/api/central/auth/login",
    { method: "POST", body: JSON.stringify(payload) },
    "",
    fetcher,
  );
}

export function exchangeAdminTicket(
  ticket: string,
  fetcher?: Fetcher,
): Promise<AdminSessionView> {
  return request<AdminSessionView>(
    "/api/central/auth/admin-ticket/exchange",
    { method: "POST", body: JSON.stringify({ ticket }) },
    "",
    fetcher,
  );
}

export function logoutCentralAdmin(csrfToken: string, fetcher?: Fetcher): Promise<{ loggedOut: boolean }> {
  return request<{ loggedOut: boolean }>(
    "/api/central/auth/logout",
    { method: "POST" },
    csrfToken,
    fetcher,
  );
}

export function getCentralMe(fetcher?: Fetcher): Promise<CentralUserView> {
  return request<CentralUserView>("/api/central/auth/me", {}, "", fetcher);
}

export function listAdminUsers(fetcher?: Fetcher): Promise<AdminUserView[]> {
  return request<AdminUserView[]>("/api/central/admin/users", {}, "", fetcher);
}

export function createAdminUser(
  csrfToken: string,
  payload: AdminUserCreatePayload,
  fetcher?: Fetcher,
): Promise<CentralUserView> {
  return request<CentralUserView>(
    "/api/central/admin/users",
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export function updateAdminUser(
  csrfToken: string,
  userId: string,
  payload: AdminUserUpdatePayload,
  fetcher?: Fetcher,
): Promise<CentralUserView> {
  return request<CentralUserView>(
    `/api/central/admin/users/${encodeURIComponent(userId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export function resetAdminUserPassword(
  csrfToken: string,
  userId: string,
  newPassword?: string,
  fetcher?: Fetcher,
): Promise<AdminResetPasswordResult> {
  return request<AdminResetPasswordResult>(
    `/api/central/admin/users/${encodeURIComponent(userId)}/reset-password`,
    {
      method: "POST",
      body: JSON.stringify(newPassword ? { newPassword } : {}),
    },
    csrfToken,
    fetcher,
  );
}

export function getAdminOverview(fetcher?: Fetcher): Promise<AdminOverview> {
  return request<AdminOverview>("/api/central/admin/stats/overview", {}, "", fetcher);
}

export function getAdminAudit(limit = 100, offset = 0, fetcher?: Fetcher): Promise<AdminAuditView[]> {
  return request<AdminAuditView[]>(
    `/api/central/admin/audit?limit=${encodeURIComponent(String(limit))}&offset=${encodeURIComponent(String(offset))}`,
    {},
    "",
    fetcher,
  );
}

export interface AdminLoginAuditQuery {
  username?: string;
  ok?: "ok" | "fail" | "";
  start?: string;
  end?: string;
  limit?: number;
  offset?: number;
}

export function getAdminLoginAudit(
  params: AdminLoginAuditQuery = {},
  fetcher?: Fetcher,
): Promise<LoginAuditPage> {
  const query = new URLSearchParams();
  if (params.username) query.set("username", params.username);
  if (params.ok) query.set("ok", params.ok);
  if (params.start) query.set("start", params.start);
  if (params.end) query.set("end", params.end);
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<LoginAuditPage>(
    `/api/central/admin/login-audit?${query.toString()}`,
    {},
    "",
    fetcher,
  );
}

export function listInvitations(fetcher?: Fetcher): Promise<InvitationView[]> {
  return request<InvitationView[]>("/api/central/admin/invitations", {}, "", fetcher);
}

export function createInvitation(
  csrfToken: string,
  payload: InvitationCreatePayload,
  fetcher?: Fetcher,
): Promise<InvitationView> {
  return request<InvitationView>(
    "/api/central/admin/invitations",
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export function revokeInvitation(
  csrfToken: string,
  invitationId: string,
  fetcher?: Fetcher,
): Promise<{ id: string; status: string }> {
  return request<{ id: string; status: string }>(
    `/api/central/admin/invitations/${encodeURIComponent(invitationId)}/revoke`,
    { method: "POST" },
    csrfToken,
    fetcher,
  );
}

export function getRegistrationSettings(fetcher?: Fetcher): Promise<RegistrationSettingsView> {
  return request<RegistrationSettingsView>(
    "/api/central/admin/settings/registration",
    {},
    "",
    fetcher,
  );
}

export function saveRegistrationSettings(
  csrfToken: string,
  registrationMode: RegistrationMode,
  fetcher?: Fetcher,
): Promise<RegistrationSettingsView> {
  return request<RegistrationSettingsView>(
    "/api/central/admin/settings/registration",
    { method: "PUT", body: JSON.stringify({ registrationMode }) },
    csrfToken,
    fetcher,
  );
}

// --- AI model channels, grants & usage ----------------------------------

export function listAdminModels(fetcher?: Fetcher): Promise<ModelChannelView[]> {
  return request<ModelChannelView[]>("/api/central/admin/models", {}, "", fetcher);
}

export function createAdminModel(
  csrfToken: string,
  payload: ModelChannelCreatePayload,
  fetcher?: Fetcher,
): Promise<ModelChannelView> {
  return request<ModelChannelView>(
    "/api/central/admin/models",
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export function updateAdminModel(
  csrfToken: string,
  channelId: string,
  payload: ModelChannelUpdatePayload,
  fetcher?: Fetcher,
): Promise<ModelChannelView> {
  return request<ModelChannelView>(
    `/api/central/admin/models/${encodeURIComponent(channelId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export function disableAdminModel(
  csrfToken: string,
  channelId: string,
  fetcher?: Fetcher,
): Promise<ModelChannelView> {
  return request<ModelChannelView>(
    `/api/central/admin/models/${encodeURIComponent(channelId)}`,
    { method: "DELETE" },
    csrfToken,
    fetcher,
  );
}

export function testAdminModel(
  csrfToken: string,
  channelId: string,
  fetcher?: Fetcher,
): Promise<ModelChannelTestResult> {
  return request<ModelChannelTestResult>(
    `/api/central/admin/models/${encodeURIComponent(channelId)}/test`,
    { method: "POST" },
    csrfToken,
    fetcher,
  );
}

export function listAdminModelGrants(
  params: { status?: string; userId?: string } = {},
  fetcher?: Fetcher,
): Promise<AdminModelGrantView[]> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.userId) query.set("userId", params.userId);
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return request<AdminModelGrantView[]>(
    `/api/central/admin/model-requests${suffix}`,
    {},
    "",
    fetcher,
  );
}

export function approveAdminModelGrant(
  csrfToken: string,
  userId: string,
  channelId: string,
  payload: ModelGrantApprovePayload,
  fetcher?: Fetcher,
): Promise<AdminModelGrantView> {
  return request<AdminModelGrantView>(
    `/api/central/admin/model-requests/${encodeURIComponent(userId)}/${encodeURIComponent(channelId)}/approve`,
    { method: "POST", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export function rejectAdminModelGrant(
  csrfToken: string,
  userId: string,
  channelId: string,
  reason: string,
  fetcher?: Fetcher,
): Promise<AdminModelGrantView> {
  return request<AdminModelGrantView>(
    `/api/central/admin/model-requests/${encodeURIComponent(userId)}/${encodeURIComponent(channelId)}/reject`,
    { method: "POST", body: JSON.stringify({ reason }) },
    csrfToken,
    fetcher,
  );
}

export function updateAdminModelGrant(
  csrfToken: string,
  userId: string,
  channelId: string,
  payload: ModelGrantUpdatePayload,
  fetcher?: Fetcher,
): Promise<AdminModelGrantView> {
  return request<AdminModelGrantView>(
    `/api/central/admin/users/${encodeURIComponent(userId)}/model-grants/${encodeURIComponent(channelId)}`,
    { method: "PUT", body: JSON.stringify(payload) },
    csrfToken,
    fetcher,
  );
}

export interface AdminUsageQuery {
  userId?: string;
  channelId?: string;
  start?: string;
  end?: string;
  limit?: number;
}

function usageQuery(params: AdminUsageQuery): string {
  const query = new URLSearchParams();
  if (params.userId) query.set("userId", params.userId);
  if (params.channelId) query.set("channelId", params.channelId);
  if (params.start) query.set("start", params.start);
  if (params.end) query.set("end", params.end);
  if (params.limit) query.set("limit", String(params.limit));
  const text = query.toString();
  return text ? `?${text}` : "";
}

export function getAdminUsage(
  params: AdminUsageQuery = {},
  fetcher?: Fetcher,
): Promise<AdminUsageReport> {
  return request<AdminUsageReport>(
    `/api/central/admin/stats/usage${usageQuery(params)}`,
    {},
    "",
    fetcher,
  );
}

export async function exportAdminUsage(
  params: AdminUsageQuery = {},
  fetcher: Fetcher = globalThis.fetch.bind(globalThis),
): Promise<Blob> {
  const response = await fetcher(
    `/api/central/admin/stats/usage/export${usageQuery(params)}`,
    { credentials: "same-origin" },
  );
  if (!response.ok) {
    let message = "导出用量明细失败";
    let code = "REQUEST_FAILED";
    try {
      const body = await response.json() as { message?: string; code?: string };
      message = body.message || message;
      code = String(body.code || code);
    } catch {
      // keep default
    }
    throw new AdminApiError(message, code, response.status);
  }
  return response.blob();
}

export type { ModelGrantStatus };