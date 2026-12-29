import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ModelConfigView } from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";

vi.mock("./CostLedgerSummary", () => ({
  CostLedgerSummary: () => <div data-testid="ledger" />,
}));

const centralConfig: ModelConfigView = {
  provider: "central",
  baseUrl: "",
  model: "deepseek-chat",
  keyConfigured: true,
  keyLabel: "已开通 1 个模型",
  profiles: [],
  activeProfileId: "",
  stats: {
    calls: 2,
    failedCalls: 0,
    totalTokens: 100,
    estimatedCostCny: 0.5,
    lastErrorCode: "",
  },
  central: {
    activeCount: 1,
    pendingCount: 0,
    totalMonthCalls: 2,
    totalMonthTokens: 100,
    totalMonthCost: 0.5,
    channels: [
      {
        channelId: "c1",
        channelName: "DeepSeek 共享通道",
        provider: "deepseek",
        model: "deepseek-chat",
        description: "通用均衡模型，适合日常写作",
        channelActive: true,
        status: "active",
        monthlyQuota: 10,
        balance: null,
        monthCalls: 2,
        monthPromptTokens: 60,
        monthCompletionTokens: 40,
        monthTokens: 100,
        monthCost: 0.5,
        remainingQuota: 9.5,
        updatedAt: null,
      },
    ],
  },
};

it("test_模型设置_空配置加载完成后水合默认档案表单", async () => {
  const localConfig: ModelConfigView = {
    provider: "deepseek",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
    keyConfigured: true,
    keyLabel: "已配置",
    activeProfileId: "default",
    profiles: [{
      id: "default", name: "默认配置", provider: "deepseek",
      baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
      keyConfigured: true, keyLabel: "已配置", active: true,
    }],
    stats: centralConfig.stats,
  };
  const api = { checkModelConnection: vi.fn() } as unknown as WorkbenchApi;
  const { rerender } = render(
    <ModelSettingsPanel api={api} readOnly={false} config={null} onConfigChange={() => {}} />,
  );
  expect(screen.getByLabelText("接口地址")).toHaveValue("");

  rerender(
    <ModelSettingsPanel api={api} readOnly={false} config={localConfig} onConfigChange={() => {}} />,
  );

  await waitFor(() => expect(screen.getByLabelText("接口地址")).toHaveValue("https://api.deepseek.com/v1"));
  expect(screen.getByLabelText("模型名")).toHaveValue("deepseek-chat");
  expect(screen.getByLabelText("配置名称")).toHaveValue("默认配置");
});

it("test_模型设置_中心态只保留模型下拉框且不展示本地Key表单", () => {
  const api = {
    checkModelConnection: vi.fn(),
  } as unknown as WorkbenchApi;
  render(
    <ModelSettingsPanel
      api={api}
      readOnly={false}
      config={centralConfig}
      onConfigChange={() => {}}
    />,
  );

  const select = screen.getByLabelText("模型通道");
  expect(select).toBeInTheDocument();
  expect(screen.queryByText(/当前使用中心共享 AI 服务/)).not.toBeInTheDocument();
  expect(screen.queryByText(/API Key 只保存在中心服务/)).not.toBeInTheDocument();
  expect(screen.queryByText(/月额度按北京时间每月 1 日 0 点重置/)).not.toBeInTheDocument();
  expect(screen.queryByText(/已开通：/)).not.toBeInTheDocument();
  expect(screen.queryByLabelText(/API Key/i)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /保存/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "连通性检查" })).not.toBeInTheDocument();
  expect(screen.getByTestId("ledger")).toBeInTheDocument();
});

it("test_模型设置_中心态可在写作页直接切换模型通道", async () => {
  const secondChannel = {
    ...centralConfig.central!.channels[0],
    channelId: "c2",
    channelName: "GLM-5.3-Flash（glm-5-3-flash-260828）",
    model: "glm-5-3-flash-260828",
    monthlyQuota: 50,
    remainingQuota: 49,
  };
  const config: ModelConfigView = {
    ...centralConfig,
    model: "deepseek-chat",
    activeProfileId: "c1",
    central: {
      ...centralConfig.central!,
      activeCount: 2,
      channels: [centralConfig.central!.channels[0], secondChannel],
    },
  };
  const nextConfig: ModelConfigView = {
    ...config,
    model: secondChannel.model,
    activeProfileId: "c2",
  };
  const api = {
    setAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "c2" }),
    getModelConfig: vi.fn().mockResolvedValue(nextConfig),
    checkModelConnection: vi.fn(),
  } as unknown as WorkbenchApi;
  const onConfigChange = vi.fn();
  const user = userEvent.setup();
  render(
    <ModelSettingsPanel
      api={api}
      readOnly={false}
      config={config}
      onConfigChange={onConfigChange}
    />,
  );

  const select = screen.getByLabelText("模型通道") as HTMLSelectElement;
  expect(select.value).toBe("c1");
  expect(screen.getByRole("option", { name: "GLM-5.3-Flash" })).toBeInTheDocument();
  await user.selectOptions(select, "c2");

  await waitFor(() => expect(api.setAiServiceChannel).toHaveBeenCalledWith("c2"));
  await waitFor(() => expect(onConfigChange).toHaveBeenCalledWith(nextConfig));
});

it("test_模型设置_当前模型名旁悬停提示展示所选模型的特点说明", async () => {
  const speedChannel = {
    ...centralConfig.central!.channels[0],
    channelId: "c2",
    channelName: "智慧Pro版",
    model: "glm-5-4-261123",
    description: "最新一代 GLM 旗舰，适合世界观、大纲和复杂改稿",
  };
  const config: ModelConfigView = {
    ...centralConfig,
    model: speedChannel.model,
    activeProfileId: "c2",
    central: {
      ...centralConfig.central!,
      channels: [centralConfig.central!.channels[0], speedChannel],
    },
  };
  const api = { checkModelConnection: vi.fn() } as unknown as WorkbenchApi;
  render(
    <ModelSettingsPanel
      api={api}
      readOnly={false}
      config={config}
      onConfigChange={() => {}}
    />,
  );

  expect(screen.getByText("当前模型")).toBeInTheDocument();
  const current = screen.getByLabelText(`智慧Pro版：${speedChannel.description}`);
  expect(current).toHaveTextContent("智慧Pro版");
  expect(current).not.toHaveTextContent(speedChannel.description);
  // 说明浮层按需挂到 body 并用 fixed 定位，避免被右栏滚动容器裁剪
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  await userEvent.hover(current);
  const tooltip = await screen.findByRole("tooltip");
  expect(tooltip).toHaveTextContent(speedChannel.description);
  expect(tooltip.parentElement).toBe(document.body);
  expect(tooltip).toHaveStyle({ position: "fixed" });
  expect(current).toHaveAttribute("aria-describedby", tooltip.id);
  await userEvent.unhover(current);
  await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
  fireEvent.focus(current);
  expect(await screen.findByRole("tooltip")).toHaveTextContent(speedChannel.description);
  fireEvent.blur(current);
  await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
  // 未选中的模型说明不会一直铺在界面上
  expect(screen.queryByText(centralConfig.central!.channels[0].description!)).not.toBeInTheDocument();
});