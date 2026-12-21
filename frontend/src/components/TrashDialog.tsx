import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { TrashEntry, TrashRestoreResult } from "../types";
import { ModalWindow } from "./ModalWindow";

interface TrashDialogProps {
  open: boolean;
  api: WorkbenchApi;
  onClose: () => void;
  /** Called after a successful restore so the caller can refresh shelf / project state. */
  onRestored?: (result: TrashRestoreResult) => void | Promise<void>;
}

/**
 * P2-9: local recycle bin for deleted chapters and whole works.
 * Restore puts the chapter (Markdown + card + provenance) or work directory back;
 * permanent deletion always needs a second explicit click.
 */
export function TrashDialog({ open, api, onClose, onRestored }: TrashDialogProps) {
  const [entries, setEntries] = useState<TrashEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [confirmId, setConfirmId] = useState("");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const list = await api.listTrash();
      setEntries([...list].sort((a, b) => b.deletedAt.localeCompare(a.deletedAt)));
    } catch (err) {
      setError(messageOf(err, "回收站读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    if (!open) return;
    setConfirmId("");
    setStatus("");
    void load();
  }, [open, load]);

  const restore = async (entry: TrashEntry) => {
    if (busyId) return;
    setBusyId(entry.trashId);
    setError("");
    setStatus("");
    setConfirmId("");
    try {
      const result = await api.restoreTrash(entry.trashId);
      setEntries((items) => items.filter((item) => item.trashId !== entry.trashId));
      setStatus(result.message || `已恢复「${entry.title}」`);
      await onRestored?.(result);
    } catch (err) {
      setError(messageOf(err, "恢复失败：目标位置可能已有同名文件或书库目录不可写。"));
    } finally {
      setBusyId("");
    }
  };

  const remove = async (entry: TrashEntry) => {
    if (busyId) return;
    if (confirmId !== entry.trashId) {
      setConfirmId(entry.trashId);
      setError("");
      return;
    }
    setBusyId(entry.trashId);
    setError("");
    setStatus("");
    try {
      await api.deleteTrashPermanent(entry.trashId);
      setEntries((items) => items.filter((item) => item.trashId !== entry.trashId));
      setConfirmId("");
      setStatus(`已彻底删除「${entry.title}」，无法恢复`);
    } catch (err) {
      setError(messageOf(err, "彻底删除失败，请稍后重试。"));
    } finally {
      setBusyId("");
    }
  };

  if (!open) return null;

  return (
    <ModalWindow label="回收站" title="回收站" panelClassName="trash-panel" onClose={onClose}>
      <div className="s1-section trash-dialog">
        <p className="s1-hint">
          删除的章节和整本作品会先移到这里，可随时恢复。回收站保存在本机应用数据目录，不随书库备份带出；
          彻底删除后无法找回。
        </p>
        {error && <p className="s1-error" role="alert">{error}</p>}
        {status && <p className="library-status" role="status">{status}</p>}
        {loading && entries.length === 0 && <p className="s1-empty">正在读取回收站…</p>}
        {!loading && entries.length === 0 && (
          <p className="s1-empty">回收站是空的。删除章节或作品后会出现在这里。</p>
        )}
        {entries.length > 0 && (
          <ul className="trash-list" aria-label="回收站条目">
            {entries.map((entry) => {
              const busy = busyId === entry.trashId;
              const confirming = confirmId === entry.trashId;
              return (
                <li key={entry.trashId} className="trash-item">
                  <div className="trash-item-main">
                    <p>
                      <span className={`trash-kind is-${entry.kind}`}>{entry.kind === "project" ? "作品" : "章节"}</span>
                      <strong>{entry.title}</strong>
                    </p>
                    <p className="trash-item-meta">
                      {entry.kind === "chapter" ? `所属作品：${entry.projectName}` : entry.root}
                      {entry.detail ? ` · ${entry.detail}` : ""}
                      {entry.deletedAt ? ` · 删除于 ${formatTime(entry.deletedAt)}` : ""}
                    </p>
                  </div>
                  <div className="trash-item-actions">
                    <button type="button" className="secondary-button" disabled={busy}
                      onClick={() => void restore(entry)}>
                      {busy && !confirming ? "恢复中…" : "恢复"}
                    </button>
                    {confirming ? (
                      <>
                        <button type="button" className="danger-button" disabled={busy}
                          onClick={() => void remove(entry)}>
                          {busy ? "删除中…" : "确认彻底删除"}
                        </button>
                        <button type="button" className="link-button" disabled={busy}
                          onClick={() => setConfirmId("")}>取消</button>
                      </>
                    ) : (
                      <button type="button" className="link-button" disabled={busy}
                        onClick={() => void remove(entry)}>彻底删除</button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={() => void load()} disabled={loading}>刷新</button>
          <button type="button" className="primary-button" onClick={onClose}>关闭</button>
        </div>
      </div>
    </ModalWindow>
  );
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}