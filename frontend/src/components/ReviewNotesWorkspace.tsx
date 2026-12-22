import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, ReviewNote } from "../types";

interface ReviewNotesWorkspaceProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  readOnly: boolean;
}

/** Local-first collaborative review: annotate chapters, share and merge JSON review packages. */
export function ReviewNotesWorkspace({ project, api, chapter, readOnly }: ReviewNotesWorkspaceProps) {
  const [notes, setNotes] = useState<ReviewNote[]>([]);
  const [chapters, setChapters] = useState<ChapterMetadata[]>(chapter ? [chapter] : []);
  const [chapterId, setChapterId] = useState(chapter?.id ?? "");
  const [author, setAuthor] = useState("");
  const [quote, setQuote] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirming, setConfirming] = useState("");

  const reload = useCallback(async () => {
    try {
      const document = await api.listReviewNotes(project.projectId);
      setNotes(document.notes);
    } catch (err) {
      setError(messageOf(err, "审稿批注读取失败。"));
    }
  }, [api, project.projectId]);

  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => {
    if (chapter?.id) setChapterId(chapter.id);
  }, [chapter?.id]);
  useEffect(() => {
    if (typeof api.listChapters !== "function") {
      setChapters(chapter ? [chapter] : []);
      return;
    }
    let alive = true;
    api.listChapters(project.projectId)
      .then((list) => { if (alive) setChapters(list); })
      .catch(() => { if (alive) setChapters(chapter ? [chapter] : []); });
    return () => { alive = false; };
  }, [api, project.projectId, chapter?.id]);

  const createNote = async () => {
    if (readOnly || !chapterId || !body.trim()) {
      setError("请选择章节并填写批注内容。");
      return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      const document = await api.createReviewNote(project.projectId, {
        chapterId, author: author.trim(), quote: quote.trim(), body: body.trim(),
      });
      setNotes(document.notes);
      setQuote(""); setBody(""); setNotice("批注已添加。");
    } catch (err) {
      setError(messageOf(err, "批注添加失败。"));
    } finally { setBusy(false); }
  };

  const toggleStatus = async (note: ReviewNote) => {
    if (readOnly || busy) return;
    setBusy(true); setError("");
    try {
      const document = await api.updateReviewNote(project.projectId, note.id, {
        status: note.status === "open" ? "resolved" : "open",
      });
      setNotes(document.notes);
    } catch (err) { setError(messageOf(err, "批注状态更新失败。")); }
    finally { setBusy(false); }
  };

  const removeNote = async (noteId: string) => {
    if (readOnly || busy) return;
    setBusy(true); setError("");
    try {
      const document = await api.deleteReviewNote(project.projectId, noteId);
      setNotes(document.notes);
      setConfirming("");
    } catch (err) { setError(messageOf(err, "批注删除失败。")); }
    finally { setBusy(false); }
  };

  const exportPackage = async () => {
    setError(""); setNotice("");
    try {
      const pkg = await api.exportReviewNotes(project.projectId);
      const text = JSON.stringify(pkg, null, 2) + "\n";
      const blob = new Blob([text], { type: "application/json" });
      if (typeof URL.createObjectURL === "function") {
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${project.name || "作品"}-审稿包.json`;
        link.click();
        URL.revokeObjectURL?.(url);
      }
      setNotice(`已导出审稿包（${pkg.notes.length} 条批注）。`);
    } catch (err) {
      setError(messageOf(err, "审稿包导出失败。"));
    }
  };

  const importFile = async (file: File) => {
    if (readOnly) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const parsed = JSON.parse(await file.text()) as {
        notes?: Array<{ chapterId: string; author?: string; quote?: string; body: string }>;
      };
      const rawNotes = Array.isArray(parsed.notes) ? parsed.notes : [];
      if (rawNotes.length === 0) {
        setError("审稿包中没有可导入的批注。");
        return;
      }
      const result = await api.importReviewNotes(project.projectId,
        rawNotes.map((item) => ({
          chapterId: item.chapterId,
          author: item.author ?? "",
          quote: item.quote ?? "",
          body: item.body ?? "",
        })));
      setNotes(result.document.notes);
      setNotice(`已导入 ${result.imported} 条批注，跳过 ${result.skipped} 条重复或无效批注。`);
    } catch (err) {
      setError(messageOf(err, "审稿包导入失败，请检查 JSON 文件。"));
    } finally { setBusy(false); }
  };

  const chapterTitle = (id: string) => {
    const found = chapters.find((item) => item.id === id);
    return found ? `第${found.order}章 ${found.title}` : id;
  };
  const openCount = notes.filter((item) => item.status === "open").length;

  return <section className="s1-section">
    <h4>协作审稿批注</h4>
    <p className="s1-hint">批注保存在作品「06-审稿」目录，可导出审稿包发给合作者，再导入对方返回的审稿包合并；重复批注会自动跳过。</p>
    <div className="review-note-form">
      <label>章节
        <select aria-label="批注章节" value={chapterId}
          onChange={(event) => setChapterId(event.target.value)}>
          <option value="">请选择章节</option>
          {chapters.map((item) => (
            <option key={item.id} value={item.id}>第{item.order}章 {item.title}</option>
          ))}
        </select>
      </label>
      <label>审稿人
        <input aria-label="审稿人" placeholder="如：编辑 / 书友甲" value={author}
          onChange={(event) => setAuthor(event.target.value)} />
      </label>
      <label>原文摘录（可选）
        <input aria-label="批注摘录" placeholder="粘贴有问题的原文句子" value={quote}
          onChange={(event) => setQuote(event.target.value)} />
      </label>
      <label>批注内容
        <textarea aria-label="批注内容" placeholder="写下修改意见…" value={body}
          onChange={(event) => setBody(event.target.value)} />
      </label>
      <button type="button" className="primary-button" disabled={busy || readOnly}
        onClick={() => void createNote()}>添加批注</button>
    </div>
    <div className="s1-actions">
      <button type="button" className="secondary-button" onClick={() => void exportPackage()}>
        导出审稿包
      </button>
      <label className="secondary-button review-note-import">导入审稿包
        <input type="file" accept="application/json,.json" aria-label="导入审稿包文件"
          disabled={busy || readOnly} onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void importFile(file);
            event.target.value = "";
          }} />
      </label>
      <span className="s1-hint" role="status">{openCount} 条待处理 / 共 {notes.length} 条</span>
    </div>
    {notice && <p className="s1-hint" role="status">{notice}</p>}
    {error && <p className="bible-error" role="alert">{error}</p>}
    {notes.length === 0 ? <p className="s1-empty">尚未添加审稿批注。</p> : (
      <ul className="review-note-list">
        {notes.map((note) => <li key={note.id} className={note.status === "resolved" ? "is-resolved" : ""}>
          <header>
            <strong>{chapterTitle(note.chapterId)}</strong>
            <span>{note.author || "未署名"} · {note.status === "open" ? "待处理" : "已解决"}</span>
          </header>
          {note.quote && <blockquote>“{note.quote}”</blockquote>}
          <p>{note.body}</p>
          <div className="s1-actions">
            <button type="button" className="secondary-button" disabled={busy || readOnly}
              onClick={() => void toggleStatus(note)}>
              {note.status === "open" ? "标记已解决" : "重新打开"}
            </button>
            {confirming === note.id ? (
              <>
                <button type="button" className="danger-button" disabled={busy || readOnly}
                  onClick={() => void removeNote(note.id)}>确认删除</button>
                <button type="button" className="link-button" onClick={() => setConfirming("")}>取消</button>
              </>
            ) : (
              <button type="button" className="link-button" disabled={busy || readOnly}
                onClick={() => setConfirming(note.id)}>删除</button>
            )}
          </div>
        </li>)}
      </ul>
    )}
  </section>;
}

function messageOf(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message || fallback;
  return error instanceof Error ? error.message || fallback : fallback;
}