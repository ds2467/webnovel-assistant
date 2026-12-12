import { useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { joinPath, sanitizeFilename } from "../lib/path";
import type { BackupResult, Project, RestoreResult } from "../types";
import { Icon } from "./Icon";

type Mode = "create" | "restore";
type Feedback = { tone: "error" | "success"; text: string } | null;

interface BackupDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  selectDirectory: () => Promise<string | null>;
  prepareBackup: () => Promise<boolean>;
  onOpenRestored?: (destination: string) => Promise<boolean>;
}

/** Format a backup timestamp as a compact local date and time. */
function formatBackupTime(iso: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

/** Modal for creating full backups and restoring them into a brand-new directory. */
export function BackupDialog({ open, onClose, project, api, selectDirectory, prepareBackup, onOpenRestored }: BackupDialogProps) {
  const [mode, setMode] = useState<Mode>("create");
  if (!open) return null;
  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="备份与恢复">
      <div className="modal-panel">
        <button type="button" className="modal-close" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
        <h3 className="modal-title">备份与恢复</h3>
        <p className="modal-subtitle">把整部书库打包为不可变备份，或从备份恢复到新目录。</p>
        <div className="mt-4 flex gap-1 border-b border-line">
          {(["create", "restore"] as Mode[]).map((value) => (
            <button key={value} type="button"
              className={`px-3 py-2 text-xs ${mode === value ? "border-b-2 border-accent text-ink" : "text-muted hover:text-ink"}`}
              onClick={() => setMode(value)}>
              {value === "create" ? "创建备份" : "恢复备份"}
            </button>
          ))}
        </div>
        {mode === "create"
          ? <CreateBackupPanel project={project} api={api} selectDirectory={selectDirectory} prepareBackup={prepareBackup} />
          : <RestoreBackupPanel project={project} api={api} selectDirectory={selectDirectory} onOpenRestored={onOpenRestored} />}
      </div>
    </div>
  );
}

