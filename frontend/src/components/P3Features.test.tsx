import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  BackupResult, ChapterMetadata, CloudSyncStatus, ModelConfigView, Project, ReviewNote,
} from "../types";
import { CloudSyncDialog } from "./CloudSyncDialog";
import { EditorToolbar } from "./EditorToolbar";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { ReviewNotesWorkspace } from "./ReviewNotesWorkspace";
import type { RefObject } from "react";

const project: Project = { projectId: "p-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 1, wordCount: 10,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const note: ReviewNote = {
  id: "rn-123456abcdef", chapterId: "c-1", author: "编辑甲", quote: "雨夜里的灯",
  body: "节奏偏慢。", status: "open",
  createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z",
};
const backup: BackupResult = {
  backupId: "b-1", baseBackupId: null, projectId: "p-1", kind: "full",
  timestamp: "2026-01-02T00:00:00Z", target: "E:/sync", manifestPath: "manifest.json",
  fileCount: 5, faultDomain: "same-disk", independentFaultDomain: false,
  rpoVerified: false,
};
const configured: CloudSyncStatus = {
  directory: "E:/sync", configured: true, lastSyncAt: null, lastBackupId: null,
  lastAction: null, remoteBackups: [], latestRemoteAt: null,
};
const modelConfig: ModelConfigView = {
  provider: "deepseek", baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
  keyConfigured: true, keyLabel: "sk-...1234", activeProfileId: "deepseek",
  profiles: [
    {
      id: "deepseek", name: "DeepSeek 主力", provider: "deepseek",
      baseUrl: "https://api.deepseek.com/v1", model: "deepseek-chat",
      keyConfigured: true, keyLabel: "sk-...1234", active: true,
    },
    {
      id: "ollama", name: "本机 Ollama", provider: "compatible",
      baseUrl: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b",
      keyConfigured: true, keyLabel: "ol...lla", active: false,
    },
  ],
  stats: { calls: 0, failedCalls: 0, totalTokens: 0, estimatedCostCny: 0, lastErrorCode: "" },
};

describe("P3 cloud sync dialog", () => {
  it("saves a sync folder, pushes a backup and restores into a new directory", async () => {
    let current: CloudSyncStatus = { ...configured, configured: false, directory: null };
    const api = {
      getCloudSyncStatus: vi.fn().mockImplementation(async () => current),
      issueGrant: vi.fn().mockResolvedValue({ token: "grant-token" }),
      configureCloudSync: vi.fn().mockImplementation(async () => {
        current = { ...configured, remoteBackups: [] };
        return current;
      }),
      pushCloudSync: vi.fn().mockResolvedValue(backup),
      pullCloudSync: vi.fn().mockResolvedValue({
        projectId: "p-2", backupId: "b-1", destination: "E:/restore",
        fileCount: 5, totalBytes: 1024, verified: true,
      }),
    } as unknown as WorkbenchApi;
    const selectDirectory = vi.fn()
      .mockResolvedValueOnce("E:/sync")
      .mockResolvedValueOnce("E:/restore");
    const prepareBackup = vi.fn().mockResolvedValue(true);
    const onOpenRestored = vi.fn().mockResolvedValue(true);
    render(<CloudSyncDialog open onClose={() => {}} project={project} api={api}
      selectDirectory={selectDirectory} prepareBackup={prepareBackup}
      onOpenRestored={onOpenRestored} />);

    await waitFor(() => expect(api.getCloudSyncStatus).toHaveBeenCalledWith("p-1"));
    await userEvent.click(screen.getByText(/点击选择云盘同步目录/));
    await userEvent.click(screen.getByRole("button", { name: "保存文件夹" }));
    await waitFor(() => expect(api.configureCloudSync).toHaveBeenCalledWith("p-1", "E:/sync", "grant-token"));

    await userEvent.click(screen.getByRole("button", { name: "推送当前作品" }));
    await waitFor(() => expect(prepareBackup).toHaveBeenCalled());
    expect(api.pushCloudSync).toHaveBeenCalledWith("p-1");
    expect(screen.getByText(/已推送云端备份（5 个文件）/)).toBeInTheDocument();

    await userEvent.click(screen.getByText(/点击选择不存在的新目录/));
    await userEvent.click(screen.getByRole("button", { name: "拉取最新云端备份" }));
    await waitFor(() => expect(api.issueGrant).toHaveBeenLastCalledWith("p-1", "restore", "E:/restore"));
    expect(api.pullCloudSync).toHaveBeenCalledWith("p-1", "E:/restore", "grant-token");
    await userEvent.click(screen.getByRole("button", { name: "打开恢复后的作品" }));
    expect(onOpenRestored).toHaveBeenCalledWith("E:/restore");
  });
});

