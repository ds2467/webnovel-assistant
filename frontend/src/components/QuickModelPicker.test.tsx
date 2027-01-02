import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ModelConfigView } from "../types";
import { QuickModelPicker } from "./QuickModelPicker";

function baseConfig(overrides: Partial<ModelConfigView> = {}): ModelConfigView {
  return {
    provider: "central",
    baseUrl: "",
    model: "deepseek-chat",
    keyConfigured: true,
    keyLabel: "已开通 2 个模型",
    profiles: [],
    activeProfileId: "c1",
    stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
    central: {
      activeCount: 2,
      pendingCount: 1,
      totalMonthCalls: 0,
      totalMonthTokens: 0,
      totalMonthCost: 0,
      channels: [
        {
          channelId: "c1", channelName: "DeepSeek 共享通道", provider: "deepseek", model: "deepseek-chat",
          description: "", channelActive: true, status: "active",
          monthlyQuota: null, balance: null, monthCalls: 0, monthPromptTokens: 0, monthCompletionTokens: 0,
          monthTokens: 0, monthCost: 0, remainingQuota: null, updatedAt: null,
        },
        {
          channelId: "c2", channelName: "豆包通用通道（均衡）", provider: "volcengine", model: "doubao-seed",
          description: "", channelActive: true, status: "active",
          monthlyQuota: null, balance: null, monthCalls: 0, monthPromptTokens: 0, monthCompletionTokens: 0,
          monthTokens: 0, monthCost: 0, remainingQuota: null, updatedAt: null,
        },
        {
          channelId: "c3", channelName: "待审批通道", provider: "deepseek", model: "pending-model",
          description: "", channelActive: true, status: "pending",
          monthlyQuota: null, balance: null, monthCalls: 0, monthPromptTokens: 0, monthCompletionTokens: 0,
          monthTokens: 0, monthCost: 0, remainingQuota: null, updatedAt: null,
        },
        {
          channelId: "c4", channelName: "已停用通道", provider: "deepseek", model: "disabled-model",
          description: "", channelActive: true, status: "disabled",
          monthlyQuota: null, balance: null, monthCalls: 0, monthPromptTokens: 0, monthCompletionTokens: 0,
          monthTokens: 0, monthCost: 0, remainingQuota: null, updatedAt: null,
        },
      ],
    },
    ...overrides,
  };
}

it("test_右栏模型下拉_客户端模式只列已开通模型并可切换通道", async () => {
  const initial = baseConfig();
  const refreshed = baseConfig({ activeProfileId: "c2", model: "doubao-seed" });
  const onChange = vi.fn();
  const api = {
    setAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "c2" }),
    getModelConfig: vi.fn().mockResolvedValue(refreshed),
  } as unknown as WorkbenchApi;
  const { container } = render(<QuickModelPicker api={api} config={initial} onChange={onChange} />);

  const select = screen.getByRole("combobox", { name: "选择模型" });
  expect(Array.from((select as HTMLSelectElement).options).map((option) => option.textContent))
    .toEqual(["DeepSeek 共享通道", "豆包通用通道（均衡）"]);
  expect(select).toHaveValue("c1");
  // 下拉框旁边不附带任何说明文字，只渲染下拉框本身。
  expect(container.children).toHaveLength(1);
  expect(container.firstElementChild?.tagName).toBe("SELECT");

  await userEvent.selectOptions(select, "c2");
  await waitFor(() => expect(api.setAiServiceChannel).toHaveBeenCalledWith("c2"));
  await waitFor(() => expect(onChange).toHaveBeenCalledWith(refreshed));
});

it("test_右栏模型下拉_本机模式切换配置档案", async () => {
  const local = baseConfig({
    provider: "deepseek",
    activeProfileId: "p1",
    central: null,
    profiles: [
      { id: "p1", name: "默认配置", provider: "deepseek", baseUrl: "https://a", model: "m1", keyConfigured: true, keyLabel: "已配置", active: true },
      { id: "p2", name: "备用配置", provider: "deepseek", baseUrl: "https://b", model: "m2", keyConfigured: true, keyLabel: "已配置", active: false },
    ],
  });
  const next = { ...local, activeProfileId: "p2", model: "m2" };
  const onChange = vi.fn();
  const api = { activateModelProfile: vi.fn().mockResolvedValue(next) } as unknown as WorkbenchApi;
  render(<QuickModelPicker api={api} config={local} onChange={onChange} />);
  const select = screen.getByRole("combobox", { name: "选择模型" });
  await userEvent.selectOptions(select, "p2");
  await waitFor(() => expect(api.activateModelProfile).toHaveBeenCalledWith("p2"));
  expect(onChange).toHaveBeenCalledWith(next);
});

it("test_右栏模型下拉_只读或无可用模型时不渲染", () => {
  const local = baseConfig({ provider: "deepseek", central: null, profiles: [] });
  const api = {} as unknown as WorkbenchApi;
  const { container, rerender } = render(<QuickModelPicker api={api} config={local} onChange={() => {}} />);
  expect(container).toBeEmptyDOMElement();
  rerender(<QuickModelPicker api={api} config={baseConfig()} onChange={() => {}} readOnly />);
  expect(screen.getByRole("combobox", { name: "选择模型" })).toBeDisabled();
});
