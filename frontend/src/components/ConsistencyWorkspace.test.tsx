import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata, ConsistencyAiCheckResult, ConsistencyReadiness, ConsistencyReport,
  ContextPreview, Project,
} from "../types";
import { ConsistencyWorkspace } from "./ConsistencyWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const readyReadiness: ConsistencyReadiness = {
  ready: true,
  missing: [],
  inputs: [
    { key: "settings", label: "设定圣经", count: 2, ready: true },
    { key: "cards", label: "章卡", count: 1, ready: true },
    { key: "foreshadows", label: "伏笔", count: 1, ready: true },
    { key: "summaries", label: "摘要", count: 3, ready: true },
  ],
};
const report: ConsistencyReport = {
  chapterId: null,
  sourceHashes: { "c-1": "a".repeat(64) },
  generatedAt: "2026-01-01T00:00:00Z",
  mode: "rules",
  checkedChapterCount: 3,
  readiness: readyReadiness,
  issues: [
    { severity: "error", code: "NAME_MISMATCH", message: "专名与设定圣经不一致", chapterId: "c-1", entityId: null, quote: "霜落剑" },
    { severity: "warning", code: "TIMELINE_GAP", message: "时间线缺少衔接", chapterId: null, entityId: null, quote: "" },
  ],
};
const blockedReadiness: ConsistencyReadiness = {
  ready: false,
  missing: ["cards", "foreshadows", "summaries"],
  inputs: [
    { key: "settings", label: "设定圣经", count: 2, ready: true },
    { key: "cards", label: "章卡", count: 0, ready: false },
    { key: "foreshadows", label: "伏笔", count: 0, ready: false },
    { key: "summaries", label: "摘要", count: 0, ready: false },
  ],
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return { checkConsistency: vi.fn().mockResolvedValue(report), ...overrides } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, current: ChapterMetadata | null = chapter) {
  render(<ConsistencyWorkspace project={project} api={api} chapter={current} />);
}

it("test_检查全书_展示检查范围与可疑点明细", async () => {
  const api = fakeApi();
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "检查全书" }));

  await waitFor(() => expect(api.checkConsistency).toHaveBeenCalledWith("project-1", undefined));
  expect(screen.getByText("检查 3 章")).toBeInTheDocument();
  expect(screen.getByText("可疑点 2 处（需核对 1 · 可留意 1）")).toBeInTheDocument();
  expect(screen.getByText("需核对 · NAME_MISMATCH")).toBeInTheDocument();
  expect(screen.getByText("可留意 · TIMELINE_GAP")).toBeInTheDocument();
  expect(screen.getByText("专名与设定圣经不一致")).toBeInTheDocument();
  expect(screen.getByText("霜落剑")).toBeInTheDocument();
  expect(screen.queryByText(/错误|警告/)).not.toBeInTheDocument();
});

it("test_检查本章_传入当前章节且无可疑点时提示通过", async () => {
  const api = fakeApi({
    checkConsistency: vi.fn().mockResolvedValue({ ...report, chapterId: "c-1", checkedChapterCount: 1, issues: [] }),
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "检查本章" }));

  await waitFor(() => expect(api.checkConsistency).toHaveBeenCalledWith("project-1", "c-1"));
  expect(screen.getByText("本次规则检查未发现可疑点。")).toBeInTheDocument();
  expect(screen.getByText("检查 1 章")).toBeInTheDocument();
});

it("test_四类输入不齐_提示依据不足且不出报告", async () => {
  const api = fakeApi({
    checkConsistency: vi.fn().mockResolvedValue({
      ...report, readiness: blockedReadiness, issues: [],
    }),
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "检查全书" }));

  await waitFor(() => expect(api.checkConsistency).toHaveBeenCalledWith("project-1", undefined));
  expect(screen.getByText("依据不足，暂不出具检查报告")).toBeInTheDocument();
  expect(screen.getByText("缺少：章卡、伏笔、摘要。四类输入齐全后才会列出可疑点。")).toBeInTheDocument();
  expect(screen.getByText("已录入 2 条")).toBeInTheDocument();
  expect(screen.getAllByText("尚未录入")).toHaveLength(3);
  expect(screen.queryByText(/可疑点 \d+ 处/)).not.toBeInTheDocument();
  expect(screen.queryByText(/检查 \d+ 章/)).not.toBeInTheDocument();
  expect(screen.queryByText("需核对 · NAME_MISMATCH")).not.toBeInTheDocument();
});

