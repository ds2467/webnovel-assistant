import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project } from "../types";
import { ExportDialog } from "./ExportDialog";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 5,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    issueGrant: vi.fn().mockResolvedValue({ token: "grant-token" }),
    exportMarkdown: vi.fn().mockResolvedValue({
      path: "/out/雾都余烬.md", fileHash: "a".repeat(64), wordCount: 5, chapterIds: ["c-1"],
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(api: WorkbenchApi, selectDirectory: () => Promise<string | null>) {
  render(<ExportDialog open project={project} chapters={[chapter]} defaultChapterId="c-1"
    api={api} selectDirectory={selectDirectory} onClose={() => {}} />);
}

it("test_选择目录并导出_签发授权后成功导出", async () => {
  const api = fakeApi();
  const selectDirectory = vi.fn().mockResolvedValue("/out");
  mount(api, selectDirectory);

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await waitFor(() => expect(screen.getByText("/out")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(api.issueGrant).toHaveBeenCalledWith("project-1", "export", "/out"));
  await waitFor(() => expect(api.exportMarkdown).toHaveBeenCalledWith(
    "project-1", ["c-1"], "/out/雾都余烬.md", "grant-token", undefined,
  ));
  expect(screen.getByText("已导出到 /out/雾都余烬.md")).toBeInTheDocument();
});

it("test_导出遇文件已存在_确认覆盖后重试成功", async () => {
  const exportMarkdown = vi.fn()
    .mockRejectedValueOnce(new ApiError("conflict", "conflict", 409))
    .mockResolvedValueOnce({ path: "/out/雾都余烬.md", fileHash: "a".repeat(64), wordCount: 5, chapterIds: ["c-1"] });
  const api = fakeApi({ exportMarkdown });
  mount(api, vi.fn().mockResolvedValue("/out"));

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(screen.getByText("确认覆盖")).toBeInTheDocument());
  await userEvent.click(screen.getByRole("button", { name: "确认覆盖" }));

  await waitFor(() => expect(api.issueGrant).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(exportMarkdown).toHaveBeenLastCalledWith(
    "project-1", ["c-1"], "/out/雾都余烬.md", "grant-token", "确认覆盖",
  ));
  expect(screen.getByText("已导出到 /out/雾都余烬.md")).toBeInTheDocument();
});

it("test_取消目录选择_不签发授权也不导出", async () => {
  const api = fakeApi();
  mount(api, vi.fn().mockResolvedValue(null));

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  expect(api.issueGrant).not.toHaveBeenCalled();
  expect(api.exportMarkdown).not.toHaveBeenCalled();
  expect(screen.getByText("请选择导出目录。")).toBeInTheDocument();
});
