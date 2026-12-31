import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import { DIALOG_TOOLS, TOOL_TABS, toolLabel, type ToolKey } from "../scope";
import type {
  ChapterMetadata,
  ComparisonStats,
  ConsistencyReport,
  ForeshadowView,
  Project,
  Snapshot,
  SummaryView,
  VersionComparison,
} from "../types";
import { S1ToolsPanel } from "./S1ToolsPanel";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const hash = "a".repeat(64);
const summary: SummaryView = {
  item: { summaryId: "summary-1", kind: "chapter", parentId: "c-1", text: "林岚抵达雾都。",
    sourceHashes: { "c-1": hash }, origin: "local", updatedAt: "2026-01-01T00:00:00Z" },
  stale: false, currentSourceHashes: { "c-1": hash }, candidates: [],
};
const foreshadow: ForeshadowView = {
  entry: { id: "f-abc123abc123", type: "物品", plantedChapterId: "c-1", plantedExcerpt: "银色钥匙",
    entityRefs: [], expectedVolume: "卷一", expectedChapterStart: 2, expectedChapterEnd: 2,
    importance: "中", status: "未回收", resolvedChapterId: null, notes: "" },
  plantedParagraph: 0, due: false,
};
const report: ConsistencyReport = {
  chapterId: null, sourceHashes: { "c-1": hash }, generatedAt: "2026-01-01T00:00:00Z",
  mode: "rules", checkedChapterCount: 1,
  readiness: {
    ready: true, missing: [],
    inputs: [
      { key: "settings", label: "设定圣经", count: 1, ready: true },
      { key: "cards", label: "章卡", count: 1, ready: true },
      { key: "foreshadows", label: "伏笔", count: 1, ready: true },
      { key: "summaries", label: "摘要", count: 1, ready: true },
    ],
  },
  issues: [{ severity: "warning", code: "CHAPTER_GAP", message: "章序存在跳号。", chapterId: "c-1", entityId: null, quote: "" }],
};
const snapshot: Snapshot = {
  snapshotId: "s-1", chapterId: "c-1", reason: "初稿", timestamp: "2026-01-01T00:00:00Z",
  wordCount: 2, spanCount: 1, contentHash: hash, fileHash: hash, snapshotFile: "s-1.json",
};
const stats: ComparisonStats = { equalParagraphs: 0, addedParagraphs: 1, deletedParagraphs: 0, changedParagraphs: 0 };
const comparison: VersionComparison = {
  chapterId: "c-1",
  left: { source: "snapshot", snapshotId: "s-1", label: "初稿", contentHash: hash, fileHash: hash, wordCount: 0 },
  right: { source: "current", snapshotId: null, label: "当前已保存版本", contentHash: hash, fileHash: hash, wordCount: 5 },
  stats,
  operations: [{ op: "insert", leftStart: 0, leftEnd: 0, rightStart: 0, rightEnd: 1,
    leftText: "", rightText: "新正文😀", sentences: [] }],
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listSummaries: vi.fn().mockResolvedValue([summary]),
    generateChapterSummary: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    listForeshadows: vi.fn().mockResolvedValue([]),
    createForeshadow: vi.fn().mockResolvedValue(foreshadow),
  checkConsistency: vi.fn().mockResolvedValue(report),
  compareVersions: vi.fn().mockResolvedValue(comparison),
  getModelConfig: vi.fn().mockResolvedValue({
    provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
    keyConfigured: false, keyLabel: "",
    stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
  }),
  getDraftContextPreview: vi.fn().mockResolvedValue({
    blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false, styleSourceHash: "a".repeat(64),
  }),
  ...overrides,
  } as unknown as WorkbenchApi;
}

const ALL_TABS: readonly ToolKey[] = TOOL_TABS
  .filter(([, , , host]) => host === "dialog")
  .map(([key]) => key);

function mount(api: WorkbenchApi, snapshots: Snapshot[] = [], readOnly = false, tabs: readonly ToolKey[] = ALL_TABS) {
  render(<S1ToolsPanel open onClose={() => {}} project={project} api={api}
    chapter={chapter} snapshots={snapshots} readOnly={readOnly} tabs={tabs} />);
}

it("test_摘要生成_使用当前章节并刷新列表", async () => {
  const api = fakeApi();
  mount(api);
  await userEvent.click(screen.getByRole("tab", { name: "摘要" }));
  await userEvent.click(screen.getByRole("button", { name: "生成本章" }));

  await waitFor(() => expect(api.generateChapterSummary).toHaveBeenCalledWith("project-1", "c-1"));
  expect(screen.getByText("林岚抵达雾都。")).toBeInTheDocument();
});

it("test_伏笔登记_提交原文摘录与完整预计区间", async () => {
  const api = fakeApi();
  mount(api);
  await userEvent.click(screen.getByRole("tab", { name: "伏笔" }));
  await userEvent.type(screen.getByLabelText("埋点摘录"), "银色钥匙");
  await userEvent.type(screen.getByLabelText("预计回收章"), "2");
  await userEvent.click(screen.getByRole("button", { name: "登记伏笔" }));

  await waitFor(() => expect(api.createForeshadow).toHaveBeenCalledWith("project-1", expect.objectContaining({
    plantedChapterId: "c-1", plantedExcerpt: "银色钥匙", expectedChapterStart: 2, expectedChapterEnd: 2,
  })));
});

