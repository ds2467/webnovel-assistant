import { useMemo, useState, type FormEvent } from "react";
import type { ChapterMetadata } from "../types";
import { Icon } from "./Icon";

interface ChapterSidebarProps {
  projectName: string;
  chapters: ChapterMetadata[];
  selectedId: string | null;
  busy: boolean;
  readOnly?: boolean;
  error: string;
  onSelect: (chapterId: string) => Promise<void>;
  onCreate: (title: string, volume: string) => Promise<boolean>;
  onRename: (chapterId: string, title: string) => Promise<boolean>;
  onDelete: (chapterId: string) => Promise<boolean>;
}

type RowAction = { kind: "rename"; id: string } | { kind: "delete"; id: string };

/** Display the backend chapter catalog grouped by volume. */
export function ChapterSidebar(props: ChapterSidebarProps) {
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [volume, setVolume] = useState("卷一");
  const [action, setAction] = useState<RowAction | null>(null);
  const [draft, setDraft] = useState("");
  const volumes = useMemo(() => groupVolumes(props.chapters), [props.chapters]);

  const submitCreate = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || props.busy || props.readOnly) return;
    if (await props.onCreate(title.trim(), volume.trim() || "卷一")) {
      setTitle("");
      setCreating(false);
    }
  };

  const startRename = (chapter: ChapterMetadata) => {
    setAction({ kind: "rename", id: chapter.id });
    setDraft(chapter.title);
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
        <div className="min-w-0"><p className="truncate text-sm font-medium text-ink">{props.projectName}</p>
          <p className="mt-1 text-[11px] tracking-wider text-muted">本地作品书库</p></div>
      </div>
      <div className="sidebar-heading"><span>章节</span><span>{props.chapters.length.toString().padStart(2, "0")}</span></div>
      <nav className="chapter-nav" aria-label="章节列表">
        {volumes.map(([name, chapters]) => <section key={name}>
          <h2 className="volume-title">{name}</h2>
          {chapters.map((chapter) => {
            const editing = action?.kind === "rename" && action.id === chapter.id;
            const confirming = action?.kind === "delete" && action.id === chapter.id;
            const active = chapter.id === props.selectedId;
            return <div key={chapter.id} className="chapter-row">
              {editing ? <form className="chapter-inline-form" onSubmit={(event) => void submitRename(event)}>
                <input autoFocus aria-label="重命名章节" value={draft} maxLength={300} required
                  onChange={(event) => setDraft(event.target.value)} className="text-field" />
                <div className="flex gap-2"><button className="primary-button flex-1" disabled={props.busy}>保存</button>
                  <button type="button" className="secondary-button" onClick={() => setAction(null)}>取消</button></div>
              </form> : <>
                <button type="button" disabled={props.busy} onClick={() => void props.onSelect(chapter.id)}
                  title={`${chapter.title} · ${chapter.status}`}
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
                  <button type="button" className="chapter-action" aria-label={`重命名 ${chapter.title}`}
                    disabled={props.busy || props.readOnly} onClick={() => startRename(chapter)}>
                    <Icon name="edit" /><span>重命名</span></button>
                  <button type="button" className="chapter-action" aria-label={`删除 ${chapter.title}`}
                    disabled={props.busy || props.readOnly} onClick={() => setAction({ kind: "delete", id: chapter.id })}>
                    <Icon name="trash" /><span>删除</span></button>
                </div>}
              </>}
            </div>;
          })}
        </section>)}
        {!props.chapters.length && <p className="px-5 py-8 text-center text-xs leading-6 text-muted">书库还没有章节。<br />写下第一章，故事便开始了。</p>}
      </nav>
      <div className="border-t border-line p-4">
        {creating ? <form onSubmit={(event) => void submitCreate(event)} className="create-form">
          <input autoFocus aria-label="章节标题" value={title} onChange={(event) => setTitle(event.target.value)}
            maxLength={300} required placeholder="章节标题" className="text-field" />
          <input aria-label="所属分卷" value={volume} onChange={(event) => setVolume(event.target.value)}
            maxLength={100} required className="text-field" />
          {props.error && <p role="alert" className="form-error">{props.error}</p>}
          <div className="flex gap-2"><button className="primary-button flex-1" disabled={props.busy || props.readOnly}>创建</button>
            <button type="button" className="secondary-button" onClick={() => setCreating(false)}>取消</button></div>
        </form> : <button type="button" className="new-chapter-button" disabled={props.readOnly}
          title={props.readOnly ? "项目处于只读保护状态" : "新建章节"} onClick={() => setCreating(true)}>
          <Icon name="plus" className="h-4 w-4" />新建章节</button>}
      </div>
    </aside>
  );
}

function groupVolumes(chapters: ChapterMetadata[]): [string, ChapterMetadata[]][] {
  const groups = new Map<string, ChapterMetadata[]>();
  chapters.forEach((chapter) => groups.set(chapter.volume, [...(groups.get(chapter.volume) ?? []), chapter]));
  return [...groups.entries()];
}
