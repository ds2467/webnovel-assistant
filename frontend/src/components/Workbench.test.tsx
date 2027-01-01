import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterRecord, ChapterStatus, Project } from "../types";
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

/** Open the "项目" dropdown (C 组：项目与文件) next to the AI action pills. */
async function openMoreMenu(): Promise<HTMLElement> {
  await userEvent.click(screen.getByRole("button", { name: "项目" }));
  return screen.getByRole("region", { name: "项目菜单" });
}

/** Open the project menu and switch to its 候选与快照 sub-view. */
async function openVersions(tab: "candidates" | "snapshots" = "snapshots"): Promise<HTMLElement> {
  const menu = await openMoreMenu();
  await userEvent.click(within(menu).getByRole("button", { name: /候选与快照/ }));
  if (tab === "snapshots") {
    await userEvent.click(within(menu).getByRole("tab", { name: "版本快照" }));
  }
  return menu;
}

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    listChapters: vi.fn().mockResolvedValue([record.metadata]),
    getOutline: vi.fn().mockResolvedValue({
      volumes: [{ title: "卷一 · 出鞘", summary: "少年携剑出山。",
        chapters: [{ title: "第一章 雪落青冥", summary: "初遇与埋伏。" }] }],
    }),
    listCards: vi.fn().mockResolvedValue([]),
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
  // P1-4：资料模式偏好写入 localStorage，测试间必须清空，避免章节列表被隐藏。
  beforeEach(() => localStorage.clear());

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
    expect(within(bar).getByRole("tab", { name: "检索" })).toHaveAttribute("aria-selected", "true");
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
    // 编辑器正文是标题之后的异步加载（getChapter → 恢复候选 → setState），
    // 必须等待值本身，否则断言与加载竞速，结果依赖文件内执行顺序。
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("待恢复正文"));
    // P1-3 待确认任务条也有「待恢复」chip；此处断言的是章节列表的恢复徽标。
    expect(screen.getByText("待恢复", { selector: ".chapter-recovery" })).toBeInTheDocument();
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

    await openVersions("snapshots");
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
    await openVersions("snapshots");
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
    await openVersions("snapshots");

    expect(screen.getByRole("button", { name: "回滚" })).toBeDisabled();
    expect(rollbackSnapshot).not.toHaveBeenCalled();
  });

  it("test_回滚快照_版本冲突时保留正文并提示", async () => {
    const rollbackSnapshot = vi.fn().mockRejectedValue(new ApiError("stale", "STALE_FILE", 409));
    const api = fakeApi({ rollbackSnapshot, listSnapshots: vi.fn().mockResolvedValue([firstSnapshot]) });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await openVersions("snapshots");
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

  it("test_放开范围_检索在右栏且设定大纲与项目文件入口均可见", async () => {
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await waitFor(() => expect(screen.getByLabelText("检索关键词")).toBeInTheDocument());
    expect(screen.getByLabelText("章节正文")).toBeVisible();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /作品设定/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /大纲与章卡/ })).toBeInTheDocument();
    // 编辑页的「大纲与章卡」查阅入口放在中间顶部动作条，「检索」与「续写」之间。
    const topActionBar = document.querySelector(".editor-actionbar") as HTMLElement;
    expect(Array.from(topActionBar.querySelectorAll(".editor-actionbar-tabs > button"))
      .map((button) => button.textContent).slice(0, 3)).toEqual(["检索", "大纲与章卡", "续写"]);
    await userEvent.click(within(topActionBar).getByRole("button", { name: "大纲与章卡" }));
    const outlineDialog = await screen.findByRole("dialog", { name: "大纲与章卡" });
    expect(outlineDialog).toBeInTheDocument();
    await userEvent.click(within(outlineDialog).getByRole("button", { name: "关闭" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "大纲与章卡" })).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /查设定/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "章卡" })).not.toBeInTheDocument();
    await waitFor(() => expect(api.listSnapshots).toHaveBeenCalledWith("project-1", "c-1"));

    // C 组「项目与文件」菜单：候选与快照、恢复接管、冲突与留档、导出、备份、云端同步。
    const menu = await openMoreMenu();
    expect(within(menu).queryByRole("button", { name: /数据与回看/ })).not.toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: /候选与快照/ })).toBeEnabled();
    expect(within(menu).getByRole("button", { name: /恢复接管/ })).toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: /备份与恢复/ })).toBeEnabled();
    expect(within(menu).getByRole("button", { name: /导出作品/ })).toBeInTheDocument();
    expect(within(menu).getByRole("button", { name: /冲突与留档/ })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");

    // B 组「复盘与质检」与视图入口统一收进顶栏「⋯」视图与工具菜单。
    const viewTrigger = screen.getByRole("button", { name: "视图与工具" });
    expect(viewTrigger).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(viewTrigger);
    const viewMenu = screen.getByRole("menu", { name: "视图与工具菜单" });
    for (const name of ["摘要", "伏笔", "记忆", "一致性", "对比", "审稿", "章节体检", "风格档案"]) {
      expect(within(viewMenu).getByRole("menuitem", { name })).toBeInTheDocument();
    }
    for (const name of ["写作统计", "合规检查", "智能排版", "导出作品", "专注写作", "外观与设置"]) {
      expect(within(viewMenu).getByRole("menuitem", { name })).toBeInTheDocument();
    }
    await userEvent.click(within(viewMenu).getByRole("menuitem", { name: "一致性" }));
    expect(await screen.findByRole("dialog", { name: "复盘与质检" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "一致性" })).toHaveAttribute("aria-selected", "true");
  });

  it("test_作品页左侧栏_只保留紧凑策划条与章节且项目文件收进项目菜单", async () => {
    const onExit = vi.fn();
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory}
      onExitLibrary={onExit} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"), { timeout: 4000 });

    const left = document.querySelector(".workbench-left") as HTMLElement;
    const grid = document.querySelector(".workbench-grid") as HTMLElement;
    expect(left).not.toBeNull();
    // 左栏顶部只保留紧凑策划条（备忘录 / 作品设定 / 世界涌现）：图标 + 名称，说明收进 title。
    const tools = within(left).getByRole("region", { name: "作品功能模块" });
    expect(within(tools).getAllByRole("button").map((button) => button.textContent)).toEqual([
      "备忘录",
      "作品设定",
      "世界涌现",
    ]);
    // 大纲与章卡不再占左栏磁贴，改在中间顶部动作条里。
    expect(within(tools).queryByRole("button", { name: /大纲与章卡/ })).not.toBeInTheDocument();
    expect(within(tools).getByRole("button", { name: "作品设定" }))
      .toHaveAttribute("title", expect.stringContaining("角色库"));
    expect(within(tools).getByRole("button", { name: "备忘录" }))
      .toHaveAttribute("title", expect.stringContaining("写作提醒与伏笔"));
    for (const name of [/数据与回看/, /候选/, /版本快照/, /恢复接管/, /冲突与留档/, /导出作品/, /备份与恢复/]) {
      expect(within(left).queryByRole("button", { name })).not.toBeInTheDocument();
    }
    const chapterNav = within(left).getByRole("navigation", { name: "章节列表" });
    // 章节列表排在策划条下方。
    expect(tools.compareDocumentPosition(chapterNav) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // C 组低频工具集中在编辑区顶部 AI 动作条旁的「项目」菜单里。
    const actionBar = document.querySelector(".editor-actionbar") as HTMLElement;
    const trigger = within(actionBar).getByRole("button", { name: "项目" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("region", { name: "项目菜单" })).not.toBeInTheDocument();
    await userEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const menu = within(actionBar).getByRole("region", { name: "项目菜单" });
    for (const name of [/候选与快照/, /恢复接管/, /冲突与留档/, /导出作品/, /备份与恢复/]) {
      expect(within(menu).getByRole("button", { name })).toBeInTheDocument();
    }
    expect(screen.queryByRole("button", { name: "更多功能" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /数据与回看/ })).not.toBeInTheDocument();
    // 候选与版本快照在菜单内分栏直接管理，收起后回到菜单而不占左侧栏。
    await userEvent.click(within(menu).getByRole("button", { name: /候选与快照/ }));
    expect(within(menu).getByRole("tablist", { name: "候选与快照" })).toBeInTheDocument();
    expect(within(menu).getByRole("region", { name: "候选区" })).toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("button", { name: "收起候选" }));
    expect(within(menu).queryByRole("region", { name: "候选区" })).not.toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("button", { name: /候选与快照/ }));
    await userEvent.click(within(menu).getByRole("tab", { name: "版本快照" }));
    expect(within(menu).getByPlaceholderText(/快照说明/)).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("region", { name: "项目菜单" })).not.toBeInTheDocument();

    // 左栏整栏收起为图标窄条：只保留章节列表与策划入口。
    await userEvent.click(within(left).getByRole("button", { name: "收起侧边栏" }));
    expect(left).toHaveClass("is-collapsed");
    expect(grid).toHaveClass("left-collapsed");
    const rail = within(left).getByRole("navigation", { name: "作品页侧边栏" });
    for (const name of ["章节列表", "备忘录", "作品设定", "世界涌现"]) {
      expect(within(rail).getByRole("button", { name })).toBeInTheDocument();
    }
    expect(within(rail).queryByRole("button", { name: "大纲与章卡" })).not.toBeInTheDocument();
    for (const name of ["数据与回看", "候选", "版本快照", "恢复接管", "冲突与留档", "导出作品", "备份与恢复"]) {
      expect(within(rail).queryByRole("button", { name })).not.toBeInTheDocument();
    }
    expect(within(rail).getByRole("button", { name: "展开侧边栏" })).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(within(rail).getByRole("button", { name: "章节列表" }));
    expect(left).not.toHaveClass("is-collapsed");
    expect(within(left).getByRole("navigation", { name: "章节列表" })).toBeInTheDocument();

    // 顶栏不再单放「返回作品库」按钮：它收进左侧项目切换器菜单。
    expect(screen.queryByRole("button", { name: "返回作品库" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "切换作品：雾都余烬" }));
    const switcher = screen.getByRole("menu", { name: "项目切换" });
    await userEvent.click(within(switcher).getByRole("menuitem", { name: "返回作品库" }));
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
    // P1-4：默认停靠左栏资料槽，不弹窗遮挡正文；章节列表隐藏、网格加宽。
    const dock = await screen.findByRole("region", { name: "角色库" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect((await within(dock).findAllByText("沈砚")).length).toBeGreaterThan(0);
    expect(within(dock).queryByText("雾都")).not.toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "章节列表" })).not.toBeInTheDocument();
    expect(document.querySelector(".workbench-grid")).toHaveClass("left-planning");
    expect(within(tools).getByRole("button", { name: /作品设定/ })).toHaveAttribute("aria-pressed", "true");

    // 放大为弹窗：同一实例切回 ModalWindow 承载长编辑，关闭后回到停靠。
    await userEvent.click(within(dock).getByRole("button", { name: "放大为弹窗：角色库" }));
    const dialog = await screen.findByRole("dialog", { name: "角色库" });
    expect((await within(dialog).findAllByText("沈砚")).length).toBeGreaterThan(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "关闭" }));
    expect(screen.queryByRole("dialog", { name: "角色库" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "角色库" })).toBeInTheDocument();

    // 关闭停靠，回到章节模式。
    await userEvent.click(within(screen.getByRole("region", { name: "角色库" }))
      .getByRole("button", { name: "关闭角色库" }));
    expect(screen.getByRole("navigation", { name: "章节列表" })).toBeInTheDocument();
    expect(document.querySelector(".workbench-grid")).not.toHaveClass("left-planning");

    // 再次进入：词条库直接停靠。
    await userEvent.click(within(tools).getByRole("button", { name: /作品设定/ }));
    await userEvent.click(within(screen.getByRole("menu", { name: "作品设定下拉菜单" }))
      .getByRole("menuitem", { name: /词条库/ }));
    const glossary = await screen.findByRole("region", { name: "词条库" });
    expect(await within(glossary).findByText("雾都")).toBeInTheDocument();
    expect(within(glossary).queryByText("沈砚")).not.toBeInTheDocument();
  });

  it("test_备忘录_可编辑保存并即时显示在入口上", async () => {
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"), { timeout: 4000 });
    const tools = screen.getByRole("region", { name: "作品功能模块" });
    await userEvent.click(within(tools).getByRole("button", { name: /备忘录/ }));
    // P1-4：备忘录默认停靠左栏资料槽。
    const dock = await screen.findByRole("region", { name: "备忘录" });
    const textarea = within(dock).getByLabelText("备忘录内容");
    await userEvent.type(textarea, "本章别让女二暴露身份");
    await userEvent.click(within(dock).getByRole("button", { name: "保存备忘录" }));
    await waitFor(() => expect(api.updateMemoItem).toHaveBeenCalledWith(
      "project-1", "memo-default",
      { title: "默认备忘录", content: "本章别让女二暴露身份", sourceHash: null },
    ));
    expect(await within(dock).findByText(/已保存/)).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "章节列表" })).not.toBeInTheDocument();
    await userEvent.click(within(dock).getByRole("button", { name: "关闭备忘录" }));
    expect(screen.getByRole("navigation", { name: "章节列表" })).toBeInTheDocument();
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
    await userEvent.click(screen.getByRole("button", { name: /候选与快照/ }));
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

    // P1-4：策划入口默认停靠左栏资料槽（同一实例切换对象），不遮挡正文。
    await userEvent.click(within(toolbar).getByRole("button", { name: "角色库" }));
    const characters = await screen.findByRole("region", { name: "角色库" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.click(within(characters).getByRole("button", { name: /关闭角色库/ }));

    await userEvent.click(within(toolbar).getByRole("button", { name: "词条库" }));
    const glossary = await screen.findByRole("region", { name: "词条库" });
    await userEvent.click(within(glossary).getByRole("button", { name: /关闭词条库/ }));

    await userEvent.click(within(toolbar).getByRole("button", { name: "备忘录" }));
    const memo = await screen.findByRole("region", { name: "备忘录" });
    await userEvent.click(within(memo).getByRole("button", { name: /关闭备忘录/ }));
    expect(screen.getByRole("navigation", { name: "章节列表" })).toBeInTheDocument();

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

  it("test_章节状态显性化_标题旁选择器可改状态并说明AI纳入范围", async () => {
    const setStatus = vi.fn().mockImplementation(
      (_projectId: string, _chapterId: string, status: ChapterStatus, _fileHash: string) =>
        Promise.resolve({ ...record, metadata: { ...record.metadata, status } }),
    );
    render(<Workbench api={fakeApi({ setChapterStatus: setStatus })} project={project}
      onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    // P1-6：章节标题旁直接放状态选择器，默认「草稿」，可改为「定稿」。
    const select = screen.getByRole("combobox", { name: "章节状态" });
    expect(select).toHaveValue("草稿");
    await userEvent.selectOptions(select, "定稿");
    await waitFor(() => expect(setStatus).toHaveBeenCalledWith("project-1", "c-1", "定稿", record.fileHash));

    // AI 纳入范围一行说明：诚实告知当前四种状态全部纳入（后端暂不过滤）。
    const note = screen.getByText(/AI 上下文 · 检索 · 摘要 · 记忆 · 一致性 · 续写/);
    expect(note).toHaveAttribute("title", expect.stringContaining("四种章节状态都会进入"));
  });

  it("test_底部状态栏显示章节状态徽标_列表与状态点提示纳入范围", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    const chip = document.querySelector(".statusbar-status") as HTMLElement;
    expect(chip).toHaveAttribute("data-status", "草稿");
    expect(chip).toHaveTextContent("草稿");
    expect(chip).toHaveAttribute("title", expect.stringContaining("AI"));

    // 左栏状态点的悬停说明带 AI 纳入范围提示。
    const row = screen.getByRole("button", { name: /01 雨夜/ });
    expect(row).toHaveAttribute("title", expect.stringContaining("AI 上下文"));
  });

  it("test_今日页_空书库默认打开且顶栏按钮可切换", async () => {
    const api = fakeApi({ listChapters: vi.fn().mockResolvedValue([]) });
    const { container } = render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    // 空书库：今日页自动打开，承接空态。
    expect(await screen.findByRole("region", { name: "今日" })).toBeInTheDocument();
    expect(screen.queryByLabelText("章节正文")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "先去新建章节" })).toBeDisabled();

    // 顶栏「今日」按钮可来回切换。
    const todayButton = screen.getByRole("button", { name: "今日" });
    expect(todayButton).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(todayButton);
    expect(screen.queryByRole("region", { name: "今日" })).not.toBeInTheDocument();
    expect(container.querySelector(".workbench-shell")).not.toBeNull();
  });

  it("test_今日页_有章节时顶栏可进入并从继续写作卡跳章", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getByRole("button", { name: "今日" }));
    const today = await screen.findByRole("region", { name: "今日" });
    expect(screen.queryByLabelText("章节正文")).not.toBeInTheDocument();

    // 继续写作卡默认指向当前章节，点击跳回该章正文。
    await userEvent.click(within(today).getByText(/雨夜/).closest("button") as HTMLElement);
    const textarea = await screen.findByLabelText("章节正文");
    expect(textarea).toHaveValue("正文");
    expect(screen.queryByRole("region", { name: "今日" })).not.toBeInTheDocument();
  });

  it("test_收工完成后_落到今日页显示收工总结", async () => {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    await userEvent.click(screen.getAllByRole("button", { name: "收工" })[0]);
    const dialog = await screen.findByRole("dialog", { name: "今日收工" });
    await userEvent.click(within(dialog).getAllByRole("button", { name: "收工" }).at(-1) as HTMLElement);

    const today = await screen.findByRole("region", { name: "今日" });
    expect(screen.getByText("收工总结")).toBeInTheDocument();
    expect(within(today).getByText(/今天到这里，辛苦了/)).toBeInTheDocument();
    // Ctrl J 可从今日页回到正文。
    fireEvent.keyDown(window, { key: "J", ctrlKey: true });
    expect(await screen.findByLabelText("章节正文")).toBeInTheDocument();
  });

  it("test_章节标签栏_切章自动成标签_今日标签互切_拆分展开参考槽", async () => {
    // 侧栏只有一个章节可用；直接用今日页与拆分验证容器联动。
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));

    // 当前章节自动出现在标签栏。
    const bar = await screen.findByRole("tablist", { name: "章节标签" });
    expect(within(bar).getByRole("tab", { name: /雨夜/ })).toHaveAttribute("aria-selected", "true");

    // 拆分：右侧参考槽默认显示大纲，编辑器仍在主区。
    await userEvent.click(within(bar).getByRole("button", { name: /拆分/ }));
    const pane = await screen.findByRole("complementary", { name: "参考槽" });
    expect(await within(pane).findByText("卷一 · 出鞘")).toBeInTheDocument();
    expect(screen.getByLabelText("章节正文")).toBeVisible();
    expect(document.querySelector(".editor-column")).toHaveClass("is-split");

    // 参考槽切换到另一章时排除当前章节；关掉拆分回到单栏。
    await userEvent.selectOptions(within(pane).getByRole("combobox", { name: "参考内容" }), "chapter");
    expect(within(pane).getByRole("combobox", { name: "参考章节" })).toBeInTheDocument();
    await userEvent.click(within(pane).getByRole("button", { name: "关闭参考槽" }));
    expect(screen.queryByRole("complementary", { name: "参考槽" })).not.toBeInTheDocument();

    // 今日标签互切：进入今日页后章节标签让位，回到正文后恢复。
    await userEvent.click(within(bar).getByRole("tab", { name: "今日" }));
    expect(await screen.findByRole("region", { name: "今日" })).toBeInTheDocument();
    expect(within(bar).getByRole("tab", { name: "今日" })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(within(bar).getByRole("tab", { name: /雨夜/ }));
    expect(await screen.findByLabelText("章节正文")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "今日" })).not.toBeInTheDocument();

    // 关闭唯一标签：标签栏整体收起，编辑器保留当前章节。
    await userEvent.click(within(bar).getByRole("button", { name: "关闭标签 雨夜" }));
    expect(screen.queryByRole("tablist", { name: "章节标签" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("章节正文")).toHaveValue("正文");
  });
});

