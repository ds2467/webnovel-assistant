import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ConflictCopy, ConflictCopyContent, Project, QuarantineItem,
} from "../types";
import { Icon } from "./Icon";

interface ArchivePanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  /** Highlight artifacts that belong to the chapter the author came from. */
  focusChapterId?: string | null;
}

const CONFLICT_CONFIRMATION = "确认清理冲突副本";
const QUARANTINE_CONFIRMATION = "确认清理隔离区";

function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function formatTime(iso: string): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
}

/**
 * Make conflict copies and quarantined logs visible and disposable.
 *
 * Both kinds of artifact are the only surviving record of a write that could
 * not proceed: without this surface the author could neither read them nor
 * reclaim the disk space, and the health warning about them pointed at nothing.
 */
export function ArchivePanel({ open, onClose, project, api, focusChapterId }: ArchivePanelProps) {
  const [copies, setCopies] = useState<ConflictCopy[]>([]);
  const [quarantine, setQuarantine] = useState<QuarantineItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [viewing, setViewing] = useState<ConflictCopyContent | null>(null);
  const [confirming, setConfirming] = useState<string>("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [nextCopies, nextQuarantine] = await Promise.all([
        api.listConflictCopies(project.projectId),
        api.listQuarantine(project.projectId),
      ]);
      setCopies(nextCopies);
      setQuarantine(nextQuarantine);
    } catch {
      setError("留档目录读取失败，请确认本地服务仍在运行。");
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (!open) { setViewing(null); setConfirming(""); setNote(""); return; }
    void load();
  }, [open, load]);

  if (!open) return null;

  const preview = async (name: string) => {
    setBusy(true);
    setError("");
    try {
      setViewing(await api.readConflictCopy(project.projectId, name));
    } catch {
      setError("这条留档读取失败，可能已被其他程序清理。");
    } finally {
      setBusy(false);
    }
  };

  const removeCopy = async (name: string) => {
    setBusy(true);
    setError("");
    try {
      await api.disposeConflictCopies(project.projectId, CONFLICT_CONFIRMATION, [name]);
      if (viewing?.name === name) setViewing(null);
      setNote("已清理 1 条留档。");
      await load();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "留档清理失败，请重试。");
    } finally {
      setBusy(false);
      setConfirming("");
    }
  };

  const removeQuarantine = async (folder: string) => {
    setBusy(true);
    setError("");
    try {
      await api.disposeQuarantine(project.projectId, QUARANTINE_CONFIRMATION, [folder]);
      setNote("已清理 1 组隔离留档。");
      await load();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "隔离区清理失败，请重试。");
    } finally {
      setBusy(false);
      setConfirming("");
    }
  };

  const copyText = async () => {
    if (!viewing?.body) return;
    try {
      await navigator.clipboard.writeText(viewing.body);
      setNote("全文已复制到剪贴板。");
    } catch {
      setNote("浏览器拒绝了剪贴板访问，请手动选中复制。");
    }
  };

  return <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="冲突与留档">
    <div className="modal-panel archive-panel">
      <button type="button" className="modal-close" aria-label="关闭" onClick={onClose}>
        <Icon name="close" />
      </button>
      <h3 className="modal-title">冲突与留档</h3>
      <p className="modal-subtitle">
        写入无法继续时，被覆盖的一侧和损坏的恢复日志都会留在这里。清理是永久删除，请先确认内容。
      </p>
      {error && <p className="modal-feedback is-error" role="alert">{error}</p>}
      {note && <p className="modal-feedback">{note}</p>}

      {loading ? <p className="modal-hint">正在读取留档目录…</p> : <>
        <section className="archive-section" aria-label="冲突副本">
          <header className="archive-heading">
            <h4>冲突副本</h4><span>{copies.length ? `${copies.length} 条` : "暂无"}</span>
          </header>
          {copies.length === 0
            ? <p className="modal-hint">没有待处置的冲突副本。</p>
            : <ul className="archive-list">
              {copies.map((copy) => <li key={copy.name}
                className={copy.chapterId && copy.chapterId === focusChapterId ? "is-focus" : ""}>
                <div className="archive-row">
                  <strong>{copy.kind === "chapter" ? "正文副本" : "事务快照"}</strong>
                  {copy.chapterId && <code>{copy.chapterId}</code>}
                  <span>{formatTime(copy.modifiedAt)} · {formatBytes(copy.size)}</span>
                </div>
                {copy.preview && <p className="archive-preview">{copy.preview}</p>}
                <div className="archive-actions">
                  {copy.kind === "chapter" && <button type="button" disabled={busy}
                    onClick={() => void preview(copy.name)}>查看全文</button>}
                  {confirming === copy.name
                    ? <>
                      <button type="button" className="is-danger" disabled={busy}
                        onClick={() => void removeCopy(copy.name)}>确认删除</button>
                      <button type="button" disabled={busy} onClick={() => setConfirming("")}>取消</button>
                    </>
                    : <button type="button" className="is-danger" disabled={busy}
                      onClick={() => setConfirming(copy.name)}>删除</button>}
                </div>
              </li>)}
            </ul>}
        </section>

        <section className="archive-section" aria-label="恢复隔离区">
          <header className="archive-heading">
            <h4>恢复隔离区</h4><span>{quarantine.length ? `${quarantine.length} 组` : "暂无"}</span>
          </header>
          {quarantine.length === 0
            ? <p className="modal-hint">没有被隔离的恢复日志。</p>
            : <ul className="archive-list">
              {quarantine.map((item) => <li key={item.folder}>
                <div className="archive-row">
                  <strong>{item.chapterId || "未知章节"}</strong>
                  <span>{formatTime(item.createdAt)} · {formatBytes(item.size)}</span>
                </div>
                <p className="archive-preview">{item.files.join("、")}</p>
                <div className="archive-actions">
                  {confirming === item.folder
                    ? <>
                      <button type="button" className="is-danger" disabled={busy}
                        onClick={() => void removeQuarantine(item.folder)}>确认删除</button>
                      <button type="button" disabled={busy} onClick={() => setConfirming("")}>取消</button>
                    </>
                    : <button type="button" className="is-danger" disabled={busy}
                      onClick={() => setConfirming(item.folder)}>删除</button>}
                </div>
              </li>)}
            </ul>}
        </section>
      </>}

      {viewing && <section className="archive-viewer" aria-label="留档全文">
        <header className="archive-heading">
          <h4>{viewing.kind === "chapter" ? "留档全文" : "二进制快照"}</h4>
          <span>{viewing.chapterId}</span>
        </header>
        {viewing.binary
          ? <p className="modal-hint">这是一份事务前的原始快照，只能原样保留，不提供文本预览。</p>
          : <>
            <pre className="archive-body">{viewing.body}</pre>
            <div className="archive-actions">
              <button type="button" onClick={() => void copyText()}>复制全文</button>
              <button type="button" onClick={() => setViewing(null)}>收起</button>
            </div>
          </>}
      </section>}
    </div>
  </div>;
}
