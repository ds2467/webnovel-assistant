import type { CentralUserView, RegistrationMode, UserRole, UserStatus } from "./auth";
import type { ModelGrantStatus } from "./aiService";

export interface ClientStatsReport {
  workCount: number;
  chapterCount: number;
  totalWords: number;
  todayWords: number;
  clientVersion: string;
}

export interface ClientStatsView {
  userId: string;
  workCount: number;
  chapterCount: number;
  totalWords: number;
  todayWords: number;
  clientVersion: string;
  reportedAt: string;
}

export interface AdminUserView {
  user: CentralUserView;
  stats: ClientStatsView | null;
  activeModelCount: number;
}

export interface AdminOverview {
  accountTotal: number;
  accountActive: number;
  accountNewToday: number;
  activeToday: number;
  activeLast7Days: number;
  workTotal: number;
  chapterTotal: number;
  wordTotal: number;
  todayWordTotal: number;
  reportedAccountCount: number;
  staleAccountCount: number;
  lastReportedAt: string | null;
  serverTime: string;
  aiCallsToday: number;
  aiCallsMonth: number;
  aiFailedMonth: number;
  aiTokensMonth: number;
  aiCostToday: number;
  aiCostMonth: number;
  aiCost7Days: number;
}

export interface AdminAuditView {
  id: number;
  actorId: string;
  actorUsername: string;
  action: string;
  targetType: string;
  targetId: string;
  detail: string;
  createdAt: string;
}

export interface LoginAuditView {
  id: number;
  username: string;
  userId: string | null;
  ok: boolean;
  reason: string;
  ip: string;
  createdAt: string;
}

export interface LoginAuditPage {
  items: LoginAuditView[];
  total: number;
  limit: number;
  offset: number;
}

export interface InvitationView {
  id: string;
  code: string;
  createdBy: string;
  expiresAt: string | null;
  maxUses: number;
  usedCount: number;
  status: "active" | "used" | "revoked" | "expired";
  note: string;
  createdAt: string;
}

export interface RegistrationSettingsView {
  registrationMode: RegistrationMode;
}

export interface AdminResetPasswordResult {
  userId: string;
  temporaryPassword: string;
}

export interface AdminUserCreatePayload {
  username: string;
  displayName: string;
  password: string;
  role: UserRole;
  mustChangePassword: boolean;
}

export interface AdminUserUpdatePayload {
  displayName?: string;
  role?: UserRole;
  status?: UserStatus;
}

export interface InvitationCreatePayload {
  note: string;
  maxUses: number;
  expiresAt?: string | null;
}

export type ModelProvider = "deepseek" | "compatible";

export interface ModelChannelView {
  id: string;
  name: string;
  provider: ModelProvider;
  baseUrl: string;
  model: string;
  keyConfigured: boolean;
  keyHint: string;
  active: boolean;
  priceIn: number | null;
  priceOut: number | null;
  disableThinking: boolean;
  description: string;
  updatedBy: string;
  updatedAt: string;
}

export interface ModelChannelCreatePayload {
  name: string;
  provider: ModelProvider;
  baseUrl: string;
  model: string;
  apiKey: string;
  active?: boolean;
  priceIn?: number | null;
  priceOut?: number | null;
  disableThinking?: boolean;
  description?: string;
}

export interface ModelChannelUpdatePayload {
  name?: string;
  provider?: ModelProvider;
  baseUrl?: string;
  model?: string;
  apiKey?: string;
  active?: boolean;
  priceIn?: number | null;
  priceOut?: number | null;
  disableThinking?: boolean;
  description?: string;
}

export interface ModelChannelTestResult {
  ok: boolean;
  latencyMs: number;
  model: string;
  code: string;
  message: string;
}

export interface AdminModelGrantView {
  userId: string;
  username: string;
  displayName: string;
  channelId: string;
  channelName: string;
  channelModel: string;
  status: ModelGrantStatus;
  monthlyQuota: number | null;
  balance: number | null;
  approvedBy: string | null;
  approvedByUsername: string;
  note: string;
  updatedAt: string;
  monthCalls: number;
  monthTokens: number;
  monthCost: number;
}

export interface ModelGrantApprovePayload {
  monthlyQuota: number | null;
  balance?: number | null;
}

export interface ModelGrantUpdatePayload {
  status?: ModelGrantStatus;
  monthlyQuota?: number | null;
  balance?: number | null;
  note?: string;
}

export interface AdminUsageSummary {
  calls: number;
  failedCalls: number;
  successRate: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  cost: number;
}

export interface AdminUsageBucket {
  key: string;
  label: string;
  calls: number;
  failedCalls: number;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  cost: number;
}

export interface AdminUsageRecordView {
  id: number;
  userId: string;
  username: string;
  displayName: string;
  channelId: string;
  channelName: string;
  model: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  cost: number;
  ok: boolean;
  errorCode: string;
  operation: string;
  latencyMs: number;
  createdAt: string;
}

export interface AdminUsageReport {
  summary: AdminUsageSummary;
  byUser: AdminUsageBucket[];
  byChannel: AdminUsageBucket[];
  records: AdminUsageRecordView[];
  start: string | null;
  end: string | null;
}