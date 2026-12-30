import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type {
  CloudSyncStatus, Project, SyncConflict, SyncConflictResolveResult,
  SyncRunResult, SyncStatus,
} from "../types";
import { CloudSyncDialog } from "./CloudSyncDialog";

const project: Project = { projectId: "p-1", name: "雾都余烬" };

const cloudConfigured: CloudSyncStatus = {
  directory: "E:/sync", configured: true, lastSyncAt: null, lastBackupId: null,
  lastAction: null, remoteBackups: [], latestRemoteAt: null,
};

const conflict: SyncConflict = {
  conflictId: `sync-${"a".repeat(32)}`,
  chapterId: "c-1",
  chapterTitle: "雨夜",
  baseHash: "1".repeat(64),
  localHash: "2".repeat(64),
  remoteHash: "3".repeat(64),
  localCopy: `.recovery/conflicts/${"a".repeat(32)}-sync-local.md`,
  remoteCopy: `.recovery/conflicts/${"a".repeat(32)}-sync-remote.md`,
  remoteDeviceName: "另一台电脑",
  remoteRevision: 2,
  detectedAt: "2026-01-02T00:00:00Z",
  status: "open",
  resolvedAt: null,
  resolutionNote: "",
};

const cleanStatus: SyncStatus = {
  configured: true,
  directory: "E:/sync",
  deviceId: "device-a",
  deviceName: "测试电脑A",
  lastSyncAt: "2026-01-02T01:00:00Z",
  lastResult: { pushed: 0, pulled: 0, merged: 0, inSync: 1, conflicts: 0, skipped: 0 },
  localChapters: 1,
  remoteChapters: 1,
  openConflicts: [],
};

const conflictStatus: SyncStatus = {
  ...cleanStatus,
  lastResult: { pushed: 0, pulled: 0, merged: 0, inSync: 0, conflicts: 1, skipped: 0 },
  openConflicts: [conflict],
};

const dryRunResult: SyncRunResult = {
  projectId: "p-1",
  syncedAt: "2026-01-02T02:00:00Z",
  dryRun: true,
  deviceId: "device-a",
  deviceName: "测试电脑A",
  summary: { pushed: 1, pulled: 0, merged: 0, inSync: 0, conflicts: 0, skipped: 0 },
  chapters: [{
    chapterId: "c-1", title: "雨夜", action: "pushed",
    detail: "预演：本地有修改，将上传", conflictId: "", revision: 2,
  }],
  openConflicts: [],
  note: "预演模式：未写入任何本地或云端文件。",
};

const mergedResult: SyncRunResult = {
  projectId: "p-1",
  syncedAt: "2026-01-02T03:00:00Z",
  dryRun: false,
  deviceId: "device-a",
  deviceName: "测试电脑A",
  summary: { pushed: 0, pulled: 0, merged: 1, inSync: 0, conflicts: 0, skipped: 0 },
  chapters: [{
    chapterId: "c-1", title: "雨夜", action: "merged",
    detail: "双方修改已自动合并", conflictId: "", revision: 3,
  }],
  openConflicts: [],
  note: "按章增量只交换 05-正文 章节：本地修改上传、云端更新拉取、双方改动自动合并；无法合并时保留两侧冲突副本，不会覆盖任一侧。删除不会自动同步。",
};

const resolvedResult: SyncConflictResolveResult = {
  conflict: {
    ...conflict,
    status: "resolved_remote",
    resolvedAt: "2026-01-02T04:00:00Z",
    resolutionNote: "以云端版本为准，已覆盖本地章节；本地旧版本仍保留在冲突副本中。",
  },
  chapter: null,
  remoteRevision: 2,
  note: "以云端版本为准，已覆盖本地章节；本地旧版本仍保留在冲突副本中。",
};

function renderDialog(api: WorkbenchApi, readOnly = false) {
  return render(
    <CloudSyncDialog
      open
      onClose={() => {}}
      project={project}
      api={api}
      selectDirectory={vi.fn()}
      prepareBackup={vi.fn().mockResolvedValue(true)}
      readOnly={readOnly}
    />,
  );
}