describe("Workbench P2-4 行内标注与引用给助手", () => {
  const modelConfig = {
    provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
    keyConfigured: true, keyLabel: "已配置（末尾 3456）",
    stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
  };
  const noteDocument = (notes: unknown[]) => ({ schemaVersion: 1, notes, updatedAt: null });
  const note = (overrides: Record<string, unknown> = {}) => ({
    id: "n-1", chapterId: "c-1", author: "编辑", quote: "正文", body: "开头可以更有画面感。",
    status: "open", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
    ...overrides,
  });

  async function selectBody(start: number, end: number): Promise<HTMLTextAreaElement> {
    const textarea = await screen.findByLabelText("章节正文") as HTMLTextAreaElement;
    await waitFor(() => expect(textarea).toHaveValue("正文"));
    textarea.setSelectionRange(start, end);
    fireEvent.mouseUp(textarea);
    return textarea;
  }

  it("test_选区引用给助手_引用块进入续写工作面并在生成时附带来源", async () => {
    const generateContinue = vi.fn().mockResolvedValue({
      candidateId: "cand-continue", chapterId: "c-1", text: "门吱呀一声开了。", filteredHits: [],
      latencyMs: 10, model: "deepseek-chat", totalTokens: 12, estimatedCostCny: 0.0001,
      contextPreview: { blocks: [], totalChars: 0, estimatedPromptTokens: 0, containsManuscript: false, styleSourceHash: "" },
      note: "",
    });
    const api = fakeApi({ getModelConfig: vi.fn().mockResolvedValue(modelConfig), generateContinue });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await selectBody(0, 2);

    const bar = screen.getByRole("toolbar", { name: "选区改写" });
    expect(within(bar).getByText("已选中 2 字")).toBeInTheDocument();
    await userEvent.click(within(bar).getByRole("button", { name: "引用给助手" }));

    // 只传给目标工作面，不重复出现在其余页签里
    const blocks = screen.getAllByRole("note", { name: "引用给助手的选段" });
    expect(blocks).toHaveLength(1);
    expect(blocks[0]).toHaveTextContent("引用 · 第 1 章 雨夜 · 第 1 段");
    expect(blocks[0]).toHaveTextContent("正文");
    expect(blocks[0]).toHaveTextContent("生成时会随本次要求一起发送，仍需勾选下方确认项。");

    // 引用不绕过同意门禁
    const generate = screen.getByRole("button", { name: "生成续写候选" });
    expect(generate).toBeDisabled();
    await userEvent.click(screen.getByLabelText("确认发送续写上下文"));
    await userEvent.click(generate);
    await waitFor(() => expect(generateContinue).toHaveBeenCalledWith("project-1", expect.objectContaining({
      chapterId: "c-1",
      instruction: "【引用 第 1 章 雨夜 · 第 1 段】正文",
      consentSendContext: true,
    }), expect.objectContaining({ onDelta: expect.any(Function), signal: expect.anything() })));

    // 移除引用后引用块消失
    await userEvent.click(screen.getByRole("button", { name: "移除引用" }));
    expect(screen.queryByRole("note", { name: "引用给助手的选段" })).not.toBeInTheDocument();
  });

  it("test_添加批注_保存后进入本章批注列表并可筛选与两步删除", async () => {
    const created = note({ id: "n-1" });
    const createReviewNote = vi.fn().mockResolvedValue(noteDocument([created]));
    const updateReviewNote = vi.fn().mockResolvedValue(noteDocument([{ ...created, status: "resolved" }]));
    const deleteReviewNote = vi.fn().mockResolvedValue(noteDocument([]));
    const api = fakeApi({
      listReviewNotes: vi.fn().mockResolvedValue(noteDocument([])),
      createReviewNote, updateReviewNote, deleteReviewNote,
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await selectBody(0, 2);
    expect(screen.getByRole("button", { name: /本章批注/ })).toHaveTextContent("本章批注 0");

    await userEvent.click(screen.getByRole("button", { name: "添加批注" }));
    const form = screen.getByRole("form", { name: "添加批注" });
    expect(within(form).getByText(/“正文”/)).toBeInTheDocument();
    expect(within(form).getByText("第 1 段")).toBeInTheDocument();
    const save = within(form).getByRole("button", { name: "保存批注" });
    expect(save).toBeDisabled();
    await userEvent.type(within(form).getByLabelText("批注内容"), "开头可以更有画面感。");
    await userEvent.type(within(form).getByLabelText("批注审稿人"), "编辑");
    await userEvent.click(save);

    await waitFor(() => expect(createReviewNote).toHaveBeenCalledWith("project-1", {
      chapterId: "c-1", author: "编辑", quote: "正文", body: "开头可以更有画面感。",
    }));
    expect(await screen.findByText("批注已保存（本章 1 条待处理）。")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /本章批注/ })).toHaveTextContent("本章批注 1");

    const panel = screen.getByRole("region", { name: "本章批注列表" });
    expect(within(panel).getByText("开头可以更有画面感。")).toBeInTheDocument();
    expect(within(panel).getByText("1 待处理 / 共 1 条")).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "标记已解决" }));
    await waitFor(() => expect(updateReviewNote).toHaveBeenCalledWith("project-1", "n-1", { status: "resolved" }));
    expect(within(panel).getByText("0 待处理 / 共 1 条")).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "待处理" }));
    expect(within(panel).getByText("当前筛选下没有批注。")).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "已解决" }));
    expect(within(panel).getByText("开头可以更有画面感。")).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "删除" }));
    await userEvent.click(within(panel).getByRole("button", { name: "确认删除" }));
    await waitFor(() => expect(deleteReviewNote).toHaveBeenCalledWith("project-1", "n-1"));
    expect(within(panel).getByText(/本章还没有批注/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /本章批注/ })).toHaveTextContent("本章批注 0");
  });

  it("test_本章批注_只列当前章_定位到正文或提示摘录已改动", async () => {
    const notes = [
      note({ id: "n-1", quote: "正文", body: "开头可以更有画面感。" }),
      note({ id: "n-2", quote: "已被改掉的句子", body: "这条摘录已不在正文里。" }),
      note({ id: "n-3", chapterId: "c-2", quote: "别章", body: "不该出现在本章列表。" }),
    ];
    const api = fakeApi({ listReviewNotes: vi.fn().mockResolvedValue(noteDocument(notes)) });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    const textarea = await screen.findByLabelText("章节正文") as HTMLTextAreaElement;
    await waitFor(() => expect(textarea).toHaveValue("正文"));
    await waitFor(() => expect(screen.getByRole("button", { name: /本章批注/ })).toHaveTextContent("本章批注 2"));

    await userEvent.click(screen.getByRole("button", { name: /本章批注/ }));
    const panel = screen.getByRole("region", { name: "本章批注列表" });
    expect(within(panel).getByText("开头可以更有画面感。")).toBeInTheDocument();
    expect(within(panel).getByText("这条摘录已不在正文里。")).toBeInTheDocument();
    expect(within(panel).queryByText("不该出现在本章列表。")).not.toBeInTheDocument();

    // 第一条能定位：选中对应摘录
    await userEvent.click(within(panel).getAllByRole("button", { name: "定位" })[0]);
    expect(textarea.selectionStart).toBe(0);
    expect(textarea.selectionEnd).toBe(2);

    // 第二条摘录已被改动：给出提示，不改正文
    await userEvent.click(within(panel).getAllByRole("button", { name: "定位" })[1]);
    expect(await screen.findByText("原文已改动，未能在本章正文中定位这条批注的摘录。")).toBeInTheDocument();
    expect(textarea).toHaveValue("正文");
  });
});

