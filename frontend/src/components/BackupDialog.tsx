import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { joinPath, sanitizeFilename } from "../lib/path";
import type { BackupResult, BackupStatus, Project, RestoreResult } from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";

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
  onBackupCreated?: () => void;
}

/** Format a backup timestamp as a compact local date and time. */
function formatBackupTime(iso: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

/** Human label for a detected fault-domain relationship. */
function faultDomainLabel(domain: BackupResult["faultDomain"]): string {
  if (domain === "independent-disk") return "独立故障域已验证";
  if (domain === "same-disk") return "同一物理磁盘的不同分区";
  if (domain === "same-volume") return "仅同盘快照";
  return "故障域未验证";
}

/** Two-line explanation of whether a backup survives one disk failure. */
function faultDomainNotes(result: BackupResult): [string, string] {
  if (result.faultDomain === "independent-disk" && result.independentFaultDomain) {
    return ["独立故障域已验证（不同物理磁盘）", "磁盘故障 RPO 已验证"];
  }
  const domainText = result.faultDomain === "same-disk"
    ? "备份与书库在同一物理磁盘的不同分区，不能抵御整盘故障"
    : result.faultDomain === "same-volume"
      ? "仅同盘快照，不能抵御整盘故障"
      : "备份故障域未验证，不能确认可抵御整盘故障";
  return [domainText, "磁盘故障 RPO 未达标，请配置并验证独立备份目标"];
}

/** Modal for creating full backups and restoring them into a brand-new directory. */
export function BackupDialog({ open, onClose, project, api, selectDirectory, prepareBackup, onOpenRestored, onBackupCreated }: BackupDialogProps) {
  const [mode, setMode] = useState<Mode>("create");
  if (!open) return null;
  return (
    <ModalWindow label="备份与恢复" title="备份与恢复" onClose={onClose}>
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
          ? <CreateBackupPanel project={project} api={api} selectDirectory={selectDirectory}
              prepareBackup={prepareBackup} onBackupCreated={onBackupCreated} />
          : <RestoreBackupPanel project={project} api={api} selectDirectory={selectDirectory} onOpenRestored={onOpenRestored} />}
    </ModalWindow>
  );
}

const EMPTY_BACKUP_STATUS: BackupStatus = {
  lastSuccessAt: null, lastBackupId: null, lastKind: null, lastTarget: null, targets: [],
  faultDomain: null, independentFaultDomain: false, rpoVerified: false,
  autoEnabled: false, autoDir: null, autoKeep: 5, lastAutoDate: null, lastAutoError: "",
};

