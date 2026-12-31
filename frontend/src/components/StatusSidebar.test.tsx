import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { Project } from "../types";
import type { RailTab } from "../useAssistantRail";
import { StatusSidebar } from "./StatusSidebar";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const noop = () => {};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listMaterials: vi.fn().mockResolvedValue([]),
    search: vi.fn().mockResolvedValue([]),
    getModelConfig: vi.fn().mockResolvedValue({
      provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
      keyConfigured: false, keyLabel: "",
      stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
    }),
    getDraftContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "a".repeat(64),
    }),
    getContinueContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "a".repeat(64),
    }),
    getReviewContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "",
    }),
    getOutlineAiContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "",
    }),
    getDeflavorContextPreview: vi.fn().mockResolvedValue({
      blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false,
      styleSourceHash: "",
    }),
    getCostLedger: vi.fn().mockResolvedValue({
      totals: { calls: 0, failedCalls: 0, promptTokens: 0, completionTokens: 0, totalTokens: 0,
        estimatedCostCny: 0, lastErrorCode: "", byOperation: {} },
      entries: [], droppedEntries: 0, maxEntries: 200, updatedAt: null,
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

interface Harness {
  railTab?: RailTab;
  onRailResizeStart?: (event: React.PointerEvent<HTMLDivElement>) => void;
  railDragging?: boolean;
  withDraft?: boolean;
  status?: "clean" | "offline" | "readonly";
  readOnly?: boolean;
  readOnlyReasons?: string[];
  pendingTasks?: {
    candidates: number;
    recovery: number;
    conflicts: number;
    memoryPending: number;
    onOpenMemory?: () => void;
  };
}

function renderRail(h: Harness = {}) {
  const tabs: readonly RailTab[] = h.withDraft === false
    ? ["materials"]
    : ["materials", "continue", "review", "deflavor", "draft"];
  const railTab = h.railTab ?? "materials";
  return render(<StatusSidebar
    status={h.status ?? "clean"} message={h.status === "offline" ? "本地连接中断" : ""}
    readOnly={h.readOnly} readOnlyReasons={h.readOnlyReasons}
    project={project} api={fakeApi()} chapter={{
      id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
      status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
    }}
    railTabs={tabs} railTab={railTab}
    railDragging={h.railDragging} onRailResizeStart={h.onRailResizeStart}
    pendingTasks={h.pendingTasks}
    onClose={noop} onRetry={noop} />);
}

it("test_右栏不再渲染页签条_入口在编辑区顶部动作条且标题标出当前工作面", () => {
  renderRail({ railTab: "review" });
  expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  expect(screen.queryAllByRole("tab")).toEqual([]);
  expect(screen.getByText("助手 · 审查")).toBeInTheDocument();
  expect(document.getElementById("assistant-rail-panel")).toHaveAttribute("role", "tabpanel");
});

it("test_单页签_标题仍标出当前工作面且不出现页签条", () => {
  renderRail({ withDraft: false });
  expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  expect(screen.getByText("助手 · 检索")).toBeInTheDocument();
});

it("test_未知工作面_回落到首个可用项", () => {
  renderRail({ railTab: "deflavor", withDraft: false });
  expect(screen.getByText("助手 · 检索")).toBeInTheDocument();
  expect(screen.getByLabelText("检索关键词")).toBeInTheDocument();
});

it("test_拖拽手柄_渲染为分隔符", () => {
  renderRail({ onRailResizeStart: noop });
  expect(screen.getByRole("separator", { name: "拖拽调整助手栏宽度" })).toBeInTheDocument();
});

it("test_AI助手页签_挂载候选草稿工作面", async () => {
  renderRail({ railTab: "draft" });
  expect(screen.getByRole("heading", { name: /候选草稿 · 雨夜/ })).toBeInTheDocument();
  expect(await screen.findByLabelText("确认发送上下文")).toBeInTheDocument();
});

it("test_草稿页签_打字不弹窗_不出现模态框", () => {
  renderRail({ railTab: "draft" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("test_续写页签_挂载续写工作面", async () => {
  renderRail({ railTab: "continue" });
  expect(screen.getByRole("heading", { name: /续写候选 · 雨夜/ })).toBeInTheDocument();
  expect(await screen.findByLabelText("确认发送续写上下文")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("test_审查页签_挂载 AI 审查工作面", async () => {
  renderRail({ railTab: "review" });
  expect(screen.getByRole("heading", { name: /AI 审查 · 雨夜/ })).toBeInTheDocument();
  expect(await screen.findByLabelText("确认发送审查上下文")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("test_快捷键说明_不再固定在右栏底部", () => {
  renderRail({ railTab: "materials" });
  expect(screen.queryByText("失焦保存 · 30 秒空闲自动保存")).not.toBeInTheDocument();
  expect(screen.queryByText("立即保存")).not.toBeInTheDocument();
});

it("test_去味页签_挂载去味工作面且不弹窗", async () => {
  renderRail({ railTab: "deflavor" });
  expect(screen.getByRole("heading", { name: /去味 · 雨夜/ })).toBeInTheDocument();
  expect(await screen.findByLabelText("确认发送去味上下文")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("test_右栏整高只做助手_不再渲染保存状态与只读原因", () => {
  renderRail({ railTab: "materials", status: "readonly", readOnly: true,
    readOnlyReasons: ["RECOVERY_INVALID"] });
  const rail = screen.getByRole("complementary", { name: "助手" });
  expect(within(rail).queryByText("正文已落盘")).not.toBeInTheDocument();
  expect(within(rail).queryByText("只读保护已启用")).not.toBeInTheDocument();
  expect(within(rail).queryByText("RECOVERY_INVALID")).not.toBeInTheDocument();
  expect(within(rail).queryByRole("button", { name: /重试/ })).not.toBeInTheDocument();
  // 只保留助手标题栏（含收起按钮）与当前工作面。
  expect(within(rail).getByText("助手 · 检索")).toBeInTheDocument();
  expect(within(rail).getByRole("button", { name: "收起状态栏" })).toBeInTheDocument();
});

it("test_右栏待确认任务条_显示计数且记忆项可跳转", async () => {
  const onOpenMemory = vi.fn();
  renderRail({ pendingTasks: {
    candidates: 2, recovery: 1, conflicts: 0, memoryPending: 3, onOpenMemory,
  } });
  const bar = screen.getByRole("status", { name: "待确认任务" });
  expect(within(bar).getByRole("button", { name: /候选/ })).toHaveTextContent("2");
  expect(within(bar).getByRole("button", { name: /待恢复/ })).toHaveTextContent("1");
  expect(within(bar).getByRole("button", { name: /记忆/ })).toHaveTextContent("3");
  // 计数为 0 的项不渲染。
  expect(within(bar).queryByRole("button", { name: /冲突/ })).not.toBeInTheDocument();
  // 候选/恢复仅在各自入口处置（disabled），记忆 chip 可点击跳转。
  expect(within(bar).getByRole("button", { name: /候选/ })).toBeDisabled();
  await userEvent.click(within(bar).getByRole("button", { name: /记忆/ }));
  expect(onOpenMemory).toHaveBeenCalledTimes(1);
});

it("test_待确认任务条_全部为零时不渲染", () => {
  renderRail({ pendingTasks: {
    candidates: 0, recovery: 0, conflicts: 0, memoryPending: 0,
  } });
  expect(screen.queryByRole("status", { name: "待确认任务" })).not.toBeInTheDocument();
});