describe("P3 review notes workspace", () => {
  it("adds, resolves, exports and merges review packages", async () => {
    const api = {
      listReviewNotes: vi.fn().mockResolvedValue({ schemaVersion: 1, notes: [], updatedAt: null }),
      listChapters: vi.fn().mockResolvedValue([chapter]),
      createReviewNote: vi.fn().mockResolvedValue({ schemaVersion: 1, notes: [note], updatedAt: null }),
      updateReviewNote: vi.fn().mockResolvedValue({
        schemaVersion: 1, notes: [{ ...note, status: "resolved" }], updatedAt: null,
      }),
      deleteReviewNote: vi.fn().mockResolvedValue({ schemaVersion: 1, notes: [], updatedAt: null }),
      exportReviewNotes: vi.fn().mockResolvedValue({
        schemaVersion: 1, projectName: "雾都余烬", exportedAt: "2026-01-02T00:00:00Z", notes: [note],
      }),
      importReviewNotes: vi.fn().mockResolvedValue({
        imported: 1, skipped: 1,
        document: { schemaVersion: 1, notes: [note, { ...note, id: "rn-ffffffffffff", body: "新意见" }], updatedAt: null },
      }),
    } as unknown as WorkbenchApi;
    const createObjectURL = vi.fn().mockReturnValue("blob:review");
    const revokeObjectURL = vi.fn();
    Object.assign(URL, { createObjectURL, revokeObjectURL });
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<ReviewNotesWorkspace project={project} api={api} chapter={chapter} readOnly={false} />);

    await waitFor(() => expect(api.listReviewNotes).toHaveBeenCalledWith("p-1"));
    await userEvent.type(screen.getByLabelText("审稿人"), "编辑甲");
    await userEvent.type(screen.getByLabelText("批注摘录"), "雨夜里的灯");
    await userEvent.type(screen.getByLabelText("批注内容"), "节奏偏慢。");
    await userEvent.click(screen.getByRole("button", { name: "添加批注" }));
    await waitFor(() => expect(api.createReviewNote).toHaveBeenCalledWith("p-1", {
      chapterId: "c-1", author: "编辑甲", quote: "雨夜里的灯", body: "节奏偏慢。",
    }));
    expect(screen.getByText("节奏偏慢。")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "标记已解决" }));
    await waitFor(() => expect(api.updateReviewNote).toHaveBeenCalledWith(
      "p-1", note.id, { status: "resolved" },
    ));
    expect(screen.getByText(/已解决/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "导出审稿包" }));
    await waitFor(() => expect(screen.getByText(/已导出审稿包（1 条批注）/)).toBeInTheDocument());
    expect(anchorClick).toHaveBeenCalled();

    const file = new File([JSON.stringify({
      notes: [
        { chapterId: "c-1", author: "编辑甲", quote: "雨夜里的灯", body: "节奏偏慢。" },
        { chapterId: "c-1", author: "书友乙", quote: "", body: "新意见" },
      ],
    })], "审稿包.json", { type: "application/json" });
    if (typeof file.text !== "function") {
      Object.defineProperty(file, "text", {
        value: async () => JSON.stringify({
          notes: [
            { chapterId: "c-1", author: "编辑甲", quote: "雨夜里的灯", body: "节奏偏慢。" },
            { chapterId: "c-1", author: "书友乙", quote: "", body: "新意见" },
          ],
        }),
      });
    }
    fireEvent.change(screen.getByLabelText("导入审稿包文件"), { target: { files: [file] } });
    await waitFor(() => expect(api.importReviewNotes).toHaveBeenCalledWith("p-1", [
      { chapterId: "c-1", author: "编辑甲", quote: "雨夜里的灯", body: "节奏偏慢。" },
      { chapterId: "c-1", author: "书友乙", quote: "", body: "新意见" },
    ]));
    expect(screen.getByText(/已导入 1 条批注，跳过 1 条/)).toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "删除" })[0]);
    await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
    await waitFor(() => expect(api.deleteReviewNote).toHaveBeenCalledWith("p-1", note.id));
    anchorClick.mockRestore();
  });
});

describe("P3 TTS proofreading toolbar", () => {
  it("opens the speech reader bar and explains fallback when unsupported", async () => {
    const textareaRef = { current: null } as RefObject<HTMLTextAreaElement>;
    render(<EditorToolbar body="雨夜里的灯亮了。" readOnly={false} canUndo={false} canRedo={false}
      textareaRef={textareaRef}
      onUndo={() => {}} onRedo={() => {}} onReplaceRange={() => true}
      onSelectionChange={() => {}} onCaretRequest={() => {}}
      onOpenBible={() => {}} onOpenMemo={() => {}} onOpenFormat={() => {}}
      onOpenCheck={() => {}} onOpenExport={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "朗读听校" }));
    expect(screen.getByRole("region", { name: "朗读听校" })).toBeInTheDocument();
    if (!("speechSynthesis" in window)) {
      expect(screen.getByText(/当前环境不支持系统朗读/)).toBeInTheDocument();
    }
  });
});

describe("P3 multi model profiles", () => {
  it("switches, activates and saves a local Ollama profile", async () => {
    const api = {
      activateModelProfile: vi.fn().mockResolvedValue({
        ...modelConfig, activeProfileId: "ollama",
        profiles: modelConfig.profiles!.map((item) => ({ ...item, active: item.id === "ollama" })),
      }),
      saveModelProfile: vi.fn().mockResolvedValue({ ...modelConfig, activeProfileId: "profile-new" }),
    } as unknown as WorkbenchApi;
    const onConfigChange = vi.fn();
    render(<ModelSettingsPanel api={api} readOnly={false} config={modelConfig}
      onConfigChange={onConfigChange} />);

    await userEvent.selectOptions(screen.getByLabelText("配置档案"), "ollama");
    expect(screen.getByLabelText("接口地址")).toHaveValue("http://127.0.0.1:11434/v1");
    await userEvent.click(screen.getByRole("button", { name: "设为当前" }));
    await waitFor(() => expect(api.activateModelProfile).toHaveBeenCalledWith("ollama"));
    expect(onConfigChange).toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "新建配置" }));
    await userEvent.click(screen.getByRole("button", { name: "本机 Ollama" }));
    await userEvent.clear(screen.getByLabelText("配置名称"));
    await userEvent.type(screen.getByLabelText("配置名称"), "本地 Qwen");
    await userEvent.click(screen.getByRole("button", { name: "保存配置" }));
    await waitFor(() => expect(api.saveModelProfile).toHaveBeenCalledWith(
      expect.stringMatching(/^profile-/),
      expect.objectContaining({
        name: "本地 Qwen", provider: "compatible",
        baseUrl: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b", apiKey: "ollama",
      }),
    ));
  });
});