import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { DraftWorkspace } from "./DraftWorkspace";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

const config = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "已配置（末尾 3456）",
  stats: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0003, lastErrorCode: "" },
};

const contextPreview = {
  blocks: [
    { key: "task", label: "本章任务", text: "雨夜抵达雾都", chars: 6 },
    { key: "characters", label: "出场人物", text: "林岚", chars: 2 },
  ],
  totalChars: 8, estimatedPromptTokens: 8, containsManuscript: false, styleSourceHash: "a".repeat(64),
};

const result = {
  candidateId: "cand-1", chapterId: "c-1", text: "雨还在下，林岚踏进客栈。",
  filteredHits: [{ term: "突然", excerpt: "突然", start: 0, end: 2 }],
  latencyMs: 800, model: "deepseek-chat", totalTokens: 160, estimatedCostCny: 0.0003,
  contextPreview, readinessLevel: "insufficient" as const, note: "依据不足",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getDraftContextPreview: vi.fn().mockResolvedValue(contextPreview),
    saveModelConfig: vi.fn().mockResolvedValue(config),
    checkModelConnection: vi.fn().mockResolvedValue({ ok: true, latencyMs: 500, model: "deepseek-chat", code: "", message: "" }),
    generateDraft: vi.fn().mockResolvedValue(result),
    getCostLedger: vi.fn().mockResolvedValue({
      totals: { calls: 0, failedCalls: 0, promptTokens: 0, completionTokens: 0, totalTokens: 0,
        estimatedCostCny: 0, lastErrorCode: "", byOperation: {} },
      entries: [], droppedEntries: 0, maxEntries: 200, updatedAt: null,
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_草稿面板_展示上下文预览且声明不含正文", async () => {
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly={false} />);
  const fold = screen.getByText("查看发送内容").closest("details");
  expect(fold).not.toBeNull();
  expect(fold).not.toHaveAttribute("open");
  expect(await screen.findByText(/本章任务/)).toBeInTheDocument();
  expect(screen.getByText(/包含正文原稿：否/)).toBeInTheDocument();
});

it("test_右栏顶部_模型下拉框无说明文字且可切换当前模型", async () => {
  const channel = {
    channelId: "c1", channelName: "DeepSeek 共享通道", provider: "deepseek", model: "deepseek-chat",
    description: "", channelActive: true, status: "active" as const,
    monthlyQuota: null, balance: null, monthCalls: 0, monthPromptTokens: 0, monthCompletionTokens: 0,
    monthTokens: 0, monthCost: 0, remainingQuota: null, updatedAt: null,
  };
  const channel2 = { ...channel, channelId: "c2", channelName: "豆包通用通道（均衡）", model: "doubao-seed" };
  const centralConfig = {
    ...config, provider: "central", keyLabel: "已开通 2 个模型", activeProfileId: "c1", profiles: [],
    model: "deepseek-chat",
    central: { activeCount: 2, pendingCount: 0, totalMonthCalls: 0, totalMonthTokens: 0, totalMonthCost: 0, channels: [channel, channel2] },
  };
  const api = fakeApi({
    getModelConfig: vi.fn().mockResolvedValueOnce(centralConfig)
      .mockResolvedValueOnce({ ...centralConfig, activeProfileId: "c2", model: "doubao-seed" }),
    setAiServiceChannel: vi.fn().mockResolvedValue({ channelId: "c2" }),
  });
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  const select = await screen.findByRole("combobox", { name: "选择模型" });
  const heading = select.closest(".s1-section-heading") as HTMLElement;
  expect(Array.from((select as HTMLSelectElement).options).map((option) => option.textContent))
    .toEqual(["DeepSeek 共享通道", "豆包通用通道（均衡）"]);
  // 标题栏里只有标题和下拉框，没有额外的模型说明文字。
  expect(heading.textContent).toBe("候选草稿 · 雨夜DeepSeek 共享通道豆包通用通道（均衡）");
  await userEvent.selectOptions(select, "c2");
  await waitFor(() => expect(api.setAiServiceChannel).toHaveBeenCalledWith("c2"));
  await waitFor(() => expect(screen.getByRole("combobox", { name: "选择模型" })).toHaveValue("c2"));
});

it("test_生成草稿_未勾选确认时按钮禁用且提示", async () => {
  const api = fakeApi();
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  const button = screen.getByRole("button", { name: "生成候选草稿" });
  expect(button).toBeDisabled();
  await userEvent.click(screen.getByLabelText("确认发送上下文"));
  expect(button).toBeEnabled();
  await userEvent.click(button);
  await waitFor(() => expect(api.generateDraft).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});

it("test_生成结果_提示禁用词与候选落点正文未改", async () => {
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成候选草稿" }));
  expect(await screen.findByText(/已存入候选，正文未改动/)).toBeInTheDocument();
  expect(screen.getByText(/发现 1 处禁用词/)).toBeInTheDocument();
  expect(screen.getByText("雨还在下，林岚踏进客栈。")).toBeInTheDocument();
});

it("test_生成结果_截断时显示不完整警告", async () => {
  const api = fakeApi({ generateDraft: vi.fn().mockResolvedValue({ ...result, truncated: true }) });
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成候选草稿" }));
  expect(await screen.findByText(/模型输出达到长度上限/)).toBeInTheDocument();
});

it("test_右栏工作面不再内嵌模型设置入口", async () => {
  const api = fakeApi();
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  // 模型设置统一收进左侧全局导航「模型设置」，右侧助手栏工作面不再重复提供入口。
  expect(screen.queryByRole("button", { name: "模型设置" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "收起模型设置" })).not.toBeInTheDocument();
  expect(screen.queryByLabelText("API Key")).not.toBeInTheDocument();
});

it("test_只读模式_生成与保存按钮禁用", async () => {
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送上下文"));
  expect(screen.getByRole("button", { name: "生成候选草稿" })).toBeDisabled();
});

it("test_无章节_提示先打开正文", async () => {
  render(<DraftWorkspace projectId="p1" chapter={null} api={fakeApi()} readOnly={false} />);
  expect(screen.getByText(/请先打开一章正文/)).toBeInTheDocument();
});
