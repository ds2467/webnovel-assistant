import { useState } from "react";
import type { SaveStatus } from "../editor/useChapterEditor";
import { Icon } from "./Icon";

interface EditorNoticeProps {
  status: SaveStatus;
  message: string;
  title?: string;
  onRetry: () => void;
  onAdoptRecovery: () => void;
  onDisposeRecovery?: () => void;
}

const ALERT_STATUSES: SaveStatus[] = [
  "offline", "conflict", "readonly", "recovery", "recovery-invalid", "error",
];

/** Show blocking recovery and conflict states without hiding the user's draft. */
export function EditorNotice({
  status, message, title, onRetry, onAdoptRecovery, onDisposeRecovery,
}: EditorNoticeProps) {
  const [confirming, setConfirming] = useState(false);
  if (!ALERT_STATUSES.includes(status)) return null;
  const fallbackTitle = status === "recovery" ? "待恢复版本已锁定正文"
    : status === "recovery-invalid" ? "恢复数据需人工处置"
    : status === "conflict" ? "不会覆盖其他版本"
    : status === "readonly" ? "项目当前只读"
    : status === "offline" ? "自动写入已暂停" : "本次写入未完成";
  const canDispose = status === "recovery-invalid" && Boolean(onDisposeRecovery);

  return <div role="alert" className={`editor-notice notice-${status}`}>
    <Icon name="alert" className="mt-0.5 h-5 w-5 shrink-0" />
    <div className="flex-1"><strong>{title || fallbackTitle}</strong>
      <p>{message || "检测到尚未接管的恢复版本。为避免覆盖，当前章节已设为只读。"}</p>
      {canDispose && confirming && (
        <p className="notice-confirm-hint">将以磁盘正文为准，损坏的恢复日志会被移入隔离目录保留，不直接删除。</p>
      )}
    </div>
    {status === "offline" && <button type="button" onClick={onRetry}><Icon name="retry" />重试</button>}
    {status === "recovery" && <button type="button" onClick={onAdoptRecovery}>
      <Icon name="recovery" />恢复接管</button>}
    {canDispose && !confirming && <button type="button" onClick={() => setConfirming(true)}>
      <Icon name="recovery" />处置恢复数据</button>}
    {canDispose && confirming && <span className="flex gap-2">
      <button type="button" onClick={() => { setConfirming(false); onDisposeRecovery?.(); }}>
        确认丢弃并解锁</button>
      <button type="button" onClick={() => setConfirming(false)}>取消</button>
    </span>}
  </div>;
}
