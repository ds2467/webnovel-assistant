import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { ReviewWorkspace } from "./ReviewWorkspace";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 18,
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
    { key: "settings", label: "相关设定", text: "人物·林岚：雾都剑客，左臂有旧伤", chars: 16 },
    { key: "manuscript_body", label: "本章正文（待审查）", text: "林岚推门而入。窗外雨声很大。", chars: 14 },
  ],
  totalChars: 36, estimatedPromptTokens: 36, containsManuscript: true, styleSourceHash: "",
};

const result = {
  chapterId: "c-1",
  findings: [
    { category: "人物", excerpt: "窗外雨声很大。", reason: "与前文晴天设定可能冲突", suggestion: "核对时间线", source: "林岚" },
    { category: "逻辑", excerpt: "他推门而入。", reason: "缺少开锁交代", suggestion: "", source: "" },
  ],
  citedEntries: ["林岚"],
  latencyMs: 980, model: "deepseek-chat", totalTokens: 132, estimatedCostCny: 0.0003,
  contextPreview, note: "本地设定与章卡较少。",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getReviewContextPreview: vi.fn().mockResolvedValue(contextPreview),
    saveModelConfig: vi.fn().mockResolvedValue(config),
    checkModelConnection: vi.fn().mockResolvedValue({ ok: true, latencyMs: 500, model: "deepseek-chat", code: "", message: "" }),
    generateReview: vi.fn().mockResolvedValue(result),
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_审查面板_预览声明包含本章正文", async () => {
  const api = fakeApi();
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  const fold = screen.getByText("查看发送内容").closest("details");
  expect(fold).not.toBeNull();
  expect(fold).not.toHaveAttribute("open");
  expect(await screen.findByText(/本章正文（待审查）/)).toBeInTheDocument();
  expect(screen.getByText(/包含本章正文：是/)).toBeInTheDocument();
  expect(api.getReviewContextPreview).toHaveBeenCalledWith("p1", "c-1");
});

it("test_审查生成_未勾选确认时按钮禁用_勾选后携带侧重", async () => {
  const api = fakeApi();
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  const button = screen.getByRole("button", { name: "开始 AI 审查" });
  expect(button).toBeDisabled();
  await userEvent.type(screen.getByLabelText("审查侧重"), "时间线");
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  expect(button).toBeEnabled();
  await userEvent.click(button);
  await waitFor(() => expect(api.generateReview).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", focus: "时间线", consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});

it("test_审查结果_展示可疑点与引用条目_不改正文", async () => {
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 审查" }));
  expect(await screen.findByText(/只报可疑点，未改动正文/)).toBeInTheDocument();
  expect(screen.getByLabelText("引用条目")).toHaveTextContent("引用条目：林岚");
  expect(screen.getByText("与前文晴天设定可能冲突")).toBeInTheDocument();
  expect(screen.getByText("核对方向：核对时间线")).toBeInTheDocument();
  expect(screen.getByLabelText("可疑点清单").children).toHaveLength(2);
});

it("test_审查无发现_提示未发现可疑点且不编造引用", async () => {
  const api = fakeApi({
    generateReview: vi.fn().mockResolvedValue({
      ...result, findings: [], citedEntries: [],
    }),
  });
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 审查" }));
  expect(await screen.findByText("未发现可疑点。")).toBeInTheDocument();
  expect(screen.getByLabelText("引用条目")).toHaveTextContent("未直接引用特定条目");
});

it("test_审查只读模式_按钮禁用", async () => {
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  expect(screen.getByRole("button", { name: "开始 AI 审查" })).toBeDisabled();
});

it("test_审查无章节_提示先打开正文", () => {
  render(<ReviewWorkspace projectId="p1" chapter={null} api={fakeApi()} readOnly={false} />);
  expect(screen.getByText(/请先打开一章正文，再开始 AI 审查/)).toBeInTheDocument();
});

it("test_引用给助手_引用块随审查侧重发送", async () => {
  const api = fakeApi();
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false}
    quote={{ token: 2, tab: "review", text: "林岚推门而入。", source: "第 1 章 雨夜 · 第 3 段" }} />);
  await screen.findByText(/本章任务/);
  expect(screen.getByRole("note", { name: "引用给助手的选段" })).toHaveTextContent("林岚推门而入。");
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 审查" }));
  await waitFor(() => expect(api.generateReview).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1",
    focus: "【引用 第 1 章 雨夜 · 第 3 段】林岚推门而入。",
    consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});
