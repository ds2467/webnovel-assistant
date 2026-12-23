import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ModelMineView } from "../types/aiService";
import { AiServiceDialog } from "./AiServiceDialog";

const mine: ModelMineView = {
  channels: [
    {
      channelId: "c1",
      channelName: "DeepSeek 共享通道",
      provider: "deepseek",
      model: "deepseek-chat",
      channelActive: true,
      status: "active",
      monthlyQuota: 10,
      balance: null,
      monthCalls: 3,
      monthPromptTokens: 100,
      monthCompletionTokens: 50,
      monthTokens: 150,
      monthCost: 1.25,
      remainingQuota: 8.75,
      updatedAt: "2026-12-24T00:00:00+00:00",
    },
    {
      channelId: "c2",
      channelName: "备用兼容通道",
      provider: "compatible",
      model: "gpt-4o-mini",
      channelActive: true,
      status: null,
      monthlyQuota: null,
      balance: null,
      monthCalls: 0,
      monthPromptTokens: 0,
      monthCompletionTokens: 0,
      monthTokens: 0,
      monthCost: 0,
      remainingQuota: null,
      updatedAt: null,
    },
  ],
  totalMonthCalls: 3,
  totalMonthTokens: 150,
  totalMonthCost: 1.25,
  activeCount: 1,
  pendingCount: 0,
  quotaTimezone: "Asia/Shanghai",
  quotaMonthStart: "2026-11-30T16:00:00+00:00",
  quotaResetAt: "2026-12-31T16:00:00+00:00",
};

it("test_AI服务面板_展示额度周期与用量并可申请开通", async () => {
  const requested: ModelMineView = {
    ...mine,
    pendingCount: 1,
    channels: [
      mine.channels[0],
      { ...mine.channels[1], status: "pending" },
    ],
  };
  const api = {
    getAiService: vi.fn().mockResolvedValue(mine),
    getAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "" }),
    setAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "" }),
    requestAiService: vi.fn().mockResolvedValue(requested),
  } as unknown as WorkbenchApi;
  const onClose = vi.fn();
  render(<AiServiceDialog api={api} onClose={onClose} />);

  expect(screen.getByRole("heading", { name: "AI 服务" })).toBeInTheDocument();
  expect(await screen.findByText("DeepSeek 共享通道")).toBeInTheDocument();
  expect(screen.getByText("月额度：¥10.00")).toBeInTheDocument();
  expect(screen.getByText("剩余额度：¥8.75")).toBeInTheDocument();
  expect(screen.getByText("本月已用：¥1.2500")).toBeInTheDocument();
  expect(screen.getByLabelText("额度周期说明")).toHaveTextContent("Asia/Shanghai");
  expect(screen.getByLabelText("额度周期说明")).toHaveTextContent("下次重置");

  await userEvent.click(screen.getByRole("button", { name: "申请开通" }));
  expect(api.requestAiService).toHaveBeenCalledWith("c2");
  expect(await screen.findByRole("status")).toHaveTextContent("已提交「备用兼容通道」的开通申请");
  expect(screen.getAllByText("待审批").length).toBeGreaterThanOrEqual(2);
});

it("test_AI服务面板_可设置默认通道并透传选择", async () => {
  const twoActive: ModelMineView = {
    ...mine,
    activeCount: 2,
    channels: [mine.channels[0], { ...mine.channels[1], status: "active" }],
  };
  const api = {
    getAiService: vi.fn().mockResolvedValue(twoActive),
    getAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "c1" }),
    setAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "c2" }),
  } as unknown as WorkbenchApi;
  render(<AiServiceDialog api={api} onClose={vi.fn()} />);

  expect(await screen.findByRole("button", { name: "当前默认 · 点击恢复自动" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "设为默认通道" }));
  expect(api.setAiServiceChannel).toHaveBeenCalledWith("c2");
  expect(await screen.findByRole("status")).toHaveTextContent("已将「备用兼容通道」设为默认 AI 通道");
});