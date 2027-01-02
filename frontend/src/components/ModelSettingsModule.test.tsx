import { render, screen, waitFor, within } from "@testing-library/react";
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
        description: "通用均衡模型，适合日常写作", priceIn: 0.8, priceOut: 2, channelActive: true, status: "active",
        monthlyQuota: 10, balance: null, monthCalls: 2, monthPromptTokens: 60, monthCompletionTokens: 40,
        monthTokens: 100, monthCost: 0.5, remainingQuota: 9.5, updatedAt: null,
      },
      {
        channelId: "c2", channelName: "豆包通用通道（均衡）", provider: "volcengine", model: "doubao-seed",
        description: "长文稳定，适合铺陈", priceIn: null, priceOut: 3, channelActive: true, status: "active",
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

it("test_模型设置页_客户端模式展示全部模型介绍与token单价", async () => {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(centralConfig),
  } as unknown as WorkbenchApi;
  render(<ModelSettingsModule api={api} project={null} />);
  expect(await screen.findByRole("heading", { name: "token 花费怎么算" })).toBeInTheDocument();
  expect(screen.getByText(/输入（提示词、上下文与引用）和输出（模型生成内容）分开计价/)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "全部模型" })).toBeInTheDocument();

  const deepseek = screen.getByRole("article", { name: "DeepSeek 共享通道" });
  expect(within(deepseek).getByText("通用均衡模型，适合日常写作")).toBeInTheDocument();
  expect(within(deepseek).getByText("当前使用")).toBeInTheDocument();
  expect(within(deepseek).getByText("已开通")).toBeInTheDocument();
  expect(within(deepseek).getByText("¥0.80")).toBeInTheDocument();
  expect(within(deepseek).getByText("¥2.00")).toBeInTheDocument();

  // 留空的通道单价按默认估算单价展示：输入 1 元 / 百万 token，输出按渠道配置。
  const doubao = screen.getByRole("article", { name: "豆包通用通道（均衡）" });
  expect(within(doubao).getByText("长文稳定，适合铺陈")).toBeInTheDocument();
  expect(within(doubao).queryByText("当前使用")).not.toBeInTheDocument();
  expect(within(doubao).getByText("¥1.00")).toBeInTheDocument();
  expect(within(doubao).getByText("¥3.00")).toBeInTheDocument();

  expect(screen.queryByRole("combobox", { name: "模型通道" })).not.toBeInTheDocument();
  expect(screen.queryByLabelText("API Key")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "保存配置" })).not.toBeInTheDocument();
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