describe("Workbench P2-1 资料对象树与统一检索", () => {
  async function enterLibraryMode(): Promise<HTMLElement> {
    render(<Workbench api={fakeApi()} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    const modes = screen.getByRole("group", { name: "左栏模式" });
    // 左栏模式偏好按账号记忆，前面的用例可能停留在「资料」模式。
    if (within(modes).getByRole("button", { name: "章节" }).getAttribute("aria-pressed") === "true") {
      await userEvent.click(within(modes).getByRole("button", { name: "资料" }));
    }
    return await screen.findByRole("region", { name: "资料对象树" });
  }

  it("test_左栏模式切换_资料模式显示对象树与计数", async () => {
    const tree = await enterLibraryMode();
    expect(screen.queryByRole("navigation", { name: "章节列表" })).not.toBeInTheDocument();
    expect(document.querySelector(".workbench-grid")).toHaveClass("left-planning");

    const settings = await within(tree).findByRole("region", { name: "设定" });
    expect(within(settings).getByText("雾都")).toBeInTheDocument();
    expect(within(settings).getByText("世界观")).toBeInTheDocument();
    expect(within(settings).queryByText("沈砚")).not.toBeInTheDocument();
    const characters = within(tree).getByRole("region", { name: "角色" });
    expect(within(characters).getByText("沈砚")).toBeInTheDocument();
    expect(within(characters).getByText("1")).toBeInTheDocument();
    const outline = within(tree).getByRole("region", { name: "大纲" });
    expect(within(outline).getByText("卷一 · 出鞘")).toBeInTheDocument();
    expect(within(outline).getByText("1 章")).toBeInTheDocument();
    expect(within(tree).getByRole("region", { name: "备忘录" })).toHaveTextContent("默认备忘录");
    for (const label of ["记录", "资料", "资产"]) {
      expect(within(tree).getByRole("region", { name: label })).toBeInTheDocument();
    }

    // 切回章节模式：资料树隐藏，章节列表恢复
    const modes = screen.getByRole("group", { name: "左栏模式" });
    await userEvent.click(within(modes).getByRole("button", { name: "章节" }));
    expect(screen.getByRole("navigation", { name: "章节列表" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "资料对象树" })).not.toBeInTheDocument();
    expect(document.querySelector(".workbench-grid")).not.toHaveClass("left-planning");
  });

  it("test_资料树_条目跳转到对应对象并可返回资料树", async () => {
    const tree = await enterLibraryMode();
    const settings = await within(tree).findByRole("region", { name: "设定" });
    await userEvent.click(within(settings).getByRole("button", { name: /雾都/ }));

    // 设定条目打开「世界观」停靠面板，并可从面板返回资料树
    // 面板外壳与面板内「世界观」分组同名，这里取可见的停靠面板外壳本身
    const worldview = await waitFor(() => {
      const dock = document.querySelector<HTMLElement>(".planning-dock[aria-label='世界观']:not(.is-hidden)");
      expect(dock).not.toBeNull();
      return dock as HTMLElement;
    });
    expect(await within(worldview).findAllByText("雾都")).not.toHaveLength(0);
    expect(screen.queryByRole("region", { name: "资料对象树" })).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "作品功能模块" }))
      .getByRole("button", { name: /作品设定/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(worldview).getByRole("button", { name: "返回资料树" }));

    const backToTree = await screen.findByRole("region", { name: "资料对象树" });
    await userEvent.click(within(within(backToTree).getByRole("region", { name: "大纲" }))
      .getByRole("button", { name: /卷一 · 出鞘/ }));
    const outlineDialog = await screen.findByRole("dialog", { name: "大纲与章卡" });
    expect(await within(outlineDialog).findByDisplayValue("卷一 · 出鞘")).toBeInTheDocument();

    // 关闭查阅弹窗后留在资料对象树，不改动左栏停靠面板。
    await userEvent.click(within(outlineDialog).getByRole("button", { name: "关闭" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "大纲与章卡" })).not.toBeInTheDocument());
    expect(screen.getByRole("region", { name: "资料对象树" })).toBeInTheDocument();
  });

  it("test_资料树_快捷新建打开对应面板", async () => {
    const tree = await enterLibraryMode();
    const characters = await within(tree).findByRole("region", { name: "角色" });
    await userEvent.click(within(characters).getByRole("button", { name: "新建角色" }));
    const dock = await screen.findByRole("region", { name: "角色库" });
    expect(await within(dock).findAllByText("沈砚")).not.toHaveLength(0);
    await userEvent.click(within(dock).getByRole("button", { name: "返回资料树" }));
    expect(await screen.findByRole("region", { name: "资料对象树" })).toBeInTheDocument();
  });

  it("test_资料树_统一检索标明来源类型并可跳转", async () => {
    const search = vi.fn().mockResolvedValue([{
      kind: "setting", resourceId: "s-2", title: "雾都", volume: "", snippet: "终年多雾",
      score: 2, contentHash: "h",
    }]);
    const api = fakeApi({
      search,
      getMemos: vi.fn().mockResolvedValue({
        items: [{ id: "m1", title: "灵感", content: "雾都的写法参考：先写冷再写静。", updatedAt: "" }],
        sourceHash: "memo",
      }),
    });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await waitFor(() => expect(screen.getByLabelText("章节正文")).toHaveValue("正文"));
    await userEvent.click(within(screen.getByRole("group", { name: "左栏模式" })).getByRole("button", { name: "资料" }));
    const tree = await screen.findByRole("region", { name: "资料对象树" });
    await within(tree).findByRole("region", { name: "设定" });

    const searchForm = within(tree).getByRole("search", { name: "统一检索" });
    await userEvent.type(within(searchForm).getByLabelText("统一检索关键词"), "雾都");
    await userEvent.click(within(searchForm).getByRole("button", { name: "检索" }));
    await waitFor(() => expect(search).toHaveBeenCalledWith("project-1", "雾都"));

    const results = await screen.findByRole("region", { name: "统一检索结果" });
    await waitFor(() => expect(within(results).getByRole("status")).toHaveTextContent(
      "共 2 条：全文检索 1 条（章节/素材/设定/摘要/记忆）· 本地对象 1 条（大纲/备忘录/伏笔/拆书等）。",
    ));
    const settingHit = within(results).getByRole("button", { name: /设定.*雾都/ });
    expect(within(settingHit).getByText("设定")).toBeInTheDocument();
    expect(within(results).getByRole("button", { name: /备忘录.*灵感/ })).toBeInTheDocument();

    // 设定命中 → 打开作品设定（all 视图）；返回资料树后检索结果仍在
    await userEvent.click(settingHit);
    const bible = await screen.findByRole("region", { name: "作品设定" });
    expect(await within(bible).findAllByText("雾都")).not.toHaveLength(0);
    await userEvent.click(within(bible).getByRole("button", { name: "返回资料树" }));
    const resultsAgain = await screen.findByRole("region", { name: "统一检索结果" });
    await userEvent.click(within(resultsAgain).getByRole("button", { name: /备忘录.*灵感/ }));
    const memoDock = await screen.findByRole("region", { name: "备忘录" });
    expect(await within(memoDock).findByDisplayValue("雾都的写法参考：先写冷再写静。")).toBeInTheDocument();
  });
});

