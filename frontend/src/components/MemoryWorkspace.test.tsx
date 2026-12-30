import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, MemoryExtractResult, MemoryItem, MemoryView, Project,
} from "../types";
import { MemoryWorkspace } from "./MemoryWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

const pendingItem: MemoryItem = {
  itemId: "mem-111111111111", kind: "character_state", status: "pending",
  chapterId: "c-1", chapterNumber: 1, subject: "林岚", counterpart: "", action: "",
  foreshadowType: "", summary: "林岚左臂旧伤复发，仍执意北上。", detail: "本章末段写她握剑时旧伤作痛。",
  evidence: "左臂旧伤隐隐作痛", targetId: "", adoptedId: "", source: "save",
  model: "deepseek-chat", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
};
const relationshipItem: MemoryItem = {
  ...pendingItem, itemId: "mem-222222222222", kind: "relationship",
  subject: "林岚", counterpart: "苏晚", summary: "两人由猜忌转为结盟。",
  evidence: "她把半枚玉佩递了过去。",
};
const confirmedItem: MemoryItem = {
  ...pendingItem, itemId: "mem-333333333333", status: "confirmed",
  summary: "林岚：左臂旧伤复发，持有青铜钥匙。", adoptedId: "ch-1",
};

const view: MemoryView = {
  autoExtract: false,
  pending: [pendingItem],
  confirmed: [confirmedItem],
  dismissed: [],
  pendingChapters: [{
    chapterId: "c-2", title: "旧账", chapterNumber: 2, volume: "卷一",
    wordCount: 120, reason: "changed",
  }],
  extractedChapterCount: 1,
  updatedAt: "2026-01-01T00:00:00Z",
};

const extractionResult: MemoryExtractResult = {
  chapterId: "c-2", added: 1, replaced: 0, skipped: 0, items: [relationshipItem],
  model: "deepseek-chat", totalTokens: 420, estimatedCostCny: 0.0006, latencyMs: 720,
  contextPreview: null, note: "抽取结果仅进入待确认账本。",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getMemory: vi.fn().mockResolvedValue(view),
    updateMemorySettings: vi.fn().mockResolvedValue({ ...view, autoExtract: true }),
    getMemoryExtractionPreview: vi.fn().mockResolvedValue({
      blocks: [
        { key: "task", label: "抽取范围", text: "第 2 章《旧账》", chars: 9 },
        { key: "manuscript_body", label: "本章正文（用于抽取记忆）", text: "林岚推开旧宅的门。", chars: 9 },
      ],
      totalChars: 18, estimatedPromptTokens: 18, containsManuscript: true, styleSourceHash: "",
    }),
    extractMemory: vi.fn().mockResolvedValue(extractionResult),
    confirmMemoryItem: vi.fn().mockResolvedValue({
      item: { ...pendingItem, status: "confirmed" }, adoptedId: "ch-1",
      bibleSourceHash: "a".repeat(64), foreshadowId: "",
      note: "已入典：人物「林岚」的当前状态已更新。",
    }),
    dismissMemoryItem: vi.fn().mockResolvedValue({ ...pendingItem, status: "dismissed" }),
    recallMemory: vi.fn().mockResolvedValue({
      query: "旧伤", mode: "hybrid", searched: 2,
      hits: [{
        kind: "memory", resourceId: confirmedItem.itemId, title: "人物状态·林岚",
        text: "林岚：左臂旧伤复发，持有青铜钥匙。", score: 0.9, lexicalScore: 0.8, vectorScore: 1,
      }],
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, readOnly = false) {
  render(<MemoryWorkspace project={project} api={api} chapter={chapter} readOnly={readOnly} />);
}

it("test_记忆账本_展示待抽取章节与待确认条目及开关状态", async () => {
  const api = fakeApi({ getMemory: vi.fn().mockResolvedValue({ ...view, pending: [pendingItem, relationshipItem] }) });
  mount(api);

  await waitFor(() => expect(api.getMemory).toHaveBeenCalledWith("project-1"));
  expect(screen.getAllByText("人物状态 · 林岚").length).toBeGreaterThanOrEqual(1);
  expect(screen.getByText("关系 · 林岚 → 苏晚")).toBeInTheDocument();
  expect(screen.getByText("林岚左臂旧伤复发，仍执意北上。")).toBeInTheDocument();
  expect(screen.getByText("左臂旧伤隐隐作痛")).toBeInTheDocument();
  expect(screen.getByText("旧账")).toBeInTheDocument();
  expect(screen.getByText(/正文已变更/)).toBeInTheDocument();
  expect(screen.getByLabelText("保存或采纳后自动抽取")).not.toBeChecked();
  expect(screen.getByText(/已抽取 1 章/)).toBeInTheDocument();
});

it("test_自动抽取开关_切换后调用设置接口", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(api.getMemory).toHaveBeenCalled());

  await userEvent.click(screen.getByLabelText("保存或采纳后自动抽取"));
  await waitFor(() => expect(api.updateMemorySettings).toHaveBeenCalledWith("project-1", true));
});

