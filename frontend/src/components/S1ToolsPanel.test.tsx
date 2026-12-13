import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import { ENABLED_TOOLS, TOOL_TABS, toolLabel, type ToolKey } from "../scope";
import type {
  ChapterMetadata,
  ComparisonStats,
  ConsistencyReport,
  ForeshadowView,
  MaterialView,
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
const material: MaterialView = {
  id: "m-abc123abc123", title: "城市资料", path: "08-素材/files/m-abc123abc123.md",
  tags: [], contentHash: hash, updatedAt: "2026-01-01T00:00:00Z", body: "雾都档案", fileHash: hash,
};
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
    listMaterials: vi.fn().mockResolvedValue([]),
    createMaterial: vi.fn().mockResolvedValue({ material, indexUpdated: true }),
    listSummaries: vi.fn().mockResolvedValue([summary]),
    generateChapterSummary: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    listForeshadows: vi.fn().mockResolvedValue([]),
    createForeshadow: vi.fn().mockResolvedValue(foreshadow),
    checkConsistency: vi.fn().mockResolvedValue(report),
    compareVersions: vi.fn().mockResolvedValue(comparison),
    ...overrides,
  } as unknown as WorkbenchApi;
}

const ALL_TABS: readonly ToolKey[] = TOOL_TABS.map(([key]) => key);

function mount(api: WorkbenchApi, snapshots: Snapshot[] = [], readOnly = false, tabs: readonly ToolKey[] = ALL_TABS) {
  render(<S1ToolsPanel open onClose={() => {}} project={project} api={api}
    chapter={chapter} snapshots={snapshots} readOnly={readOnly} tabs={tabs} />);
}

it("test_素材创建_保存权威内容并提示索引待重建", async () => {
  const api = fakeApi({ createMaterial: vi.fn().mockResolvedValue({ material, indexUpdated: false }) });
  mount(api);
  await userEvent.type(screen.getByLabelText("素材标题"), "城市资料");
  await userEvent.type(screen.getByLabelText("素材正文"), "雾都档案");
  await userEvent.click(screen.getByRole("button", { name: "创建素材" }));

  await waitFor(() => expect(api.createMaterial).toHaveBeenCalledWith("project-1", {
    title: "城市资料", body: "雾都档案", tags: [],
  }));
  expect(screen.getByRole("alert")).toHaveTextContent("素材已保存；检索缓存待重建");
});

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
  await userEvent.click(screen.getByRole("tab", { name: "检查" }));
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

it("test_默认开关_只渲染已放开的页签", () => {
  const api = fakeApi();
  render(<S1ToolsPanel open onClose={() => {}} project={project} api={api}
    chapter={chapter} snapshots={[]} readOnly={false} />);

  if (ENABLED_TOOLS.length === 0) {
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    return;
  }
  if (ENABLED_TOOLS.length === 1) {
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-label", toolLabel(ENABLED_TOOLS[0]));
    return;
  }
  expect(screen.getAllByRole("tab").map((el) => el.textContent)).toEqual(ENABLED_TOOLS.map((key) => toolLabel(key)));
});

it("test_零放开_面板整体不渲染", () => {
  mount(fakeApi(), [], false, []);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("test_单项放开_不出现页签条直接进入该工作面", () => {
  mount(fakeApi(), [], false, ["materials"]);
  expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  expect(screen.getByLabelText("素材标题")).toBeInTheDocument();
});

it("test_页签顺序_以注入顺序为准并默认停在首项", async () => {
  const api = fakeApi();
  mount(api, [], false, ["summaries", "materials"]);
  expect(screen.getAllByRole("tab").map((el) => el.textContent)).toEqual(["摘要", "素材"]);
  expect(screen.getByRole("tab", { name: "摘要" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("button", { name: "生成本章" })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("tab", { name: "素材" }));
  expect(screen.getByLabelText("素材标题")).toBeInTheDocument();
});
