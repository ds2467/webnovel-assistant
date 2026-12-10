import { useMemo, useState, type FormEvent } from "react";
import type { ChapterMetadata } from "../types";
import { Icon } from "./Icon";

interface ChapterSidebarProps {
  projectName: string;
  chapters: ChapterMetadata[];
  selectedId: string | null;
  busy: boolean;
  error: string;
  onSelect: (chapterId: string) => Promise<void>;
  onCreate: (title: string, volume: string) => Promise<boolean>;
}

/** Display the backend chapter catalog grouped by volume. */
export function ChapterSidebar(props: ChapterSidebarProps) {
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [volume, setVolume] = useState("卷一");
  const volumes = useMemo(() => groupVolumes(props.chapters), [props.chapters]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || props.busy) return;
    if (await props.onCreate(title.trim(), volume.trim() || "卷一")) {
      setTitle("");
      setCreating(false);
    }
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
          {chapters.map((chapter) => <button key={chapter.id} type="button"
            disabled={props.busy} onClick={() => void props.onSelect(chapter.id)}
            className={`chapter-item ${chapter.id === props.selectedId ? "is-active" : ""}`}>
            <span className="chapter-number">{chapter.order.toString().padStart(2, "0")}</span>
            <span className="min-w-0 flex-1"><span className="block truncate">{chapter.title}</span>
              <span className="chapter-meta">{chapter.wordCount} 字 · {chapter.status}</span></span>
          </button>)}
        </section>)}
        {!props.chapters.length && <p className="px-5 py-8 text-center text-xs leading-6 text-muted">书库还没有章节。<br />写下第一章，故事便开始了。</p>}
      </nav>
      <div className="border-t border-line p-4">
        {creating ? <form onSubmit={(event) => void submit(event)} className="create-form">
          <input autoFocus aria-label="章节标题" value={title} onChange={(event) => setTitle(event.target.value)}
            maxLength={300} required placeholder="章节标题" className="text-field" />
          <input aria-label="所属分卷" value={volume} onChange={(event) => setVolume(event.target.value)}
            maxLength={100} required className="text-field" />
          {props.error && <p role="alert" className="form-error">{props.error}</p>}
          <div className="flex gap-2"><button className="primary-button flex-1" disabled={props.busy}>创建</button>
            <button type="button" className="secondary-button" onClick={() => setCreating(false)}>取消</button></div>
        </form> : <button type="button" className="new-chapter-button" onClick={() => setCreating(true)}>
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