it("test_抽取记忆_预览需勾选同意后携带流式处理器调用接口并刷新", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(api.getMemory).toHaveBeenCalledTimes(1));

  await userEvent.click(screen.getByRole("button", { name: "抽取记忆" }));
  await waitFor(() => expect(api.getMemoryExtractionPreview).toHaveBeenCalledWith("project-1", "c-2"));
  const start = await screen.findByRole("button", { name: "开始抽取" });
  expect(start).toBeDisabled();
  expect(screen.getByText(/包含正文：是/)).toBeInTheDocument();

  await userEvent.click(screen.getByLabelText("确认发送抽取上下文"));
  expect(start).toBeEnabled();
  await userEvent.click(start);

  await waitFor(() => expect(api.extractMemory).toHaveBeenCalledWith(
    "project-1", "c-2", expect.objectContaining({
      onDelta: expect.any(Function), signal: expect.anything(),
    }),
  ));
  expect(await screen.findByText(/本次抽取新增 1 条/)).toBeInTheDocument();
  await waitFor(() => expect(api.getMemory).toHaveBeenCalledTimes(2));
});

it("test_确认入典_调用确认接口并提示入典结果", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "确认入典" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "确认入典" }));

  await waitFor(() => expect(api.confirmMemoryItem).toHaveBeenCalledWith("project-1", pendingItem.itemId));
  expect(await screen.findByText("已入典：人物「林岚」的当前状态已更新。")).toBeInTheDocument();
  await waitFor(() => expect(api.getMemory).toHaveBeenCalledTimes(2));
});

it("test_驳回_不改动正典并提示", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "驳回" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "驳回" }));

  await waitFor(() => expect(api.dismissMemoryItem).toHaveBeenCalledWith("project-1", pendingItem.itemId));
  expect(await screen.findByText(/已驳回「人物状态 · 林岚」/)).toHaveTextContent("正典与伏笔台账未改动");
  await waitFor(() => expect(api.getMemory).toHaveBeenCalledTimes(2));
});

it("test_只读项目_禁用开关抽取入典与驳回", async () => {
  const api = fakeApi();
  mount(api, true);
  await waitFor(() => expect(screen.getByRole("button", { name: "确认入典" })).toBeInTheDocument());

  expect(screen.getByLabelText("保存或采纳后自动抽取")).toBeDisabled();
  expect(screen.getByRole("button", { name: "抽取记忆" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "确认入典" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "驳回" })).toBeDisabled();
  expect(screen.getByText(/项目处于只读保护/)).toBeInTheDocument();
});

it("test_召回测试_展示命中与关键词向量分项得分", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(api.getMemory).toHaveBeenCalled());

  await userEvent.type(screen.getByLabelText("召回测试查询"), "旧伤{Enter}");

  await waitFor(() => expect(api.recallMemory).toHaveBeenCalledWith("project-1", { query: "旧伤", limit: 5 }));
  expect(await screen.findByText("人物状态·林岚", { selector: "strong" })).toBeInTheDocument();
  expect(screen.getByText(/综合 0\.900 · 关键词 0\.800 · 向量 1\.000/)).toBeInTheDocument();
});

it("test_入典失败_展示接口错误信息", async () => {
  const api = fakeApi({
    confirmMemoryItem: vi.fn().mockRejectedValue(new ApiError("条目已处理", "INVALID_STATE", 422)),
  });
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "确认入典" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "确认入典" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("条目已处理"));
});

it("test_抽取失败_展示错误信息", async () => {
  const api = fakeApi({
    extractMemory: vi.fn().mockRejectedValue(new ApiError("请先配置模型密钥", "E_LLM_NO_KEY", 400)),
  });
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "抽取记忆" })).toBeEnabled());

  await userEvent.click(screen.getByRole("button", { name: "抽取记忆" }));
  await userEvent.click(await screen.findByLabelText("确认发送抽取上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始抽取" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("请先配置模型密钥"));
});
