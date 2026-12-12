import { useCallback, useEffect, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type { ChapterMetadata, Project, SummaryKind, SummaryView } from "../types";

interface SummaryProps {
  project: Project;
  api: WorkbenchApi;
  chapter: ChapterMetadata | null;
  readOnly: boolean;
}

/** Generate local extracts and keep manual summaries explicitly non-destructive. */
export function SummaryWorkspace({ project, api, chapter, readOnly }: SummaryProps) {
  const [items, setItems] = useState<SummaryView[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    try { setItems(await api.listSummaries(project.projectId)); }
    catch (err) { setError(messageOf(err, "摘要读取失败。")); }
  }, [api, project.projectId]);
  useEffect(() => { void reload(); }, [reload]);

  const generate = async (kind: SummaryKind) => {
    if (readOnly || (kind !== "book" && !chapter)) return;
    setBusy(true); setError("");
    try {
      if (kind === "chapter" && chapter) await api.generateChapterSummary(project.projectId, chapter.id);
      if (kind === "volume" && chapter) await api.generateVolumeSummary(project.projectId, chapter.volume);
      if (kind === "book") await api.generateBookSummary(project.projectId);
      await reload();
    } catch (err) { setError(messageOf(err, "摘要生成失败，请先刷新下级摘要。")); }
    finally { setBusy(false); }
  };
  const saveManual = async (summaryId: string) => {
    if (!text.trim() || readOnly) return;
    setBusy(true);
    try { await api.updateManualSummary(project.projectId, summaryId, text); setEditing(null); await reload(); }
    catch (err) { setError(messageOf(err, "人工摘要保存失败。")); }
    finally { setBusy(false); }
  };
  const adopt = async (candidateId: string) => {
    if (readOnly) return;
    setBusy(true);
    try { await api.adoptSummaryCandidate(project.projectId, candidateId); await reload(); }
    catch (err) { setError(messageOf(err, "候选已过期或采纳失败，请重新生成。")); }
    finally { setBusy(false); }
  };
  return <section className="s1-section"><div className="s1-section-heading"><div><h4>摘要回看</h4>
    <p className="s1-hint">本地 TextRank；正文变化只标过期，人工版不会被自动覆盖。</p></div>
    <div className="s1-actions"><button type="button" className="secondary-button" disabled={busy || !chapter || readOnly}
      onClick={() => void generate("chapter")}>生成本章</button><button type="button" className="secondary-button"
      disabled={busy || !chapter || readOnly} onClick={() => void generate("volume")}>生成本卷</button>
      <button type="button" className="secondary-button" disabled={busy || readOnly}
        onClick={() => void generate("book")}>生成全书</button></div></div>
    {error && <p className="bible-error" role="alert">{error}</p>}
    <SummaryList items={items} editing={editing} text={text} readOnly={readOnly} onText={setText}
      onEdit={(item) => { setEditing(item.item.summaryId); setText(item.item.text); }}
      onSave={(id) => void saveManual(id)} onAdopt={(id) => void adopt(id)} />
  </section>;
}

interface ListProps {
  items: SummaryView[];
  editing: string | null;
  text: string;
  readOnly: boolean;
  onText: (value: string) => void;
  onEdit: (item: SummaryView) => void;
  onSave: (id: string) => void;
  onAdopt: (id: string) => void;
}

function SummaryList({ items, editing, text, readOnly, onText, onEdit, onSave, onAdopt }: ListProps) {
  if (items.length === 0) return <p className="s1-empty">尚无摘要，请先保存正文后生成本章摘要。</p>;
  return <div className="s1-summary-list">{items.map((view) => <article key={view.item.summaryId} className="s1-summary-item">
    <header><strong>{kindLabel(view.item.kind)} · {view.item.parentId}</strong><span>{originLabel(view.item.origin)}
      {view.stale && <em>已过期</em>}</span></header>
    {editing === view.item.summaryId ? <><textarea aria-label="人工摘要" value={text}
      onChange={(event) => onText(event.target.value)} /><button type="button" className="primary-button"
      disabled={readOnly || !text.trim()} onClick={() => onSave(view.item.summaryId)}>保存人工摘要</button></>
      : <><p className="s1-summary-text">{view.item.text}</p><button type="button" className="link-button"
        disabled={readOnly} onClick={() => onEdit(view)}>人工修改</button></>}
    {view.candidates.map((candidate) => <div className="s1-candidate" key={candidate.candidateId}>
      <span>新候选（尚未覆盖人工版）</span><p>{candidate.text}</p><button type="button" className="secondary-button"
        disabled={readOnly} onClick={() => onAdopt(candidate.candidateId)}>确认采纳候选</button></div>)}
  </article>)}</div>;
}

function kindLabel(kind: SummaryKind): string {
  return { chapter: "章摘要", volume: "卷摘要", book: "书摘要" }[kind];
}

function originLabel(origin: SummaryView["item"]["origin"]): string {
  return { local: "本地生成", semantic: "语义润色", manual: "人工版本" }[origin];
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}