it("test_未选章节_禁用检查本章且初始提示读取磁盘版本", () => {
  mount(fakeApi(), null);

  expect(screen.getByRole("button", { name: "检查本章" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "检查全书" })).toBeEnabled();
  expect(screen.getByText("选择检查范围，系统只读取当前磁盘已保存版本。")).toBeInTheDocument();
});

it("test_检查失败_展示接口错误信息", async () => {
  const api = fakeApi({
    checkConsistency: vi.fn().mockRejectedValue(new ApiError("缺少设定圣经，无法检查", "CONSISTENCY_INPUT_MISSING", 409)),
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "检查全书" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("缺少设定圣经，无法检查"));
  expect(screen.queryByText(/检查 \d+ 章/)).not.toBeInTheDocument();
});

const preview: ContextPreview = {
  blocks: [
    { key: "manuscript_body", label: "本章正文（已保存版本，待复核）", text: "林岚握紧旧钥匙。", chars: 9 },
  ],
  totalChars: 9, estimatedPromptTokens: 10, containsManuscript: true, styleSourceHash: "",
};
const aiResult: ConsistencyAiCheckResult = {
  chapterId: "c-1",
  checkedChapterCount: 1,
  sourceHashes: { "c-1": "a".repeat(64) },
  generatedAt: "2026-01-01T00:00:00Z",
  ruleReport: { ...report, chapterId: "c-1", checkedChapterCount: 1 },
  findings: [{
    category: "设定冲突", chapterId: "c-1", excerpt: "旧钥匙出现在桌上",
    reason: "与设定中钥匙丢失不符", suggestion: "核对钥匙来源", source: "林岚",
  }],
  citedEntries: ["林岚"],
  latencyMs: 12,
  model: "deepseek-chat",
  totalTokens: 160,
  estimatedCostCny: 0.0002,
  contextPreview: preview,
  note: "",
};

it("test_AI复核_先过规则门禁再确认上下文并展示可疑点", async () => {
  const checkConsistencyAi = vi.fn().mockResolvedValue(aiResult);
  const getConsistencyAiContextPreview = vi.fn().mockResolvedValue(preview);
  const api = fakeApi({ checkConsistencyAi, getConsistencyAiContextPreview });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "准备 AI 复核本章" }));
  await waitFor(() => expect(getConsistencyAiContextPreview).toHaveBeenCalledWith("project-1", "c-1"));
  expect(screen.getByRole("button", { name: "开始 AI 复核" })).toBeDisabled();

  await userEvent.click(screen.getByLabelText("确认发送复核上下文"));
  await userEvent.click(screen.getByRole("button", { name: "开始 AI 复核" }));

  await waitFor(() => expect(checkConsistencyAi).toHaveBeenCalledWith("project-1", {
    chapterId: "c-1", focus: "", consentSendContext: true,
  }));
  expect(await screen.findByText("AI 一致性复核结果（只报可疑点，未改动正文）")).toBeInTheDocument();
  expect(screen.getByText("以上只为可疑点，不构成结论；正文未被修改，请以原文为准核对。")).toBeInTheDocument();
  expect(screen.getByText("设定冲突")).toBeInTheDocument();
  expect(screen.getByText("引用条目：林岚")).toBeInTheDocument();
});

it("test_AI复核_规则依据不足时不加载上下文", async () => {
  const getConsistencyAiContextPreview = vi.fn().mockResolvedValue(preview);
  const api = fakeApi({
    checkConsistency: vi.fn().mockResolvedValue({
      ...report, readiness: blockedReadiness, issues: [],
    }),
    getConsistencyAiContextPreview,
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "准备 AI 复核全书" }));

  await waitFor(() => expect(screen.getByText("依据不足，暂不能准备 AI 一致性复核。请先补齐上方缺失的输入。"))
    .toBeInTheDocument());
  expect(getConsistencyAiContextPreview).not.toHaveBeenCalled();
});