describe("CloudSyncDialog incremental chapter sync (B3)", () => {
  it("runs a dry-run preview then a real incremental sync and lists chapter results", async () => {
    const api = {
      getCloudSyncStatus: vi.fn().mockResolvedValue(cloudConfigured),
      getSyncStatus: vi.fn().mockResolvedValue(cleanStatus),
      runSync: vi.fn().mockImplementation(
        async (_pid: string, payload: { dryRun?: boolean }) =>
          payload?.dryRun ? dryRunResult : mergedResult,
      ),
    } as unknown as WorkbenchApi;
    renderDialog(api);

    await waitFor(() => expect(api.getSyncStatus).toHaveBeenCalledWith("p-1"));
    await userEvent.click(await screen.findByRole("button", { name: "预演同步" }));
    await waitFor(() => expect(api.runSync).toHaveBeenCalledWith("p-1", { dryRun: true }));
    expect(await screen.findByText(/预演完成：上传 1/)).toBeInTheDocument();
    expect(screen.getByText("预演：本地有修改，将上传")).toBeInTheDocument();
    expect(screen.getByText("预演模式：未写入任何本地或云端文件。")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "增量同步" }));
    await waitFor(() => expect(api.runSync).toHaveBeenCalledWith("p-1", { dryRun: false }));
    expect(await screen.findByText(/增量同步完成：上传 0 · 拉取 0 · 合并 1/)).toBeInTheDocument();
    expect(screen.getByText("双方修改已自动合并")).toBeInTheDocument();
    expect(api.getCloudSyncStatus).toHaveBeenCalledWith("p-1");
  });

  it("requires explicit second confirmation before resolving an open conflict", async () => {
    const api = {
      getCloudSyncStatus: vi.fn().mockResolvedValue(cloudConfigured),
      getSyncStatus: vi.fn()
        .mockResolvedValueOnce(conflictStatus)
        .mockResolvedValue(cleanStatus),
      resolveSyncConflict: vi.fn().mockResolvedValue(resolvedResult),
    } as unknown as WorkbenchApi;
    renderDialog(api);

    expect(await screen.findByText(/未解决的同步冲突（1）/)).toBeInTheDocument();
    expect(screen.getByText(/云端来自 另一台电脑/)).toBeInTheDocument();
    expect(screen.getByText("本地 22222222 · 云端 33333333")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "以云端为准" }));
    expect(api.resolveSyncConflict).not.toHaveBeenCalled();
    expect(screen.getByText(/将以云端版本覆盖本地章节/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "确认以云端为准" }));
    await waitFor(() => expect(api.resolveSyncConflict).toHaveBeenCalledWith(
      "p-1", conflict.conflictId, "keep_remote",
    ));
    expect(await screen.findByText(/以云端版本为准，已覆盖本地章节/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/未解决的同步冲突（1）/)).not.toBeInTheDocument());
    expect(api.getSyncStatus).toHaveBeenCalledTimes(2);
  });

  it("lets the author cancel the confirmation without calling the API", async () => {
    const api = {
      getCloudSyncStatus: vi.fn().mockResolvedValue(cloudConfigured),
      getSyncStatus: vi.fn().mockResolvedValue(conflictStatus),
      resolveSyncConflict: vi.fn(),
    } as unknown as WorkbenchApi;
    renderDialog(api);

    await userEvent.click(await screen.findByRole("button", { name: "以本地为准" }));
    expect(screen.getByText(/将以本地版本覆盖云端章节文件/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(screen.queryByText(/将以本地版本覆盖云端章节文件/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "以本地为准" })).toBeInTheDocument();
    expect(api.resolveSyncConflict).not.toHaveBeenCalled();
  });

  it("surfaces sync errors and disables write actions when the project is read-only", async () => {
    const api = {
      getCloudSyncStatus: vi.fn().mockResolvedValue(cloudConfigured),
      getSyncStatus: vi.fn().mockResolvedValue(conflictStatus),
      runSync: vi.fn(),
      resolveSyncConflict: vi.fn(),
    } as unknown as WorkbenchApi;
    const view = renderDialog(api, true);

    expect(await screen.findByText(/未解决的同步冲突（1）/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "预演同步" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "增量同步" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "以本地为准" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "以云端为准" })).toBeDisabled();
    view.unmount();

    const failingApi = {
      getCloudSyncStatus: vi.fn().mockResolvedValue(cloudConfigured),
      getSyncStatus: vi.fn().mockResolvedValue(cleanStatus),
      runSync: vi.fn().mockRejectedValue(new Error("sync folder unwritable")),
    } as unknown as WorkbenchApi;
    renderDialog(failingApi);
    await userEvent.click(await screen.findByRole("button", { name: "增量同步" }));
    expect(await screen.findByText("sync folder unwritable")).toBeInTheDocument();
  });

  it("hides the incremental section when the client lacks sync methods", async () => {
    const api = {
      getCloudSyncStatus: vi.fn().mockResolvedValue(cloudConfigured),
    } as unknown as WorkbenchApi;
    renderDialog(api);

    await waitFor(() => expect(api.getCloudSyncStatus).toHaveBeenCalledWith("p-1"));
    expect(screen.queryByRole("button", { name: "增量同步" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "预演同步" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