describe("Workbench P2-2 可拆离窗口（只读快照）", () => {
  const noteDocument = (notes: unknown[]) => ({ schemaVersion: 1, notes, updatedAt: null });
  const reviewNote = (overrides: Record<string, unknown> = {}) => ({
    id: "n-1", chapterId: "c-1", author: "编辑", quote: "正文", body: "开头可以更有画面感。",
    status: "open", createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
    ...overrides,
  });
  const consistency = {
    chapterId: "c-1", sourceHashes: {}, generatedAt: "2026-12-14T03:20:00Z", mode: "rules",
    checkedChapterCount: 2, readiness: { ready: true, missing: [], inputs: [] },
    issues: [{ severity: "warning", code: "SUMMARY_STALE", message: "章摘要与当前正文哈希不一致",
      chapterId: "c-1", entityId: "s-1", quote: "正文" }],
  };

  beforeEach(() => localStorage.clear());
  afterEach(() => vi.restoreAllMocks());

  it("test_复盘与质检拆离_开窗并按请求回推含批注与一致性的只读快照", async () => {
    const opened = { closed: false, focus: vi.fn(), postMessage: vi.fn() };
    const openSpy = vi.spyOn(window, "open").mockReturnValue(opened as unknown as Window);
    const checkConsistency = vi.fn().mockResolvedValue(consistency);
    const listReviewNotes = vi.fn().mockResolvedValue(noteDocument([reviewNote()]));
    const api = fakeApi({ listReviewNotes, checkConsistency });
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await screen.findByLabelText("章节正文");
    await waitFor(() => expect(screen.getByRole("button", { name: /本章批注/ })).toHaveTextContent("本章批注 1"));
    await userEvent.click(screen.getByRole("button", { name: /本章批注/ }));
    await userEvent.click(screen.getByRole("button", { name: "在新窗口打开复盘与质检" }));

    expect(openSpy).toHaveBeenCalledTimes(1);
    const [url, name, features] = openSpy.mock.calls[0];
    const parsed = new URL(String(url));
    expect(parsed.pathname).toBe("/");
    expect(parsed.searchParams.get("detached")).toBe("review");
    expect(parsed.searchParams.get("projectId")).toBe("project-1");
    expect(parsed.searchParams.get("chapterId")).toBe("c-1");
    expect(name).toBe("shimo-detached-review");
    expect(String(features)).toContain("popup=yes");
    expect(String(features)).toContain("width=");
    // 打开窗口时按需读取只读规则检查
    await waitFor(() => expect(checkConsistency).toHaveBeenCalledWith("project-1", "c-1"));

    // 子窗口 hello：主窗口把当前快照回推（postMessage 到同源）
    act(() => {
      window.dispatchEvent(new MessageEvent("message", {
        origin: window.location.origin, source: opened as unknown as Window,
        data: { channel: "shimo-detached", from: "view", type: "hello", kind: "review" },
      }));
    });
    const snapshots = () => opened.postMessage.mock.calls
      .map((call) => call[0] as { channel: string; from: string; kind: string; snapshot: {
        title: string; sections: Array<{ id: string; items: Array<{ title: string; badge?: string }> }> } })
      .filter((message) => message.from === "host" && message.kind === "review");
    await waitFor(() => {
      const last = snapshots().at(-1);
      expect(last?.snapshot.sections[0].items[0]).toMatchObject({ badge: "待处理", title: "开头可以更有画面感。" });
      expect(last?.snapshot.sections[1].items[0]).toMatchObject({ title: "章摘要与当前正文哈希不一致" });
    });
    expect(opened.postMessage.mock.calls[0][1]).toBe(window.location.origin);

    // 非本窗口来源的消息不回推
    const before = opened.postMessage.mock.calls.length;
    act(() => {
      window.dispatchEvent(new MessageEvent("message", {
        origin: window.location.origin, source: window,
        data: { channel: "shimo-detached", from: "view", type: "refresh", kind: "review" },
      }));
    });
    expect(opened.postMessage.mock.calls.length).toBe(before);
  });

  it("test_AI任务拆离_被拦截如实提示_再次成功并推送待确认事项", async () => {
    const openSpy = vi.spyOn(window, "open").mockReturnValue(null);
    const api = fakeApi();
    render(<Workbench api={api} project={project} onSelectDirectory={selectDirectory} />);
    await screen.findByLabelText("章节正文");

    await userEvent.click(screen.getByRole("button", { name: "在新窗口打开 AI 任务" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("新窗口被浏览器拦截");
    expect(openSpy).toHaveBeenCalledTimes(1);

    const opened = { closed: false, focus: vi.fn(), postMessage: vi.fn() };
    openSpy.mockReturnValue(opened as unknown as Window);
    await userEvent.click(screen.getByRole("button", { name: "关闭窗口提示" }));
    await userEvent.click(screen.getByRole("button", { name: "在新窗口打开 AI 任务" }));
    expect(openSpy).toHaveBeenCalledTimes(2);
    expect(String(openSpy.mock.calls[1][0])).toContain("detached=assistant");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    act(() => {
      window.dispatchEvent(new MessageEvent("message", {
        origin: window.location.origin, source: opened as unknown as Window,
        data: { channel: "shimo-detached", from: "view", type: "hello", kind: "assistant" },
      }));
    });
    await waitFor(() => expect(opened.postMessage).toHaveBeenCalled());
    const message = opened.postMessage.mock.calls.at(-1)?.[0] as {
      kind: string; snapshot: { title: string; sections: Array<{ id: string; items: Array<{ title: string }> }> };
    };
    expect(message.kind).toBe("assistant");
    expect(message.snapshot.title).toBe("AI 任务 · 待确认事项");
    expect(message.snapshot.sections[0].id).toBe("pending");

    // 再次点击：复用已打开窗口（聚焦 + 回推），不新开窗
    await userEvent.click(screen.getByRole("button", { name: "在新窗口打开 AI 任务" }));
    expect(openSpy).toHaveBeenCalledTimes(2);
    expect(opened.focus).toHaveBeenCalledTimes(1);
  });
});
