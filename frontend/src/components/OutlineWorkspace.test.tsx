import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { OutlineWorkspace } from "./OutlineWorkspace";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 18,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

const config = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "已配置（末尾 3456）",
  stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
};

const emptyLedger = {
  totals: { calls: 0, failedCalls: 0, promptTokens: 0, completionTokens: 0, totalTokens: 0,
    estimatedCostCny: 0, lastErrorCode: "", byOperation: {} },
  entries: [], droppedEntries: 0, maxEntries: 200, updatedAt: null,
};

const contextPreview = {
  blocks: [
    { key: "task", label: "本章任务", text: "雨夜抵达雾都", chars: 6 },
    { key: "characters", label: "出场人物", text: "林岚", chars: 2 },
    { key: "summaries", label: "前文摘要", text: "上一章：她带着旧剑离山", chars: 12 },
  ],
  totalChars: 20, estimatedPromptTokens: 20, containsManuscript: false, styleSourceHash: "",
};

const result = {
  chapterId: "c-1",
  scenes: [
    { index: 1, title: "客栈门前", purpose: "交代抵达与窘境",
      beats: ["雨夜敲门", "掌柜打量旧剑"], conflict: "房钱不够", turn: "二楼有人喊出他的名字" },
    { index: 2, title: "旧识重逢", purpose: "引出旧案线索",
      beats: ["上楼见故人"], conflict: "彼此隐瞒", turn: "" },
  ],
  latencyMs: 760, model: "deepseek-chat", totalTokens: 160, estimatedCostCny: 0.0002,
  contextPreview, note: "细纲只作写作参考，不会改动正文或章卡。",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getOutlineAiContextPreview: vi.fn().mockResolvedValue(contextPreview),
    generateOutlineAi: vi.fn().mockResolvedValue(result),
    getCostLedger: vi.fn().mockResolvedValue(emptyLedger),
    saveModelConfig: vi.fn().mockResolvedValue(config),
    checkModelConnection: vi.fn().mockResolvedValue({ ok: true, latencyMs: 500, model: "deepseek-chat", code: "", message: "" }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_细纲面板_预览基于章卡与摘要且不含正文", async () => {
  const api = fakeApi();
  render(<OutlineWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  expect(await screen.findByText(/本章任务/)).toBeInTheDocument();
  expect(screen.getByText(/包含正文原稿：否/)).toBeInTheDocument();
  expect(api.getOutlineAiContextPreview).toHaveBeenCalledWith("p1", "c-1");
  expect(screen.queryByText(/本章正文（/)).not.toBeInTheDocument();
});

it("test_细纲生成_未勾选确认时禁用_勾选后携带侧重与分场数", async () => {
  const api = fakeApi();
  render(<OutlineWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  const button = screen.getByRole("button", { name: "生成细纲" });
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByLabelText("分场数量"), { target: { value: "5" } });
  await userEvent.type(screen.getByLabelText("细纲附加要求"), "先抑后扬");
  await userEvent.click(screen.getByLabelText("确认发送细纲上下文"));
  expect(button).toBeEnabled();
  await userEvent.click(button);
  await waitFor(() => expect(api.generateOutlineAi).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", instruction: "先抑后扬", sceneCount: 5, consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});

it("test_细纲结果_展示分场目的节拍冲突转折_声明只读参考", async () => {
  render(<OutlineWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送细纲上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成细纲" }));
  expect(await screen.findByText(/仅参考，未改动正文与章卡/)).toBeInTheDocument();
  expect(screen.getByLabelText("细纲分场").children).toHaveLength(2);
  expect(screen.getByText("场景 1 · 客栈门前")).toBeInTheDocument();
  expect(screen.getByText("目的：交代抵达与窘境")).toBeInTheDocument();
  expect(screen.getByText("雨夜敲门")).toBeInTheDocument();
  expect(screen.getByText("冲突：房钱不够")).toBeInTheDocument();
  expect(screen.getByText("转折：二楼有人喊出他的名字")).toBeInTheDocument();
  expect(screen.getByText("细纲只作写作参考，不会改动正文或章卡。")).toBeInTheDocument();
});

it("test_细纲只读模式_按钮禁用", async () => {
  render(<OutlineWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送细纲上下文"));
  expect(screen.getByRole("button", { name: "生成细纲" })).toBeDisabled();
});

it("test_细纲失败_展示错误提示", async () => {
  const api = fakeApi({
    generateOutlineAi: vi.fn().mockRejectedValue(new Error("模型返回的细纲无法解析，请重试")),
  });
  render(<OutlineWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送细纲上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成细纲" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("模型返回的细纲无法解析，请重试");
});

it("test_细纲无章节_提示先打开正文", () => {
  render(<OutlineWorkspace projectId="p1" chapter={null} api={fakeApi()} readOnly={false} />);
  expect(screen.getByText(/请先打开一章正文，再生成细纲/)).toBeInTheDocument();
});
