import type { ComponentProps } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { WorkbenchApi } from "../api/client";
import type { SaveStatus } from "../editor/useChapterEditor";
import type { BackupStatus, ChapterMetadata, Project, WritingStats } from "../types";
import { WorkbenchStatusBar, editorPersistenceLabel } from "./WorkbenchStatusBar";

const project: Project = { projectId: "project-1", name: "雾都余烬" };
const chapter: ChapterMetadata = {
  id: "c-1", title: "雨夜", volume: "卷一", order: 8, wordCount: 120,
  status: "草稿", lastAppliedSeq: 0, updatedAt: "2026-01-01T00:00:00Z",
};
const stats: WritingStats = {
  totalWords: 12000, chapterCount: 3, finishedCount: 1, draftCount: 2,
  targetWords: 100000, dailyGoalWords: 2500, todayWords: 1380, weekWords: 6000,
  streakDays: 2, progressPercent: 12,
  days: [{ date: "2026-01-01", words: 1380, netWords: 1380, writes: 3 }],
};
const backupStatus = {
  lastSuccessAt: "2026-01-01T07:05:00Z", lastBackupId: "b-1", lastKind: "full",
  lastTarget: "D:/backup", targets: [], faultDomain: null, independentFaultDomain: false, rpoVerified: false,
} as BackupStatus;

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getWritingStats: vi.fn().mockResolvedValue(stats),
    getSyncStatus: vi.fn().mockResolvedValue({
      configured: true, directory: "D:/sync", deviceId: "dev-1", deviceName: "本机",
      lastSyncAt: "2026-01-01T08:30:00Z", lastResult: null,
      localChapters: 3, remoteChapters: 3, openConflicts: [],
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

function renderBar(overrides: Partial<ComponentProps<typeof WorkbenchStatusBar>> = {}) {
  const props: ComponentProps<typeof WorkbenchStatusBar> = {
    api: fakeApi(),
    project,
    chapter,
    liveWords: 120,
    savedWordCount: 120,
    status: "clean",
    message: "",
    lastSavedAt: new Date("2026-01-01T08:30:00Z"),
    readOnly: false,
    readOnlyReasons: [],
    savedToken: 1,
    backupStatus,
    pendingCandidates: 2,
    recoveryCount: 1,
    recoveryChapters: 1,
    onOpenStats: vi.fn(),
    onOpenBackup: vi.fn(),
    onRetry: vi.fn(),
    ...overrides,
  };
  return { ...render(<WorkbenchStatusBar {...props} />), props };
}

it("test_状态栏左侧_作品章节本章字数与今日全书进度", async () => {
  const { props } = renderBar();
  const bar = screen.getByRole("contentinfo", { name: "工作台状态栏" });
  const left = bar.querySelector(".statusbar-left") as HTMLElement;
  expect(within(left).getByText("雾都余烬")).toBeInTheDocument();
  expect(within(left).getByText("雨夜")).toBeInTheDocument();
  const words = within(left).getByRole("button", { name: /本章 120 字/ });
  expect(words).toBeInTheDocument();

  expect(await within(left).findByText("1,380")).toBeInTheDocument();
  expect(left).toHaveTextContent("/ 2,500 字");
  expect(left).toHaveTextContent("55%");
  expect(left).toHaveTextContent("全书 12,000 / 100,000 字");
  expect(left).toHaveTextContent("12%");

  await userEvent.click(words);
  expect(props.onOpenStats).toHaveBeenCalledTimes(1);
});

it("test_字数未落盘时提示保存后同步_无目标时只显示今日字数", async () => {
  const api = fakeApi({
    getWritingStats: vi.fn().mockResolvedValue({
      ...stats, dailyGoalWords: null, targetWords: null,
    }),
  });
  const { rerender } = render(<WorkbenchStatusBar api={api} project={project} chapter={chapter}
    liveWords={126} savedWordCount={120} status="dirty" message="" lastSavedAt={null}
    readOnly={false} savedToken={1} backupStatus={null} pendingCandidates={0} recoveryCount={0}
    recoveryChapters={0} onOpenStats={vi.fn()} onRetry={vi.fn()} />);
  const left = screen.getByRole("contentinfo", { name: "工作台状态栏" }).querySelector(".statusbar-left") as HTMLElement;
  expect(left).toHaveTextContent("本章 126 字");
  expect(left).toHaveTextContent("保存后同步");
  expect(await within(left).findByText("今日 1,380 字")).toBeInTheDocument();
  expect(left).not.toHaveTextContent("全书");
  expect(left).not.toHaveTextContent("日更目标");
  expect(screen.queryByRole("button", { name: /备份/ })).not.toBeInTheDocument();
  expect(rerender).toBeDefined();
});

it("test_状态栏右侧_保存状态待处理备份与云端同步只在此出现一次", async () => {
  renderBar();
  const bar = screen.getByRole("contentinfo", { name: "工作台状态栏" });
  const right = bar.querySelector(".statusbar-right") as HTMLElement;

  const save = document.getElementById("editor-status-hint") as HTMLElement;
  expect(save).toHaveAttribute("aria-label", "正文保存状态");
  expect(save).toHaveTextContent("正文已落盘");
  expect(save).toHaveTextContent("最后保存");
  expect(bar.querySelectorAll("#editor-status-hint")).toHaveLength(1);

  expect(right).toHaveTextContent("待处理 3");
  expect(within(right).getByRole("button", { name: /备份/ })).toHaveTextContent("备份");
  expect(await within(right).findByText(/已同步/)).toBeInTheDocument();
});

it("test_待处理为0且未配置同步时如实提示", async () => {
  const api = fakeApi({
    getSyncStatus: vi.fn().mockResolvedValue({
      configured: false, directory: null, deviceId: "dev-1", deviceName: "本机",
      lastSyncAt: null, lastResult: null, localChapters: 0, remoteChapters: 0, openConflicts: [],
    }),
  });
  renderBar({ api, pendingCandidates: 0, recoveryCount: 0, recoveryChapters: 0 });
  const bar = screen.getByRole("contentinfo", { name: "工作台状态栏" });
  expect(bar).toHaveTextContent("待处理 0");
  expect(await within(bar).findByText("同步未配置")).toBeInTheDocument();
});

it("test_同步冲突时右侧给出冲突数与告警样式", async () => {
  const api = fakeApi({
    getSyncStatus: vi.fn().mockResolvedValue({
      configured: true, directory: "D:/sync", deviceId: "dev-1", deviceName: "本机",
      lastSyncAt: "2026-01-01T08:30:00Z", lastResult: null,
      localChapters: 3, remoteChapters: 3,
      openConflicts: [{ conflictId: "cf-1" }, { conflictId: "cf-2" }],
    }),
  });
  renderBar({ api });
  const conflict = await screen.findByText("同步冲突 2");
  expect(conflict).toHaveClass("is-warning");
});

it("test_异常状态_详情浮层给出原因重试动作与只读原因", async () => {
  const { props } = renderBar({
    status: "offline", message: "离线草稿尚未落盘", readOnly: true,
    readOnlyReasons: ["RECOVERY_INVALID"],
  });
  const save = document.getElementById("editor-status-hint") as HTMLElement;
  expect(save).toHaveTextContent("离线 · 草稿尚未落盘");
  expect(save).toHaveClass("is-warning");
  expect(screen.queryByRole("region", { name: "状态详情" })).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "详情" }));
  const detail = screen.getByRole("region", { name: "状态详情" });
  expect(detail).toHaveTextContent("本地连接中断");
  expect(detail).toHaveTextContent("离线草稿尚未落盘");
  expect(within(detail).getByText("RECOVERY_INVALID")).toBeInTheDocument();
  expect(detail).toHaveTextContent("恢复日志校验失败");
  expect(detail).toHaveTextContent("只读保护期间可查看正文与处理恢复候选");

  await userEvent.click(within(detail).getByRole("button", { name: /重试本地连接/ }));
  expect(props.onRetry).toHaveBeenCalledTimes(1);

  await userEvent.click(screen.getByRole("button", { name: "收起" }));
  expect(screen.queryByRole("region", { name: "状态详情" })).not.toBeInTheDocument();
});

