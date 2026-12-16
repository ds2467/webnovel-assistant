import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterRecord, Project } from "../types";
import { Workbench } from "./Workbench";

const record: ChapterRecord = {
  id: "c-1", title: "雨夜", volume: "卷一", body: "正文", relativePath: "05-正文/卷一/雨夜.md",
  fileHash: "a".repeat(64),
  metadata: { id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 2,
    status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z" },
};
const project: Project = { projectId: "project-1", name: "雾都余烬" };
const firstSnapshot = { snapshotId: "s-1", chapterId: "c-1", reason: "初稿", timestamp: "2026-01-01T00:00:00Z", wordCount: 2, spanCount: 1, contentHash: "x", fileHash: record.fileHash, snapshotFile: "s-1.json" };
const editAck = { seq: 1, requestHash: "request", resultSeq: 1, checksum: "checksum", editorRevision: 1 };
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
    listCandidates: vi.fn().mockResolvedValue([]), createCandidate: vi.fn(),
    adoptCandidate: vi.fn(), dismissCandidate: vi.fn(), rollbackCandidate: vi.fn(),
    issueGrant: vi.fn(), listMaterials: vi.fn().mockResolvedValue([]),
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
    getBackupStatus: vi.fn().mockResolvedValue({
      lastSuccessAt: null, lastBackupId: null, lastKind: null, lastTarget: null,
      targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
    }), ...overrides,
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

  it("test_编辑区顶部动作条_点击药丸在右栏展开对应工作面且不弹窗", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    const bar = screen.getByRole("tablist", { name: "AI 动作" });
    expect(within(bar).getByRole("tab", { name: "查" })).toHaveAttribute("aria-selected", "true");
    expect(document.getElementById("chapter-status")?.querySelector('[role="tab"]')).toBeNull();
    expect(bar.closest("main.editor-column")).not.toBeNull();

    await userEvent.click(within(bar).getByRole("tab", { name: "审查" }));
    expect(within(bar).getByRole("tab", { name: "审查" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("助手 · 审查")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /AI 审查 · 雨夜/ })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("test_右栏收起后_点击顶部动作条药丸重新展开右栏", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await userEvent.click(screen.getByRole("button", { name: "收起右侧状态栏" }));
    const bar = screen.getByRole("tablist", { name: "AI 动作" });
    expect(within(bar).getByRole("tab", { name: "续写" })).toHaveAttribute("aria-selected", "false");

    await userEvent.click(within(bar).getByRole("tab", { name: "续写" }));
    expect(screen.getByRole("button", { name: "收起右侧状态栏" })).toHaveAttribute("aria-expanded", "true");
    expect(within(bar).getByRole("tab", { name: "续写" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("heading", { name: /续写候选 · 雨夜/ })).toBeInTheDocument();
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

  it("test_版本快照_保存后创建并可回滚重载正文", async () => {
    const saved = { ...record, body: "修改后正文", fileHash: "b".repeat(64), metadata: { ...record.metadata, wordCount: 5, lastAppliedSeq: 1 } };
    const rolledBack = { ...record, body: "快照正文", fileHash: "c".repeat(64), metadata: { ...record.metadata, wordCount: 4 } };
    const second = { ...firstSnapshot, snapshotId: "s-2", reason: "定稿", fileHash: saved.fileHash };
    const listSnapshots = vi.fn().mockResolvedValueOnce([firstSnapshot]).mockResolvedValueOnce([firstSnapshot, second]).mockResolvedValue([firstSnapshot, second]);
    const createSnapshot = vi.fn().mockResolvedValue(second);
    const saveChapter = vi.fn().mockResolvedValue({ fileHash: saved.fileHash, contentHash: "x", lastAppliedSeq: 1 });
    const rollbackSnapshot = vi.fn().mockResolvedValue({ fileHash: rolledBack.fileHash, contentHash: "x", lastAppliedSeq: 1 });
    const api = fakeApi({
      listSnapshots, createSnapshot, saveChapter, rollbackSnapshot,
      appendEdit: vi.fn().mockResolvedValue(editAck),
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValueOnce(saved).mockResolvedValue(rolledBack),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "修改后正文" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());

    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));
    await userEvent.type(screen.getByPlaceholderText(/快照说明/), "定稿");
    await userEvent.click(screen.getByRole("button", { name: "创建" }));
    await waitFor(() => expect(createSnapshot).toHaveBeenCalledWith("project-1", "c-1", "定稿"));
    expect(saveChapter).toHaveBeenCalledWith("project-1", "c-1", record.fileHash);
    expect(saveChapter.mock.invocationCallOrder[0]).toBeLessThan(createSnapshot.mock.invocationCallOrder[0]);
    await waitFor(() => expect(screen.getByText("定稿")).toBeInTheDocument());

    await userEvent.click(screen.getAllByRole("button", { name: "回滚" })[0]);
    await userEvent.click(screen.getByRole("button", { name: "确认回滚" }));
    await waitFor(() => expect(rollbackSnapshot).toHaveBeenCalledWith("project-1", "s-1", saved.fileHash));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("快照正文"));
  });

  it("test_创建快照_保存失败时保留正文且不创建", async () => {
    const createSnapshot = vi.fn();
    const saveChapter = vi.fn().mockRejectedValue(new Error("save failed"));
    const api = fakeApi({ createSnapshot, saveChapter, appendEdit: vi.fn().mockResolvedValue(editAck) });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "未保存正文" } });
    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));
    await userEvent.type(screen.getByPlaceholderText(/快照说明/), "失败节点");
    await userEvent.click(screen.getByRole("button", { name: "创建" }));

    await waitFor(() => expect(screen.getByText("正文尚未安全保存，未创建快照。")).toBeInTheDocument());
    expect(saveChapter).toHaveBeenCalled();
    expect(createSnapshot).not.toHaveBeenCalled();
    expect(screen.getByLabelText("章节正文")).toHaveValue("未保存正文");
  });

  it("test_备份状态_侧栏显示上次成功时间", async () => {
    const getBackupStatus = vi.fn().mockResolvedValue({
      lastSuccessAt: "2026-01-01T00:00:00Z", lastBackupId: "backup-1", lastKind: "full",
      lastTarget: "/bk", targets: ["/bk"], faultDomain: "independent-disk",
      independentFaultDomain: true, rpoVerified: true,
    });
    render(<Workbench api={fakeApi({ getBackupStatus })} project={project}
      onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByRole("button", { name: /备份与恢复/ }))
      .toHaveTextContent(/上次/));
    expect(getBackupStatus).toHaveBeenCalledWith("project-1");
  });

  it("test_创建备份_先保存当前正文再签发授权", async () => {
    const saved = { ...record, body: "备份前正文", fileHash: "d".repeat(64), metadata: { ...record.metadata, wordCount: 5, lastAppliedSeq: 1 } };
    const saveChapter = vi.fn().mockResolvedValue({ fileHash: saved.fileHash, contentHash: "x", lastAppliedSeq: 1 });
    const issueGrant = vi.fn().mockResolvedValue({ token: "grant-token" });
    const backupResult = {
      backupId: "backup-1", baseBackupId: null, projectId: project.projectId, kind: "full", timestamp: "2026-01-01T00:00:00Z",
      target: "/bk", manifestPath: "/bk/backup-1/backup-manifest.json", fileCount: 3,
      faultDomain: "same-volume", independentFaultDomain: false, rpoVerified: false,
    };
    const createBackup = vi.fn().mockResolvedValue(backupResult);
    const api = fakeApi({
      saveChapter, issueGrant, createBackup, appendEdit: vi.fn().mockResolvedValue(editAck),
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValue(saved),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={vi.fn().mockResolvedValue("/bk")} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "备份前正文" } });
    await userEvent.click(screen.getByRole("button", { name: /备份与恢复/ }));
    await userEvent.click(screen.getByText("点击选择备份存放目录…"));
    const dialog = screen.getByRole("dialog", { name: "备份与恢复" });
    const submit = within(dialog).getAllByRole("button", { name: "创建备份" })
      .find((element) => element.className.includes("primary-button"));
    if (!submit) throw new Error("create backup submit not found");
    await userEvent.click(submit);

    await waitFor(() => expect(createBackup).toHaveBeenCalledWith(project.projectId, "/bk", "grant-token"));
    expect(saveChapter).toHaveBeenCalledWith(project.projectId, "c-1", record.fileHash);
    expect(saveChapter.mock.invocationCallOrder[0]).toBeLessThan(issueGrant.mock.invocationCallOrder[0]);
    expect(issueGrant.mock.invocationCallOrder[0]).toBeLessThan(createBackup.mock.invocationCallOrder[0]);
  });

  it("test_未保存正文_回滚按钮禁用且不发送请求", async () => {
    const rollbackSnapshot = vi.fn();
    const api = fakeApi({
      rollbackSnapshot,
      listSnapshots: vi.fn().mockResolvedValue([firstSnapshot]),
      appendEdit: vi.fn().mockResolvedValue(editAck),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "未保存正文" } });
    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));

    expect(screen.getByRole("button", { name: "回滚" })).toBeDisabled();
    expect(rollbackSnapshot).not.toHaveBeenCalled();
  });

  it("test_回滚快照_版本冲突时保留正文并提示", async () => {
    const rollbackSnapshot = vi.fn().mockRejectedValue(new ApiError("stale", "STALE_FILE", 409));
    const api = fakeApi({ rollbackSnapshot, listSnapshots: vi.fn().mockResolvedValue([firstSnapshot]) });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));
    await userEvent.click(screen.getByRole("button", { name: "回滚" }));
    await userEvent.click(screen.getByRole("button", { name: "确认回滚" }));

    await waitFor(() => expect(screen.getByText("回滚失败，当前版本已变化或存在待恢复内容。")).toBeInTheDocument());
    expect(screen.getByLabelText("章节正文")).toHaveValue("正文");
    expect(api.getChapter).toHaveBeenCalledTimes(1);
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

  it("test_放开范围_检索在右栏且设定大纲数据回看入口均可见", async () => {
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await waitFor(() => expect(screen.getByLabelText("检索关键词")).toBeInTheDocument());
    expect(screen.getByLabelText("章节正文")).toBeVisible();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /数据与回看/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /作品设定/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /大纲与章卡/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /查设定/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "章卡" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /版本快照/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /备份与恢复/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /导出作品/ })).toBeInTheDocument();
    await waitFor(() => expect(api.listSnapshots).toHaveBeenCalledWith("project-1", "c-1"));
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

  it("test_章节删除_二次确认后移除章节", async () => {    const deleteChapter = vi.fn().mockResolvedValue(undefined);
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

  it("test_收工清单_只报当前章字数不统计全书", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "收工" }));

    const dialog = await screen.findByRole("dialog", { name: "今日收工" });
    expect(dialog).toHaveTextContent(/当前章\s*2\s*字/);
    expect(dialog).toHaveTextContent("雨夜");
    expect(dialog).not.toHaveTextContent("这本书");
    expect(dialog).not.toHaveTextContent(/共\s*\d/);
    expect(within(dialog).getByRole("button", { name: "收工" })).toBeEnabled();
  });

  it("test_收工_先保存当前正文再出清单", async () => {
    const saved = { ...record, body: "收工前正文", fileHash: "e".repeat(64),
      metadata: { ...record.metadata, wordCount: 5, lastAppliedSeq: 1 } };
    const saveChapter = vi.fn().mockResolvedValue({ fileHash: saved.fileHash, contentHash: "x", lastAppliedSeq: 1 });
    const api = fakeApi({
      saveChapter, appendEdit: vi.fn().mockResolvedValue(editAck),
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValue(saved),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "收工前正文" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());

    await userEvent.click(screen.getByRole("button", { name: "收工" }));

    expect(await screen.findByRole("dialog", { name: "今日收工" })).toBeInTheDocument();
    expect(saveChapter).toHaveBeenCalledWith("project-1", "c-1", record.fileHash);
  });

  it("test_收工清单_列出待处置恢复候选与快照", async () => {
    const recoveryMeta = { ...record.metadata, hasRecoveryCandidate: true };
    const api = fakeApi({
      listChapters: vi.fn().mockResolvedValue([recoveryMeta]),
      listSnapshots: vi.fn().mockResolvedValue([firstSnapshot]),
      recoveryCandidates: vi.fn().mockResolvedValue([{
        chapterId: "c-1", body: "恢复正文", lastAppliedSeq: 1, baseFileHash: record.fileHash,
      }]),
    });
    render(<Workbench api={api} project={project} readOnly onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveAttribute("readonly"));

    await userEvent.click(screen.getByRole("button", { name: "收工" }));

    const dialog = await screen.findByRole("dialog", { name: "今日收工" });
    expect(dialog).toHaveTextContent("未处置的恢复候选");
    expect(dialog).toHaveTextContent("初稿");
    expect(within(dialog).getByRole("button", { name: "知道了" })).toBeInTheDocument();
  });

  it("test_冲突与留档入口_打开面板并读取留档目录", async () => {
    const api = fakeApi({
      listConflictCopies: vi.fn().mockResolvedValue([]),
      listQuarantine: vi.fn().mockResolvedValue([]),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: /冲突与留档/ }));

    expect(await screen.findByRole("dialog", { name: "冲突与留档" })).toBeInTheDocument();
    await waitFor(() => expect(api.listConflictCopies).toHaveBeenCalledWith("project-1"));
    expect(api.listQuarantine).toHaveBeenCalledWith("project-1");
  });

  it("test_版本冲突_以磁盘为准_带当前哈希提交并重新加载正文", async () => {
    const resolveConflict = vi.fn().mockResolvedValue({
      resolution: "keep_disk", chapter: record, quarantinedFiles: [], preservedFiles: [],
      readOnly: false, readOnlyReasons: [],
    });
    const api = fakeApi({
      saveChapter: vi.fn().mockRejectedValue(new ApiError("磁盘已更新", "STALE_FILE", 409)),
      appendEdit: vi.fn().mockResolvedValue(editAck), resolveConflict,
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "我的版本" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());
    fireEvent.blur(screen.getByLabelText("章节正文"));

    const notice = await screen.findByRole("alert");
    expect(notice).toHaveTextContent("不会悄悄覆盖任何一版");
    // 冲突态必须给出明确出口，不能只有一个英文错误码
    await userEvent.click(within(notice).getByRole("button", { name: /以磁盘为准/ }));
    await userEvent.click(within(notice).getByRole("button", { name: "确认以磁盘为准" }));

    await waitFor(() => expect(resolveConflict)
      .toHaveBeenCalledWith("project-1", "c-1", "keep_disk", record.fileHash));
    await waitFor(() => expect(screen.queryByText("不会悄悄覆盖任何一版")).not.toBeInTheDocument());
    // 处理后回到干净的磁盘正文，而不是停在只读状态
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    expect(screen.getByLabelText("章节正文")).not.toHaveAttribute("readonly");
  });

  it("test_版本冲突_用我的版本覆盖_提交 keep_memory", async () => {
    const resolveConflict = vi.fn().mockResolvedValue({
      resolution: "keep_memory", chapter: { ...record, body: "我的版本" },
      quarantinedFiles: [], preservedFiles: ["conflict-disk.md"],
      readOnly: false, readOnlyReasons: [],
    });
    // 冲突处置前会重新读一次磁盘哈希，必须用这个最新值提交
    let resolved = false;
    const fresh = { ...record, body: "我的版本", fileHash: "b".repeat(64) };
    const api = fakeApi({
      saveChapter: vi.fn().mockRejectedValue(new ApiError("磁盘已更新", "STALE_FILE", 409)),
      appendEdit: vi.fn().mockResolvedValue(editAck),
      resolveConflict: resolveConflict.mockImplementation(async () => {
        resolved = true;
        return {
          resolution: "keep_memory", chapter: fresh, quarantinedFiles: [],
          preservedFiles: ["conflict-disk.md"], readOnly: false, readOnlyReasons: [],
        };
      }),
      getChapter: vi.fn(() => Promise.resolve(resolved ? fresh : record)),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "我的版本" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());
    fireEvent.blur(screen.getByLabelText("章节正文"));

    const notice = await screen.findByRole("alert");
    await userEvent.click(within(notice).getByRole("button", { name: /用我的版本覆盖/ }));
    await userEvent.click(within(notice).getByRole("button", { name: "确认覆盖" }));

    await waitFor(() => expect(resolveConflict)
      .toHaveBeenCalledWith("project-1", "c-1", "keep_memory", record.fileHash));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("我的版本"));
  });
  it("test_冲突章节_可直接换章且离开前保留磁盘版", async () => {
    const second = { ...record, id: "c-2", title: "晴窗", relativePath: "05-正文/卷一/晴窗.md",
      body: "第二章正文", fileHash: "f".repeat(64),
      metadata: { ...record.metadata, id: "c-2", title: "晴窗", order: 2 } };
    const resolveConflict = vi.fn().mockResolvedValue({
      resolution: "keep_disk", chapter: record, quarantinedFiles: [], preservedFiles: [],
      readOnly: false, readOnlyReasons: [],
    });
    const api = fakeApi({
      listChapters: vi.fn().mockResolvedValue([record.metadata, second.metadata]),
      getChapter: vi.fn((_, chapterId: string) => Promise.resolve(chapterId === "c-2" ? second : record)),
      saveChapter: vi.fn().mockRejectedValue(new ApiError("磁盘已更新", "STALE_FILE", 409)),
      appendEdit: vi.fn().mockResolvedValue(editAck), resolveConflict,
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "我的版本" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());
    fireEvent.blur(screen.getByLabelText("章节正文"));
    await screen.findByRole("alert");

    await userEvent.click(screen.getByRole("button", { name: /晴窗/ }));

    // 不能带着未处置的冲突日志切走，否则下次打开整本书只读
    await waitFor(() => expect(resolveConflict).toHaveBeenCalledWith("project-1", "c-1", "keep_disk"));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("第二章正文"));
  });

  it("test_候选_存入候选不改正文_采纳后写入并可一键回滚", async () => {
    const candidateId = `cand-${"1".repeat(32)}`;
    const pendingView = {
      candidate: {
        candidateId, chapterId: "c-1", title: "候选开头", source: "manual" as const, text: "候选正文",
        baseFileHash: record.fileHash, status: "pending" as const,
        createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
        adoption: null, rolledBackAt: null,
      },
      stale: false,
    };
    const adoptedView = {
      candidate: {
        ...pendingView.candidate, status: "adopted" as const,
        adoption: {
          mode: "replace" as const, adoptedAt: "2026-01-01T00:05:00Z",
          snapshotId: `snapshot-${"3".repeat(32)}`,
          beforeFileHash: record.fileHash, afterFileHash: "b".repeat(64),
          beforeBodyHash: "c".repeat(64), afterBodyHash: "d".repeat(64),
        },
      },
      stale: false,
    };
    const rolledBackView = {
      candidate: { ...pendingView.candidate, status: "rolled_back" as const, rolledBackAt: "2026-01-01T00:10:00Z" },
      stale: false,
    };
    const adoptedRecord = {
      ...record, body: "候选正文", fileHash: "b".repeat(64),
      metadata: { ...record.metadata, wordCount: 4, updatedAt: "2026-01-01T00:05:00Z" },
    };
    const rolledBackRecord = {
      ...record, body: "正文", fileHash: "e".repeat(64),
      metadata: { ...record.metadata, wordCount: 2, updatedAt: "2026-01-01T00:10:00Z" },
    };
    let phase = 0;
    let listed: unknown[] = [pendingView];
    const listCandidates = vi.fn(() => Promise.resolve(listed));
    const createCandidate = vi.fn().mockResolvedValue(pendingView);
    const adoptCandidate = vi.fn().mockImplementation(async () => {
      phase = 1;
      listed = [adoptedView];
      return { candidate: adoptedView.candidate, snapshotId: adoptedView.candidate.adoption.snapshotId,
        fileHash: adoptedRecord.fileHash, contentHash: "x" };
    });
    const rollbackCandidate = vi.fn().mockImplementation(async () => {
      phase = 2;
      listed = [rolledBackView];
      return { candidate: rolledBackView.candidate, fileHash: rolledBackRecord.fileHash, contentHash: "x" };
    });
    const getChapter = vi.fn(() => Promise.resolve(phase === 0 ? record : phase === 1 ? adoptedRecord : rolledBackRecord));
    const api = fakeApi({ listCandidates, createCandidate, adoptCandidate, rollbackCandidate, getChapter });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: /候选/ }));
    await userEvent.type(screen.getByLabelText("候选标题"), "候选开头");
    await userEvent.type(screen.getByLabelText("候选正文"), "候选正文");
    await userEvent.click(screen.getByRole("button", { name: "存入候选" }));
    await waitFor(() => expect(createCandidate).toHaveBeenCalledWith(
      "project-1", "c-1", { title: "候选开头", text: "候选正文", source: "manual" }));
    // 不采纳就不写正文
    expect(screen.getByLabelText("章节正文")).toHaveValue("正文");
    expect(screen.getByLabelText("候选标题")).toHaveValue("");

    await userEvent.click(screen.getByRole("button", { name: "采纳" }));
    await userEvent.click(screen.getByRole("button", { name: "确认采纳" }));
    await waitFor(() => expect(adoptCandidate).toHaveBeenCalledWith(
      "project-1", "c-1", candidateId, "replace", "确认采纳", record.fileHash));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("候选正文"));
    await waitFor(() => expect(screen.getByText("已采纳")).toBeInTheDocument());

    // 落盘后可见采纳前后的 diff
    await userEvent.click(screen.getByRole("button", { name: "看差异" }));
    const diff = screen.getByLabelText("候选差异");
    expect(diff).toHaveTextContent("采纳前 → 当前正文的差异");
    expect(diff).toHaveTextContent("新增 1 行，删除 1 行");

    await userEvent.click(screen.getByRole("button", { name: "回滚采纳" }));
    await userEvent.click(screen.getByRole("button", { name: "确认回滚" }));
    await waitFor(() => expect(rollbackCandidate).toHaveBeenCalledWith(
      "project-1", "c-1", candidateId, adoptedRecord.fileHash));
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await waitFor(() => expect(screen.getByText("已回滚")).toBeInTheDocument());
  });
});
