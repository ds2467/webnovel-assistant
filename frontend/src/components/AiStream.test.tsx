import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { DraftWorkspace } from "./DraftWorkspace";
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
  blocks: [{ key: "task", label: "本章任务", text: "雨夜抵达雾都", chars: 6 }],
  totalChars: 6, estimatedPromptTokens: 6, containsManuscript: false, styleSourceHash: "a".repeat(64),
};

const draftResult = {
  candidateId: "cand-1", chapterId: "c-1", text: "雨还在下，林岚踏进客栈。",
  filteredHits: [], latencyMs: 800, model: "deepseek-chat", totalTokens: 160, estimatedCostCny: 0.0003,
  contextPreview, readinessLevel: "insufficient" as const, note: "依据不足",
};

const reviewResult = {
  chapterId: "c-1",
  findings: [{ category: "人物", excerpt: "窗外雨声很大。", reason: "时间线存疑", suggestion: "核对", source: "林岚" }],
  citedEntries: ["林岚"], latencyMs: 980, model: "deepseek-chat", totalTokens: 132,
  estimatedCostCny: 0.0003, contextPreview, note: "",
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

/** Stub object whose method names shadow the API class; unknown members are never called here. */
function stubApi(overrides: Record<string, unknown>): WorkbenchApi {
  return {
    getModelConfig: vi.fn().mockResolvedValue(config),
    getDraftContextPreview: vi.fn().mockResolvedValue(contextPreview),
    getReviewContextPreview: vi.fn().mockResolvedValue(contextPreview),
    ...overrides,
  } as unknown as WorkbenchApi;
}

type StreamArg = { onDelta: (text: string) => void; signal: AbortSignal };

it("test_草稿流式生成_边收边渲染并在完成后展示结果", async () => {
  const gate = deferred<typeof draftResult>();
  const generateDraft = vi.fn().mockImplementation(
    (_projectId: string, _payload: unknown, handlers: StreamArg) => {
      handlers.onDelta("雨还在");
      handlers.onDelta("下，林岚踏进客栈。");
      return gate.promise;
    },
  );
  const api = stubApi({ generateDraft });
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成候选草稿" }));

  const status = await screen.findByLabelText("流式生成中");
  expect(status).toHaveTextContent("正在生成草稿");
  // Deltas are flushed in batches, so the live text arrives a frame later.
  await waitFor(() => expect(status).toHaveTextContent("已收到 12 字"));
  expect(status).toHaveTextContent("雨还在下，林岚踏进客栈。");
  expect(screen.getByRole("button", { name: "取消生成" })).toBeEnabled();
  expect(generateDraft.mock.calls[0][2]).toEqual(expect.objectContaining({
    onDelta: expect.any(Function), signal: expect.anything(),
  }));

  await act(async () => { gate.resolve(draftResult); });

  expect(await screen.findByLabelText("生成结果")).toHaveTextContent("雨还在下，林岚踏进客栈。");
  expect(screen.queryByLabelText("流式生成中")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "取消生成" })).not.toBeInTheDocument();
});

it("test_草稿流式生成_取消不留结果并可重试", async () => {
  const generateDraft = vi.fn();
  generateDraft.mockImplementation(
    (_projectId: string, _payload: unknown, handlers: StreamArg) => {
      handlers.onDelta("半句");
      return new Promise((_resolve, reject) => {
        handlers.signal.addEventListener("abort", () => {
          reject(new DOMException("The operation was aborted.", "AbortError"));
        });
      });
    },
  );
  const api = stubApi({ generateDraft });
  render(<DraftWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送上下文"));
  await userEvent.click(screen.getByRole("button", { name: "生成候选草稿" }));
  expect(await screen.findByLabelText("流式生成中")).toBeInTheDocument();
  await waitFor(() =>
    expect(screen.getByLabelText("流式生成中")).toHaveTextContent("半句"));

  await userEvent.click(screen.getByRole("button", { name: "取消生成" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("已取消生成");
  expect(screen.queryByLabelText("生成结果")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("流式生成中")).not.toBeInTheDocument();

  const retry = screen.getByRole("button", { name: "重试" });
  await userEvent.click(retry);
  await waitFor(() => expect(generateDraft).toHaveBeenCalledTimes(2));
});

it("test_审查流式生成_进度模式显示已收字数并最终展示结构化结果", async () => {
  const gate = deferred<typeof reviewResult>();
  const generateReview = vi.fn().mockImplementation(
    (_projectId: string, _payload: unknown, handlers: StreamArg) => {
      handlers.onDelta("{\"findings\":[]}");
      return gate.promise;
    },
  );
  const api = stubApi({ generateReview });
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 审查" }));

  const status = await screen.findByLabelText("流式生成中");
  expect(status).toHaveTextContent("正在审查");
  expect(status).toHaveTextContent(/已收到 \d+ 字/);
  expect(status).toHaveTextContent("模型正在输出结构化结果");
  expect(screen.getByRole("button", { name: "取消生成" })).toBeEnabled();

  await act(async () => { gate.resolve(reviewResult); });

  expect(await screen.findByLabelText("审查结果")).toHaveTextContent("时间线存疑");
  expect(screen.queryByLabelText("流式生成中")).not.toBeInTheDocument();
});

it("test_审查流式生成_取消后提示已取消且不渲染结果", async () => {
  const generateReview = vi.fn().mockImplementation(
    (_projectId: string, _payload: unknown, handlers: StreamArg) => {
      handlers.onDelta("{");
      return new Promise((_resolve, reject) => {
        handlers.signal.addEventListener("abort", () => {
          reject(new DOMException("The operation was aborted.", "AbortError"));
        });
      });
    },
  );
  const api = stubApi({ generateReview });
  render(<ReviewWorkspace projectId="p1" chapter={chapter} api={api} readOnly={false} />);
  await screen.findByText(/本章任务/);
  await userEvent.click(screen.getByLabelText("确认发送审查上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 审查" }));
  await screen.findByLabelText("流式生成中");

  await userEvent.click(screen.getByRole("button", { name: "取消生成" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("已取消生成");
  expect(screen.queryByLabelText("审查结果")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "开始 AI 审查" })).toBeEnabled();
});
