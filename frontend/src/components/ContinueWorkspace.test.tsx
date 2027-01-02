import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { ContinueWorkspace } from "./ContinueWorkspace";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 18,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

const config = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "已配置（末尾 3456）",
  stats: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0003, lastErrorCode: "" },
};

const tailText = "停在客栈门口。";
const contextPreview = {
  blocks: [
    { key: "task", label: "本章任务", text: "雨夜抵达雾都", chars: 6 },
    { key: "manuscript_tail", label: "本章已写（结尾节选）", text: tailText, chars: tailText.length },
  ],
  totalChars: 6 + tailText.length, estimatedPromptTokens: 12,
  containsManuscript: true, styleSourceHash: "a".repeat(64),
};

const result = {
  candidateId: "cand-continue", chapterId: "c-1", text: "门吱呀一声开了。",
  filteredHits: [{ term: "突然", excerpt: "突然", start: 0, end: 2 }],
  latencyMs: 760, model: "deepseek-chat", totalTokens: 88, estimatedCostCny: 0.0002,
  contextPreview, readinessLevel: "insufficient" as const,
  note: "依据不足。 采纳时选「追加到末尾」即可把续写接在正文结尾。",
  tailCharsSent: tailText.length,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getContinueContextPreview: vi.fn().mockResolvedValue(contextPreview),
    saveModelConfig: vi.fn().mockResolvedValue(config),
    checkModelConnection: vi.fn().mockResolvedValue({ ok: true, latencyMs: 500, model: "deepseek-chat", code: "", message: "" }),
    generateContinue: vi.fn().mockResolvedValue(result),
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_续写面板_预览正文结尾节选并声明包含", async () => {
  const api = fakeApi();
  render(<ContinueWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  // 上下文预览与结尾节选参数默认折叠在半隐藏的「查看发送内容」里。
  const fold = screen.getByText("查看发送内容").closest("details");
  expect(fold).not.toBeNull();
  expect(fold).not.toHaveAttribute("open");
  expect(await screen.findByText(/本章已写（结尾节选）/)).toBeInTheDocument();
  expect(screen.getByText(/包含正文节选：是/)).toBeInTheDocument();
  expect(api.getContinueContextPreview).toHaveBeenCalledWith("p1", "c-1", 1200);
});

it("test_续写生成_未勾选确认时按钮禁用_勾选后携带节选与要求", async () => {
  const api = fakeApi();
  render(<ContinueWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  const button = screen.getByRole("button", { name: "生成续写候选" });
  expect(button).toBeDisabled();
  await userEvent.type(screen.getByLabelText("续写附加要求"), "收住情绪");
  await userEvent.click(screen.getByLabelText("确认发送续写上下文"));
  expect(button).toBeEnabled();
  await userEvent.click(button);
  await waitFor(() => expect(api.generateContinue).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", instruction: "收住情绪", tailChars: 1200, consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});

it("test_续写结果_提示追加采纳与禁用词_正文未改", async () => {
  render(<ContinueWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送续写上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成续写候选" }));
  expect(await screen.findByText(/已存入候选，正文未改动/)).toBeInTheDocument();
  expect(screen.getByText(/发现 1 处禁用词/)).toBeInTheDocument();
  expect(screen.getAllByText(/追加到末尾/).length).toBeGreaterThan(0);
  expect(screen.getByText("门吱呀一声开了。")).toBeInTheDocument();
});

it("test_续写只读模式_生成按钮禁用", async () => {
  render(<ContinueWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送续写上下文"));
  expect(screen.getByRole("button", { name: "生成续写候选" })).toBeDisabled();
});

it("test_续写无章节_提示先打开正文", () => {
  render(<ContinueWorkspace projectId="p1" chapter={null} api={fakeApi()} readOnly={false} />);
  expect(screen.getByText(/请先打开一章正文，再生成续写候选/)).toBeInTheDocument();
});

it("test_引用给助手_引用块随续写要求发送且不绕过确认", async () => {
  const api = fakeApi();
  const onClearQuote = vi.fn();
  render(<ContinueWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false}
    quote={{ token: 1, tab: "continue", text: "霜落剑出鞘时", source: "第 1 章 雨夜 · 第 1 段" }}
    onClearQuote={onClearQuote} />);
  await screen.findByText(/本章任务/);
  expect(screen.getByRole("note", { name: "引用给助手的选段" })).toHaveTextContent("引用 · 第 1 章 雨夜 · 第 1 段");
  expect(screen.getByRole("note", { name: "引用给助手的选段" })).toHaveTextContent("霜落剑出鞘时");
  // 引用不绕过同意门禁
  const button = screen.getByRole("button", { name: "生成续写候选" });
  expect(button).toBeDisabled();
  await userEvent.type(screen.getByLabelText("续写附加要求"), "接一句动作作结");
  await userEvent.click(screen.getByLabelText("确认发送续写上下文"));
  await userEvent.click(button);
  await waitFor(() => expect(api.generateContinue).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1",
    instruction: "接一句动作作结\n\n【引用 第 1 章 雨夜 · 第 1 段】霜落剑出鞘时",
    consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
  await userEvent.click(screen.getByRole("button", { name: "移除引用" }));
  expect(onClearQuote).toHaveBeenCalledTimes(1);
});
