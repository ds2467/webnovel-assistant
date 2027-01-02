import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { DeflavorWorkspace } from "./DeflavorWorkspace";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 20,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const emptyChapter: ChapterMetadata = { ...chapter, wordCount: 0 };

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

const bodyText = "他缓缓地抽出了长剑，仿佛一切都静止了。";
const contextPreview = {
  blocks: [
    { key: "task", label: "本章任务", text: "雨夜抵达雾都", chars: 6 },
    { key: "manuscript_body", label: "本章正文（待去味）", text: bodyText, chars: bodyText.length },
    { key: "style_params", label: "风格参数（参考）", text: "平均句长≈14字", chars: 9 },
  ],
  totalChars: 35, estimatedPromptTokens: 35, containsManuscript: true, styleSourceHash: "a".repeat(64),
};

const result = {
  candidateId: "cand-deflavor", chapterId: "c-1",
  text: "他抽出长剑，剑身映着雪光。",
  filteredHits: [{ term: "仿佛", excerpt: "仿佛", start: 0, end: 2 }],
  latencyMs: 880, model: "deepseek-chat", totalTokens: 160, estimatedCostCny: 0.0002,
  contextPreview, note: "去味改写已存入「候选」面板；采纳时选「替换正文」应用到正文，采纳前正文不变，采纳后可回滚。",
  originalChars: 20, rewrittenChars: 13,
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getDeflavorContextPreview: vi.fn().mockResolvedValue(contextPreview),
    generateDeflavor: vi.fn().mockResolvedValue(result),
    getCostLedger: vi.fn().mockResolvedValue(emptyLedger),
    saveModelConfig: vi.fn().mockResolvedValue(config),
    checkModelConnection: vi.fn().mockResolvedValue({ ok: true, latencyMs: 500, model: "deepseek-chat", code: "", message: "" }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

it("test_去味面板_预览含整章正文并声明字数为是", async () => {
  const api = fakeApi();
  render(<DeflavorWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  const fold = screen.getByText("查看发送内容").closest("details");
  expect(fold).not.toBeNull();
  expect(fold).not.toHaveAttribute("open");
  expect(await screen.findByText(/本章正文（待去味）/)).toBeInTheDocument();
  expect(screen.getByText(/包含本章正文：是（19 字）/)).toBeInTheDocument();
  expect(screen.getByText(/风格参数（参考）/)).toBeInTheDocument();
  expect(api.getDeflavorContextPreview).toHaveBeenCalledWith("p1", "c-1");
});

it("test_去味生成_未勾选确认时禁用_勾选后携带要求", async () => {
  const api = fakeApi();
  render(<DeflavorWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章正文（待去味）/);
  const button = screen.getByRole("button", { name: "生成去味候选" });
  expect(button).toBeDisabled();
  await userEvent.type(screen.getByLabelText("去味附加要求"), "保留对白语气");
  await userEvent.click(screen.getByLabelText("确认发送去味上下文"));
  expect(button).toBeEnabled();
  await userEvent.click(button);
  await waitFor(() => expect(api.generateDeflavor).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", instruction: "保留对白语气", consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});

it("test_去味结果_提示候选落点与替换正文_正文未改", async () => {
  render(<DeflavorWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly={false} />);
  await screen.findByText(/本章正文（待去味）/);
  await userEvent.click(screen.getByLabelText("确认发送去味上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成去味候选" }));
  expect(await screen.findByText(/已存入候选，正文未改动/)).toBeInTheDocument();
  expect(screen.getByText("他抽出长剑，剑身映着雪光。")).toBeInTheDocument();
  expect(screen.getByText(/发现 1 处禁用词（仿佛）/)).toBeInTheDocument();
  expect(screen.getByText(/原 20 字 → 改写 13 字/)).toBeInTheDocument();
  expect(screen.getAllByText(/替换正文/).length).toBeGreaterThan(0);
});

it("test_去味空章节_禁用生成并提示先写正文", async () => {
  render(<DeflavorWorkspace projectId="p1" chapter={emptyChapter} api={fakeApi()} readOnly={false} />);
  await screen.findByText(/本章正文（待去味）/);
  await userEvent.click(screen.getByLabelText("确认发送去味上下文"));
  expect(screen.getByRole("button", { name: "生成去味候选" })).toBeDisabled();
  expect(screen.getByText(/本章尚无正文，请先写内容再来去味/)).toBeInTheDocument();
});

it("test_去味只读模式_按钮禁用", async () => {
  render(<DeflavorWorkspace projectId="p1" chapter={chapter} api={fakeApi()} readOnly />);
  await screen.findByText(/本章正文（待去味）/);
  await userEvent.click(screen.getByLabelText("确认发送去味上下文"));
  expect(screen.getByRole("button", { name: "生成去味候选" })).toBeDisabled();
});

it("test_去味无章节_提示先打开正文", () => {
  render(<DeflavorWorkspace projectId="p1" chapter={null} api={fakeApi()} readOnly={false} />);
  expect(screen.getByText(/请先打开一章正文，再开始去味改写/)).toBeInTheDocument();
});
