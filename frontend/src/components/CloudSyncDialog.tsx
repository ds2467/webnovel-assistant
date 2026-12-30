import { useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  CloudSyncStatus,
  Project,
  RestoreResult,
  SyncChapterAction,
  SyncConflictResolution,
  SyncRunResult,
  SyncRunSummary,
  SyncStatus,
} from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";
import { messageOf } from "../lib/errors";

interface CloudSyncDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  selectDirectory: () => Promise<string | null>;
  prepareBackup: () => Promise<boolean>;
  readOnly?: boolean;
  onOpenRestored?: (destination: string) => Promise<boolean>;
}

const ACTION_LABELS: Record<SyncChapterAction, string> = {
  pushed: "上传",
  pulled: "拉取",
  merged: "合并",
  in_sync: "一致",
  conflict: "冲突",
  skipped: "跳过",
};

const summaryText = (summary: SyncRunSummary) =>
  `上传 ${summary.pushed} · 拉取 ${summary.pulled} · 合并 ${summary.merged}`
  + ` · 一致 ${summary.inSync} · 冲突 ${summary.conflicts} · 跳过 ${summary.skipped}`;

/** Cloud-drive folder sync: immutable backup push + verified restore into a new root,
 * plus B3 per-chapter incremental sync, three-way merge and preserved conflict copies. */
