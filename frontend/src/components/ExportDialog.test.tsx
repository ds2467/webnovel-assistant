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
const secondChapter: ChapterMetadata = {
  id: "c-2", title: "晨雾", volume: "卷二", order: 1, wordCount: 8,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    issueGrant: vi.fn().mockResolvedValue({ token: "grant-token" }),
    exportChapters: vi.fn().mockResolvedValue({
      path: "/out/雾都余烬.txt", fileHash: "a".repeat(64), wordCount: 5, chapterIds: ["c-1"],
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function mount(
  api: WorkbenchApi,
  selectDirectory: () => Promise<string | null>,
  chapters: ChapterMetadata[] = [chapter],
) {
  render(<ExportDialog open project={project} chapters={chapters} defaultChapterId="c-1"
    api={api} selectDirectory={selectDirectory} onClose={() => {}} />);
}

it("test_默认导出整书TXT_全部章节按列表顺序签发授权并导出", async () => {
  const api = fakeApi();
  const selectDirectory = vi.fn().mockResolvedValue("/out");
  mount(api, selectDirectory, [chapter, secondChapter]);

  expect(screen.getByRole("radio", { name: "TXT 整书" })).toBeChecked();
  expect(screen.getByRole("checkbox", { name: /雨夜/ })).toBeChecked();
  expect(screen.getByRole("checkbox", { name: /晨雾/ })).toBeChecked();
  expect(screen.getByLabelText("文件名")).toHaveValue("雾都余烬.txt");

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await waitFor(() => expect(screen.getByText("/out")).toBeInTheDocument());

  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(api.issueGrant).toHaveBeenCalledWith("project-1", "export", "/out"));
  await waitFor(() => expect(api.exportChapters).toHaveBeenCalledWith(
    "project-1", ["c-1", "c-2"], "/out/雾都余烬.txt", "grant-token", "txt", undefined,
  ));
  expect(screen.getByText("已导出到 /out/雾都余烬.txt")).toBeInTheDocument();
});

it("test_切换Markdown格式_文件名后缀联动且只导出所选章节", async () => {
  const exportChapters = vi.fn().mockResolvedValue({
    path: "/out/雾都余烬.md", fileHash: "a".repeat(64), wordCount: 5, chapterIds: ["c-1"],
  });
  const api = fakeApi({ exportChapters });
  mount(api, vi.fn().mockResolvedValue("/out"), [chapter, secondChapter]);

  await userEvent.click(screen.getByRole("checkbox", { name: /晨雾/ }));
  await userEvent.click(screen.getByRole("radio", { name: "Markdown" }));
  expect(screen.getByLabelText("文件名")).toHaveValue("雾都余烬.md");

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(exportChapters).toHaveBeenCalledWith(
    "project-1", ["c-1"], "/out/雾都余烬.md", "grant-token", "markdown", undefined,
  ));
  expect(screen.getByText("已导出到 /out/雾都余烬.md")).toBeInTheDocument();
});

it("test_导出遇文件已存在_确认覆盖后带格式重试成功", async () => {
  const exportChapters = vi.fn()
    .mockRejectedValueOnce(new ApiError("conflict", "conflict", 409))
    .mockResolvedValueOnce({ path: "/out/雾都余烬.txt", fileHash: "a".repeat(64), wordCount: 5, chapterIds: ["c-1"] });
  const api = fakeApi({ exportChapters });
  mount(api, vi.fn().mockResolvedValue("/out"));

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(screen.getByText("确认覆盖")).toBeInTheDocument());
  await userEvent.click(screen.getByRole("button", { name: "确认覆盖" }));

  await waitFor(() => expect(api.issueGrant).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(exportChapters).toHaveBeenLastCalledWith(
    "project-1", ["c-1"], "/out/雾都余烬.txt", "grant-token", "txt", "确认覆盖",
  ));
  expect(screen.getByText("已导出到 /out/雾都余烬.txt")).toBeInTheDocument();
});

it("test_取消目录选择_不签发授权也不导出", async () => {
  const api = fakeApi();
  mount(api, vi.fn().mockResolvedValue(null));

  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  expect(api.issueGrant).not.toHaveBeenCalled();
  expect(api.exportChapters).not.toHaveBeenCalled();
  expect(screen.getByText("请选择导出目录。")).toBeInTheDocument();
});

it("test_清空章节后导出_提示至少选择一个章节", async () => {
  const api = fakeApi();
  mount(api, vi.fn().mockResolvedValue("/out"), [chapter, secondChapter]);

  await userEvent.click(screen.getByRole("button", { name: "清空" }));
  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  expect(api.exportChapters).not.toHaveBeenCalled();
  expect(screen.getByText("请至少选择一个章节。")).toBeInTheDocument();
});

it("test_导出DOCX并附带大纲与设定_传递扩展参数", async () => {
  const exportChapters = vi.fn().mockResolvedValue({
    path: "/out/雾都余烬.docx", fileHash: "a".repeat(64), wordCount: 5, chapterIds: ["c-1"],
  });
  const api = fakeApi({ exportChapters });
  mount(api, vi.fn().mockResolvedValue("/out"));

  await userEvent.click(screen.getByRole("radio", { name: "Word DOCX" }));
  expect(screen.getByLabelText("文件名")).toHaveValue("雾都余烬.docx");
  await userEvent.click(screen.getByLabelText("附带作品大纲"));
  await userEvent.click(screen.getByLabelText("附带作品设定"));
  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(exportChapters).toHaveBeenCalledWith(
    "project-1", ["c-1"], "/out/雾都余烬.docx", "grant-token", "docx", undefined,
    { includeOutline: true, includeSettings: true },
  ));
});

it("test_切换EPUB格式_文件名后缀自动替换", async () => {
  const api = fakeApi();
  mount(api, vi.fn().mockResolvedValue("/out"));
  await userEvent.click(screen.getByRole("radio", { name: "EPUB 电子书" }));
  expect(screen.getByLabelText("文件名")).toHaveValue("雾都余烬.epub");
});

it("test_文件名缺后缀_自动补全所选格式后缀", async () => {
  const api = fakeApi();
  mount(api, vi.fn().mockResolvedValue("/out"));

  await userEvent.clear(screen.getByLabelText("文件名"));
  await userEvent.type(screen.getByLabelText("文件名"), "新书稿");
  await userEvent.click(screen.getByText("点击选择导出目录…"));
  await userEvent.click(screen.getByRole("button", { name: "导出" }));

  await waitFor(() => expect(api.exportChapters).toHaveBeenCalledWith(
    "project-1", ["c-1"], "/out/新书稿.txt", "grant-token", "txt", undefined,
  ));
});
