interface UndoToastProps {
  message: string;
  busy?: boolean;
  /** Accessible label for the undo button; defaults to the visible text. */
  undoLabel?: string;
  onUndo: () => void;
  onDismiss: () => void;
  inline?: boolean;
}

/** Short-lived operation-level undo banner shared by catalog, bible and foreshadow panels. */
export function UndoToast({
  message, busy = false, undoLabel = "撤销", onUndo, onDismiss, inline = false,
}: UndoToastProps) {
  return (
    <div className={`undo-toast${inline ? " is-inline" : ""}`} role="status" aria-live="polite">
      <span>{message}</span>
      <button type="button" className="undo-toast-action" aria-label={undoLabel}
        disabled={busy} onClick={onUndo}>{busy ? "处理中…" : undoLabel}</button>
      <button type="button" className="selection-bar-close" aria-label="关闭撤销提示"
        disabled={busy} onClick={onDismiss}>×</button>
    </div>
  );
}