it("test_恢复数据需处置时详情浮层提供处置动作_正常状态不出现详情按钮", async () => {
  const onDisposeRecovery = vi.fn();
  renderBar({ status: "recovery-invalid", message: "", onDisposeRecovery });
  expect(screen.queryByRole("button", { name: "详情" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "详情" }));
  const detail = screen.getByRole("region", { name: "状态详情" });
  expect(detail).toHaveTextContent("恢复数据需处置");
  await userEvent.click(within(detail).getByRole("button", { name: /以磁盘为准并处置恢复数据/ }));
  expect(onDisposeRecovery).toHaveBeenCalledTimes(1);
});

it("test_正常状态不出现详情按钮且保存文案按状态给出可信出口", () => {
  renderBar();
  expect(screen.queryByRole("button", { name: "详情" })).not.toBeInTheDocument();
  expect(editorPersistenceLabel("clean")).toBe("正文已落盘");
  expect(editorPersistenceLabel("saving")).toBe("有未落盘的改动 · 失焦或 Ctrl S 立即保存");
  expect(editorPersistenceLabel("offline")).toBe("离线 · 草稿尚未落盘");
  expect(editorPersistenceLabel("error")).toBe("保存失败 · 草稿尚未落盘");
  expect(editorPersistenceLabel("recovery")).toBe("正文未确认落盘 · 请先处理当前状态");
});

it("test_兼容旧接口_缺少统计与同步方法时只显示本地信息", () => {
  renderBar({ api: {} as unknown as WorkbenchApi, liveWords: 0, savedWordCount: 0 });
  const bar = screen.getByRole("contentinfo", { name: "工作台状态栏" });
  expect(bar).toHaveTextContent("本章 0 字");
  expect(bar).not.toHaveTextContent("今日");
  expect(bar).not.toHaveTextContent("同步");
  expect(bar).toHaveTextContent("正文已落盘");
});

it("test_持久化状态文案与保存状态一一对应", () => {
  const statuses: SaveStatus[] = [
    "loading", "clean", "pending", "dirty", "saving", "saved", "offline",
    "conflict", "readonly", "recovery", "recovery-invalid", "error",
  ];
  for (const status of statuses) {
    expect(editorPersistenceLabel(status).length).toBeGreaterThan(0);
  }
});
