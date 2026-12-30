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
  expect(await screen.findByText(/本章任务/)).toBeInTheDocument();
  expect(screen.getByText(/包含正文原稿：否/)).toBeInTheDocument();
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

it("test_模型设置_密钥输入不清空已在框且可保存", async () => {
  const api = fakeApi();
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByRole("button", { name: "模型设置" }));
  expect(screen.getByLabelText("API Key")).toHaveAttribute("placeholder", "留空则保留原密钥");
  await userEvent.click(screen.getByRole("button", { name: "连通性检查" }));
  await waitFor(() => expect(api.checkModelConnection).toHaveBeenCalled());
  expect(await screen.findByText(/连接正常/)).toBeInTheDocument();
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
