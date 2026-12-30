import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata, PromptCard } from "../types";
import { ContinueWorkspace } from "./ContinueWorkspace";
import { ReviewWorkspace } from "./ReviewWorkspace";
import { SelectionRewriteDialog } from "./SelectionRewriteDialog";

const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 18,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

const config = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "已配置（末尾 3456）",
  stats: { calls: 1, failedCalls: 0, totalTokens: 160, estimatedCostCny: 0.0003, lastErrorCode: "" },
};

const prompts: PromptCard[] = [
  {
    id: "p-1", title: "续写·收束", category: "续写", content: "保留雨声意象，收束情绪。",
    builtin: true, updatedAt: "2026-12-22T00:00:00Z",
  },
  {
    id: "p-2", title: "续写·钩子", category: "续写", content: "结尾留下悬念钩子。",
    updatedAt: "2026-12-22T00:00:00Z",
  },
];

const preview = {
  blocks: [{ key: "task", label: "本章任务", text: "雨夜抵达雾都", chars: 6 }],
  totalChars: 6, estimatedPromptTokens: 12, containsManuscript: false, styleSourceHash: "",
};

it("test_续写模板_搜索选择后随请求发送_移除后不发送模板字段", async () => {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getContinueContextPreview: vi.fn().mockResolvedValue(preview),
    listPrompts: vi.fn().mockResolvedValue(prompts),
    generateContinue: vi.fn().mockResolvedValue({
      candidateId: "cand-1", chapterId: "c-1", text: "门开了。", filteredHits: [],
      latencyMs: 10, model: "deepseek-chat", totalTokens: 20, estimatedCostCny: 0.0001,
      contextPreview: preview, readinessLevel: "insufficient", note: "", tailCharsSent: 0,
    }),
  } as unknown as WorkbenchApi;
  render(<ContinueWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);

  const trigger = await screen.findByRole("button", { name: "选择模板（2）" });
  await userEvent.click(trigger);
  await userEvent.type(screen.getByLabelText("搜索提示词模板"), "收束");
  expect(screen.getByRole("button", { name: /续写·收束/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /续写·钩子/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /续写·收束/ }));

  expect(screen.getByText("续写·收束")).toBeInTheDocument();
  expect(screen.getByText(/查看当前模板内容（12 字）/)).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("续写附加要求"), "收住情绪");
  await userEvent.click(screen.getByLabelText("确认发送续写上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成续写候选" }));
  await waitFor(() => expect(api.generateContinue).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", instruction: "收住情绪",
    templateTitle: "续写·收束", templateContent: "保留雨声意象，收束情绪。",
    consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));

  await userEvent.click(screen.getByRole("button", { name: "移除" }));
  expect(screen.queryByText("续写·收束")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "生成续写候选" }));
  await waitFor(() => expect(api.generateContinue).toHaveBeenCalledTimes(2));
  const lastPayload = (api.generateContinue as ReturnType<typeof vi.fn>).mock.calls[1][1] as Record<string, unknown>;
  expect(lastPayload).not.toHaveProperty("templateTitle");
  expect(lastPayload).not.toHaveProperty("templateContent");
});

it("test_审查模板_与审查侧重一起发送", async () => {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getReviewContextPreview: vi.fn().mockResolvedValue(preview),
    listPrompts: vi.fn().mockResolvedValue(prompts),
    generateReview: vi.fn().mockResolvedValue({
      chapterId: "c-1", findings: [], citedEntries: [], latencyMs: 10,
      model: "deepseek-chat", totalTokens: 20, estimatedCostCny: 0.0001,
      contextPreview: preview, note: "",
    }),
  } as unknown as WorkbenchApi;
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);

  await userEvent.click(await screen.findByRole("button", { name: "选择模板（2）" }));
  await userEvent.click(screen.getByRole("button", { name: /续写·钩子/ }));
  await userEvent.type(screen.getByLabelText("审查侧重"), "时间线");
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 审查" }));
  await waitFor(() => expect(api.generateReview).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", focus: "时间线",
    templateTitle: "续写·钩子", templateContent: "结尾留下悬念钩子。",
    consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});

it("test_选区改写模板_选择后随改写请求发送", async () => {
  const api = {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getRewriteContextPreview: vi.fn().mockResolvedValue(preview),
    listPrompts: vi.fn().mockResolvedValue(prompts),
    getStyleProfile: vi.fn().mockResolvedValue({
      document: {
        samples: {}, banned: {}, targets: { avgSentenceChars: null, dialogueRatio: null },
        updatedAt: "2026-01-01T00:00:00Z",
      },
      parameters: {}, readiness: {}, corpusWords: 0, corpusChapters: 0, presets: [],
    }),
    generateRewrite: vi.fn().mockResolvedValue({
      chapterId: "c-1", action: "polish", text: "更紧凑。", filteredHits: [],
      latencyMs: 10, model: "deepseek-chat", totalTokens: 20, estimatedCostCny: 0.0001,
      contextPreview: preview, originalChars: 5, rewrittenChars: 4, note: "",
    }),
  } as unknown as WorkbenchApi;
  render(<SelectionRewriteDialog projectId="p1" chapter={chapter} api={api} readOnly={false}
    initialAction="polish" selection={{ start: 0, end: 5, text: "怀表滴答。" }}
    onClose={() => {}} onApply={vi.fn().mockResolvedValue(true)} />);

  const dialog = screen.getByRole("dialog", { name: "选区改写" });
  await userEvent.click(await within(dialog).findByRole("button", { name: "选择模板（2）" }));
  await userEvent.click(within(dialog).getByRole("button", { name: /续写·收束/ }));
  await userEvent.click(within(dialog).getByLabelText("确认发送所选片段与上下文"));
  await userEvent.click(within(dialog).getByRole("button", { name: "生成「润色」建议" }));
  await waitFor(() => expect(api.generateRewrite).toHaveBeenCalledWith("p1", expect.objectContaining({
    chapterId: "c-1", action: "polish", selection: "怀表滴答。",
    templateTitle: "续写·收束", templateContent: "保留雨声意象，收束情绪。",
    consentSendContext: true,
  }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));
});