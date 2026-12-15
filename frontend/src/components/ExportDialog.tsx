import { useEffect, useRef, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { joinPath, sanitizeFilename } from "../lib/path";
import type { ChapterMetadata, ExportFormat, Project } from "../types";
import { Icon } from "./Icon";
import { ModalWindow } from "./ModalWindow";

const OVERWRITE_CONFIRMATION = "确认覆盖";
const EXTENSIONS: Record<ExportFormat, string> = { txt: ".txt", markdown: ".md" };
const SUBTITLES: Record<ExportFormat, string> = {
  txt: "把所选章节按卷与章合并为一份 TXT 整书稿（带目录，UTF-8）。",
  markdown: "把所选章节合并导出为单个 Markdown 文件。",
};

type Feedback = { tone: "error" | "success"; text: string } | null;

/** Normalize a user-supplied filename to the extension of the chosen format. */
export function withExportExtension(name: string, format: ExportFormat): string {
  const base = name.trim().replace(/\.(md|txt)$/i, "").trim();
  return `${base || "untitled"}${EXTENSIONS[format]}`;
}

/** Strip path-unsafe characters while typing, but keep the field clearable. */
function cleanFilenameInput(value: string): string {
  return value.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "");
}

interface ExportDialogProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  chapters: ChapterMetadata[];
  defaultChapterId: string | null;
  api: WorkbenchApi;
  selectDirectory: () => Promise<string | null>;
  onExported?: (result: { path: string }) => void;
}

/** Modal for exporting chapters as a whole-book TXT or a Markdown file. */
export function ExportDialog({
  open, onClose, project, chapters, defaultChapterId, api, selectDirectory, onExported,
}: ExportDialogProps) {
  const [format, setFormat] = useState<ExportFormat>("txt");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [filename, setFilename] = useState(sanitizeFilename(project.name) + ".txt");
  const [destinationDir, setDestinationDir] = useState("");
  const [busy, setBusy] = useState(false);
  const [overwrite, setOverwrite] = useState<{ chapterIds: string[]; destination: string; format: ExportFormat } | null>(null);
  const [feedback, setFeedback] = useState<Feedback>(null);
  // Read the latest catalog only when the dialog opens, so background refreshes
  // never wipe the user's in-progress selection.
  const chaptersRef = useRef(chapters);
  chaptersRef.current = chapters;

  // Reset the form whenever the dialog reopens or the active chapter changes.
  useEffect(() => {
    if (!open) return;
    setFormat("txt");
    setSelected(new Set(chaptersRef.current.map((chapter) => chapter.id)));
    setFilename(sanitizeFilename(project.name) + ".txt");
    setDestinationDir("");
    setFeedback(null);
    setOverwrite(null);
  }, [open, defaultChapterId, project.name]);

  const pickDestination = async () => {
    const directory = await selectDirectory();
    if (directory) setDestinationDir(directory);
  };

  const changeFormat = (next: ExportFormat) => {
    setFormat(next);
    setFilename((current) => withExportExtension(current, next));
    setOverwrite(null);
    setFeedback(null);
  };

  const toggleChapter = (id: string) => {
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAll = () => setSelected(new Set(chapters.map((chapter) => chapter.id)));
  const clearSelection = () => setSelected(new Set());

  // Issue a fresh destination-bound grant, then export; surface 409 as overwrite prompt.
  const runExport = async (
    chapterIds: string[], destination: string, exportFormat: ExportFormat, confirmation?: string,
  ) => {
    setBusy(true);
    setFeedback(null);
    try {
      const grant = await api.issueGrant(project.projectId, "export", destinationDir);
      const result = await api.exportChapters(
        project.projectId, chapterIds, destination, grant.token, exportFormat, confirmation,
      );
      setFeedback({ tone: "success", text: `已导出到 ${result.path}` });
      setOverwrite(null);
      onExported?.({ path: result.path });
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setOverwrite({ chapterIds, destination, format: exportFormat });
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
    if (!filename.trim() || !filename.trim().replace(/\.(md|txt)$/i, "").trim()) {
      setFeedback({ tone: "error", text: "请填写文件名。" }); return;
    }
    void runExport(chapterIds, joinPath(destinationDir, withExportExtension(filename, format)), format);
  };

  const handleOverwriteConfirm = () => {
    if (!overwrite || busy) return;
    void runExport(overwrite.chapterIds, overwrite.destination, overwrite.format, OVERWRITE_CONFIRMATION);
  };

  if (!open) return null;

  return (
    <ModalWindow label="导出作品" title="导出作品" onClose={onClose}>
        <p className="modal-subtitle">{SUBTITLES[format]}</p>

        <label className="form-label">导出格式</label>
        <div className="export-format" role="radiogroup" aria-label="导出格式">
          <label>
            <input type="radio" name="export-format" checked={format === "txt"}
              onChange={() => changeFormat("txt")} />TXT 整书
          </label>
          <label>
            <input type="radio" name="export-format" checked={format === "markdown"}
              onChange={() => changeFormat("markdown")} />Markdown
          </label>
        </div>

        <div className="export-pick-head">
          <label className="form-label">选择章节</label>
          <div className="export-pick-actions">
            <button type="button" className="export-quick" onClick={selectAll}>全选</button>
            <button type="button" className="export-quick" onClick={clearSelection}>清空</button>
          </div>
        </div>
        <div className="mt-1 max-h-40 space-y-1 overflow-auto pr-1">
          {chapters.map((chapter) => (
            <label key={chapter.id} className="chapter-pick">
              <input
                type="checkbox"
                checked={selected.has(chapter.id)}
                onChange={() => toggleChapter(chapter.id)}
              />
              <span className="min-w-0 flex-1 truncate">{chapter.volume} · {chapter.title}</span>
              <span className="text-[10px] text-muted">{chapter.wordCount} 字</span>
            </label>
          ))}
        </div>

        <label className="form-label" htmlFor="export-filename">文件名</label>
        <input
          id="export-filename"
          className="form-input"
          value={filename}
          onChange={(event) => setFilename(cleanFilenameInput(event.target.value))}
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
    </ModalWindow>
  );
}
