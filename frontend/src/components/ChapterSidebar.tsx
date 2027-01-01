import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  CHAPTER_HEADER_HEIGHT, CHAPTER_ROW_HEIGHT, computeVirtualWindow,
  estimateChapterOffset, VIRTUALIZE_AFTER,
} from "../lib/virtualList";
import { CHAPTER_STATUS_HINTS } from "../lib/aiScope";
import type { ChapterMetadata, ChapterStatus, VolumeInfo } from "../types";
import { Icon } from "./Icon";

interface ChapterSidebarProps {
  projectName: string;
  chapters: ChapterMetadata[];
  volumes?: VolumeInfo[];
  selectedId: string | null;
  busy: boolean;
  readOnly?: boolean;
  error: string;
  onSelect: (chapterId: string) => Promise<void>;
  onCreate: (title: string, volume: string) => Promise<boolean>;
  onRename: (chapterId: string, title: string) => Promise<boolean>;
  onDelete: (chapterId: string) => Promise<boolean>;
  onCreateVolume?: (name: string) => Promise<boolean>;
  onRenameVolume?: (oldName: string, newName: string) => Promise<boolean>;
  onDeleteVolume?: (name: string) => Promise<boolean>;
  onReorderVolumes?: (names: string[]) => Promise<boolean>;
  onMoveChapter?: (chapterId: string, volume: string, position: number) => Promise<boolean>;
  onToggleStatus?: (chapterId: string, status: ChapterStatus) => Promise<boolean>;
  /** Collapse the whole workbench left sidebar into an icon rail. */
  onCollapse?: () => void;
  /** 核心策划入口（作品设定 / 大纲与章卡），排在项目抬头下方、章节列表上方。 */
  topActions?: ReactNode;
  /** P1-4：停靠在左栏「资料」槽位的策划面板（备忘录 / 设定 / 大纲）。 */
  dock?: ReactNode;
  /** P1-4：进入资料模式时隐藏章节列表与新建表单。 */
  chaptersHidden?: boolean;
  /** P2-1：左栏「章节 | 资料」模式切换（未提供时不渲染切换条）。 */
  mode?: "chapters" | "planning";
  onModeChange?: (mode: "chapters" | "planning") => void;
}

type RowAction = { kind: "rename"; id: string } | { kind: "delete"; id: string };
type VolumeEditor = { mode: "add" } | { mode: "rename"; target: string };

