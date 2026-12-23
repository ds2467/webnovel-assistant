import { useEffect, useState } from "react";
import type { SaveStatus } from "../editor/useChapterEditor";
import { Icon } from "./Icon";

export type ConflictChoice = "keep_disk" | "keep_memory";

interface EditorNoticeProps {
  status: SaveStatus;
  message: string;
  title?: string;
  busy?: boolean;
  onRetry: () => void;
  onAdoptRecovery: () => void;
  onDisposeRecovery?: () => void;
  /** Resolve a chapter frozen by an external change; never silently. */
  onResolveConflict?: (choice: ConflictChoice) => void;
  /** Open the archived-copies panel so the author can read both versions. */
  onOpenArchive?: () => void;
}

const ALERT_STATUSES: SaveStatus[] = [
  "offline", "conflict", "readonly", "recovery", "recovery-invalid", "error",
];

/** Show blocking recovery and conflict states with an explicit way out. */
export function EditorNotice({
  status, message, title, busy = false, onRetry, onAdoptRecovery,
  onDisposeRecovery, onResolveConflict, onOpenArchive,
}: EditorNoticeProps) {
  const [confirming, setConfirming] = useState(false);
  const [choice, setChoice] = useState<ConflictChoice | null>(null);

  // A resolved conflict reloads the chapter; never leave a stale confirm open.
  useEffect(() => {
    if (status !== "conflict") { setChoice(null); setConfirming(false); }
  }, [status]);

  if (!ALERT_STATUSES.includes(status)) return null;
  const fallbackTitle = status === "recovery" ? "待恢复版本已锁定正文"
    : status === "recovery-invalid" ? "恢复数据需人工处置"
    : status === "conflict" ? "不会悄悄覆盖任何一版"
    : status === "readonly" ? "项目当前只读"
    : status === "offline" ? "自动写入已暂停" : "本次写入未完成";
  const canDispose = status === "recovery-invalid" && Boolean(onDisposeRecovery);
  const canResolve = status === "conflict" && Boolean(onResolveConflict);

  return <div role="alert" className={`editor-notice notice-${status}`}>
    <Icon name="alert" className="mt-0.5 h-5 w-5 shrink-0" />
    <div className="flex-1"><strong>{title || fallbackTitle}</strong>
      <p>{message || "检测到尚未接管的恢复版本。为避免覆盖，当前章节已设为只读。"}</p>
      {canDispose && confirming && (
        <p className="notice-confirm-hint">将以磁盘正文为准，损坏的恢复日志会被移入隔离目录保留，不直接删除。</p>
      )}
      {choice === "keep_disk" && (
        <p className="notice-confirm-hint">将以磁盘上的当前正文为准；你这一版会完整留档到冲突区，随时可以打开找回。</p>
      )}
      {choice === "keep_memory" && (
        <p className="notice-confirm-hint">会把编辑器里的这一版写入书库；磁盘上的当前版本会先另存为冲突副本，不会丢。</p>
      )}
    </div>
    {["offline", "error"].includes(status)
      && <button type="button" onClick={onRetry}><Icon name="retry" />重试</button>}
    {status === "recovery" && <button type="button" onClick={onAdoptRecovery}>
      <Icon name="recovery" />恢复接管</button>}
    {canDispose && !confirming && <button type="button" onClick={() => setConfirming(true)}>
      <Icon name="recovery" />处置恢复数据</button>}
    {canDispose && confirming && <span className="flex gap-2">
      <button type="button" onClick={() => { setConfirming(false); onDisposeRecovery?.(); }}>
        确认丢弃并解锁</button>
      <button type="button" onClick={() => setConfirming(false)}>取消</button>
    </span>}
    {canResolve && !choice && <span className="flex flex-wrap items-center gap-2">
      <button type="button" disabled={busy} onClick={() => setChoice("keep_disk")}>
        <Icon name="recovery" />以磁盘为准</button>
      <button type="button" disabled={busy} onClick={() => setChoice("keep_memory")}>
        <Icon name="save" />用我的版本覆盖</button>
      {onOpenArchive && <button type="button" onClick={onOpenArchive}>
        <Icon name="book" />查看留档</button>}
    </span>}
    {canResolve && choice && <span className="flex flex-wrap items-center gap-2">
      {onOpenArchive && <button type="button" disabled={busy} onClick={onOpenArchive}>先看留档</button>}
      <button type="button" disabled={busy}
        onClick={() => { const picked = choice; setChoice(null); onResolveConflict?.(picked); }}>
        {choice === "keep_disk" ? "确认以磁盘为准" : "确认覆盖"}</button>
      <button type="button" disabled={busy} onClick={() => setChoice(null)}>取消</button>
    </span>}
  </div>;
}
