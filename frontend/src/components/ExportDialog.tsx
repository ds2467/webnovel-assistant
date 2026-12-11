import { useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { joinPath, sanitizeFilename } from "../lib/path";
import type { ChapterMetadata, Project } from "../types";
import { Icon } from "./Icon";

const OVERWRITE_CONFIRMATION = "确认覆盖";

type Feedback = { tone: "error" | "success"; text: string } | null;

interface ExportDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  chapters: ChapterMetadata[];
  defaultChapterId: string | null;
  api: WorkbenchApi;
  selectDirectory: () => Promise<string | null>;
  onExported?: (result: { path: string; wordCount: number }) => void;
}

/** Modal for exporting selected chapters into one Markdown file with overwrite retry. */
export function ExportDialog({
  open, onClose, project, chapters, defaultChapterId, api, selectDirectory, onExported,
}: ExportDialogProps) {
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [filename, setFilename] = useState(sanitizeFilename(project.name) + ".md");
  const [destinationDir, setDestinationDir] = useState("");
  const [busy, setBusy] = useState(false);
  const [overwrite, setOverwrite] = useState<{ chapterIds: string[]; destination: string } | null>(null);
  const [feedback, setFeedback] = useState<Feedback>(null);

  // Reset the form whenever the dialog reopens or the active chapter changes.
  useEffect(() => {
    if (!open) return;
    setSelected(new Set(defaultChapterId ? [defaultChapterId] : []));
    setFilename(sanitizeFilename(project.name) + ".md");
    setDestinationDir("");
    setFeedback(null);
    setOverwrite(null);
  }, [open, defaultChapterId, project.name]);

  const pickDestination = async () => {
    const directory = await selectDirectory();
    if (directory) setDestinationDir(directory);
  };

  const toggleChapter = (id: string) => {
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  // Issue a fresh destination-bound grant, then export; surface 409 as overwrite prompt.
  const runExport = async (chapterIds: string[], destination: string, confirmation?: string) => {
    setBusy(true);
    setFeedback(null);
    try {
      const grant = await api.issueGrant(project.projectId, "export", destinationDir);
      const result = await api.exportMarkdown(
        project.projectId, chapterIds, destination, grant.token, confirmation,
      );
      setFeedback({ tone: "success", text: `已导出 ${result.wordCount} 字到 ${result.path}` });
      setOverwrite(null);
      onExported?.({ path: result.path, wordCount: result.wordCount });
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setOverwrite({ chapterIds, destination });
        setFeedback({ tone: "error", text: "目标文件已存在，确认后将覆盖原文件。" });
      } else {
        setFeedback({ tone: "error", text: "导出失败，请检查目录权限后重试。" });
      }
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = () => {
    const chapterIds = chapters.filter((chapter) => selected.has(chapter.id)).map((chapter) => chapter.id);
    if (chapterIds.length === 0) { setFeedback({ tone: "error", text: "请至少选择一个章节。" }); return; }
    if (!destinationDir) { setFeedback({ tone: "error", text: "请选择导出目录。" }); return; }
    if (!filename.trim()) { setFeedback({ tone: "error", text: "请填写文件名。" }); return; }
    void runExport(chapterIds, joinPath(destinationDir, filename));
  };

  const handleOverwriteConfirm = () => {
    if (!overwrite || busy) return;
    void runExport(overwrite.chapterIds, overwrite.destination, OVERWRITE_CONFIRMATION);
  };

  if (!open) return null;

  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="导出 Markdown">
      <div className="modal-panel">
        <button type="button" className="modal-close" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
        <h3 className="modal-title">导出 Markdown</h3>
        <p className="modal-subtitle">将所选章节合并导出为单个 Markdown 文件。</p>

        <label className="form-label">选择章节</label>
        <div className="mt-1 max-h-40 space-y-1 overflow-auto pr-1">
          {chapters.map((chapter) => (
            <label key={chapter.id} className="chapter-pick">
              <input
                type="checkbox"
                checked={selected.has(chapter.id)}
                onChange={() => toggleChapter(chapter.id)}
              />
              <span className="min-w-0 flex-1 truncate">{chapter.title}</span>
              <span className="text-[10px] text-muted">{chapter.wordCount} 字</span>
            </label>
          ))}
        </div>

        <label className="form-label" htmlFor="export-filename">文件名</label>
        <input
          id="export-filename"
          className="form-input"
          value={filename}
          onChange={(event) => setFilename(sanitizeFilename(event.target.value))}
        />

        <label className="form-label">导出目录</label>
        <button type="button" className="directory-field" onClick={pickDestination} disabled={busy}>
          <Icon name="folder" />
          <span>{destinationDir || "点击选择导出目录…"}</span>
          <span className="directory-action">选择</span>
        </button>

        {feedback && (
          <p className={`modal-feedback ${feedback.tone === "error" ? "is-error" : "is-success"}`}>{feedback.text}</p>
        )}

        <div className="modal-actions">
          {overwrite && (
            <button type="button" className="primary-button" disabled={busy} onClick={handleOverwriteConfirm}>确认覆盖</button>
          )}
          <button type="button" className="secondary-button" onClick={onClose}>关闭</button>
          <button type="button" className="primary-button" disabled={busy || !!overwrite} onClick={handleSubmit}>
            {busy ? "导出中…" : "导出"}
          </button>
        </div>
      </div>
    </div>
  );
}
