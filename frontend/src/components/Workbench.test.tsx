import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

/** Open the low-frequency "更多功能" dropdown next to the AI action pills. */
async function openMoreMenu(): Promise<HTMLElement> {
  await userEvent.click(screen.getByRole("button", { name: "更多功能" }));
  return screen.getByRole("region", { name: "更多功能面板" });
}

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
    }),
    getMemo: vi.fn().mockResolvedValue({ content: "", sourceHash: "" }),
    updateMemo: vi.fn().mockImplementation((_projectId: string, content: string) =>
      Promise.resolve({ content, sourceHash: "memo-hash" })),
    getMemos: vi.fn().mockResolvedValue({
      items: [{ id: "memo-default", title: "默认备忘录", content: "", updatedAt: "" }],
      sourceHash: "",
    }),
    createMemo: vi.fn().mockImplementation((_projectId: string, payload: { title: string; content?: string }) =>
      Promise.resolve({
        items: [
          { id: "memo-default", title: "默认备忘录", content: "", updatedAt: "" },
          { id: "memo-2", title: payload.title, content: payload.content ?? "", updatedAt: "" },
        ],
        sourceHash: "memo-hash",
      })),
    updateMemoItem: vi.fn().mockImplementation((
      _projectId: string, memoId: string, payload: { title?: string; content: string },
    ) => Promise.resolve({
      items: [{ id: memoId, title: payload.title ?? "默认备忘录", content: payload.content, updatedAt: "" }],
      sourceHash: "memo-hash",
    })),
    deleteMemo: vi.fn().mockResolvedValue({
      items: [{ id: "memo-default", title: "默认备忘录", content: "", updatedAt: "" }],
      sourceHash: "memo-hash",
    }),
    getBible: vi.fn().mockResolvedValue({
      entries: [
        { id: "s-1", type: "character", name: "沈砚", aliases: ["阿砚"], fields: {}, refs: [], body: "冷静的捕快" },
        { id: "s-2", type: "worldview", name: "雾都", aliases: [], fields: {}, refs: [], body: "终年多雾" },
      ],
      sourceHash: "bible-hash",
    }),
    getDerivatives: vi.fn().mockResolvedValue([]),
    getHealth: vi.fn().mockResolvedValue({ issues: [] }),
    getEmergence: vi.fn().mockResolvedValue({
      revision: 1, characters: [], ledger: [], pendingPreview: null, adoptions: [],
      libraryCharacters: [], updatedAt: null,
    }),
    updateEmergenceState: vi.fn(),
    syncEmergenceCharacters: vi.fn(),
    generateEmergencePreview: vi.fn(),
    discardEmergencePreview: vi.fn(),
    adoptEmergencePreview: vi.fn(),
    ...overrides,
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

  it("test_无障碍_跳过链接可直达正文且正文关联保存状态说明", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    const textarea = await screen.findByLabelText("章节正文");
    expect(textarea).toHaveAttribute("id", "manuscript-editor");
    expect(textarea).toHaveAttribute("aria-describedby", "editor-status-hint");
    expect(textarea).toHaveAttribute("aria-keyshortcuts", expect.stringContaining("Control+S"));
    expect(document.getElementById("editor-status-hint")).toHaveAttribute("aria-label", "正文保存状态");

    const skip = screen.getByRole("link", { name: "跳到正文" });
    await userEvent.click(skip);
    expect(textarea).toHaveFocus();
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
    await openMoreMenu();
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
      getChapter: vi.fn().mockResolvedValueOnce(record).mockResolvedValue(rolledBack),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "修改后正文" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());

    await openMoreMenu();
    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));
    await userEvent.type(screen.getByPlaceholderText(/快照说明/), "定稿");
    await userEvent.click(screen.getByRole("button", { name: "创建" }));
    await waitFor(() => expect(createSnapshot).toHaveBeenCalledWith("project-1", "c-1", "定稿"));
    expect(saveChapter).toHaveBeenCalledWith("project-1", "c-1", record.fileHash);
    expect(saveChapter.mock.invocationCallOrder[0]).toBeLessThan(createSnapshot.mock.invocationCallOrder[0]);
    await waitFor(() => expect(screen.getAllByText("定稿").length).toBeGreaterThan(0));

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
    await openMoreMenu();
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
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    const menu = await openMoreMenu();
    await waitFor(() => expect(within(menu).getByRole("button", { name: /备份与恢复/ }))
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
      getChapter: vi.fn().mockResolvedValue(record),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={vi.fn().mockResolvedValue("/bk")} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "备份前正文" } });
    await openMoreMenu();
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
    await openMoreMenu();
    await userEvent.click(screen.getByRole("button", { name: /版本快照/ }));

    expect(screen.getByRole("button", { name: "回滚" })).toBeDisabled();
    expect(rollbackSnapshot).not.toHaveBeenCalled();
  });

  it("test_回滚快照_版本冲突时保留正文并提示", async () => {
    const rollbackSnapshot = vi.fn().mockRejectedValue(new ApiError("stale", "STALE_FILE", 409));
    const api = fakeApi({ rollbackSnapshot, listSnapshots: vi.fn().mockResolvedValue([firstSnapshot]) });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await openMoreMenu();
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
    expect(screen.getByRole("button", { name: /作品设定/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /大纲与章卡/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /查设定/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "章卡" })).not.toBeInTheDocument();
    await waitFor(() => expect(api.listSnapshots).toHaveBeenCalledWith("project-1", "c-1"));

    const menu = await openMoreMenu();
    expect(within(menu).getByRole("button", { name: /数据与回看/ })).toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: /版本快照/ })).toBeEnabled();
    expect(within(menu).getByRole("button", { name: /备份与恢复/ })).toBeEnabled();
    expect(within(menu).getByRole("button", { name: /导出作品/ })).toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: /冲突与留档/ })).toBeInTheDocument();
  });

  it("test_作品页左侧栏_只保留策划入口与章节且低频工具收进AI旁下拉框", async () => {
    const onExit = vi.fn();
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory}
      onExitLibrary={onExit} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"), { timeout: 4000 });

    const left = document.querySelector(".workbench-left") as HTMLElement;
    const grid = document.querySelector(".workbench-grid") as HTMLElement;
    expect(left).not.toBeNull();
    // 左栏顶部只保留备忘录、作品设定（下拉收纳角色库/词条库/世界设定）、大纲与章卡与世界涌现。
    const tools = within(left).getByRole("region", { name: "作品功能模块" });
    expect(within(tools).getAllByRole("button").map((button) => button.textContent)).toEqual([
      "备忘录写作提醒与伏笔点击查看",
      "作品设定角色库 · 词条库 · 世界设定展开 ▾",
      "大纲与章卡结构规划点击操作",
      "世界涌现角色出手 · 碰撞 · 账本点击操作",
    ]);
    expect(within(tools).getByRole("button", { name: /角色库/ })).toBeInTheDocument();
    for (const name of [/数据与回看/, /候选/, /版本快照/, /恢复接管/, /冲突与留档/, /导出作品/, /备份与恢复/]) {
      expect(within(left).queryByRole("button", { name })).not.toBeInTheDocument();
    }
    const chapterNav = within(left).getByRole("navigation", { name: "章节列表" });
    // 章节列表排在「作品设定」「大纲与章卡」下方。
    expect(tools.compareDocumentPosition(chapterNav) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // 低频工具集中在编辑区顶部 AI 动作条旁的「更多功能」下拉框里。
    const actionBar = document.querySelector(".editor-actionbar") as HTMLElement;
    const trigger = within(actionBar).getByRole("button", { name: "更多功能" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("region", { name: "更多功能面板" })).not.toBeInTheDocument();
    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const menu = within(actionBar).getByRole("region", { name: "更多功能面板" });
    for (const name of [/数据与回看/, /候选/, /版本快照/, /恢复接管/, /冲突与留档/, /导出作品/, /备份与恢复/]) {
      expect(within(menu).getByRole("button", { name })).toBeInTheDocument();
    }
    // 候选 / 版本快照在下拉框内直接管理，收起后回到菜单而不占左侧栏。
    await userEvent.click(within(menu).getByRole("button", { name: /候选/ }));
    expect(within(menu).getByRole("region", { name: "候选区" })).toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("button", { name: "收起候选" }));
    expect(within(menu).queryByRole("region", { name: "候选区" })).not.toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("button", { name: /版本快照/ }));
    expect(within(menu).getByPlaceholderText(/快照说明/)).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("region", { name: "更多功能面板" })).not.toBeInTheDocument();

    // 左栏整栏收起为图标窄条：只保留章节列表与两个策划入口。
    await userEvent.click(within(left).getByRole("button", { name: "收起侧边栏" }));
    expect(left).toHaveClass("is-collapsed");
    expect(grid).toHaveClass("left-collapsed");
    const rail = within(left).getByRole("navigation", { name: "作品页侧边栏" });
    for (const name of ["章节列表", "备忘录", "作品设定", "大纲与章卡", "世界涌现"]) {
      expect(within(rail).getByRole("button", { name })).toBeInTheDocument();
    }
    for (const name of ["数据与回看", "候选", "版本快照", "恢复接管", "冲突与留档", "导出作品", "备份与恢复"]) {
      expect(within(rail).queryByRole("button", { name })).not.toBeInTheDocument();
    }
    expect(within(rail).getByRole("button", { name: "展开侧边栏" })).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(within(rail).getByRole("button", { name: "章节列表" }));
    expect(left).not.toHaveClass("is-collapsed");
    expect(within(left).getByRole("navigation", { name: "章节列表" })).toBeInTheDocument();

    // 作品页内一级导航隐藏，通过显式「返回作品库」回到一级页面。
    expect(screen.getByRole("button", { name: "返回作品库" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "返回作品库" }));
    expect(onExit).toHaveBeenCalledTimes(1);
  });

  it("test_作品设定下拉_角色库词条库与世界设定均可打开对应视图", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"), { timeout: 4000 });
    const tools = screen.getByRole("region", { name: "作品功能模块" });
    await userEvent.click(within(tools).getByRole("button", { name: /作品设定/ }));
    const menu = screen.getByRole("menu", { name: "作品设定下拉菜单" });
    for (const name of ["作品设定总览", "角色库", "词条库"]) {
      expect(within(menu).getByRole("menuitem", { name: new RegExp(name) })).toBeInTheDocument();
    }
    for (const name of ["世界观", "故事线", "结局", "关系", "时间线", "铁律"]) {
      expect(within(menu).getByRole("menuitem", { name: new RegExp(`^${name}$`) })).toBeInTheDocument();
    }
    await userEvent.click(within(menu).getByRole("menuitem", { name: /角色库/ }));
    const dialog = await screen.findByRole("dialog", { name: "角色库" });
    expect((await within(dialog).findAllByText("沈砚")).length).toBeGreaterThan(0);
    expect(within(dialog).queryByText("雾都")).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "关闭" }));

    await userEvent.click(within(tools).getByRole("button", { name: /作品设定/ }));
    await userEvent.click(within(screen.getByRole("menu", { name: "作品设定下拉菜单" }))
      .getByRole("menuitem", { name: /词条库/ }));
    const glossary = await screen.findByRole("dialog", { name: "词条库" });
    expect(await within(glossary).findByText("雾都")).toBeInTheDocument();
    expect(within(glossary).queryByText("沈砚")).not.toBeInTheDocument();
  });

  it("test_备忘录_可编辑保存并即时显示在入口上", async () => {
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"), { timeout: 4000 });
    const tools = screen.getByRole("region", { name: "作品功能模块" });
    await userEvent.click(within(tools).getByRole("button", { name: /备忘录/ }));
    const dialog = await screen.findByRole("dialog", { name: "备忘录" });
    const textarea = within(dialog).getByLabelText("备忘录内容");
    await userEvent.type(textarea, "本章别让女二暴露身份");
    await userEvent.click(within(dialog).getByRole("button", { name: "保存备忘录" }));
    await waitFor(() => expect(api.updateMemoItem).toHaveBeenCalledWith(
      "project-1", "memo-default",
      { title: "默认备忘录", content: "本章别让女二暴露身份", sourceHash: null },
    ));
    expect(await within(dialog).findByText(/已保存/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "关闭" }));
    expect(within(tools).getByRole("button", { name: /本章别让女二暴露身份/ })).toBeInTheDocument();
  });

  it("test_新建章节入口_位于章节栏顶部而非底部", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"), { timeout: 4000 });
    const left = document.querySelector(".workbench-left") as HTMLElement;
    const createButton = within(left).getByRole("button", { name: "新建章节" });
    const chapterNav = within(left).getByRole("navigation", { name: "章节列表" });
    expect(createButton.compareDocumentPosition(chapterNav) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const chapterItem = chapterNav.querySelector(".chapter-item") as HTMLElement;
    expect(chapterItem).not.toBeNull();
    expect(chapterItem.compareDocumentPosition(createButton) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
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

  it("test_章节重命名_提示条支持短时撤销回原标题", async () => {
    let current = { ...record };
    const getChapter = vi.fn().mockImplementation(async () => current);
    const renameChapter = vi.fn().mockImplementation(
      async (_projectId: string, _chapterId: string, title: string) => {
        current = { ...current, title, metadata: { ...current.metadata, title } };
        return current;
      },
    );
    render(<Workbench api={fakeApi({ renameChapter, getChapter })} project={project}
      onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "重命名 雨夜" }));
    const input = screen.getByLabelText("重命名章节");
    await userEvent.clear(input);
    await userEvent.type(input, "晴窗");
    await userEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "晴窗" })).toBeInTheDocument());

    const toast = (await screen.findAllByRole("status"))
      .find((element) => element.textContent?.includes("已重命名为「晴窗」"));
    expect(toast).toBeDefined();
    await userEvent.click(within(toast!).getByRole("button", { name: "撤销" }));
    await waitFor(() => expect(renameChapter).toHaveBeenLastCalledWith(
      "project-1", "c-1", "雨夜", expect.any(String),
    ));
  });

  it("test_章节状态切换_提示条支持短时撤销回原状态", async () => {
    let current = { ...record };
    const getChapter = vi.fn().mockImplementation(async () => current);
    const setChapterStatus = vi.fn().mockImplementation(
      async (_projectId: string, _chapterId: string, status: "草稿" | "修改中" | "定稿" | "已发布") => {
        current = { ...current, metadata: { ...current.metadata, status } };
        return current;
      },
    );
    render(<Workbench api={fakeApi({ setChapterStatus, getChapter })} project={project}
      onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.selectOptions(screen.getByLabelText("设置章节状态 雨夜"), "定稿");
    const toast = (await screen.findAllByRole("status"))
      .find((element) => element.textContent?.includes("标记为定稿"));
    expect(toast).toBeDefined();
    await userEvent.click(within(toast!).getByRole("button", { name: "撤销" }));
    await waitFor(() => expect(setChapterStatus).toHaveBeenLastCalledWith(
      "project-1", "c-1", "草稿", expect.any(String),
    ));
  });

  it("test_收工清单_按章节状态给出下一步并可流转到修改中", async () => {
    let current = { ...record };
    const getChapter = vi.fn().mockImplementation(async () => current);
    const setChapterStatus = vi.fn().mockImplementation(
      async (_projectId: string, _chapterId: string, status: "草稿" | "修改中" | "定稿" | "已发布") => {
        current = { ...current, metadata: { ...current.metadata, status } };
        return current;
      },
    );
    render(<Workbench api={fakeApi({ setChapterStatus, getChapter })} project={project}
      onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "收工" }));
    const dialog = await screen.findByRole("dialog", { name: "今日收工" });
    expect(dialog).toHaveTextContent("当前状态：草稿");
    await userEvent.click(within(dialog).getByRole("button", { name: "标为修改中" }));
    await waitFor(() => expect(setChapterStatus).toHaveBeenCalledWith(
      "project-1", "c-1", "修改中", expect.any(String),
    ));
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
      getChapter: vi.fn().mockResolvedValue(record),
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
    await openMoreMenu();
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
  it("test_冲突章节_禁止静默切章且不自动保留磁盘版", async () => {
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

    // 冲突必须由作者在提示里显式选择处置方式；不静默保留磁盘版，也不切走。
    expect(await screen.findByText(/存在版本冲突/)).toBeInTheDocument();
    expect(resolveConflict).not.toHaveBeenCalled();
    expect(screen.getByLabelText("章节正文")).toHaveValue("我的版本");
  });

  it("test_保存失败_错误提示提供重试出口并可直接恢复", async () => {
    const saveChapter = vi.fn()
      .mockRejectedValueOnce(new ApiError("server", "INTERNAL", 500))
      .mockResolvedValue({ fileHash: "b".repeat(64), contentHash: "c".repeat(64), lastAppliedSeq: 1 });
    const api = fakeApi({
      appendEdit: vi.fn().mockResolvedValue(editAck),
      saveChapter,
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "保存失败后重试" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());
    fireEvent.blur(screen.getByLabelText("章节正文"));

    const notice = await screen.findByRole("alert");
    expect(notice).toHaveTextContent("本次写入未完成");
    expect(screen.getByLabelText("正文保存状态")).toHaveTextContent("保存失败 · 草稿尚未落盘");
    expect(screen.getByLabelText("正文保存状态")).not.toHaveTextContent("正文已落盘");
    await userEvent.click(within(notice).getByRole("button", { name: /重试/ }));

    await waitFor(() => expect(saveChapter).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(screen.getByLabelText("章节正文")).not.toHaveAttribute("readonly");
    expect(screen.getByLabelText("章节正文")).toHaveValue("保存失败后重试");
  });

  it("test_离线保存_状态栏明确提示草稿尚未落盘", async () => {
    const api = fakeApi({
      appendEdit: vi.fn().mockResolvedValue(editAck),
      saveChapter: vi.fn().mockRejectedValue(new TypeError("fetch failed")),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "离线草稿" } });
    await waitFor(() => expect(api.appendEdit).toHaveBeenCalled());
    fireEvent.blur(screen.getByLabelText("章节正文"));

    const status = await screen.findByLabelText("正文保存状态");
    await waitFor(() => expect(status).toHaveTextContent("离线 · 草稿尚未落盘"));
    expect(status).not.toHaveTextContent("正文已落盘");
    expect(screen.getByLabelText("章节正文")).toHaveValue("离线草稿");
  });

  it("test_切换作品前_通过离开守卫保存当前章节", async () => {
    const saveChapter = vi.fn().mockResolvedValue({
      fileHash: "b".repeat(64), contentHash: "c".repeat(64), lastAppliedSeq: 1,
    });
    const api = fakeApi({
      appendEdit: vi.fn().mockResolvedValue(editAck),
      saveChapter,
    });
    const beforeLeaveRef: { current: (() => Promise<boolean>) | null } = { current: null };
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory}
      beforeLeaveRef={beforeLeaveRef} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "切换前要保存" } });
    let safe = false;
    await act(async () => {
      safe = await beforeLeaveRef.current!();
    });

    expect(safe).toBe(true);
    expect(api.appendEdit).toHaveBeenCalled();
    expect(saveChapter).toHaveBeenCalledTimes(1);
  });

  it("test_切换作品前_冲突章节返回未安全并阻止切换", async () => {
    const api = fakeApi({
      appendEdit: vi.fn().mockRejectedValue(new ApiError("stale", "STALE_FILE", 409)),
      saveChapter: vi.fn(),
    });
    const beforeLeaveRef: { current: (() => Promise<boolean>) | null } = { current: null };
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory}
      beforeLeaveRef={beforeLeaveRef} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.change(screen.getByLabelText("章节正文"), { target: { value: "冲突草稿" } });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("不会悄悄覆盖任何一版"));

    let safe = true;
    await act(async () => {
      safe = await beforeLeaveRef.current!();
    });
    expect(safe).toBe(false);
    expect(api.saveChapter).not.toHaveBeenCalled();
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

    await openMoreMenu();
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

  it("test_文本页顶部工具栏_撤销重做全选复制粘贴与查找替换", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    const readText = vi.fn().mockResolvedValue("插入");
    const originalClipboard = navigator.clipboard;
    Object.defineProperty(navigator, "clipboard", {
      configurable: true, value: { writeText, readText },
    });
    try {
      const api = fakeApi({ appendEdit: vi.fn().mockResolvedValue(editAck) });
      render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
      const textarea = (await screen.findByLabelText("章节正文")) as HTMLTextAreaElement;
      await waitFor(() => expect(textarea).toHaveValue("正文"));
      const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
      for (const name of ["撤销", "重做", "复制", "粘贴", "全选", "搜索", "智能排版",
        "合规检查", "角色库", "词条库", "备忘录", "导出"]) {
        expect(within(toolbar).getByRole("button", { name })).toBeInTheDocument();
      }
      expect(within(toolbar).getByRole("button", { name: "撤销" })).toBeDisabled();
      expect(within(toolbar).getByRole("button", { name: "重做" })).toBeDisabled();

      fireEvent.change(textarea, { target: { value: "第一章正文正文" } });
      await waitFor(() => expect(textarea).toHaveValue("第一章正文正文"));
      await userEvent.click(within(toolbar).getByRole("button", { name: "撤销" }));
      await waitFor(() => expect(textarea).toHaveValue("正文"));
      await userEvent.click(within(toolbar).getByRole("button", { name: "重做" }));
      await waitFor(() => expect(textarea).toHaveValue("第一章正文正文"));

      await userEvent.click(within(toolbar).getByRole("button", { name: "全选" }));
      expect(textarea.selectionStart).toBe(0);
      expect(textarea.selectionEnd).toBe("第一章正文正文".length);
      await userEvent.click(within(toolbar).getByRole("button", { name: "复制" }));
      await waitFor(() => expect(writeText).toHaveBeenCalledWith("第一章正文正文"));

      textarea.focus();
      textarea.setSelectionRange(7, 7);
      await userEvent.click(within(toolbar).getByRole("button", { name: "粘贴" }));
      await waitFor(() => expect(textarea).toHaveValue("第一章正文正文插入"));
      expect(readText).toHaveBeenCalled();

      await userEvent.click(within(toolbar).getByRole("button", { name: "撤销" }));
      await waitFor(() => expect(textarea).toHaveValue("第一章正文正文"));

      await userEvent.click(within(toolbar).getByRole("button", { name: "搜索" }));
      const findBar = screen.getByRole("search", { name: "查找替换" });
      await userEvent.type(within(findBar).getByLabelText("查找内容"), "正文");
      expect(within(findBar).getByText("1/2")).toBeInTheDocument();
      await userEvent.click(within(findBar).getByRole("button", { name: "下一个匹配" }));
      expect(textarea.selectionStart).toBe(3);
      expect(textarea.selectionEnd).toBe(5);
      await userEvent.click(within(findBar).getByRole("button", { name: "下一个匹配" }));
      expect(textarea.selectionStart).toBe(5);
      expect(textarea.selectionEnd).toBe(7);

      await userEvent.type(within(findBar).getByLabelText("替换为"), "新章");
      await userEvent.click(within(findBar).getByRole("button", { name: "替换当前" }));
      await waitFor(() => expect(textarea).toHaveValue("第一章正文新章"));
      await userEvent.click(within(findBar).getByRole("button", { name: "全部替换" }));
      await waitFor(() => expect(textarea).toHaveValue("第一章新章新章"));
    } finally {
      Object.defineProperty(navigator, "clipboard", {
        configurable: true, value: originalClipboard,
      });
    }
  });

  it("test_文本页顶部工具栏_辅助按钮打开角色库词条库备忘排版与导出", async () => {
    const api = fakeApi({
      appendEdit: vi.fn().mockResolvedValue(editAck),
      checkCompliance: vi.fn().mockResolvedValue({
        issueCount: 0, highCount: 0, mediumCount: 0, lowCount: 0, issues: [],
      }),
      previewFormat: vi.fn().mockResolvedValue({
        text: "　　正文", totalParagraphs: 1, changedParagraphs: 1,
      }),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    const toolbar = screen.getByRole("toolbar", { name: "写作辅助工具栏" });
    const closeDialog = async (dialog: HTMLElement) => {
      const close = dialog.querySelector("button.is-close");
      expect(close).not.toBeNull();
      await userEvent.click(close as HTMLElement);
    };

    await userEvent.click(within(toolbar).getByRole("button", { name: "角色库" }));
    const characters = await screen.findByRole("dialog", { name: "角色库" });
    await closeDialog(characters);

    await userEvent.click(within(toolbar).getByRole("button", { name: "词条库" }));
    const glossary = await screen.findByRole("dialog", { name: "词条库" });
    await closeDialog(glossary);

    await userEvent.click(within(toolbar).getByRole("button", { name: "备忘录" }));
    const memo = await screen.findByRole("dialog", { name: "备忘录" });
    await closeDialog(memo);

    await userEvent.click(within(toolbar).getByRole("button", { name: "智能排版" }));
    const formatDialog = await screen.findByRole("dialog", { name: "合规与排版" });
    expect(within(formatDialog).getByRole("tab", { name: "一键排版" })).toHaveAttribute("aria-selected", "true");
    expect(await within(formatDialog).findByLabelText("排版预览")).toHaveTextContent("正文");
    await closeDialog(formatDialog);

    await userEvent.click(within(toolbar).getByRole("button", { name: "合规检查" }));
    const checkDialog = await screen.findByRole("dialog", { name: "合规与排版" });
    expect(within(checkDialog).getByRole("tab", { name: "合规检查" })).toHaveAttribute("aria-selected", "true");
    await closeDialog(checkDialog);

    await userEvent.click(within(toolbar).getByRole("button", { name: "导出" }));
    const exportDialog = await screen.findByRole("dialog", { name: "导出作品" });
    await closeDialog(exportDialog);
  });

  it("test_专注写作_按钮进入隐藏外围并应用排版设置_退出恢复", async () => {
    const api = fakeApi();
    const { container } = render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "专注写作" }));
    expect(container.querySelector(".workbench-shell")).toHaveClass("is-focus-mode");
    const hud = screen.getByRole("region", { name: "专注写作设置" });
    expect(hud).toBeInTheDocument();
    const textarea = screen.getByLabelText("章节正文");
    expect(textarea).toHaveStyle({ fontSize: "18px" });

    await userEvent.click(screen.getByRole("button", { name: "增大字号" }));
    expect(textarea).toHaveStyle({ fontSize: "19px" });
    await userEvent.click(screen.getByRole("button", { name: "羊皮" }));
    expect(textarea).toHaveStyle({ background: "transparent", color: "#3d3326" });

    await userEvent.click(within(hud).getByRole("button", { name: "退出专注" }));
    expect(container.querySelector(".workbench-shell")).not.toHaveClass("is-focus-mode");
    expect(screen.queryByRole("region", { name: "专注写作设置" })).not.toBeInTheDocument();
  });

  it("test_隐藏写作台_全局快捷键不再触发命令或切章", async () => {
    const second = { ...record, id: "c-2", title: "第二章", relativePath: "05-正文/卷一/第二章.md",
      metadata: { ...record.metadata, id: "c-2", title: "第二章", order: 2 } };
    const api = fakeApi({
      listChapters: vi.fn().mockResolvedValue([record.metadata, second.metadata]),
    });
    const { container } = render(
      <Workbench api={api} project={project} onSelectDirectory={selectDirectory} active={false} />,
    );
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    fireEvent.keyDown(window, { key: "F", ctrlKey: true, shiftKey: true });
    fireEvent.keyDown(window, { key: "ArrowDown", altKey: true });

    expect(screen.queryByRole("dialog", { name: "命令面板" })).not.toBeInTheDocument();
    expect(container.querySelector(".workbench-shell")).not.toHaveClass("is-focus-mode");
    expect(api.getChapter).not.toHaveBeenCalledWith("project-1", "c-2");
  });

  it("test_全局快捷键_CtrlK命令面板执行专注_CtrlShiftF切换_Alt切章", async () => {
    const second = { ...record, id: "c-2", title: "第二章", relativePath: "05-正文/卷一/第二章.md",
      metadata: { ...record.metadata, id: "c-2", title: "第二章", order: 2 } };
    const api = fakeApi({
      listChapters: vi.fn().mockResolvedValue([record.metadata, second.metadata]),
      getChapter: vi.fn().mockImplementation((_pid: string, chapterId: string) =>
        Promise.resolve(chapterId === "c-2" ? second : record)),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const palette = await screen.findByRole("dialog", { name: "命令面板" });
    await userEvent.type(within(palette).getByLabelText("搜索命令"), "专注");
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(screen.getByRole("region", { name: "专注写作设置" })).toBeInTheDocument());

    fireEvent.keyDown(window, { key: "F", ctrlKey: true, shiftKey: true });
    await waitFor(() => expect(screen.queryByRole("region", { name: "专注写作设置" })).not.toBeInTheDocument());

    fireEvent.keyDown(window, { key: "ArrowDown", altKey: true });
    await waitFor(() => expect(api.getChapter).toHaveBeenCalledWith("project-1", "c-2"));
    expect(await screen.findByRole("heading", { name: "第二章" })).toBeInTheDocument();
  });
});