/** Create a full backup into a user-selected target directory. */
function CreateBackupPanel({ project, api, selectDirectory, prepareBackup }: {
  project: Project; api: WorkbenchApi; selectDirectory: () => Promise<string | null>;
  prepareBackup: () => Promise<boolean>;
}) {
  const [target, setTarget] = useState("");
  const [result, setResult] = useState<BackupResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);

  const pickTarget = async () => {
    const directory = await selectDirectory();
    if (directory) { setTarget(directory); setResult(null); setFeedback(null); }
  };

  const runCreate = async () => {
    if (!target) { setFeedback({ tone: "error", text: "请选择备份目标目录。" }); return; }
    setBusy(true);
    setFeedback(null);
    try {
      if (!await prepareBackup()) {
        setFeedback({ tone: "error", text: "当前章节尚未安全保存，未创建备份。" });
        return;
      }
      const grant = await api.issueGrant(project.projectId, "backup", target);
      const backup = await api.createBackup(project.projectId, target, grant.token);
      setResult(backup);
      setFeedback({ tone: "success", text: `已创建备份（${backup.fileCount} 个文件）。` });
    } catch (error) {
      const forbidden = error instanceof ApiError && error.status === 403;
      setFeedback({ tone: "error", text: forbidden ? "备份目录与书库重叠或无写入权限。" : "备份创建失败，请更换目录后重试。" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pt-4">
      <label className="form-label">备份目标目录</label>
      <button type="button" className="directory-field" onClick={pickTarget} disabled={busy}>
        <Icon name="folder" />
        <span>{target || "点击选择备份存放目录…"}</span>
        <span className="directory-action">选择</span>
      </button>
      <p className="mt-2 text-[10px] leading-4 text-muted">创建前会保存当前章节。备份包含已落盘的正文、配置、素材和恢复日志，不包含仍在输入法组词中的内容。</p>
      {result && (
        <p className="mt-3 text-[11px] leading-5 text-muted">
          备份编号：<span className="text-ink">{result.backupId}</span>
          <br />时间：{formatBackupTime(result.timestamp)}
          <br />{result.independentFaultDomain
            ? "独立故障域已验证"
            : result.faultDomain === "same-volume"
              ? "仅同盘快照，不能抵御整盘故障"
              : "备份故障域未验证，不能确认可抵御整盘故障"}
          <br />{result.rpoVerified
            ? "独立故障域与磁盘故障 RPO 已验证"
            : "磁盘故障 RPO 未达标，请配置并验证独立备份目标"}
        </p>
      )}
      {feedback && <p className={`modal-feedback ${feedback.tone === "error" ? "is-error" : "is-success"}`}>{feedback.text}</p>}
      <div className="modal-actions">
        <button type="button" className="primary-button" disabled={busy} onClick={runCreate}>
          {busy ? "备份中…" : "创建备份"}
        </button>
      </div>
    </div>
  );
}

/** Pick a backup from a target directory and restore it into a new destination folder. */
function RestoreBackupPanel({ project, api, selectDirectory, onOpenRestored }: {
  project: Project; api: WorkbenchApi; selectDirectory: () => Promise<string | null>;
  onOpenRestored?: (destination: string) => Promise<boolean>;
}) {
  const [target, setTarget] = useState("");
  const [backups, setBackups] = useState<BackupResult[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [parent, setParent] = useState("");
  const [folder, setFolder] = useState("恢复的书库");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [restoredResult, setRestoredResult] = useState<RestoreResult | null>(null);

  const pickTarget = async () => {
    const directory = await selectDirectory();
    if (directory) { setTarget(directory); setBackups([]); setSelected(null); setFeedback(null); setRestoredResult(null); }
  };

  const loadBackups = async () => {
    if (!target) return;
    setBusy(true);
    setFeedback(null);
    setBackups([]);
    setSelected(null);
    setRestoredResult(null);
    try {
      const grant = await api.issueGrant(project.projectId, "restore", target);
      const list = await api.listBackups(project.projectId, target, grant.token);
      setBackups(list);
      if (list.length === 0) setFeedback({ tone: "error", text: "该目录下没有可用备份。" });
    } catch {
      setFeedback({ tone: "error", text: "备份列表读取失败。" });
    } finally {
      setBusy(false);
    }
  };

  const pickParent = async () => {
    const directory = await selectDirectory();
    if (directory) { setParent(directory); setRestoredResult(null); }
  };

  const runRestore = async () => {
    if (!selected) { setFeedback({ tone: "error", text: "请选择要恢复的备份。" }); return; }
    if (!parent || !folder.trim()) { setFeedback({ tone: "error", text: "请选择恢复位置并填写新目录名。" }); return; }
    const destination = joinPath(parent, sanitizeFilename(folder));
    setBusy(true);
    setFeedback(null);
    setRestoredResult(null);
    try {
      const grant = await api.issueGrant(project.projectId, "restore", destination);
      const restored = await api.restoreBackup(project.projectId, target, selected, destination, grant.token);
      setRestoredResult(restored);
      setFeedback({ tone: "success", text: `已恢复 ${restored.fileCount} 个文件到 ${restored.destination}（校验${restored.verified ? "通过" : "失败"}）。` });
    } catch (error) {
      const conflict = error instanceof ApiError && error.status === 409;
      setFeedback({ tone: "error", text: conflict ? "恢复目录已存在或备份无效，请更换新目录。" : "恢复失败，请确认备份完整且目录可写。" });
    } finally {
      setBusy(false);
    }
  };

  const openRestored = async () => {
    if (!restoredResult || !onOpenRestored || busy) return;
    setBusy(true);
    setFeedback(null);
    try {
      if (!await onOpenRestored(restoredResult.destination)) {
        setFeedback({ tone: "error", text: "恢复副本已生成，但当前章节未保存或副本未能打开。" });
      }
    } catch {
      setFeedback({ tone: "error", text: "恢复副本已生成，但打开失败，请从打开作品页面重试。" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pt-4">
      <label className="form-label">备份所在目录</label>
      <button type="button" className="directory-field" onClick={pickTarget} disabled={busy}>
        <Icon name="folder" />
        <span>{target || "点击选择备份所在目录…"}</span>
        <span className="directory-action">选择</span>
      </button>
      {target && <button type="button" className="secondary-button mt-2 h-8 text-[11px]" onClick={loadBackups} disabled={busy}>读取备份列表</button>}
      {backups.length > 0 && (
        <div className="mt-2 max-h-36 space-y-1 overflow-auto pr-1">
          {backups.map((backup) => (
            <label key={backup.backupId} className="chapter-pick">
              <input type="radio" name="backup" checked={selected === backup.backupId}
                onChange={() => { setSelected(backup.backupId); setRestoredResult(null); }} />
              <span className="min-w-0 flex-1 truncate">{backup.backupId}</span>
              <span className="text-[10px] text-muted">{formatBackupTime(backup.timestamp)} · {backup.fileCount} 文件</span>
            </label>
          ))}
        </div>
      )}
      <label className="form-label">恢复到（新目录）</label>
      <button type="button" className="directory-field" onClick={pickParent} disabled={busy}>
        <Icon name="folder" />
        <span>{parent || "点击选择恢复位置的父目录…"}</span>
        <span className="directory-action">选择</span>
      </button>
      <label className="form-label" htmlFor="restore-folder">新目录名</label>
      <input id="restore-folder" className="form-input" value={folder}
        onChange={(event) => { setFolder(sanitizeFilename(event.target.value)); setRestoredResult(null); }} />
      {feedback && <p className={`modal-feedback ${feedback.tone === "error" ? "is-error" : "is-success"}`}>{feedback.text}</p>}
      <div className="modal-actions">
        {restoredResult && onOpenRestored && (
          <button type="button" className="secondary-button" disabled={busy} onClick={openRestored}>打开恢复副本</button>
        )}
        <button type="button" className="primary-button" disabled={busy} onClick={runRestore}>
          {busy ? "恢复中…" : "恢复备份"}
        </button>
      </div>
    </div>
  );
}
