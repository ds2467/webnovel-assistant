import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { CloudSyncStatus, Project, RestoreResult } from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";

interface CloudSyncDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  selectDirectory: () => Promise<string | null>;
  prepareBackup: () => Promise<boolean>;
  onOpenRestored?: (destination: string) => Promise<boolean>;
}

/** Cloud-drive folder sync: immutable backup push + verified restore into a new root. */
export function CloudSyncDialog({
  open, onClose, project, api, selectDirectory, prepareBackup, onOpenRestored,
}: CloudSyncDialogProps) {
  const [status, setStatus] = useState<CloudSyncStatus | null>(null);
  const [directory, setDirectory] = useState("");
  const [destination, setDestination] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [restored, setRestored] = useState<RestoreResult | null>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setError(""); setNotice(""); setRestored(null);
    api.getCloudSyncStatus(project.projectId).then((next) => {
      if (!alive) return;
      setStatus(next);
      setDirectory(next.directory ?? "");
    }).catch((err) => { if (alive) setError(messageOf(err, "云同步状态读取失败。")); });
    return () => { alive = false; };
  }, [api, open, project.projectId]);

  if (!open) return null;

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
        {notice && <p className="s1-hint" role="status">{notice}</p>}
        {error && <p className="s1-error" role="alert">{error}</p>}
      </div>
    </ModalWindow>
  );
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}