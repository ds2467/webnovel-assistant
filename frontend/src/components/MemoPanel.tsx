import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { MemoItem, Project } from "../types";
import { ModalWindow } from "./ModalWindow";
import { PlanningDockShell } from "./PlanningDockShell";

interface MemoPanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  readOnly?: boolean;
  onSaved?: (content: string) => void;
  /** P1-4：停靠在左栏资料槽（配合 onExpand）。 */
  docked?: boolean;
  /** 停靠但被其他策划对象占用时隐藏（保持挂载以保留编辑状态）。 */
  dockHidden?: boolean;
  /** 放大为弹窗。 */
  onExpand?: () => void;
  /** P2-1：返回资料对象树。 */
  onBackToTree?: () => void;
}

const FALLBACK_MEMO: MemoItem = {
  id: "memo-default",
  title: "默认备忘录",
  content: "",
  updatedAt: "",
};

/** 作者备忘录：支持多份备忘录，用下拉框切换；保存后随 AI 上下文一起发送。 */
export function MemoPanel({
  open, onClose, project, api, readOnly = false, onSaved,
  docked = false, dockHidden = false, onExpand, onBackToTree,
}: MemoPanelProps) {
  const [items, setItems] = useState<MemoItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [savedTitle, setSavedTitle] = useState("");
  const [savedContent, setSavedContent] = useState("");
  const [sourceHash, setSourceHash] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const pickItem = (item: MemoItem | null) => {
    setSelectedId(item?.id ?? "");
    setTitle(item?.title ?? "");
    setContent(item?.content ?? "");
    setSavedTitle(item?.title ?? "");
    setSavedContent(item?.content ?? "");
    setConfirmDelete(false);
  };

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setNotice("");
    setConfirmDelete(false);
    const load = typeof api.getMemos === "function"
      ? api.getMemos(project.projectId)
      : api.getMemo(project.projectId).then((doc) => ({
        items: [{ ...FALLBACK_MEMO, content: doc.content }],
        sourceHash: doc.sourceHash,
      }));
    load
      .then((doc) => {
        if (cancelled) return;
        setItems(doc.items);
        setSourceHash(doc.sourceHash);
        pickItem(doc.items[0] ?? null);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "备忘录读取失败。");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [open, api, project.projectId]);

  const dirty = title !== savedTitle || content !== savedContent;

  const switchMemo = (memoId: string) => {
    if (memoId === selectedId) return;
    if (dirty) {
      setError("当前备忘录有未保存的修改，请先保存后再切换。");
      return;
    }
    const target = items.find((item) => item.id === memoId) ?? null;
    setError("");
    setNotice("");
    pickItem(target);
  };

  const save = async () => {
    if (readOnly || busy || !selectedId) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const doc = await api.updateMemoItem(project.projectId, selectedId, {
        title,
        content,
        sourceHash: sourceHash || null,
      });
      setItems(doc.items);
      setSourceHash(doc.sourceHash);
      const saved = doc.items.find((item) => item.id === selectedId);
      pickItem(saved ?? doc.items[0] ?? null);
      setNotice("备忘录已保存，后续 AI 生成会自动参考这里的内容。");
      onSaved?.(saved?.content ?? "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "备忘录保存失败。");
    } finally {
      setBusy(false);
    }
  };

  const createMemo = async () => {
    if (readOnly || busy) return;
    if (dirty) {
      setError("当前备忘录有未保存的修改，请先保存后再新建。");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const doc = await api.createMemo(project.projectId, {
        title: `备忘录 ${items.length + 1}`,
        content: "",
        sourceHash: sourceHash || null,
      });
      setItems(doc.items);
      setSourceHash(doc.sourceHash);
      pickItem(doc.items[doc.items.length - 1] ?? null);
      setNotice("已新建备忘录，填写标题和内容后记得保存。");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "新建备忘录失败。");
    } finally {
      setBusy(false);
    }
  };

  const removeMemo = async () => {
    if (readOnly || busy || !selectedId) return;
    if (items.length <= 1) {
      setError("至少保留一个备忘录。");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const doc = await api.deleteMemo(project.projectId, selectedId, sourceHash || null);
      setItems(doc.items);
      setSourceHash(doc.sourceHash);
      pickItem(doc.items[0] ?? null);
      setNotice("备忘录已删除。");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "删除备忘录失败。");
      setConfirmDelete(false);
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;

  // P1-4：同一份内容、同一组状态；docked 时渲染进左栏资料槽，可「放大为弹窗」长编辑。
  const dockedSubtitle = docked
    ? "停靠在左栏，写作中随手查看；点右上「放大」可展开长编辑。"
    : "支持保存多份备忘录，用下拉框切换；保存为本地文件，只在你确认发送 AI 上下文时随请求发送。";

  const memoBody = (
    <>
      <p className="modal-subtitle">{dockedSubtitle}</p>
      <p className="modal-subtitle">支持保存多份备忘录，用下拉框切换；保存为本地文件，只在你确认发送 AI 上下文时随请求发送。</p>
      {readOnly && <p className="bible-readonly">项目处于只读保护状态，备忘录暂不可修改。</p>}
      <div className="memo-toolbar">
        <label className="memo-select-label">当前备忘录
          <select
            aria-label="选择备忘录"
            value={selectedId}
            disabled={loading || busy}
            onChange={(event) => switchMemo(event.target.value)}
          >
            {items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title || "未命名备忘录"}
              </option>
            ))}
          </select>
        </label>
        <div className="memo-toolbar-actions">
          <button type="button" className="secondary-button" disabled={loading || busy || readOnly}
            onClick={() => void createMemo()}>新建备忘录</button>
          {confirmDelete ? (
            <>
              <button type="button" className="danger-button" disabled={busy || readOnly}
                onClick={() => void removeMemo()}>确认删除</button>
              <button type="button" className="link-button" onClick={() => setConfirmDelete(false)}>取消</button>
            </>
          ) : (
            <button type="button" className="link-button" disabled={loading || busy || readOnly || items.length <= 1}
              title={items.length <= 1 ? "至少保留一个备忘录" : "删除当前备忘录"}
              onClick={() => setConfirmDelete(true)}>删除备忘录</button>
          )}
        </div>
      </div>
      <label className="card-field"><span>备忘录标题</span>
        <input
          aria-label="备忘录标题"
          value={title}
          maxLength={100}
          placeholder="例如：伏笔提醒"
          disabled={loading || readOnly}
          onChange={(event) => { setTitle(event.target.value); setNotice(""); }}
        />
      </label>
      <textarea
        aria-label="备忘录内容"
        className="memo-textarea"
        placeholder="例如：本章要让主角察觉玉佩异常；女二不能提前暴露身份……"
        value={content}
        maxLength={50000}
        disabled={loading || readOnly}
        onChange={(event) => { setContent(event.target.value); setNotice(""); }}
      />
      {error && <p className="bible-error" role="alert">{error}</p>}
      {notice && <p className="bible-notice" role="status">{notice}</p>}
      <div className="memo-actions">
        <span className="memo-hint">{dirty ? "有未保存的修改" : "已与本地文件同步"}</span>
        <button type="button" className="primary-button" disabled={loading || busy || readOnly || !dirty}
          onClick={() => void save()}>{busy ? "保存中…" : "保存备忘录"}</button>
      </div>
    </>
  );

  if (docked && onExpand) {
    return (
      <PlanningDockShell label="备忘录" title="备忘录" panelClassName="memo-panel"
        hidden={dockHidden} onExpand={onExpand} onBack={onBackToTree} onClose={onClose}>
        {memoBody}
      </PlanningDockShell>
    );
  }

  return (
    <ModalWindow label="备忘录" title="备忘录" panelClassName="memo-panel" onClose={onClose}>
      {memoBody}
    </ModalWindow>
  );
}