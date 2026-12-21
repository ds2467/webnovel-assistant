import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { Project } from "../types";
import { ModalWindow } from "./ModalWindow";

interface MemoPanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  readOnly?: boolean;
  onSaved?: (content: string) => void;
}

/** 作者备忘录：独立本地文件，保存后随 AI 上下文一起发送。 */
export function MemoPanel({ open, onClose, project, api, readOnly = false, onSaved }: MemoPanelProps) {
  const [content, setContent] = useState("");
  const [savedContent, setSavedContent] = useState("");
  const [sourceHash, setSourceHash] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setNotice("");
    api.getMemo(project.projectId)
      .then((doc) => {
        if (cancelled) return;
        setContent(doc.content);
        setSavedContent(doc.content);
        setSourceHash(doc.sourceHash);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "备忘录读取失败。");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [open, api, project.projectId]);

  const save = async () => {
    if (readOnly || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const doc = await api.updateMemo(project.projectId, content, sourceHash || null);
      setContent(doc.content);
      setSavedContent(doc.content);
      setSourceHash(doc.sourceHash);
      setNotice("备忘录已保存，后续 AI 生成会自动参考这里的内容。");
      onSaved?.(doc.content);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "备忘录保存失败。");
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;
  const dirty = content !== savedContent;

  return (
    <ModalWindow label="备忘录" title="备忘录" panelClassName="bible-panel memo-panel" onClose={onClose}>
      <p className="modal-subtitle">记录写作时的临时提醒、伏笔和注意事项；保存为本地文件，只在你确认发送 AI 上下文时随请求发送。</p>
      {readOnly && <p className="bible-readonly">项目处于只读保护状态，备忘录暂不可修改。</p>}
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
    </ModalWindow>
  );
}