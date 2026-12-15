import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, SummaryView } from "../types";
import { SummaryWorkspace } from "./SummaryWorkspace";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const hash = "a".repeat(64);
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const summary: SummaryView = {
  item: {
    summaryId: "sum-1", kind: "chapter", parentId: "c-1", text: "林岚在雨夜入城。",
    sourceHashes: { "c-1": hash }, origin: "local", updatedAt: "2026-01-01T00:00:00Z",
  },
  stale: true,
  currentSourceHashes: { "c-1": hash },
  candidates: [{
    candidateId: "sc-1", targetSummaryId: "sum-1", kind: "chapter", parentId: "c-1",
    text: "林岚冒雨入城，城门已闭。", sourceHashes: { "c-1": hash }, createdAt: "2026-01-02T00:00:00Z",
  }],
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listSummaries: vi.fn().mockResolvedValue([summary]),
    generateChapterSummary: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    generateVolumeSummary: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    generateBookSummary: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    updateManualSummary: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    adoptSummaryCandidate: vi.fn().mockResolvedValue({ item: summary.item, stale: false, candidate: null }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, current: ChapterMetadata | null = chapter, readOnly = false) {
  render(<SummaryWorkspace project={project} api={api} chapter={current} readOnly={readOnly} />);
}

it("test_摘要列表_展示来源与过期标记及待采纳候选", async () => {
  mount(fakeApi());

  await waitFor(() => expect(screen.getByText("章摘要 · c-1")).toBeInTheDocument());
  expect(screen.getByText("林岚在雨夜入城。")).toBeInTheDocument();
  expect(screen.getByText(/本地生成/)).toHaveTextContent("已过期");
  expect(screen.getByText("新候选（尚未覆盖人工版）")).toBeInTheDocument();
  expect(screen.getByText("林岚冒雨入城，城门已闭。")).toBeInTheDocument();
});

it("test_生成摘要_按当前章当前卷与全书调用接口并刷新列表", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(api.listSummaries).toHaveBeenCalledTimes(1));

  await userEvent.click(screen.getByRole("button", { name: "生成本章" }));
  await waitFor(() => expect(api.generateChapterSummary).toHaveBeenCalledWith("project-1", "c-1"));

  await userEvent.click(screen.getByRole("button", { name: "生成本卷" }));
  await waitFor(() => expect(api.generateVolumeSummary).toHaveBeenCalledWith("project-1", "卷一"));

  await userEvent.click(screen.getByRole("button", { name: "生成全书" }));
  await waitFor(() => expect(api.generateBookSummary).toHaveBeenCalledWith("project-1"));
  await waitFor(() => expect(api.listSummaries).toHaveBeenCalledTimes(4));
});

it("test_人工修改摘要_保存后调用更新接口", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByText("林岚在雨夜入城。")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "人工修改" }));
  const editor = screen.getByLabelText("人工摘要");
  expect(editor).toHaveValue("林岚在雨夜入城。");
  await userEvent.clear(editor);
  await userEvent.type(editor, "人工改写的摘要");
  await userEvent.click(screen.getByRole("button", { name: "保存人工摘要" }));

  await waitFor(() =>
    expect(api.updateManualSummary).toHaveBeenCalledWith("project-1", "sum-1", "人工改写的摘要"));
  await waitFor(() => expect(screen.queryByLabelText("人工摘要")).not.toBeInTheDocument());
});

it("test_采纳摘要候选_调用采纳接口并刷新", async () => {
  const api = fakeApi();
  mount(api);
  await waitFor(() => expect(screen.getByRole("button", { name: "确认采纳候选" })).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "确认采纳候选" }));

  await waitFor(() => expect(api.adoptSummaryCandidate).toHaveBeenCalledWith("project-1", "sc-1"));
  await waitFor(() => expect(api.listSummaries).toHaveBeenCalledTimes(2));
});

it("test_未选章节_禁用本章与本卷生成且保留全书生成", async () => {
  const api = fakeApi({ listSummaries: vi.fn().mockResolvedValue([]) });
  mount(api, null);

  expect(screen.getByRole("button", { name: "生成本章" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "生成本卷" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "生成全书" })).toBeEnabled();
  await waitFor(() =>
    expect(screen.getByText("尚无摘要，请先保存正文后生成本章摘要。")).toBeInTheDocument());
});

it("test_生成失败_展示接口错误信息", async () => {
  const api = fakeApi({
    generateBookSummary: vi.fn().mockRejectedValue(new ApiError("请先生成下级摘要", "SUMMARY_CHILD_MISSING", 409)),
  });
  mount(api);

  await userEvent.click(screen.getByRole("button", { name: "生成全书" }));

  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("请先生成下级摘要"));
});
