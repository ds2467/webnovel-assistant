import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, ConsistencyReport, Project } from "../types";
import { ConsistencyWorkspace } from "./ConsistencyWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const report: ConsistencyReport = {
  chapterId: null,
  sourceHashes: { "c-1": "a".repeat(64) },
  generatedAt: "2026-01-01T00:00:00Z",
  mode: "rules",
  checkedChapterCount: 3,
  issues: [
    { severity: "error", code: "NAME_MISMATCH", message: "专名与设定圣经不一致", chapterId: "c-1", entityId: null, quote: "霜落剑" },
    { severity: "warning", code: "TIMELINE_GAP", message: "时间线缺少衔接", chapterId: null, entityId: null, quote: "" },
  ],
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return { checkConsistency: vi.fn().mockResolvedValue(report), ...overrides } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, current: ChapterMetadata | null = chapter) {
  render(<ConsistencyWorkspace project={project} api={api} chapter={current} />);
}

it("test_检查全书_展示检查范围与错误警告统计及问题明细", async () => {
  const api = fakeApi();
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "检查全书" }));

  await waitFor(() => expect(api.checkConsistency).toHaveBeenCalledWith("project-1", undefined));
  expect(screen.getByText("检查 3 章")).toBeInTheDocument();
  expect(screen.getByText("1 项错误 · 1 项警告")).toBeInTheDocument();
  expect(screen.getByText("错误 · NAME_MISMATCH")).toBeInTheDocument();
  expect(screen.getByText("警告 · TIMELINE_GAP")).toBeInTheDocument();
  expect(screen.getByText("专名与设定圣经不一致")).toBeInTheDocument();
  expect(screen.getByText("霜落剑")).toBeInTheDocument();
});

it("test_检查本章_传入当前章节且无问题时提示通过", async () => {
  const api = fakeApi({
    checkConsistency: vi.fn().mockResolvedValue({ ...report, chapterId: "c-1", checkedChapterCount: 1, issues: [] }),
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "检查本章" }));

  await waitFor(() => expect(api.checkConsistency).toHaveBeenCalledWith("project-1", "c-1"));
  expect(screen.getByText("本次规则检查未发现问题。")).toBeInTheDocument();
  expect(screen.getByText("检查 1 章")).toBeInTheDocument();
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
