import { useCallback, useEffect, useMemo, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import { useChapterEditor } from "../editor/useChapterEditor";
import type { Project } from "../types";
import { ChapterSidebar } from "./ChapterSidebar";
import { EditorNotice } from "./EditorNotice";
import { Icon } from "./Icon";
import { StatusSidebar } from "./StatusSidebar";

interface WorkbenchProps { api: WorkbenchApi; project: Project }

/** Connect project navigation and the chapter editor as one durable workflow. */
export function Workbench({ api, project }: WorkbenchProps) {
  const [chapters, setChapters] = useState<Awaited<ReturnType<WorkbenchApi["listChapters"]>>>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rightOpen, setRightOpen] = useState(true);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [navigationBusy, setNavigationBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const selected = useMemo(() => chapters.find((item) => item.id === selectedId) ?? null, [chapters, selectedId]);
  const editor = useChapterEditor({ api, projectId: project.projectId, chapter: selected });

  const refresh = useCallback(async () => {
    try {
      const items = await api.listChapters(project.projectId);
      setChapters(items);
      setSelectedId((current) => current && items.some((item) => item.id === current) ? current : items[0]?.id ?? null);
      setActionError("");
    } catch {
      setActionError("章节目录读取失败，请确认本地服务仍在运行。");
    } finally {
      setCatalogLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!selectedId) return;
    setChapters((items) => items.map((item) => item.id === selectedId ? { ...item, wordCount: editor.wordCount } : item));
  }, [editor.wordCount, selectedId]);

  const selectChapter = async (chapterId: string) => {
    if (chapterId === selectedId || navigationBusy) return;
    setNavigationBusy(true);
    setActionError("");
    const canLeave = !selected || editor.status === "recovery" || await editor.save();
    if (canLeave) setSelectedId(chapterId);
    else setActionError("当前章节尚未安全保存，请先处理上方状态提示。");
    setNavigationBusy(false);
  };

  const createChapter = async (title: string, volume: string): Promise<boolean> => {
    if (navigationBusy) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected && editor.status !== "recovery" && !await editor.save()) return false;
      const record = await api.createChapter(project.projectId, title, volume);
      setChapters((items) => [...items, record.metadata]);
      setSelectedId(record.id);
      return true;
    } catch {
      setActionError("章节创建失败，请检查书库目录是否可写。");
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  return <div className="h-screen overflow-hidden bg-canvas text-ink">
    <header className="app-header">
      <div className="flex items-center gap-3"><span className="header-brand"><Icon name="book" /></span>
        <span className="text-sm font-semibold tracking-[0.16em]">拾墨</span><span className="header-divider" />
        <span className="max-w-64 truncate text-xs text-muted">{project.name}</span></div>
      <div className="flex items-center gap-2">
        <span className="mr-3 hidden text-[11px] tracking-wide text-muted sm:inline">本地书库已连接</span>
        <button type="button" className="save-button" disabled={!selected || editor.readOnly}
          onClick={() => void editor.save()}><Icon name="save" />{editor.status === "saving" ? "保存中" : "保存正文"}
          <kbd>Ctrl S</kbd></button>
        <button type="button" className="icon-button ml-1" aria-label={rightOpen ? "收起右侧状态栏" : "展开右侧状态栏"}
          aria-expanded={rightOpen} aria-controls="chapter-status" onClick={() => setRightOpen((open) => !open)}>
          <Icon name="panel" /></button>
      </div>
    </header>
    <div className={`workbench-grid ${rightOpen ? "" : "status-collapsed"}`}>
      <ChapterSidebar projectName={project.name} chapters={chapters} selectedId={selectedId}
        busy={navigationBusy} error={actionError} onSelect={selectChapter} onCreate={createChapter} />
      <main className="editor-column">
        {selected ? <>
          <div className="editor-heading"><p className="eyebrow">{selected.volume} · 第 {selected.order} 章</p>
            <h1>{selected.title}</h1><span className="title-rule" /></div>
          <EditorNotice status={editor.status} message={editor.message} onRetry={editor.retry} />
          <div className="editor-scroll"><textarea aria-label="章节正文" value={editor.body}
            readOnly={editor.readOnly} onChange={(event) => editor.changeBody(event.target.value)}
            onCompositionStart={editor.startComposition}
            onCompositionEnd={(event) => editor.endComposition(event.currentTarget.value)}
            onBlur={() => void editor.save()} placeholder={editor.status === "loading" ? "正在读取正文…" : "从这里开始，写下这一幕……"}
            className="manuscript-editor" /></div>
          <footer className="editor-footer"><span>本章 {editor.wordCount.toLocaleString("zh-CN")} 字
            {["pending", "dirty", "saving"].includes(editor.status) && <em> · 保存后更新</em>}</span>
            <span>{formatSavedAt(editor.lastSavedAt)}{!rightOpen && " · 专注写作"}</span></footer>
        </> : <EmptyCatalog loading={catalogLoading} />}
      </main>
      <div id="chapter-status"><StatusSidebar status={editor.status} recoveryCount={editor.recoveryCount}
        message={editor.message} onClose={() => setRightOpen(false)} onRetry={editor.retry} /></div>
    </div>
  </div>;
}

function EmptyCatalog({ loading }: { loading: boolean }) {
  return <div className="empty-catalog"><span><Icon name="book" /></span>
    <h1>{loading ? "正在整理章节…" : "故事，从第一章开始"}</h1>
    {!loading && <p>选择左侧「新建章节」，为这部作品落下第一笔。</p>}</div>;
}

function formatSavedAt(value: Date | null): string {
  if (!value) return "尚未保存";
  return `最后保存 ${new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(value)}`;
}
