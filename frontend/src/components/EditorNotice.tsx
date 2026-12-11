import type { SaveStatus } from "../editor/useChapterEditor";
import { Icon } from "./Icon";

interface EditorNoticeProps {
  status: SaveStatus;
  message: string;
  onRetry: () => void;
  onAdoptRecovery: () => void;
}

/** Show blocking recovery and conflict states without hiding the user's draft. */
export function EditorNotice({ status, message, onRetry, onAdoptRecovery }: EditorNoticeProps) {
  if (!["offline", "conflict", "recovery", "error"].includes(status)) return null;
  const title = status === "recovery" ? "待恢复版本已锁定正文"
    : status === "conflict" ? "不会覆盖其他版本"
    : status === "offline" ? "自动写入已暂停" : "本次写入未完成";
  return <div role="alert" className={`editor-notice notice-${status}`}>
    <Icon name="alert" className="mt-0.5 h-5 w-5 shrink-0" />
    <div className="flex-1"><strong>{title}</strong>
      <p>{message || "检测到尚未接管的恢复版本。为避免覆盖，当前章节已设为只读。"}</p></div>
    {status === "offline" && <button type="button" onClick={onRetry}><Icon name="retry" />重试</button>}
    {status === "recovery" && <button type="button" onClick={onAdoptRecovery}>
      <Icon name="recovery" />恢复接管</button>}
  </div>;
}