it("test_全书一致性_展示规则报告且不调用写接口", async () => {
  const api = fakeApi();
  mount(api);
  await userEvent.click(screen.getByRole("tab", { name: "一致性" }));
  await userEvent.click(screen.getByRole("button", { name: "检查全书" }));

  await waitFor(() => expect(api.checkConsistency).toHaveBeenCalledWith("project-1", undefined));
  expect(screen.getByText("章序存在跳号。")).toBeInTheDocument();
  expect(screen.getByText(/不写入审稿目录/)).toBeInTheDocument();
});

it("test_快照与当前版本对比_不传递未保存正文", async () => {
  const api = fakeApi();
  mount(api, [snapshot]);
  await userEvent.click(screen.getByRole("tab", { name: "对比" }));
  const button = screen.getByRole("button", { name: "开始对比" });
  await waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);

  await waitFor(() => expect(api.compareVersions).toHaveBeenCalledWith("project-1", "c-1", "s-1", undefined));
  expect(screen.getByText("新正文😀")).toBeInTheDocument();
  expect(screen.getByText(/不读取未保存内容/)).toBeInTheDocument();
});

it("test_默认开关_只渲染已放开且落在弹窗的页签", () => {
  const api = fakeApi();
  render(<S1ToolsPanel open onClose={() => {}} project={project} api={api}
    chapter={chapter} snapshots={[]} readOnly={false} />);

  if (DIALOG_TOOLS.length === 0) {
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    return;
  }
  if (DIALOG_TOOLS.length === 1) {
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-label", toolLabel(DIALOG_TOOLS[0]));
    return;
  }
  expect(screen.getAllByRole("tab").map((el) => el.textContent)).toEqual(DIALOG_TOOLS.map((key) => toolLabel(key)));
});

it("test_零放开_面板整体不渲染", () => {
  mount(fakeApi(), [], false, []);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("test_单项放开_不出现页签条直接进入该工作面", () => {
  mount(fakeApi(), [], false, ["summaries"]);
  expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "生成本章" })).toBeInTheDocument();
});

it("test_页签顺序_以注入顺序为准并默认停在首项", async () => {
  const api = fakeApi();
  mount(api, [], false, ["summaries", "comparison"]);
  expect(screen.getAllByRole("tab").map((el) => el.textContent)).toEqual(["摘要", "对比"]);
  expect(screen.getByRole("tab", { name: "摘要" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("button", { name: "生成本章" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("tab", { name: "对比" }));
  expect(screen.getByRole("button", { name: "开始对比" })).toBeInTheDocument();
});

it("test_素材归属右栏_弹窗内不出现素材页签", () => {
  mount(fakeApi());
  expect(screen.queryByRole("tab", { name: "素材" })).not.toBeInTheDocument();
  expect(ALL_TABS).not.toContain("materials");
});

it("test_写作中助手不进弹窗_复盘与质检不再有草稿与右栏页签", () => {
  mount(fakeApi());
  expect(screen.queryByRole("tab", { name: /检索|续写|审查|去味|AI 草稿|AI 助手/ })).not.toBeInTheDocument();
  expect(screen.getByRole("dialog", { name: "复盘与质检" })).toBeInTheDocument();
  expect(ALL_TABS).not.toContain("draft");
});

it("test_风格页签_挂载本地风格档案工作面", async () => {
  const getStyleProfile = vi.fn().mockResolvedValue({
    document: { samples: {}, banned: {}, targets: { avgSentenceChars: null, dialogueRatio: null }, updatedAt: "2026-01-01T00:00:00Z" },
    parameters: { sampleCount: 0, totalSampleWords: 0, avgSentenceChars: 0, medianSentenceChars: 0,
      dialogueRatio: 0, avgParagraphChars: 0, exclamationPer1k: 0, ellipsisPer1k: 0, sourceHash: "a".repeat(64) },
    readiness: { level: "insufficient", ready: false, sampleCount: 0, corpusWords: 0,
      minSamples: 10, minCorpusWords: 200000, missing: ["风格样本", "真实正文"], note: "依据不足。" },
    corpusWords: 0, corpusChapters: 0,
  });
  const api = fakeApi({ getStyleProfile });
  mount(api);
  await userEvent.click(screen.getByRole("tab", { name: "风格档案" }));
  await waitFor(() => expect(getStyleProfile).toHaveBeenCalledWith("project-1"));
  expect(screen.getByRole("heading", { name: /风格档案/ })).toBeInTheDocument();
});

it("test_体检页签_挂载章节体检工作面", async () => {
  const runCheckup = vi.fn().mockResolvedValue({
    chapterId: "c-1", chapterTitle: "雨夜", wordCount: 17, sourceHash: hash,
    generatedAt: "2026-12-31T00:00:00Z", verdict: "pass",
    counts: { passCount: 12, warnCount: 0, failCount: 0 },
    items: [{ code: "S0", name: "单章字数", status: "pass", value: "2200 字", target: "2100–2600 字",
      advice: "", veto: true }],
    appliedTargets: ["未设置风格档案目标：按默认量化规则体检"],
    note: "体检为本地确定性规则（不调用模型）。",
  });
  const api = fakeApi({ runCheckup });
  mount(api);
  await userEvent.click(screen.getByRole("tab", { name: "章节体检" }));
  expect(screen.getByRole("heading", { name: "章节风格体检" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "一键体检" }));
  await waitFor(() => expect(runCheckup).toHaveBeenCalledWith("project-1", "c-1"));
  expect(await screen.findByText("体检结论：通过")).toBeInTheDocument();
});