/** Display the backend chapter catalog grouped by ordered volumes. */
export function ChapterSidebar(props: ChapterSidebarProps) {
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [volume, setVolume] = useState("卷一");
  const [action, setAction] = useState<RowAction | null>(null);
  const [draft, setDraft] = useState("");
  const [volumeEditor, setVolumeEditor] = useState<VolumeEditor | null>(null);
  const [volumeDraft, setVolumeDraft] = useState("");
  const [volumeToDelete, setVolumeToDelete] = useState<string | null>(null);
  const [collapsedVolumes, setCollapsedVolumes] = useState<Set<string>>(() => new Set());
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportHeight, setViewportHeight] = useState(760);
  const navRef = useRef<HTMLElement>(null);
  const focusRequestedRef = useRef(false);
  const volumeGroups = useMemo(
    () => groupVolumes(props.chapters, props.volumes ?? []),
    [props.chapters, props.volumes],
  );
  const volumeNames = useMemo(() => volumeGroups.map(([name]) => name), [volumeGroups]);
  const flatVisibleChapters = useMemo(
    () => volumeGroups.flatMap(([name, items]) => (
      collapsedVolumes.has(name) ? [] : items
    )),
    [volumeGroups, collapsedVolumes],
  );
  const virtualEnabled = props.chapters.length > VIRTUALIZE_AFTER
    && !action && !volumeEditor && !volumeToDelete && !creating && !draggedId;
  const canManageVolumes = !props.readOnly && Boolean(
    props.onCreateVolume || props.onRenameVolume || props.onDeleteVolume || props.onReorderVolumes,
  );

  const submitCreate = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || props.busy || props.readOnly) return;
    if (await props.onCreate(title.trim(), volume.trim() || volumeNames[0] || "卷一")) {
      setTitle("");
      setCreating(false);
    }
  };

  const submitVolume = async (event: FormEvent) => {
    event.preventDefault();
    const next = volumeDraft.trim();
    if (!next || !volumeEditor || props.busy || props.readOnly) return;
    const ok = volumeEditor.mode === "add"
      ? await props.onCreateVolume?.(next)
      : await props.onRenameVolume?.(volumeEditor.target, next);
    if (ok) {
      setVolumeEditor(null);
      setVolumeDraft("");
    }
  };

  const submitVolumeDelete = async (name: string) => {
    if (props.busy || props.readOnly) return;
    if (await props.onDeleteVolume?.(name)) setVolumeToDelete(null);
  };

  const moveVolume = async (index: number, offset: number) => {
    const target = index + offset;
    if (!props.onReorderVolumes || target < 0 || target >= volumeNames.length || props.busy) return;
    const names = [...volumeNames];
    [names[index], names[target]] = [names[target], names[index]];
    await props.onReorderVolumes(names);
  };

  const moveChapter = async (chapterId: string, targetVolume: string, position: number) => {
    if (!props.onMoveChapter || props.busy || props.readOnly) return;
    await props.onMoveChapter(chapterId, targetVolume, position);
  };

  const toggleVolume = (name: string) => {
    setCollapsedVolumes((previous) => {
      const next = new Set(previous);
      if (next.has(name)) next.delete(name); else next.add(name);
      return next;
    });
  };

  const startRename = (chapter: ChapterMetadata) => {
    setAction({ kind: "rename", id: chapter.id });
    setDraft(chapter.title);
  };

  // P2-22: reveal the selected chapter when a long catalog is windowed, and
  // restore focus after keyboard navigation without rendering hidden rows.
  useEffect(() => {
    if (!props.selectedId) return;
    if (virtualEnabled) {
      const nav = navRef.current;
      const offset = estimateChapterOffset(
        props.chapters, props.volumes ?? [], collapsedVolumes, props.selectedId,
      );
      if (nav && offset !== null) {
        const nextTop = Math.max(0, offset - 120);
        if (Math.abs(nav.scrollTop - nextTop) > CHAPTER_ROW_HEIGHT) {
          nav.scrollTop = nextTop;
          setScrollTop(nextTop);
        }
      }
    }
    if (focusRequestedRef.current) {
      focusRequestedRef.current = false;
      const button = navRef.current?.querySelector<HTMLButtonElement>(
        `[data-chapter-id="${props.selectedId}"]`,
      );
      button?.focus();
    }
  }, [props.selectedId, props.chapters, props.volumes, collapsedVolumes, virtualEnabled]);

  const handleNavKeyDown = (event: React.KeyboardEvent<HTMLElement>) => {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const origin = event.target as HTMLElement | null;
    if (origin?.closest("input, textarea, select, [contenteditable='true']")) return;
    if (flatVisibleChapters.length === 0) return;
    const currentIndex = flatVisibleChapters.findIndex((item) => item.id === props.selectedId);
    let nextIndex = currentIndex < 0 ? 0 : currentIndex;
    if (event.key === "ArrowDown") nextIndex = Math.min(flatVisibleChapters.length - 1, nextIndex + 1);
    else if (event.key === "ArrowUp") nextIndex = Math.max(0, nextIndex - 1);
    else if (event.key === "Home") nextIndex = 0;
    else nextIndex = flatVisibleChapters.length - 1;
    event.preventDefault();
    const target = flatVisibleChapters[nextIndex];
    if (!target) return;
    focusRequestedRef.current = true;
    if (target.id !== props.selectedId) void props.onSelect(target.id);
    else {
      focusRequestedRef.current = false;
      navRef.current?.querySelector<HTMLButtonElement>(
        `[data-chapter-id="${target.id}"]`,
      )?.focus();
    }
  };

  const handleNavScroll = (event: React.UIEvent<HTMLElement>) => {
    const nextTop = event.currentTarget.scrollTop;
    const nextHeight = event.currentTarget.clientHeight || 760;
    setScrollTop(nextTop);
    setViewportHeight((current) => (current === nextHeight ? current : nextHeight));
  };

  const submitRename = async (event: FormEvent) => {
    event.preventDefault();
    const next = draft.trim();
    if (!next || !action || props.busy || props.readOnly) return;
    if (await props.onRename(action.id, next)) setAction(null);
  };

  const submitDelete = async () => {
    if (!action || props.busy || props.readOnly) return;
    if (await props.onDelete(action.id)) setAction(null);
  };

  return (
    <aside className="chapter-sidebar">
      <div className="project-block">
        <span className="project-seal"><Icon name="book" /></span>
        <p className="min-w-0 flex-1 truncate text-sm font-medium text-ink" title={props.projectName}>{props.projectName}</p>
        {props.onCollapse && (
          <button type="button" className="workbench-collapse-button" onClick={props.onCollapse}
            aria-label="收起侧边栏" aria-expanded="true" title="收起侧边栏">
            <Icon name="chevron" className="workbench-collapse-chevron is-expanded" />
          </button>
        )}
      </div>
      {props.mode && props.onModeChange && (
        <div className="left-mode-switch" role="group" aria-label="左栏模式">
          <button type="button" className="left-mode-option" aria-pressed={props.mode === "chapters"}
            onClick={() => props.onModeChange?.("chapters")}>章节</button>
          <button type="button" className="left-mode-option" aria-pressed={props.mode === "planning"}
            onClick={() => props.onModeChange?.("planning")}>资料</button>
        </div>
      )}
      {props.topActions}
      {props.dock}
      {!props.chaptersHidden && (<>
      <div className="chapter-topbar">
        <div className="sidebar-heading"><span>章节</span><span className="chapter-count">{props.chapters.length.toString().padStart(2, "0")}</span></div>
        <div className="chapter-topbar-actions">
          {canManageVolumes && props.onCreateVolume && (
            <button type="button" className="chapter-topbar-icon new-volume-button" disabled={props.readOnly || props.busy}
              title="新建分卷" aria-label="新建分卷"
              onClick={() => { setVolumeEditor({ mode: "add" }); setVolumeDraft(""); setVolumeToDelete(null); }}>
              <Icon name="folder" className="h-4 w-4" />
            </button>
          )}
          <button type="button" className="chapter-topbar-icon new-chapter-button" disabled={props.readOnly || creating}
            title={props.readOnly ? "项目处于只读保护状态" : "新建章节"} aria-label="新建章节"
            onClick={() => setCreating(true)}>
            <Icon name="plus" className="h-4 w-4" />
          </button>
        </div>
      </div>
      {props.error && !creating && volumeEditor?.mode !== "add" && (
        <p role="alert" className="form-error chapter-action-error">{props.error}</p>
      )}
      {volumeEditor?.mode === "add" && (
        <div className="chapter-create-top">
          <form onSubmit={(event) => void submitVolume(event)} className="create-form">
            <input autoFocus aria-label="新分卷名称" value={volumeDraft}
              onChange={(event) => setVolumeDraft(event.target.value)}
              maxLength={100} required placeholder="新分卷名称，如：第一卷 初雪" className="text-field" />
            {props.error && <p role="alert" className="form-error">{props.error}</p>}
            <div className="flex gap-2">
              <button className="primary-button flex-1" disabled={props.busy || props.readOnly}>创建分卷</button>
              <button type="button" className="secondary-button" onClick={() => setVolumeEditor(null)}>取消</button>
            </div>
          </form>
        </div>
      )}
      {creating && <div className="chapter-create-top">
        <form onSubmit={(event) => void submitCreate(event)} className="create-form">
          <input autoFocus aria-label="章节标题" value={title} onChange={(event) => setTitle(event.target.value)}
            maxLength={300} required placeholder="章节标题" className="text-field" />
          <input aria-label="所属分卷" value={volume} onChange={(event) => setVolume(event.target.value)}
            list="chapter-volume-options" maxLength={100} required className="text-field" />
          <datalist id="chapter-volume-options">
            {volumeNames.map((name) => <option key={name} value={name} />)}
          </datalist>
          {props.error && <p role="alert" className="form-error">{props.error}</p>}
          <div className="flex gap-2"><button className="primary-button flex-1" disabled={props.busy || props.readOnly}>创建</button>
            <button type="button" className="secondary-button" onClick={() => setCreating(false)}>取消</button></div>
        </form>
      </div>}
      <nav ref={navRef} className="chapter-nav" aria-label="章节列表"
        onKeyDown={handleNavKeyDown} onScroll={handleNavScroll}>
        {(() => { let virtualTop = 0; return volumeGroups.map(([name, chapters], volumeIndex) => {
          const renamingVolume = volumeEditor?.mode === "rename" && volumeEditor.target === name;
          const collapsed = collapsedVolumes.has(name);
          const windowRange = virtualEnabled && !collapsed
            ? computeVirtualWindow(
              chapters.length, scrollTop - (virtualTop + CHAPTER_HEADER_HEIGHT),
              viewportHeight, CHAPTER_ROW_HEIGHT, 6,
            )
            : { start: 0, end: chapters.length, topPad: 0, bottomPad: 0 };
          virtualTop += CHAPTER_HEADER_HEIGHT + (collapsed ? 0 : chapters.length * CHAPTER_ROW_HEIGHT);
          const renderedChapters = virtualEnabled && !collapsed
            ? chapters.slice(windowRange.start, windowRange.end)
            : chapters;
          return <section key={name} className={collapsed ? "is-volume-collapsed" : ""}
            onDragOver={(event) => { if (draggedId) event.preventDefault(); }}
            onDrop={(event) => {
              event.preventDefault();
              if (draggedId) void moveChapter(draggedId, name, chapters.length);
              setDraggedId(null);
            }}>
            {renamingVolume ? (
              <form className="volume-inline-form chapter-inline-form" onSubmit={(event) => void submitVolume(event)}>
                <input autoFocus aria-label="分卷新名称" value={volumeDraft} maxLength={100} required
                  onChange={(event) => setVolumeDraft(event.target.value)} className="text-field" />
                <div className="flex gap-2">
                  <button className="primary-button flex-1" disabled={props.busy || props.readOnly}>保存分卷</button>
                  <button type="button" className="secondary-button" onClick={() => setVolumeEditor(null)}>取消</button>
                </div>
              </form>
            ) : (
              <div className="volume-head">
                <button type="button" className="volume-toggle" aria-expanded={!collapsed}
                  aria-label={`${collapsed ? "展开" : "折叠"}分卷 ${name}`}
                  title={collapsed ? "展开分卷" : "折叠分卷"}
                  onClick={() => toggleVolume(name)}>
                  <span className={`volume-caret ${collapsed ? "" : "is-open"}`} aria-hidden="true">▸</span>
                </button>
                <h2 className="volume-title">
                  <span className="volume-name">{name}</span>
                  <span className="volume-count">{chapters.length} 章</span>
                </h2>
                {canManageVolumes && (
                  <div className="volume-actions">
                    {props.onReorderVolumes && (
                      <>
                        <button type="button" className="volume-action" aria-label={`上移分卷 ${name}`}
                          title="上移分卷" disabled={props.busy || volumeIndex === 0}
                          onClick={() => void moveVolume(volumeIndex, -1)}>↑</button>
                        <button type="button" className="volume-action" aria-label={`下移分卷 ${name}`}
                          title="下移分卷" disabled={props.busy || volumeIndex === volumeNames.length - 1}
                          onClick={() => void moveVolume(volumeIndex, 1)}>↓</button>
                      </>
                    )}
                    {props.onRenameVolume && (
                      <button type="button" className="volume-action" aria-label={`重命名分卷 ${name}`}
                        title="重命名分卷" disabled={props.busy}
                        onClick={() => {
                          setVolumeEditor({ mode: "rename", target: name });
                          setVolumeDraft(name);
                          setVolumeToDelete(null);
                        }}>改</button>
                    )}
                    {props.onDeleteVolume && (
                      <button type="button" className="volume-action" aria-label={`删除分卷 ${name}`}
                        title={chapters.length ? "分卷内还有章节，需先移出" : "删除空分卷"}
                        disabled={props.busy}
                        onClick={() => setVolumeToDelete(name)}>删</button>
                    )}
                  </div>
                )}
              </div>
            )}
            {volumeToDelete === name && (
              <div className="chapter-confirm volume-confirm" role="alertdialog" aria-label="删除分卷确认">
                <p>{chapters.length > 0
                  ? `《${name}》内还有 ${chapters.length} 个章节，请先把章节移到其他分卷或删除章节。`
                  : `删除空分卷《${name}》？`}</p>
                <div className="flex gap-2">
                  {chapters.length === 0 && (
                    <button type="button" className="danger-button flex-1" disabled={props.busy}
                      onClick={() => void submitVolumeDelete(name)}>确认删除分卷</button>
                  )}
                  <button type="button" className="secondary-button" onClick={() => setVolumeToDelete(null)}>取消</button>
                </div>
              </div>
            )}
            {!collapsed && virtualEnabled && windowRange.topPad > 0 && (
              <div className="volume-virtual-spacer" style={{ height: windowRange.topPad }} aria-hidden="true" />
            )}
            {!collapsed && renderedChapters.map((chapter, renderedIndex) => {
              const chapterIndex = windowRange.start + renderedIndex;
              const editing = action?.kind === "rename" && action.id === chapter.id;
              const confirming = action?.kind === "delete" && action.id === chapter.id;
              const active = chapter.id === props.selectedId;
              return <div key={chapter.id}
                className={`chapter-row ${draggedId === chapter.id ? "is-dragging" : ""}`}
                draggable={Boolean(props.onMoveChapter) && !props.readOnly && !props.busy}
                onDragStart={(event) => {
                  setDraggedId(chapter.id);
                  event.dataTransfer?.setData("text/plain", chapter.id);
                }}
                onDragEnd={() => setDraggedId(null)}
                onDragOver={(event) => { if (draggedId) event.preventDefault(); }}
                onDrop={(event) => {
                  if (!draggedId) return;
                  event.preventDefault();
                  event.stopPropagation();
                  if (draggedId !== chapter.id) {
                    void moveChapter(draggedId, name, chapterIndex);
                  }
                  setDraggedId(null);
                }}>
                {editing ? <form className="chapter-inline-form" onSubmit={(event) => void submitRename(event)}>
                  <input autoFocus aria-label="重命名章节" value={draft} maxLength={300} required
                    onChange={(event) => setDraft(event.target.value)} className="text-field" />
                  <div className="flex gap-2"><button className="primary-button flex-1" disabled={props.busy}>保存</button>
                    <button type="button" className="secondary-button" onClick={() => setAction(null)}>取消</button></div>
                </form> : <>
                  <button type="button" disabled={props.busy} data-chapter-id={chapter.id}
                    onClick={() => void props.onSelect(chapter.id)}
                    title={`${chapter.title} · ${chapter.status} · ${CHAPTER_STATUS_HINTS[chapter.status]}`}
                    tabIndex={active || (!props.selectedId && chapterIndex === 0) ? 0 : -1}
                    aria-current={active ? "true" : undefined}
                    aria-setsize={chapters.length} aria-posinset={chapterIndex + 1}
                    aria-label={`${chapter.order.toString().padStart(2, "0")} ${chapter.title}，${chapter.status}，${chapter.wordCount} 字${chapter.hasRecoveryCandidate ? "，有待恢复版本" : ""}`}
                    className={`chapter-item ${active ? "is-active" : ""}`}>
                    <span className="chapter-number">{chapter.order.toString().padStart(2, "0")}</span>
                    <span className="chapter-status-dot" data-status={chapter.status} aria-hidden="true" />
                    <span className="min-w-0 flex-1 truncate">{chapter.title}</span>
                    <span className="chapter-meta">{chapter.wordCount > 0 ? chapter.wordCount : "—"}</span>
                    {chapter.hasRecoveryCandidate && <span className="chapter-recovery">待恢复</span>}
                  </button>
                  {confirming ? <div className="chapter-confirm" role="alertdialog" aria-label="删除章节确认">
                    <p>删除《{chapter.title}》？正文与恢复记录将一并移除。</p>
                    <div className="flex gap-2"><button type="button" className="danger-button flex-1"
                      disabled={props.busy} onClick={() => void submitDelete()}>确认删除</button>
                      <button type="button" className="secondary-button" onClick={() => setAction(null)}>取消</button></div>
                  </div> : active && <div className="chapter-actions">
                    {props.onMoveChapter && (
                      <>
                        <button type="button" className="chapter-action" aria-label={`上移 ${chapter.title}`}
                          title="上移" disabled={props.busy || props.readOnly || chapterIndex === 0}
                          onClick={() => void moveChapter(chapter.id, name, chapterIndex - 1)}>↑</button>
                        <button type="button" className="chapter-action" aria-label={`下移 ${chapter.title}`}
                          title="下移" disabled={props.busy || props.readOnly || chapterIndex === chapters.length - 1}
                          onClick={() => void moveChapter(chapter.id, name, chapterIndex + 1)}>↓</button>
                        <select className="chapter-move-select" aria-label={`移至分卷 ${chapter.title}`}
                          title="移到其他分卷" disabled={props.busy || props.readOnly}
                          value={name}
                          onChange={(event) => {
                            if (event.target.value !== name) {
                              void moveChapter(chapter.id, event.target.value, 999);
                            }
                          }}>
                          {volumeNames.map((item) => <option key={item} value={item}>{item}</option>)}
                        </select>
                      </>
                    )}
                    {props.onToggleStatus && (
                      <select className="chapter-status-select"
                        aria-label={`设置章节状态 ${chapter.title}`}
                        title={`章节状态 · ${CHAPTER_STATUS_HINTS[chapter.status]}`}
                        value={chapter.status}
                        disabled={props.busy || props.readOnly}
                        onChange={(event) => {
                          const next = event.target.value as ChapterStatus;
                          if (next !== chapter.status) {
                            void props.onToggleStatus?.(chapter.id, next);
                          }
                        }}>
                        <option value="草稿">草稿</option>
                        <option value="修改中">修改中</option>
                        <option value="定稿">定稿</option>
                        <option value="已发布">已发布</option>
                      </select>
                    )}
                    <button type="button" className="chapter-action" aria-label={`重命名 ${chapter.title}`}
                      title="重命名" disabled={props.busy || props.readOnly} onClick={() => startRename(chapter)}>
                      <Icon name="edit" /><span>重命名</span></button>
                    <button type="button" className="chapter-action" aria-label={`删除 ${chapter.title}`}
                      title="删除" disabled={props.busy || props.readOnly} onClick={() => setAction({ kind: "delete", id: chapter.id })}>
                      <Icon name="trash" /><span>删除</span></button>
                  </div>}
                </>}
              </div>;
            })}
            {!collapsed && virtualEnabled && windowRange.bottomPad > 0 && (
              <div className="volume-virtual-spacer" style={{ height: windowRange.bottomPad }} aria-hidden="true" />
            )}
            {!collapsed && chapters.length === 0 && draggedId && (
              <p className="volume-drop-hint">拖到这里移到「{name}」</p>
            )}
          </section>;
        }); })()}
        {!props.chapters.length && !volumeGroups.length && <p className="px-5 py-8 text-center text-xs leading-6 text-muted">书库还没有章节。<br />写下第一章，故事便开始了。</p>}
      </nav>
      </>)}
    </aside>
  );
}

function groupVolumes(chapters: ChapterMetadata[], volumes: VolumeInfo[]): [string, ChapterMetadata[]][] {
  const groups = new Map<string, ChapterMetadata[]>();
  volumes.forEach((volume) => groups.set(volume.name, []));
  chapters.forEach((chapter) => {
    if (!groups.has(chapter.volume)) groups.set(chapter.volume, []);
    groups.get(chapter.volume)!.push(chapter);
  });
  return [...groups.entries()].filter(([name, items]) => items.length > 0 || volumes.some((v) => v.name === name));
}