/** Create a full backup into a user-selected target directory or configure daily auto backup. */
function CreateBackupPanel({ project, api, selectDirectory, prepareBackup, onBackupCreated }: {
  project: Project; api: WorkbenchApi; selectDirectory: () => Promise<string | null>;
  prepareBackup: () => Promise<boolean>; onBackupCreated?: () => void;
}) {
  const [target, setTarget] = useState("");
  const [result, setResult] = useState<BackupResult | null>(null);
  const [status, setStatus] = useState<BackupStatus | null>(null);
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [autoDir, setAutoDir] = useState("");
  const [autoKeep, setAutoKeep] = useState(5);
  const [savingAuto, setSavingAuto] = useState(false);
  const [autoFeedback, setAutoFeedback] = useState<Feedback>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<Feedback>(null);

  useEffect(() => {
    let active = true;
    void api.getBackupStatus(project.projectId).then((next) => {
      if (!active) return;
      setStatus(next);
      setAutoEnabled(Boolean(next.autoEnabled));
      setAutoDir(next.autoDir ?? "");
      setAutoKeep(next.autoKeep ?? 5);
    }).catch(() => { /* 上次成功时间只是辅助信息，读取失败不阻塞备份 */ });
    return () => { active = false; };
  }, [api, project.projectId]);

  const pickTarget = async () => {
    const directory = await selectDirectory();
    if (directory) { setTarget(directory); setResult(null); setFeedback(null); }
  };

  const pickAutoDir = async () => {
    const directory = await selectDirectory();
    if (directory) { setAutoDir(directory); setAutoFeedback(null); }
  };

  const saveAutoSettings = async () => {
    if (savingAuto || busy) return;
    if (autoEnabled && !autoDir) {
      setAutoFeedback({ tone: "error", text: "启用自动备份前请选择备份目录。" });
      return;
    }
    setSavingAuto(true);
    setAutoFeedback(null);
    try {
      let grantToken: string | undefined;
      if (autoEnabled) {
        const grant = await api.issueGrant(project.projectId, "backup", autoDir);
        grantToken = grant.token;
      }
      const next = await api.updateBackupSettings(project.projectId, {
        autoEnabled,
        autoDir: autoDir || null,
        autoKeep: Math.max(1, Math.min(30, Number(autoKeep) || 5)),
        ...(grantToken ? { oneTimeGrant: grantToken } : {}),
      });
      setStatus(next);
      setAutoFeedback({
        tone: "success",
        text: autoEnabled
          ? `已开启：每天首次打开时自动备份到「${joinPath(autoDir, "拾墨自动备份")}」，保留最近 ${next.autoKeep ?? autoKeep} 份。`
          : "已关闭每日自动备份。",
      });
      onBackupCreated?.();
    } catch (error) {
      const forbidden = error instanceof ApiError && error.status === 403;
      setAutoFeedback({
        tone: "error",
        text: forbidden ? "备份目录与书库重叠或授权无效，请重新选择目录。" : "自动备份设置保存失败，请稍后重试。",
      });
    } finally {
      setSavingAuto(false);
    }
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
      setStatus((previous) => ({
        ...(previous ?? EMPTY_BACKUP_STATUS),
        lastSuccessAt: backup.timestamp, lastBackupId: backup.backupId, lastKind: backup.kind,
        lastTarget: backup.target, targets: [backup.target], faultDomain: backup.faultDomain,
        independentFaultDomain: backup.independentFaultDomain, rpoVerified: backup.rpoVerified,
      }));
      setFeedback({ tone: "success", text: `已创建备份（${backup.fileCount} 个文件）。` });
      onBackupCreated?.();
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
      <p className="mt-2 text-[12px] leading-4 text-muted">创建前会保存当前章节。备份包含已落盘的正文、配置、素材和恢复日志，不包含仍在输入法组词中的内容。</p>
      <p className="mt-2 text-[12px] leading-4 text-muted">
        {status?.lastSuccessAt
          ? <>上次成功备份：{formatBackupTime(status.lastSuccessAt)}
              {status.lastTarget && ` · ${status.lastTarget}`}
              {status.faultDomain && ` · ${faultDomainLabel(status.faultDomain)}`}</>
          : "还没有成功备份记录。"}
      </p>
      {result && (() => {
        const [domainText, rpoText] = faultDomainNotes(result);
        return (
          <p className="mt-3 text-[13px] leading-5 text-muted">
            备份编号：<span className="text-ink">{result.backupId}</span>
            <br />时间：{formatBackupTime(result.timestamp)}
            <br />{domainText}
            <br />{rpoText}
          </p>
        );
      })()}
      {feedback && <p className={`modal-feedback ${feedback.tone === "error" ? "is-error" : "is-success"}`}>{feedback.text}</p>}
      <div className="modal-actions">
        <button type="button" className="primary-button" disabled={busy} onClick={runCreate}>
          {busy ? "备份中…" : "创建备份"}
        </button>
      </div>

      <section className="mt-5 border-t border-line pt-4" aria-label="每日自动备份设置">
        <h4 className="text-xs font-semibold text-ink">每日自动备份</h4>
        <p className="mt-1 text-[12px] leading-4 text-muted">
          开启后，每天首次打开作品时自动创建一份全量备份并只保留最近几份，无需手动点击。
        </p>
        <label className="s1-consent mt-2">
          <input type="checkbox" aria-label="每日首次打开自动备份"
            checked={autoEnabled} disabled={savingAuto && busy}
            onChange={(event) => { setAutoEnabled(event.target.checked); setAutoFeedback(null); }} />
          每天首次打开作品时自动备份
        </label>
        {autoEnabled && (
          <>
            <label className="form-label">自动备份目录</label>
            <button type="button" className="directory-field" onClick={pickAutoDir} disabled={savingAuto || busy}>
              <Icon name="folder" />
              <span>{autoDir || "点击选择自动备份存放目录…"}</span>
              <span className="directory-action">选择</span>
            </button>
            <p className="mt-1 text-[12px] leading-4 text-muted">
              实际保存位置：{autoDir ? joinPath(autoDir, "拾墨自动备份") : "（选择目录后显示）"}
            </p>
            <label className="form-label" htmlFor="auto-backup-keep">保留最近份数</label>
            <input id="auto-backup-keep" className="form-input" type="number" min={1} max={30}
              aria-label="自动备份保留份数" value={autoKeep}
              onChange={(event) => setAutoKeep(Number(event.target.value))}
              disabled={savingAuto || busy} />
          </>
        )}
        {status?.lastAutoDate && (
          <p className="mt-2 text-[12px] leading-4 text-muted">上次自动备份日期：{status.lastAutoDate}</p>
        )}
        {status?.lastAutoError && (
          <p className="mt-1 text-[12px] leading-4 text-accent">上次自动备份失败：{status.lastAutoError}</p>
        )}
        {autoFeedback && (
          <p className={`modal-feedback ${autoFeedback.tone === "error" ? "is-error" : "is-success"}`}>
            {autoFeedback.text}
          </p>
        )}
        <div className="mt-2 flex justify-end">
          <button type="button" className="secondary-button h-8 px-3 text-[13px]"
            disabled={savingAuto || busy} onClick={() => void saveAutoSettings()}>
            {savingAuto ? "保存中…" : "保存自动备份设置"}
          </button>
        </div>
      </section>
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
      {target && <button type="button" className="secondary-button mt-2 h-8 text-[13px]" onClick={loadBackups} disabled={busy}>读取备份列表</button>}
      {backups.length > 0 && (
        <div className="mt-2 max-h-36 space-y-1 overflow-auto pr-1">
          {backups.map((backup) => (
            <label key={backup.backupId} className="chapter-pick">
              <input type="radio" name="backup" checked={selected === backup.backupId}
                onChange={() => { setSelected(backup.backupId); setRestoredResult(null); }} />
              <span className="min-w-0 flex-1 truncate">{backup.backupId}</span>
              <span className="text-[12px] text-muted">{formatBackupTime(backup.timestamp)} · {backup.fileCount} 文件</span>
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
