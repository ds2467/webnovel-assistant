export type ModelGrantStatus = "pending" | "active" | "rejected" | "disabled";

export interface UserModelChannelView {
  channelId: string;
  channelName: string;
  provider: string;
  model: string;
  description?: string;
  priceIn?: number | null;
  priceOut?: number | null;
  channelActive: boolean;
  status: ModelGrantStatus | null;
  monthlyQuota: number | null;
  balance: number | null;
  monthCalls: number;
  monthPromptTokens: number;
  monthCompletionTokens: number;
  monthTokens: number;
  monthCost: number;
  remainingQuota: number | null;
  updatedAt: string | null;
}

export interface ModelMineView {
  channels: UserModelChannelView[];
  totalMonthCalls: number;
  totalMonthTokens: number;
  totalMonthCost: number;
  activeCount: number;
  pendingCount: number;
  quotaTimezone: string;
  quotaMonthStart: string | null;
  quotaResetAt: string | null;
}

export interface CentralModelSummary {
  activeCount: number;
  pendingCount: number;
  totalMonthCalls: number;
  totalMonthTokens: number;
  totalMonthCost: number;
  channels: UserModelChannelView[];
}