export function CloudSyncDialog({
  open, onClose, project, api, selectDirectory, prepareBackup, readOnly = false,
  onOpenRestored,
}: CloudSyncDialogProps) {
  const [status, setStatus] = useState<CloudSyncStatus | null>(null);
  const [directory, setDirectory] = useState("");
  const [destination, setDestination] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [restored, setRestored] = useState<RestoreResult | null>(null);
  const [syncStatus, setSyncStatus] = useState<SyncStatus | null>(null);
  const [syncResult, setSyncResult] = useState<SyncRunResult | null>(null);
  const [syncError, setSyncError] = useState("");
  const [syncNotice, setSyncNotice] = useState("");
  const [confirming, setConfirming] = useState<{
    conflictId: string;
    resolution: SyncConflictResolution;
  } | null>(null);
  const syncSupported = typeof api.getSyncStatus === "function";

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setError(""); setNotice(""); setRestored(null);
    setSyncError(""); setSyncNotice(""); setSyncResult(null); setConfirming(null);
    api.getCloudSyncStatus(project.projectId).then((next) => {
      if (!alive) return;
      setStatus(next);
      setDirectory(next.directory ?? "");
    }).catch((err) => { if (alive) setError(messageOf(err, "云同步状态读取失败。")); });
    if (typeof api.getSyncStatus === "function") {
      api.getSyncStatus(project.projectId).then((next) => {
        if (alive) setSyncStatus(next);
      }).catch((err) => {
        if (alive) setSyncError(messageOf(err, "增量同步状态读取失败。"));
      });
    } else {
      setSyncStatus(null);
    }
    return () => { alive = false; };
  }, [api, open, project.projectId]);

  if (!open) return null;

  const refreshSyncStatus = async () => {
    if (typeof api.getSyncStatus !== "function") return;
    try {
      setSyncStatus(await api.getSyncStatus(project.projectId));
    } catch (err) {
      setSyncError(messageOf(err, "增量同步状态读取失败。"));
    }
  };

  const pickDirectory = async () => {
    const picked = await selectDirectory();
    if (picked) { setDirectory(picked); setError(""); setNotice(""); }
  };

  const saveDirectory = async () => {
    if (!directory.trim()) { setError("请选择云同步文件夹。"); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const grant = await api.issueGrant(project.projectId, "backup", directory.trim());
      const next = await api.configureCloudSync(project.projectId, directory.trim(), grant.token);
      setStatus(next);
      setNotice("云同步文件夹已保存，可点击「同步到云端文件夹」推送最新备份。");
      await refreshSyncStatus();
    } catch (err) {
      setError(messageOf(err, "云同步文件夹保存失败，请确认已授权且不与书库重叠。"));
    } finally { setBusy(false); }
  };

  const push = async () => {
    if (!status?.configured) { setError("请先选择并保存云同步文件夹。"); return; }
    setBusy(true); setError(""); setNotice(""); setRestored(null);
    try {
      if (!await prepareBackup()) { setError("当前章节尚未安全保存，未推送云同步。"); return; }
      const result = await api.pushCloudSync(project.projectId);
      setStatus((prev) => prev ? {
        ...prev,
        lastSyncAt: result.timestamp,
        lastBackupId: result.backupId,
        lastAction: "push",
        remoteBackups: [result, ...prev.remoteBackups],
        latestRemoteAt: result.timestamp,
      } : prev);
      setNotice(`已推送云端备份（${result.fileCount} 个文件），等待同步盘上传即可。`);
    } catch (err) {
      setError(messageOf(err, "推送云同步失败，请检查同步文件夹是否可写。"));
    } finally { setBusy(false); }
  };

  const pickDestination = async () => {
    const picked = await selectDirectory();
    if (picked) { setDestination(picked); setError(""); setNotice(""); }
  };

  const pull = async () => {
    if (!status?.configured) { setError("请先选择并保存云同步文件夹。"); return; }
    if (!destination.trim()) { setError("请选择拉取后恢复到的本地新目录。"); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const grant = await api.issueGrant(project.projectId, "restore", destination.trim());
      const result = await api.pullCloudSync(project.projectId, destination.trim(), grant.token);
      setRestored(result);
      setStatus((prev) => prev ? {
        ...prev,
        lastSyncAt: new Date().toISOString(),
        lastBackupId: result.backupId,
        lastAction: "pull",
      } : prev);
      setNotice(`已从云端备份恢复 ${result.fileCount} 个文件到新目录，并完成校验。`);
    } catch (err) {
      setError(messageOf(err, "拉取云同步失败，请确认目标目录是尚不存在的新目录。"));
    } finally { setBusy(false); }
  };

  const runIncremental = async (dryRun: boolean) => {
    if (!syncStatus?.configured) { setSyncError("请先选择并保存云同步文件夹。"); return; }
    if (readOnly) { setSyncError("当前项目为只读状态，不能写入同步结果。"); return; }
    setBusy(true); setError(""); setNotice("");
    setSyncError(""); setSyncNotice(""); setSyncResult(null); setConfirming(null);
    try {
      const result = await api.runSync(project.projectId, { dryRun });
      setSyncResult(result);
      setSyncNotice(
        `${dryRun ? "预演完成" : "增量同步完成"}：${summaryText(result.summary)}`,
      );
      await refreshSyncStatus();
    } catch (err) {
      setSyncError(messageOf(err, "按章增量同步失败，请检查同步文件夹是否可写。"));
    } finally { setBusy(false); }
  };

  const applyResolve = async (
    conflictId: string, resolution: SyncConflictResolution,
  ) => {
    if (readOnly) { setSyncError("当前项目为只读状态，不能解决同步冲突。"); return; }
    setBusy(true); setSyncError(""); setSyncNotice(""); setSyncResult(null);
    try {
      const result = await api.resolveSyncConflict(
        project.projectId, conflictId, resolution,
      );
      setSyncNotice(
        result.note || `已${resolution === "keep_local" ? "以本地为准" : "以云端为准"}解决同步冲突。`,
      );
      setConfirming(null);
      await refreshSyncStatus();
    } catch (err) {
      setSyncError(messageOf(err, "解决同步冲突失败，请稍后重试。"));
    } finally { setBusy(false); }
  };

  const formatTime = (iso: string | null) => iso
    ? new Intl.DateTimeFormat("zh-CN", {
      month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    }).format(new Date(iso))
    : "尚未同步";

  return (
    <ModalWindow label="云端同步" title="云端同步" onClose={onClose}>
      <p className="modal-subtitle">选择由网盘客户端同步的文件夹（OneDrive、坚果云、百度网盘同步盘等），拾墨会把校验过的备份包写入其中，并在另一台设备拉取恢复到新目录。</p>
      <div className="cloud-sync-panel">
        <label className="form-label">云同步文件夹</label>
        <button type="button" className="directory-field" onClick={pickDirectory} disabled={busy}>
          <Icon name="folder" />
          <span>{directory || "点击选择云盘同步目录…"}</span>
          <span className="directory-action">选择</span>
        </button>
        <div className="s1-actions">
          <button type="button" className="secondary-button" disabled={busy || !directory}
            onClick={() => void saveDirectory()}>保存文件夹</button>
          <button type="button" className="primary-button" disabled={busy || !status?.configured}
            onClick={() => void push()}>{busy ? "处理中…" : "推送当前作品"}</button>
        </div>
        <p className="s1-hint" role="status">
          上次同步：{formatTime(status?.lastSyncAt ?? null)}
          {status?.lastAction === "push" && "（推送）"}
          {status?.lastAction === "pull" && "（拉取）"}
          {status?.configured && ` · 云端备份 ${status.remoteBackups.length} 份`}
        </p>
        <hr />
        <label className="form-label">拉取恢复到本地新目录</label>
        <button type="button" className="directory-field" onClick={pickDestination} disabled={busy}>
          <Icon name="folder" />
          <span>{destination || "点击选择不存在的新目录…"}</span>
          <span className="directory-action">选择</span>
        </button>
        <div className="s1-actions">
          <button type="button" className="secondary-button" disabled={busy || !status?.configured || !destination}
            onClick={() => void pull()}>{busy ? "处理中…" : "拉取最新云端备份"}</button>
          {restored && onOpenRestored && (
            <button type="button" className="primary-button"
              onClick={() => void onOpenRestored(restored.destination)}>打开恢复后的作品</button>
          )}
        </div>
        <p className="s1-hint">拉取只校验并恢复到新目录，不覆盖当前正在编辑的书库；确认恢复结果后再手动打开。</p>

        {syncSupported && <>
          <hr />
          <label className="form-label">按章增量同步（只交换有改动的章节）</label>
          {syncStatus ? <>
            <p className="s1-hint" role="status">
              本地 {syncStatus.localChapters} 章 · 云端 {syncStatus.remoteChapters} 章
              {` · 上次增量同步：${formatTime(syncStatus.lastSyncAt)}`}
              {syncStatus.deviceName && ` · 本机：${syncStatus.deviceName}`}
            </p>
            {syncStatus.lastResult && !syncResult && (
              <p className="s1-hint">上次结果：{summaryText(syncStatus.lastResult)}</p>
            )}
          </> : <p className="s1-hint">正在读取增量同步状态…</p>}
          <div className="s1-actions">
            <button type="button" className="secondary-button"
              disabled={busy || readOnly || !syncStatus?.configured}
              onClick={() => void runIncremental(true)}>预演同步</button>
            <button type="button" className="primary-button"
              disabled={busy || readOnly || !syncStatus?.configured}
              onClick={() => void runIncremental(false)}>{busy ? "同步中…" : "增量同步"}</button>
          </div>
          <p className="s1-hint">增量同步只交换 05-正文 章节：本机改动上传、云端更新拉取、双方改动自动合并；无法合并时保留两侧副本，不会覆盖任一侧。</p>

          {syncResult && <div className="sync-result" aria-label="增量同步结果">
            <p className="s1-hint" role="status">{syncResult.note}</p>
            {syncResult.chapters.length > 0 && <ul className="archive-list">
              {syncResult.chapters.map((item) => <li key={`${item.chapterId}-${item.action}`}>
                <div className="archive-row">
                  <strong>{ACTION_LABELS[item.action]}</strong>
                  <code>{item.title || item.chapterId}</code>
                  {item.revision > 0 && <span>修订 {item.revision}</span>}
                </div>
                {item.detail && <p className="archive-preview">{item.detail}</p>}
              </li>)}
            </ul>}
          </div>}

          {syncStatus && syncStatus.openConflicts.length > 0 && (
            <div className="sync-conflicts" aria-label="未解决的同步冲突">
              <label className="form-label">未解决的同步冲突（{syncStatus.openConflicts.length}）</label>
              <ul className="archive-list">
                {syncStatus.openConflicts.map((conflict) => <li key={conflict.conflictId}>
                  <div className="archive-row">
                    <strong>{conflict.chapterTitle || conflict.chapterId}</strong>
                    <span>
                      {conflict.remoteDeviceName ? `云端来自 ${conflict.remoteDeviceName}` : "云端版本"}
                      {` · 云端修订 ${conflict.remoteRevision}`}
                    </span>
                  </div>
                  <p className="archive-preview">
                    本地 {conflict.localHash.slice(0, 8) || "—"} · 云端 {conflict.remoteHash.slice(0, 8) || "—"}
                  </p>
                  {confirming?.conflictId === conflict.conflictId ? <>
                    <p className="s1-hint">
                      {confirming.resolution === "keep_local"
                        ? "将以本地版本覆盖云端章节文件；两侧旧版本仍保留在冲突副本中。"
                        : "将以云端版本覆盖本地章节；本地旧版本仍保留在冲突副本中。"}
                    </p>
                    <div className="s1-actions">
                      <button type="button" className="primary-button" disabled={busy || readOnly}
                        onClick={() => void applyResolve(conflict.conflictId, confirming.resolution)}>
                        {confirming.resolution === "keep_local" ? "确认以本地为准" : "确认以云端为准"}
                      </button>
                      <button type="button" className="secondary-button" disabled={busy}
                        onClick={() => setConfirming(null)}>取消</button>
                    </div>
                  </> : <div className="s1-actions">
                    <button type="button" className="secondary-button" disabled={busy || readOnly}
                      onClick={() => setConfirming({ conflictId: conflict.conflictId, resolution: "keep_local" })}>以本地为准</button>
                    <button type="button" className="secondary-button" disabled={busy || readOnly}
                      onClick={() => setConfirming({ conflictId: conflict.conflictId, resolution: "keep_remote" })}>以云端为准</button>
                  </div>}
                </li>)}
              </ul>
              <p className="s1-hint">处理冲突前该章节会跳过同步；两侧旧版本可在「数据与回看」的冲突副本中查看。</p>
            </div>
          )}
          {syncNotice && <p className="s1-hint" role="status">{syncNotice}</p>}
          {syncError && <p className="s1-error" role="alert">{syncError}</p>}
        </>}

        {notice && <p className="s1-hint" role="status">{notice}</p>}
        {error && <p className="s1-error" role="alert">{error}</p>}
      </div>
    </ModalWindow>
  );
}
