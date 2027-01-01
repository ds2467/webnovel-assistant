import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ModelConfigView } from "../types";
import { ModelSettingsModule } from "./ModelSettingsModule";

vi.mock("./CostLedgerSummary", () => ({
  CostLedgerSummary: () => <div data-testid="ledger" />,
}));

const localConfig: ModelConfigView = {
  provider: "deepseek",
  baseUrl: "https://api.deepseek.com/v1",
  model: "deepseek-chat",
  keyConfigured: true,
  keyLabel: "已配置（末尾 3456）",
  activeProfileId: "default",
  profiles: [{
    id: "default", name: "默认配置", provider: "deepseek",
    baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
    keyConfigured: true, keyLabel: "已配置（末尾 3456）", active: true,
  }],
  stats: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0003, lastErrorCode: "" },
};

const centralConfig: ModelConfigView = {
  provider: "central",
  baseUrl: "",
  model: "deepseek-chat",
  keyConfigured: true,
  keyLabel: "已开通 2 个模型",
  profiles: [],
  activeProfileId: "c1",
  stats: { calls: 2, failedCalls: 0, totalTokens: 100, estimatedCostCny: 0.5, lastErrorCode: "" },
  central: {
    activeCount: 2,
    pendingCount: 0,
    totalMonthCalls: 2,
    totalMonthTokens: 100,
    totalMonthCost: 0.5,
    channels: [
      {
        channelId: "c1", channelName: "DeepSeek 共享通道", provider: "deepseek", model: "deepseek-chat",
        description: "通用均衡模型，适合日常写作", channelActive: true, status: "active",
        monthlyQuota: 10, balance: null, monthCalls: 2, monthPromptTokens: 60, monthCompletionTokens: 40,
        monthTokens: 100, monthCost: 0.5, remainingQuota: 9.5, updatedAt: null,
      },
      {
        channelId: "c2", channelName: "豆包通用通道（均衡）", provider: "volcengine", model: "doubao-seed",
        description: "长文稳定，适合铺陈", channelActive: true, status: "active",
        monthlyQuota: 20, balance: null, monthCalls: 0, monthPromptTokens: 0, monthCompletionTokens: 0,
        monthTokens: 0, monthCost: 0, remainingQuota: 20, updatedAt: null,
      },
    ],
  },
};

it("test_模型设置页_本机模式加载配置并可连通性检查", async () => {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(localConfig),
    checkModelConnection: vi.fn().mockResolvedValue({ ok: true, latencyMs: 500, model: "deepseek-chat", code: "", message: "" }),
  } as unknown as WorkbenchApi;
  render(<ModelSettingsModule api={api} project={null} />);
  expect(await screen.findByRole("heading", { level: 1, name: "模型设置" })).toBeInTheDocument();
  expect(await screen.findByLabelText("接口地址")).toHaveValue("https://api.deepseek.com/v1");
  expect(screen.getByLabelText("API Key")).toHaveAttribute("placeholder", "留空则保留原密钥");
  await userEvent.click(screen.getByRole("button", { name: "连通性检查" }));
  await waitFor(() => expect(api.checkModelConnection).toHaveBeenCalled());
  expect(await screen.findByText(/连接正常/)).toBeInTheDocument();
});

it("test_模型设置页_客户端模式只保留模型通道下拉框", async () => {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(centralConfig),
    setAiServiceChannel: vi.fn().mockResolvedValue(centralConfig),
  } as unknown as WorkbenchApi;
  render(<ModelSettingsModule api={api} project={null} />);
  const select = await screen.findByRole("combobox", { name: "模型通道" });
  expect(Array.from((select as HTMLSelectElement).options).map((option) => option.textContent))
    .toEqual(["DeepSeek 共享通道", "豆包通用通道"]);
  expect(screen.queryByLabelText("API Key")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "保存配置" })).not.toBeInTheDocument();
  await userEvent.selectOptions(select, "c2");
  await waitFor(() => expect(api.setAiServiceChannel).toHaveBeenCalledWith("c2"));
});

it("test_模型设置页_读取失败时可重试", async () => {
  const getModelConfig = vi.fn()
    .mockRejectedValueOnce(new Error("服务暂时不可用"))
    .mockResolvedValueOnce(localConfig);
  const api = { getModelConfig } as unknown as WorkbenchApi;
  render(<ModelSettingsModule api={api} project={null} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("服务暂时不可用");
  await userEvent.click(screen.getByRole("button", { name: "重试" }));
  expect(await screen.findByLabelText("接口地址")).toHaveValue("https://api.deepseek.com/v1");
  expect(getModelConfig).toHaveBeenCalledTimes(2);
});
