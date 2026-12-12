import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { ChapterRecord, Project } from "../types";
import { Workbench } from "./Workbench";

const record: ChapterRecord = {
  id: "c-1", title: "雨夜", volume: "卷一", body: "正文", relativePath: "05-正文/卷一/雨夜.md",
  fileHash: "a".repeat(64),
  metadata: { id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
    status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z" },
};
const project: Project = { projectId: "project-1", name: "雾都余烬" };
const selectDirectory = () => Promise.resolve<string | null>(null);

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listChapters: vi.fn().mockResolvedValue([record.metadata]),
    getChapter: vi.fn().mockResolvedValue(record),
    recoveryCandidates: vi.fn().mockResolvedValue([]),
    createChapter: vi.fn(),
    renameChapter: vi.fn(), deleteChapter: vi.fn(),
    appendEdit: vi.fn(), saveChapter: vi.fn(), adoptRecovery: vi.fn(),
    listSnapshots: vi.fn().mockResolvedValue([]), createSnapshot: vi.fn(), rollbackSnapshot: vi.fn(),
    issueGrant: vi.fn(), listMaterials: vi.fn().mockResolvedValue([]), ...overrides,
  } as unknown as WorkbenchApi;
}

describe("Workbench", () => {
  it("test_右栏收起_保留正文并提供展开入口", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "收起右侧状态栏" }));
    expect(screen.getByRole("button", { name: "展开右侧状态栏" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByLabelText("章节正文")).toBeVisible();
  });

  it("test_待恢复版本_正文只读并可一键接管恢复", async () => {
    const adopted = { ...record, body: "恢复正文" };
    const candidate = { chapterId: "c-1", body: "恢复正文", lastAppliedSeq: 1, baseFileHash: record.fileHash };
    const adoptRecovery = vi.fn().mockResolvedValue({ fileHash: record.fileHash, contentHash: "x", lastAppliedSeq: 1 });
    const api = fakeApi({
      recoveryCandidates: vi.fn().mockResolvedValueOnce([candidate]).mockResolvedValueOnce([]),
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(adopted),
      adoptRecovery,
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);

    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveAttribute("readonly"));
    expect(screen.getByRole("alert")).toHaveTextContent("待恢复版本已锁定正文");
    expect(screen.getByLabelText("章节正文")).toHaveValue("恢复正文");

    await userEvent.click(within(screen.getByRole("alert")).getByRole("button", { name: /恢复接管/ }));

    await waitFor(() => expect(adoptRecovery).toHaveBeenCalledWith("project-1", "c-1", record.fileHash));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).not.toHaveAttribute("readonly"));
    expect(screen.getByLabelText("章节正文")).toHaveValue("恢复正文");
  });

  it("test_待恢复候选在其他章节_自动选中并展示候选预览", async () => {
    const first = { ...record, body: "", metadata: { ...record.metadata, wordCount: 0 } };
    const second = { ...record, id: "c-2", title: "第二章", body: "", metadata: {
      ...record.metadata, id: "c-2", title: "第二章", order: 2, wordCount: 0, hasRecoveryCandidate: true,
    } };
    const candidate = {
      chapterId: "c-2", body: "待恢复正文", lastAppliedSeq: 1, baseFileHash: second.fileHash,
    };
    const api = fakeApi({
      listChapters: vi.fn().mockResolvedValue([first.metadata, second.metadata]),
      getChapter: vi.fn().mockImplementation((_project: string, id: string) =>
        Promise.resolve(id === "c-2" ? second : first)),
      recoveryCandidates: vi.fn().mockImplementation((_project: string, id: string) =>
        Promise.resolve(id === "c-2" ? [candidate] : [])),
    });
    render(<Workbench api={api} project={project} readOnly onSelectDirectory={selectDirectory} />);

    await waitFor(() => expect(screen.getByRole("heading", { name: "第二章" })).toBeInTheDocument());
    expect(screen.getByLabelText("章节正文")).toHaveValue("待恢复正文");
    expect(screen.getByText("待恢复")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /1 个候选/ })).toBeEnabled();
  });

  // 1.0 freezes snapshot UI; re-enable together with EXTENDED_ENTRIES_ENABLED.
  it.skip("test_版本快照_创建后列表刷新并可回滚重载正文", async () => {
    const first = { snapshotId: "s-1", chapterId: "c-1", reason: "初稿", timestamp: "2026-01-01T00:00:00Z", wordCount: 2, spanCount: 1, contentHash: "x", fileHash: record.fileHash, snapshotFile: "s-1.json" };
    const second = { ...first, snapshotId: "s-2", reason: "定稿" };
    const rolledBack = { ...record, body: "回滚后正文" };
    const listSnapshots = vi.fn()
      .mockResolvedValueOnce([first])
      .mockResolvedValueOnce([first, second])
      .mockResolvedValue([first, second]);
    const createSnapshot = vi.fn().mockResolvedValue(second);
    const rollbackSnapshot = vi.fn().mockResolvedValue({ fileHash: record.fileHash, contentHash: "x", lastAppliedSeq: 0 });
    const api = fakeApi({
      listSnapshots, createSnapshot, rollbackSnapshot,
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValue(rolledBack),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await waitFor(() => expect(listSnapshots).toHaveBeenCalled());

    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));
    await userEvent.type(screen.getByPlaceholderText(/快照说明/), "定稿");
    await userEvent.click(screen.getByRole("button", { name: "创建" }));
    await waitFor(() => expect(createSnapshot).toHaveBeenCalledWith("project-1", "c-1", "定稿"));
    await waitFor(() => expect(screen.getByText("定稿")).toBeInTheDocument());

    const rollbackButtons = screen.getAllByRole("button", { name: "回滚" });
    await userEvent.click(rollbackButtons[0]);
    await userEvent.click(screen.getByRole("button", { name: "确认回滚" }));
    await waitFor(() => expect(rollbackSnapshot).toHaveBeenCalledWith("project-1", "s-1", record.fileHash));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("回滚后正文"));
  });

  it("test_只读恢复章节无本地修改_允许切换到其他章节", async () => {
    const second = { ...record, id: "c-2", title: "第二章", body: "第二正文",
      metadata: { ...record.metadata, id: "c-2", title: "第二章", order: 2 } };
    const api = fakeApi({
      listChapters: vi.fn().mockResolvedValue([record.metadata, second.metadata]),
      getChapter: vi.fn().mockImplementation((_project, id) => Promise.resolve(id === "c-1" ? record : second)),
      recoveryCandidates: vi.fn().mockImplementation((_project, id) => Promise.resolve(id === "c-1" ? [{
        chapterId: "c-1", body: "恢复正文", lastAppliedSeq: 1, baseFileHash: record.fileHash,
      }] : [])),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveAttribute("readonly"));

    await userEvent.click(screen.getByRole("button", { name: /^02.*第二章/ }));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("第二正文"));
  });

  it("test_1.0范围_仅展示核心写作入口", async () => {
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    expect(screen.queryByRole("button", { name: /数据与回看/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /作品设定/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /大纲与章卡/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /备份与恢复/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /导出 Markdown/ })).toBeInTheDocument();
    expect(api.listSnapshots).not.toHaveBeenCalled();
  });

  it("test_章节重命名_保存后更新标题并刷新编辑器基线", async () => {
    const renamed = { ...record, title: "晴窗", fileHash: "b".repeat(64),
      metadata: { ...record.metadata, title: "晴窗" } };
    const renameChapter = vi.fn().mockResolvedValue(renamed);
    const api = fakeApi({
      renameChapter,
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(record).mockResolvedValue(renamed),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "重命名 雨夜" }));
    const input = screen.getByLabelText("重命名章节");
    await userEvent.clear(input);
    await userEvent.type(input, "晴窗");
    await userEvent.click(screen.getByRole("button", { name: "保存" }));

    await waitFor(() => expect(renameChapter).toHaveBeenCalledWith("project-1", "c-1", "晴窗", record.fileHash));
    await waitFor(() => expect(screen.getByRole("heading", { name: "晴窗" })).toBeInTheDocument());
  });

  it("test_章节删除_二次确认后移除章节", async () => {
    const deleteChapter = vi.fn().mockResolvedValue(undefined);
    const api = fakeApi({
      deleteChapter,
      listChapters: vi.fn().mockResolvedValueOnce([record.metadata]).mockResolvedValue([]),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "删除 雨夜" }));
    expect(screen.getByRole("alertdialog", { name: "删除章节确认" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "确认删除" }));

    await waitFor(() => expect(deleteChapter).toHaveBeenCalledWith("project-1", "c-1", record.fileHash));
    await waitFor(() => expect(screen.queryByRole("button", { name: /雨夜/ })).not.toBeInTheDocument());
  });
});
