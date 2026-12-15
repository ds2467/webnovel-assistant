import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, Snapshot, VersionComparison } from "../types";
import { ComparisonWorkspace } from "./ComparisonWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const hash = "a".repeat(64);
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const snapshot = (id: string, reason: string): Snapshot => ({
  snapshotId: id, chapterId: "c-1", reason, timestamp: "2026-01-01T00:00:00Z",
  wordCount: 2, spanCount: 1, contentHash: "x", fileHash: hash, snapshotFile: `${id}.json`,
});
const snapshots = [snapshot("s-1", "初稿"), snapshot("s-2", "定稿")];
const comparison: VersionComparison = {
  chapterId: "c-1",
  left: { source: "snapshot", snapshotId: "s-1", label: "初稿", contentHash: "x", fileHash: hash, wordCount: 2 },
  right: { source: "current", snapshotId: null, label: "当前已保存版本", contentHash: "y", fileHash: hash, wordCount: 3 },
  operations: [
    { op: "equal", leftStart: 0, leftEnd: 2, rightStart: 0, rightEnd: 2, leftText: "旧句", rightText: "旧句", sentences: [] },
    {
      op: "replace", leftStart: 2, leftEnd: 4, rightStart: 2, rightEnd: 4, leftText: "原句", rightText: "改句",
      sentences: [{
        op: "replace", leftStart: 0, leftEnd: 2, rightStart: 0, rightEnd: 2, leftText: "原句", rightText: "改句",
        inline: [{ op: "replace", leftStart: 0, leftEnd: 1, rightStart: 0, rightEnd: 1, leftText: "原", rightText: "改" }],
      }],
    },
  ],
  stats: { equalParagraphs: 1, addedParagraphs: 0, deletedParagraphs: 0, changedParagraphs: 1 },
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return { compareVersions: vi.fn().mockResolvedValue(comparison), ...overrides } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, items: Snapshot[] = snapshots, current: ChapterMetadata | null = chapter) {
  render(<ComparisonWorkspace project={project} api={api} chapter={current} snapshots={items} />);
}

it("test_两版对比_展示差异统计并可切换未变化段落", async () => {
  const api = fakeApi();
  mount(api);

  expect(screen.getByLabelText("左侧快照")).toHaveValue("s-1");
  await userEvent.click(screen.getByRole("button", { name: "开始对比" }));

  await waitFor(() => expect(api.compareVersions).toHaveBeenCalledWith("project-1", "c-1", "s-1", undefined));
  expect(screen.getByText("新增 0 · 删除 0 · 修改 1 · 未变 1")).toBeInTheDocument();
  expect(screen.getByText("原")).toBeInTheDocument();
  expect(screen.getByText("改")).toBeInTheDocument();
  expect(screen.queryByText("旧句")).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "显示未变化段落" }));
  expect(screen.getAllByText("旧句")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "隐藏未变化段落" })).toBeInTheDocument();
});

it("test_无快照_提示先创建快照并禁用对比", () => {
  const api = fakeApi();
  mount(api, []);

  expect(screen.getByText("请先在右侧状态栏创建版本快照。")).toBeInTheDocument();
  expect(screen.getByLabelText("左侧快照")).toHaveValue("");
  expect(screen.getByRole("button", { name: "开始对比" })).toBeDisabled();
  expect(api.compareVersions).not.toHaveBeenCalled();
});

it("test_左右选择同一版本_提示并禁用对比_改选后可对比快照之间差异", async () => {
  const api = fakeApi();
  mount(api);

  await userEvent.selectOptions(screen.getByLabelText("右侧版本"), "s-1");
  expect(screen.getByText("请选择两个不同的版本。")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "开始对比" })).toBeDisabled();

  await userEvent.selectOptions(screen.getByLabelText("右侧版本"), "s-2");
  expect(screen.queryByText("请选择两个不同的版本。")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "开始对比" }));

  await waitFor(() => expect(api.compareVersions).toHaveBeenCalledWith("project-1", "c-1", "s-1", "s-2"));
});

it("test_对比失败_展示接口错误信息", async () => {
  const api = fakeApi({
    compareVersions: vi.fn().mockRejectedValue(new ApiError("快照已不存在", "SNAPSHOT_NOT_FOUND", 404)),
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "开始对比" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("快照已不存在"));
  expect(screen.queryByText(/新增 \d+/)).not.toBeInTheDocument();
});
