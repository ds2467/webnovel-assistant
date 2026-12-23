import { useState } from "react";
import type { Snapshot } from "../types";
import { Icon } from "./Icon";

interface SnapshotPanelProps {
  snapshots: Snapshot[];
  loading: boolean;
  error?: string;
  rollbackDisabled: boolean;
  readOnly?: boolean;
  /** Optional controlled open state (used when opening from the collapsed rail). */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  onCreate: (reason: string) => void;
  onRollback: (snapshotId: string) => void;
  onRename?: (snapshotId: string, name: string) => void;
  onCompare?: (snapshotId: string) => void;
}

/** Collapsible snapshot manager: create, list, and roll back with confirmation. */
export function SnapshotPanel({
  snapshots, loading, error, rollbackDisabled, readOnly = false,
  open: controlledOpen, onOpenChange, onCreate, onRollback, onRename, onCompare,
}: SnapshotPanelProps) {
  const [innerOpen, setInnerOpen] = useState(false);
  const open = controlledOpen ?? innerOpen;
  const setOpen = (next: boolean) => {
    if (onOpenChange) onOpenChange(next);
    else setInnerOpen(next);
  };
  const [reason, setReason] = useState("");
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [nameDraft, setNameDraft] = useState("");

  const submit = () => {
    const trimmed = reason.trim();
    if (!trimmed || loading || readOnly) return;
    onCreate(trimmed);
    setReason("");
  };

  const startRename = (snapshot: Snapshot) => {
    setConfirmingId(null);
    setRenamingId(snapshot.snapshotId);
    setNameDraft(snapshot.name || snapshot.reason || "");
  };

  const submitRename = (snapshotId: string) => {
    const trimmed = nameDraft.trim();
    if (!trimmed || !onRename || loading || readOnly) return;
    onRename(snapshotId, trimmed);
    setRenamingId(null);
    setNameDraft("");
  };

  if (!open) {
    return <button type="button" className="future-action is-active" onClick={() => setOpen(true)}>
      <Icon name="snapshot" /><span>版本快照<small>{snapshots.length} 个</small></span><em>点击管理</em></button>;
  }

  return <section className="snapshot-panel">
    <div className="flex items-center justify-between">
      <p className="section-kicker !mb-0">版本快照</p>
      <button type="button" className="text-muted hover:text-ink" onClick={() => setOpen(false)} aria-label="收起快照">收起</button>
    </div>
    <div className="mt-2 flex gap-2">
      <input className="snapshot-input flex-1" placeholder="快照说明（如：第三章定稿）"
        value={reason} onChange={(event) => setReason(event.target.value)}
        onKeyDown={(event) => { if (event.key === "Enter") submit(); }} />
      <button type="button" className="primary-button h-9 px-3 text-xs" disabled={loading || readOnly || !reason.trim()}
        onClick={submit}>{loading ? "处理中" : "创建"}</button>
    </div>
    {error && <p className="mt-2 text-[12px] text-accent">{error}</p>}
    <ul className="mt-3 space-y-1">
      {snapshots.length === 0 && !loading && (
        <li className="rounded border border-dashed border-line px-3 py-4 text-center text-[12px] text-muted">
          暂无快照，创建第一个版本节点。</li>
      )}
      {snapshots.map((snapshot) => (
        <li key={snapshot.snapshotId} className="snapshot-item">
          {renamingId === snapshot.snapshotId ? (
            <form className="snapshot-rename-form flex-1" onSubmit={(event) => {
              event.preventDefault();
              submitRename(snapshot.snapshotId);
            }}>
              <input className="snapshot-input" aria-label="快照名称" autoFocus maxLength={100}
                value={nameDraft} onChange={(event) => setNameDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") { setRenamingId(null); setNameDraft(""); }
                }} />
              <div className="flex gap-1">
                <button type="submit" className="primary-button h-7 px-2 text-[12px]"
                  disabled={loading || readOnly || !nameDraft.trim()}>保存名称</button>
                <button type="button" className="secondary-button h-7 px-2 text-[12px]"
                  onClick={() => { setRenamingId(null); setNameDraft(""); }}>取消</button>
              </div>
            </form>
          ) : (
            <>
              <div className="flex-1 min-w-0">
                <p className="truncate text-[13px] text-ink" title={snapshot.name || snapshot.reason || "未命名快照"}>
                  {snapshot.name || snapshot.reason || "未命名快照"}</p>
                <p className="text-[12px] text-muted">{formatTime(snapshot.timestamp)}</p>
              </div>
              <div className="snapshot-actions flex flex-wrap justify-end gap-1">
                {onCompare && (
                  <button type="button" className="secondary-button h-7 px-2 text-[12px]"
                    title="与当前已保存版本对比" onClick={() => onCompare(snapshot.snapshotId)}>对比当前</button>
                )}
                {onRename && (
                  <button type="button" className="secondary-button h-7 px-2 text-[12px]"
                    disabled={loading || readOnly} title={readOnly ? "只读项目不能修改快照名称" : "重命名这个快照"}
                    onClick={() => startRename(snapshot)}>命名</button>
                )}
              </div>
            </>
          )}
          {confirmingId === snapshot.snapshotId ? (
            <div className="flex gap-1">
              <button type="button" className="primary-button h-7 px-2 text-[12px]" disabled={rollbackDisabled || loading}
                onClick={() => { onRollback(snapshot.snapshotId); setConfirmingId(null); }}>确认回滚</button>
              <button type="button" className="secondary-button h-7 px-2 text-[12px]"
                onClick={() => setConfirmingId(null)}>取消</button>
            </div>
          ) : (
            <button type="button" className="secondary-button h-7 px-2 text-[12px]"
              disabled={rollbackDisabled} title={rollbackDisabled ? "请先保存或处理冲突后再回滚" : "回滚到该快照"}
              onClick={() => setConfirmingId(snapshot.snapshotId)}>回滚</button>
          )}
        </li>
      ))}
    </ul>
  </section>;
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.getMonth() + 1}/${date.getDate()} ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}
